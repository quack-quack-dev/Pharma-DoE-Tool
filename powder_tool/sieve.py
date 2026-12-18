"""Sieve analysis: validation, Q3 and q3, D10/D50/D90, powder balance and acceptance limits."""

from __future__ import annotations

import math

import pandas as pd

from .numeric import (
    _coerce_numeric_sequence,
    _opt_float,
    _read_csv_table,
    _require_finite_float,
    _to_finite_float_list,
    parse_finite_float,
)


# Source: Group 5 Multi-Batch UI Performance Bound (limits concurrent plot generation to <= 10 batches)
MAX_BATCH_FILES = 10


# Source: Ph. Eur. 2.9.38 (Analytical Sieving) — maximum acceptable gravimetric mass loss = 5% (recovery >= 95%)
PH_EUR_MAX_SIEVING_LOSS_PCT = 5.0


# Source: Ph. Eur. 2.9.38 / ISO 9276-1 / Ph. Eur. 2.9.36 — optional acceptance limit parameter registry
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


# Source: IEEE 754-2019 / ISO 9276-1 — finite upper particle-size bound (1e12 µm = 10^6 m)
# well above physical granular materials and safely inside Matplotlib LogLocator range
MAX_SIEVE_SIZE_UM = 1e12


# Source: Ph. Eur. 2.9.38 / ISO 3310-1: A valid analytical sieve stack requires at
# least one wire-mesh sieve plus the collecting pan (minimum 2 stages)
MIN_SIEVE_STAGES = 2


# Source: Ph. Eur. 2.9.38 / ISO 9276-1: Collecting pan represents aperture x = 0.0 µm
PAN_MESH_UM = 0.0


# Source: HHU Düsseldorf Lab Protocol (PD01) / Analytical balance readability precision
# (rounding to 6 decimal places eliminates IEEE 754 binary subtraction artifacts)
RETAINED_MASS_DECIMALS = 6


# Source: Ph. Eur. 2.9.38 / HHU Düsseldorf PD01 CSV schema for sieve gravimetric data
REQUIRED_SIEVE_COLUMNS = ("mesh_um", "empty_g", "full_g")


