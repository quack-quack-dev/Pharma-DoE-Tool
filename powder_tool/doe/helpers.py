# ===== DOE: SMALL HELPER FUNCTIONS =====
# WHAT: Formats numbers, factor names and equations and writes CSV files for German Excel.
# USED BY: doe/api.py, doe/analysis.py, doe/data_input.py, doe/plots.py.
# MAIN FUNCTIONS: _doe_plan_from_inputs(), _doe_german_csv(), _doe_equation_text().
"""Small shared DoE helpers: labels, equations, German CSV, JSON clean-up."""

from __future__ import annotations

import csv
import io
import math

import numpy as np

from .core import (
    doe_build_design,
)


# =============================================================================
# MODULE E2: DoE API ADAPTERS (/api/doe_design, /api/doe_analyze), CSV TEMPLATES & EXPORTS
# Attaches names, units and response labels to the name-free calculations of Module E.
# =============================================================================

# Sieve stack that is preset in the table template for step 3.
# Source: HHU Düsseldorf PD01 sieve stack (Ph. Eur. 2.9.38) — apertures pre-filled in the sieve table
DOE_TEMPLATE_MESH_UM = (1600, 1400, 1000, 800, 630, 400, 315, 125, 0)
# Tolerance (coded units) when matching uploaded factor values to planned runs
DOE_MATCH_TOL = 1e-4
DOE_INDEPENDENCE_NOTE = (
    "Factors must be adjustable independently of each other. Example of confounded factors: if the binder "
    "is dissolved in the granulation liquid and the L/S ratio is a factor, every change of L/S also changes the "
    "binder amount - the two effects cannot be separated. Add the binder dry instead, or use the binder "
    "concentration of the liquid as the factor."
)


# Turns numpy numbers into normal numbers, so that the result can be sent as JSON.
def _doe_json_safe(obj):
    """Converts numpy types and non-finite floats (NaN/Inf -> None) for strict JSON; drops private keys."""
    if isinstance(obj, dict):
        return {k: _doe_json_safe(v) for k, v in obj.items() if not str(k).startswith("_")}
    if isinstance(obj, (list, tuple)):
        return [_doe_json_safe(v) for v in obj]
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (float, np.floating)):
        val = float(obj)
        return val if math.isfinite(val) else None
    if isinstance(obj, np.ndarray):
        return _doe_json_safe(obj.tolist())
    return obj


# OUTPUT: number with a decimal comma for German Excel.
def _de_num(value) -> str:
    """Number for German Excel CSV: up to 12 significant digits with a decimal comma; '' for missing."""
    if value is None:
        return ""
    if isinstance(value, (bool, np.bool_)):
        return "yes" if value else "no"
    if isinstance(value, (int, np.integer)):
        return str(int(value))
    if isinstance(value, (float, np.floating)):
        val = float(value)
        if not math.isfinite(val):
            return ""
        return f"{val:.12g}".replace(".", ",")
    return str(value)


# OUTPUT: complete CSV file with semicolon and decimal comma.
def _doe_german_csv(header: list[str], rows: list[list]) -> bytes:
    """German Excel CSV: UTF-8 BOM, semicolon delimiter, decimal comma (as in the Compare tab export)."""
    # For German Excel (UTF-8 BOM, semicolon delimiter, decimal comma)
    sio = io.StringIO()
    writer = csv.writer(sio, delimiter=";")
    writer.writerow(header)
    writer.writerows([[_de_num(c) for c in r] for r in rows])
    return ("\ufeff" + sio.getvalue()).encode("utf-8")


# OUTPUT: name of a factor with its unit.
def _doe_factor_label(f: dict) -> str:
    return f"{f['name']} [{f['unit']}]" if f.get("unit") else f["name"]


# OUTPUT: levels of a factor as text.
def _doe_level_text(f: dict) -> str:
    if f["type"] == "categorical":
        return f"{f['levels'][0]} (-1) / {f['levels'][1]} (+1)"
    return f"{f['low']:g} (-1) / {f['mid']:g} (mid) / {f['high']:g} (+1)"


# OUTPUT: term with real factor names, e.g. "AB" -> "L/S ratio × Time".
def _doe_term_name(term: tuple[int, ...], factors: list[dict]) -> str:
    """Term with factor names: 'L/S ratio', 'L/S ratio × Time', 'L/S ratio²'."""
    parts = []
    for i, e in enumerate(term):
        if e == 1:
            parts.append(factors[i]["name"])
        elif e == 2:
            parts.append(factors[i]["name"] + "²")
    return " × ".join(parts)


# OUTPUT: one building block of the equation in real units.
def _doe_monomial_text(exps: list[int], factors: list[dict]) -> str:
    parts = []
    for i, e in enumerate(exps):
        if e == 1:
            parts.append(factors[i]["name"])
        elif e > 1:
            parts.append(f"{factors[i]['name']}^{e}")
    return "·".join(parts)


# OUTPUT: the model equation as readable text.
def _doe_equation_text(lhs: str, pairs: list[tuple[str, float]]) -> str:
    """'y = b0 + b1·x1 − b2·x2' with 6 significant digits (full precision is in results.json)."""
    out = f"{lhs} = "
    first = True
    for name, coef in pairs:
        mag = f"{abs(coef):.6g}"
        sign = "-" if coef < 0 else "+"
        if first:
            out += ("-" if coef < 0 else "") + mag + (f"·{name}" if name else "")
            first = False
        else:
            out += f" {sign} {mag}" + (f"·{name}" if name else "")
    return out


# Rebuilds the plan for every analysis. The same seed gives the same plan, so the server does
# not have to store anything between two requests.
def _doe_plan_from_inputs(inputs: dict) -> dict:
    """Accepts either the plan description at top level or under 'design'."""
    desc = inputs.get("design") if isinstance(inputs.get("design"), dict) else inputs
    return doe_build_design(desc)


# -----------------------------------------------------------------------------
# Plain-language interpretation of one analysed response (for users without statistics
# background). Uses only numbers that doe_fit already computed; nothing is re-estimated.
# Sources: Montgomery (2017) Ch. 6 (effects, curvature, lack of fit), Ch. 10 (R², R² pred);
# Lenth (1989) for unreplicated plans.
# -----------------------------------------------------------------------------

# OUTPUT: short number for the explanation sentences.
def _doe_g(v: float, sig: int = 3) -> str:
    """Compact number text with `sig` significant digits (no exponent for usual lab values)."""
    if v is None or not math.isfinite(v):
        return "-"
    if v == 0:
        return "0"
    a = abs(v)
    if a >= 1e5 or a < 1e-3:
        return f"{v:.{sig - 1}e}"
    digits = max(0, sig - 1 - int(math.floor(math.log10(a))))
    return f"{v:.{digits}f}"


# OUTPUT: p-value as text in brackets.
def _doe_p_text(p) -> str:
    if p is None:
        return ""
    return " (p < 0.001)" if p < 0.001 else f" (p = {p:.3f})"
