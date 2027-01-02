# ===== DOE ANALYSIS: MAKE THE RESULTS UNDERSTANDABLE =====
# WHAT: Runs the statistics of core.py for every result, writes sentences in plain language,
# checks the assumptions, looks for the best setting and calculates the design space (overlay).
# USED BY: doe/api.py and doe/plots.py.
# MAIN FUNCTIONS: _doe_analyze_one(), doe_interpretation(), doe_find_optimum(),
# doe_diagnostics(), doe_overlay().
"""DoE evaluation: interpretation, transformation, diagnostics, best setting and overlay (design space)."""

from __future__ import annotations

import math

import numpy as np

from ..numeric import (
    parse_finite_float,
)
from .core import (
    DOE_RESPONSES,
    _doe_sse,
    doe_center_flags,
    doe_code_value,
    doe_corr_test,
    doe_fit,
    doe_interaction_means,
    doe_level_means,
    doe_model_terms,
    doe_parse_term,
    doe_predict,
    doe_real_equations,
    doe_real_value,
    doe_shapiro_p,
    doe_suggest_reduction,
    doe_t_ppf,
    doe_t_sf,
    doe_term_label,
    doe_term_matrix,
)
from .helpers import (
    _doe_equation_text,
    _doe_factor_label,
    _doe_g,
    _doe_monomial_text,
    _doe_p_text,
    _doe_term_name,
)


# OUTPUT: display name and unit of a result, e.g. "d50" -> ("D50", "µm").
def _doe_response_meta(key: str) -> tuple[str, str]:
    for k, label, unit in DOE_RESPONSES:
        if k == key.lower() or label.lower() == key.lower():
            return label, unit
    return key, ""


# OUTPUT: terms for the model: chosen by hand or according to the tick boxes in step 3.
def _doe_terms_from_inputs(inputs: dict, factors: list[dict], key: str, design_type: str) -> list[tuple[int, ...]]:
    """Model terms: explicit labels per response / global, else built from the model flags."""
    k = len(factors)
    explicit = inputs.get("terms")
    if isinstance(explicit, dict):
        explicit = explicit.get(key)
    if isinstance(explicit, list) and explicit:
        return [doe_parse_term(lbl, k) for lbl in explicit]
    model = inputs.get("model") if isinstance(inputs.get("model"), dict) else {}
    quad = bool(model.get("quadratic", design_type == "3k"))
    if quad and design_type != "3k":
        quad = False
    return doe_model_terms(
        k, [f["type"] == "numeric" for f in factors],
        main=model.get("main", True) is not False,
        two_way=model.get("two_way", True) is not False,
        higher=bool(model.get("higher", False)),
        quadratic=quad,
    )


# ===== EVALUATE ONE RESULT COMPLETELY (E.G. D50) =====
# INPUT: plan, measured data, name of the result, alpha.
# OUTPUT: dict with fit, equations, proposal for a simpler model and data for the graphs.
def _doe_analyze_one(plan: dict, data: list[dict], key: str, inputs: dict, alpha: float) -> dict:
    """Fit, ANOVA, equations, reduction proposal, residuals and plot data for one response."""
    factors = plan["factors"]
    label, unit = _doe_response_meta(key)
    lhs = f"{label} [{unit}]" if unit and unit != "-" else label
    missing = [d["file"] for d in data if key not in d["responses"]]
    if missing:
        hint = (" (needs powder_mass_g, v0_ml, vf_ml)" if key in ("carr", "hausner")
                else " (needs aor_height_mm, aor_diameter_mm)" if key == "aor" else "")
        raise ValueError(f"{label}: no value for {', '.join(missing[:8])}{hint}.")
    C = np.array([d["coded"] for d in data], dtype=float)
    y_raw = np.array([d["responses"][key] for d in data], dtype=float)
    tkey, lhs_original = _doe_transform_key(inputs, key), lhs
    y = _doe_apply_transform(y_raw, tkey, label)
    if tkey != "none":
        label, lhs, unit = DOE_TRANSFORMS[tkey][1].format(label), DOE_TRANSFORMS[tkey][1].format(lhs), ""
    numeric_mask = [f["type"] == "numeric" for f in factors]
    terms = _doe_terms_from_inputs(inputs, factors, key, plan["design_type"])
    has_quad = any(e == 2 for t in terms for e in t)
    flags = doe_center_flags(C, numeric_mask) if plan["design_type"] == "2k" else None
    want_ct = inputs.get("include_curvature", True) is not False
    if isinstance(inputs.get("include_curvature"), dict):
        want_ct = inputs["include_curvature"].get(key, True) is not False
    ct_flags = flags if (flags is not None and want_ct and not has_quad) else None
    fit = doe_fit(C, y, terms, center_flags=ct_flags, alpha=alpha)
    if ct_flags is None and flags is not None and flags.any() and (~flags).any() and not has_quad:
        fit["curvature"] = doe_fit(C, y, terms, center_flags=flags, alpha=alpha)["curvature"]
    X_model = np.column_stack([np.ones(len(y)), doe_term_matrix(C, terms)] + ([ct_flags.astype(float)] if fit["curvature_term"] else []))
    box_cox = doe_box_cox(X_model, y_raw, alpha)
    full_terms = doe_model_terms(len(factors), numeric_mask, True, True, True, plan["design_type"] == "3k")
    reduction = doe_suggest_reduction(C, y, terms, ct_flags, alpha)
    reduction["labels"] = [doe_term_label(tuple(t)) for t in reduction["terms"]]

    # Equations as text: once with coded factors, once with real units.
    coded_pairs = [("", fit["coefficients"][0]["coef"])]
    for c in fit["coefficients"][1:]:
        coded_pairs.append((c["term"] if c["term"] != "CtPt" else "CtPt", c["coef"]))
    equations = {
        "coded": _doe_equation_text(lhs, coded_pairs),
        "coded_legend": "; ".join(f"{f['letter']} = {f['name']} (coded)" for f in factors)
        + ("; CtPt = 1 for center points, 0 otherwise (predictions use CtPt = 0)" if fit["curvature_term"] else ""),
        "real": [],
    }
    for eq in doe_real_equations(factors, fit):
        pairs = [(_doe_monomial_text(m["exponents"], factors), m["coef"]) for m in eq["monomials"] if abs(m["coef"]) > 0]
        cat = ", ".join(f"{k} = {v}" for k, v in eq["categories"].items())
        equations["real"].append({"categories": eq["categories"], "text": _doe_equation_text(lhs, pairs) + (f"   (for {cat})" if cat else ""),
                                  "monomials": eq["monomials"]})

    for c in fit["coefficients"]:
        c["name"] = ("Intercept" if c["term"] == "Intercept" else "Center point indicator (curvature)" if c["term"] == "CtPt"
                     else _doe_term_name(tuple(c["exponents"]), factors))
    for r in fit["anova"]["terms"]:
        r["name"] = ("Center point indicator (curvature)" if r["source"] == "CtPt"
                     else _doe_term_name(doe_parse_term(r["source"], len(factors)), factors))

    centers = None if flags is None else flags
    level_means = doe_level_means(C, y, exclude=centers if (centers is not None and centers.any()) else None)
    import itertools
    inter = []
    for i, j in itertools.combinations(range(len(factors)), 2):
        inter.append({"i": i, "j": j, "means": doe_interaction_means(C, y, i, j, exclude=centers if (centers is not None and centers.any()) else None)})
    runs = []
    for d, yi, fi, ri in zip(data, y, fit["fitted"], fit["residuals"]):
        runs.append({"label": d["file"], "run_order": d["run"]["run_order"] if d["run"] else None,
                     "std_order": d["run"]["std_order"] if d["run"] else None,
                     "coded": d["coded"], "observed": float(yi), "fitted": fi, "residual": ri})
    return {
        "key": key, "label": label, "unit": unit, "lhs": lhs, "n": int(len(y)), "lhs_original": lhs_original,
        "transform": {"key": tkey, "box_cox": box_cox}, "_y_raw": y_raw,
        "terms": [doe_term_label(t) for t in terms],
        "available_terms": [doe_term_label(t) for t in full_terms],
        "fit": fit, "equations": equations, "reduction": reduction,
        "level_means": level_means, "interaction_means": inter, "runs": runs,
        "y_min": float(y.min()), "y_max": float(y.max()),
        "_C": C, "_y": y, "_terms": terms, "_ct": ct_flags, "_flags": flags,
    }


