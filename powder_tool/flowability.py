"""Flowability: densities, Carr index, Hausner ratio, angle of repose and flow through an orifice."""

from __future__ import annotations

import math

from .numeric import _compute_mean_sd, _format_input_float, parse_finite_float


# Source: Ph. Eur. 2.9.34 & 2.9.36 — optional per-CSV flowability columns read from first data row
COMPARE_FLOW_COLUMNS = (
    "powder_mass_g",
    "v0_ml",
    "vf_ml",
    "aor_height_mm",
    "aor_diameter_mm",
    "aor_base_height_mm",
)


# Source: Ph. Eur. 2.9.36, Tables 2.9.36.-1 & 2.9.36.-2 — "Good" flowability upper limits for shaded plot zone
COMPARE_FLOW_SPECS = (
    ("carr", "Carr index", "%", 15.0),
    ("hausner", "Hausner ratio", "", 1.18),
    ("aor", "Angle of repose", "°", 35.0),
)


# Source: Ph. Eur. 2.9.16 (Flowability): fixed test mass = 100 g
ORIFICE_FIXED_MASS_G = 100.0


# Source: Ph. Eur. 2.9.36 (Flow through an orifice): fixed-time method = 10 s
ORIFICE_FIXED_TIME_S = 10.0


# Source: SI Brochure, 9th ed. (BIPM), Table 7 (centi = 10^-2, milli = 10^-3): 1 cm = 10 mm
MM_PER_CM = 10.0


# Source: SI Brochure, 9th ed. (BIPM): Supported length units for angle of repose measurements
SUPPORTED_LENGTH_UNITS = ("cm", "mm")


# Source: Ph. Eur. 2.9.34 & 2.9.36 / HHU Düsseldorf PD01 CSV schema for flowability batch data
REQUIRED_FLOWABILITY_COLUMNS = (
    "sample_code",
    "group_run",
    "mass_g",
    "v0_ml",
    "vt_ml",
    "total_height_mm",
    "h_base_mm",
    "diameter_mm",
)


def validate_carr_hausner_data(mass_g, v0_ml, vf_ml) -> tuple[float, float, float]:
    """
    Validates inputs for Bulk Density, Tapped Density, Carr's Compressibility Index,
    and Hausner Ratio.

    Returns (mass_g, v0_ml, vf_ml) as finite floats.
    """
    mass_clean = parse_finite_float(mass_g, "mass_g")
    v0_clean = parse_finite_float(v0_ml, "v0_ml")
    vf_clean = parse_finite_float(vf_ml, "vf_ml")

    # Source: Ph. Eur. 2.9.34 (Bulk Density and Tapped Density of Powders) — m > 0, V_0 > 0, V_f > 0
    if mass_clean <= 0.0:
        raise ValueError(f"Powder mass 'mass_g' must be > 0 g (received {mass_clean} g).")
    if v0_clean <= 0.0:
        raise ValueError(f"Unsettled bulk volume 'v0_ml' must be > 0 mL (received {v0_clean} mL).")
    if vf_clean <= 0.0:
        raise ValueError(f"Tapped volume 'vf_ml' must be > 0 mL (received {vf_clean} mL).")

    # Source: Ph. Eur. 2.9.34 & 2.9.36 — tapping consolidates the powder bed, requiring V_0 >= V_f
    if v0_clean < vf_clean:
        raise ValueError(
            f"Unsettled volume v0_ml ({v0_clean} mL) cannot be smaller than tapped volume "
            f"vf_ml ({vf_clean} mL). Ensure V_0 >= V_f."
        )

    return (mass_clean, v0_clean, vf_clean)


