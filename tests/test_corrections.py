# ===== TESTS OF THE CORRECTIONS =====
# WHAT: Makes sure that the corrected mistakes do not come back (e.g. "1.600" µm, effect of A²).
# CHECKS: sieve.py, api.py, doe/plots.py, doe/data_input.py and the limits written in the page.
"""Tests for the corrections of 2026-12-31: thousands point, flow columns, squared terms, line endings, base height."""

import re

import pytest

from helpers import REPO_DIR, call, sample_text
from powder_tool.flowability import COMPARE_FLOW_COLUMNS, MAX_FLOW_BATCHES, MAX_FLOW_RUNS

TWO_FACTORS = [
    {"name": "A1", "type": "numeric", "low": 0, "high": 2},
    {"name": "B1", "type": "numeric", "low": 0, "high": 2},
]


# ----- "1.600" µm is not 1.6 µm -----

@pytest.mark.parametrize("mesh", ["1.600", "1,600", "1.000"])
def test_mesh_size_with_a_thousands_point_is_refused(mesh):
    with pytest.raises(ValueError, match="without a thousands separator"):
        call("/api/sieve", {"rows": [[mesh, "100", "110"], ["0", "100", "160"]]})
    with pytest.raises(ValueError, match="without a thousands separator"):
        call("/api/read_sieve_csv", {"text": f"mesh_um;empty_g;full_g\n{mesh};100;110\n0;100;160\n"})


def test_x_max_with_a_thousands_point_is_refused():
    with pytest.raises(ValueError, match="Write 2000 without"):
        call("/api/sieve", {"rows": [["1", "100", "110"], ["0", "100", "160"]], "x_max_um": "2.000"})


@pytest.mark.parametrize("mesh, value", [("125.000", 125), ("1600", 1600), ("1600.000", 1600), ("62.5", 62.5), ("1.6", 1.6)])
def test_other_mesh_sizes_are_read_as_before(mesh, value):
    answer = call("/api/sieve", {"rows": [[mesh, "100.000", "101.600"], ["0", "100", "160"]]})
    assert float(answer["table_rows"][0][1]) == value
    assert float(answer["table_rows"][0][4]) == 1.6          # a weight of 101.600 g stays 101.6 g


# ----- Flowability columns survive the way through the Sieve Analysis tab -----

def test_flow_columns_of_a_sieve_file_are_returned():
    answer = call("/api/read_sieve_csv", {"text": sample_text("dummy_batch_A.csv")})
    assert answer["flow_columns"] == {
        "powder_mass_g": "25", "v0_ml": "50", "vf_ml": "42", "aor_height_mm": "18", "aor_diameter_mm": "60",
    }


# ----- Design of Experiments -----

def test_effect_of_a_squared_term_is_the_change_from_the_middle_to_the_edge():
    design = {"factors": TWO_FACTORS, "design_type": "3k", "center_points": 0, "replicates": 2, "seed": 1}
    runs = call("/api/doe_design", design)["runs"]
    # y = 10 + 3 A + 4 A²; the two replicates differ by +0.1 and -0.1
    values = [{
        "run_order": run["run_order"], "factors": run["real"],
        "responses": {"Y": 10 + 3 * run["coded"][0] + 4 * run["coded"][0] ** 2 + (0.1 if run["replicate"] == 1 else -0.1)},
    } for run in runs]
    result = call("/api/doe_analyze", {"design": design, "source": "values", "values": values})["results"][0]
    pareto = result["plots"]["pareto"]
    effects = dict(zip(pareto["terms"], pareto["effects"]))
    assert effects["A²"] == pytest.approx(4.0)        # coded 0 to 1
    assert effects["A"] == pytest.approx(6.0)         # coded -1 to +1
    assert "middle to the edge" in pareto["note"]


@pytest.mark.parametrize("line_end", ["\n", "\r\n", "\r"])
def test_values_csv_is_read_with_every_line_ending(line_end):
    design = {"factors": TWO_FACTORS, "design_type": "2k", "center_points": 0, "replicates": 1, "seed": 1}
    text = line_end.join(["A1;B1;Y", "0;0;1", "2;0;2", "0;2;3", "2;2;5", ""])
    answer = call("/api/doe_analyze", {"design": design, "source": "values", "values_csv": text})
    assert answer["results"][0]["n"] == 4


def test_base_height_counts_in_the_sieve_table_of_a_plan():
    design = {"factors": TWO_FACTORS, "design_type": "2k", "center_points": 0, "replicates": 1, "seed": 1}
    runs = call("/api/doe_design", design)["runs"]

    def angles(height, base):
        extra = {"aor_height_mm": height, "aor_diameter_mm": "100", **({"aor_base_height_mm": base} if base else {})}
        rows = [{"run_order": run["run_order"], "full": ["110", "160"], "extra": extra} for run in runs]
        answer = call("/api/doe_analyze", {
            "design": design, "source": "sieve_table", "responses": ["aor"],
            "sieve_table": {"mesh": ["500", "0"], "empty": ["100", "100"], "rows": rows},
        })
        return [item["responses"]["aor"] for item in answer["assignment"]]

    assert angles("70", "20") == angles("50", "") == [pytest.approx(45.0)] * 4


# ----- Page and calculation agree -----

# Compares the numbers in app.js, index.html and doe.js with those in flowability.py.
def test_page_and_calculation_use_the_same_flowability_limits_and_columns():
    app = (REPO_DIR / "web" / "app.js").read_text(encoding="utf-8")
    page = (REPO_DIR / "web" / "index.html").read_text(encoding="utf-8")
    doe = (REPO_DIR / "web" / "doe.js").read_text(encoding="utf-8")
    assert f"const MAX_FLOW_BATCHES = {MAX_FLOW_BATCHES};" in app
    assert f"up to {MAX_FLOW_BATCHES} batches, {MAX_FLOW_RUNS} runs each" in page
    columns = re.search(r"var FLOW_COLS = \[(.*?)\]", doe).group(1)
    assert set(re.findall(r'"(\w+)"', columns)) == set(COMPARE_FLOW_COLUMNS)