# ===== TRANSLATE STATISTICS INTO SENTENCES =====
# INPUT: result of the fit. OUTPUT: list of short sentences with a level (good, info, warn).
# These are fixed if-then rules, not artificial intelligence.
# IN THE APP: section with the explanations in step 4.
def doe_interpretation(res: dict, factors: list[dict], alpha: float) -> dict:
    """
    Turns the fit of one response into short English sentences:
    which factors matter (direction and size), interactions, curved effects, curvature test,
    lack of fit, model quality and the simplification proposal. Each point has a level
    ('good' | 'info' | 'warn') used for colouring in the user interface.
    """
    fit = res["fit"]
    name_y = res["label"]
    unit_y = res["unit"] if res["unit"] and res["unit"] != "-" else ""
    u_y = f" {unit_y}" if unit_y else ""
    points: list[dict] = []
    df_e = fit["anova"]["error"]["df"]
    p_ok = bool(fit.get("pvalues_available")) and df_e > 0
    lenth = fit.get("lenth")
    use_lenth = (not p_ok) and lenth is not None and lenth.get("me") is not None

    def significant(c: dict):
        if p_ok:
            return c["p"] is not None and c["p"] < alpha
        if use_lenth and c["effect"] is not None:
            return abs(c["effect"]) > lenth["me"]
        return None

    def lvl(f: dict, which: str) -> str:
        if f["type"] == "categorical":
            return f"'{f['levels'][0 if which == 'low' else 1]}'"
        unit = f" {f['unit']}" if f["unit"] and f["unit"] != "-" else ""
        return f"{f[which]:g}{unit}"

    terms = [c for c in fit["coefficients"] if c["term"] not in ("Intercept", "CtPt") and c["exponents"]]
    sig_terms = [c for c in terms if significant(c)]
    sig_terms.sort(key=lambda c: abs(c["coef"]), reverse=True)
    involved: dict[int, list[str]] = {}
    partners: dict[int, set[str]] = {}
    for c in sig_terms:
        idx = [i for i, e in enumerate(c["exponents"]) if e]
        if len(idx) > 1:
            for i in idx:
                partners.setdefault(i, set()).update(factors[j]["name"] for j in idx if j != i)
    headline = None

    for c in sig_terms:
        exps = c["exponents"]
        idx = [i for i, e in enumerate(exps) if e]
        ptxt = _doe_p_text(c["p"]) if p_ok else " (larger than Lenth's margin of error)"
        if len(idx) == 1 and exps[idx[0]] == 1:
            f = factors[idx[0]]
            change = 2.0 * c["coef"]
            verb = "raises" if change > 0 else "lowers"
            if f["type"] == "categorical":
                text = (f"Switching {f['name']} from {lvl(f, 'low')} to {lvl(f, 'high')} {verb} {name_y} "
                        f"by about {_doe_g(abs(change))}{u_y} on average{ptxt}.")
            else:
                text = (f"Increasing {f['name']} from {lvl(f, 'low')} to {lvl(f, 'high')} {verb} {name_y} "
                        f"by about {_doe_g(abs(change))}{u_y} on average{ptxt}.")
            if idx[0] in partners:
                text = text[:-1] + (" - but how strongly depends on " + " and ".join(sorted(partners[idx[0]]))
                                    + " (see the interaction).")
        elif len(idx) == 1:
            f = factors[idx[0]]
            shape = ("bends downwards (a maximum may lie inside the studied range)" if c["coef"] < 0
                     else "bends upwards (a minimum may lie inside the studied range)")
            text = f"{name_y} does not change linearly with {f['name']}: the curve {shape}{ptxt}."
            involved.setdefault(idx[0], []).append("its curved (quadratic) effect")
        else:
            names = [factors[i]["name"] for i in idx]
            joined = " and ".join(names) if len(names) == 2 else ", ".join(names[:-1]) + " and " + names[-1]
            text = (f"{joined} interact{ptxt}: the effect of {names[0]} on {name_y} depends on the level of "
                    f"{' and '.join(names[1:])}. Look at the interaction plot to see how.")
            for i in idx:
                others = [factors[j]["name"] for j in idx if j != i]
                involved.setdefault(i, []).append("its interaction with " + " and ".join(others))
        points.append({"level": "good", "text": text})
        if headline is None:
            headline = text

    if terms:
        main_sig = {[i for i, e in enumerate(c["exponents"]) if e][0]
                    for c in sig_terms if sum(c["exponents"]) == 1}
        for f in factors:
            i = f["index"]
            has_main = any(c["exponents"] == [1 if j == i else 0 for j in range(len(factors))] for c in terms)
            if not has_main or i in main_sig:
                continue
            rng = f"{lvl(f, 'low')} to {lvl(f, 'high')}" if f["type"] == "numeric" else f"{lvl(f, 'low')} vs. {lvl(f, 'high')}"
            if i in involved:
                points.append({"level": "info", "text": (
                    f"{f['name']} has no clear effect on its own, but it matters through {involved[i][0]}.")})
            elif p_ok or use_lenth:
                points.append({"level": "info", "text": (
                    f"{f['name']} has no significant effect on {name_y} in the studied range ({rng}).")})

    # Special case: no factor is significant; this is shown as a warning at the very top.
    if (p_ok or use_lenth) and terms and not sig_terms:
        points.insert(0, {"level": "warn", "text": (
            f"None of the factors has a significant effect on {name_y}. Either the factors really do not matter "
            "in this range, or the scatter of the measurements is too large compared with the effects. "
            "More replicates or wider factor levels can help.")})

    if df_e <= 0:
        if use_lenth:
            points.append({"level": "info", "text": (
                "Every run was used for the model, so no degrees of freedom are left for the error. Significance was "
                f"judged with Lenth's method instead: effects larger than ME = {_doe_g(lenth['me'])}{u_y} count as real.")})
        else:
            points.append({"level": "warn", "text": (
                "No degrees of freedom are left for the error, so significance cannot be tested. Add center points or "
                "replicates, or simplify the model.")})

    cv = fit.get("curvature")
    if cv and cv.get("p") is not None:
        if cv["significant"]:
            points.append({"level": "warn", "text": (
                f"The center points ({_doe_g(cv['mean_center'])}{u_y}) differ significantly from the corner points "
                f"({_doe_g(cv['mean_factorial'])}{u_y}){_doe_p_text(cv['p'])}. The response is curved, so a straight-line "
                "model is not enough between low and high. A 3^k plan (3 levels) can describe the curve.")})
        else:
            points.append({"level": "good", "text": (
                f"No significant curvature{_doe_p_text(cv['p'])}: the center points fit the straight-line model, "
                "so predicting between low and high is reasonable.")})

    elif cv:
        points.append({"level": "warn", "text": (
            f"The curvature could not be tested (no degrees of freedom left for the error). Compare the means yourself: center points "
            f"{_doe_g(cv['mean_center'])}{u_y}, corner points {_doe_g(cv['mean_factorial'])}{u_y}. A clear difference means that the response is curved.")})

    lof = fit["anova"].get("lack_of_fit")
    if lof and lof.get("p") is not None and lof["p"] < alpha:
        points.append({"level": "warn", "text": (
            f"Lack of fit is significant{_doe_p_text(lof['p'])}: the model does not describe the data well. Try adding "
            "terms (interactions or, with a 3^k plan, quadratic terms) or check the runs for errors.")})

    r2a, r2p = fit.get("r2_adj"), fit.get("r2_pred")
    if r2a is not None:
        quality = "good" if r2a >= 0.8 else ("info" if r2a >= 0.5 else "warn")
        points.append({"level": quality, "text": (
            f"The model explains about {max(r2a, 0) * 100:.0f} % of the variation in {name_y} (R² adjusted = {r2a:.3f})."
            + ("" if r2a >= 0.5 else " That is low: important factors may be missing or the measurements scatter a lot."))})
    if r2p is not None:
        if r2p < 0:
            points.append({"level": "warn", "text": (
                f"R² predicted is negative ({r2p:.2f}): this model would predict new runs badly. Remove the "
                "non-significant terms (see the suggestion) and analyse again.")})
        elif r2a is not None and r2a - r2p > 0.2:
            points.append({"level": "warn", "text": (
                f"R² predicted ({r2p:.3f}) is much lower than R² adjusted ({r2a:.3f}): the model probably contains "
                "unnecessary terms. Simplifying it usually helps.")})

    red = res.get("reduction") or {}
    if red.get("available") and red.get("removed"):
        points.append({"level": "info", "text": (
            "Suggested simplification: remove " + ", ".join(r["term"] for r in red["removed"])
            + " (not significant). Use the button 'Simplify model' to apply it.")})

    return {"headline": headline, "points": points}