def validate_sieve_data(
    mesh_sizes,
    empty_weights,
    full_weights,
    x_max_um=DEFAULT_X_MAX_UM,
) -> dict:
    """
    Validates gravimetric sieve analysis inputs and computes retained masses.

    Returns a dictionary containing cleaned lists of mesh sizes [µm], empty sieve
    weights [g], full sieve weights [g], retained masses [g], and upper class
    boundary x_max_um [µm].
    """
    mesh_raw = _coerce_numeric_sequence(mesh_sizes, "mesh_sizes")
    empty_raw = _coerce_numeric_sequence(empty_weights, "empty_weights")
    full_raw = _coerce_numeric_sequence(full_weights, "full_weights")

    if not (len(mesh_raw) == len(empty_raw) == len(full_raw)):
        raise ValueError(
            "Input sequences 'mesh_sizes', 'empty_weights', and 'full_weights' must have equal lengths "
            f"(received {len(mesh_raw)}, {len(empty_raw)}, {len(full_raw)})."
        )

    # Source: Ph. Eur. 2.9.38 / ISO 3310-1 — minimum 2 stages (at least 1 test sieve + collecting pan)
    if len(mesh_raw) < MIN_SIEVE_STAGES:
        raise ValueError(
            f"At least {MIN_SIEVE_STAGES} sieve stages (at least one mesh sieve and the 0 µm pan) "
            f"are required (received {len(mesh_raw)})."
        )

    x_max_clean = parse_finite_float(x_max_um, "x_max_um")
    # Source: IEEE 754-2019 / ISO 9276-1 — enforce safe finite upper aperture bound
    if x_max_clean > MAX_SIEVE_SIZE_UM:
        raise ValueError(
            f"Upper size bound x_max_um ({x_max_clean:g} µm) exceeds maximum supported "
            f"particle size limit ({MAX_SIEVE_SIZE_UM:g} µm)."
        )

    mesh_clean: list[float] = []
    empty_clean: list[float] = []
    full_clean: list[float] = []

    for idx, (m_raw, e_raw, f_raw) in enumerate(zip(mesh_raw, empty_raw, full_raw)):
        stage = idx + 1
        m_val = parse_finite_float(m_raw, f"Stage {stage} mesh_um")
        e_val = parse_finite_float(e_raw, f"Stage {stage} empty_g")
        f_val = parse_finite_float(f_raw, f"Stage {stage} full_g")

        # Source: Ph. Eur. 2.9.38 / SI physical non-negativity — apertures and masses cannot be negative
        if m_val < 0.0:
            raise ValueError(f"Stage {stage}: mesh size cannot be negative ({m_val} µm).")
        if e_val < 0.0:
            raise ValueError(f"Stage {stage}: empty sieve weight cannot be negative ({e_val} g).")
        if f_val < 0.0:
            raise ValueError(f"Stage {stage}: full sieve weight cannot be negative ({f_val} g).")

        # Source: Ph. Eur. 2.9.38 — retained mass m_i = m_full,i - m_empty,i must satisfy m_i >= 0
        if f_val < e_val:
            raise ValueError(
                f"Stage {stage} ({m_val} µm): full weight ({f_val} g) is less than empty weight "
                f"({e_val} g). Retained mass cannot be negative."
            )

        mesh_clean.append(m_val)
        empty_clean.append(e_val)
        full_clean.append(f_val)

    # Source: Ph. Eur. 2.9.38 / ISO 9276-1 — sieves must be ordered strictly decreasing from top sieve to pan
    for idx in range(len(mesh_clean) - 1):
        if mesh_clean[idx] <= mesh_clean[idx + 1]:
            raise ValueError(
                f"Mesh sizes must be strictly decreasing from coarsest top sieve to pan. "
                f"Stage {idx + 1} ({mesh_clean[idx]} µm) is not greater than "
                f"Stage {idx + 2} ({mesh_clean[idx + 1]} µm)."
            )

    # Source: Ph. Eur. 2.9.38 / ISO 9276-1 — final row must be the collecting pan (aperture = 0 µm)
    if mesh_clean[-1] != PAN_MESH_UM:
        raise ValueError(
            f"Final row must be the collecting pan with mesh size {PAN_MESH_UM} µm "
            f"(received {mesh_clean[-1]} µm)."
        )

    # Source: ISO 9276-1 — upper boundary x_max must strictly exceed top sieve aperture so dx_0 = x_max - x_0 > 0
    if x_max_clean <= mesh_clean[0]:
        raise ValueError(
            f"Upper size bound x_max_um ({x_max_clean} µm) must be strictly greater than "
            f"the largest sieve mesh size ({mesh_clean[0]} µm)."
        )

    # Source: Ph. Eur. 2.9.38 — gravimetric retained mass m_i = m_full,i - m_empty,i
    raw_retained = [f - e for f, e in zip(full_clean, empty_clean)]
    retained_masses = [round(m, RETAINED_MASS_DECIMALS) for m in raw_retained]

    # Source: Ph. Eur. 2.9.38 / ISO 9276-1 — total retained mass m_total = sum(m_i) must be > 0
    if sum(raw_retained) <= 0.0 or sum(retained_masses) <= 0.0:
        raise ValueError(
            "Total retained powder mass across all sieves is 0 g. "
            "At least one sieve or pan must retain powder (> 0 g)."
        )

    return {
        "mesh_sizes": mesh_clean,
        "empty_weights": empty_clean,
        "full_weights": full_clean,
        "retained_masses": retained_masses,
        "x_max_um": x_max_clean,
    }


def suggested_x_max(coarsest_sieve_um: float) -> float:
    """
    Upper size limit that fits a sieve stack: the default 2000 µm, or 25 % above
    the coarsest sieve when that sieve is too large for the default.
    """
    return max(DEFAULT_X_MAX_UM, coarsest_sieve_um * 1.25)


