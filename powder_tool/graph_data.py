# ===== DATA FOR THE INTERACTIVE GRAPHS =====
# WHAT: Packs sieve results so that Plotly can draw curves and bars from them in the browser.
# Also answers clicks in graphs ("Read values") and the comparison with a reference batch.
# USED BY: api.py. The drawing itself happens in the browser with web/graphs/figures.js.
# MAIN FUNCTIONS: build_sieve_graph_dataset(), run_graph_query(), run_graph_reference().
"""
Data for the interactive graphs in the web page.

Three jobs:
    1. turn one analysed sieve file into the numbers the browser draws
       (`build_sieve_graph_dataset`) and prepare the flowability chart data
    2. answer a question about a curve: "which size at Q3 = 75 %?" or
       "which Q3 at 500 µm?" (`run_graph_query`)
    3. compare several batches with a reference batch (`run_graph_reference`)

All numbers are sent unrounded, so the graphs show the full precision.
"""

from __future__ import annotations

import hashlib
import json

import pandas as pd

from .flowability import COMPARE_FLOW_SPECS
from .numeric import finite_number_list, parse_finite_float
from .sieve import (
    INTERPOLATION_MODES,
    MAX_BATCH_FILES,
    PAN_MESH_UM,
    interpolate_cumulative_at_size,
    interpolate_quantile,
)

# Version of the graph data format; the web page checks it
GRAPH_SCHEMA_VERSION = 1

# Matplotlib marker code -> Plotly.js marker symbol (same visual encoding as COMPARE_MARKERS)
PLOTLY_MARKER_SYMBOLS = {
    "o": "circle", "s": "square", "^": "triangle-up", "D": "diamond", "v": "triangle-down",
    "P": "cross", "X": "x", "h": "hexagon", "<": "triangle-left", ">": "triangle-right",
}

# Largest number of grid points accepted from the browser (a sieve stack has far fewer than 100 stages)
MAX_QUERY_GRID_POINTS = 500

# Largest number of datasets in one query or reference comparison
MAX_GRAPH_ITEMS = 2 * MAX_BATCH_FILES

# The characteristic sizes shown in the graphs: (Q3 in %, name)
GRAPH_QUANTILES = ((10.0, "D10"), (50.0, "D50"), (90.0, "D90"))


# =============================================================================
# Graph data of one analysed sieve file
# =============================================================================

# ===== POINTS, CLASSES AND QUANTILES OF A SIEVE CURVE =====
# OUTPUT: points of the Q3 curve with an explanation (measured, pan or assumed x_max).
def graph_points(table: pd.DataFrame, grid_x: list[float], grid_q3: list[float]) -> list[dict]:
    """The points of the Q3 curve from the pan up to x_max, each with a text that says what it is."""
    sieve_names = list(reversed([str(name) for name in table["Sieve"]]))
    last = len(grid_x) - 1
    points = []
    for i in range(len(grid_x)):
        if i == last:
            kind, label = "upper", "Assumed upper boundary x_max (not a measured aperture)"
        elif i == 0 and grid_x[i] == PAN_MESH_UM:
            kind, label = "pan", "Collecting pan (0 µm): Q3 = 0 % by definition"
        else:
            kind, label = "measured", f"{sieve_names[i]} aperture (measured)"
        points.append({"x": grid_x[i], "q3": grid_q3[i], "kind": kind, "label": label})
    return points


# OUTPUT: size classes (bars) with mass share and density q3.
def graph_classes(table: pd.DataFrame) -> list[dict]:
    """The size classes (bars of the q3 density chart), from the pan up to the coarsest sieve."""
    rows = table.to_dict(orient="records")
    classes = []
    for position in range(len(rows) - 1, -1, -1):  # the table starts with the coarsest sieve
        row = rows[position]
        lower = float(row["Mesh size [µm]"])
        width = float(row["Class width dx [µm]"])
        # Source: ISO 9276-1 (upper interval boundary = lower aperture + class width) — as plot_q3_density()
        upper = lower + width
        if lower > 0.0:
            label = f"{lower:g}–{upper:g} µm"
        else:
            label = f"0–{upper:g} µm (pan)"
        classes.append({
            "sieve": str(row["Sieve"]),
            "label": label,
            "lower": lower,
            "upper": upper,
            "width": width,
            "midpoint": float(row["Midpoint [µm]"]),
            "retained_g": float(row["Retained mass [g]"]),
            "dq3_pct": float(row["dQ3 [%]"]),
            "q3_density": float(row["q3 [%/µm]"]),
            "is_pan": lower == PAN_MESH_UM,
            "upper_is_xmax": position == 0,
        })
    return classes


