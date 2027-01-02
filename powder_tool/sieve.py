# ===== SIEVE ANALYSIS: ALL CALCULATIONS =====
# WHAT: Calculates the particle size distribution from the sieve weights (Q3, q3, D10/D50/D90, span).
# Also the powder balance (loss during sieving) and the check against your own limits.
# USED BY: api.py (tabs 1 and 2), graph_data.py, export.py, doe/api.py and doe/data_input.py (tab 4).
# MAIN FUNCTIONS: retained_masses(), interpolate_quantile(), analyze_sieve_data(),
# powder_balance(), check_limits().
"""
Sieve analysis (Ph. Eur. 2.9.38, ISO 9276-1).

From the weights of a sieve stack this module calculates the mass on each
sieve, the cumulative distribution Q3, the density distribution q3, the
characteristic sizes D10, D50 and D90, the span, the powder balance
(retained against initial mass) and the check against acceptance limits.

Words used here:
    mesh size   opening of a sieve in µm; the collecting pan counts as 0 µm
    Q3(x)       share of the powder mass, in %, that is finer than the size x
    x_max       assumed largest particle size (nothing is measured above the top sieve)
    grid        the points (x, Q3) from the pan (0 µm, 0 %) up to (x_max, 100 %)
"""

from __future__ import annotations

import math
import re

import pandas as pd

from .numeric import LIMIT_COMPARE_DECIMALS, optional_float, parse_finite_float, read_csv_table

# ===== FIXED VALUES OF THE SIEVE ANALYSIS =====
# Names in capital letters are constants: values that do not change while the program runs.
# Largest number of sieve files that can be compared at once (each one needs several plots)
MAX_BATCH_FILES = 10

# Source: Ph. Eur. 2.9.38 (Analytical Sieving) — maximum acceptable gravimetric mass loss = 5% (recovery >= 95%)
PH_EUR_MAX_SIEVING_LOSS_PCT = 5.0

# Source: Ph. Eur. 2.9.38 / ISO 9276-1 / Ph. Eur. 2.9.36 — optional acceptance limit parameter registry
# (key used by the web page, name, unit)
LIMIT_FIELDS = (
    ("d10", "D10", "µm"),
    ("d50", "D50", "µm"),
    ("d90", "D90", "µm"),
    ("relative_span", "Relative span", "-"),
    ("recovery_pct", "Recovery", "%"),
    ("carr", "Carr index", "%"),
    ("hausner", "Hausner ratio", "-"),
    ("aor", "Angle of repose", "deg"),
)

# Source: Ph. Eur. 2.9.38 / ISO 9276-1: Default assumed upper particle-size boundary
# above the coarsest sieve (1600 µm) in the HHU Düsseldorf PD01 sieve stack
DEFAULT_X_MAX_UM = 2000.0

# Source: Ph. Eur. 2.9.38 / ISO 3310-1: A valid analytical sieve stack requires at
# least one wire-mesh sieve plus the collecting pan (minimum 2 stages)
MIN_SIEVE_STAGES = 2

# Source: Ph. Eur. 2.9.38 / ISO 9276-1: Collecting pan represents aperture x = 0.0 µm
PAN_MESH_UM = 0.0

# Source: HHU Düsseldorf Lab Protocol (PD01) / Analytical balance readability precision
# (rounding to 6 decimal places removes tiny float errors of the subtraction, e.g. 0.30000000000000004)
RETAINED_MASS_DECIMALS = 6

# Source: Ph. Eur. 2.9.38 / HHU Düsseldorf PD01 CSV schema for sieve gravimetric data
REQUIRED_SIEVE_COLUMNS = ("mesh_um", "empty_g", "full_g")

INTERPOLATION_MODES = ("linear", "log")

# Finest woven wire sieve. A finer value written like "1.600" is almost certainly 1600 with a thousands point.
# Source: ISO 3310-1 (test sieves of metal wire cloth, 20 µm to 125 mm)
FINEST_WIRE_SIEVE_UM = 20.0


# =============================================================================
# Reading and checking the input
# =============================================================================