def load_sieve_csv(csv_text: str) -> tuple[list[float], list[float], list[float]]:
    """
    Parses and validates a sieve analysis CSV string containing columns
    'mesh_um', 'empty_g', and 'full_g'.

    Returns (mesh_list, empty_list, full_list).
    """
    df = _read_csv_table(csv_text, REQUIRED_SIEVE_COLUMNS)

    mesh_list: list[float] = []
    empty_list: list[float] = []
    full_list: list[float] = []

    for line_no, (_, row) in enumerate(df.iterrows(), start=2):
        mesh_list.append(parse_finite_float(row["mesh_um"], f"CSV line {line_no} 'mesh_um'"))
        empty_list.append(parse_finite_float(row["empty_g"], f"CSV line {line_no} 'empty_g'"))
        full_list.append(parse_finite_float(row["full_g"], f"CSV line {line_no} 'full_g'"))

    # Source: Ph. Eur. 2.9.38 / ISO 9276-1 — ensure upper boundary strictly exceeds coarsest sieve aperture without ULP collapse
    x_max_auto = suggested_x_max(mesh_list[0])
    if not math.isfinite(x_max_auto):
        raise ValueError(
            f"Coarsest mesh size ({mesh_list[0]} µm) is too large to compute a finite upper boundary x_max_um."
        )
    validated = validate_sieve_data(mesh_list, empty_list, full_list, x_max_um=x_max_auto)

    return (
        validated["mesh_sizes"],
        validated["empty_weights"],
        validated["full_weights"],
    )


def _unpack_validated_sieve(validated, fallback_x_max: float) -> tuple[list[float], list[float], list[float], list[float], float]:
    """
    Extracts cleaned sieve arrays and x_max_um from the return value of
    validate_sieve_data (supports dict or 5-tuple conventions from Module A).
    """
    if isinstance(validated, dict):
        mesh_raw = validated.get("mesh_sizes", validated.get("mesh_um", validated.get("mesh_clean")))
        empty_raw = validated.get("empty_weights", validated.get("empty_g", validated.get("empty_clean")))
        full_raw = validated.get("full_weights", validated.get("full_g", validated.get("full_clean")))
        retained_raw = validated.get("retained_masses", validated.get("retained_g", validated.get("retained_mass_g")))
        x_max_raw = validated.get("x_max_um", validated.get("x_max_clean", fallback_x_max))
        if any(item is None for item in (mesh_raw, empty_raw, full_raw, retained_raw, x_max_raw)):
            raise ValueError("Validated sieve payload is missing one or more required fields.")
    elif isinstance(validated, tuple) and len(validated) == 5:
        mesh_raw, empty_raw, full_raw, retained_raw, x_max_raw = validated
    else:
        raise TypeError(
            "validate_sieve_data must return a dict or a 5-tuple "
            "(mesh_clean, empty_clean, full_clean, retained_g, x_max_clean)."
        )

    mesh_clean = _to_finite_float_list(mesh_raw, "mesh_clean")
    empty_clean = _to_finite_float_list(empty_raw, "empty_clean")
    full_clean = _to_finite_float_list(full_raw, "full_clean")
    retained_g = _to_finite_float_list(retained_raw, "retained_g")
    x_max_clean = _require_finite_float(x_max_raw, "x_max_um")

    if not (len(mesh_clean) == len(empty_clean) == len(full_clean) == len(retained_g) >= 2):
        raise ValueError("Validated sieve arrays must have equal length and at least 2 entries.")

    return mesh_clean, empty_clean, full_clean, retained_g, x_max_clean