# OUTPUT: unrounded D10, D50 and D90 and the two measured points each one lies between.
def graph_quantiles(grid_x: list[float], grid_q3: list[float], mode: str) -> list[dict]:
    """Unrounded D10, D50 and D90 with the two grid points each one was interpolated between."""
    quantiles = []
    for q_target, name in GRAPH_QUANTILES:
        value, fell_back, i = interpolate_quantile(q_target, grid_q3, grid_x, mode)
        quantiles.append({
            "name": name,
            "q": q_target,
            "value": value,
            "fallback": fell_back,
            "mode": mode,
            "bracket": {"i": i, "x_l": grid_x[i], "q_l": grid_q3[i], "x_u": grid_x[i + 1], "q_u": grid_q3[i + 1]},
        })
    return quantiles


# OUTPUT: short fingerprint of the curve. It tells the page that the data have changed.
def grid_signature(grid_x: list[float], grid_q3: list[float], mode: str, x_max_um: float) -> str:
    """A short fingerprint of a curve; the web page uses it to notice that the data has changed."""
    text = json.dumps([grid_x, grid_q3, mode, x_max_um])
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


# ===== DATA PACKAGE FOR ONE BATCH =====
# INPUT: table and key figures from analyze_sieve_data(), name, colour, symbol.
# OUTPUT: dict with unrounded values. IN THE APP: all Q3 and q3 graphs in tabs 1 and 2.
def build_sieve_graph_dataset(
    table: pd.DataFrame, metrics: dict, *, key: str, name: str, color: str, symbol: str = "circle"
) -> dict:
    """
    Packs one analysed sieve file for the interactive graphs.

    `table` and `metrics` are the two results of analyze_sieve_data(). `key`
    identifies the dataset in the web page, `name` is shown in the legend,
    `color` and `symbol` say how it is drawn.
    """
    mode = metrics["interpolation_mode"]
    grid_x = metrics["grid_x"]
    grid_q3 = metrics["grid_q3"]
    # The grid ends at x_max. metrics["x_max_um"] is rounded for the tables, so it is not used here.
    x_max_um = grid_x[-1]

    return {
        "key": str(key),
        "name": str(name),
        "color": str(color),
        "symbol": str(symbol),
        "interpolation_mode": mode,
        "interpolation_note": metrics["interpolation_note"],
        "x_max_um": x_max_um,
        "total_mass_g": float(sum(float(mass) for mass in table["Retained mass [g]"])),
        "signature": grid_signature(grid_x, grid_q3, mode, x_max_um),
        "points": graph_points(table, grid_x, grid_q3),
        "classes": graph_classes(table),
        "quantiles": graph_quantiles(grid_x, grid_q3, mode),
        "grid": {"x": grid_x, "q3": grid_q3},
        "summary": {
            "D10_um": metrics["D10_um"],
            "D50_um": metrics["D50_um"],
            "D90_um": metrics["D90_um"],
            "span_um": metrics["span_um"],
            "relative_span": metrics["relative_span"],
        },
    }


# =============================================================================
# Graph data of the flowability chart (batch comparison)
# =============================================================================

# ===== DATA FOR THE FLOWABILITY COMPARISON IN TAB 2 =====
# OUTPUT: three panels (Carr, Hausner, angle), each with the limit for "Good".
def graph_flow_specs() -> list[dict]:
    """The three panels of the flowability chart, each with its Ph. Eur. 2.9.36 limit for 'Good'."""
    specs = []
    for key, title, unit, good_limit in COMPARE_FLOW_SPECS:
        # A Hausner ratio cannot be smaller than 1, so its axis starts there
        lowest = 1.0 if key == "hausner" else 0.0
        specs.append({"key": key, "title": title, "unit": unit, "good_limit": good_limit, "lo": lowest})
    return specs


