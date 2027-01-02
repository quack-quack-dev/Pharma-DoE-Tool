# ===== TESTS OF THE PROJECT RULES =====
# WHAT: No SD below 3 values, Vf never larger than V0, impossible inputs are refused.
# CHECKS: numeric.py, sieve.py, flowability.py and api.py.
"""
Tests for the project rules in AGENTS.md.

Rule 3: never crash and never accept bad input silently.
Rule 8: no standard deviation for 2 or fewer valid runs; V_f must not exceed V_0.
"""

import pytest

from powder_tool.numeric import parse_finite_float
from helpers import call

GOOD_RUN = {"m": "100", "v0": "100", "vf": "80"}
SIEVE_CSV = "mesh_um,empty_g,full_g\n1000,100,110\n500,100,140\n250,100,140\n0,100,110\n"


def one_batch(*runs: dict) -> dict:
    return call("/api/flowability", {"batches": [{"name": "Test", "runs": list(runs)}]})["batches"][0]


# ----- Rule 8: standard deviation -----

@pytest.mark.parametrize("number_of_runs", [1, 2])
def test_no_standard_deviation_for_two_or_fewer_runs(number_of_runs):
    batch = one_batch(*[GOOD_RUN] * number_of_runs)
    assert batch["metrics"]["ci"]["n"] == number_of_runs
    assert batch["metrics"]["ci"]["sd"] is None
    assert batch["metrics"]["hr"]["sd"] is None


def test_standard_deviation_from_three_runs():
    batch = one_batch(GOOD_RUN, GOOD_RUN, GOOD_RUN)
    assert batch["metrics"]["ci"]["sd"] == 0.0


def test_only_valid_runs_count_for_the_standard_deviation():
    # Three table rows, but the third is invalid: only two valid runs, so no SD.
    batch = one_batch(GOOD_RUN, GOOD_RUN, {"m": "100", "v0": "80", "vf": "100"})
    assert batch["metrics"]["ci"]["n"] == 2
    assert batch["metrics"]["ci"]["sd"] is None


# ----- Rule 8: V_f <= V_0 -----

def test_tapped_volume_larger_than_bulk_volume_is_rejected_by_run_number():
    batch = one_batch(GOOD_RUN, {"m": "100", "v0": "80", "vf": "100"})
    assert len(batch["errors"]) == 1
    assert batch["errors"][0].startswith("Run 2: V_f (100 mL) is larger than V_0 (80 mL)")
    # The bad run is left out; the values are not swapped or clamped.
    assert batch["metrics"]["ci"]["n"] == 1
    assert batch["metrics"]["ci"]["mean"] == pytest.approx(20.0)


def test_equal_volumes_are_allowed():
    batch = one_batch({"m": "100", "v0": "100", "vf": "100"})
    assert batch["errors"] == []
    assert batch["metrics"]["ci"]["mean"] == 0.0


# ----- Rule 3: numbers -----

@pytest.mark.parametrize("bad_value", [None, True, b"1", "", "abc", "nan", "inf", "-inf",
                                       float("nan"), float("inf"), "1,2,3", "1_000"])
def test_bad_numbers_are_rejected(bad_value):
    with pytest.raises(ValueError):
        parse_finite_float(bad_value, "Test value")


@pytest.mark.parametrize("text, expected", [("1.5", 1.5), ("1,5", 1.5), (" 2 ", 2.0), (3, 3.0)])
def test_good_numbers_are_accepted(text, expected):
    assert parse_finite_float(text, "Test value") == expected


def test_bad_number_in_a_run_is_reported_and_does_not_stop_the_batch():
    batch = one_batch(GOOD_RUN, {"m": "abc", "v0": "100", "vf": "80"})
    assert batch["metrics"]["ci"]["n"] == 1
    assert "Run 2" in batch["errors"][0]


# ----- Rule 3: CSV files -----

@pytest.mark.parametrize("bad_csv", [
    "",                                                   # empty
    "mesh_um,empty_g\n1000,100\n",                        # column missing
    "mesh_um,empty_g,full_g,full_g\n1000,100,110,1\n",    # duplicate header
    "mesh_um,empty_g,full_g\n1000,100\n500,100,140\n",    # a row with too few cells
    "mesh_um,empty_g,full_g\n1000,100,\n500,100,140\n0,100,110\n",   # blank cell
    "mesh_um,empty_g,full_g\n1000,100,abc\n500,100,140\n0,100,110\n",  # not a number
])
def test_malformed_sieve_csv_is_rejected(bad_csv):
    with pytest.raises(ValueError):
        call("/api/read_sieve_csv", {"text": bad_csv})


def test_good_sieve_csv_is_read():
    answer = call("/api/read_sieve_csv", {"text": SIEVE_CSV})
    assert answer["rows"][0] == ["1000", "100", "110"]


def test_trailing_commas_are_tolerated_or_rejected_clearly():
    text = "mesh_um,empty_g,full_g,\n1000,100,110,\n500,100,140,\n250,100,140,\n0,100,110,\n"
    try:
        call("/api/read_sieve_csv", {"text": text})
    except ValueError as error:
        assert str(error)  # a readable message, not a crash


# ----- Rule 3: sieve table -----

@pytest.mark.parametrize("rows, reason", [
    ([["0", "100", "110"]], "too few sieves"),
    ([["1000", "100", "90"], ["500", "100", "140"], ["0", "100", "110"]], "sieve lighter than empty"),
    ([["500", "100", "110"], ["500", "100", "140"], ["0", "100", "110"]], "same mesh size twice"),
    ([["1000", "100", "100"], ["500", "100", "100"], ["0", "100", "100"]], "no powder at all"),
    ([["1000", "100", "110"], ["500", "100", "140"], ["250", "100", "110"]], "pan missing"),
])
def test_impossible_sieve_tables_are_rejected(rows, reason):
    with pytest.raises(ValueError):
        call("/api/sieve", {"rows": rows})


@pytest.mark.parametrize("payload", [
    {"rows": [["1000", "100", "110"], ["500", "100", "140"], ["0", "100", "110"]], "x_max_um": "500"},
    {"rows": [["1000", "100", "110"], ["500", "100", "140"], ["0", "100", "110"]], "interp_mode": "cubic"},
    {"rows": "not a table"},
    {},
])
def test_bad_sieve_requests_are_rejected(payload):
    with pytest.raises(ValueError):
        call("/api/sieve", payload)