def interpolate_quantile(
    q_target: float,
    q3_asc: list[float],
    x_asc: list[float],
    mode: str = "linear",
) -> tuple[float, bool]:
    """
    Interpolates a particle size quantile x(q_target) from an ascending
    cumulative undersize distribution (q3_asc [%], x_asc [µm]).

    Returns:
        (interpolated_size_um, fell_back_to_linear)
    """
    if not isinstance(mode, str) or mode not in {"linear", "log"}:
        raise ValueError(f"Interpolation mode must be 'linear' or 'log' (received {mode!r}).")

    q_val = _require_finite_float(q_target, "q_target")
    # Source: ISO 9276-1; Ph. Eur. 2.9.38 (interior cumulative undersize quantile range 0% < Q3 < 100%)
    if not (0.0 < q_val < 100.0):
        raise ValueError(f"Target quantile q_target must satisfy 0 < q_target < 100 (received {q_val}).")

    q_vals = _to_finite_float_list(q3_asc, "q3_asc")
    x_vals = _to_finite_float_list(x_asc, "x_asc")

    if len(q_vals) != len(x_vals) or len(q_vals) < 2:
        raise ValueError("q3_asc and x_asc must have equal length and contain at least 2 points.")

    for i in range(len(q_vals) - 1):
        # Source: ISO 9276-1 (cumulative undersize Q3 is monotonically non-decreasing with particle size)
        if q_vals[i] > q_vals[i + 1]:
            raise ValueError(
                f"q3_asc must be monotonically non-decreasing (found {q_vals[i]} followed by {q_vals[i + 1]})."
            )
        # Source: ISO 9276-1 (sieve aperture grid x_asc must be strictly increasing)
        if x_vals[i] >= x_vals[i + 1]:
            raise ValueError(
                f"x_asc must be strictly increasing (found {x_vals[i]} followed by {x_vals[i + 1]})."
            )

    if not (q_vals[0] <= q_val <= q_vals[-1]):
        raise ValueError(
            f"Target quantile {q_val}% lies outside cumulative distribution range "
            f"[{q_vals[0]}%, {q_vals[-1]}%]."
        )

    # Locate bracketing interval with q_l <= q_target <= q_u and strictly positive step q_u > q_l
    # (skips flat zero-mass plateaus safely to prevent division by zero).
    for i in range(len(q_vals) - 1):
        q_l, q_u = q_vals[i], q_vals[i + 1]
        x_l, x_u = x_vals[i], x_vals[i + 1]

        if q_l <= q_val <= q_u and q_u > q_l:
            # Exact match at a distribution knot or interior plateau boundary returns the knot directly.
            if q_val == q_l:
                return float(x_l), False
            if q_val == q_u:
                return float(x_u), False

            # Normalized interpolation fraction within the bracketing cumulative interval
            # Source: ISO 9276-1; Ph. Eur. 2.9.38
            fraction = (q_val - q_l) / (q_u - q_l)

            if mode == "log":
                if x_l > 0.0 and x_u > 0.0:
                    # Source: ISO 9276-1; Ph. Eur. 2.9.38 (logarithmic interpolation on Q3 vs log10(x))
                    log_x = math.log10(x_l) + fraction * (math.log10(x_u) - math.log10(x_l))
                    return float(10.0 ** log_x), False
                # Explicit fallback to linear interpolation when lower aperture <= 0 µm (e.g. pan)
                # Source: ISO 9276-1; Ph. Eur. 2.9.38 (linear interpolation formula)
                linear_val = x_l + fraction * (x_u - x_l)
                return float(linear_val), True

            # Source: ISO 9276-1; Ph. Eur. 2.9.38 (linear interpolation formula)
            linear_val = x_l + fraction * (x_u - x_l)
            return float(linear_val), False

    raise ValueError(
        f"Cannot interpolate q_target={q_val}%: no strictly increasing Q3 interval brackets the target."
    )