# ===== TRANSFORMATION OF THE RESULT =====
# Instead of y the model uses square root(y), ln(y) or 1/y when the scatter grows with the value.
# -----------------------------------------------------------------------------
# Transformation of the result: the whole analysis runs with f(y) instead of y.
# Source: Box & Cox (1964); Montgomery (2017), Ch. 15.1 (choice of lambda, confidence interval).
# -----------------------------------------------------------------------------
# key: (Box-Cox lambda, text, f(y), inverse)
DOE_TRANSFORMS = {
    "none": (1.0, "{}", lambda y: y, lambda z: z),
    "sqrt": (0.5, "sqrt({})", np.sqrt, lambda z: max(z, 0.0) ** 2),
    "ln": (0.0, "ln({})", np.log, lambda z: math.exp(min(z, 700.0))),
    "inverse": (-1.0, "1/({})", lambda y: 1.0 / y, lambda z: 1.0 / z if z > 0 else math.inf),
}


# OUTPUT: chosen transformation for this result ("none" = none).
def _doe_transform_key(inputs: dict, key: str) -> str:
    raw = inputs.get("transform")
    name = str(raw.get(key) or "none") if isinstance(raw, dict) else "none"
    if name not in DOE_TRANSFORMS:
        raise ValueError(f"Unknown transformation {name!r}.")
    return name


