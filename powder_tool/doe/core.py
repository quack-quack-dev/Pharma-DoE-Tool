# ===== DOE CORE: EXPERIMENTAL PLAN AND STATISTICS =====
# WHAT: Creates the experimental plan and calculates effects, regression and analysis of variance (ANOVA).
# Factor = quantity you set (e.g. amount of water). Response = measured result (e.g. D50).
# USED BY: doe/api.py, doe/analysis.py, doe/data_input.py, doe/helpers.py, doe/plots.py.
# MAIN FUNCTIONS: doe_build_design(), doe_code_value(), doe_fit(), doe_predict().
"""DoE plan, coding, model terms, least squares, ANOVA and built-in F / t distributions."""

from __future__ import annotations

import math
import re

import numpy as np
import pandas as pd

from ..numeric import (
    parse_finite_float,
)


# =============================================================================
# MODULE E: DESIGN OF EXPERIMENTS (DoE) — PLAN GENERATION & STATISTICAL ANALYSIS
# Sources:
#   - Montgomery, D. C. (2017) Design and Analysis of Experiments, 9th ed., Wiley:
#     Ch. 6 (2^k factorial designs, effects, center points, single-df curvature test),
#     Ch. 9 (3^k designs), Ch. 10 (regression, adjusted sums of squares, lack of fit, PRESS)
#   - Box, G. E. P.; Hunter, J. S.; Hunter, W. G. (2005) Statistics for Experimenters, 2nd ed.
#   - Lenth, R. V. (1989) Quick and easy analysis of unreplicated factorials.
#     Technometrics 31, 469-473 (pseudo standard error, margin of error)
# Separation of concerns: the functions of this module never know factor *names*.
# They work on factor indices, coded levels (-1 / 0 / +1) and response vectors only.
# Names, units and response labels are attached in the API adapters (Module E2).
# =============================================================================

# ===== FIXED LIMITS OF THE PLAN =====
# 2 to 5 factors, at most 5 center points, 3 replicates and 100 runs.
# Group 5 specification: 2 to 5 factors, 0-5 center points, 1-3 replicates
DOE_MIN_FACTORS = 2
DOE_MAX_FACTORS = 5
DOE_MAX_CENTER_POINTS = 5
DOE_MAX_REPLICATES = 3
# Group 5 specification: maximum number of runs of one DoE plan (2^5 + center
# points with 2 replicates, 3^4 grids); the Compare tab keeps its own MAX_BATCH_FILES limit
MAX_DOE_RUNS = 100
DOE_DESIGN_TYPES = ("2k", "3k")
# Runs above this count get a "large workload" hint
DOE_RUN_HINT = 32
# Significance level: a p-value below 0.05 counts as "statistically significant".
# Source: Montgomery (2017), Ch. 2 — conventional significance level alpha = 0.05
DOE_ALPHA = 0.05
# Term labels A, B, C, D, E (factor order = order in the plan description)
DOE_TERM_LETTERS = "ABCDE"
# Tolerance in coded units for "same setting" (pure error groups, center detection, run matching)
DOE_CODE_TOL = 1e-6
# Characters not allowed in factor names (they would break CSV headers / column names)
_DOE_NAME_FORBIDDEN = re.compile(r"[,;\"\n\r\t]")
# Results that the tool itself can calculate from sieve and flow data.
# Source: Ph. Eur. 2.9.38 / ISO 9276-1 / Ph. Eur. 2.9.36 — responses the tool already computes
DOE_RESPONSES = (
    ("d10", "D10", "µm"),
    ("d50", "D50", "µm"),
    ("d90", "D90", "µm"),
    ("span", "Span (D90 - D10)", "µm"),
    ("relative_span", "Relative span", "-"),
    ("carr", "Carr index", "%"),
    ("hausner", "Hausner ratio", "-"),
    ("aor", "Angle of repose", "°"),
)


# -----------------------------------------------------------------------------
# p-values without extra packages: F, t and Shapiro-Wilk with the Python standard library only.
# Every p-value is an area under a distribution curve to the right of the test value. For the F and
# the t distribution this area is a regularized incomplete beta function I_x(a, b).
# Sources: Press et al., Numerical Recipes, Ch. 6.4 (continued fraction, modified Lentz method);
# Abramowitz & Stegun 26.5.27 / 26.6.2 (t and F as incomplete beta); Royston (1995), AS R94.
# -----------------------------------------------------------------------------

# ===== CALCULATE P-VALUES (WITHOUT THE EXTRA PACKAGE SCIPY) =====
# p-value = probability of seeing an effect at least this large purely by chance.
# This function is the mathematical building block for the F and t distribution.
def _beta_inc(a: float, b: float, x: float) -> float:
    """Regularized incomplete beta function I_x(a, b) = area from 0 to x under the beta density."""
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    if x > (a + 1.0) / (a + b + 2.0):          # the continued fraction converges fast only on this side
        return 1.0 - _beta_inc(b, a, 1.0 - x)
    front = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log1p(-x))
    tiny = 1e-300
    c, d = 1.0, 1.0 - (a + b) * x / (a + 1.0)
    d = 1.0 / (d if abs(d) > tiny else tiny)
    h = d
    for m in range(1, 1000):
        for num in (m * (b - m) * x / ((a + 2 * m - 1.0) * (a + 2 * m)),
                    -(a + m) * (a + b + m) * x / ((a + 2 * m) * (a + 2 * m + 1.0))):
            d = 1.0 + num * d
            d = 1.0 / (d if abs(d) > tiny else tiny)
            c = 1.0 + num / c
            c = c if abs(c) > tiny else tiny
            h *= c * d
        if abs(c * d - 1.0) < 1e-15:
            break
    return min(1.0, max(0.0, front * h / a))


# INPUT: F value and two degrees of freedom. OUTPUT: p-value of the F test (shown in the ANOVA table).
def doe_f_sf(F: float, df1: float, df2: float) -> float:
    """p-value of an F-test: area under the F(df1, df2) curve to the right of F."""
    return 1.0 if F <= 0.0 else _beta_inc(df2 / 2.0, df1 / 2.0, df2 / (df2 + df1 * F))


# OUTPUT: area to the right of t in the t distribution; times 2 gives the two-sided p-value.
def doe_t_sf(t: float, df: float) -> float:
    """Area under the t(df) curve to the right of t (multiply by 2 for a two-sided p-value)."""
    tail = 0.5 * _beta_inc(df / 2.0, 0.5, df / (df + t * t))
    return tail if t >= 0.0 else 1.0 - tail