def analyze_sieve_data(
    mesh_sizes,
    empty_weights,
    full_weights,
    x_max_um: float = 2000.0,
    interpolation_mode: str = "linear",
) -> tuple[pd.DataFrame, dict]:
    """
    Performs analytical sieve distribution calculations, quantile interpolation
    (D10, D50, D90), and span computation in accordance with Ph. Eur. 2.9.38
    and ISO 9276-1.
    """
    if not isinstance(interpolation_mode, str) or interpolation_mode not in {"linear", "log"}:
        raise ValueError(
            f"interpolation_mode must be 'linear' or 'log' (received {interpolation_mode!r})."
        )

    validated = validate_sieve_data(
        mesh_sizes, empty_weights, full_weights, x_max_um=x_max_um
    )
    mesh_clean, empty_clean, full_clean, retained_g, x_max_clean = _unpack_validated_sieve(
        validated, fallback_x_max=x_max_um
    )

    # Source: Ph. Eur. 2.9.38; ISO 9276-1 (total recovered powder mass across all sieves and pan)
    total_mass = float(sum(retained_g))
    if not math.isfinite(total_mass) or total_mass <= 0.0:
        raise ValueError("Total retained powder mass must be strictly positive (> 0 g).")

    # Source: ISO 9276-1; Ph. Eur. 2.9.38 (mass fraction Delta Q3_i [%] = (m_i / m_total) * 100)
    delta_q3_pct = [(m / total_mass) * 100.0 for m in retained_g]

    # Source: ISO 9276-1; Ph. Eur. 2.9.38 (cumulative undersize Q3(x_i) [%] = sum of finer fractions)
    # Clamped to [0.0, 100.0] to prevent IEEE-754 floating-point overshoot beyond 100.0%.
    q3_undersize_pct = [
        min(100.0, max(0.0, float(sum(delta_q3_pct[i + 1:]))))
        for i in range(len(mesh_clean))
    ]

    # Source: ISO 9276-1 (upper aperture limit of size class i is adjacent coarser sieve or assumed x_max)
    upper_bounds = [x_max_clean] + mesh_clean[:-1]
    # Source: ISO 9276-1 (particle size class width Delta x_i = x_upper,i - x_lower,i [µm])
    class_widths = [hi - lo for lo, hi in zip(mesh_clean, upper_bounds)]
    # Source: ISO 9276-1 (arithmetic class midpoint x_m,i = x_lower,i + (x_upper,i - x_lower,i) / 2 [µm]; overflow-safe)
    class_midpoints = [lo + (hi - lo) / 2.0 for lo, hi in zip(mesh_clean, upper_bounds)]
    # Source: ISO 9276-1 (mass density distribution q3(x_i) = Delta Q3_i / Delta x_i [%/µm])
    q3_density = [
        (dq / dx) if dx > 0.0 else 0.0
        for dq, dx in zip(delta_q3_pct, class_widths)
    ]

    n_stages = len(mesh_clean)
    sieve_labels = [f"Sieve {i + 1}" for i in range(n_stages - 1)] + ["Pan"]

    # Store unrounded finite floats in df_sieve so downstream plotting preserves exact small-mesh apertures
    df_sieve = pd.DataFrame({
        "Sieve": sieve_labels,
        "Mesh size [µm]": mesh_clean,
        "Empty sieve [g]": empty_clean,
        "Sieve + residue [g]": full_clean,
        "Retained mass [g]": retained_g,
        "dQ3 [%]": delta_q3_pct,
        "Q3 (undersize) [%]": q3_undersize_pct,
        "Class width dx [µm]": class_widths,
        "Midpoint [µm]": class_midpoints,
        "q3 [%/µm]": q3_density,
    })

    # Ascending (x, Q3) grid from pan (0 µm, 0%) to assumed maximum particle size (x_max_um, 100%)
    # Source: ISO 9276-1; Ph. Eur. 2.9.38
    x_asc = list(reversed(mesh_clean)) + [x_max_clean]
    q3_asc = list(reversed(q3_undersize_pct)) + [100.0]

    # Source: ISO 9276-1; Ph. Eur. 2.9.38; USP <429> (characteristic quantiles at Q3 = 10%, 50%, 90%)
    d10, fb_d10 = interpolate_quantile(10.0, q3_asc, x_asc, mode=interpolation_mode)
    d50, fb_d50 = interpolate_quantile(50.0, q3_asc, x_asc, mode=interpolation_mode)
    d90, fb_d90 = interpolate_quantile(90.0, q3_asc, x_asc, mode=interpolation_mode)

    fallback_quantiles = [
        label
        for label, fell_back in (("D10", fb_d10), ("D50", fb_d50), ("D90", fb_d90))
        if fell_back
    ]
    if fallback_quantiles:
        interpolation_note = (
            "Logarithmic interpolation fell back to linear interpolation for "
            f"{', '.join(fallback_quantiles)} because the lower bracketing aperture is <= 0 µm."
        )
    else:
        interpolation_note = None

    # Above the coarsest sieve nothing was measured: Q3 is assumed to rise in a straight line
    # to 100 % at x_max. A D value in that range therefore depends on the chosen x_max.
    coarsest_sieve = mesh_clean[0]
    assumed_quantiles = [
        label for label, value in (("D10", d10), ("D50", d50), ("D90", d90)) if value > coarsest_sieve
    ]
    if assumed_quantiles:
        assumed_note = (
            f"{', '.join(assumed_quantiles)} lie(s) above the coarsest sieve ({coarsest_sieve:g} µm), where "
            f"nothing was measured. The value and the span depend on the assumed upper size limit "
            f"x_max ({x_max_clean:g} µm)."
        )
        interpolation_note = assumed_note if interpolation_note is None else f"{interpolation_note} {assumed_note}"

    # Source: ISO 9276-1 (interdecile distribution width = D90 - D10 [µm])
    span_um = d90 - d10
    if not math.isfinite(d50) or d50 <= 0.0:
        raise ValueError(
            f"Median particle size D50 must be strictly positive (> 0 µm) to compute relative span (got {d50})."
        )
    # Source: ISO 9276-1; USP <429> (dimensionless relative span = (D90 - D10) / D50)
    relative_span = span_um / d50

    metrics = {
        "total_mass_g": round(total_mass, 4),
        "x_max_um": round(x_max_clean, 4),
        "interpolation_mode": interpolation_mode,
        "interpolation_note": interpolation_note,
        "D10_um": round(d10, 4),
        "D50_um": round(d50, 4),
        "D90_um": round(d90, 4),
        "span_um": round(span_um, 4),
        "relative_span": round(relative_span, 4),
    }

    return df_sieve, metrics