# ===== READ A SIEVE SIZE: "1.600" IS REFUSED =====
# INPUT: mesh size or x_max as typed. OUTPUT: size in µm, or an error for a likely thousands point.
# MEANING: 1.600 would be read as 1.6 µm, although the 1600 µm sieve is meant.
def read_size_um(value, field_name: str) -> float:
    """
    Reads a mesh size or x_max [µm]. "1.600" or "1,600" is refused: it would be read as 1.6 µm, although
    1600 µm is meant. "125.000" stays 125, because that is a real sieve size. Weights are not
    checked this way: 1.600 g is a normal reading of a balance.
    """
    size = parse_finite_float(value, field_name)
    if isinstance(value, str) and 0.0 < size < FINEST_WIRE_SIEVE_UM and re.fullmatch(r"\d{1,3}[.,]\d{3}", value.strip()):
        whole = re.sub(r"[.,]", "", value.strip())
        raise ValueError(
            f"Invalid value for '{field_name}': '{value.strip()}' is ambiguous. Write {whole} without a thousands "
            f"separator, or {size:g} if you really mean {size:g} µm."
        )
    return size


# WHAT: Reads the table of tab 1. INPUT: rows [mesh size, empty sieve, sieve + powder].
# OUTPUT: three lists of numbers (mesh sizes, empty weights, full weights).
def read_sieve_rows(rows) -> tuple[list[float], list[float], list[float]]:
    """
    Reads the sieve table sent by the web page: a list of rows
    [mesh size, empty sieve, sieve + powder]. Returns three lists of numbers.
    """
    if not isinstance(rows, list) or len(rows) < MIN_SIEVE_STAGES:
        raise ValueError(
            f"Missing or invalid 'rows': at least {MIN_SIEVE_STAGES} sieve rows (including the pan at 0 µm) are required."
        )
    mesh, empty, full = [], [], []
    for number, row in enumerate(rows, start=1):
        if not isinstance(row, (list, tuple)) or len(row) != 3:
            raise ValueError(f"Row {number}: expected [mesh_um, empty_g, full_g].")
        mesh.append(read_size_um(row[0], f"Row {number}, Mesh size [µm]"))
        empty.append(parse_finite_float(row[1], f"Row {number}, Empty sieve [g]"))
        full.append(parse_finite_float(row[2], f"Row {number}, Sieve + residue [g]"))
    return mesh, empty, full


# WHAT: The same for an uploaded CSV file (columns mesh_um, empty_g, full_g).
# Checks the sieve stack at once, so mistakes show up during the upload.
def read_sieve_csv(csv_text: str) -> tuple[list[float], list[float], list[float]]:
    """
    Reads and checks a sieve CSV file with the columns mesh_um, empty_g and full_g.
    Returns three lists of numbers: mesh sizes, empty weights, full weights.
    """
    mesh, empty, full = [], [], []
    for line_number, row in enumerate(read_csv_table(csv_text, REQUIRED_SIEVE_COLUMNS), start=2):
        mesh.append(read_size_um(row["mesh_um"], f"CSV line {line_number} 'mesh_um'"))
        empty.append(parse_finite_float(row["empty_g"], f"CSV line {line_number} 'empty_g'"))
        full.append(parse_finite_float(row["full_g"], f"CSV line {line_number} 'full_g'"))
    # The file itself has no x_max, so it is checked with one that fits its sieves
    retained_masses(mesh, empty, full, suggested_x_max(mesh[0]))
    return mesh, empty, full


# FORMULA: x_max = the larger of 2000 µm and 1.25 · coarsest sieve.
# MEANING: x_max is the assumed largest particle size; nobody measures above the top sieve.
def suggested_x_max(coarsest_sieve_um: float) -> float:
    """
    Upper size limit that fits a sieve stack: the default 2000 µm, or 25 % above
    the coarsest sieve when that sieve is too large for the default.
    """
    return max(DEFAULT_X_MAX_UM, coarsest_sieve_um * 1.25)


# Reads x_max and the type of interpolation: "linear" or "log" (logarithmic size axis).
# Interpolation = calculating a value that lies between two measured points.
def read_x_max_and_mode(inputs: dict) -> tuple[float, str]:
    """Reads the upper size limit x_max [µm] and the interpolation mode from a request."""
    x_max = optional_float(inputs.get("x_max_um"), "Upper size limit x_max [µm]")
    if x_max is None:
        x_max = DEFAULT_X_MAX_UM
    else:
        x_max = read_size_um(inputs["x_max_um"], "Upper size limit x_max [µm]")
    if x_max <= 0.0:
        raise ValueError("Upper size limit x_max must be > 0 µm.")

    mode = inputs.get("interp_mode", "linear")
    if not isinstance(mode, str) or mode.strip().lower() not in INTERPOLATION_MODES:
        raise ValueError("Interpolation mode must be 'linear' or 'log'.")
    return x_max, mode.strip().lower()