# OUTPUT: the flow values of one batch for this chart.
def flow_graph_entry(name: str, flow: dict) -> dict:
    """
    The flowability values of one batch for the flowability chart.
    `flow` is the unrounded result of flow_from_csv_columns(); a test that was not done is left out.
    """
    entry = {"key": name, "name": name}
    if "carr" in flow:
        entry["carr"] = {"value": flow["carr"], "rating": flow["carr_rating"]}
        entry["hausner"] = {"value": flow["hausner"], "rating": flow["hausner_rating"]}
        entry["bulk"] = flow["bulk"]
        entry["tapped"] = flow["tapped"]
    if "aor" in flow:
        entry["aor"] = {"value": flow["aor"], "rating": flow["aor_rating"]}
    return entry


# =============================================================================
# Reading a dataset sent back by the browser
# =============================================================================

# ===== CHECK DATA THAT THE BROWSER SENDS BACK =====
# OUTPUT: name of the dataset, cut to a sensible length.
def item_key(item: dict) -> str:
    """The key (name) of a dataset sent by the browser, cut to a sensible length."""
    return str(item.get("key", ""))[:200]


# Checks a dataset that was sent back (sizes, Q3 values, mode) before calculating with it.
def read_graph_item(item: dict, default_mode: str = "linear") -> dict:
    """
    Reads and checks one dataset {key, x, q3, mode} sent by the browser, where x and q3
    are the grid of a curve (pan ... x_max). Returns {"key", "x", "q3", "mode"} with
    lists of floats, or raises a ValueError that says what is wrong.
    """
    mode = str(item.get("mode", default_mode)).strip().lower()
    if mode not in INTERPOLATION_MODES:
        raise ValueError(f"Interpolation mode must be 'linear' or 'log' (received {mode!r}).")
    grid_x = finite_number_list(item.get("x"), "x")
    grid_q3 = finite_number_list(item.get("q3"), "q3")
    if len(grid_x) > MAX_QUERY_GRID_POINTS or len(grid_q3) > MAX_QUERY_GRID_POINTS:
        raise ValueError("Query grid is too large.")
    return {"key": item_key(item), "x": grid_x, "q3": grid_q3, "mode": mode}


# =============================================================================
# /api/graph_query: read a value off a curve
# =============================================================================

# ===== READ A VALUE FROM A CURVE =====
# FORMULA: the same interpolation as for D10/D50/D90 (functions from sieve.py).
# MEANING: Reads, for example, what % of the mass is finer than 250 µm.
def query_one_item(item: dict, query_type: str, value: float, default_mode: str) -> dict:
    """
    Answers the query for one dataset. A dataset that cannot answer (for example
    because the value lies outside its range) gives {"ok": False, "error": ...}.
    """
    try:
        dataset = read_graph_item(item, default_mode)
        grid_x, grid_q3, mode = dataset["x"], dataset["q3"], dataset["mode"]
        if query_type == "percent":
            result, fell_back, i = interpolate_quantile(value, grid_q3, grid_x, mode)
            size, q3 = result, value
        else:
            result, fell_back, i = interpolate_cumulative_at_size(value, grid_q3, grid_x, mode)
            size, q3 = value, result
    except ValueError as error:
        return {"key": item_key(item), "ok": False, "type": query_type, "input": value, "error": str(error)}

    # The result lies between the grid points i and i + 1
    x_lower, x_upper, q_lower, q_upper = grid_x[i], grid_x[i + 1], grid_q3[i], grid_q3[i + 1]
    if query_type == "percent":
        exactly_on_grid_point = value in (q_lower, q_upper)
    else:
        exactly_on_grid_point = value in (x_lower, x_upper)

    if i == len(grid_x) - 2:
        segment = "assumed_upper"   # between the coarsest sieve and the assumed x_max
    elif x_lower <= 0.0:
        segment = "pan"
    else:
        segment = "measured"

    return {
        "key": dataset["key"], "ok": True, "type": query_type, "input": value, "result": result,
        "x": size,
        "q3": q3,
        "mode": mode, "fallback": fell_back, "exact_knot": exactly_on_grid_point, "segment": segment,
        "bracket": {"i": i, "x_l": x_lower, "q_l": q_lower, "x_u": x_upper, "q_u": q_upper},
    }