def _rows_to_lists(rows) -> tuple[list[float], list[float], list[float]]:
    """Validates and converts UI/API sieve table rows into numeric (mesh, empty, full) lists."""
    if not isinstance(rows, list) or len(rows) < MIN_SIEVE_STAGES:
        raise ValueError(f"At least {MIN_SIEVE_STAGES} sieve rows (including the pan) are required.")
    mesh: list[float] = []
    empty: list[float] = []
    full: list[float] = []
    for i, row in enumerate(rows, 1):
        if not isinstance(row, (list, tuple)) or len(row) != 3:
            raise ValueError(f"Row {i}: expected [mesh_um, empty_g, full_g].")
        mesh.append(parse_finite_float(row[0], f"Row {i}, Mesh size [µm]"))
        empty.append(parse_finite_float(row[1], f"Row {i}, Empty sieve [g]"))
        full.append(parse_finite_float(row[2], f"Row {i}, Sieve + residue [g]"))
    return mesh, empty, full


def _xmax_and_mode(inputs: dict) -> tuple[float, str]:
    """Parses and validates optional upper particle size bound x_max_um and interpolation mode."""
    raw_xmax = inputs.get("x_max_um", inputs.get("x_max"))
    x_max = _opt_float(raw_xmax, "Upper size limit x_max [µm]")
    x_max = DEFAULT_X_MAX_UM if x_max is None else x_max
    if x_max <= 0.0:
        raise ValueError("Upper size limit x_max must be > 0 µm.")
    if x_max > MAX_SIEVE_SIZE_UM:
        raise ValueError(
            f"Upper size limit x_max ({x_max:g} µm) exceeds maximum supported limit ({MAX_SIEVE_SIZE_UM:g} µm)."
        )
    raw_mode = inputs.get("interp_mode", inputs.get("interpolation_mode", inputs.get("mode", "linear")))
    if not isinstance(raw_mode, str):
        raise ValueError("Interpolation mode must be 'linear' or 'log'.")
    mode = raw_mode.strip().lower()
    if mode not in ("linear", "log"):
        raise ValueError("Interpolation mode must be 'linear' or 'log'.")
    return x_max, mode


