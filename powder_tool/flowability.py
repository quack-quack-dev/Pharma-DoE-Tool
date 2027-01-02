# ===== FLOWABILITY: ALL CALCULATIONS =====
# WHAT: Carr index, Hausner ratio, angle of repose and flow time through an orifice.
# Assigns the results to the flow classes of the pharmacopoeia (Excellent to Very, very poor).
# USED BY: api.py (tabs 3 and 2), graph_data.py, plots.py and doe/data_input.py (tab 4).
# MAIN FUNCTIONS: carr_hausner(), angle_of_repose(), flow_time_per_100g(),
# analyze_flowability_runs(), summarize_metric().
"""
Flowability of powders (Ph. Eur. 2.9.16, 2.9.34 and 2.9.36).

Three tests are evaluated:
    bulk and tapped density   -> Carr index and Hausner ratio
    angle of repose           -> angle of the powder cone
    flow through an orifice   -> time needed by 100 g of powder (mass per run, time per
                                 run, or both entered per run: see ORIFICE_MODES)

The first part of this file holds one function per formula and the class
tables of the pharmacopoeia. The second part evaluates a whole batch with
several runs: mean, standard deviation and class.
"""

from __future__ import annotations

import math

from .numeric import LIMIT_COMPARE_DECIMALS, format_input_number, mean_and_sd, optional_float

# =============================================================================
# Flow classes of the pharmacopoeia
# =============================================================================

# ===== FLOW CLASSES AND THEIR LIMITS =====
# Seven classes from "Excellent" (flows very well) to "Very, very poor" (hardly flows at all).
# Seven flow classes shared by Table 2.9.36.-1 and Table 2.9.36.-2, best to worst
# Source: Ph. Eur. 2.9.36, Table 2.9.36.-1 and Table 2.9.36.-2
FLOW_CLASS_NAMES = ("Excellent", "Good", "Fair", "Passable", "Poor", "Very poor", "Very, very poor")

# Table 2.9.36.-1 adds a remark to some classes of the angle of repose
# Source: Ph. Eur. 2.9.36, Table 2.9.36.-1
ANGLE_CLASS_NAMES = (
    "Excellent",
    "Good",
    "Fair (aid not needed)",
    "Passable (may hang up)",
    "Poor (must agitate, vibrate)",
    "Very poor",
    "Very, very poor",
)

# Upper limit of each of the first six classes; a value above the last limit is "Very, very poor".
# The upper limit itself still belongs to the class (a Carr index of exactly 10 % is "Excellent").
# Source: Ph. Eur. 2.9.36, Table 2.9.36.-2 (Carr index: <=10 Excellent, 11-15 Good, 16-20 Fair,
#         21-25 Passable, 26-31 Poor, 32-37 Very poor, >37 Very, very poor)
CARR_CLASS_LIMITS = (10.0, 15.0, 20.0, 25.0, 31.0, 37.0)
# Source: Ph. Eur. 2.9.36, Table 2.9.36.-2 (Hausner ratio: 1.00-1.11 Excellent, 1.12-1.18 Good,
#         1.19-1.25 Fair, 1.26-1.34 Passable, 1.35-1.45 Poor, 1.46-1.59 Very poor, >1.60 Very, very poor)
HAUSNER_CLASS_LIMITS = (1.11, 1.18, 1.25, 1.34, 1.45, 1.59)
# Source: Ph. Eur. 2.9.36, Table 2.9.36.-1 (angle of repose: 25-30 Excellent, 31-35 Good, 36-40 Fair,
#         41-45 Passable, 46-55 Poor, 56-65 Very poor, >66 Very, very poor)
ANGLE_CLASS_LIMITS = (30.0, 35.0, 40.0, 45.0, 55.0, 65.0)

