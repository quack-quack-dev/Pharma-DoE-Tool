# ===== TESTS OF THE FLOWABILITY =====
# WHAT: Checks Carr, Hausner, angle of repose, flow time, SD and all class limits with hand values.
# CHECKS: powder_tool/flowability.py.
"""
Flowability formulas checked against values calculated by hand.

Source of the formulas and class limits: Ph. Eur. 2.9.34 (densities),
Ph. Eur. 2.9.36 (Carr index, Hausner ratio, angle of repose, Tables
2.9.36.-1 and 2.9.36.-2) and Ph. Eur. 2.9.16 (flow through an orifice).
"""

import pytest

from powder_tool.flowability import classify_angle_of_repose, classify_carr_index, classify_hausner_ratio
from helpers import call


def one_batch(*runs: dict) -> dict:
    """Calculates one batch and returns its result."""
    return call("/api/flowability", {"batches": [{"name": "Test", "runs": list(runs)}]})["batches"][0]


# Example: V0 = 100 mL, Vf = 80 mL gives Carr 20 % and Hausner 1.25.
def test_carr_index_and_hausner_ratio():
    # m = 100 g, V0 = 100 mL, Vf = 80 mL
    batch = one_batch({"m": "100", "v0": "100", "vf": "80"})
    assert batch["metrics"]["ci"]["mean"] == pytest.approx(20.0)   # 100 * (100 - 80) / 100
    assert batch["metrics"]["hr"]["mean"] == pytest.approx(1.25)   # 100 / 80
    assert batch["stats"]["bulk"] == pytest.approx(1.0)            # 100 g / 100 mL
    assert batch["stats"]["tapped"] == pytest.approx(1.25)         # 100 g / 80 mL
    assert batch["metrics"]["ci"]["rating"] == "Fair"
    assert batch["metrics"]["hr"]["rating"] == "Fair"


# Example: a cone 50 mm high with 100 mm diameter gives 45°.
def test_angle_of_repose():
    # cone height 50 mm on a base of 100 mm diameter: arctan(2 * 50 / 100) = 45 degrees
    batch = one_batch({"ht": "50", "d": "100"})
    assert batch["metrics"]["aor"]["mean"] == pytest.approx(45.0)
    assert batch["metrics"]["aor"]["rating"] == "Passable (may hang up)"


def test_angle_of_repose_subtracts_the_base_height():
    # total height 70 mm, base 20 mm: the cone itself is 50 mm high, so again 45 degrees
    batch = one_batch({"ht": "70", "hb": "20", "d": "100"})
    assert batch["metrics"]["aor"]["mean"] == pytest.approx(45.0)
    assert batch["stats"]["hcone"] == pytest.approx(50.0)


def test_orifice_flow_time_per_100_g():
    # 50 g in 10 s: 100 g would need 20 s
    batch = one_batch({"fm": "50", "ft": "10"})
    assert batch["stats"]["t100"] == pytest.approx(20.0)
    assert batch["t100_per_run"] == [pytest.approx(20.0)]


def test_mean_and_sample_standard_deviation():
    # Carr index of the three runs: 10, 20 and 30 %. Mean 20, sample SD (n - 1) = 10.
    batch = one_batch(
        {"m": "100", "v0": "100", "vf": "90"},
        {"m": "100", "v0": "100", "vf": "80"},
        {"m": "100", "v0": "100", "vf": "70"},
    )
    assert batch["metrics"]["ci"]["mean"] == pytest.approx(20.0)
    assert batch["metrics"]["ci"]["sd"] == pytest.approx(10.0)


# Ph. Eur. 2.9.36, Table 2.9.36.-2: the upper limit of each class still belongs to it.
@pytest.mark.parametrize("carr_index, expected", [
    (10.0, "Excellent"), (10.1, "Good"),
    (15.0, "Good"), (15.1, "Fair"),
    (20.0, "Fair"), (20.1, "Passable"),
    (25.0, "Passable"), (25.1, "Poor"),
    (31.0, "Poor"), (31.1, "Very poor"),
    (37.0, "Very poor"), (37.1, "Very, very poor"),
])
def test_carr_index_classes(carr_index, expected):
    assert classify_carr_index(carr_index) == expected


@pytest.mark.parametrize("hausner_ratio, expected", [
    (1.11, "Excellent"), (1.12, "Good"),
    (1.18, "Good"), (1.19, "Fair"),
    (1.25, "Fair"), (1.26, "Passable"),
    (1.34, "Passable"), (1.35, "Poor"),
    (1.45, "Poor"), (1.46, "Very poor"),
    (1.59, "Very poor"), (1.60, "Very, very poor"),
])
def test_hausner_ratio_classes(hausner_ratio, expected):
    assert classify_hausner_ratio(hausner_ratio) == expected


# Ph. Eur. 2.9.36, Table 2.9.36.-1
@pytest.mark.parametrize("angle, expected", [
    (24.9, "Excellent (< 25°; below Table 2.9.36.-1 range)"),
    (25.0, "Excellent"), (30.0, "Excellent"), (30.1, "Good"),
    (35.0, "Good"), (35.1, "Fair (aid not needed)"),
    (40.0, "Fair (aid not needed)"), (40.1, "Passable (may hang up)"),
    (45.0, "Passable (may hang up)"), (45.1, "Poor (must agitate, vibrate)"),
    (55.0, "Poor (must agitate, vibrate)"), (55.1, "Very poor"),
    (65.0, "Very poor"), (65.1, "Very, very poor"),
])
def test_angle_of_repose_classes(angle, expected):
    assert classify_angle_of_repose(angle) == expected


def test_a_measured_zero_is_exported_as_zero():
    # Bug B3: a base height of 0 mm sent as a number was exported as an empty cell
    batch = one_batch({"ht": 50, "hb": 0, "d": 100})
    data_row = batch["csv_runs"].splitlines()[1]
    assert data_row == "Test,1,,,,50,0,100,,,free,"


# ----- A value is rounded once, from the unrounded result -----

def test_standard_deviation_is_rounded_only_once():
    # Hausner ratios 50/40, 50/40 and 50/44.4: SD = 0.07151861... -> 0.072 with 3 decimals.
    # It used to be rounded to 4 decimals first (0.0715) and then shown as 0.071.
    runs = [{"m": "50", "v0": "50", "vf": vf} for vf in ("40", "40", "44.4")]
    answer = call("/api/flowability", {"batches": [{"name": "Test", "runs": runs}]})
    hausner = answer["batches"][0]["metrics"]["hr"]
    assert hausner["sd"] == pytest.approx(0.0715186144266428)
    assert f"{hausner['sd']:.{hausner['decimals']}f}" == "0.072"
    summary_line = answer["csv_summary"].splitlines()[1].split(",")
    assert "0.072" in summary_line and "0.071" not in summary_line


def test_class_of_a_mean_is_decided_by_the_unrounded_value():
    # Carr index 10.04 % is shown as "10.0 %". It lies above the limit of 10 %
    # (Ph. Eur. 2.9.36, Table 2.9.36.-2), so its class is "Good", not "Excellent".
    batch = one_batch({"m": "100", "v0": "100", "vf": "89.96"})
    carr = batch["metrics"]["ci"]
    assert f"{carr['mean']:.{carr['decimals']}f}" == "10.0"
    assert carr["rating"] == "Good"