# ===== CHECK THE SIEVE DATA AND CALCULATE THE POWDER MASS PER SIEVE =====
# FORMULA: mass on the sieve = weight (sieve + powder) - weight (empty sieve).
# MEANING: Shows how much powder stayed on each stage of the sieve stack.
# OUTPUT: list of masses in g; impossible data give an error with the number of the stage.
def retained_masses(mesh: list[float], empty: list[float], full: list[float], x_max_um: float) -> list[float]:
    """
    Checks that a sieve stack is physically possible and returns the powder
    mass on each stage [g]. Raises a ValueError that names the faulty stage.
    """
    # Source: Ph. Eur. 2.9.38 / ISO 3310-1 — minimum 2 stages (at least 1 test sieve + collecting pan)
    if len(mesh) < MIN_SIEVE_STAGES:
        raise ValueError(
            f"At least {MIN_SIEVE_STAGES} sieve stages (at least one mesh sieve and the 0 µm pan) "
            f"are required (received {len(mesh)})."
        )

    # Check 1: no value is negative, and a full sieve is never lighter than the empty one.
    for stage, (mesh_um, empty_g, full_g) in enumerate(zip(mesh, empty, full), start=1):
        # Source: Ph. Eur. 2.9.38 / SI physical non-negativity — apertures and masses cannot be negative
        if mesh_um < 0.0:
            raise ValueError(f"Stage {stage}: mesh size cannot be negative ({mesh_um} µm).")
        if empty_g < 0.0:
            raise ValueError(f"Stage {stage}: empty sieve weight cannot be negative ({empty_g} g).")
        if full_g < 0.0:
            raise ValueError(f"Stage {stage}: full sieve weight cannot be negative ({full_g} g).")
        # Source: Ph. Eur. 2.9.38 — retained mass m_i = m_full,i - m_empty,i must satisfy m_i >= 0
        if full_g < empty_g:
            raise ValueError(
                f"Stage {stage} ({mesh_um} µm): full weight ({full_g} g) is less than empty weight "
                f"({empty_g} g). Retained mass cannot be negative."
            )

    # Check 2: the sieves are ordered from coarse to fine.
    # Source: Ph. Eur. 2.9.38 / ISO 9276-1 — sieves must be ordered strictly decreasing from top sieve to pan
    for index in range(len(mesh) - 1):
        if mesh[index] <= mesh[index + 1]:
            raise ValueError(
                f"Mesh sizes must be strictly decreasing from coarsest top sieve to pan. "
                f"Stage {index + 1} ({mesh[index]} µm) is not greater than "
                f"Stage {index + 2} ({mesh[index + 1]} µm)."
            )

    # Check 3: the last row is the collecting pan with 0 µm.
    # Source: Ph. Eur. 2.9.38 / ISO 9276-1 — final row must be the collecting pan (aperture = 0 µm)
    if mesh[-1] != PAN_MESH_UM:
        raise ValueError(
            f"Final row must be the collecting pan with mesh size {PAN_MESH_UM} µm (received {mesh[-1]} µm)."
        )

    # Check 4: x_max is larger than the coarsest sieve.
    # Source: ISO 9276-1 — upper boundary x_max must strictly exceed top sieve aperture so dx_0 = x_max - x_0 > 0
    if x_max_um <= mesh[0]:
        raise ValueError(
            f"Upper size bound x_max_um ({x_max_um} µm) must be strictly greater than "
            f"the largest sieve mesh size ({mesh[0]} µm)."
        )

    # The actual calculation: full minus empty, for every stage.
    # Source: Ph. Eur. 2.9.38 — gravimetric retained mass m_i = m_full,i - m_empty,i
    retained = [round(full_g - empty_g, RETAINED_MASS_DECIMALS) for full_g, empty_g in zip(full, empty)]

    # Source: Ph. Eur. 2.9.38 / ISO 9276-1 — total retained mass m_total = sum(m_i) must be > 0
    if sum(retained) <= 0.0:
        raise ValueError(
            "Total retained powder mass across all sieves is 0 g. "
            "At least one sieve or pan must retain powder (> 0 g)."
        )
    return retained