# ===== PLAUSIBILITY LIMITS =====
# Values below these are unusually good. The app still calculates but asks you to check the measurement.
# A single run below these values lies outside the relative ranking of the pharmacopoeia
# Source: Ph. Eur. 2.9.36, Table 2.9.36.-2 (Carr index ranking starts at 1 %: "1-10 Excellent")
FLOW_CI_MIN_PLAUSIBLE_PCT = 1.0
# Source: Ph. Eur. 2.9.36, Table 2.9.36.-1 (angle of repose ranking starts at 25 deg: "25-30 Excellent")
FLOW_AOR_MIN_PLAUSIBLE_DEG = 25.0

FLOW_OUTSIDE_RANKING_MSG = (
    "The result is outside the Ph. Eur. 2.9.36 relative ranking. Please check the measurements again."
)

# Limits of the coloured scale in the result area (ci = Carr, hr = Hausner, aor = angle of repose).
# Drawing range of each class scale on the page: 8 edges for 7 class bands.
# The 6 inner edges are the class limits above; the two outer edges only bound the drawing.
FLOW_SCALE_EDGES = {
    "ci": (0.0, *CARR_CLASS_LIMITS, 50.0),
    "hr": (1.0, *HAUSNER_CLASS_LIMITS, 1.8),
    "aor": (25.0, *ANGLE_CLASS_LIMITS, 75.0),
}

# Flow charts of the comparison tab: (key, name, unit, upper limit of the class "Good")
COMPARE_FLOW_SPECS = (
    ("carr", "Carr index", "%", CARR_CLASS_LIMITS[1]),
    ("hausner", "Hausner ratio", "", HAUSNER_CLASS_LIMITS[1]),
    ("aor", "Angle of repose", "°", ANGLE_CLASS_LIMITS[1]),
)


# ===== FIND THE CLASS OF A VALUE =====
# INPUT: value and list of upper limits. OUTPUT: 0 (best) to 6 (worst class).
# The upper limit still belongs to the class: a Carr index of exactly 10 % is "Excellent".
def flow_class_index(value: float, class_limits: tuple) -> int:
    """Returns the class of a value: 0 (Excellent) ... 6 (Very, very poor)."""
    # A computer calculates 100 * (51.0 - 45.9) / 51.0 as 10.000000000000004. Rounding to
    # 9 decimals removes this tiny error, so a value exactly on a limit gets the class it belongs to.
    value = round(value, LIMIT_COMPARE_DECIMALS)
    for index, upper_limit in enumerate(class_limits):
        if value <= upper_limit:
            return index
    return len(class_limits)


# OUTPUT: class name for the Carr index, e.g. "Fair".
def classify_carr_index(carr_index: float) -> str:
    """Flow class of a Carr index [%] (Ph. Eur. 2.9.36, Table 2.9.36.-2)."""
    return FLOW_CLASS_NAMES[flow_class_index(carr_index, CARR_CLASS_LIMITS)]


# OUTPUT: class name for the Hausner ratio.
def classify_hausner_ratio(hausner_ratio: float) -> str:
    """Flow class of a Hausner ratio (Ph. Eur. 2.9.36, Table 2.9.36.-2)."""
    return FLOW_CLASS_NAMES[flow_class_index(hausner_ratio, HAUSNER_CLASS_LIMITS)]


# OUTPUT: class name for the angle of repose; below 25° with the note "below table range".
def classify_angle_of_repose(angle_deg: float) -> str:
    """Flow class of an angle of repose [degrees] (Ph. Eur. 2.9.36, Table 2.9.36.-1)."""
    # Source: Ph. Eur. 2.9.36, Table 2.9.36.-1 (lower bound is 25 deg; < 25 deg is below table range)
    if angle_deg < FLOW_AOR_MIN_PLAUSIBLE_DEG:
        return "Excellent (< 25°; below Table 2.9.36.-1 range)"
    return ANGLE_CLASS_NAMES[flow_class_index(angle_deg, ANGLE_CLASS_LIMITS)]


# =============================================================================
# One function per formula (all results unrounded)
# =============================================================================

# Source: Ph. Eur. 2.9.16 (Flowability): fixed test mass = 100 g
ORIFICE_REFERENCE_MASS_G = 100.0