def validate_angle_of_repose_data(
    total_height,
    diameter,
    base_height=0.0,
    unit="cm",
) -> dict:
    """
    Validates inputs for the Angle of Repose (fixed-base cone method) with optional
    pedestal base-height subtraction and SI unit conversion between cm and mm.

    Returns a dictionary containing validated dimensions in both the input unit
    and normalized cm/mm values.
    """
    if not isinstance(unit, str):
        raise ValueError(
            f"Length 'unit' must be a string ('cm' or 'mm'), received {type(unit).__name__}."
        )
    unit_clean = unit.strip().lower()
    if unit_clean not in SUPPORTED_LENGTH_UNITS:
        raise ValueError(
            f"Unsupported length unit {unit!r}. Allowed units are 'cm' or 'mm'."
        )

    h_total = parse_finite_float(total_height, "total_height")
    d_val = parse_finite_float(diameter, "diameter")
    h_base = parse_finite_float(base_height, "base_height")

    # Source: Ph. Eur. 2.9.36 (Powder Flow, Angle of Repose) — physical dimensions h_total > 0, d > 0, h_base >= 0
    if h_total <= 0.0:
        raise ValueError(
            f"Total height must be > 0 {unit_clean} (received {h_total} {unit_clean})."
        )
    if d_val <= 0.0:
        raise ValueError(
            f"Cone base diameter must be > 0 {unit_clean} (received {d_val} {unit_clean})."
        )
    if h_base < 0.0:
        raise ValueError(
            f"Base/pedestal height cannot be negative (received {h_base} {unit_clean})."
        )

    # Source: HHU Düsseldorf Pharmaceutical Technology Lab Protocol (PD01) / Ph. Eur. 2.9.36 —
    # Net powder cone height h_cone = h_total - h_base must be strictly positive
    cone_height = h_total - h_base
    if cone_height <= 0.0:
        raise ValueError(
            f"Net cone height (total_height - base_height = {h_total} - {h_base} = {cone_height} "
            f"{unit_clean}) must be > 0 {unit_clean}."
        )

    # Source: SI Brochure, 9th ed. (BIPM): 1 cm = 10 mm
    if unit_clean == "cm":
        cone_height_cm = cone_height
        cone_height_mm = cone_height * MM_PER_CM  # Source: SI Brochure, 9th ed. (BIPM): 1 cm = 10 mm
        diameter_cm = d_val
        diameter_mm = d_val * MM_PER_CM  # Source: SI Brochure, 9th ed. (BIPM): 1 cm = 10 mm
    else:
        cone_height_mm = cone_height
        cone_height_cm = cone_height / MM_PER_CM  # Source: SI Brochure, 9th ed. (BIPM): 1 cm = 10 mm
        diameter_mm = d_val
        diameter_cm = d_val / MM_PER_CM  # Source: SI Brochure, 9th ed. (BIPM): 1 cm = 10 mm

    # Source: IEEE 754-2019 — verify unit-converted dimensions remain finite (guard against * 10 overflow)
    if not all(math.isfinite(v) for v in (cone_height_cm, cone_height_mm, diameter_cm, diameter_mm)):
        raise ValueError(
            "Angle of repose dimensions overflow finite floating-point limits during unit conversion."
        )

    return {
        "unit": unit_clean,
        "total_height": h_total,
        "base_height": h_base,
        "cone_height": cone_height,
        "diameter": d_val,
        "cone_height_cm": cone_height_cm,
        "cone_height_mm": cone_height_mm,
        "diameter_cm": diameter_cm,
        "diameter_mm": diameter_mm,
    }


def validate_flow_rate_data(mass_g, flow_time_s) -> tuple[float, float]:
    """
    Validates inputs for mass flow rate through an orifice (Q = m / t).

    Returns (mass_g, flow_time_s) as finite floats.
    """
    mass_clean = parse_finite_float(mass_g, "mass_g")
    time_clean = parse_finite_float(flow_time_s, "flow_time_s")

    # Source: Ph. Eur. 2.9.16 (Flowability) — sample mass m > 0 g and efflux time t > 0 s
    if mass_clean <= 0.0:
        raise ValueError(f"Powder mass 'mass_g' must be > 0 g (received {mass_clean} g).")
    if time_clean <= 0.0:
        raise ValueError(f"Flow time 'flow_time_s' must be > 0 s (received {time_clean} s).")

    return (mass_clean, time_clean)


def classify_carr_index(carr_index: float) -> str:
    """
    Maps Carr's Compressibility Index (%) to the Ph. Eur. 2.9.36 Table 2.9.36.-2
    flowability classification scale.
    """
    ci = parse_finite_float(carr_index, "Carr's Index [%]")
    # Compressibility Index CI = 100 * (V_0 - V_f) / V_0 is bounded to [0, 100) for V_0 >= V_f > 0
    # Source: Ph. Eur. 2.9.36 (Powder flow)
    if ci < 0.0 or ci >= 100.0:
        raise ValueError(
            f"Carr's Index [%] must be in [0, 100) (received {ci})."
        )

    if ci <= 10.0:    # Source: Ph. Eur. 2.9.36, Table 2.9.36.-2 (<= 10%: Excellent)
        return "Excellent"
    elif ci <= 15.0:  # Source: Ph. Eur. 2.9.36, Table 2.9.36.-2 (11-15%: Good)
        return "Good"
    elif ci <= 20.0:  # Source: Ph. Eur. 2.9.36, Table 2.9.36.-2 (16-20%: Fair)
        return "Fair"
    elif ci <= 25.0:  # Source: Ph. Eur. 2.9.36, Table 2.9.36.-2 (21-25%: Passable)
        return "Passable"
    elif ci <= 31.0:  # Source: Ph. Eur. 2.9.36, Table 2.9.36.-2 (26-31%: Poor)
        return "Poor"
    elif ci <= 37.0:  # Source: Ph. Eur. 2.9.36, Table 2.9.36.-2 (32-37%: Very poor)
        return "Very poor"
    else:             # Source: Ph. Eur. 2.9.36, Table 2.9.36.-2 (> 37%: Very, very poor)
        return "Very, very poor"