# Converts the measured values; ln and 1/y work only with values above 0.
def _doe_apply_transform(y: np.ndarray, name: str, label: str) -> np.ndarray:
    if name in ("ln", "inverse") and float(y.min()) <= 0.0 or name == "sqrt" and float(y.min()) < 0.0:
        raise ValueError(f"{label}: this transformation needs values greater than 0 (smallest value: {float(y.min()):g}).")
    return np.asarray(DOE_TRANSFORMS[name][2](y), dtype=float)


# ===== BOX-COX: WHICH TRANSFORMATION FITS? =====
# WHAT: Tries many exponents lambda from -2 to 2 and takes the one with the smallest residual error.
# MEANING: If lambda = 1 lies inside the confidence interval, no transformation is needed.
def doe_box_cox(X: np.ndarray, y: np.ndarray, alpha: float) -> dict:
    """
    Tries y^lambda for lambda = -2 ... 2. The factor with the geometric mean makes the error sums of
    squares comparable; the lambda with the smallest one fits best. All lambda with
    SSE <= SSE_min * (1 + t^2 / df) belong to the (1 - alpha) confidence interval.
    """
    n, p = X.shape
    df = n - int(np.linalg.matrix_rank(X))
    if float(y.min()) <= 0.0:
        return {"available": False, "text": "No recommendation possible: it needs results greater than 0."}
    if df < DOE_DIAG_MIN_DF:
        return {"available": False, "text": "No recommendation possible: too few degrees of freedom for the error."}
    gm = math.exp(float(np.mean(np.log(y))))
    grid = [round(-2.0 + 0.05 * i, 2) for i in range(81)]
    sse = []
    for lam in grid:
        z = gm * np.log(y) if lam == 0 else (y**lam - 1.0) / (lam * gm ** (lam - 1.0))
        sse.append(_doe_sse(X, z))
    best = int(np.argmin(sse))
    if sse[best] <= 1e-18 * float(y @ y):
        return {"available": False, "text": "No recommendation possible: the model reproduces the values exactly."}
    limit = sse[best] * (1.0 + doe_t_ppf(1.0 - alpha / 2.0, df) ** 2 / df)
    inside = [lam for lam, s in zip(grid, sse) if s <= limit]
    lo, hi = min(inside), max(inside)
    if lo <= 1.0 <= hi:
        rec = "none"
    else:
        rec = min(DOE_TRANSFORMS, key=lambda k: abs(DOE_TRANSFORMS[k][0] - grid[best]))
    span = f"best lambda = {grid[best]:g}, {100 * (1 - alpha):g} % interval {lo:g} to {hi:g}"
    if rec == "none":
        text = (f"No transformation needed ({span}; lambda = 1 means 'unchanged' and "
                + ("lies inside)." if lo <= 1.0 <= hi else "is closest to the best value)."))
    else:
        text = f"Recommended: {DOE_TRANSFORMS[rec][1].format('y')} ({span}; lambda = 1, i.e. 'unchanged', lies outside)."
    return {"available": True, "recommended": rec, "lambda": grid[best], "lo": lo, "hi": hi, "text": text}


# Converts predictions back to the original unit (e.g. from ln(D50) to µm).
def _doe_back_transform(pred: dict, name: str) -> dict | None:
    """Prediction and intervals in the original unit of the result (1/y turns the limits around)."""
    if name == "none":
        return None
    inv = DOE_TRANSFORMS[name][3]
    out = {"fit": inv(pred["fit"])}
    for k in ("ci", "pi"):
        out[k] = sorted(inv(v) for v in pred[k]) if pred.get(k) else None
        if out[k] and not all(math.isfinite(v) for v in out[k]):
            out[k] = None
    return out if math.isfinite(out["fit"]) else None


# -----------------------------------------------------------------------------
# Best setting: largest, smallest or a wanted result inside the studied range (coded -1 ... +1)
# -----------------------------------------------------------------------------

# ===== FIND THE BEST SETTING =====
# Looks for the largest or smallest model value: first a coarse grid, then factor by factor.
def _doe_extreme(fit: dict, base: list[float], active: list[int], sign: float) -> tuple[list[float], float]:
    """
    Setting with the largest (sign = 1) or smallest (sign = -1) prediction. A coarse grid (5 levels per
    factor) gives the starting points; then one factor after the other is set to its best value. This
    step is exact, because the model is a straight line or a parabola in every single factor.
    """
    import itertools
    pts = np.array([base] * (5 ** len(active)), dtype=float)
    if active:
        pts[:, active] = list(itertools.product((-1.0, -0.5, 0.0, 0.5, 1.0), repeat=len(active)))
    val = sign * doe_predict_grid(fit, pts)
    best_x, best_v = None, -math.inf
    for start in np.argsort(-val, kind="stable")[:12]:
        x, v = pts[start].copy(), float(val[start])
        for _ in range(100):
            before = v
            for i in active:
                trial = np.array([x, x, x])
                trial[:, i] = (-1.0, 0.0, 1.0)
                lo, mid, hi = (float(q) for q in sign * doe_predict_grid(fit, trial))
                c, b = (lo + hi) / 2.0 - mid, (hi - lo) / 2.0          # value = mid + b x + c x^2
                cand = [(lo, -1.0), (hi, 1.0)]
                if c < 0 and abs(b) < -2.0 * c:
                    cand.append((mid - b * b / (4.0 * c), -b / (2.0 * c)))
                new_v, new_x = max(cand)
                if new_v > v + 1e-12 * max(1.0, abs(v)):
                    x[i], v = new_x, new_v
            if v - before <= 1e-12 * max(1.0, abs(v)):
                break
        if v > best_v + 1e-12 * max(1.0, abs(v)):
            best_x, best_v = x, v
    return [float(q) for q in best_x], sign * best_v


