"""
Validation of the DoE calculations against independent software and published examples.

Run it from the project folder:

    pip install scipy statsmodels
    python tests/validate_doe.py

It takes a few seconds, prints the result and writes it to doe_validation_report.txt.
scipy and statsmodels are only needed for this check. The tool itself does not use them,
and `pytest` does not run this file.

What is compared:
    1. p-value functions of the tool            with scipy
    2. randomly generated experiments           with statsmodels (ordinary least squares)
    3. three examples from the textbook         with the printed values
    4. the FDA example                          with the printed ANOVA table

Sources:
    Montgomery, Design and Analysis of Experiments, Ch. 6 (2^2, 2^3 and 2^2 with center points)
    FDA (2012), Quality by Design for ANDAs: An Example for Immediate-Release Dosage Forms, Tables 22 and 24
"""

from __future__ import annotations

from datetime import datetime
from itertools import combinations
from pathlib import Path
import platform
import sys

import numpy as np

try:
    import scipy
    from scipy import stats
    import statsmodels
    import statsmodels.api as sm
except ImportError:
    sys.exit("This check needs two extra packages. Install them with:  pip install scipy statsmodels")

PROJECT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_DIR))
from powder_tool.doe.core import (  # noqa: E402
    doe_build_design, doe_f_sf, doe_fit, doe_predict, doe_shapiro_p, doe_t_ppf, doe_t_sf,
)

SEED = 11                 # same seed = same random experiments on every computer
RANDOM_DESIGNS = 400
TOLERANCE = 1e-6          # largest accepted difference between the tool and scipy / statsmodels
REPORT_FILE = PROJECT_DIR / "doe_validation_report.txt"

report: list[str] = []
failures: list[str] = []


def say(text: str = "") -> None:
    print(text)
    report.append(text)


def check(name: str, difference: float, limit: float = TOLERANCE) -> None:
    """Writes one line of the report. NaN counts as a failure."""
    passed = bool(difference <= limit)
    if not passed:
        failures.append(name)
    say(f"  {'PASS' if passed else 'FAIL'}  {name:<42} largest difference {difference:.1e}")


def relative(value: float, reference: float) -> float:
    return abs(value - reference) / max(abs(reference), 1e-9)


# ----- 1. p-value functions -----

def check_distributions(rng) -> None:
    say("1. p-value functions compared with scipy")
    worst = {"F distribution": 0.0, "t distribution": 0.0, "t quantiles": 0.0, "Shapiro-Wilk test": 0.0}
    for _ in range(4000):
        df1, df2 = (int(v) for v in rng.integers(1, 40, 2))
        f_value, t_value = 10 ** rng.uniform(-3, 3), rng.normal() * 5
        worst["F distribution"] = max(worst["F distribution"], abs(doe_f_sf(f_value, df1, df2) - stats.f.sf(f_value, df1, df2)))
        worst["t distribution"] = max(worst["t distribution"], abs(doe_t_sf(t_value, df2) - stats.t.sf(t_value, df2)))
    for number in range(800):
        df, q = int(rng.integers(1, 60)), rng.uniform(0.5, 0.9999)
        worst["t quantiles"] = max(worst["t quantiles"], relative(doe_t_ppf(q, df), stats.t.ppf(q, df)))
        size = int(rng.integers(5, 60))
        sample = (rng.normal(size=size), rng.exponential(size=size), rng.uniform(size=size))[number % 3]
        worst["Shapiro-Wilk test"] = max(worst["Shapiro-Wilk test"], abs(doe_shapiro_p(sample) - stats.shapiro(sample).pvalue))
    for name, difference in worst.items():
        check(name, difference)


# ----- 2. random experiments -----