def classify_hausner_ratio(hausner_ratio: float) -> str:
    """
    Maps the Hausner Ratio (-) to the Ph. Eur. 2.9.36 Table 2.9.36.-2
    flowability classification scale.
    """
    hr = parse_finite_float(hausner_ratio, "Hausner Ratio [-]")
    # Hausner Ratio HR = V_0 / V_f >= 1.0 for V_0 >= V_f > 0
    # Source: Ph. Eur. 2.9.36 (Powder flow)
    if hr < 1.0:
        raise ValueError(
            f"Hausner Ratio [-] must be >= 1.0 (received {hr})."
        )

    if hr <= 1.11:    # Source: Ph. Eur. 2.9.36, Table 2.9.36.-2 (1.00-1.11: Excellent)
        return "Excellent"
    elif hr <= 1.18:  # Source: Ph. Eur. 2.9.36, Table 2.9.36.-2 (1.12-1.18: Good)
        return "Good"
    elif hr <= 1.25:  # Source: Ph. Eur. 2.9.36, Table 2.9.36.-2 (1.19-1.25: Fair)
        return "Fair"
    elif hr <= 1.34:  # Source: Ph. Eur. 2.9.36, Table 2.9.36.-2 (1.26-1.34: Passable)
        return "Passable"
    elif hr <= 1.45:  # Source: Ph. Eur. 2.9.36, Table 2.9.36.-2 (1.35-1.45: Poor)
        return "Poor"
    elif hr <= 1.59:  # Source: Ph. Eur. 2.9.36, Table 2.9.36.-2 (1.46-1.59: Very poor)
        return "Very poor"
    else:             # Source: Ph. Eur. 2.9.36, Table 2.9.36.-2 (> 1.60: Very, very poor)
        return "Very, very poor"


def classify_angle_of_repose(alpha_deg: float) -> str:
    """
    Maps the Angle of Repose (degrees) to the Ph. Eur. 2.9.36 Table 2.9.36.-1
    flowability classification scale.
    """
    alpha = parse_finite_float(alpha_deg, "Angle of Repose [deg]")
    # Angle of repose alpha = arctan(2*h / d) is strictly within (0, 90) degrees for h > 0, d > 0
    # Source: Ph. Eur. 2.9.36 (Powder flow)
    if alpha <= 0.0 or alpha >= 90.0:
        raise ValueError(
            f"Angle of Repose [deg] must be strictly between 0 and 90 degrees (received {alpha})."
        )

    if alpha < 25.0:    # Source: Ph. Eur. 2.9.36, Table 2.9.36.-1 (lower bound is 25 deg; < 25 deg is below table range)
        return "Excellent (< 25°; below Table 2.9.36.-1 range)"
    elif alpha <= 30.0:  # Source: Ph. Eur. 2.9.36, Table 2.9.36.-1 (25-30 deg: Excellent)
        return "Excellent"
    elif alpha <= 35.0:  # Source: Ph. Eur. 2.9.36, Table 2.9.36.-1 (31-35 deg: Good)
        return "Good"
    elif alpha <= 40.0:  # Source: Ph. Eur. 2.9.36, Table 2.9.36.-1 (36-40 deg: Fair - aid not needed)
        return "Fair (aid not needed)"
    elif alpha <= 45.0:  # Source: Ph. Eur. 2.9.36, Table 2.9.36.-1 (41-45 deg: Passable - may hang up)
        return "Passable (may hang up)"
    elif alpha <= 55.0:  # Source: Ph. Eur. 2.9.36, Table 2.9.36.-1 (46-55 deg: Poor - must agitate, vibrate)
        return "Poor (must agitate, vibrate)"
    elif alpha <= 65.0:  # Source: Ph. Eur. 2.9.36, Table 2.9.36.-1 (56-65 deg: Very poor)
        return "Very poor"
    else:                # Source: Ph. Eur. 2.9.36, Table 2.9.36.-1 (> 66 deg: Very, very poor)
        return "Very, very poor"