# INPUT: size or percentage and the curves. OUTPUT: the value read for each batch.
# IN THE APP: "Read values", the query in the inspector and your own percentiles (e.g. D25).
def run_graph_query(inputs: dict) -> dict:
    """
    Calculation behind /api/graph_query.

    Input: {"query": {"type": "size" or "percent", "value": number},
            "items": [{"key", "x": [...], "q3": [...], "mode": "linear" or "log"}, ...]}
        "percent" asks for the particle size at a Q3 value (interpolate_quantile),
        "size" asks for Q3 at a particle size (interpolate_cumulative_at_size).
    Every dataset gets its own answer, so one that is out of range does not hide the others.
    """
    query = inputs.get("query")
    if not isinstance(query, dict):
        raise ValueError("Missing 'query' object.")
    query_type = str(query.get("type", "")).strip().lower()
    if query_type not in ("size", "percent"):
        raise ValueError("Query type must be 'size' (x -> Q3) or 'percent' (Q3 -> x).")
    value = parse_finite_float(query.get("value"), "Query value")

    items = inputs.get("items")
    if not isinstance(items, list) or not items:
        raise ValueError("Missing 'items' (datasets to query).")
    if len(items) > MAX_GRAPH_ITEMS:
        raise ValueError(f"At most {MAX_GRAPH_ITEMS} datasets can be queried at once.")
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("Each query item must be an object.")

    default_mode = inputs.get("mode", "linear")
    results = [query_one_item(item, query_type, value, default_mode) for item in items]
    return {"ok": True, "results": results}


# =============================================================================
# /api/graph_reference: compare batches with a reference batch
# =============================================================================

# ===== COMPARISON WITH A REFERENCE BATCH =====
# Reads one dataset; a faulty one does not stop the others.
def read_reference_item(item: dict) -> dict:
    """
    Reads one dataset of a reference comparison. A broken dataset does not stop
    the others: it comes back as {"key", "error": text}; a good one has "error": None.
    """
    try:
        dataset = read_graph_item(item)
        if len(dataset["x"]) != len(dataset["q3"]) or len(dataset["x"]) < 3:
            raise ValueError("x and q3 must have equal length (at least pan, one sieve and x_max).")
    except ValueError as error:
        return {"key": item_key(item), "error": str(error)}
    dataset["error"] = None
    return dataset


# OUTPUT: only real sieve sizes, i.e. without the pan (0 µm) and without the assumed x_max.
def measured_apertures(grid_x: list[float]) -> set[float]:
    """The sieve sizes of a grid: everything except the pan (0 µm) and the assumed x_max."""
    return {size for size in grid_x[:-1] if size > PAN_MESH_UM}


# OUTPUT: D10, D50 and D90 of one dataset.
def quantile_sizes(dataset: dict) -> dict[str, float]:
    """D10, D50 and D90 [µm] of one dataset, interpolated in its own mode."""
    sizes = {}
    for q_target, name in GRAPH_QUANTILES:
        sizes[name], _fell_back, _index = interpolate_quantile(q_target, dataset["q3"], dataset["x"], dataset["mode"])
    return sizes


# FORMULA: difference = D(batch) - D(reference);  in % = difference / D(reference) · 100.
# MEANING: Shows whether a batch is coarser (+) or finer (-) than the reference.
def quantile_differences(sizes: dict[str, float], reference_sizes: dict[str, float]) -> list[dict]:
    """D10, D50 and D90 of a batch next to the reference: difference in µm and in % of the reference."""
    differences = []
    for _q_target, name in GRAPH_QUANTILES:
        delta = sizes[name] - reference_sizes[name]
        relative = None
        if reference_sizes[name] > 0.0:
            relative = delta / reference_sizes[name] * 100.0
        differences.append({
            "name": name, "value": sizes[name], "ref_value": reference_sizes[name], "delta_um": delta,
            "delta_rel_pct": relative,
        })
    return differences