# INPUT: goal "max", "min" or a target value. OUTPUT: setting, prediction and warnings.
# Only the studied range (-1 to +1) is searched. IN THE APP: card "Best setting".
def doe_find_optimum(res: dict, factors: list[dict], goal: str, target, y_raw: np.ndarray) -> dict:
    """
    goal 'max' | 'min' | 'target'. For a target the tool walks on a straight line from the middle of the
    studied range towards the maximum (or minimum) and stops where the prediction equals the target.
    """
    import itertools
    if goal not in ("max", "min", "target"):
        raise ValueError("Best setting: choose maximum, minimum or a target value.")
    fit, tkey = res["fit"], res["transform"]["key"]
    inv = DOE_TRANSFORMS[tkey][3]
    down = tkey == "inverse"                       # a large 1/y is a small y
    used = {i for t in fit["terms"] for i, e in enumerate(t) if e}
    num_act = [f["index"] for f in factors if f["index"] in used and f["type"] == "numeric"]
    cat_act = [f["index"] for f in factors if f["index"] in used and f["type"] == "categorical"]
    bases = []
    for combo in itertools.product((-1.0, 1.0), repeat=len(cat_act)):
        base = [0.0 if f["type"] == "numeric" else -1.0 for f in factors]
        for i, v in zip(cat_act, combo):
            base[i] = v
        bases.append(base)
    tops = [_doe_extreme(fit, b, num_act, 1.0) for b in bases]
    lows = [_doe_extreme(fit, b, num_act, -1.0) for b in bases]
    hi, lo = max(tops, key=lambda q: q[1]), min(lows, key=lambda q: q[1])
    notes: list[dict] = []
    reached = True
    if goal == "target":
        want = parse_finite_float(target, "Best setting: target value")
        z = float(_doe_apply_transform(np.array([want]), tkey, "Best setting: target value")[0])
        found = []
        for base, (x_hi, v_hi), (x_lo, v_lo) in zip(bases, tops, lows):
            if not v_lo - 1e-12 <= z <= v_hi + 1e-12:
                continue
            c0 = np.array(base)
            v0 = float(doe_predict_grid(fit, c0.reshape(1, -1))[0])
            end = np.array(x_hi if z >= v0 else x_lo)
            a, b = 0.0, 1.0
            for _ in range(80):
                s = 0.5 * (a + b)
                v = float(doe_predict_grid(fit, (c0 + s * (end - c0)).reshape(1, -1))[0])
                a, b = (s, b) if (v < z) == (z >= v0) else (a, s)
            s = 0.5 * (a + b)
            found.append((s * float(np.linalg.norm(end - c0)), list(c0 + s * (end - c0))))
        if found:
            x = min(found, key=lambda q: q[0])[1]
        else:
            reached = False
            x = hi[0] if z > hi[1] else lo[0]
    else:
        x = (hi if (goal == "max") != down else lo)[0]
    x = [0.0 if abs(v) < 1e-9 else float(v) for v in x]
    pred = doe_predict(fit, x)
    settings = []
    for f, v in zip(factors, x):
        settings.append({"name": f["name"], "letter": f["letter"], "unit": f["unit"], "coded": v, "value": doe_real_value(f, v),
                         "free": f["index"] not in used,
                         "edge": f["type"] == "numeric" and f["index"] in used and abs(abs(v) - 1.0) < 1e-6})
    ends = sorted((inv(lo[1]), inv(hi[1])))
    if not reached:
        notes.append({"level": "warn", "text": "The target cannot be reached in the studied range. The closest possible setting is shown."})
    p_model = fit["anova"]["model"].get("p")
    if p_model is not None and p_model >= fit["alpha"]:
        notes.append({"level": "warn", "text": f"The model as a whole is not significant (p = {p_model:.3f}), so this recommendation is not reliable."})
    cv = fit.get("curvature")
    if cv and cv.get("significant"):
        notes.insert(0, {"level": "warn", "text": (
            f"Do not rely on this setting: the curvature is significant. The center points reach {_doe_g(cv['mean_center'])} on average, the corner points "
            f"{_doe_g(cv['mean_factorial'])}. The straight-line model cannot describe this and can miss the real optimum inside the range; use a 3^k plan.")})
    elif cv and cv.get("p") is None:
        notes.insert(0, {"level": "warn", "text": "The curvature could not be tested. If the center points differ clearly from the corner points, do not rely on this setting."})
    edge = [s["name"] for s in settings if s["edge"]]
    if edge and (goal != "target" or not reached):
        notes.append({"level": "info", "text": "At the edge of the studied range: " + ", ".join(edge) + ". An even better setting may lie outside, "
                      "but the model must not be used there. Only new runs can show it."})
    if any(s["free"] for s in settings):
        notes.append({"level": "info", "text": "Not in the model, so without a recommendation: " + ", ".join(s["name"] for s in settings if s["free"])
                      + ". Choose the cheapest or most practical level."})
    notes.append({"level": "info", "text": "This is a prediction, not a measurement: carry out a few runs at this setting. The results should lie inside the prediction interval."})
    pick = int(np.argmax(y_raw)) if goal == "max" else int(np.argmin(y_raw)) if goal == "min" else int(np.argmin(np.abs(y_raw - want)))
    return {"goal": goal, "target": want if goal == "target" else None, "reached": reached, "settings": settings,
            "prediction": pred, "original": _doe_back_transform(pred, tkey), "range": ends, "notes": notes,
            "best_run": {"label": res["runs"][pick]["label"], "value": float(y_raw[pick])}}


# ===== ARE THE ASSUMPTIONS OF THE STATISTICS FULFILLED? =====
# With too few data the honest answer is "cannot be judged".
# -----------------------------------------------------------------------------
# Diagnostic checking: are the assumptions of the ANOVA plausible for this data set?
# Sources: Montgomery (2017) Ch. 3.4 / 6.2 (residual analysis: normal probability plot, residuals
# vs. run order and vs. fitted values); Shapiro & Wilk (1965); Cook & Weisberg (1982), outlier test.
# -----------------------------------------------------------------------------
DOE_DIAG_MIN_DF = 4      # with fewer error df the residuals say practically nothing
DOE_DIAG_MIN_GROUPS = 5  # settings needed to compare the scatter with the size of the result