# ===== CALCULATE BULK/TAPPED DENSITY, CARR INDEX AND HAUSNER RATIO =====
# FORMULA: density = m / V;  Carr = 100 · (V0 - Vf) / V0;  Hausner = V0 / Vf.
# MEANING: The more a powder compacts during tapping, the worse it usually flows.
# INPUT: mass g, bulk volume V0, tapped volume Vf (mL). IN THE APP: tab 3 and the comparison table.
def carr_hausner(mass_g: float, v0_ml: float, vf_ml: float) -> dict:
    """
    Bulk density, tapped density, Carr index and Hausner ratio of one run.

    mass_g   powder mass [g]
    v0_ml    bulk (poured) volume V_0 [mL]
    vf_ml    tapped volume V_f [mL]
    """
    # Source: Ph. Eur. 2.9.34 (Bulk Density and Tapped Density of Powders) — m > 0, V_0 > 0, V_f > 0
    if mass_g <= 0.0:
        raise ValueError(f"Powder mass must be > 0 g (received {mass_g} g).")
    if v0_ml <= 0.0:
        raise ValueError(f"Bulk volume V_0 must be > 0 mL (received {v0_ml} mL).")
    if vf_ml <= 0.0:
        raise ValueError(f"Tapped volume V_f must be > 0 mL (received {vf_ml} mL).")
    # Source: Ph. Eur. 2.9.34 (tapping can only consolidate the powder: V_f <= V_0); AGENTS.md rule 8
    if vf_ml > v0_ml:
        raise ValueError(
            f"V_f ({format_input_number(vf_ml)} mL) is larger than V_0 ({format_input_number(v0_ml)} mL)."
        )

    return {
        # Bulk (poured) density: rho_bulk = m / V_0 [g/mL]
        # Source: Ph. Eur. 2.9.34 (Bulk density and tapped density of powders)
        "bulk": mass_g / v0_ml,
        # Tapped density: rho_tapped = m / V_f [g/mL]
        # Source: Ph. Eur. 2.9.34 (Bulk density and tapped density of powders)
        "tapped": mass_g / vf_ml,
        # Compressibility Index (Carr's Index): CI = 100 * (V_0 - V_f) / V_0 [%]
        # Source: Ph. Eur. 2.9.36 (Powder flow)
        "carr": ((v0_ml - vf_ml) / v0_ml) * 100.0,
        # Hausner Ratio: HR = V_0 / V_f [-]
        # Source: Ph. Eur. 2.9.36 (Powder flow)
        "hausner": v0_ml / vf_ml,
    }


# ===== CALCULATE THE ANGLE OF REPOSE =====
# FORMULA: angle = arctan( cone height / (diameter / 2) ), cone height = total height - base height.
# MEANING: A flat powder cone (small angle) indicates good flow.
# OUTPUT: (angle in degrees, cone height in mm). IN THE APP: scale "Angle of repose".
def angle_of_repose(total_height_mm: float, diameter_mm: float, base_height_mm: float = 0.0) -> tuple[float, float]:
    """
    Angle of repose of a powder cone on a fixed base.

    total_height_mm   height of the cone tip above the table [mm]
    diameter_mm       diameter of the cone base [mm]
    base_height_mm    height of the base plate the cone stands on [mm]

    Returns (angle in degrees, height of the cone itself in mm).
    """
    # Source: Ph. Eur. 2.9.36 (Powder Flow, Angle of Repose) — physical dimensions h_total > 0, d > 0, h_base >= 0
    if total_height_mm <= 0.0:
        raise ValueError(f"Total height must be > 0 mm (received {total_height_mm} mm).")
    if diameter_mm <= 0.0:
        raise ValueError(f"Cone base diameter must be > 0 mm (received {diameter_mm} mm).")
    if base_height_mm < 0.0:
        raise ValueError(f"Base/pedestal height cannot be negative (received {base_height_mm} mm).")

    # Source: HHU Düsseldorf Pharmaceutical Technology Lab Protocol (PD01) / Ph. Eur. 2.9.36 —
    # Net powder cone height h_cone = h_total - h_base must be strictly positive
    cone_height_mm = total_height_mm - base_height_mm
    if cone_height_mm <= 0.0:
        raise ValueError(
            f"Net cone height (total_height - base_height = {total_height_mm} - {base_height_mm} = "
            f"{cone_height_mm} mm) must be > 0 mm."
        )

    # Angle of repose: tan(alpha) = h / r = (2 * h) / d  =>  alpha = atan2(h, d / 2) [deg]
    # Source: Ph. Eur. 2.9.36 (Powder flow: Angle of repose)
    angle_deg = math.degrees(math.atan2(cone_height_mm, diameter_mm / 2.0))
    return angle_deg, cone_height_mm