def random_experiment(rng) -> tuple[np.ndarray, np.ndarray, list, list[int]]:
    """Returns (coded settings, results, model terms, indices of the numeric factors) of one invented experiment."""
    k = int(rng.integers(2, 5))
    three_levels = k < 4 and rng.random() < 0.4
    categorical = not three_levels and rng.random() < 0.4
    factors = [{"name": f"F{i}", "type": "numeric", "low": float(rng.uniform(1, 5)), "high": float(rng.uniform(6, 20))}
               for i in range(k)]
    if categorical:
        factors[1] = {"name": "F1", "type": "categorical", "levels": ["x", "y"]}
    plan = doe_build_design({
        "factors": factors, "design_type": "3k" if three_levels else "2k", "seed": 1,
        "center_points": 0 if three_levels else int(rng.integers(0, 4)), "replicates": int(rng.integers(1, 3)),
    })
    coded = np.array([run["coded"] for run in plan["runs"]], dtype=float)
    if rng.random() < 0.3:      # now and then one run failed
        coded = np.delete(coded, rng.integers(len(coded)), axis=0)
    results = 50 + coded @ rng.normal(0, 3, k) + 3 * coded[:, 0] * coded[:, 1] + rng.normal(0, 1, len(coded))

    # A term is a tuple of exponents: (1, 1, 0) = AB, (2, 0, 0) = A squared
    terms = [tuple(int(i == j) for j in range(k)) for i in range(k)]
    terms += [tuple(int(j in pair) for j in range(k)) for pair in combinations(range(k), 2)]
    if three_levels:
        terms += [tuple(2 * int(i == j) for j in range(k)) for i in range(k)]
    return coded, results, terms, [i for i, f in enumerate(factors) if f["type"] == "numeric"]


def model_matrix(coded: np.ndarray, terms: list, center: np.ndarray | None) -> np.ndarray:
    """Built here from scratch, so that a mistake in the tool's own matrix would be noticed."""
    columns = [np.ones(len(coded))] + [np.prod(coded ** np.array(term), axis=1) for term in terms]
    if center is not None:
        columns.append(center)
    return np.column_stack(columns)


def pure_error_of(coded: np.ndarray, results: np.ndarray) -> tuple[float, int]:
    """Scatter within the groups of equal settings: (sum of squares, degrees of freedom)."""
    _, group = np.unique(np.round(coded, 6) + 0.0, axis=0, return_inverse=True)
    group = np.ravel(group)
    ss = sum(((results[group == g] - results[group == g].mean()) ** 2).sum() for g in range(group.max() + 1))
    return ss, len(results) - (group.max() + 1)


def curvature_test(coded: np.ndarray, results: np.ndarray, center: np.ndarray) -> tuple[float, float]:
    """F and p of the curvature test: mean of the corner points against mean of the center points."""
    # Source: Montgomery (2017), Eq. 6.30
    n_f, n_c = (~center).sum(), center.sum()
    ss = n_f * n_c * (results[~center].mean() - results[center].mean()) ** 2 / (n_f + n_c)
    pure_error, df_pure = pure_error_of(coded, results)
    f_value = ss / (pure_error / df_pure)
    return f_value, stats.f.sf(f_value, 1, df_pure)


def lack_of_fit(coded: np.ndarray, results: np.ndarray, reference) -> tuple[float, float]:
    """F and p of the lack-of-fit test."""
    pure_error, df_pure = pure_error_of(coded, results)
    df_lack = reference.df_resid - df_pure
    f_value = ((reference.ssr - pure_error) / df_lack) / (pure_error / df_pure)
    return f_value, stats.f.sf(f_value, df_lack, df_pure)