# =============================================================================
# Interpolation on the (x, Q3) grid
# =============================================================================

# ===== INTERPOLATION: VALUES BETWEEN THE POINTS OF THE Q3 CURVE =====
# Safety check before calculating: sizes must rise and Q3 must never fall.
def check_grid(x_asc: list[float], q3_asc: list[float], mode: str) -> None:
    """Checks an (x, Q3) grid before interpolating on it: sizes rising, Q3 never falling."""
    if mode not in INTERPOLATION_MODES:
        raise ValueError(f"Interpolation mode must be 'linear' or 'log' (received {mode!r}).")
    if len(q3_asc) != len(x_asc) or len(q3_asc) < 2:
        raise ValueError("q3_asc and x_asc must have equal length and contain at least 2 points.")
    for i in range(len(q3_asc) - 1):
        # Source: ISO 9276-1 (cumulative undersize Q3 is monotonically non-decreasing with particle size)
        if q3_asc[i] > q3_asc[i + 1]:
            raise ValueError(
                f"q3_asc must be monotonically non-decreasing (found {q3_asc[i]} followed by {q3_asc[i + 1]})."
            )
        # Source: ISO 9276-1 (sieve aperture grid x_asc must be strictly increasing)
        if x_asc[i] >= x_asc[i + 1]:
            raise ValueError(
                f"x_asc must be strictly increasing (found {x_asc[i]} followed by {x_asc[i + 1]})."
            )


# ===== CALCULATE D10/D50/D90: FROM PERCENT TO PARTICLE SIZE =====
# FORMULA (linear): x = x_lower + (target - Q_lower) / (Q_upper - Q_lower) · (x_upper - x_lower).
# MEANING: D50 = 300 µm means that 50 % of the powder mass is finer than 300 µm (median).
# INPUT: target in %, Q3 values, sizes, mode. OUTPUT: (size in µm, fallback yes/no, interval).
def interpolate_quantile(
    q_target: float, q3_asc: list[float], x_asc: list[float], mode: str = "linear"
) -> tuple[float, bool, int]:
    """
    Finds the particle size at which Q3 reaches `q_target` percent
    (for example q_target = 50 gives D50).

    Returns (size in µm, fell_back, index):
        fell_back   True when 'log' was asked for but linear had to be used,
                    because the interval starts at the pan (log of 0 µm does not exist)
        index       the result lies between grid points `index` and `index + 1`
    """
    check_grid(x_asc, q3_asc, mode)
    # Source: ISO 9276-1; Ph. Eur. 2.9.38 (interior cumulative undersize quantile range 0% < Q3 < 100%)
    if not (0.0 < q_target < 100.0):
        raise ValueError(f"Target quantile q_target must satisfy 0 < q_target < 100 (received {q_target}).")
    if not (q3_asc[0] <= q_target <= q3_asc[-1]):
        raise ValueError(
            f"Target quantile {q_target}% lies outside cumulative distribution range "
            f"[{q3_asc[0]}%, {q3_asc[-1]}%]."
        )

    # Find the first interval that contains the target and in which Q3 really rises
    # (an interval with no powder in it is flat and cannot be interpolated)
    for i in range(len(q3_asc) - 1):
        q_lower, q_upper = q3_asc[i], q3_asc[i + 1]
        x_lower, x_upper = x_asc[i], x_asc[i + 1]
        if not (q_lower <= q_target <= q_upper and q_upper > q_lower):
            continue

        # Exactly on a grid point: no interpolation needed
        if q_target == q_lower:
            return x_lower, False, i
        if q_target == q_upper:
            return x_upper, False, i

        # How far between the two points is the target? 0 = at the lower point, 1 = at the upper point.
        # Normalized interpolation fraction within the bracketing cumulative interval
        # Source: ISO 9276-1; Ph. Eur. 2.9.38
        fraction = (q_target - q_lower) / (q_upper - q_lower)

        if mode == "log" and x_lower > 0.0:
            # Source: ISO 9276-1; Ph. Eur. 2.9.38 (logarithmic interpolation on Q3 vs log10(x))
            log_x = math.log10(x_lower) + fraction * (math.log10(x_upper) - math.log10(x_lower))
            return 10.0 ** log_x, False, i

        # Source: ISO 9276-1; Ph. Eur. 2.9.38 (linear interpolation formula)
        return x_lower + fraction * (x_upper - x_lower), mode == "log", i

    raise ValueError(
        f"Cannot interpolate q_target={q_target}%: no strictly increasing Q3 interval brackets the target."
    )