# WHAT: Checks outliers, normal distribution, equal scatter and drift during the experiment.
# Residual = measured value - model value. OUTPUT: per check good, warn or na.
# IN THE APP: section about the assumptions in step 4.
def doe_diagnostics(res: dict) -> dict:
    """
    Checks normality, outliers, drift over the run order and constant scatter with internally
    studentized residuals r = e / (S * sqrt(1 - h)). Runs that the model reproduces exactly (h = 1)
    always have the residual 0 and carry no information; they are left out.
    Status per check: 'good', 'warn' or 'na' (cannot be judged).
    """
    from statistics import NormalDist
    fit, runs = res["fit"], res["runs"]
    df_e, s_val, alpha = fit["anova"]["error"]["df"], fit["s"], fit["alpha"]
    checks: list[dict] = []
    out = {"points": [], "excluded": 0, "checks": checks, "status": "na", "summary": "", "run_order_known": False}

    def ptext(p: float) -> str:
        return "< 0.001" if p < 0.001 else f"= {p:.3f}"

    def add(name: str, status: str, text: str) -> None:
        checks.append({"name": name, "status": status, "text": text})

    # A residual sum of squares at rounding level means: the model reproduces every value exactly
    if df_e <= 0 or not s_val or s_val <= 1e-9 * max(1.0, max(abs(r["observed"]) for r in runs)):
        out["summary"] = ("The assumptions cannot be checked: the model reproduces the measured values exactly, so there are "
                          "no residuals to look at. Add replicates or center points, or simplify the model.")
        return out

    pts = []
    for r, h in zip(runs, fit["leverage"]):
        if h >= 1.0 - 1e-8:
            out["excluded"] += 1
            continue
        pts.append({"label": f"Run {r['run_order']}" if r["run_order"] is not None else str(r["label"]), "run_order": r["run_order"],
                    "fitted": r["fitted"], "residual": r["residual"], "r": r["residual"] / (s_val * math.sqrt(1.0 - h)),
                    "setting": tuple(round(c, 6) for c in r["coded"])})
    m = len(pts)
    for pos, p in enumerate(sorted(pts, key=lambda p: p["r"]), 1):
        p["z"] = NormalDist().inv_cdf((pos - 0.5) / m)   # Source: Montgomery — plotting position (j - 0.5) / N
    r_all = np.array([p["r"] for p in pts])
    out["points"] = [{k: v for k, v in p.items() if k != "setting"} for p in pts]
    out["run_order_known"] = all(p["run_order"] is not None for p in pts)
    if df_e < DOE_DIAG_MIN_DF or m < 5:
        out["summary"] = (f"The assumptions cannot be judged: only {df_e} degree(s) of freedom are left for the error. "
                          "Look at the graphs only as a rough orientation.")
        return out

    # 1. Outliers: externally studentized residuals with Bonferroni correction
    worst = pts[int(np.argmax(np.abs(r_all)))]
    gap = df_e - worst["r"] ** 2
    p_out = 0.0 if gap <= 1e-9 else min(1.0, 2.0 * m * doe_t_sf(abs(worst["r"]) * math.sqrt((df_e - 1) / gap), df_e - 1))
    # Two replicates per setting: both residuals have the same size, so only the pair can be named
    twins = [p["label"] for p in pts if p["setting"] == worst["setting"] and abs(abs(p["r"]) - abs(worst["r"])) < 1e-6]
    if p_out < alpha and len(twins) == 2:
        add("Outliers", "warn", f"{twins[0]} and {twins[1]} have the same setting but very different results. Check both values "
            "for a typing or measuring error. Remove a value only if you find a real reason.")
    elif p_out < alpha:
        add("Outliers", "warn", f"{worst['label']} is far away from the model (studentized residual {worst['r']:.1f}). Check this value "
            "for a typing or measuring error. Remove it only if you find a real reason.")
    else:
        add("Outliers", "good", f"No clear outlier. The largest deviation is at {' and '.join(twins) if len(twins) == 2 else worst['label']} "
            f"(studentized residual {'±' + format(abs(worst['r']), '.1f') if len(twins) == 2 else format(worst['r'], '.1f')}).")

    # 2. Normal distribution of the residuals
    p_sw = doe_shapiro_p(r_all) if float(np.ptp(r_all)) > 0 else None
    if p_sw is None:
        add("Normal distribution", "na", "All residuals are equal.")
    elif p_sw < alpha:
        add("Normal distribution", "warn", f"The residuals do not look normally distributed (Shapiro-Wilk p {ptext(p_sw)}). See the normal "
            "probability plot. p-values close to the limit are then uncertain; a transformation (e.g. logarithm) can help.")
    else:
        add("Normal distribution", "good", f"No contradiction to a normal distribution (Shapiro-Wilk p = {p_sw:.2f}).")

    # 3. Same scatter everywhere: replicate groups if there are any, else single residuals
    groups: dict[tuple, list[dict]] = {}
    for p in pts:
        groups.setdefault(p["setting"], []).append(p)
    reps = [g for g in groups.values() if len(g) > 1]
    pairs = None
    if len(reps) >= DOE_DIAG_MIN_GROUPS:
        pairs = [(g[0]["fitted"], float(np.std([p["residual"] for p in g], ddof=1))) for g in reps]
    elif not reps and m >= 8:
        pairs = [(p["fitted"], abs(p["r"])) for p in pts]
    if pairs and np.ptp([a for a, _b in pairs]) > 0 and np.ptp([b for _a, b in pairs]) > 0:
        rho, p_var = doe_corr_test([a for a, _b in pairs], [b for _a, b in pairs], ranks=True)
        if p_var < alpha:
            add("Same scatter everywhere", "warn", f"The scatter seems to {'grow' if rho > 0 else 'shrink'} with the size of the result "
                f"(rank correlation {rho:.2f}, p {ptext(p_var)}). A transformation of the result (e.g. logarithm) can help.")
        else:
            add("Same scatter everywhere", "good", f"No sign that the scatter depends on the size of the result (p = {p_var:.2f}).")
    else:
        add("Same scatter everywhere", "na", "Too few different settings with a usable scatter to judge this.")

    # 4. Drift during the experiment
    if out["run_order_known"] and m >= 8:
        rho, p_run = doe_corr_test([p["run_order"] for p in pts], r_all)
        if p_run < alpha:
            add("Drift over time", "warn", f"The residuals {'rise' if rho > 0 else 'fall'} with the run order (p {ptext(p_run)}). Something may have changed during "
                "the experiment (temperature, humidity, device, operator). Ignore this if the runs were not really carried out in this order (e.g. textbook data).")
        else:
            add("Drift over time", "good", f"No trend over the run order (p = {p_run:.2f}). This only counts if the runs were really carried out in this order.")
    else:
        add("Drift over time", "na", "The run order is not known for all rows." if not out["run_order_known"] else f"Only {m} usable runs - too few to judge a trend.")

    bad = [c["name"].lower() for c in checks if c["status"] == "warn"]
    out["status"] = "warn" if bad else "good"
    out["summary"] = (
        "Check of the assumptions: please look at " + ", ".join(bad) + " (see 'Are the assumptions fulfilled?')." if bad else
        f"Check of the assumptions: nothing conspicuous. With only {m} usable runs, however, only strong violations can be detected.")
    return out