# The other direction: OUTPUT: the t value for a probability (for confidence intervals).
# It is found by halving the search range again and again.
def doe_t_ppf(q: float, df: float) -> float:
    """t-value with the area q to its left; found by bisection because the area only grows with t."""
    if q < 0.5:
        return -doe_t_ppf(1.0 - q, df)
    lo, hi = 0.0, 1.0
    while doe_t_sf(hi, df) > 1.0 - q and hi < 1e300:
        hi *= 2.0
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        if mid in (lo, hi):
            break
        lo, hi = (mid, hi) if doe_t_sf(mid, df) > 1.0 - q else (lo, mid)
    return 0.5 * (lo + hi)


# OUTPUT: correlation of two series of numbers and p-value. Used when checking the assumptions.
def doe_corr_test(x, y, ranks: bool = False) -> tuple[float, float]:
    """Pearson (or, with ranks=True, Spearman) correlation and its two-sided p-value (t-test, n - 2 df)."""
    a, b = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    if ranks:
        a, b = (pd.Series(v).rank().to_numpy(dtype=float) for v in (a, b))
    r = float(np.corrcoef(a, b)[0, 1])
    r = max(-1.0, min(1.0, r))
    df = len(a) - 2
    if 1.0 - r * r < 1e-15:
        return r, 0.0
    return r, 2.0 * doe_t_sf(abs(r) * math.sqrt(df / (1.0 - r * r)), df)


# OUTPUT: p-value of the Shapiro-Wilk test. Question: are the deviations normally distributed?
# The many numbers in the code are published approximation constants (Royston), nothing of our own.
def doe_shapiro_p(values) -> float:
    """
    p-value of the Shapiro-Wilk test for normality (4 <= n <= 2000), Royston's algorithm AS R94:
    W compares the ordered values with the values expected for a normal distribution (W = 1: perfect).
    """
    from statistics import NormalDist
    norm = NormalDist()
    x = np.sort(np.asarray(values, dtype=float))
    n = len(x)
    m = np.array([norm.inv_cdf((i - 0.375) / (n + 0.25)) for i in range(1, n + 1)])
    ssm, u = float(m @ m), 1.0 / math.sqrt(n)
    c = m / math.sqrt(ssm)
    a = np.zeros(n)
    a_n = c[-1] + 0.221157 * u - 0.147981 * u**2 - 2.071190 * u**3 + 4.434685 * u**4 - 2.706056 * u**5
    if n > 5:
        a_n1 = c[-2] + 0.042981 * u - 0.293762 * u**2 - 1.752461 * u**3 + 5.682633 * u**4 - 3.582633 * u**5
        phi = (ssm - 2.0 * m[-1] ** 2 - 2.0 * m[-2] ** 2) / (1.0 - 2.0 * a_n**2 - 2.0 * a_n1**2)
        a[2:-2] = m[2:-2] / math.sqrt(phi)
        a[-2], a[1] = a_n1, -a_n1
    else:
        phi = (ssm - 2.0 * m[-1] ** 2) / (1.0 - 2.0 * a_n**2)
        a[1:-1] = m[1:-1] / math.sqrt(phi)
    a[-1], a[0] = a_n, -a_n
    w = float(a @ x) ** 2 / float(np.sum((x - x.mean()) ** 2))
    if w >= 1.0:
        return 1.0
    y = math.log(1.0 - w)
    if n <= 11:
        gamma = 0.459 * n - 2.273
        if y >= gamma:
            return 0.0
        y = -math.log(gamma - y)
        mu = 0.5440 - 0.39978 * n + 0.025054 * n**2 - 0.0006714 * n**3
        sigma = math.exp(1.3822 - 0.77857 * n + 0.062767 * n**2 - 0.0020322 * n**3)
    else:
        ln = math.log(n)
        mu = -1.5861 - 0.31082 * ln - 0.083751 * ln**2 + 0.0038915 * ln**3
        sigma = math.exp(-0.4803 - 0.082676 * ln + 0.0030302 * ln**2)
    return 1.0 - norm.cdf((y - mu) / sigma)


# Reads a whole number and checks the allowed range (e.g. center points 0 to 5).
def _doe_int(value, label: str, lo: int, hi: int) -> int:
    """Parses an integer setting strictly within [lo, hi]."""
    num = parse_finite_float(value, label)
    if num != int(num):
        raise ValueError(f"{label} must be a whole number (received {value!r}).")
    num = int(num)
    if not lo <= num <= hi:
        raise ValueError(f"{label} must be between {lo} and {hi} (received {num}).")
    return num