# ===== THE OTHER DIRECTION: FROM PARTICLE SIZE TO PERCENT =====
# FORMULA (linear): Q3 = Q_lower + (x - x_lower) / (x_upper - x_lower) · (Q_upper - Q_lower).
# MEANING: Answers "What % of the mass is finer than x µm?".
# IN THE APP: "Read values" in the interactive graph and the comparison with a reference batch.
def interpolate_cumulative_at_size(
    x_target: float, q3_asc: list[float], x_asc: list[float], mode: str = "linear"
) -> tuple[float, bool, int]:
    """
    The opposite direction of interpolate_quantile: returns Q3 [%] at the
    particle size `x_target`, with the same interpolation rule
      - 'linear': Q3 linear in x                      (Ph. Eur. 2.9.38 / ISO 9276-1)
      - 'log'   : Q3 linear in log10(x); linear in the interval that starts at the pan.
    Sizes outside the grid (below the pan or above x_max) are refused, never extrapolated.

    Returns (Q3 in %, fell_back, index) with the same meaning as in interpolate_quantile.
    """
    check_grid(x_asc, q3_asc, mode)
    if not (x_asc[0] <= x_target <= x_asc[-1]):
        raise ValueError(
            f"Particle size {x_target:g} µm lies outside the supported range "
            f"[{x_asc[0]:g} µm, {x_asc[-1]:g} µm] (pan .. assumed x_max); no extrapolation is performed."
        )

    for i in range(len(x_asc) - 1):
        x_lower, x_upper = x_asc[i], x_asc[i + 1]
        q_lower, q_upper = q3_asc[i], q3_asc[i + 1]
        if not (x_lower <= x_target <= x_upper):
            continue

        if x_target == x_lower:
            return q_lower, False, i
        if x_target == x_upper:
            return q_upper, False, i

        if mode == "log" and x_lower > 0.0:
            # Source: ISO 9276-1 (logarithmic interpolation: Q3 linear in log10(x))
            fraction = (math.log10(x_target) - math.log10(x_lower)) / (math.log10(x_upper) - math.log10(x_lower))
            return q_lower + fraction * (q_upper - q_lower), False, i

        # Source: ISO 9276-1; Ph. Eur. 2.9.38 (linear interpolation formula)
        fraction = (x_target - x_lower) / (x_upper - x_lower)
        return q_lower + fraction * (q_upper - q_lower), mode == "log", i

    raise ValueError(f"Cannot interpolate Q3 at x = {x_target:g} µm.")


# =============================================================================
# The sieve analysis itself
# =============================================================================