def analyze_carr_hausner(mass_g, v0_ml, vf_ml) -> dict:
    """
    Calculates Bulk Density, Tapped Density, Carr's Compressibility Index,
    Hausner Ratio, and Ph. Eur. 2.9.36 classifications.
    """
    validated = validate_carr_hausner_data(mass_g, v0_ml, vf_ml)
    if isinstance(validated, dict):
        m = validated["mass_g"]
        v0 = validated["v0_ml"]
        vf = validated["vf_ml"]
    elif isinstance(validated, (tuple, list)) and len(validated) == 3:
        m, v0, vf = validated
    else:
        m = parse_finite_float(mass_g, "Powder mass [g]")
        v0 = parse_finite_float(v0_ml, "Poured volume V0 [mL]")
        vf = parse_finite_float(vf_ml, "Tapped volume Vf [mL]")

    # Bulk (poured) density: rho_bulk = m / V_0 [g/mL]
    # Source: Ph. Eur. 2.9.34 (Bulk density and tapped density of powders)
    rho_bulk = m / v0

    # Tapped density: rho_tapped = m / V_f [g/mL]
    # Source: Ph. Eur. 2.9.34 (Bulk density and tapped density of powders)
    rho_tapped = m / vf

    # Compressibility Index (Carr's Index): CI = 100 * (V_0 - V_f) / V_0 [%]
    # Source: Ph. Eur. 2.9.36 (Powder flow)
    carr_index = ((v0 - vf) / v0) * 100.0

    # Hausner Ratio: HR = V_0 / V_f [-]
    # Source: Ph. Eur. 2.9.36 (Powder flow)
    hausner_ratio = v0 / vf

    for label, val in (
        ("Bulk Density [g/mL]", rho_bulk),
        ("Tapped Density [g/mL]", rho_tapped),
        ("Carr's Index [%]", carr_index),
        ("Hausner Ratio [-]", hausner_ratio),
    ):
        if not math.isfinite(val):
            raise ValueError(f"Numerical overflow while computing {label}.")

    ci_rating = classify_carr_index(carr_index)
    hr_rating = classify_hausner_ratio(hausner_ratio)

    return {
        "bulk_density_g_ml": round(rho_bulk, 4),
        "tapped_density_g_ml": round(rho_tapped, 4),
        "carr_index_pct": round(carr_index, 4),
        "hausner_ratio": round(hausner_ratio, 4),
        "ci_rating": ci_rating,
        "hr_rating": hr_rating,
    }


def analyze_angle_of_repose(total_height, diameter, base_height=0.0, unit="cm") -> dict:
    """
    Calculates the Angle of Repose from cone total height, optional base height,
    and cone base diameter, and classifies flowability per Ph. Eur. 2.9.36.
    """
    valid = validate_angle_of_repose_data(
        total_height,
        diameter,
        base_height=base_height,
        unit=unit,
    )

    cone_height = valid["cone_height"]
    diam = valid["diameter"]
    unit_norm = valid["unit"]

    # Angle of repose: tan(alpha) = h / r = (2 * h) / d  =>  alpha = atan2(h, d / 2) [deg] (overflow-safe)
    # Source: Ph. Eur. 2.9.36 (Powder flow: Angle of repose)
    alpha_deg = math.degrees(math.atan2(cone_height, diam / 2.0))
    aor_rating = classify_angle_of_repose(alpha_deg)

    if "cone_height_cm" in valid and "cone_height_mm" in valid:
        cone_height_cm = valid["cone_height_cm"]
        cone_height_mm = valid["cone_height_mm"]
    elif unit_norm == "cm":
        cone_height_cm = cone_height
        cone_height_mm = cone_height * MM_PER_CM  # Source: SI Brochure (BIPM): 1 cm = 10 mm
    elif unit_norm == "mm":
        cone_height_mm = cone_height
        cone_height_cm = cone_height / MM_PER_CM  # Source: SI Brochure (BIPM): 1 mm = 0.1 cm
    else:
        raise ValueError(f"Unsupported length unit '{unit_norm}'. Expected 'cm' or 'mm'.")

    return {
        "unit": unit_norm,
        "total_height": round(valid["total_height"], 4),
        "base_height": round(valid["base_height"], 4),
        "cone_height": round(cone_height, 4),
        "cone_height_cm": round(cone_height_cm, 4),
        "cone_height_mm": round(cone_height_mm, 4),
        "diameter": round(diam, 4),
        "angle_of_repose_deg": round(alpha_deg, 4),
        "aor_rating": aor_rating,
    }