def _compute_powder_balance(retained_g: float, initial_g: float | None) -> dict | None:
    """
    Computes retained vs. lost powder gravimetric mass balance and Ph. Eur. 2.9.38
    5% mass-loss compliance check. Returns None when initial_g is not provided.
    """
    if initial_g is None:
        return None
    initial_val = parse_finite_float(initial_g, "Initial sample mass [g]")
    retained_val = parse_finite_float(retained_g, "Total retained mass [g]")
    # Source: Ph. Eur. 2.9.38 — initial test sample mass must be strictly positive (> 0 g)
    if initial_val <= 0.0:
        raise ValueError("Initial sample mass must be > 0 g.")

    # Source: Ph. Eur. 2.9.38 — gravimetric mass loss m_lost = m_initial - m_retained
    lost_g = initial_val - retained_val
    # Source: Ph. Eur. 2.9.38 — gravimetric recovery [%] = (m_retained / m_initial) * 100
    recovery_pct = (retained_val / initial_val) * 100.0
    # Source: Ph. Eur. 2.9.38 — percentage mass loss [%] = (m_lost / m_initial) * 100
    loss_pct = (lost_g / initial_val) * 100.0
    if not (math.isfinite(lost_g) and math.isfinite(recovery_pct) and math.isfinite(loss_pct)):
        raise ValueError("Numerical overflow while computing powder mass balance.")

    return {
        "initial": initial_val,
        "retained": retained_val,
        "lost": lost_g,
        "recovery_pct": recovery_pct,
        "loss_pct": loss_pct,
        # Source: Ph. Eur. 2.9.38 — sieving mass loss should not exceed 5% of initial mass
        "exceeds_loss_limit": loss_pct > PH_EUR_MAX_SIEVING_LOSS_PCT,
        # More powder on the sieves than was put in is impossible: a weighing or typing mistake.
        # The results are still shown, with a warning, because the sieve data itself may be right.
        "retained_exceeds_initial": lost_g < 0.0,
    }


def balance_warning(bal: dict) -> str:
    """Returns the warning text for a powder balance, or "" when it is plausible."""
    if bal["retained_exceeds_initial"]:
        return "retained mass is larger than the initial mass: check the weights"
    if bal["exceeds_loss_limit"]:
        return ">5% Ph. Eur. 2.9.38 loss warning"
    return ""


def _collect_limit_values(metrics: dict, bal: dict | None, flow: dict | None = None) -> dict:
    """Assembles numeric parameter values checked against optional user acceptance limits."""
    flow = flow or {}
    return {
        "d10": metrics["D10_um"],
        "d50": metrics["D50_um"],
        "d90": metrics["D90_um"],
        "relative_span": metrics["relative_span"],
        "recovery_pct": None if bal is None else bal["recovery_pct"],
        "carr": flow.get("carr"),
        "hausner": flow.get("hausner"),
        "aor": flow.get("aor"),
    }


def _parse_limits(raw) -> dict[str, tuple[float | None, float | None]]:
    """Validates optional min/max acceptance limit intervals for each supported parameter."""
    limits: dict[str, tuple[float | None, float | None]] = {}
    if not isinstance(raw, dict):
        return limits
    for key, label, _unit in LIMIT_FIELDS:
        entry = raw.get(key)
        if not isinstance(entry, dict):
            continue
        lo = _opt_float(entry.get("min"), f"{label} limit (min)")
        hi = _opt_float(entry.get("max"), f"{label} limit (max)")
        if lo is None and hi is None:
            continue
        if lo is not None and hi is not None and lo > hi:
            raise ValueError(f"{label}: minimum limit ({lo:g}) is larger than maximum limit ({hi:g}).")
        limits[key] = (lo, hi)
    return limits


def _range_text(lo: float | None, hi: float | None) -> str:
    """Formats a one-sided or two-sided acceptance limit range for display."""
    if lo is not None and hi is not None:
        return f"{lo:g} - {hi:g}"
    return f">= {lo:g}" if lo is not None else f"<= {hi:g}"


def _check_limits(
    values: dict,
    limits: dict[str, tuple[float | None, float | None]],
) -> tuple[list[list[str]], str | None, list[str]]:
    """Evaluates measured values against optional min/max acceptance criteria."""
    rows: list[list[str]] = []
    failed: list[str] = []
    for key, label, unit in LIMIT_FIELDS:
        if key not in limits:
            continue
        lo, hi = limits[key]
        val = values.get(key)
        if val is None or not math.isfinite(float(val)):
            status = "No value"
            val_str = "N/A"
        else:
            fval = float(val)
            if (lo is None or fval >= lo) and (hi is None or fval <= hi):
                status = "Within limits"
            else:
                status = "Outside limits"
                failed.append(label)
            val_str = f"{fval:.2f}"
        rows.append([f"{label} [{unit}]", val_str, _range_text(lo, hi), status])

    if not rows:
        return rows, None, failed
    if failed:
        return rows, "Outside limits", failed
    overall = "Within limits" if all(r[3] == "Within limits" for r in rows) else "Incomplete"
    return rows, overall, failed