# ===== CONVERT THE FLOW TIME TO 100 g =====
# FORMULA: t100 = 100 g · measured time / measured mass.
# MEANING: Makes tests with different amounts of powder comparable; shorter = flows faster.
def flow_time_per_100g(mass_g: float, flow_time_s: float) -> float:
    """Time 100 g of powder would need to flow through the orifice [s / 100 g]."""
    # Source: Ph. Eur. 2.9.16 (Flowability) — sample mass m > 0 g and efflux time t > 0 s
    if mass_g <= 0.0:
        raise ValueError(f"Powder mass must be > 0 g (received {mass_g} g).")
    if flow_time_s <= 0.0:
        raise ValueError(f"Flow time must be > 0 s (received {flow_time_s} s).")
    # Normalized flow time per 100 g of powder: t_100g = (100 * t) / m [s / 100 g]
    # Source: Ph. Eur. 2.9.16 (Flowability: time required for 100 g sample to flow through funnel)
    return (ORIFICE_REFERENCE_MASS_G * flow_time_s) / mass_g


# =============================================================================
# Orifice test: what is entered once per batch and what per run
# =============================================================================

# ===== INPUT MODES OF THE ORIFICE TEST =====
# free = mass and time per run, mass = constant mass, time = constant time.
# The three input modes of the orifice test. The pharmacopoeia names two ways to measure
# discrete samples: the time a fixed mass needs, or the mass that passes in a fixed time.
# Source: Ph. Eur. 2.9.36 (Flow through an orifice)
#   "free"   mass and time are entered for every run
#   "mass"   the mass is the same for every run and entered once; the time is entered per run
#   "time"   the time is the same for every run and entered once; the mass is entered per run
ORIFICE_MODE_FREE = "free"
ORIFICE_MODE_MASS = "mass"
ORIFICE_MODE_TIME = "time"
ORIFICE_MODES = (ORIFICE_MODE_FREE, ORIFICE_MODE_MASS, ORIFICE_MODE_TIME)

# With a constant mass the time is read to the nearest tenth of a second, with a constant
# time the mass to the nearest tenth of a gram: one decimal.
# Source: Ph. Eur. 2.9.36 (Flow through an orifice)
ORIFICE_READING_DECIMALS = 1

# Look-up table: which field is fixed, and which is read for each run (fm = mass, ft = time)?
# The two constant modes. `constant_key` and `reading_key` are fields of a run (FLOW_RUN_FIELDS).
ORIFICE_CONSTANT_MODES = {
    ORIFICE_MODE_MASS: {
        "constant_key": "fm", "constant_name": "Orifice constant mass", "constant_unit": "g",
        "reading_key": "ft", "reading_name": "orifice t", "reading_unit": "s",
        "rule": "With a constant mass the time is read to the nearest tenth of a second",
    },
    ORIFICE_MODE_TIME: {
        "constant_key": "ft", "constant_name": "Orifice constant time", "constant_unit": "s",
        "reading_key": "fm", "reading_name": "orifice m", "reading_unit": "g",
        "rule": "With a constant time the mass is read to the nearest tenth of a gram",
    },
}

ORIFICE_LEFT_OUT_MSG = "This run is left out of the orifice flow time."


# OUTPUT: True when an input field is empty.
def is_blank(value) -> bool:
    """True for a field that was left empty."""
    return value is None or (isinstance(value, str) and not value.strip())