def analyze_flow_rate(method: str, measured_value=None, mass_g=None, flow_time_s=None) -> dict:
    """
    Calculates orifice mass flow rate [g/s] and normalized flow time per 100 g [s/100 g]
    without premature input rounding.
    """
    if not isinstance(method, str):
        raise ValueError(
            "Flow rate method must be a string ('fixed_mass', 'fixed_time', or 'custom')."
        )

    method_norm = method.strip().lower()

    if method_norm == "fixed_mass":
        if measured_value is None:
            raise ValueError(
                "Method 'fixed_mass' requires 'measured_value' (measured flow time in seconds)."
            )
        m = ORIFICE_FIXED_MASS_G  # Source: Ph. Eur. 2.9.16 (Flowability): fixed test mass = 100 g
        t = measured_value
    elif method_norm == "fixed_time":
        if measured_value is None:
            raise ValueError(
                "Method 'fixed_time' requires 'measured_value' (measured powder mass in grams)."
            )
        m = measured_value
        t = ORIFICE_FIXED_TIME_S  # Source: Ph. Eur. 2.9.36 (Flow through an orifice): fixed-time method = 10 s
    elif method_norm == "custom":
        if mass_g is None or flow_time_s is None:
            raise ValueError(
                "Method 'custom' requires both 'mass_g' and 'flow_time_s'."
            )
        m = mass_g
        t = flow_time_s
    else:
        raise ValueError(
            f"Unknown flow rate method '{method}'. Allowed methods: 'fixed_mass', 'fixed_time', 'custom'."
        )

    validated = validate_flow_rate_data(m, t)
    if isinstance(validated, dict):
        m_val = validated["mass_g"]
        t_val = validated["flow_time_s"]
    elif isinstance(validated, (tuple, list)) and len(validated) == 2:
        m_val, t_val = validated
    else:
        m_val = parse_finite_float(m, "Powder mass [g]")
        t_val = parse_finite_float(t, "Flow time [s]")

    # Mass flow rate through an orifice: Q = m / t [g/s]
    # Source: Ph. Eur. 2.9.36 (Flow through an orifice)
    flow_rate_g_s = m_val / t_val

    # Normalized flow time per 100 g of powder: t_100g = (100 * t) / m [s / 100 g]
    # Source: Ph. Eur. 2.9.16 (Flowability: time required for 100 g sample to flow through funnel)
    time_per_100g_s = (ORIFICE_FIXED_MASS_G * t_val) / m_val

    if not (math.isfinite(flow_rate_g_s) and math.isfinite(time_per_100g_s)):
        raise ValueError("Numerical overflow while computing flow rate metrics.")

    return {
        "method": method_norm,
        "mass_g": round(m_val, 4),
        "flow_time_s": round(t_val, 4),
        "flow_rate_g_s": round(flow_rate_g_s, 4),
        "time_per_100g_s": round(time_per_100g_s, 4),
    }


# Upper limits on the request size of the merged flowability tab (Zero-Crash Protocol, AGENTS.md rule 3)
MAX_FLOW_BATCHES = 50


MAX_FLOW_RUNS = 200


MAX_FLOW_NAME_LEN = 120


# Run fields of the merged flowability tab: (key, label shown in error messages)
FLOW_RUN_FIELDS = (
    ("m", "m"),
    ("v0", "V0"),
    ("vf", "Vf"),
    ("ht", "h_total"),
    ("hb", "h_base"),
    ("d", "d"),
    ("fm", "orifice m"),
    ("ft", "orifice t"),
)


# Seven flow classes shared by Table 2.9.36.-1 and Table 2.9.36.-2, best to worst
# Source: Ph. Eur. 2.9.36, Table 2.9.36.-1 and Table 2.9.36.-2
FLOW_CLASS_NAMES = ("Excellent", "Good", "Fair", "Passable", "Poor", "Very poor", "Very, very poor")


# Drawing range of each relative-ranking scale: 8 edges for 7 equal-width class bands.
# The 6 inner edges are the Ph. Eur. class limits; the two outer edges only bound the drawing.
# Source: Ph. Eur. 2.9.36, Table 2.9.36.-2 (Carr index 10/15/20/25/31/37 %, Hausner ratio 1.11/1.18/1.25/1.34/1.45/1.59)
# Source: Ph. Eur. 2.9.36, Table 2.9.36.-1 (angle of repose 30/35/40/45/55/65 deg)
FLOW_SCALE_EDGES = {
    "ci": (0.0, 10.0, 15.0, 20.0, 25.0, 31.0, 37.0, 50.0),
    "hr": (1.0, 1.11, 1.18, 1.25, 1.34, 1.45, 1.59, 1.8),
    "aor": (25.0, 30.0, 35.0, 40.0, 45.0, 55.0, 65.0, 75.0),
}