def _bracket_index_for_quantile(q_val: float, q_vals: list[float]) -> int | None:
    """
    Returns the index i of the bracketing interval [q_i, q_i+1] that interpolate_quantile()
    uses for q_val (identical search rule: first interval with q_l <= q <= q_u and q_u > q_l).
    Used only to *report* which two grid points were used; it does not compute the value.
    """
    for i in range(len(q_vals) - 1):
        q_l, q_u = q_vals[i], q_vals[i + 1]
        if q_l <= q_val <= q_u and q_u > q_l:
            return i
    return None


def interpolate_cumulative_at_size(
    x_target: float,
    q3_asc: list[float],
    x_asc: list[float],
    mode: str = "linear",
) -> tuple[float, bool, int]:
    """
    Forward counterpart of interpolate_quantile(): returns the cumulative undersize
    Q3(x_target) [%] on the ascending (x, Q3) grid, using the SAME interpolation
    convention as the selected quantile method:
      - 'linear': Q3 linear in x                      (Ph. Eur. 2.9.38 / ISO 9276-1)
      - 'log'   : Q3 linear in log10(x); falls back to linear in the pan interval
                  where the lower boundary is 0 µm (reported as fell_back=True),
                  exactly like interpolate_quantile().
    Never extrapolates: x_target must lie within [x_asc[0], x_asc[-1]] (pan .. x_max).

    Returns (q3_percent, fell_back_to_linear, bracket_index).
    """
    if not isinstance(mode, str) or mode not in {"linear", "log"}:
        raise ValueError(f"Interpolation mode must be 'linear' or 'log' (received {mode!r}).")
    x_val = _require_finite_float(x_target, "x_target")
    q_vals = _to_finite_float_list(q3_asc, "q3_asc")
    x_vals = _to_finite_float_list(x_asc, "x_asc")
    if len(q_vals) != len(x_vals) or len(q_vals) < 2:
        raise ValueError("q3_asc and x_asc must have equal length and contain at least 2 points.")
    for i in range(len(q_vals) - 1):
        # Source: ISO 9276-1 (Q3 non-decreasing; aperture grid strictly increasing)
        if q_vals[i] > q_vals[i + 1]:
            raise ValueError(
                f"q3_asc must be monotonically non-decreasing (found {q_vals[i]} followed by {q_vals[i + 1]})."
            )
        if x_vals[i] >= x_vals[i + 1]:
            raise ValueError(
                f"x_asc must be strictly increasing (found {x_vals[i]} followed by {x_vals[i + 1]})."
            )
    if not (x_vals[0] <= x_val <= x_vals[-1]):
        raise ValueError(
            f"Particle size {x_val:g} µm lies outside the supported range "
            f"[{x_vals[0]:g} µm, {x_vals[-1]:g} µm] (pan .. assumed x_max); no extrapolation is performed."
        )
    for i in range(len(x_vals) - 1):
        x_l, x_u = x_vals[i], x_vals[i + 1]
        if x_l <= x_val <= x_u:
            q_l, q_u = q_vals[i], q_vals[i + 1]
            if x_val == x_l:
                return float(q_l), False, i
            if x_val == x_u:
                return float(q_u), False, i
            if mode == "log":
                if x_l > 0.0:
                    # Source: ISO 9276-1 (logarithmic interpolation: Q3 linear in log10(x))
                    frac = (math.log10(x_val) - math.log10(x_l)) / (math.log10(x_u) - math.log10(x_l))
                    return float(q_l + frac * (q_u - q_l)), False, i
                # Same explicit fallback as interpolate_quantile(): lower boundary <= 0 µm (pan)
                frac = (x_val - x_l) / (x_u - x_l)
                return float(q_l + frac * (q_u - q_l)), True, i
            # Source: ISO 9276-1; Ph. Eur. 2.9.38 (linear interpolation formula)
            frac = (x_val - x_l) / (x_u - x_l)
            return float(q_l + frac * (q_u - q_l)), False, i
    raise ValueError(f"Cannot interpolate Q3 at x = {x_val:g} µm.")
