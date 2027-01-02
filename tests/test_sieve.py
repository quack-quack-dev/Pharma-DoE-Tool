# ===== TESTS OF THE SIEVE ANALYSIS =====
# WHAT: Compares D10, D50, D90, span, interpolation and powder balance with hand-calculated values.
# CHECKS: powder_tool/sieve.py. "assert" = "This must be true, otherwise the test has failed".
# GOOD FOR THE PRESENTATION: test_d_values_and_span() is an example that is easy to verify.
"""
Sieve analysis checked against values calculated by hand.

Source: Ph. Eur. 2.9.38 (analytical sieving) and ISO 9276-1 (Q3, q3).

The test powder: 100 g on four stages.

    sieve [µm]   retained [g]   passing the sieve, Q3 [%]
    1000         10             90
     500         40             50
     250         40             10
     pan (0)     10              0
"""

import re

import pytest

from helpers import call, sample_text
from powder_tool.sieve import check_limits

# Test powder: 100 g on four stages, so all percentages can be checked in your head.
# [mesh size, empty sieve, sieve + powder]
ROWS = [
    ["1000", "100", "110"],
    ["500", "100", "140"],
    ["250", "100", "140"],
    ["0", "100", "110"],
]


def analyse(mode: str = "linear") -> dict:
    return call("/api/sieve", {"rows": ROWS, "x_max_um": "2000", "interp_mode": mode})


# Expected from the hand calculation: D10 = 250, D50 = 500, D90 = 1000 µm.
def test_d_values_and_span():
    answers = analyse()["answers"]
    assert answers["d10"] == "250.0"
    assert answers["d50"] == "500.0"
    assert answers["d90"] == "1000.0"
    assert answers["span"] == "750.0"            # D90 - D10
    assert answers["relative_span"] == "1.500"   # (D90 - D10) / D50
    assert answers["mass"] == "100.00"


def test_q3_grid_runs_from_pan_to_upper_limit():
    grid = analyse()["graph"]["datasets"][0]["grid"]
    assert grid["x"] == [0.0, 250.0, 500.0, 1000.0, 2000.0]
    assert grid["q3"] == pytest.approx([0.0, 10.0, 50.0, 90.0, 100.0])


def query(query_type: str, value: float, mode: str) -> float:
    grid = analyse(mode)["graph"]["datasets"][0]["grid"]
    item = {"key": "test", "x": grid["x"], "q3": grid["q3"], "mode": mode}
    answer = call("/api/graph_query", {"query": {"type": query_type, "value": value}, "items": [item]})
    return answer["results"][0]["result"]


def test_linear_interpolation():
    # Q3 = 30 % lies halfway between 10 % (250 µm) and 50 % (500 µm): 375 µm
    assert query("percent", 30, "linear") == pytest.approx(375.0)
    assert query("size", 375, "linear") == pytest.approx(30.0)


# On a logarithmic axis the middle of two sizes is the square root of (a · b).
def test_log_interpolation():
    # On a logarithmic size axis the halfway point is the geometric mean: sqrt(250 * 500)
    assert query("percent", 30, "log") == pytest.approx((250 * 500) ** 0.5)
    assert query("size", (250 * 500) ** 0.5, "log") == pytest.approx(30.0)


def test_powder_balance():
    report = call("/api/sieve_report", {"rows": ROWS, "initial_mass": "104"})
    balance = report["balance"]
    assert balance["retained"] == pytest.approx(100.0)
    assert balance["lost"] == pytest.approx(4.0)                    # 104 - 100
    assert balance["recovery_pct"] == pytest.approx(100 / 104 * 100)
    assert balance["loss_pct"] == pytest.approx(4 / 104 * 100)
    assert balance["exceeds_loss_limit"] is False                   # limit: 5 % (Ph. Eur. 2.9.38)


def test_powder_balance_flags_more_than_5_percent_loss():
    report = call("/api/sieve_report", {"rows": ROWS, "initial_mass": "110"})
    assert report["balance"]["exceeds_loss_limit"] is True