# ===== STEP 1 IN THE DOE TAB: CHECK THE FACTORS =====
# INPUT: list of factors (name, unit, type, low, high) and type of plan. OUTPUT: checked factors.
# numeric = number (e.g. 90 to 110 g), categorical = two variants (e.g. PVP or HPMC).
def doe_validate_factors(raw_factors, design_type: str) -> list[dict]:
    """
    Validates the user-defined factor list of a plan description and returns normalized
    factor dicts. Numeric factors: low < (mid) < high; coding uses the arithmetic centre
    c = (low + high) / 2 and the half range h = (high - low) / 2. Categorical factors have
    exactly two levels, coded -1 (first level) and +1 (second level).
    """
    if design_type not in DOE_DESIGN_TYPES:
        raise ValueError(f"Unknown design type {design_type!r}. Expected '2k' or '3k'.")
    if not isinstance(raw_factors, list):
        raise ValueError("'factors' must be a list of factor definitions.")
    if not DOE_MIN_FACTORS <= len(raw_factors) <= DOE_MAX_FACTORS:
        raise ValueError(
            f"A plan needs {DOE_MIN_FACTORS} to {DOE_MAX_FACTORS} factors (received {len(raw_factors)})."
        )
    factors: list[dict] = []
    seen: set[str] = set()
    for idx, raw in enumerate(raw_factors):
        letter = DOE_TERM_LETTERS[idx]
        if not isinstance(raw, dict):
            raise ValueError(f"Factor {letter}: expected an object with name, type and levels.")
        name = str(raw.get("name", "")).strip()
        if not name:
            raise ValueError(f"Factor {letter}: the name cannot be empty.")
        if len(name) > 40 or _DOE_NAME_FORBIDDEN.search(name):
            raise ValueError(
                f"Factor {letter} ({name!r}): names must be at most 40 characters and must not contain "
                "commas, semicolons, quotes, tabs or line breaks."
            )
        if name.lower() in seen:
            raise ValueError(f"Factor {letter}: the name {name!r} is used twice.")
        seen.add(name.lower())
        unit = str(raw.get("unit", "") or "").strip()[:20]
        ftype = str(raw.get("type", "numeric")).strip().lower()
        fac = {"index": idx, "letter": letter, "name": name, "unit": unit, "type": ftype,
               "column": f"factor_{name}"}
        if ftype == "numeric":
            low = parse_finite_float(raw.get("low"), f"Factor {letter} ({name}) low level")
            high = parse_finite_float(raw.get("high"), f"Factor {letter} ({name}) high level")
            if not low < high:
                raise ValueError(f"Factor {letter} ({name}): the low level must be smaller than the high level.")
            # FORMULA: middle = (low + high) / 2;  half range = (high - low) / 2.
            center = low + (high - low) / 2.0
            half = (high - low) / 2.0
            raw_mid = raw.get("mid")
            if design_type == "3k" and raw_mid is not None and str(raw_mid).strip() != "":
                mid = parse_finite_float(raw_mid, f"Factor {letter} ({name}) middle level")
                if not low < mid < high:
                    raise ValueError(f"Factor {letter} ({name}): the middle level must lie between low and high.")
            else:
                mid = center
            fac.update(low=low, high=high, mid=mid, center=center, half=half)
        elif ftype == "categorical":
            levels = raw.get("levels")
            if not isinstance(levels, list):
                levels = [raw.get("low"), raw.get("high")]
            levels = [str(v if v is not None else "").strip() for v in levels]
            if len(levels) != 2 or not all(levels):
                raise ValueError(f"Factor {letter} ({name}): a categorical factor needs exactly two non-empty levels.")
            if levels[0].lower() == levels[1].lower():
                raise ValueError(f"Factor {letter} ({name}): the two levels must be different.")
            if any(_DOE_NAME_FORBIDDEN.search(v) or len(v) > 40 for v in levels):
                raise ValueError(f"Factor {letter} ({name}): levels must be at most 40 characters without commas, semicolons or quotes.")
            fac.update(levels=levels)
        else:
            raise ValueError(f"Factor {letter} ({name}): type must be 'numeric' or 'categorical'.")
        factors.append(fac)
    if design_type == "3k" and sum(1 for f in factors if f["type"] == "numeric") < 2:
        raise ValueError("A 3^k plan needs at least two numeric factors (at least a 3^2 grid).")
    return factors


# ===== CODE THE FACTORS: REAL VALUE -> -1 / 0 / +1 =====
# FORMULA: coded = (value - middle) / half range.
# MEANING: Only this way can factors with different units (g, min, °C) be compared directly.
# Example: 90 to 110 g -> 90 g = -1, 100 g = 0, 110 g = +1.
def doe_code_value(factor: dict, raw) -> float:
    """Converts one real factor setting into coded units (numeric) or -1/+1 (categorical)."""
    if factor["type"] == "numeric":
        x = parse_finite_float(raw, f"{factor['name']}")
        # Source: Montgomery (2017), Ch. 6/10 — coded = (x - centre) / (half range)
        return (x - factor["center"]) / factor["half"]
    text = str(raw if raw is not None else "").strip().lower()
    for pos, level in enumerate(factor["levels"]):
        if text == level.lower():
            return -1.0 if pos == 0 else 1.0
    raise ValueError(
        f"{factor['name']}: {raw!r} is not one of the levels {factor['levels'][0]!r} / {factor['levels'][1]!r}."
    )


# The other direction: turns -1/0/+1 back into the real setting.
def doe_real_value(factor: dict, coded: float):
    """Converts a coded setting back into the real setting (exact level values where possible)."""
    if factor["type"] == "categorical":
        return factor["levels"][0] if coded < 0 else factor["levels"][1]
    if abs(coded + 1.0) < DOE_CODE_TOL:
        return factor["low"]
    if abs(coded - 1.0) < DOE_CODE_TOL:
        return factor["high"]
    mid_coded = (factor["mid"] - factor["center"]) / factor["half"]
    if abs(coded - mid_coded) < DOE_CODE_TOL:
        return factor["mid"]
    return factor["center"] + coded * factor["half"]