# Plausibility limits: a single run below these values lies outside the Ph. Eur. relative ranking
# Source: Ph. Eur. 2.9.36, Table 2.9.36.-2 (Carr index ranking starts at 1 %: "1-10 Excellent")
FLOW_CI_MIN_PLAUSIBLE_PCT = 1.0


# Source: Ph. Eur. 2.9.36, Table 2.9.36.-1 (angle of repose ranking starts at 25 deg: "25-30 Excellent")
FLOW_AOR_MIN_PLAUSIBLE_DEG = 25.0


FLOW_OUTSIDE_RANKING_MSG = (
    "The result is outside the Ph. Eur. 2.9.36 relative ranking. Please check the measurements again."
)


def _flow_class_index(rating: str) -> int:
    """Maps a Ph. Eur. 2.9.36 rating text to its class index 0 (Excellent) ... 6 (Very, very poor)."""
    text = str(rating).strip().lower()
    for idx in range(len(FLOW_CLASS_NAMES) - 1, -1, -1):
        if text.startswith(FLOW_CLASS_NAMES[idx].lower()):
            return idx
    raise ValueError(f"Unknown Ph. Eur. 2.9.36 flow class {rating!r}.")


def _flow_cell(run: dict, key: str, label: str, run_no: int) -> float | None:
    """Returns None for a blank cell, otherwise a strict finite float (AGENTS.md rule 3)."""
    raw = run.get(key, "")
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return None
    if not isinstance(raw, (str, int, float)) or isinstance(raw, bool):
        raise ValueError(f"Run {run_no}: {label} must be a number or text, received {type(raw).__name__}.")
    return parse_finite_float(raw, f"Run {run_no} {label}")


def _flow_metric_summary(values: list[float], runs: list[int], cls_fn, decimals: int) -> dict | None:
    """Mean, SD (only n >= 3), class and per-run values of one flowability metric."""
    if not values:
        return None
    raw_mean, _, rounded_sd = _compute_mean_sd(values)
    rating = cls_fn(raw_mean)
    return {
        "n": len(values),
        "mean": round(raw_mean, 6),
        "sd": rounded_sd,
        "decimals": decimals,
        "rating": rating,
        "class_index": _flow_class_index(rating),
        "runs": [{"run": r, "value": round(v, 6)} for r, v in zip(runs, values)],
    }