# WHAT: Writes the constant that was entered once (e.g. 100 g) into every run with a reading.
# WHY: After that the same formula can be used for all three input modes.
# OUTPUT: (runs, error text).
def runs_with_orifice_constant(runs: list, orifice_mode: str, constant) -> tuple[list, str]:
    """
    Writes the constant of the orifice test into every run that has a reading, exactly as
    if the user had typed it there. The runs are then evaluated like runs of the free mode,
    with the same formula (`flow_time_per_100g`).

    runs           list of run dicts (FLOW_RUN_FIELDS)
    orifice_mode   one of ORIFICE_MODES
    constant       the constant mass [g] or time [s] as typed; ignored in the free mode

    Returns (runs, error). With the free mode the runs come back unchanged. A value that a
    run holds for the constant quantity (typed earlier in the free mode) is not used.
    With a missing or impossible constant the error names the field, and no run gets a
    constant: the orifice test of this batch cannot be evaluated.
    """
    if orifice_mode == ORIFICE_MODE_FREE:
        return runs, ""
    mode = ORIFICE_CONSTANT_MODES[orifice_mode]
    name, unit = mode["constant_name"], mode["constant_unit"]
    has_reading = [not is_blank(run.get(mode["reading_key"])) for run in runs]

    error = ""
    try:
        value = optional_float(constant, name)
    except ValueError as exc:
        error = str(exc)
    else:
        if value is None and any(has_reading):
            error = f"{name} is missing: enter the value in {unit} that applies to every run."
        # Source: Ph. Eur. 2.9.16 (Flowability) — sample mass m > 0 g and efflux time t > 0 s
        elif value is not None and value <= 0.0:
            error = f"{name} must be > 0 {unit} (received {format_input_number(value)} {unit})."
    if error:
        error += " The orifice test of this batch is not evaluated."

    typed = constant.strip() if isinstance(constant, str) else constant
    filled = []
    for run, measured in zip(runs, has_reading):
        filled.append({**run, mode["constant_key"]: typed if measured and not error else ""})
    return filled, error


# =============================================================================
# A batch with several runs (Flowability Calculations tab)
# =============================================================================

# ===== LIMITS FOR THE SIZE OF ONE REQUEST =====
# Batch = one sample, run = one single measurement.
# Limits on the size of one request, so that a wrong file cannot overload the tool
MAX_FLOW_BATCHES = 50
MAX_FLOW_RUNS = 200
MAX_FLOW_NAME_LEN = 120

# Columns of a flowability CSV file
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

# ===== FIELDS OF ONE RUN =====
# These short names (m, v0, vf, ht, hb, d, fm, ft) come from the browser in the same form (app.js).
# Fields of one run as the page sends them: (key, name shown in error messages)
#   m, v0, vf    powder mass [g], bulk volume V_0 [mL], tapped volume V_f [mL]
#   ht, hb, d    total cone height, base height, cone diameter [mm]
#   fm, ft       orifice test: powder mass [g] and flow time [s]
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