# Reads the setting for which a prediction is wanted in step 4.
def _doe_predict_inputs(plan: dict, inputs: dict) -> list | None:
    raw = inputs.get("predict")
    if not isinstance(raw, list) or not raw:
        return None
    if len(raw) != len(plan["factors"]):
        raise ValueError(f"Prediction: enter one setting for each of the {len(plan['factors'])} factors.")
    return [doe_code_value(f, v) for f, v in zip(plan["factors"], raw)]


# OUTPUT: model values for many settings at once (for the contour and overlay plot).
def doe_predict_grid(fit: dict, coded_points) -> np.ndarray:
    """Model predictions (CtPt = 0) for many coded settings at once."""
    P = np.asarray(coded_points, dtype=float)
    terms = [tuple(t) for t in fit["terms"]]
    cols = [np.ones(P.shape[0]), *doe_term_matrix(P, terms).T]
    if fit["curvature_term"]:
        cols.append(np.zeros(P.shape[0]))
    return np.column_stack(cols) @ fit["_beta"]


# OUTPUT: label of a level in real units.
def _doe_level_label(f: dict, coded: float) -> str:
    val = doe_real_value(f, coded)
    return val if isinstance(val, str) else f"{val:g}"


# ===== OVERLAY / DESIGN SPACE =====
# The map consists of 81 x 81 calculated points.
# -----------------------------------------------------------------------------
# Overlay plot: where are the limits of several results fulfilled at the same time?
# Source: Myers, Montgomery & Anderson-Cook, Response Surface Methodology (overlaid contour plots);
# FDA (2012), Quality by Design for ANDAs - IR tablets, Fig. 18 (used for validation).
# -----------------------------------------------------------------------------
DOE_OVERLAY_GRID = 81