def check_random_experiments(rng) -> None:
    say(f"2. {RANDOM_DESIGNS} random experiments compared with statsmodels")
    worst = {name: 0.0 for name in (
        "Coefficients", "Sums of squares (Type III)", "F values", "p-values", "R² and adjusted R²",
        "PRESS (predicted R²)", "Lack-of-fit test", "Curvature test", "Predictions", "Confidence intervals", "Prediction intervals")}

    def note(name: str, difference: float) -> None:
        worst[name] = max(worst[name], float(difference)) if np.isfinite(difference) else np.inf

    compared, left_out, with_center = 0, 0, 0
    for _ in range(RANDOM_DESIGNS):
        coded, results, terms, numeric = random_experiment(rng)
        # Half of the experiments with center points are fitted with the curvature term (CtPt), as the tool does at the start
        center = (np.abs(coded[:, numeric]).sum(axis=1) < 1e-9).astype(float)
        three_levels = any(max(term) == 2 for term in terms)
        if three_levels or not 0 < center.sum() < len(center) or rng.random() < 0.5:
            center = None
        X = model_matrix(coded, terms, center)
        # Without a run left over for the error, or with terms that cannot be told apart, there are no F and p values
        if len(results) <= X.shape[1] or np.linalg.matrix_rank(X) < X.shape[1]:
            left_out += 1
            continue
        fit = doe_fit(coded, results, terms, center_flags=None if center is None else center > 0)
        with_center += center is not None
        reference = sm.OLS(results, X).fit()
        compared += 1

        for row, value in zip(fit["coefficients"], reference.params):
            note("Coefficients", abs(row["coef"] - value))
        for j, row in enumerate(fit["anova"]["terms"], start=1):
            # Type III sum of squares: how much the error grows when this term is left out
            ss = sm.OLS(results, np.delete(X, j, axis=1)).fit().ssr - reference.ssr
            note("Sums of squares (Type III)", abs(row["ss"] - ss) / max(ss, 1.0))
            note("F values", abs(row["F"] - reference.tvalues[j] ** 2) / max(reference.tvalues[j] ** 2, 1.0))
            note("p-values", abs(row["p"] - reference.pvalues[j]))
        note("R² and adjusted R²", max(abs(fit["r2"] - reference.rsquared), abs(fit["r2_adj"] - reference.rsquared_adj)))
        curvature = fit["curvature"]
        if curvature is not None and curvature["tested_against"] == "pure error" and curvature["F"] is not None:
            f_value, p_value = curvature_test(coded, results, center > 0)
            note("Curvature test", max(abs(curvature["F"] - f_value) / max(f_value, 1.0), abs(curvature["p"] - p_value)))
        leverage = reference.get_influence().hat_matrix_diag
        if fit["press"] is not None and leverage.max() < 1 - 1e-6:
            note("PRESS (predicted R²)", relative(fit["press"], ((reference.resid / (1 - leverage)) ** 2).sum()))
        if fit["anova"]["lack_of_fit"] and fit["anova"]["lack_of_fit"]["F"] is not None:
            f_value, p_value = lack_of_fit(coded, results, reference)
            note("Lack-of-fit test", max(relative(fit["anova"]["lack_of_fit"]["F"], f_value), abs(fit["anova"]["lack_of_fit"]["p"] - p_value)))

        point = np.full((1, coded.shape[1]), 0.3)
        expected = reference.get_prediction(model_matrix(point, terms, None if center is None else np.zeros(1)))
        predicted = doe_predict(fit, point[0])
        note("Predictions", abs(predicted["fit"] - expected.predicted_mean[0]))
        note("Confidence intervals", np.abs(np.array(predicted["ci"]) - expected.conf_int(alpha=0.05)[0]).max())
        note("Prediction intervals", np.abs(np.array(predicted["pi"]) - expected.conf_int(obs=True, alpha=0.05)[0]).max())

    say(f"  compared: {compared}, left out: {left_out} (no run left over for the error, or terms that cannot be told apart)")
    say(f"  of these with the curvature term (center points): {with_center}")
    if compared < RANDOM_DESIGNS // 2:
        failures.append("too few random experiments compared")
    for name, difference in worst.items():
        check(name, difference)


# ----- 3. and 4. published examples -----

def corners(k: int) -> list[tuple]:
    """Standard order of a 2^k design: the first factor changes fastest."""
    return [tuple(1 if number >> i & 1 else -1 for i in range(k)) for number in range(2 ** k)]