def analyze_flowability_runs(runs) -> dict:
    """
    Evaluates all runs of one batch for the merged Flowability Calculations tab.

    Blank rows are ignored. A test is evaluated for a run only when all its fields
    are filled; partly filled tests, unparsable numbers and physically impossible
    values (V_f > V_0, h_base >= h_total, ...) are reported per run and that run is
    left out of the affected results (AGENTS.md rule 8: never clamped or swapped).
    """
    if not isinstance(runs, list):
        raise ValueError("'runs' must be a list of run objects.")
    if len(runs) > MAX_FLOW_RUNS:
        raise ValueError(f"A batch can hold at most {MAX_FLOW_RUNS} runs (received {len(runs)}).")

    vals = {k: [] for k in ("ci", "hr", "aor", "bulk", "tapped", "hcone", "t100")}
    run_nos = {k: [] for k in ("ci", "aor", "t100")}
    errors: list[str] = []
    flags: list[str] = []
    valid_runs: set[int] = set()
    t100_per_run: list[float | None] = []

    for idx, run in enumerate(runs, start=1):
        if not isinstance(run, dict):
            raise ValueError(f"Run {idx} must be an object with the measurement fields.")
        t100_per_run.append(None)
        cells = {}
        try:
            for key, label in FLOW_RUN_FIELDS:
                cells[key] = _flow_cell(run, key, label, idx)
        except ValueError as exc:
            errors.append(str(exc))
            continue

        # --- Carr index & Hausner ratio (needs m, V0 and Vf) ---
        density = (cells["m"], cells["v0"], cells["vf"])
        if any(v is not None for v in density):
            if any(v is None for v in density):
                errors.append(f"Run {idx}: Carr & Hausner needs m, V0 and Vf. This run is left out of Carr index and Hausner ratio.")
            elif density[2] > density[1] > 0.0 and density[0] > 0.0:
                # Source: Ph. Eur. 2.9.34 (tapping can only consolidate the powder: V_f <= V_0); AGENTS.md rule 8
                errors.append(
                    f"Run {idx}: V_f ({_format_input_float(density[2])} mL) is larger than V_0 "
                    f"({_format_input_float(density[1])} mL). This run is left out of bulk and tapped "
                    "density, Carr index and Hausner ratio."
                )
            else:
                try:
                    ch = analyze_carr_hausner(*density)
                except ValueError as exc:
                    errors.append(f"Run {idx}: {exc}")
                else:
                    m_val, v0_val, vf_val = density
                    # Carr index CI = 100 * (V_0 - V_f) / V_0 [%] (unrounded for the batch statistics)
                    # Source: Ph. Eur. 2.9.36 (Powder flow: compressibility index)
                    ci = ((v0_val - vf_val) / v0_val) * 100.0
                    # Hausner ratio HR = V_0 / V_f [-]
                    # Source: Ph. Eur. 2.9.36 (Powder flow: Hausner ratio)
                    hr = v0_val / vf_val
                    vals["ci"].append(ci)
                    vals["hr"].append(hr)
                    # Bulk density m / V_0 and tapped density m / V_f [g/mL]
                    # Source: Ph. Eur. 2.9.34 (Bulk density and tapped density of powders)
                    vals["bulk"].append(m_val / v0_val)
                    vals["tapped"].append(m_val / vf_val)
                    run_nos["ci"].append(idx)
                    valid_runs.add(idx)
                    _ = ch
                    # Source: Ph. Eur. 2.9.36, Table 2.9.36.-2 (ranking starts at a Carr index of 1 %)
                    if ci < FLOW_CI_MIN_PLAUSIBLE_PCT:
                        flags.append(f"Run {idx}: Carr index {ci:.1f} % is below {FLOW_CI_MIN_PLAUSIBLE_PCT:g} %.")

        # --- Angle of repose (needs h_total and d; h_base blank = 0) ---
        angle = (cells["ht"], cells["hb"], cells["d"])
        if any(v is not None for v in angle):
            if cells["ht"] is None or cells["d"] is None:
                errors.append(f"Run {idx}: Angle needs h_total and d. This run is left out of the angle of repose.")
            else:
                h_base = 0.0 if cells["hb"] is None else cells["hb"]
                try:
                    aor = analyze_angle_of_repose(cells["ht"], cells["d"], base_height=h_base, unit="mm")
                except ValueError as exc:
                    errors.append(f"Run {idx}: {exc} This run is left out of the angle of repose.")
                else:
                    h_cone = cells["ht"] - h_base
                    # Angle of repose alpha = arctan(2 * h_cone / d) = atan2(h_cone, d / 2) [deg] (unrounded)
                    # Source: Ph. Eur. 2.9.36 (Powder flow: angle of repose)
                    alpha = math.degrees(math.atan2(h_cone, cells["d"] / 2.0))
                    vals["aor"].append(alpha)
                    vals["hcone"].append(h_cone)
                    run_nos["aor"].append(idx)
                    valid_runs.add(idx)
                    _ = aor
                    # Source: Ph. Eur. 2.9.36, Table 2.9.36.-1 (ranking starts at an angle of repose of 25 deg)
                    if alpha < FLOW_AOR_MIN_PLAUSIBLE_DEG:
                        flags.append(f"Run {idx}: angle of repose {alpha:.1f}° is below {FLOW_AOR_MIN_PLAUSIBLE_DEG:g}°.")

        # --- Flow through an orifice (needs m and t) ---
        orifice = (cells["fm"], cells["ft"])
        if any(v is not None for v in orifice):
            if any(v is None for v in orifice):
                errors.append(f"Run {idx}: Orifice needs m and t. This run is left out of the orifice flow time.")
            else:
                try:
                    flow = analyze_flow_rate("custom", mass_g=orifice[0], flow_time_s=orifice[1])
                except ValueError as exc:
                    errors.append(f"Run {idx}: {exc}")
                else:
                    # Flow time per 100 g t_100 = 100 * t / m [s / 100 g]
                    # Source: Ph. Eur. 2.9.16 (Flowability: time for 100 g of sample to flow)
                    t100 = (ORIFICE_FIXED_MASS_G * orifice[1]) / orifice[0]
                    vals["t100"].append(t100)
                    run_nos["t100"].append(idx)
                    t100_per_run[-1] = round(t100, 6)
                    valid_runs.add(idx)
                    _ = flow

    def _mean_or_none(key: str):
        return None if not vals[key] else round(_compute_mean_sd(vals[key])[0], 6)

    return {
        "n_valid": len(valid_runs),
        "errors": errors,
        "flags": flags,
        "flag_message": FLOW_OUTSIDE_RANKING_MSG if flags else "",
        "metrics": {
            "ci": _flow_metric_summary(vals["ci"], run_nos["ci"], classify_carr_index, 1),
            "hr": _flow_metric_summary(vals["hr"], run_nos["ci"], classify_hausner_ratio, 3),
            "aor": _flow_metric_summary(vals["aor"], run_nos["aor"], classify_angle_of_repose, 1),
        },
        "stats": {
            "bulk": _mean_or_none("bulk"),
            "tapped": _mean_or_none("tapped"),
            "hcone": _mean_or_none("hcone"),
            "t100": _mean_or_none("t100"),
            "t100_n": len(vals["t100"]),
        },
        "t100_per_run": t100_per_run,
    }


