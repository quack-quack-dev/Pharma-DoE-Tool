"""Data for the interactive graphs: plotting data, Q3 queries and the reference-batch comparison."""

from __future__ import annotations

import hashlib
import json

import pandas as pd

from .numeric import (
    _coerce_numeric_sequence,
    _require_finite_float,
    _to_finite_float_list,
    parse_finite_float,
)
from .sieve import (
    MAX_BATCH_FILES,
    PAN_MESH_UM,
    _bracket_index_for_quantile,
    interpolate_cumulative_at_size,
    interpolate_quantile,
)


GRAPH_SCHEMA_VERSION = 1


# Matplotlib marker code -> Plotly.js marker symbol (same visual encoding as COMPARE_MARKERS)
PLOTLY_MARKER_SYMBOLS: dict[str, str] = {
    "o": "circle", "s": "square", "^": "triangle-up", "D": "diamond", "v": "triangle-down",
    "P": "cross", "X": "x", "h": "hexagon", "<": "triangle-left", ">": "triangle-right",
}


# Upper bound for grid points accepted by /api/graph_query (sieve stacks have << 100 stages)
MAX_QUERY_GRID_POINTS = 500


def _ascending_q3_grid(df_sieve: pd.DataFrame, x_max_um: float) -> tuple[list[float], list[float]]:
    """
    Rebuilds the ascending (x, Q3) grid exactly as analyze_sieve_data() builds it:
    pan (0 µm, 0 %) ... coarsest sieve ... assumed x_max (100 %). Unrounded values.
    """
    mesh = [float(v) for v in df_sieve["Mesh size [µm]"]]
    q3 = [float(v) for v in df_sieve["Q3 (undersize) [%]"]]
    return list(reversed(mesh)) + [float(x_max_um)], list(reversed(q3)) + [100.0]


def build_sieve_graph_dataset(
    df_sieve: pd.DataFrame,
    metrics: dict,
    x_max_um: float,
    *,
    key: str,
    name: str,
    color: str,
    symbol: str = "circle",
) -> dict:
    """
    Serializes one analysed sieve dataset for the interactive graphs. All numbers are the
    unrounded floats produced by analyze_sieve_data() (df_sieve keeps unrounded values);
    D10/D50/D90 are re-evaluated with the unchanged interpolate_quantile() so the graph
    shows full precision (metrics[...] keeps its existing 4-decimal rounding for tables).
    """
    mode = str(metrics["interpolation_mode"])
    x_max_val = _require_finite_float(x_max_um, "x_max_um")
    x_asc, q3_asc = _ascending_q3_grid(df_sieve, x_max_val)
    labels_desc = [str(v) for v in df_sieve["Sieve"]]
    labels_asc = list(reversed(labels_desc))

    points: list[dict] = []
    last = len(x_asc) - 1
    for i, (x_val, q_val) in enumerate(zip(x_asc, q3_asc)):
        if i == last:
            kind, label = "upper", "Assumed upper boundary x_max (not a measured aperture)"
        elif i == 0 and x_val == PAN_MESH_UM:
            kind, label = "pan", "Collecting pan (0 µm): Q3 = 0 % by definition"
        else:
            kind, label = "measured", f"{labels_asc[i]} aperture (measured)"
        points.append({"x": x_val, "q3": q_val, "kind": kind, "label": label})

    classes: list[dict] = []
    n_rows = len(df_sieve)
    for pos in range(n_rows - 1, -1, -1):  # ascending by lower aperture (pan first)
        row = df_sieve.iloc[pos]
        lower = float(row["Mesh size [µm]"])
        width = float(row["Class width dx [µm]"])
        # Source: ISO 9276-1 (upper interval boundary = lower aperture + class width) — as plot_q3_density()
        upper = lower + width
        classes.append({
            "sieve": str(row["Sieve"]),
            "label": (f"{lower:g}–{upper:g} µm" if lower > 0.0 else f"0–{upper:g} µm (pan)"),
            "lower": lower,
            "upper": upper,
            "width": width,
            "midpoint": float(row["Midpoint [µm]"]),
            "retained_g": float(row["Retained mass [g]"]),
            "dq3_pct": float(row["dQ3 [%]"]),
            "q3_density": float(row["q3 [%/µm]"]),
            "is_pan": lower == PAN_MESH_UM,
            "upper_is_xmax": pos == 0,
        })

    quantiles: list[dict] = []
    for q_pct, q_name in ((10.0, "D10"), (50.0, "D50"), (90.0, "D90")):
        value, fell_back = interpolate_quantile(q_pct, q3_asc, x_asc, mode=mode)
        idx = _bracket_index_for_quantile(q_pct, q3_asc)
        bracket = None if idx is None else {
            "i": idx, "x_l": x_asc[idx], "q_l": q3_asc[idx], "x_u": x_asc[idx + 1], "q_u": q3_asc[idx + 1],
        }
        quantiles.append({
            "name": q_name, "q": q_pct, "value": value, "fallback": bool(fell_back),
            "mode": mode, "bracket": bracket,
        })

    signature = hashlib.sha256(
        json.dumps([x_asc, q3_asc, mode, x_max_val]).encode("utf-8")
    ).hexdigest()[:16]

    return {
        "key": str(key),
        "name": str(name),
        "color": str(color),
        "symbol": str(symbol),
        "interpolation_mode": mode,
        "interpolation_note": str(metrics.get("interpolation_note") or ""),
        "x_max_um": x_max_val,
        "total_mass_g": float(sum(float(v) for v in df_sieve["Retained mass [g]"])),
        "signature": signature,
        "points": points,
        "classes": classes,
        "quantiles": quantiles,
        "grid": {"x": x_asc, "q3": q3_asc},
        "summary": {
            "D10_um": metrics["D10_um"], "D50_um": metrics["D50_um"], "D90_um": metrics["D90_um"],
            "span_um": metrics["span_um"], "relative_span": metrics["relative_span"],
        },
    }