def check_published(title: str, settings: list, results: list, terms: list, printed: dict, curvature: bool = False) -> None:
    """`printed` = {term: (F, p)} as printed in the source; its own rounding decides the accepted difference."""
    center = np.array([not any(row) for row in settings])
    fit = doe_fit(np.array(settings, dtype=float), np.array(results, dtype=float), terms, center_flags=center if curvature else None)
    rows = {row["source"]: row for row in fit["anova"]["terms"]}
    good, parts = True, []
    for name, (f_printed, p_printed) in printed.items():
        f_value, p_value = rows[name]["F"], rows[name]["p"]
        # 0.1 %: Montgomery rounds intermediate values (prints 53.15 where the exact value is 53.19)
        good = good and abs(f_value - f_printed) <= max(0.006, 0.0015 * f_printed) and (p_printed is None or abs(p_value - p_printed) <= 0.0003)
        parts.append(f"{name}: F = {f_value:.2f} ({f_printed:g})")
    if not good:
        failures.append(title)
    say(f"  {'PASS' if good else 'FAIL'}  {title}")
    say(f"        tool (printed):  {',  '.join(parts)}")


def check_published_examples() -> None:
    A, B, AB = (1, 0), (0, 1), (1, 1)
    say("3. Montgomery, Design and Analysis of Experiments, Ch. 6")
    check_published("2^2 design, chemical process", corners(2) * 3, [28, 36, 18, 31, 25, 32, 19, 30, 27, 32, 23, 29],
                    [A, B, AB], {"A": (53.15, 0.0001), "B": (19.13, 0.0024), "AB": (2.13, 0.1826)})
    check_published("2^3 design, plasma etching", corners(3) * 2,
                    [550, 669, 633, 642, 1037, 749, 1075, 729, 604, 650, 601, 635, 1052, 868, 1063, 860],
                    [(1, 0, 0), (0, 1, 0), (0, 0, 1), (1, 1, 0), (1, 0, 1), (0, 1, 1), (1, 1, 1)],
                    {"A": (18.34, 0.0027), "B": (0.10, 0.7639), "C": (166.41, None), "AB": (1.10, 0.3252),
                     "AC": (41.91, 0.0002), "BC": (0.01, 0.9308), "ABC": (0.06, 0.8186)})
    check_published("2^2 design with 5 center points", corners(2) + [(0, 0)] * 5,
                    [39.3, 40.9, 40.0, 41.5, 40.3, 40.5, 40.7, 40.2, 40.6], [A, B, AB],
                    {"A": (55.87, 0.0017), "B": (9.83, 0.0350), "AB": (0.06, 0.8213), "CtPt": (0.063, 0.8137)}, curvature=True)
    say()
    say("4. FDA (2012), Quality by Design for ANDAs, Table 24 (dissolution)")
    check_published("2^3 design with 3 center points", corners(3) + [(0, 0, 0)] * 3,
                    [99.5, 77.0, 98.7, 86.0, 99.0, 76.0, 99.0, 84.0, 91.0, 89.4, 92.0],
                    [(1, 0, 0), (0, 1, 0), (1, 1, 0)], {"A": (595.19, None), "B": (29.15, 0.0010), "AB": (35.19, 0.0006)})


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")     # older Windows consoles cannot show every character
    say("Validation of the DoE calculations - Group 5 Powder Characterization Tool")
    say(f"{datetime.now():%Y-%m-%d %H:%M} | Python {platform.python_version()} on {platform.system()} | numpy {np.__version__} | "
        f"scipy {scipy.__version__} | statsmodels {statsmodels.__version__} | seed {SEED}")
    say(f"PASS = difference to scipy / statsmodels of at most {TOLERANCE:g}; published values: equal apart from their rounding")
    say()
    rng = np.random.default_rng(SEED)
    check_distributions(rng)
    say()
    check_random_experiments(rng)
    say()
    check_published_examples()
    say()
    say("RESULT: all checks passed." if not failures else f"RESULT: {len(failures)} check(s) FAILED: {', '.join(failures)}")
    REPORT_FILE.write_text("\n".join(report) + "\n", encoding="utf-8")
    print(f"\nReport written to {REPORT_FILE.name}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