# ===== THE CORE: EVALUATE ONE BATCH WITH SEVERAL RUNS =====
# WHAT: Calculates every run on its own, then mean, SD and class. Faulty runs are reported
# with their number and left out, but never "corrected".
# OUTPUT: results, errors, notes. IN THE APP: the whole "Results" area of tab 3.
def analyze_flowability_runs(runs, orifice_mode: str = ORIFICE_MODE_FREE, orifice_constant=None) -> dict:
    """
    Evaluates all runs of one batch.

    Each run is a dict with the fields of FLOW_RUN_FIELDS. Blank fields are
    allowed: a test is evaluated for a run only when all its fields are filled.
    Runs with missing, unreadable or impossible values (V_f > V_0, ...) are
    reported by run number in "errors" and left out of the affected results.
    They are never corrected, swapped or clamped (AGENTS.md rule 8).

    orifice_mode and orifice_constant: see `runs_with_orifice_constant`. In a constant
    mode a reading with more than one decimal is refused, never rounded.
    """
    if not isinstance(runs, list):
        raise ValueError("'runs' must be a list of run objects.")
    if len(runs) > MAX_FLOW_RUNS:
        raise ValueError(f"A batch can hold at most {MAX_FLOW_RUNS} runs (received {len(runs)}).")
    for number, run in enumerate(runs, start=1):
        if not isinstance(run, dict):
            raise ValueError(f"Run {number} must be an object with the measurement fields.")
    if orifice_mode not in ORIFICE_MODES:
        raise ValueError(f"The orifice mode must be 'free', 'mass' or 'time' (received {orifice_mode!r}).")
    runs, orifice_error = runs_with_orifice_constant(runs, orifice_mode, orifice_constant)

    # Collecting baskets: one list per quantity with (run number, value).
    # Results of the valid runs: {name: [(run number, value), ...]}
    results = {name: [] for name in ("carr", "hausner", "bulk", "tapped", "angle", "cone_height", "t100")}
    errors = [orifice_error] if orifice_error else []
    flags = []

    for number, run in enumerate(runs, start=1):
        try:
            cells = {key: optional_float(run.get(key), f"Run {number} {label}") for key, label in FLOW_RUN_FIELDS}
        except ValueError as exc:
            errors.append(str(exc))
            continue
        add_density_run(number, cells, results, errors, flags)
        add_angle_run(number, cells, results, errors, flags)
        if not orifice_error:
            add_orifice_run(number, cells, results, errors, orifice_mode)

    t100_by_run = dict(results["t100"])
    valid_runs = {number for values in results.values() for number, _ in values}
    return {
        "n_valid": len(valid_runs),
        "errors": errors,
        "flags": flags,
        "flag_message": FLOW_OUTSIDE_RANKING_MSG if flags else "",
        "metrics": {
            "ci": summarize_metric(results["carr"], classify_carr_index, CARR_CLASS_LIMITS, decimals=1),
            "hr": summarize_metric(results["hausner"], classify_hausner_ratio, HAUSNER_CLASS_LIMITS, decimals=3),
            "aor": summarize_metric(results["angle"], classify_angle_of_repose, ANGLE_CLASS_LIMITS, decimals=1),
        },
        "stats": {
            "bulk": mean_or_none(results["bulk"]),
            "tapped": mean_or_none(results["tapped"]),
            "hcone": mean_or_none(results["cone_height"]),
            "t100": mean_or_none(results["t100"]),
            "t100_n": len(results["t100"]),
        },
        "t100_per_run": [
            round(t100_by_run[number], 6) if number in t100_by_run else None
            for number in range(1, len(runs) + 1)
        ],
    }


# ===== ADD ONE RUN TO THE BASKETS (THREE TESTS) =====
# Density test: needs m, V0 and Vf. Completely empty = skipped, partly empty = error message.
def add_density_run(number: int, cells: dict, results: dict, errors: list, flags: list) -> None:
    """Carr index and Hausner ratio of one run (needs m, V0 and Vf)."""
    values = (cells["m"], cells["v0"], cells["vf"])
    if all(value is None for value in values):
        return
    left_out = "This run is left out of bulk and tapped density, Carr index and Hausner ratio."
    if any(value is None for value in values):
        errors.append(f"Run {number}: Carr & Hausner needs m, V0 and Vf. This run is left out of Carr index and Hausner ratio.")
        return
    try:
        result = carr_hausner(*values)
    except ValueError as exc:
        errors.append(f"Run {number}: {exc} {left_out}")
        return
    for name in ("carr", "hausner", "bulk", "tapped"):
        results[name].append((number, result[name]))
    if result["carr"] < FLOW_CI_MIN_PLAUSIBLE_PCT:
        flags.append(f"Run {number}: Carr index {result['carr']:.1f} % is below {FLOW_CI_MIN_PLAUSIBLE_PCT:g} %.")