def run_graph_query(inputs: dict) -> dict:
    """
    API adapter for `/api/graph_query` (interactive Q3 data querying & custom percentiles).
    Input: {"query": {"type": "size"|"percent", "value": number},
            "items": [{"key", "x": [...], "q3": [...], "mode": "linear"|"log"}]}
    'percent' -> particle size via the unchanged interpolate_quantile();
    'size'    -> Q3 via interpolate_cumulative_at_size() (same convention, no extrapolation).
    Errors are reported per item so one out-of-range batch does not hide the others.
    """
    query = inputs.get("query")
    if not isinstance(query, dict):
        raise ValueError("Missing 'query' object.")
    q_type = str(query.get("type", "")).strip().lower()
    if q_type not in ("size", "percent"):
        raise ValueError("Query type must be 'size' (x -> Q3) or 'percent' (Q3 -> x).")
    value = parse_finite_float(query.get("value"), "Query value")
    items = inputs.get("items")
    if not isinstance(items, list) or not items:
        raise ValueError("Missing 'items' (datasets to query).")
    if len(items) > 2 * MAX_BATCH_FILES:
        raise ValueError(f"At most {2 * MAX_BATCH_FILES} datasets can be queried at once.")

    results: list[dict] = []
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("Each query item must be an object.")
        key = str(item.get("key", ""))[:200]
        try:
            mode = str(item.get("mode", inputs.get("mode", "linear"))).strip().lower()
            x_list = _coerce_numeric_sequence(item.get("x"), "x")
            q_list = _coerce_numeric_sequence(item.get("q3"), "q3")
            if len(x_list) > MAX_QUERY_GRID_POINTS or len(q_list) > MAX_QUERY_GRID_POINTS:
                raise ValueError("Query grid is too large.")
            x_asc = _to_finite_float_list(x_list, "x")
            q_asc = _to_finite_float_list(q_list, "q3")
            if q_type == "percent":
                result, fell_back = interpolate_quantile(value, q_asc, x_asc, mode=mode)
                idx = _bracket_index_for_quantile(value, q_asc)
            else:
                result, fell_back, idx = interpolate_cumulative_at_size(value, q_asc, x_asc, mode=mode)
            if idx is None:
                raise ValueError("No bracketing interval found.")
            x_l, x_u, q_l, q_u = x_asc[idx], x_asc[idx + 1], q_asc[idx], q_asc[idx + 1]
            exact = (value in (q_l, q_u)) if q_type == "percent" else (value in (x_l, x_u))
            segment = "assumed_upper" if idx == len(x_asc) - 2 else ("pan" if x_l <= 0.0 else "measured")
            results.append({
                "key": key, "ok": True, "type": q_type, "input": value, "result": result,
                "x": result if q_type == "percent" else value,
                "q3": value if q_type == "percent" else result,
                "mode": mode, "fallback": bool(fell_back), "exact_knot": bool(exact), "segment": segment,
                "bracket": {"i": idx, "x_l": x_l, "q_l": q_l, "x_u": x_u, "q_u": q_u},
            })
        except (ValueError, TypeError, OverflowError) as exc:
            results.append({"key": key, "ok": False, "type": q_type, "input": value, "error": str(exc)})
    return {"ok": True, "results": results}