# FORMULA: ΔQ3(x) = Q3(batch) - Q3(reference), in percentage points.
# MEANING: Positive means that the batch holds more material finer than x than the reference.
def q3_difference_curve(dataset: dict, reference: dict) -> tuple[list[dict], dict | None]:
    """
    Difference Q3(batch) - Q3(reference) in percentage points at every sieve size of the
    two batches, up to the smaller x_max (nothing is extrapolated).

    Returns (points, largest): `largest` is the point with the largest difference among the
    sizes that both batches really measured, or None when there is no such point.
    A positive difference means more mass below that size: the batch is finer there.
    """
    batch_sizes = measured_apertures(dataset["x"])
    reference_sizes = measured_apertures(reference["x"])
    upper = min(dataset["x"][-1], reference["x"][-1])
    sizes = {size for size in batch_sizes | reference_sizes if size <= upper}
    sizes.add(upper)

    points = []
    largest = None
    for size in sorted(sizes):
        q3_batch, batch_fell_back, _ = interpolate_cumulative_at_size(
            size, dataset["q3"], dataset["x"], dataset["mode"]
        )
        q3_reference, reference_fell_back, _ = interpolate_cumulative_at_size(
            size, reference["q3"], reference["x"], reference["mode"]
        )
        if size in batch_sizes and size in reference_sizes:
            basis = "both"
        elif size in batch_sizes:
            basis = "batch"
        elif size in reference_sizes:
            basis = "reference"
        else:
            basis = "assumed"
        # Above the coarsest sieve of a batch its Q3 is not measured: it follows the assumed line to x_max
        assumed = size > dataset["x"][-2] or size > reference["x"][-2]
        difference = q3_batch - q3_reference
        points.append({
            "x": size, "dq3": difference, "q3": q3_batch, "q3_ref": q3_reference,
            "basis": basis, "assumed": assumed, "fallback": batch_fell_back or reference_fell_back,
        })
        if not assumed and (largest is None or abs(difference) > abs(largest["dq3"])):
            largest = {"x": size, "dq3": difference}
    return points, largest


# OUTPUT: the complete comparison result of one batch.
def compare_with_reference(dataset: dict, reference: dict, reference_sizes: dict[str, float]) -> dict:
    """The comparison result of one batch; the reference itself gets differences of zero and no curve."""
    key = dataset["key"]
    if dataset["error"]:
        return {"key": key, "ok": False, "error": dataset["error"]}

    is_reference = key == reference["key"]
    try:
        if is_reference:
            sizes, curve, largest = reference_sizes, [], None
        else:
            sizes = quantile_sizes(dataset)
            curve, largest = q3_difference_curve(dataset, reference)
    except ValueError as error:
        return {"key": key, "ok": False, "error": str(error)}

    span = sizes["D90"] - sizes["D10"]          # Source: USP <429> / ISO 9276-1 (span = D90 − D10)
    reference_span = reference_sizes["D90"] - reference_sizes["D10"]
    return {
        "key": key, "ok": True, "is_reference": is_reference, "mode": dataset["mode"],
        "quantiles": quantile_differences(sizes, reference_sizes),
        "span_um": span, "delta_span_um": span - reference_span,
        "diff": curve, "max_abs": largest,
    }


# INPUT: name of the reference and all curves. OUTPUT: differences per batch.
# IN THE APP: card "Reference batch" with table and difference graph in tab 2.
def run_graph_reference(inputs: dict) -> dict:
    """
    Calculation behind /api/graph_reference (reference batch in the comparison).

    Input: {"reference": key, "items": [{"key", "x": [...], "q3": [...], "mode": "linear" or "log"}, ...]}

    For every batch the answer holds, compared with the reference batch:
        - D10, D50, D90 with their difference in µm and in % of the reference, and the
          difference of the span (a positive D50 difference means the batch is coarser)
        - the Q3 difference curve (see q3_difference_curve)
    A broken dataset gets its own error message and does not hide the others.
    """
    reference_key = str(inputs.get("reference", "")).strip()[:200]
    if not reference_key:
        raise ValueError("Missing 'reference' (key of the reference batch).")
    items = inputs.get("items")
    if not isinstance(items, list) or len(items) < 2:
        raise ValueError("A reference comparison needs at least two batches.")
    if len(items) > MAX_GRAPH_ITEMS:
        raise ValueError(f"At most {MAX_GRAPH_ITEMS} datasets can be compared at once.")
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("Each item must be an object.")

    datasets = [read_reference_item(item) for item in items]
    reference = None
    for dataset in datasets:
        if dataset["key"] == reference_key:
            reference = dataset
            break
    if reference is None:
        raise ValueError(f"Reference batch {reference_key!r} is not among the datasets.")
    if reference["error"]:
        raise ValueError(f"Reference batch {reference_key!r}: {reference['error']}")
    try:
        reference_sizes = quantile_sizes(reference)
    except ValueError as error:
        raise ValueError(f"Reference batch {reference_key!r}: {error}") from error

    results = [compare_with_reference(dataset, reference, reference_sizes) for dataset in datasets]
    return {"ok": True, "reference": reference_key, "results": results}