# Angle of repose: needs total height and diameter; an empty base height counts as 0 mm.
def add_angle_run(number: int, cells: dict, results: dict, errors: list, flags: list) -> None:
    """Angle of repose of one run (needs h_total and d; a blank h_base counts as 0)."""
    if cells["ht"] is None and cells["hb"] is None and cells["d"] is None:
        return
    if cells["ht"] is None or cells["d"] is None:
        errors.append(f"Run {number}: Angle needs h_total and d. This run is left out of the angle of repose.")
        return
    try:
        angle, cone_height = angle_of_repose(cells["ht"], cells["d"], cells["hb"] or 0.0)
    except ValueError as exc:
        errors.append(f"Run {number}: {exc} This run is left out of the angle of repose.")
        return
    results["angle"].append((number, angle))
    results["cone_height"].append((number, cone_height))
    if angle < FLOW_AOR_MIN_PLAUSIBLE_DEG:
        flags.append(f"Run {number}: angle of repose {angle:.1f}° is below {FLOW_AOR_MIN_PLAUSIBLE_DEG:g}°.")


# Flow time: needs mass and time. With a constant mass/time only one decimal is allowed.
def add_orifice_run(
    number: int, cells: dict, results: dict, errors: list, orifice_mode: str = ORIFICE_MODE_FREE
) -> None:
    """Flow time per 100 g of one run (needs the orifice mass and time)."""
    if cells["fm"] is None and cells["ft"] is None:
        return
    if cells["fm"] is None or cells["ft"] is None:
        errors.append(f"Run {number}: Orifice needs m and t. {ORIFICE_LEFT_OUT_MSG}")
        return
    if orifice_mode != ORIFICE_MODE_FREE:
        mode = ORIFICE_CONSTANT_MODES[orifice_mode]
        reading = cells[mode["reading_key"]]
        # One decimal: the reading must not change when it is rounded to a tenth. A reading
        # with more decimals is refused, not rounded. (The second rounding only removes the
        # tiny error of computer arithmetic, as for the class limits.)
        # Source: Ph. Eur. 2.9.36 (Flow through an orifice)
        if round(reading, ORIFICE_READING_DECIMALS) != round(reading, LIMIT_COMPARE_DECIMALS):
            errors.append(
                f"Run {number}: {mode['reading_name']} = {format_input_number(reading)} {mode['reading_unit']} "
                f"has more than one decimal. {mode['rule']} (Ph. Eur. 2.9.36). Enter one decimal, "
                f"or choose 'Free input'. {ORIFICE_LEFT_OUT_MSG}"
            )
            return
    try:
        results["t100"].append((number, flow_time_per_100g(cells["fm"], cells["ft"])))
    except ValueError as exc:
        errors.append(f"Run {number}: {exc}")


# ===== MEAN, SD AND FLOW CLASS OF ONE QUANTITY =====
# INPUT: valid single values, class function, limits, decimals. OUTPUT: dict or None.
# The class is decided by the unrounded mean. IN THE APP: diamond and dots on the scale.
def summarize_metric(run_values: list, classify, class_limits: tuple, decimals: int) -> dict | None:
    """
    Mean, standard deviation (only from 3 valid runs) and flow class of one result.

    run_values   [(run number, value), ...] of the valid runs
    decimals     number of decimals the page shows for this result
    """
    if not run_values:
        return None
    mean, sd = mean_and_sd([value for _, value in run_values])
    return {
        "n": len(run_values),
        "mean": round(mean, 6),
        # Not rounded here: the page and the CSV export round it once, to the decimals they show.
        # (Rounding to 4 decimals first and then to 3 turned 0.0715067 into 0.071 instead of 0.072.)
        "sd": sd,
        "decimals": decimals,
        "rating": classify(mean),
        "class_index": flow_class_index(mean, class_limits),
        "runs": [{"run": number, "value": round(value, 6)} for number, value in run_values],
    }


# OUTPUT: only the mean, or None if there is no valid run.
def mean_or_none(run_values: list) -> float | None:
    """Mean of the valid runs, or None when there is no valid run."""
    if not run_values:
        return None
    return round(mean_and_sd([value for _, value in run_values])[0], 6)