def test_more_powder_retained_than_put_in_is_flagged_everywhere():
    # Bug B6: 100 g on the sieves from 90 g of sample used to be flagged only on the page
    report = call("/api/sieve_report", {"rows": ROWS, "initial_mass": "90"})
    assert report["balance"]["retained_exceeds_initial"] is True
    assert report["balance"]["lost"] == pytest.approx(-10.0)     # the numbers are shown unchanged
    assert "retained mass is larger than the initial mass" in "\n".join(report["meta_lines"])


def test_compare_table_flags_more_powder_retained_than_put_in():
    csv_text = "mesh_um,empty_g,full_g,initial_mass_g\n1000,100,110,90\n500,100,140,\n250,100,140,\n0,100,110,\n"
    result = call("/api/compare", {"files": [{"name": "batch.csv", "text": csv_text}]})
    recovery = dict(zip(result["table_header"], result["table_rows"][0]))["Recovery [%]"]
    assert recovery == "111.1 (retained > initial)"
    assert "check the weights" in result["detail"][0]["extra"][0]


def test_plausible_balance_has_no_flag():
    report = call("/api/sieve_report", {"rows": ROWS, "initial_mass": "100"})
    assert report["balance"]["retained_exceeds_initial"] is False


# ----- Bug B7: D values above the coarsest sieve depend on the assumed upper size limit -----

# 100 g: 20 g stay on the coarsest sieve (1000 µm), so only 80 % pass it and D90 lies above it.
COARSE_ROWS = [["1000", "100", "120"], ["500", "100", "140"], ["0", "100", "140"]]


# Shows that D90 depends on the assumed x_max when it lies above the coarsest sieve.
@pytest.mark.parametrize("x_max, expected_d90", [("1200", "1100.0"), ("2000", "1500.0"), ("5000", "3000.0")])
def test_d90_above_the_coarsest_sieve_is_marked_as_assumed(x_max, expected_d90):
    result = call("/api/sieve", {"rows": COARSE_ROWS, "x_max_um": x_max})
    assert result["answers"]["d90"] == expected_d90      # halfway between 1000 µm and x_max
    note = result["interpolation_note"]
    assert note.startswith("D90 lie(s) above the coarsest sieve (1000 µm)")
    assert f"x_max ({x_max} µm)" in note


def test_no_note_when_all_d_values_were_measured():
    assert analyse()["interpolation_note"] == ""


def test_relative_span_is_rounded_only_once():
    # PD01: relative span 1.673519... -> 1.674 with 3 decimals.
    # It used to be rounded to 4 decimals first (1.6735) and then shown as 1.673.
    rows = call("/api/read_sieve_csv", {"text": sample_text("sieve_PD01.csv")})["rows"]
    result = call("/api/sieve", {"rows": rows, "x_max_um": "2000"})
    assert result["graph"]["datasets"][0]["summary"]["relative_span"] == pytest.approx(1.673519836)
    assert result["answers"]["relative_span"] == "1.674"


def test_relative_span_exactly_on_an_acceptance_limit_is_inside():
    assert check_limits({"relative_span": 1.5000000000000004}, {"relative_span": (None, 1.5)})[1] == "Within limits"
    assert check_limits({"relative_span": 1.50004}, {"relative_span": (None, 1.5)})[1] == "Outside limits"


def test_curve_signature_is_a_fingerprint_of_the_curve():
    # The snapshots leave the signature out (its value depends on the Python version),
    # so it is tested here: 16 hex characters, the same for the same curve, different
    # when a Q3 value, the interpolation mode or x_max changes.
    from powder_tool.graph_data import grid_signature

    x = [0.0, 100.0, 500.0, 2000.0]
    q3 = [0.0, 20.0, 80.0, 100.0]
    signature = grid_signature(x, q3, "linear", 2000.0)
    assert re.fullmatch(r"[0-9a-f]{16}", signature)
    assert grid_signature(list(x), list(q3), "linear", 2000.0) == signature
    assert grid_signature(x, [0.0, 20.0, 80.5, 100.0], "linear", 2000.0) != signature
    assert grid_signature(x, q3, "log", 2000.0) != signature
    assert grid_signature(x, q3, "linear", 2500.0) != signature
