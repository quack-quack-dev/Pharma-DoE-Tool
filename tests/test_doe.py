# ===== TESTS OF THE DESIGN OF EXPERIMENTS =====
# WHAT: Recalculates a published example of the FDA and compares F values and design space.
# CHECKS: powder_tool/doe/.
"""
Checks the DoE part with a published example. Run from the project folder with: pytest

Source: FDA (2012), Quality by Design for ANDAs: An Example for Immediate-Release Dosage Forms,
Table 22 (measured values), Table 24 (ANOVA for dissolution) and Figure 18 (overlay plot).
"""

import base64
import io
import json
import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from powder_tool.doe import run_doe_analyze, run_doe_design  # noqa: E402

DESIGN = {
    "factors": [
        {"name": "PSD d90", "unit": "µm", "type": "numeric", "low": 10, "high": 30},
        {"name": "Disintegrant", "unit": "%", "type": "numeric", "low": 1, "high": 5},
        {"name": "MCC", "unit": "%", "type": "numeric", "low": 33.3, "high": 66.7},
    ],
    "design_type": "2k", "center_points": 3, "replicates": 1, "randomize": False, "seed": 1,
    "responses": [], "model": {"main": True, "two_way": True},
}
SETTINGS = [(a, b, c) for c in (33.3, 66.7) for b in (1, 5) for a in (10, 30)] + [(20, 3, 50)] * 3
DISSOLUTION = [99.5, 77.0, 98.7, 86.0, 99.0, 76.0, 99.0, 84.0, 91.0, 89.4, 92.0]
FFC = [6.16, 8.46, 6.09, 8.46, 4.97, 7.56, 4.77, 7.25, 6.62, 6.66, 6.46]


def analyze(**extra):
    values = [{"run_order": None, "factors": list(s), "responses": {"Dissolution": d, "ffc": f}, "label": f"Run {i}"}
              for i, (s, d, f) in enumerate(zip(SETTINGS, DISSOLUTION, FFC), 1)]
    return run_doe_analyze({
        "design": DESIGN, "source": "values", "responses": ["Dissolution", "ffc"], "values": values,
        "terms": {"Dissolution": ["A", "B", "AB"], "ffc": ["A", "C"]},
        "include_curvature": {"Dissolution": False, "ffc": False}, **extra})


def test_plan_has_eight_corners_and_three_center_points():
    answer = run_doe_design(DESIGN)
    assert answer["ok"]
    json.dumps(answer, allow_nan=False)      # the server can send it
    assert len(answer["runs"]) == 11


# The F values must agree with the published table to within 0.01.
def test_anova_matches_fda_table_24():
    anova = analyze()["results"][0]["fit"]["anova"]
    f_values = {row["source"]: row["F"] for row in anova["terms"]}
    assert f_values == pytest.approx({"A": 595.19, "B": 29.15, "AB": 35.19}, abs=0.01)
    assert anova["lack_of_fit"]["p"] == pytest.approx(0.7618, abs=1e-4)
    assert anova["total"]["ss"] == pytest.approx(750.07, abs=0.01)


# The allowed area at the lower edge must match the published figure.
def test_overlay_matches_fda_figure_18():
    overlay = analyze(overlay={"x": 0, "y": 1, "hold": ["20", "3", "50"], "safe": False,
                               "limits": {"Dissolution": {"min": "80"}, "ffc": {"min": "6"}}})["overlay"]
    assert "error" not in overlay
    green = [x for x, margin in zip(overlay["x"], overlay["total"][0]) if margin >= 0]     # lower edge: 1 % disintegrant
    assert green[0] == pytest.approx(14.4, abs=0.3)
    assert green[-1] == pytest.approx(27.1, abs=0.3)


def test_answer_is_complete():
    answer = analyze()
    json.dumps(answer, allow_nan=False)
    assert set(answer["results"][0]["png"]) >= {"pareto", "main_effects", "interactions", "residuals", "contour"}
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(answer["zip"]))) as z:
        assert z.testzip() is None and "results.json" in z.namelist()


def test_wrong_input_gives_a_clear_error():
    with pytest.raises(ValueError):
        run_doe_design({**DESIGN, "factors": DESIGN["factors"][:1]})