# Formats a value for the CSV export; missing values stay empty.
def format_flow_value(value: float | None, decimals: int) -> str:
    """Formats a result for the CSV export; a missing value becomes an empty cell."""
    return "" if value is None else f"{value:.{decimals}f}"


# =============================================================================
# Flowability values in a sieve CSV file (Sieve Comparison tab)
# =============================================================================

# ===== FLOW VALUES FROM A SIEVE CSV (TAB 2) =====
# A sieve CSV may also contain these columns; only the first data row is read.
# Optional columns of a sieve CSV file; their values are read from the first data row
# Source: Ph. Eur. 2.9.34 & 2.9.36 — optional per-CSV flowability columns read from first data row
COMPARE_DENSITY_COLUMNS = ("powder_mass_g", "v0_ml", "vf_ml")
COMPARE_ANGLE_COLUMNS = ("aor_height_mm", "aor_diameter_mm")  # needed for the angle of repose
COMPARE_FLOW_COLUMNS = (*COMPARE_DENSITY_COLUMNS, *COMPARE_ANGLE_COLUMNS, "aor_base_height_mm")


# INPUT: the extra columns that are present. OUTPUT: (flow results, warnings).
# Missing or impossible values do not stop the comparison; they appear as a warning and "N/A".
def flow_from_csv_columns(columns: dict[str, float]) -> tuple[dict, list[str]]:
    """
    Flowability results of one batch from the optional columns of its sieve file.
    A test is evaluated only when all its columns are filled.

    Returns (flow, warnings):
        flow       unrounded values with their classes, for example
                   {"bulk": ..., "tapped": ..., "carr": ..., "carr_rating": "Good", "aor": ..., "aor_rating": ...}
        warnings   one text for every test that could not be evaluated although some of its
                   columns are filled: a column is missing, or a value is impossible (V_f > V_0, ...).
                   Such a test is left out of `flow`; its values are never corrected, swapped
                   or clamped (AGENTS.md rule 8). The sieve results of the batch stay valid.
    """
    flow = {}
    warnings = []

    density_left_out = "This batch is left out of bulk and tapped density, Carr index and Hausner ratio."
    missing = [name for name in COMPARE_DENSITY_COLUMNS if name not in columns]
    if not missing:
        try:
            density = carr_hausner(columns["powder_mass_g"], columns["v0_ml"], columns["vf_ml"])
        except ValueError as exc:
            warnings.append(f"{exc} {density_left_out}")
        else:
            flow.update(density)
            flow["carr_rating"] = classify_carr_index(flow["carr"])
            flow["hausner_rating"] = classify_hausner_ratio(flow["hausner"])
    elif len(missing) < len(COMPARE_DENSITY_COLUMNS):
        warnings.append(
            f"Carr index and Hausner ratio need {', '.join(COMPARE_DENSITY_COLUMNS)}, "
            f"but {', '.join(missing)} is empty or missing. {density_left_out}"
        )

    angle_left_out = "This batch is left out of the angle of repose."
    missing = [name for name in COMPARE_ANGLE_COLUMNS if name not in columns]
    if not missing:
        try:
            angle, _cone_height = angle_of_repose(
                columns["aor_height_mm"], columns["aor_diameter_mm"], columns.get("aor_base_height_mm", 0.0)
            )
        except ValueError as exc:
            warnings.append(f"{exc} {angle_left_out}")
        else:
            flow["aor"] = angle
            flow["aor_rating"] = classify_angle_of_repose(angle)
    elif len(missing) < len(COMPARE_ANGLE_COLUMNS) or "aor_base_height_mm" in columns:
        warnings.append(
            f"The angle of repose needs {', '.join(COMPARE_ANGLE_COLUMNS)}, "
            f"but {', '.join(missing)} is empty or missing. {angle_left_out}"
        )
    return flow, warnings


# The same results rounded to 4 decimals, for tables and reports.
def rounded_flow(flow: dict) -> dict:
    """The same results rounded to 4 decimals, as used in tables, reports and limit checks."""
    return {name: round(value, 4) if isinstance(value, float) else value for name, value in flow.items()}