def _flow_fmt(value, decimals: int) -> str:
    return "" if value is None else f"{value:.{decimals}f}"


def _flow_metrics(raw: dict[str, float]) -> dict:
    """Computes Carr/Hausner and Angle of Repose metrics from complete optional CSV column groups."""
    out: dict = {}
    if all(k in raw for k in ("powder_mass_g", "v0_ml", "vf_ml")):
        # Source: Ph. Eur. 2.9.34 & 2.9.36 — bulk/tapped density, Carr's Index, Hausner Ratio
        res = analyze_carr_hausner(raw["powder_mass_g"], raw["v0_ml"], raw["vf_ml"])
        out.update(
            bulk=res["bulk_density_g_ml"],
            tapped=res["tapped_density_g_ml"],
            carr=res["carr_index_pct"],
            carr_rating=res["ci_rating"],
            hausner=res["hausner_ratio"],
            hausner_rating=res["hr_rating"],
        )
    if all(k in raw for k in ("aor_height_mm", "aor_diameter_mm")):
        # Source: Ph. Eur. 2.9.36 — fixed-base cone Angle of Repose in millimeters
        res = analyze_angle_of_repose(
            raw["aor_height_mm"],
            raw["aor_diameter_mm"],
            base_height=raw.get("aor_base_height_mm", 0.0),
            unit="mm",
        )
        out.update(aor=res["angle_of_repose_deg"], aor_rating=res["aor_rating"])
    return out


def _flow_metrics_unrounded(raw: dict[str, float]) -> dict:
    """
    Unrounded flowability values for the interactive flow chart, computed with the same
    validated inputs and the same formulas as analyze_carr_hausner() /
    analyze_angle_of_repose(); ratings come from the unchanged classify_* functions.
    """
    out: dict = {}
    if all(k in raw for k in ("powder_mass_g", "v0_ml", "vf_ml")):
        m_val, v0_val, vf_val = validate_carr_hausner_data(raw["powder_mass_g"], raw["v0_ml"], raw["vf_ml"])
        carr = ((v0_val - vf_val) / v0_val) * 100.0   # Source: Ph. Eur. 2.9.36 (CI = 100 (V0 - Vf) / V0)
        hausner = v0_val / vf_val                      # Source: Ph. Eur. 2.9.36 (HR = V0 / Vf)
        out["carr"] = {"value": carr, "rating": classify_carr_index(carr)}
        out["hausner"] = {"value": hausner, "rating": classify_hausner_ratio(hausner)}
        out["bulk"] = m_val / v0_val                   # Source: Ph. Eur. 2.9.34 (rho_bulk = m / V0)
        out["tapped"] = m_val / vf_val                 # Source: Ph. Eur. 2.9.34 (rho_tapped = m / Vf)
    if all(k in raw for k in ("aor_height_mm", "aor_diameter_mm")):
        valid = validate_angle_of_repose_data(
            raw["aor_height_mm"], raw["aor_diameter_mm"], base_height=raw.get("aor_base_height_mm", 0.0), unit="mm",
        )
        # Source: Ph. Eur. 2.9.36 (alpha = arctan(2 h / d) = atan2(h, d / 2))
        alpha = math.degrees(math.atan2(valid["cone_height"], valid["diameter"] / 2.0))
        out["aor"] = {"value": alpha, "rating": classify_angle_of_repose(alpha)}
    return out


def _graph_flow_specs() -> list[dict]:
    """Flow chart axis specs including the Ph. Eur. 2.9.36 'good or better' upper limits."""
    return [
        {"key": key, "title": title, "unit": unit, "good_limit": good, "lo": 1.0 if key == "hausner" else 0.0}
        for key, title, unit, good in COMPARE_FLOW_SPECS
    ]