# ===== THE CORE: COMPLETE EVALUATION OF ONE SIEVE STACK =====
# INPUT: mesh sizes, empty and full weights, x_max, mode.
# OUTPUT: table (one row per stage) and metrics (D10, D50, D90, span, total mass ...).
# IN THE APP: result boxes, both graphs and "Sieve analysis summary table" in tabs 1 and 2.
def analyze_sieve_data(
    mesh: list[float],
    empty: list[float],
    full: list[float],
    x_max_um: float = DEFAULT_X_MAX_UM,
    interpolation_mode: str = "linear",
) -> tuple[pd.DataFrame, dict]:
    """
    Calculates the particle size distribution of one sieve stack
    (Ph. Eur. 2.9.38, ISO 9276-1).

    The lists run from the coarsest sieve down to the pan (0 µm).

    Returns (table, metrics):
        table     one row per stage with the unrounded values of every column
        metrics   D10, D50, D90, span, relative span, total mass (rounded to
                  4 decimals), the interpolation mode, a note for the user,
                  and the unrounded (x, Q3) grid in "grid_x" and "grid_q3"
    """
    retained = retained_masses(mesh, empty, full, x_max_um)

    # ===== CALCULATE ΔQ3 AND Q3 =====
    # FORMULA: ΔQ3 = mass on the sieve / total mass · 100;  Q3 = sum of ΔQ3 of all finer stages.
    # MEANING: ΔQ3 is the mass share of one size class, Q3 the share that falls through the sieve.
    # Source: Ph. Eur. 2.9.38; ISO 9276-1 (total recovered powder mass across all sieves and pan)
    total_mass = float(sum(retained))

    # Source: ISO 9276-1; Ph. Eur. 2.9.38 (mass fraction Delta Q3_i [%] = (m_i / m_total) * 100)
    delta_q3_pct = [(mass / total_mass) * 100.0 for mass in retained]

    # Source: ISO 9276-1; Ph. Eur. 2.9.38 (cumulative undersize Q3(x_i) [%] = sum of finer fractions)
    # Limited to 0 ... 100, because adding floats can give 100.00000000000001.
    q3_undersize_pct = [
        min(100.0, max(0.0, float(sum(delta_q3_pct[i + 1:]))))
        for i in range(len(mesh))
    ]

    # ===== CALCULATE THE DENSITY DISTRIBUTION q3 =====
    # FORMULA: q3 = ΔQ3 / class width, class width = next coarser sieve - this sieve.
    # MEANING: Makes size classes of different width comparable; high bars = frequent sizes.
    # Source: ISO 9276-1 (upper aperture limit of size class i is adjacent coarser sieve or assumed x_max)
    upper_bounds = [x_max_um] + mesh[:-1]
    # Source: ISO 9276-1 (particle size class width Delta x_i = x_upper,i - x_lower,i [µm])
    class_widths = [upper - lower for lower, upper in zip(mesh, upper_bounds)]
    # Source: ISO 9276-1 (arithmetic class midpoint x_m,i = x_lower,i + (x_upper,i - x_lower,i) / 2 [µm])
    class_midpoints = [lower + (upper - lower) / 2.0 for lower, upper in zip(mesh, upper_bounds)]
    # Source: ISO 9276-1 (mass density distribution q3(x_i) = Delta Q3_i / Delta x_i [%/µm])
    q3_density = [share / width for share, width in zip(delta_q3_pct, class_widths)]

    # All columns together form the summary table shown in the app.
    table = pd.DataFrame({
        "Sieve": [f"Sieve {i + 1}" for i in range(len(mesh) - 1)] + ["Pan"],
        "Mesh size [µm]": mesh,
        "Empty sieve [g]": empty,
        "Sieve + residue [g]": full,
        "Retained mass [g]": retained,
        "dQ3 [%]": delta_q3_pct,
        "Q3 (undersize) [%]": q3_undersize_pct,
        "Class width dx [µm]": class_widths,
        "Midpoint [µm]": class_midpoints,
        "q3 [%/µm]": q3_density,
    })

    # Curve points for Q3 in rising order: from (0 µm, 0 %) to (x_max, 100 %). The last point is assumed.
    # Ascending (x, Q3) grid from pan (0 µm, 0%) to assumed maximum particle size (x_max_um, 100%)
    # Source: ISO 9276-1; Ph. Eur. 2.9.38
    grid_x = list(reversed(mesh)) + [x_max_um]
    grid_q3 = list(reversed(q3_undersize_pct)) + [100.0]

    # ===== FIND D10/D50/D90 FOR THIS POWDER =====
    # The same function three times, only with 10, 50 and 90 % as the target.
    # Source: ISO 9276-1; Ph. Eur. 2.9.38; USP <429> (characteristic quantiles at Q3 = 10%, 50%, 90%)
    d10, d10_fell_back, _ = interpolate_quantile(10.0, grid_q3, grid_x, interpolation_mode)
    d50, d50_fell_back, _ = interpolate_quantile(50.0, grid_q3, grid_x, interpolation_mode)
    d90, d90_fell_back, _ = interpolate_quantile(90.0, grid_q3, grid_x, interpolation_mode)

    # ===== COLLECT NOTES FOR THE USER =====
    # Reported when log was not possible or a D value lies above the coarsest sieve (not measured).
    notes = []
    fell_back = [
        name for name, flag in (("D10", d10_fell_back), ("D50", d50_fell_back), ("D90", d90_fell_back)) if flag
    ]
    if fell_back:
        notes.append(
            "Logarithmic interpolation fell back to linear interpolation for "
            f"{', '.join(fell_back)} because the lower bracketing aperture is <= 0 µm."
        )

    # Above the coarsest sieve nothing was measured: Q3 is assumed to rise in a straight line
    # to 100 % at x_max. A D value in that range therefore depends on the chosen x_max.
    coarsest_sieve = mesh[0]
    assumed = [name for name, value in (("D10", d10), ("D50", d50), ("D90", d90)) if value > coarsest_sieve]
    if assumed:
        notes.append(
            f"{', '.join(assumed)} lie(s) above the coarsest sieve ({coarsest_sieve:g} µm), where "
            f"nothing was measured. The value and the span depend on the assumed upper size limit "
            f"x_max ({x_max_um:g} µm)."
        )

    # ===== CALCULATE THE SPAN (WIDTH OF THE DISTRIBUTION) =====
    # FORMULA: span = D90 - D10;  relative span = (D90 - D10) / D50.
    # MEANING: Small relative span = particles of similar size = narrow distribution.
    # Source: ISO 9276-1 (interdecile distribution width = D90 - D10 [µm])
    span_um = d90 - d10
    if d50 <= 0.0:
        raise ValueError(
            f"Median particle size D50 must be strictly positive (> 0 µm) to compute relative span (got {d50})."
        )
    # Source: ISO 9276-1; USP <429> (dimensionless relative span = (D90 - D10) / D50)
    relative_span = span_um / d50

    # All key figures in one dictionary (dict: name -> value), so that other files find them easily.
    metrics = {
        "total_mass_g": round(total_mass, 4),
        "x_max_um": round(x_max_um, 4),
        "interpolation_mode": interpolation_mode,
        "interpolation_note": " ".join(notes),
        "D10_um": round(d10, 4),
        "D50_um": round(d50, 4),
        "D90_um": round(d90, 4),
        "span_um": round(span_um, 4),
        # Not rounded here: every table and report rounds it once, to the decimals it shows.
        # (Rounding to 4 decimals first and then to 3 turned 7.01152 into 7.011 instead of 7.012.)
        "relative_span": relative_span,
        "grid_x": grid_x,
        "grid_q3": grid_q3,
    }
    return table, metrics