def _measured_apertures(x_asc: list[float]) -> list[float]:
    """Measured sieve apertures of an ascending (x, Q3) grid: without the pan (0 µm) and x_max."""
    return [v for v in x_asc[:-1] if v > PAN_MESH_UM]


def _parse_reference_item(item) -> dict:
    """Validates one {key, x, q3, mode} dataset of /api/graph_reference (same checks as /api/graph_query)."""
    if not isinstance(item, dict):
        raise ValueError("Each item must be an object.")
    key = str(item.get("key", ""))[:200]
    try:
        mode = str(item.get("mode", "linear")).strip().lower()
        if mode not in ("linear", "log"):
            raise ValueError(f"Interpolation mode must be 'linear' or 'log' (received {mode!r}).")
        x_list = _coerce_numeric_sequence(item.get("x"), "x")
        q_list = _coerce_numeric_sequence(item.get("q3"), "q3")
        if len(x_list) > MAX_QUERY_GRID_POINTS or len(q_list) > MAX_QUERY_GRID_POINTS:
            raise ValueError("Query grid is too large.")
        x_asc = _to_finite_float_list(x_list, "x")
        q_asc = _to_finite_float_list(q_list, "q3")
        if len(x_asc) != len(q_asc) or len(x_asc) < 3:
            raise ValueError("x and q3 must have equal length (at least pan, one sieve and x_max).")
        return {"key": key, "x": x_asc, "q3": q_asc, "mode": mode, "error": None}
    except (ValueError, TypeError, OverflowError) as exc:
        return {"key": key, "error": str(exc)}


def _reference_quantiles(ds: dict) -> dict[str, float]:
    """D10 / D50 / D90 [µm] of one dataset via the unchanged interpolate_quantile()."""
    out: dict[str, float] = {}
    for q_pct, q_name in ((10.0, "D10"), (50.0, "D50"), (90.0, "D90")):
        out[q_name], _fell_back = interpolate_quantile(q_pct, ds["q3"], ds["x"], mode=ds["mode"])
    return out