# ===== STEP 2 IN THE DOE TAB: CREATE THE PLAN =====
# FORMULA: runs = 2^k (or 3^k) · replicates + center points, k = number of factors.
# INPUT: description of the plan. OUTPUT: list of all runs with order and settings.
# IN THE APP: plan table after "Create plan".
def doe_build_design(desc: dict) -> dict:
    """
    Builds a full factorial plan (2^k or 3^k) from a plan description:
      {"factors": [...], "design_type": "2k"|"3k", "center_points": 0..5,
       "replicates": 1..3, "seed": int|None, "randomize": bool}
    Standard order: first factor (A) changes fastest (Yates order); replicates repeat the
    factorial/grid points; center points follow at the end. With categorical factors the
    center points are created once per combination of categorical levels (numeric factors
    in the middle). Run order: factorial points randomized with numpy's seeded generator,
    center points spread evenly over the run sequence (start ... middle ... end).
    """
    if not isinstance(desc, dict):
        raise ValueError("Plan description must be an object.")
    design_type = str(desc.get("design_type", "2k")).strip().lower()
    factors = doe_validate_factors(desc.get("factors"), design_type)
    n_center = _doe_int(desc.get("center_points", 3), "Center points", 0, DOE_MAX_CENTER_POINTS)
    replicates = _doe_int(desc.get("replicates", 1), "Replicates", 1, DOE_MAX_REPLICATES)
    randomize = desc.get("randomize", True) is not False
    raw_seed = desc.get("seed")
    if raw_seed is None or (isinstance(raw_seed, str) and not raw_seed.strip()):
        # Fresh random seed, reported so the order is reproducible
        import secrets
        seed = secrets.randbelow(1_000_000)
    else:
        seed = _doe_int(raw_seed, "Random seed", 0, 2**32 - 1)

    # Set the levels per factor: two (2^k) or three (3^k, only for numeric factors).
    notes: list[str] = []
    levels: list[list[float]] = []
    for fac in factors:
        if design_type == "3k" and fac["type"] == "numeric":
            mid_coded = (fac["mid"] - fac["center"]) / fac["half"]
            levels.append([-1.0, mid_coded, 1.0])
        else:
            levels.append([-1.0, 1.0])
    if design_type == "3k":
        uneven = [f["name"] for f in factors if f["type"] == "numeric" and abs(f["mid"] - f["center"]) > DOE_CODE_TOL * f["half"]]
        if uneven:
            notes.append(
                "Middle level is not exactly halfway between low and high for: " + ", ".join(uneven)
                + ". Its coded value is therefore not 0 (coding always uses (low + high) / 2)."
            )

    # Yates standard order: itertools.product varies the LAST position fastest, so the factor
    # order is reversed for the product and each tuple is reversed back (A fastest).
    import itertools
    base = [tuple(reversed(combo)) for combo in itertools.product(*reversed(levels))]
    runs: list[dict] = []
    point_kind = "factorial" if design_type == "2k" else "grid"
    for rep in range(1, replicates + 1):
        for combo in base:
            runs.append({"coded": list(combo), "point_type": point_kind, "replicate": rep})

    # ===== ADD CENTER POINTS =====
    # Center point = all numeric factors at the middle level. It shows curvature and the scatter
    # between repeats. Variants (categorical) have no middle, so there are points per combination.
    numeric_idx = [f["index"] for f in factors if f["type"] == "numeric"]
    cat_idx = [f["index"] for f in factors if f["type"] == "categorical"]
    if n_center > 0:
        if not numeric_idx:
            notes.append("All factors are categorical: center points are not possible and were not created.")
        else:
            cat_combos = list(itertools.product(*[[-1.0, 1.0] for _ in cat_idx])) if cat_idx else [()]
            if cat_idx:
                notes.append(
                    f"Categorical factors have no middle level: {n_center} center point(s) were created for each "
                    f"of the {len(cat_combos)} category combination(s) ({n_center * len(cat_combos)} in total), "
                    "with the numeric factors in the middle."
                )
            for combo in cat_combos:
                for _ in range(n_center):
                    coded = [0.0] * len(factors)
                    for i in numeric_idx:
                        coded[i] = levels[i][1] if design_type == "3k" else 0.0
                    for pos, i in enumerate(cat_idx):
                        coded[i] = combo[pos]
                    runs.append({"coded": coded, "point_type": "center", "replicate": None})

    n_runs = len(runs)
    if n_runs > MAX_DOE_RUNS:
        raise ValueError(
            f"This plan would need {n_runs} runs; the maximum is {MAX_DOE_RUNS}. "
            "Use fewer factors, replicates or center points."
        )
    if n_runs > DOE_RUN_HINT:
        notes.append(f"This plan has {n_runs} runs - that is a large amount of laboratory work.")
    for pos, run in enumerate(runs, 1):
        run["std_order"] = pos

    # ===== MIX THE ORDER RANDOMLY (RANDOMIZATION) =====
    # MEANING: Prevents, for example, rising humidity from looking like the effect of a factor.
    # The seed (start number) makes the randomness repeatable: same seed = same order.
    if randomize:
        rng = np.random.default_rng(seed)
        others = [r for r in runs if r["point_type"] != "center"]
        centers = [r for r in runs if r["point_type"] == "center"]
        others = [others[i] for i in rng.permutation(len(others))]
        centers = [centers[i] for i in rng.permutation(len(centers))]
        if len(centers) == 1:
            slots = [n_runs // 2]
        elif centers:
            slots = [int(round(v)) for v in np.linspace(0, n_runs - 1, len(centers))]
        else:
            slots = []
        sequence: list[dict] = []
        it_o, it_c = iter(others), iter(centers)
        for pos in range(n_runs):
            sequence.append(next(it_c) if pos in slots else next(it_o))
    else:
        sequence = list(runs)
    for pos, run in enumerate(sequence, 1):
        run["run_order"] = pos
    for run in runs:
        run["real"] = [doe_real_value(f, c) for f, c in zip(factors, run["coded"])]

    return {
        "design_type": design_type,
        "factors": factors,
        "center_points": n_center,
        "replicates": replicates,
        "randomized": randomize,
        "seed": seed,
        "n_runs": n_runs,
        "runs": sorted(runs, key=lambda r: r["run_order"]),
        "notes": notes,
    }


# -----------------------------------------------------------------------------
# Model terms (exponent tuples): (1,0,0) = A, (1,1,0) = AB, (2,0,0) = A²
# -----------------------------------------------------------------------------

# ===== MODEL TERMS: A, B, AB, A² =====
# Term = building block of the model equation. A = main effect, AB = interaction, A² = curvature.
# OUTPUT: readable name of a tuple of numbers, e.g. (1, 1, 0) -> "AB".
def doe_term_label(term: tuple[int, ...]) -> str:
    """Letter label of a model term: A, AB, ABC, A²."""
    parts = []
    for i, e in enumerate(term):
        if e == 1:
            parts.append(DOE_TERM_LETTERS[i])
        elif e == 2:
            parts.append(DOE_TERM_LETTERS[i] + "²")
    return "".join(parts) or "Intercept"


# The other direction: "AB" -> (1, 1, 0).
def doe_parse_term(label: str, k: int) -> tuple[int, ...]:
    """Parses a term label ('A', 'AB', 'A²', 'A^2') back into an exponent tuple."""
    text = str(label).strip().upper().replace("^2", "²")
    exps = [0] * k
    i = 0
    while i < len(text):
        ch = text[i]
        pos = DOE_TERM_LETTERS.find(ch)
        if pos < 0 or pos >= k:
            raise ValueError(f"Unknown model term {label!r}.")
        if i + 1 < len(text) and text[i + 1] == "²":
            exps[pos] += 2
            i += 2
        else:
            exps[pos] += 1
            i += 1
    if not any(exps) or any(e > 2 for e in exps) or (any(e == 2 for e in exps) and sum(exps) != 2):
        raise ValueError(f"Model term {label!r} is not supported (use main effects, interactions or pure quadratics).")
    return tuple(exps)


# OUTPUT: list of all terms that should be in the model according to the tick boxes in the app.
def doe_model_terms(
    k: int,
    numeric_mask: list[bool],
    main: bool = True,
    two_way: bool = True,
    higher: bool = False,
    quadratic: bool = False,
) -> list[tuple[int, ...]]:
    """Builds the candidate term list: main effects, 2-factor, higher interactions, pure quadratics."""
    import itertools
    terms: list[tuple[int, ...]] = []
    for order in range(1, k + 1):
        if (order == 1 and not main) or (order == 2 and not two_way) or (order >= 3 and not higher):
            continue
        for combo in itertools.combinations(range(k), order):
            terms.append(tuple(1 if i in combo else 0 for i in range(k)))
    if quadratic:
        for i in range(k):
            if numeric_mask[i]:
                terms.append(tuple(2 if j == i else 0 for j in range(k)))
    return terms


# OUTPUT: True when a term is contained in a larger one (A is contained in AB).
def doe_term_contains(big: tuple[int, ...], small: tuple[int, ...]) -> bool:
    """True when `small` is a lower-order part of `big` (A in AB, A in A², AB in ABC)."""
    return big != small and all(s <= b for s, b in zip(small, big)) and all(
        (s == 0) or (b > 0) for s, b in zip(small, big)
    )


# OUTPUT: missing basic terms. Rule: a model with AB should also keep A and B.
def doe_hierarchy_missing(terms: list[tuple[int, ...]]) -> list[tuple[int, ...]]:
    """Lower-order terms required by model hierarchy that are missing from `terms`."""
    import itertools
    present = set(terms)
    missing: set[tuple[int, ...]] = set()
    for t in terms:
        if any(e == 2 for e in t):
            lin = tuple(1 if e else 0 for e in t)
            if lin not in present:
                missing.add(lin)
            continue
        idx = [i for i, e in enumerate(t) if e]
        for order in range(1, len(idx)):
            for combo in itertools.combinations(idx, order):
                sub = tuple(1 if i in combo else 0 for i in range(len(t)))
                if sub not in present:
                    missing.add(sub)
    return sorted(missing, key=lambda t: (sum(t), [-e for e in t]))


# Calculates the columns of the model matrix, e.g. column AB = column A · column B.
def doe_term_matrix(coded: np.ndarray, terms: list[tuple[int, ...]]) -> np.ndarray:
    """Model matrix columns (without intercept): product of coded factors raised to the exponents."""
    cols = [np.prod(coded ** np.asarray(t, dtype=float), axis=1) for t in terms]
    return np.column_stack(cols) if cols else np.empty((coded.shape[0], 0))


# OUTPUT: True/False per run: is it a center point?
def doe_center_flags(coded: np.ndarray, numeric_mask: list[bool]) -> np.ndarray:
    """Runs whose numeric factors are all at coded 0 (center points of a 2-level plan)."""
    num = [i for i, m in enumerate(numeric_mask) if m]
    if not num:
        return np.zeros(coded.shape[0], dtype=bool)
    return np.all(np.abs(coded[:, num]) < DOE_CODE_TOL, axis=1)


# ===== PURE ERROR FROM REPEATED RUNS =====
# FORMULA: sum over all groups with equal settings of (value - group mean)².
# MEANING: Shows how much equal runs scatter, without assuming any model.
def _doe_pure_error(coded: np.ndarray, y: np.ndarray) -> tuple[float, int, int]:
    """
    Pure error from runs with identical settings (center points, replicates):
    SS_PE = sum over groups of sum (y - group mean)²; df_PE = sum (n_g - 1).
    Returns (SS_PE, df_PE, number_of_groups_with_repeats).
    """
    keys = [tuple(np.round(row / DOE_CODE_TOL).astype(np.int64)) for row in coded]
    groups: dict[tuple, list[float]] = {}
    for key, val in zip(keys, y):
        groups.setdefault(key, []).append(float(val))
    ss, df, rep_groups = 0.0, 0, 0
    for vals in groups.values():
        if len(vals) > 1:
            arr = np.asarray(vals)
            ss += float(np.sum((arr - arr.mean()) ** 2))
            df += len(vals) - 1
            rep_groups += 1
    return ss, df, rep_groups


# FORMULA: sum of the squared deviations between measured value and model value.
def _doe_sse(X: np.ndarray, y: np.ndarray) -> float:
    """Residual sum of squares of the least-squares fit y ~ X."""
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    res = y - X @ beta
    return float(res @ res)


# OUTPUT: p-value of an F value, or None when no degrees of freedom are left for the error.
def _doe_p_f(F: float, d1: int, d2: int):
    """Upper-tail p-value of an F statistic, or None without error df."""
    if d2 <= 0 or not math.isfinite(F):
        return None
    return doe_f_sf(F, d1, d2)


# ===== THE CORE OF THE STATISTICS: FIT THE MODEL, EFFECTS, ANOVA =====
# MODEL: y = b0 + b1·A + b2·B + b12·A·B + ... with the coded factors A, B, ...
# INPUT: coded settings, measured values, terms. OUTPUT: dict with all statistical values.
# IN THE APP: step 4 (effects, ANOVA table, R², model equation).
def doe_fit(
    coded,
    y,
    terms: list[tuple[int, ...]],
    center_flags=None,
    alpha: float = DOE_ALPHA,
) -> dict:
    """
    Least-squares fit of y = b0 + sum b_t * term_t (+ b_c * CtPt) in coded units with numpy.

    - Effects (two-level terms) = 2 x coefficient (change of the term from -1 to +1).
    - ANOVA with adjusted (Type III) sums of squares: SS_term = SSE(model without term)
      - SSE(full model); for orthogonal designs these equal the sequential SS and add up
      with the error to SS_total.
    - CtPt (optional): indicator column (1 = center point). Separates curvature from the
      error like Minitab's "Ct Pt" term; predictions are made on the factorial model (CtPt = 0).
    - Residual error is split into lack of fit and pure error when replicated settings exist.
    - Curvature test (Montgomery 2017, Eq. 6.30): SS_curv = nF nC (ȳF - ȳC)² / (nF + nC),
      1 df, F = SS_curv / MS_PE.
    """
    C = np.asarray(coded, dtype=float)
    yv = np.asarray(y, dtype=float)
    if C.ndim != 2 or yv.ndim != 1 or C.shape[0] != yv.shape[0]:
        raise ValueError("Coded settings and responses must have matching numbers of runs.")
    if not np.all(np.isfinite(C)) or not np.all(np.isfinite(yv)):
        raise ValueError("All coded settings and responses must be finite numbers.")
    if not terms:
        raise ValueError("Select at least one model term.")
    if len(set(terms)) != len(terms):
        raise ValueError("Model terms must not be repeated.")
    n = yv.shape[0]
    labels = [doe_term_label(t) for t in terms]
    # Model matrix X: one row per run, one column per term; the first column (only 1) is b0.
    # CtPt (center point) is an extra column that separates curvature from random error.
    cols = [np.ones(n)] + [doe_term_matrix(C, [t])[:, 0] for t in terms]
    names = ["Intercept"] + labels
    use_ct = center_flags is not None
    if use_ct:
        flags = np.asarray(center_flags, dtype=bool)
        if flags.any() and (~flags).any():
            cols.append(flags.astype(float))
            names.append("CtPt")
        else:
            use_ct = False
    X = np.column_stack(cols)
    p = X.shape[1]

    # Check: can every term be estimated separately from these runs at all?
    # Estimability: every column must add rank (otherwise effects are aliased / confounded)
    rank = 0
    for j in range(p):
        r = np.linalg.matrix_rank(X[:, : j + 1])
        if r <= rank:
            raise ValueError(
                f"Model term {names[j]} cannot be estimated from these runs (it is aliased with other terms "
                "or there are too few distinct settings). Remove it or add runs."
            )
        rank = r
    if n < p:
        raise ValueError(f"{n} runs are not enough for {p} model coefficients.")

    beta, *_ = np.linalg.lstsq(X, yv, rcond=None)
    # ===== LEAST SQUARES AND SUMS OF SQUARES =====
    # lstsq (line above) picks the coefficients that make the sum of the squared deviations minimal.
    # FORMULA: residual = measured - predicted;  SSE = sum of residual²;  SST = sum of (y - mean)².
    # MEANING: SSE is the part of the scatter that the model does not explain.
    yhat = X @ beta
    resid = yv - yhat
    sse = float(resid @ resid)
    ybar = float(yv.mean())
    sst = float(np.sum((yv - ybar) ** 2))
    ssm = sst - sse
    df_e = n - p
    df_m = p - 1
    mse = sse / df_e if df_e > 0 else float("nan")
    xtx_inv = np.linalg.inv(X.T @ X)
    se = np.sqrt(np.maximum(np.diag(xtx_inv), 0.0) * mse) if df_e > 0 else np.full(p, np.nan)
    t_crit = doe_t_ppf(1.0 - alpha / 2.0, df_e) if df_e > 0 else None

    # ===== EFFECTS AND ANOVA TABLE =====
    # FORMULA: effect = 2 · coefficient (not for A²);  t = coefficient / standard error;  F = SS term / MSE.
    # MEANING: The effect is the mean change of the result when going from low to high.
    coefs: list[dict] = []
    anova_terms: list[dict] = []
    for j, name in enumerate(names):
        term = None if j == 0 or name == "CtPt" else terms[j - 1]
        two_level = term is not None and all(e <= 1 for e in term)
        tval = float(beta[j] / se[j]) if (df_e > 0 and se[j] > 0) else None
        pval = (2.0 * doe_t_sf(abs(tval), df_e) if tval is not None else None)
        coefs.append({
            "term": name,
            "exponents": None if term is None else list(term),
            "coef": float(beta[j]),
            "effect": float(2.0 * beta[j]) if two_level else None,
            "se_coef": float(se[j]) if df_e > 0 else None,
            "t": tval,
            "p": pval,
        })
        if j == 0:
            continue
        ss_j = _doe_sse(np.delete(X, j, axis=1), yv) - sse
        ss_j = max(ss_j, 0.0)
        F = ss_j / mse if df_e > 0 and mse > 0 else (float("inf") if df_e > 0 else float("nan"))
        anova_terms.append({
            "source": name, "ss": ss_j, "df": 1, "ms": ss_j,
            "F": F if math.isfinite(F) else None,
            "p": _doe_p_f(F, 1, df_e),
        })

    # ===== LACK OF FIT: IS THE FORM OF THE MODEL RIGHT? =====
    # FORMULA: F = (model deviation / df) / (pure error / df); df = degrees of freedom.
    # MEANING: Small p-value = the model is missing something, e.g. a curvature.
    F_model = (ssm / df_m) / mse if (df_e > 0 and mse > 0 and df_m > 0) else None
    ss_pe, df_pe, rep_groups = _doe_pure_error(C, yv)
    lof = None
    pe = None
    if df_pe > 0:
        ms_pe = ss_pe / df_pe
        pe = {"source": "Pure error", "ss": ss_pe, "df": df_pe, "ms": ms_pe, "F": None, "p": None}
        df_lof = df_e - df_pe
        if df_lof > 0:
            ss_lof = max(sse - ss_pe, 0.0)
            ms_lof = ss_lof / df_lof
            F_lof = ms_lof / ms_pe if ms_pe > 0 else None
            lof = {"source": "Lack of fit", "ss": ss_lof, "df": df_lof, "ms": ms_lof, "F": F_lof,
                   "p": _doe_p_f(F_lof, df_lof, df_pe) if F_lof is not None else None}

    # ===== CURVATURE TEST WITH THE CENTER POINTS =====
    # FORMULA: SS = nF · nC · (mean of corner points - mean of center)² / (nF + nC).
    # MEANING: If the center lies clearly off the corners, a straight line is not enough.
    curvature = None
    if center_flags is not None:
        flags = np.asarray(center_flags, dtype=bool)
        n_c, n_f = int(flags.sum()), int((~flags).sum())
        if n_c > 0 and n_f > 0:
            yf, yc = float(yv[~flags].mean()), float(yv[flags].mean())
            # Source: Montgomery (2017), Eq. 6.30 — single-degree-of-freedom curvature SS
            ss_curv = n_f * n_c * (yf - yc) ** 2 / (n_f + n_c)
            ms_pe = ss_pe / df_pe if df_pe > 0 else None
            F_c = ss_curv / ms_pe if (ms_pe is not None and ms_pe > 0) else None
            p_c = _doe_p_f(F_c, 1, df_pe) if F_c is not None else None
            against, df_test = "pure error", df_pe
            if p_c is None:
                # No setting was repeated, so there is no pure error: use the CtPt line of the ANOVA,
                # which compares the curvature with the residual error of the model.
                ct_row = next((t for t in anova_terms if t["source"] == "CtPt"), None)
                if ct_row is not None and ct_row["p"] is not None:
                    F_c, p_c, against, df_test = ct_row["F"], ct_row["p"], "residual error of the model", df_e
            curvature = {
                "tested_against": against, "df_test": df_test,
                "n_factorial": n_f, "n_center": n_c, "mean_factorial": yf, "mean_center": yc,
                "ss": ss_curv, "df": 1, "F": F_c, "p": p_c, "df_pure_error": df_pe,
                "significant": (p_c is not None and p_c < alpha),
            }

    # ===== R²: HOW GOOD IS THE MODEL? =====
    # FORMULA: R² = 1 - SSE / SST; "adjusted" accounts for the number of terms, "predicted" (via PRESS)
    # checks how well each run would be predicted without itself.
    # MEANING: R² = 0.95 means that the model explains 95 % of the scatter.
    r2 = ssm / sst if sst > 0 else None
    r2_adj = 1.0 - (sse / df_e) / (sst / (n - 1)) if (sst > 0 and df_e > 0) else None
    hat = np.einsum("ij,jk,ik->i", X, xtx_inv, X)
    if np.all(hat < 1.0 - 1e-10) and sst > 0:
        press = float(np.sum((resid / (1.0 - hat)) ** 2))
        r2_pred = 1.0 - press / sst
    else:
        press, r2_pred = None, None
    std_resid = (resid / np.sqrt(mse * (1.0 - hat))) if (df_e > 0 and mse > 0 and np.all(hat < 1.0 - 1e-10)) else None

    # ===== LENTH'S METHOD WHEN NO ERROR CAN BE ESTIMATED =====
    # If every run is used up by the model, there are no p-values. Large effects are then compared with
    # the typical size of the small ones; ME is the limit above which an effect counts as real.
    # Lenth's pseudo standard error for unreplicated two-level designs (no error df)
    lenth = None
    eff = [c["effect"] for c in coefs if c["effect"] is not None]
    if df_e == 0 and len(eff) >= 2:
        abs_e = np.abs(np.asarray(eff, dtype=float))
        s0 = 1.5 * float(np.median(abs_e))
        small = abs_e[abs_e < 2.5 * s0]
        pse = 1.5 * float(np.median(small)) if small.size else float("nan")
        m = len(eff)
        lenth = {"pse": pse, "n_effects": m, "df": m / 3.0, "me": None, "sme": None}
        if math.isfinite(pse):
            # Source: Lenth (1989) — ME = t(0.975; m/3) * PSE; SME with gamma = (1 + 0.95^(1/m)) / 2
            lenth["me"] = doe_t_ppf(1.0 - alpha / 2.0, m / 3.0) * pse
            gamma = (1.0 + (1.0 - alpha) ** (1.0 / m)) / 2.0
            lenth["sme"] = doe_t_ppf(gamma, m / 3.0) * pse

    warnings: list[str] = []
    if df_e == 0:
        warnings.append(
            "No degrees of freedom are left for the error: F-values and p-values cannot be calculated. "
            "Add center points or replicates, or remove (pool) non-significant terms."
        )
    missing = doe_hierarchy_missing(terms)
    if missing:
        warnings.append(
            "The model is not hierarchical (missing: " + ", ".join(doe_term_label(t) for t in missing)
            + "). The equation in real units then depends on the coding."
        )

    return {
        "n": n, "p": p, "terms": [list(t) for t in terms], "labels": labels, "curvature_term": use_ct,
        "coefficients": coefs,
        "anova": {
            "model": {"source": "Model", "ss": ssm, "df": df_m, "ms": ssm / df_m if df_m else None,
                      "F": F_model, "p": _doe_p_f(F_model, df_m, df_e) if F_model is not None else None},
            "terms": anova_terms,
            "error": {"source": "Residual error", "ss": sse, "df": df_e, "ms": mse if df_e > 0 else None,
                      "F": None, "p": None},
            "lack_of_fit": lof,
            "pure_error": pe,
            "total": {"source": "Total", "ss": sst, "df": n - 1, "ms": None, "F": None, "p": None},
        },
        "curvature": curvature,
        "r2": r2, "r2_adj": r2_adj, "r2_pred": r2_pred, "press": press,
        "s": math.sqrt(mse) if df_e > 0 else None,
        "fitted": [float(v) for v in yhat],
        "residuals": [float(v) for v in resid],
        "std_residuals": None if std_resid is None else [float(v) for v in std_resid],
        "leverage": [float(v) for v in hat],
        "t_crit": t_crit, "alpha": alpha,
        "lenth": lenth,
        "pvalues_available": True,
        "warnings": warnings,
        "_X": X, "_xtx_inv": xtx_inv, "_beta": beta, "_mse": mse, "_df_e": df_e,
    }


# ===== SIMPLIFY THE MODEL (BUTTON "SIMPLIFY MODEL") =====
# WHAT: Removes the term with the largest p-value step by step while it is above alpha.
# OUTPUT: only a proposal; the user has to decide.
def doe_suggest_reduction(coded, y, terms: list[tuple[int, ...]], center_flags=None, alpha: float = DOE_ALPHA) -> dict:
    """
    Backward elimination proposal: repeatedly remove the term with the largest p-value
    above alpha that no remaining higher-order term contains (hierarchy: AB keeps A and B,
    A² keeps A). A non-significant CtPt term is removed last-in-line like any other term.
    The removed terms are pooled into the residual error. Only a proposal - the user decides.
    """
    current = list(terms)
    use_ct = center_flags is not None
    removed: list[dict] = []
    while True:
        try:
            fit = doe_fit(coded, y, current, center_flags if use_ct else None, alpha)
        except ValueError:
            break
        if fit["anova"]["error"]["df"] <= 0:
            break
        candidates = []
        for row in fit["anova"]["terms"]:
            if row["p"] is None or row["p"] <= alpha:
                continue
            if row["source"] == "CtPt":
                candidates.append((row["p"], "CtPt", None))
                continue
            term = current[fit["labels"].index(row["source"])]
            if len(current) <= 1:
                continue
            if any(doe_term_contains(other, term) for other in current if other != term):
                continue
            candidates.append((row["p"], row["source"], term))
        if not candidates:
            break
        p_max, label, term = max(candidates, key=lambda c: c[0])
        if term is None:
            use_ct = False
        else:
            current.remove(term)
        removed.append({"term": label, "p": p_max})
    return {"available": True, "terms": [list(t) for t in current], "removed": removed, "keep_curvature": use_ct,
            "note": "Terms with p > %.2f were removed one at a time (largest p first), keeping model hierarchy." % alpha}


# -----------------------------------------------------------------------------
# Equations in coded and real units, predictions, level means
# -----------------------------------------------------------------------------

# ===== CONVERT THE EQUATION TO REAL UNITS =====
# Multiplies out two mathematical expressions (the opposite of factoring out).
def _poly_mul(a: dict, b: dict) -> dict:
    """Multiplies two polynomials stored as {exponent tuple: coefficient}."""
    out: dict = {}
    for ea, ca in a.items():
        for eb, cb in b.items():
            key = tuple(x + y for x, y in zip(ea, eb))
            out[key] = out.get(key, 0.0) + ca * cb
    return out


# WHAT: Inserts (x - middle) / half range into the coded equation.
# OUTPUT: equation with real values (g, min ...); with variants one per combination.
def doe_real_equations(factors: list[dict], fit: dict) -> list[dict]:
    """
    Converts the coded model (without CtPt) into real units by substituting
    coded_i = (x_i - c_i) / h_i = x_i / h_i - c_i / h_i and expanding the polynomial.
    Categorical factors are substituted by their coded value (-1/+1), giving one equation
    per combination of categorical levels. Returns monomials as exponent tuples over the
    numeric factors (the API adapter formats them with the factor names).
    """
    import itertools
    k = len(factors)
    num_idx = [f["index"] for f in factors if f["type"] == "numeric"]
    cat_idx = [f["index"] for f in factors if f["type"] == "categorical"]
    coef_map = {tuple(c["exponents"]): c["coef"] for c in fit["coefficients"] if c["exponents"] is not None}
    intercept = fit["coefficients"][0]["coef"]
    combos = list(itertools.product(*[[-1.0, 1.0] for _ in cat_idx])) if cat_idx else [()]
    zero = tuple([0] * k)
    out = []
    for combo in combos:
        cat_val = {i: combo[pos] for pos, i in enumerate(cat_idx)}
        poly = {zero: intercept}
        for term, coef in coef_map.items():
            part = {zero: coef}
            for i, e in enumerate(term):
                if e == 0:
                    continue
                if i in cat_val:
                    part = {key: v * cat_val[i] ** e for key, v in part.items()}
                    continue
                f = factors[i]
                lin = {tuple(1 if j == i else 0 for j in range(k)): 1.0 / f["half"], zero: -f["center"] / f["half"]}
                for _ in range(e):
                    part = _poly_mul(part, lin)
            for key, v in part.items():
                poly[key] = poly.get(key, 0.0) + v
        monomials = sorted(poly.items(), key=lambda kv: (sum(kv[0]), [-x for x in kv[0]]))
        out.append({
            "categories": {factors[i]["name"]: factors[i]["levels"][0 if combo[pos] < 0 else 1] for pos, i in enumerate(cat_idx)},
            "monomials": [{"exponents": [key[i] for i in range(k)], "coef": float(v)} for key, v in monomials],
            "numeric_index": num_idx,
        })
    return out


# ===== PREDICTION FOR ONE SETTING =====
# INPUT: fitted model and coded setting. OUTPUT: prediction with two intervals.
# ci = confidence interval of the mean, pi = interval for one single new run (wider).
def doe_predict(fit: dict, coded_point) -> dict:
    """
    Prediction at a coded setting (CtPt = 0, i.e. on the factorial/grid model) with
    95 % confidence and prediction intervals when error df > 0.
    """
    pt = np.asarray(coded_point, dtype=float).reshape(1, -1)
    terms = [tuple(t) for t in fit["terms"]]
    row = [1.0] + list(doe_term_matrix(pt, terms)[0])
    if fit["curvature_term"]:
        row.append(0.0)
    x = np.asarray(row)
    yhat = float(x @ fit["_beta"])
    out = {"fit": yhat, "ci": None, "pi": None, "se_fit": None}
    df_e, mse = fit["_df_e"], fit["_mse"]
    if df_e > 0 and math.isfinite(mse):
        var = float(x @ fit["_xtx_inv"] @ x) * mse
        out["se_fit"] = math.sqrt(max(var, 0.0))
        t = doe_t_ppf(1.0 - fit["alpha"] / 2.0, df_e)
        out["ci"] = [yhat - t * out["se_fit"], yhat + t * out["se_fit"]]
        sp = math.sqrt(max(var + mse, 0.0))
        out["pi"] = [yhat - t * sp, yhat + t * sp]
    return out


# OUTPUT: mean per level of a factor (data for the main effects chart).
def doe_level_means(coded, y, exclude=None) -> list[list[dict]]:
    """Mean response at each distinct coded level of every factor (main effects plot data)."""
    C = np.asarray(coded, dtype=float)
    yv = np.asarray(y, dtype=float)
    keep = np.ones(len(yv), dtype=bool) if exclude is None else ~np.asarray(exclude, dtype=bool)
    out = []
    for i in range(C.shape[1]):
        col = C[keep, i]
        vals = yv[keep]
        levels = sorted({round(float(v), 9) for v in col})
        out.append([{"coded": lv, "mean": float(vals[np.abs(col - lv) < DOE_CODE_TOL].mean()),
                     "n": int(np.sum(np.abs(col - lv) < DOE_CODE_TOL))} for lv in levels])
    return out


# OUTPUT: mean per combination of two factors (data for the interaction chart).
def doe_interaction_means(coded, y, i: int, j: int, exclude=None) -> list[dict]:
    """Mean response for every combination of the levels of factors i and j (interaction plot data)."""
    C = np.asarray(coded, dtype=float)
    yv = np.asarray(y, dtype=float)
    keep = np.ones(len(yv), dtype=bool) if exclude is None else ~np.asarray(exclude, dtype=bool)
    C, yv = C[keep], yv[keep]
    out = []
    for li in sorted({round(float(v), 9) for v in C[:, i]}):
        for lj in sorted({round(float(v), 9) for v in C[:, j]}):
            sel = (np.abs(C[:, i] - li) < DOE_CODE_TOL) & (np.abs(C[:, j] - lj) < DOE_CODE_TOL)
            if sel.any():
                out.append({"a": li, "b": lj, "mean": float(yv[sel].mean()), "n": int(sel.sum())})
    return out