# OUTPUT: prediction and standard deviation of one single new run.
def _doe_predict_with_sd(fit: dict, pts: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Predictions and the standard deviation of one new run at many coded settings."""
    cols = [np.ones(pts.shape[0]), *doe_term_matrix(pts, [tuple(t) for t in fit["terms"]]).T]
    if fit["curvature_term"]:
        cols.append(np.zeros(pts.shape[0]))
    X = np.column_stack(cols)
    var = np.einsum("ij,jk,ik->i", X, fit["_xtx_inv"], X) * fit["_mse"] + fit["_mse"]
    return X @ fit["_beta"], np.sqrt(np.maximum(var, 0.0))


# WHAT: Looks for the area in which ALL limits are fulfilled at the same time.
# INPUT: two factors as axes, fixed values for the rest, limits per result.
# OUTPUT: map, share of the allowed area and most robust setting.
# MEANING: Basic idea of the design space in Quality by Design (QbD).
def doe_overlay(results: list[dict], factors: list[dict], spec: dict) -> dict:
    """
    spec: {"x", "y": factor indices, "hold": [settings], "limits": {key: {"min", "max"}}, "safe": bool}
    Every limit gives a margin = distance of the prediction to the limit (>= 0: fulfilled). A setting
    is allowed when the smallest of all margins is >= 0. With "safe" the prediction interval of a
    single run must lie inside the limits, not only the predicted mean.
    """
    import itertools
    numeric = [f["index"] for f in factors if f["type"] == "numeric"]
    if len(numeric) < 2:
        raise ValueError("Overlay: at least two numeric factors are needed.")
    xi, yi = spec.get("x", numeric[0]), spec.get("y", numeric[1])
    if xi not in numeric or yi not in numeric or xi == yi:
        raise ValueError("Overlay: choose two different numeric factors for the axes.")
    hold = [0.0 if f["type"] == "numeric" else -1.0 for f in factors]
    raw = spec.get("hold")
    if isinstance(raw, list) and len(raw) == len(factors):
        for f, v in zip(factors, raw):
            if f["index"] in (xi, yi) or v is None or not str(v).strip():
                continue
            hold[f["index"]] = doe_code_value(f, v)
            if abs(hold[f["index"]]) > 1.0 + 1e-9:
                raise ValueError(f"Overlay: the fixed value of {f['name']} lies outside the studied range.")
    safe, given = bool(spec.get("safe")), spec.get("limits")
    rules: list[dict] = []
    for res in results:
        lim = given.get(res["key"]) if isinstance(given, dict) else None
        lim = lim if isinstance(lim, dict) else {}
        vals = {}
        for side in ("min", "max"):
            if str(lim.get(side) if lim.get(side) is not None else "").strip():
                vals[side] = parse_finite_float(lim[side], f"{side}. of {res['lhs_original']}")
        if len(vals) == 2 and vals["min"] >= vals["max"]:
            raise ValueError(f"Overlay: the minimum of {res['lhs_original']} must be smaller than the maximum.")
        if vals and safe and not (res["fit"]["_df_e"] > 0 and res["fit"]["s"]):
            raise ValueError(f"Overlay: the safety margin needs degrees of freedom for the error ({res['lhs_original']}).")
        tkey = res["transform"]["key"]
        for side, v in vals.items():
            z = float(_doe_apply_transform(np.array([v]), tkey, f"Overlay: limit of {res['lhs_original']}")[0])
            rules.append({"res": res, "side": side, "value": v, "z": z,
                          "sign": (1.0 if side == "min" else -1.0) * (-1.0 if tkey == "inverse" else 1.0)})
    if not rules:
        raise ValueError("Overlay: enter at least one limit.")

    # Margin = prediction - limit. Positive = limit is kept; the smallest margin decides.
    def margins(pts: np.ndarray, scaled: bool) -> list[np.ndarray]:
        out, cache = [], {}
        for r in rules:
            fit = r["res"]["fit"]
            if r["res"]["key"] not in cache:
                cache[r["res"]["key"]] = _doe_predict_with_sd(fit, pts) if safe else (doe_predict_grid(fit, pts), 0.0)
            mean, sd = cache[r["res"]["key"]]
            m = r["sign"] * (mean - r["z"])
            if safe:
                m = m - doe_t_ppf(1.0 - fit["alpha"] / 2.0, fit["_df_e"]) * sd
            if scaled:   # in units of the scatter S, so that different results can be compared
                s = fit["s"] if fit["_df_e"] > 0 and fit["s"] else 0.0
                m = m / (s if s > 1e-9 * max(1.0, abs(r["z"])) else max(float(np.ptp(r["res"]["_y_raw"])), 1e-12))
            out.append(m)
        return out

    # 1. Map over the two axes, all other factors held
    g = np.linspace(-1.0, 1.0, DOE_OVERLAY_GRID)
    gx, gy = np.meshgrid(g, g)
    pts = np.tile(np.asarray(hold), (gx.size, 1))
    pts[:, xi], pts[:, yi] = gx.ravel(), gy.ravel()
    raw_m, sc = margins(pts, False), margins(pts, True)
    total = np.min(sc, axis=0)

    # 2. Most robust setting in the whole studied range: the smallest margin is as large as possible
    def best(axes: list) -> tuple[np.ndarray, float]:
        P = np.array(list(itertools.product(*axes)), dtype=float)
        m = np.round(np.min(margins(P, True), axis=0), 9)
        k = np.lexsort((np.sum(P**2, axis=1), -m))[0]      # equal margins: closest to the middle
        return P[k], float(m[k])

    step = 0.2 if len(numeric) < 5 else 0.25
    coarse = np.linspace(-1.0, 1.0, round(2 / step) + 1)
    x_best, m_best = best([coarse if f["type"] == "numeric" else (-1.0, 1.0) for f in factors])
    for _ in range(3):
        step /= 2.0
        axes = [np.unique(np.clip(x_best[f["index"]] + np.array([-step, 0.0, step]), -1, 1)) if f["type"] == "numeric" else [x_best[f["index"]]] for f in factors]
        x_new, m_new = best(axes)
        if m_new >= m_best:
            x_best, m_best = x_new, m_new

    def real(f: dict, c: float):
        return doe_real_value(f, float(c))

    used = {i for r in rules for t in r["res"]["fit"]["terms"] for i, e in enumerate(t) if e}
    preds = []
    for res in results:
        p = doe_predict(res["fit"], list(x_best))
        o = _doe_back_transform(p, res["transform"]["key"]) or p
        preds.append({"label": res["lhs_original"], "fit": o["fit"], "pi": o.get("pi"),
                      "limits": [f"{'≥' if r['side'] == 'min' else '≤'} {r['value']:g}" for r in rules if r["res"] is res]})
    notes = []
    for res in {id(r["res"]): r["res"] for r in rules}.values():
        cv, pm = res["fit"].get("curvature"), res["fit"]["anova"]["model"].get("p")
        if cv and cv.get("significant"):
            notes.append(f"{res['lhs_original']}: the curvature is significant, so the straight-line model and its boundary are not reliable.")
        if pm is not None and pm >= res["fit"]["alpha"]:
            notes.append(f"{res['lhs_original']}: the model is not significant (p = {pm:.2f}), so its boundary is not reliable.")
    inv = {k: v[3] for k, v in DOE_TRANSFORMS.items()}
    values = [{"label": res["lhs_original"], "z": [[float(f"{inv[res['transform']['key']](float(v)):.5g}") for v in row]
                                                  for row in doe_predict_grid(res["fit"], pts).reshape(gx.shape)]} for res in results]
    fx, fy = factors[xi], factors[yi]
    return {
        "x_index": xi, "y_index": yi, "xname": _doe_factor_label(fx), "yname": _doe_factor_label(fy),
        "x": [fx["center"] + float(c) * fx["half"] for c in g], "y": [fy["center"] + float(c) * fy["half"] for c in g],
        "total": np.clip(total, -1e6, 1e6).reshape(gx.shape).tolist(), "values": values, "safe": safe,
        "rules": [{"label": f"{r['res']['lhs_original']} {'≥' if r['side'] == 'min' else '≤'} {r['value']:g}", "margin": m.reshape(gx.shape).tolist(),
                   "crosses": bool(m.min() < 0 <= m.max()), "always": bool(m.min() >= 0), "never": bool(m.max() < 0)} for r, m in zip(rules, raw_m)],
        "held": [f"{f['name']} = {_doe_level_label(f, hold[f['index']])}{' ' + f['unit'] if f['unit'] else ''}" for f in factors if f["index"] not in (xi, yi)],
        "share": float(np.mean(total >= 0)), "possible": m_best >= 0,
        "best": {"settings": [{"name": f["name"], "letter": f["letter"], "unit": f["unit"], "value": real(f, x_best[f["index"]]), "free": f["index"] not in used} for f in factors],
                 "margin_s": m_best, "predictions": preds},
        "notes": notes,
    }