# =============================================================================
# Powder balance: how much of the sample was found again on the sieves
# =============================================================================

# ===== POWDER BALANCE: HOW MUCH WAS LOST DURING SIEVING? =====
# FORMULA: loss % = (initial mass - mass found again) / initial mass · 100;  recovery = 100 - loss.
# MEANING: The code flags a loss of more than 5 % and cites Ph. Eur. 2.9.38 for this limit.
# INPUT: mass on the sieves, initial mass. IN THE APP: card "Powder retained vs. lost".
def powder_balance(retained_g: float, initial_g: float | None) -> dict | None:
    """
    Compares the powder found on the sieves with the mass put in.
    Returns None when no initial mass was given.
    """
    if initial_g is None:
        return None
    # Source: Ph. Eur. 2.9.38 — initial test sample mass must be strictly positive (> 0 g)
    if initial_g <= 0.0:
        raise ValueError("Initial sample mass must be > 0 g.")

    # Source: Ph. Eur. 2.9.38 — gravimetric mass loss m_lost = m_initial - m_retained
    lost_g = initial_g - retained_g
    # Source: Ph. Eur. 2.9.38 — gravimetric recovery [%] = (m_retained / m_initial) * 100
    recovery_pct = (retained_g / initial_g) * 100.0
    # Source: Ph. Eur. 2.9.38 — percentage mass loss [%] = (m_lost / m_initial) * 100
    loss_pct = (lost_g / initial_g) * 100.0

    return {
        "initial": initial_g,
        "retained": retained_g,
        "lost": lost_g,
        "recovery_pct": recovery_pct,
        "loss_pct": loss_pct,
        # Source: Ph. Eur. 2.9.38 — sieving mass loss should not exceed 5% of initial mass
        # (rounded to 9 decimals first: a computer calculates a loss of exactly 5 % as 5.00000000000001)
        "exceeds_loss_limit": round(loss_pct, LIMIT_COMPARE_DECIMALS) > PH_EUR_MAX_SIEVING_LOSS_PCT,
        # More powder on the sieves than was put in is impossible: a weighing or typing mistake.
        # The results are still shown, with a warning, because the sieve data itself may be right.
        "retained_exceeds_initial": lost_g < 0.0,
    }