def run_graph_reference(inputs: dict) -> dict:
    """
    API adapter for `/api/graph_reference` (reference-batch comparison, Compare tab).
    Input: {"reference": key, "items": [{"key", "x": [...], "q3": [...], "mode": "linear"|"log"}]}
    (x, q3 = the ascending grids received with the graph data: pan 0 µm ... x_max).

    For every batch it returns, relative to the reference batch:
      - D10 / D50 / D90 via the unchanged interpolate_quantile() (each dataset's own mode),
        ΔDxx = Dxx(batch) − Dxx(reference) [µm] and the relative difference [% of the reference],
        plus Δspan (span = D90 − D10);
      - ΔQ3(x) = Q3_batch(x) − Q3_reference(x) [percentage points] at the union of the measured
        apertures of both batches, each Q3 from interpolate_cumulative_at_size() in that dataset's
        own mode. Only sizes inside both data ranges (≤ the smaller x_max) are used — no
        extrapolation. Points beyond a coarsest measured sieve (towards the assumed x_max) are
        flagged 'assumed'.
    Positive ΔQ3 = more mass below x = batch finer at that size; positive ΔD50 = batch coarser.
    Errors are reported per batch so one invalid dataset does not hide the others.
    """
    ref_key = str(inputs.get("reference", "")).strip()[:200]
    if not ref_key:
        raise ValueError("Missing 'reference' (key of the reference batch).")
    items = inputs.get("items")
    if not isinstance(items, list) or len(items) < 2:
        raise ValueError("A reference comparison needs at least two batches.")
    if len(items) > 2 * MAX_BATCH_FILES:
        raise ValueError(f"At most {2 * MAX_BATCH_FILES} datasets can be compared at once.")

    parsed = [_parse_reference_item(item) for item in items]
    ref = next((d for d in parsed if d["key"] == ref_key), None)
    if ref is None:
        raise ValueError(f"Reference batch {ref_key!r} is not among the datasets.")
    if ref["error"]:
        raise ValueError(f"Reference batch {ref_key!r}: {ref['error']}")
    try:
        ref_q = _reference_quantiles(ref)
    except (ValueError, TypeError, OverflowError) as exc:
        raise ValueError(f"Reference batch {ref_key!r}: {exc}") from exc
    ref_meas = set(_measured_apertures(ref["x"]))
    ref_coarsest = ref["x"][-2]

    results: list[dict] = []
    for ds in parsed:
        key = ds["key"]
        if ds["error"]:
            results.append({"key": key, "ok": False, "error": ds["error"]})
            continue
        is_ref = key == ref_key
        try:
            q_vals = ref_q if is_ref else _reference_quantiles(ds)
            quantiles: list[dict] = []
            for name in ("D10", "D50", "D90"):
                delta = q_vals[name] - ref_q[name]
                quantiles.append({
                    "name": name, "value": q_vals[name], "ref_value": ref_q[name], "delta_um": delta,
                    "delta_rel_pct": (delta / ref_q[name] * 100.0) if ref_q[name] > 0.0 else None,
                })
            span = q_vals["D90"] - q_vals["D10"]          # Source: USP <429> / ISO 9276-1 (span = D90 − D10)
            ref_span = ref_q["D90"] - ref_q["D10"]

            diff: list[dict] = []
            max_abs = None
            if not is_ref:
                meas = set(_measured_apertures(ds["x"]))
                upper = min(ds["x"][-1], ref["x"][-1])
                grid = sorted({v for v in meas | ref_meas if PAN_MESH_UM < v <= upper} | {upper})
                for x_val in grid:
                    q_b, fb_b, _ib = interpolate_cumulative_at_size(x_val, ds["q3"], ds["x"], mode=ds["mode"])
                    q_r, fb_r, _ir = interpolate_cumulative_at_size(x_val, ref["q3"], ref["x"], mode=ref["mode"])
                    in_b, in_r = x_val in meas, x_val in ref_meas
                    basis = "both" if (in_b and in_r) else ("batch" if in_b else ("reference" if in_r else "assumed"))
                    # Beyond a batch's coarsest measured sieve its Q3 comes from the assumed x_max closure
                    assumed = x_val > ds["x"][-2] or x_val > ref_coarsest
                    point = {
                        "x": x_val, "dq3": q_b - q_r, "q3": q_b, "q3_ref": q_r,
                        "basis": basis, "assumed": bool(assumed), "fallback": bool(fb_b or fb_r),
                    }
                    diff.append(point)
                    if not assumed and (max_abs is None or abs(point["dq3"]) > abs(max_abs["dq3"])):
                        max_abs = {"x": x_val, "dq3": point["dq3"]}
            results.append({
                "key": key, "ok": True, "is_reference": is_ref, "mode": ds["mode"],
                "quantiles": quantiles, "span_um": span, "delta_span_um": span - ref_span,
                "diff": diff, "max_abs": max_abs,
            })
        except (ValueError, TypeError, OverflowError) as exc:
            results.append({"key": key, "ok": False, "error": str(exc)})
    return {"ok": True, "reference": ref_key, "results": results}