# OUTPUT: warning text for the comparison table and metadata, or empty text if everything is plausible.
def balance_warning(balance: dict) -> str:
    """Returns the warning text for a powder balance, or "" when it is plausible."""
    if balance["retained_exceeds_initial"]:
        return "retained mass is larger than the initial mass: check the weights"
    if balance["exceeds_loss_limit"]:
        return ">5% Ph. Eur. 2.9.38 loss warning"
    return ""


# =============================================================================
# Acceptance limits: optional minimum and maximum values chosen by the user
# =============================================================================

# ===== CHECK YOUR OWN ACCEPTANCE LIMITS =====
# INPUT: min/max fields of the page. OUTPUT: only the limits that were filled in, as numbers.
def read_limits(raw) -> dict[str, tuple[float | None, float | None]]:
    """
    Reads the acceptance limits sent by the page: {key: {"min": ..., "max": ...}}.
    Returns {key: (minimum or None, maximum or None)} for every limit that was filled in.
    """
    limits = {}
    if not isinstance(raw, dict):
        return limits
    for key, label, _unit in LIMIT_FIELDS:
        entry = raw.get(key)
        if not isinstance(entry, dict):
            continue
        low = optional_float(entry.get("min"), f"{label} limit (min)")
        high = optional_float(entry.get("max"), f"{label} limit (max)")
        if low is None and high is None:
            continue
        if low is not None and high is not None and low > high:
            raise ValueError(f"{label}: minimum limit ({low:g}) is larger than maximum limit ({high:g}).")
        limits[key] = (low, high)
    return limits


# Collects the results that can be checked (None = not measured).
def limit_values(metrics: dict, balance: dict | None, flow: dict | None = None) -> dict:
    """Collects the results that can be checked against limits (None = not available)."""
    flow = flow or {}
    return {
        "d10": metrics["D10_um"],
        "d50": metrics["D50_um"],
        "d90": metrics["D90_um"],
        "relative_span": metrics["relative_span"],
        "recovery_pct": None if balance is None else balance["recovery_pct"],
        "carr": flow.get("carr"),
        "hausner": flow.get("hausner"),
        "aor": flow.get("aor"),
    }


# Writes a limit in readable form, e.g. "200 - 900" or ">= 95".
def limit_range_text(low: float | None, high: float | None) -> str:
    """Writes a limit as text: "200 - 900", ">= 95" or "<= 15"."""
    if low is not None and high is not None:
        return f"{low:g} - {high:g}"
    return f">= {low:g}" if low is not None else f"<= {high:g}"


# WHAT: Compares every value with its limit: minimum <= value <= maximum.
# OUTPUT: table rows, overall verdict and the names of the values that failed.
# IN THE APP: card "Limit check" (tab 1) and column "Limits" (tab 2), green or red.
def check_limits(values: dict, limits: dict) -> tuple[list[list[str]], str, list[str]]:
    """
    Compares results with the acceptance limits.

    Returns (table rows, overall verdict, names of the failed parameters).
    The verdict is "Within limits", "Outside limits", "Incomplete" (a value is
    missing) or "" when no limit was set.
    """
    rows = []
    failed = []
    for key, label, unit in LIMIT_FIELDS:
        if key not in limits:
            continue
        low, high = limits[key]
        value = values.get(key)
        if value is None:
            status, value_text = "No value", "N/A"
        else:
            # Rounded to 9 decimals first, so a value exactly on a limit is inside (see LIMIT_COMPARE_DECIMALS)
            compared = round(value, LIMIT_COMPARE_DECIMALS)
            inside = (low is None or compared >= low) and (high is None or compared <= high)
            status = "Within limits" if inside else "Outside limits"
            value_text = f"{value:.2f}"
            if not inside:
                failed.append(label)
        rows.append([f"{label} [{unit}]", value_text, limit_range_text(low, high), status])

    if not rows:
        verdict = ""
    elif failed:
        verdict = "Outside limits"
    elif all(row[3] == "Within limits" for row in rows):
        verdict = "Within limits"
    else:
        verdict = "Incomplete"
    return rows, verdict, failed
