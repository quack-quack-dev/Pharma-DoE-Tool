"""One function per /api/... address of the web page."""

from __future__ import annotations

from datetime import datetime
import csv
import io
import re

import matplotlib
matplotlib.use("Agg")  # draw into image files only; must come before pyplot
import matplotlib.pyplot as plt

from .export import (
    TOOL_VERSION,
    _details_text,
    _hash_sieve_rows,
    _meta_lines,
    _safe_filename,
    _zip_b64,
    run_export_pdf,
    run_zip_bundle,
)
from .flowability import (
    COMPARE_FLOW_COLUMNS,
    FLOW_CLASS_NAMES,
    FLOW_RUN_FIELDS,
    FLOW_SCALE_EDGES,
    MAX_FLOW_BATCHES,
    MAX_FLOW_NAME_LEN,
    MAX_FLOW_RUNS,
    REQUIRED_FLOWABILITY_COLUMNS,
    _flow_fmt,
    _flow_metrics,
    _flow_metrics_unrounded,
    _graph_flow_specs,
    analyze_flowability_runs,
)
from .graph_data import (
    GRAPH_SCHEMA_VERSION,
    PLOTLY_MARKER_SYMBOLS,
    build_sieve_graph_dataset,
    run_graph_query,
    run_graph_reference,
)
from .numeric import (
    csv_delimiter,
    _csv_text,
    _format_input_float,
    _format_num,
    _opt_float,
    _read_csv_table,
    _table_from_dataframe,
    parse_finite_float,
)
from .plots import (
    COMPARE_COLORS,
    COMPARE_MARKERS,
    PLOT_COLOR,
    _chart_payload,
    _combined_density,
    _combined_q3,
    _corner_box,
    _flow_chart,
    _key_lines,
    _png_with_metadata,
    _single_with_box,
    figure_to_base64_png,
    plot_q3_cumulative,
    plot_q3_density,
)
from .sieve import (
    DEFAULT_X_MAX_UM,
    MAX_BATCH_FILES,
    MIN_SIEVE_STAGES,
    REQUIRED_SIEVE_COLUMNS,
    _check_limits,
    _collect_limit_values,
    _compute_powder_balance,
    _parse_limits,
    _rows_to_lists,
    _xmax_and_mode,
    analyze_sieve_data,
    balance_warning,
    load_sieve_csv,
    suggested_x_max,
)


# Source: HHU Düsseldorf Pharmaceutical Technology Lab Dataset — sieve_PD01.csv
SAMPLE_SIEVE_PD01_CSV = (
    "mesh_um,empty_g,full_g\n"
    "1600,390.0,391.8\n"
    "1400,365.3,368.0\n"
    "1000,357.6,375.4\n"
    "800,323.9,329.3\n"
    "630,320.4,324.5\n"
    "400,336.6,351.3\n"
    "315,285.5,286.8\n"
    "125,388.7,393.2\n"
    "0,721.1,726.9\n"
)


# Source: HHU Düsseldorf Pharmaceutical Technology Lab Dataset — sieve_reference.csv
SAMPLE_SIEVE_REFERENCE_CSV = (
    "mesh_um,empty_g,full_g\n"
    "1600,389.9,391.7\n"
    "1400,365.4,370.8\n"
    "1000,357.5,373.0\n"
    "800,323.9,330.5\n"
    "630,320.6,325.3\n"
    "400,336.3,343.4\n"
    "315,285.5,287.2\n"
    "125,388.7,392.6\n"
    "0,721.1,724.1\n"
)


# Source: HHU Düsseldorf Pharmaceutical Technology Lab Dataset — flowability_complete_dataset.csv
SAMPLE_FLOWABILITY_CSV = (
    "sample_code,group_run,mass_g,v0_ml,vt_ml,total_height_mm,h_base_mm,diameter_mm\n"
    "PD01-EFF (Effervescent),G3 (n=1),100.4,143.0,121.0,54.0,28.0,100.0\n"
    "PD01-EFF (Effervescent),G3 (n=2),102.5,142.0,116.0,55.0,28.0,100.0\n"
    "PD01-EFF (Effervescent),G4 (n=1),100.0,138.0,126.0,54.0,28.0,100.0\n"
    "PD01-EFF (Effervescent),G4 (n=2),100.0,132.0,124.0,55.0,28.0,100.0\n"
    "PD01-CON-S1 (L/S=0.1),G3 (n=1),75.6,240.0,149.0,90.0,28.0,100.0\n"
    "PD01-CON-S1 (L/S=0.1),G4 (n=1),78.0,240.0,157.0,90.0,28.0,100.0\n"
    "PD01-CON-S1 (L/S=0.1),G4 (n=2),78.0,240.0,154.0,87.0,28.0,100.0\n"
    "PD01-CON-S2 (L/S=0.3),G3 (n=1),72.9,200.0,160.0,85.0,28.0,100.0\n"
    "PD01-CON-S2 (L/S=0.3),G4 (n=1),60.0,150.0,140.0,86.0,28.0,100.0\n"
    "Product 3: High-Shear F1 (PVP K30),G3 (n=1),100.5,188.0,152.0,54.0,28.0,100.0\n"
    "Product 3: High-Shear F1 (PVP K30),G4 (n=1),100.0,176.0,148.0,54.0,28.0,100.0\n"
    "Product 3: High-Shear F1 (PVP K30),G4 (n=2),100.0,182.0,155.0,54.0,28.0,100.0\n"
    "Product 3: High-Shear F2 (PVP K90),G4 (n=1),100.0,190.0,153.0,54.0,28.0,100.0\n"
)


def _clean_details(raw) -> dict[str, str]:
    """Keeps only non-empty formulation metadata entries with bounded string lengths."""
    if not isinstance(raw, dict):
        return {}
    return {
        str(k).strip()[:60]: str(v).strip()[:200]
        for k, v in raw.items()
        if str(k).strip() and str(v).strip()
    }


def _read_first_csv_data_row(csv_text: str) -> tuple[list[str], list[str]] | None:
    """Safely extracts stripped header names and first non-empty data row from CSV text."""
    if not isinstance(csv_text, str) or not csv_text.strip():
        return None
    try:
        rows = [
            r for r in csv.reader(io.StringIO(csv_text.lstrip("\ufeff")), delimiter=csv_delimiter(csv_text))
            if r and any(c.strip() for c in r)
        ]
    except csv.Error as exc:
        raise ValueError(f"Failed to parse optional CSV columns: {exc}") from exc
    if len(rows) < 2:
        return None
    headers = [h.lstrip("\ufeff").strip() for h in rows[0]]
    return headers, rows[1]


def _optional_columns(csv_text: str) -> tuple[dict[str, str], float | None]:
    """Reads optional first-row metadata columns: initial_mass_g and formulation details."""
    parsed = _read_first_csv_data_row(csv_text)
    details: dict[str, str] = {}
    initial: float | None = None
    if parsed is None:
        return details, initial

    headers, first_row = parsed
    for head, raw_val in zip(headers, first_row):
        val = raw_val.strip()
        if not head or not val or head in REQUIRED_SIEVE_COLUMNS:
            continue
        key = head.lower()
        if key == "initial_mass_g":
            initial = parse_finite_float(val, "initial_mass_g")
        elif key in COMPARE_FLOW_COLUMNS:
            continue
        else:
            details[head[:60]] = val[:200]
    return details, initial


def _flow_columns(csv_text: str) -> dict[str, float]:
    """Reads optional flowability columns from the first data row of a sieve CSV."""
    parsed = _read_first_csv_data_row(csv_text)
    raw: dict[str, float] = {}
    if parsed is None:
        return raw

    headers, first_row = parsed
    for head, raw_val in zip(headers, first_row):
        key = head.lower()
        if key in COMPARE_FLOW_COLUMNS and raw_val.strip():
            raw[key] = parse_finite_float(raw_val, head)
    return raw


def _require_key(inputs: dict, keys: tuple[str, ...], field_label: str):
    """
    Extracts the first present key from `keys` in `inputs`, raising a clear
    ValueError if none of the keys exist.
    """
    for key in keys:
        if key in inputs:
            return inputs[key]
    raise ValueError(f"Missing required input field: {field_label}.")


def run_sieve(inputs: dict) -> dict:
    """
    API adapter for `/api/sieve`.
    Validates sieve rows, x_max_um, and interpolation mode, runs sieve analysis,
    renders Q3/q3 PNG plots as base64, and returns KPIs + summary table.
    """
    if "rows" not in inputs or not isinstance(inputs["rows"], list):
        raise ValueError("Missing or invalid 'rows': expected a list of [mesh_um, empty_g, full_g] rows.")
    if len(inputs["rows"]) < MIN_SIEVE_STAGES:
        raise ValueError(f"At least {MIN_SIEVE_STAGES} sieve rows (including pan at 0 µm) are required.")

    mesh_sizes: list[float] = []
    empty_weights: list[float] = []
    full_weights: list[float] = []

    for idx, row in enumerate(inputs["rows"]):
        if not isinstance(row, (list, tuple)) or len(row) != 3:
            raise ValueError(f"Row {idx + 1}: expected exactly 3 values [mesh_um, empty_g, full_g].")
        mesh_sizes.append(parse_finite_float(row[0], f"Row {idx + 1}, Mesh Size [µm]"))
        empty_weights.append(parse_finite_float(row[1], f"Row {idx + 1}, Empty Sieve [g]"))
        full_weights.append(parse_finite_float(row[2], f"Row {idx + 1}, Sieve + Residue [g]"))

    raw_xmax = inputs.get("x_max_um", inputs.get("x_max", DEFAULT_X_MAX_UM))
    if raw_xmax is None or (isinstance(raw_xmax, str) and not raw_xmax.strip()):
        x_max_um = DEFAULT_X_MAX_UM
    else:
        x_max_um = parse_finite_float(raw_xmax, "Upper Size Limit x_max [µm]")
    if x_max_um <= 0.0:
        raise ValueError(f"Upper Size Limit x_max must be > 0 µm (received {x_max_um}).")

    raw_mode = inputs.get("interp_mode", inputs.get("interpolation_mode", inputs.get("mode", "linear")))
    if not isinstance(raw_mode, str):
        raise ValueError("Interpolation mode must be a string ('linear' or 'log').")
    interp_mode = raw_mode.strip().lower()
    if interp_mode not in ("linear", "log"):
        raise ValueError(f"Invalid interpolation mode '{raw_mode}'. Expected 'linear' or 'log'.")

    df_sieve, metrics = analyze_sieve_data(
        mesh_sizes,
        empty_weights,
        full_weights,
        x_max_um=x_max_um,
        interpolation_mode=interp_mode,
    )

    fig_q3 = None
    fig_density = None
    try:
        fig_q3 = plot_q3_cumulative(df_sieve, metrics)
        chart_q3 = figure_to_base64_png(fig_q3)
        fig_q3 = None
        fig_density = plot_q3_density(df_sieve, metrics)
        chart_density = figure_to_base64_png(fig_density)
        fig_density = None
    finally:
        if fig_q3 is not None:
            plt.close(fig_q3)
        if fig_density is not None:
            plt.close(fig_density)

    table_header, table_rows = _table_from_dataframe(df_sieve)
    interp_note = metrics.get("interpolation_note")
    # Unrounded JSON plotting data for the interactive Plotly.js graphs (PNG charts kept as fallback)
    graph_dataset = build_sieve_graph_dataset(
        df_sieve, metrics, x_max_um, key="sample", name="Sample", color=PLOT_COLOR, symbol="circle",
    )

    return {
        "ok": True,
        "answers": {
            "d10": _format_num(metrics["D10_um"], 1),
            "d50": _format_num(metrics["D50_um"], 1),
            "d90": _format_num(metrics["D90_um"], 1),
            "span": _format_num(metrics["span_um"], 1),
            "relative_span": _format_num(metrics["relative_span"], 3),
            "mass": _format_num(metrics["total_mass_g"], 2),
        },
        "interpolation_mode": metrics["interpolation_mode"],
        "interpolation_note": "" if interp_note is None else str(interp_note),
        "charts": [chart_q3, chart_density],
        "graph": {"schema": GRAPH_SCHEMA_VERSION, "datasets": [graph_dataset]},
        "table_title": "Sieve Analysis Summary Table (Ph. Eur. 2.9.38 / ISO 9276-1)",
        "table_header": table_header,
        "table_rows": table_rows,
    }


def run_read_sieve_csv(inputs: dict) -> dict:
    """
    API adapter for `/api/read_sieve_csv`.
    Parses uploaded sieve CSV text via `load_sieve_csv` and returns table rows
    plus any optional first-row initial_mass_g and formulation metadata.
    """
    text = _require_key(inputs, ("text", "csv_text"), "text")
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Uploaded CSV text must be a non-empty string.")

    mesh, empty, full = load_sieve_csv(text)
    details, initial_mass = _optional_columns(text)
    rows = [[_format_input_float(m), _format_input_float(e), _format_input_float(f)] for m, e, f in zip(mesh, empty, full)]
    return {
        "ok": True,
        "rows": rows,
        "initial_mass": None if initial_mass is None else _format_input_float(initial_mass),
        # The page raises its "upper size limit" field to this value if the file has larger sieves
        "x_max_um": _format_input_float(suggested_x_max(mesh[0])),
        "formulation": details,
    }


def run_load_sample(inputs: dict) -> dict:
    """
    API adapter for `/api/sample`.
    Returns embedded offline sample datasets for Sieve Analysis or Flowability Calculations.
    """
    raw_sample = _require_key(inputs, ("sample", "name"), "sample")
    if not isinstance(raw_sample, str) or not raw_sample.strip():
        raise ValueError("Sample identifier must be a non-empty string.")

    key = raw_sample.strip().lower()
    if key in ("sieve_pd01", "pd01"):
        mesh, empty, full = load_sieve_csv(SAMPLE_SIEVE_PD01_CSV)
        rows = [[_format_input_float(m), _format_input_float(e), _format_input_float(f)] for m, e, f in zip(mesh, empty, full)]
        return {
            "ok": True,
            "sample": "sieve_pd01",
            "rows": rows,
            "csv_text": SAMPLE_SIEVE_PD01_CSV,
        }

    if key in ("sieve_reference", "reference"):
        mesh, empty, full = load_sieve_csv(SAMPLE_SIEVE_REFERENCE_CSV)
        rows = [[_format_input_float(m), _format_input_float(e), _format_input_float(f)] for m, e, f in zip(mesh, empty, full)]
        return {
            "ok": True,
            "sample": "sieve_reference",
            "rows": rows,
            "csv_text": SAMPLE_SIEVE_REFERENCE_CSV,
        }

    if key in ("flowability_batch", "flowability", "course_dataset"):
        return {
            "ok": True,
            "sample": "flowability_batch",
            "csv_text": SAMPLE_FLOWABILITY_CSV,
        }

    raise ValueError(
        f"Unknown sample '{raw_sample}'. Expected 'sieve_pd01', 'sieve_reference', or 'flowability_batch'."
    )


def run_flowability(inputs: dict) -> dict:
    """
    API adapter for `/api/flowability` (merged Flowability Calculations tab).
    Expects {"batches": [{"name": str, "runs": [{m, v0, vf, ht, hb, d, fm, ft}, ...]}, ...]}
    and returns per-batch results, the scale edges and CSV exports (per batch and all batches).
    """
    batches = inputs.get("batches")
    if not isinstance(batches, list) or not batches:
        raise ValueError("'batches' must be a non-empty list of batches.")
    if len(batches) > MAX_FLOW_BATCHES:
        raise ValueError(f"At most {MAX_FLOW_BATCHES} batches are supported (received {len(batches)}).")

    results = []
    summary_rows = [[
        "Batch", "n", "Carr index mean [%]", "Carr index SD [%]", "Carr index class",
        "Hausner ratio mean", "Hausner ratio SD", "Hausner ratio class",
        "Angle of repose mean [deg]", "Angle of repose SD [deg]", "Angle of repose class",
        "Bulk density mean [g/mL]", "Tapped density mean [g/mL]", "Orifice flow time mean [s/100 g]",
    ]]
    for b_idx, batch in enumerate(batches, start=1):
        if not isinstance(batch, dict):
            raise ValueError(f"Batch {b_idx} must be an object with 'name' and 'runs'.")
        name = batch.get("name", "")
        if not isinstance(name, str):
            raise ValueError(f"Batch {b_idx}: name must be text.")
        name = name.strip()[:MAX_FLOW_NAME_LEN] or f"Batch {b_idx}"
        res = analyze_flowability_runs(batch.get("runs", []))
        res["name"] = name

        runs_csv = [["Batch", "Run", "m [g]", "V0 [mL]", "Vf [mL]", "h_total [mm]", "h_base [mm]",
                     "d [mm]", "orifice m [g]", "orifice t [s]", "t100 [s/100 g]"]]
        for r_idx, run in enumerate(batch.get("runs", []), start=1):
            run = run if isinstance(run, dict) else {}
            # A missing value becomes an empty cell; the number 0 stays "0"
            cells = ["" if run.get(k) is None else str(run[k]).strip() for k, _ in FLOW_RUN_FIELDS]
            runs_csv.append([name, r_idx] + cells
                            + [_flow_fmt(res["t100_per_run"][r_idx - 1], 2)])
        for key, label in (("ci", "Carr index [%]"), ("hr", "Hausner ratio"), ("aor", "Angle of repose [deg]")):
            met = res["metrics"][key]
            if met is None:
                continue
            runs_csv.append([])
            runs_csv.append([label, "n", "mean", "SD (n >= 3)", "class (Ph. Eur. 2.9.36)"])
            runs_csv.append([label, met["n"], _flow_fmt(met["mean"], met["decimals"]),
                             _flow_fmt(met["sd"], met["decimals"]), met["rating"]])
        res["csv_runs"] = _csv_text(runs_csv)

        met = res["metrics"]

        def _col(key: str, field: str):
            m = met[key]
            if m is None:
                return ""
            return m["rating"] if field == "rating" else _flow_fmt(m[field], m["decimals"])

        summary_rows.append([
            name, res["n_valid"],
            _col("ci", "mean"), _col("ci", "sd"), _col("ci", "rating"),
            _col("hr", "mean"), _col("hr", "sd"), _col("hr", "rating"),
            _col("aor", "mean"), _col("aor", "sd"), _col("aor", "rating"),
            _flow_fmt(res["stats"]["bulk"], 4), _flow_fmt(res["stats"]["tapped"], 4),
            _flow_fmt(res["stats"]["t100"], 2),
        ])
        results.append(res)

    return {
        "ok": True,
        "class_names": list(FLOW_CLASS_NAMES),
        "scale_edges": {k: list(v) for k, v in FLOW_SCALE_EDGES.items()},
        "batches": results,
        "csv_summary": _csv_text(summary_rows),
    }


def run_flowability_import(inputs: dict) -> dict:
    """
    API adapter for `/api/flowability_import`.
    Reads a flowability CSV (REQUIRED_FLOWABILITY_COLUMNS, optional orifice_mass_g and
    orifice_time_s) and groups its rows into batches by sample_code. Values stay text;
    they are validated per run by `analyze_flowability_runs`.
    """
    text = _require_key(inputs, ("text", "csv_text"), "text")
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Flowability CSV text must be a non-empty string.")
    df = _read_csv_table(text, REQUIRED_FLOWABILITY_COLUMNS)
    batches: dict[str, list[dict]] = {}
    for line_no, (_, row) in enumerate(df.iterrows(), start=2):
        code = str(row["sample_code"]).strip()
        if not code:
            raise ValueError(f"CSV line {line_no}: 'sample_code' cannot be empty.")
        runs = batches.setdefault(code[:MAX_FLOW_NAME_LEN], [])
        runs.append({
            "m": str(row["mass_g"]).strip(),
            "v0": str(row["v0_ml"]).strip(),
            "vf": str(row["vt_ml"]).strip(),
            "ht": str(row["total_height_mm"]).strip(),
            "hb": str(row["h_base_mm"]).strip(),
            "d": str(row["diameter_mm"]).strip(),
            "fm": str(row.get("orifice_mass_g", "")).strip(),
            "ft": str(row.get("orifice_time_s", "")).strip(),
        })
        if len(batches) > MAX_FLOW_BATCHES or len(runs) > MAX_FLOW_RUNS:
            raise ValueError(
                f"CSV exceeds {MAX_FLOW_BATCHES} batches or {MAX_FLOW_RUNS} runs per batch."
            )
    return {"ok": True, "batches": [{"name": k, "runs": v} for k, v in batches.items()]}


def run_sieve_report(inputs: dict) -> dict:
    """
    API adapter for `/api/sieve_report`.
    Computes retained vs. lost powder balance (with Ph. Eur. 2.9.38 <= 5% mass-loss
    check), optional acceptance limit evaluations, metadata footer lines, and an
    offline downloadable ZIP bundle containing annotated PNG plots + metadata.txt.
    """
    mesh, empty, full = _rows_to_lists(inputs.get("rows"))
    x_max, mode = _xmax_and_mode(inputs)
    df, m = analyze_sieve_data(mesh, empty, full, x_max_um=x_max, interpolation_mode=mode)

    details = _clean_details(inputs.get("formulation"))
    bal = _compute_powder_balance(m["total_mass_g"], _opt_float(inputs.get("initial_mass"), "Initial sample mass [g]"))
    limit_rows, overall, _failed = _check_limits(_collect_limit_values(m, bal), _parse_limits(inputs.get("limits")))
    name = details.get("Formulation") or "Sieve table input"
    lines = _meta_lines(name, mesh, empty, full, m, bal, details)

    files: dict[str, bytes] = {}
    try:
        for fname, plot_func, title, loc in (
            ("cumulative_Q3.png", plot_q3_cumulative, "Cumulative undersize Q3", "lower right"),
            ("density_q3.png", plot_q3_density, "Density distribution q3", "mid right"),
        ):
            fig = plot_func(df, m)
            _corner_box(fig.axes[0], _key_lines(m, bal), loc)
            files[fname] = _png_with_metadata(fig, lines, title)
    finally:
        plt.close("all")
    files["metadata.txt"] = ("\n".join(lines) + "\n").encode("utf-8")

    return {
        "ok": True,
        "balance": {
            "retained": m["total_mass_g"],
            "initial": None if bal is None else bal["initial"],
            "lost": None if bal is None else bal["lost"],
            "recovery_pct": None if bal is None else bal["recovery_pct"],
            "loss_pct": None if bal is None else bal["loss_pct"],
            "exceeds_loss_limit": False if bal is None else bool(bal["exceeds_loss_limit"]),
            "retained_exceeds_initial": False if bal is None else bal["retained_exceeds_initial"],
        },
        "limit_header": ["Parameter", "Value", "Limit", "Status"],
        "limit_rows": limit_rows,
        "overall": overall or "",
        "meta_lines": lines,
        "zip": _zip_b64(files),
        "zip_name": f"sieve_plots_{datetime.now():%Y%m%d_%H%M}.zip",
    }


def run_compare(inputs: dict) -> dict:
    """
    API adapter for `/api/compare`.
    Compares 1 to MAX_BATCH_FILES uploaded sieve CSV files, optionally incorporating
    initial mass balance, Carr/Hausner/Angle flowability metrics, acceptance limits,
    combined + switchable histogram + individual plots with metadata footers, and
    a downloadable ZIP archive with German-Excel CSV table + metadata.txt.
    """
    files_in = inputs.get("files")
    if not isinstance(files_in, list) or len(files_in) < 1:
        raise ValueError("Add at least 1 sieve CSV file.")
    if len(files_in) > MAX_BATCH_FILES:
        raise ValueError(f"At most {MAX_BATCH_FILES} files can be compared at once.")

    x_max, mode = _xmax_and_mode(inputs)
    limits = _parse_limits(inputs.get("limits"))

    batches: list[dict] = []
    used_names: set[str] = set()
    for idx, item in enumerate(files_in, 1):
        if not isinstance(item, dict) or not isinstance(item.get("text"), str) or not item["text"].strip():
            raise ValueError(f"File {idx}: invalid or empty CSV upload.")
        file_name = re.sub(r"\.csv$", "", str(item.get("name") or ""), flags=re.I).strip() or f"batch_{idx}"
        # Every batch needs its own name: a second "a" becomes "a (2)", a third "a (3)"
        name = file_name
        copy_no = 1
        while name in used_names:
            copy_no += 1
            name = f"{file_name} ({copy_no})"
        used_names.add(name)
        try:
            mesh, empty, full = load_sieve_csv(item["text"])
            df, m = analyze_sieve_data(mesh, empty, full, x_max_um=x_max, interpolation_mode=mode)
            details, initial = _optional_columns(item["text"])
            bal = _compute_powder_balance(m["total_mass_g"], initial)
            flow_raw = _flow_columns(item["text"])
            flow = _flow_metrics(flow_raw)
            flow_graph = _flow_metrics_unrounded(flow_raw)
            graph_ds = build_sieve_graph_dataset(
                df, m, x_max, key=name, name=name,
                color=COMPARE_COLORS[(idx - 1) % len(COMPARE_COLORS)],
                symbol=PLOTLY_MARKER_SYMBOLS.get(COMPARE_MARKERS[(idx - 1) % len(COMPARE_MARKERS)], "circle"),
            )
        except (ValueError, KeyError, TypeError, OverflowError) as exc:
            raise ValueError(f"{name}: {exc}") from exc

        _lim_rows, overall, failed = _check_limits(_collect_limit_values(m, bal, flow), limits)
        batches.append({
            "color": COMPARE_COLORS[(idx - 1) % len(COMPARE_COLORS)],
            "name": name,
            "df": df,
            "m": m,
            "mesh": mesh,
            "empty": empty,
            "full": full,
            "details": details,
            "bal": bal,
            "flow": flow,
            "overall": overall,
            "failed": failed,
            "graph": graph_ds,
            "flow_graph": flow_graph,
        })

    # Comparison table: include optional columns only if at least one batch provides them
    has_details = any(b["details"] for b in batches)
    has_bal = any(b["bal"] is not None for b in batches)
    has_ch = any("carr" in b["flow"] for b in batches)
    has_aor = any("aor" in b["flow"] for b in batches)

    header = (
        ["Batch"]
        + (["Formulation details"] if has_details else [])
        + ["D10 [µm]", "D50 [µm]", "D90 [µm]", "Span [µm]", "Relative span [-]", "Retained [g]"]
        + (["Initial [g]", "Lost [g]", "Recovery [%]"] if has_bal else [])
        + (["Bulk dens. [g/mL]", "Tapped dens. [g/mL]", "Carr index [%]", "Hausner ratio [-]"] if has_ch else [])
        + (["Angle of repose [°]"] if has_aor else [])
        + (["Limits"] if limits else [])
    )

    rows: list[list[str]] = []
    for b in batches:
        m, bal, fl = b["m"], b["bal"], b["flow"]
        row = [b["name"]]
        if has_details:
            row.append(_details_text(b["details"]) or "-")
        row += [
            f"{m['D10_um']:.1f}",
            f"{m['D50_um']:.1f}",
            f"{m['D90_um']:.1f}",
            f"{m['span_um']:.1f}",
            f"{m['relative_span']:.3f}",
            f"{m['total_mass_g']:.2f}",
        ]
        if has_bal:
            if bal is None:
                row += ["N/A", "N/A", "N/A"]
            else:
                rec_str = f"{bal['recovery_pct']:.1f}"
                if bal["retained_exceeds_initial"]:
                    rec_str += " (retained > initial)"
                elif bal["exceeds_loss_limit"]:
                    rec_str += " (>5% loss)"
                row += [f"{bal['initial']:.2f}", f"{bal['lost']:.2f}", rec_str]
        if has_ch:
            if "carr" not in fl:
                row += ["N/A", "N/A", "N/A", "N/A"]
            else:
                row += [
                    f"{fl['bulk']:.3f}",
                    f"{fl['tapped']:.3f}",
                    f"{fl['carr']:.1f} ({fl['carr_rating']})",
                    f"{fl['hausner']:.3f} ({fl['hausner_rating']})",
                ]
        if has_aor:
            row.append("N/A" if "aor" not in fl else f"{fl['aor']:.1f} ({fl['aor_rating']})")
        if limits:
            row.append(
                f"Outside limits ({', '.join(b['failed'])})"
                if b["overall"] == "Outside limits"
                else (b["overall"] or "N/A")
            )
        rows.append(row)

    footer = [
        f"{TOOL_VERSION} | created {datetime.now():%Y-%m-%d %H:%M} | interpolation: {mode}"
        f" | x_max: {x_max:g} um | {len(batches)} batch(es)"
    ]
    for b in batches:
        line = (
            f"{b['name']}: D50 {b['m']['D50_um']:.1f} um, retained {b['m']['total_mass_g']:.2f} g,"
            f" hash {_hash_sieve_rows(b['mesh'], b['empty'], b['full'])}"
        )
        footer.append(line + (" | " + _details_text(b["details"]) if b["details"] else ""))

    zip_files: dict[str, bytes] = {}
    combined: list[dict] = []
    individual: list[dict] = []
    try:
        same_classes = len({tuple(b["mesh"]) for b in batches}) == 1
        all_keys = [b["name"] for b in batches]
        charts = [("Cumulative undersize Q3 - all batches", "compare_Q3.png", _combined_q3(batches), None)]
        if same_classes:
            charts.append((
                "Mass share per size class - all batches",
                "compare_distribution_grouped.png",
                _combined_density(batches, "grouped"),
                "grouped",
            ))
        charts.append((
            "Density distribution q3 - one panel per batch",
            "compare_distribution_panels.png",
            _combined_density(batches, "panels"),
            "panels",
        ))
        if any(b["flow"] for b in batches):
            charts.append(("Flowability comparison", "compare_flowability.png", _flow_chart(batches), None))

        # Interactive graph descriptors (stable ids so customization survives recalculation)
        graph_ids = {
            "compare_Q3.png": {"id": "cmp.q3", "kind": "q3", "sync": "cmp"},
            "compare_distribution_grouped.png": {"id": "cmp.dq3grouped", "kind": "dq3grouped", "sync": None},
            "compare_distribution_panels.png": {"id": "cmp.q3dmulti", "kind": "q3dmulti", "sync": "cmp"},
            "compare_flowability.png": {"id": "cmp.flow", "kind": "flow", "sync": None},
        }
        for title, fname, fig, variant in charts:
            chart, raw = _chart_payload(title, fname, fig, footer)
            chart["variant"] = variant
            chart["graph"] = dict(graph_ids[fname], keys=all_keys)
            combined.append(chart)
            zip_files[fname] = raw

        for idx, b in enumerate(batches, 1):
            lines = _meta_lines(
                b["name"], b["mesh"], b["empty"], b["full"], b["m"], b["bal"], b["details"], b["flow"]
            )
            for suffix, plot_func, title, loc in (
                ("Q3", plot_q3_cumulative, "Cumulative undersize Q3", "lower right"),
                ("q3", plot_q3_density, "Density distribution q3", "mid right"),
            ):
                fname = f"{idx:02d}_{_safe_filename(b['name'])}_{suffix}.png"
                chart, raw = _chart_payload(
                    f"{b['name']} - {title}",
                    fname,
                    _single_with_box(plot_func, b, loc),
                    lines,
                    b["name"],
                )
                chart["idx"] = len(individual)
                chart["graph"] = {
                    "id": f"cmp.ind.{b['name']}.{'q3' if suffix == 'Q3' else 'q3d'}",
                    "kind": "q3" if suffix == "Q3" else "q3d",
                    "sync": f"cmp.ind.{b['name']}",
                    "keys": [b["name"]],
                }
                individual.append(chart)
                zip_files["individual/" + fname] = raw
    finally:
        plt.close("all")

    detail: list[dict] = []
    for b in batches:
        m = b["m"]
        t_head, t_rows = _table_from_dataframe(b["df"])
        extra: list[str] = []
        if b["bal"] is not None:
            loss_warn = f" [{balance_warning(b['bal'])}]" if balance_warning(b["bal"]) else ""
            extra.append(
                f"Initial {b['bal']['initial']:.2f} g | lost {b['bal']['lost']:.2f} g | "
                f"recovery {b['bal']['recovery_pct']:.1f} %{loss_warn}"
            )
        if b["flow"].get("carr") is not None:
            extra.append(
                f"Carr {b['flow']['carr']:.1f} % ({b['flow']['carr_rating']}) | "
                f"Hausner {b['flow']['hausner']:.3f} ({b['flow']['hausner_rating']})"
            )
        if b["flow"].get("aor") is not None:
            extra.append(f"Angle of repose {b['flow']['aor']:.1f}° ({b['flow']['aor_rating']})")
        if b["details"]:
            extra.append(_details_text(b["details"]))
        detail.append({
            "name": b["name"],
            "color": b["color"],
            "extra": extra,
            "kpis": [
                ["D10 [µm]", _format_num(m["D10_um"], 1), False],
                ["D50 (Median) [µm]", _format_num(m["D50_um"], 1), True],
                ["D90 [µm]", _format_num(m["D90_um"], 1), False],
                ["Span (D90 − D10) [µm]", _format_num(m["span_um"], 1), False],
                ["Relative Span [−]", _format_num(m["relative_span"], 3), False],
                ["Total Retained Mass [g]", _format_num(m["total_mass_g"], 2), False],
            ],
            "note": str(m.get("interpolation_note") or ""),
            "table_header": t_head,
            "table_rows": t_rows,
            "charts": [c["idx"] for c in individual if c["batch"] == b["name"]],
        })

    # Source: IETF RFC 4180 + German Excel locale convention (UTF-8 BOM, semicolon delimiter, decimal comma)
    sio = io.StringIO()
    writer = csv.writer(sio, delimiter=";")
    writer.writerow(header)
    # German Excel expects a decimal comma. The number at the start of every value cell is
    # converted ("141.0" and also "16.0 (Fair)"); batch names and formulation details are text.
    text_columns = {i for i, title in enumerate(header) if title in ("Batch", "Formulation details")}
    for row in rows:
        writer.writerow([
            cell if i in text_columns else re.sub(r"^(-?\d+)\.(\d+)", r"\1,\2", cell)
            for i, cell in enumerate(row)
        ])
    zip_files["comparison_table.csv"] = ("\ufeff" + sio.getvalue()).encode("utf-8")
    zip_files["metadata.txt"] = ("\n".join(footer) + "\n").encode("utf-8")

    return {
        "ok": True,
        "table_header": header,
        "table_rows": rows,
        "combined": combined,
        "individual": individual,
        "detail": detail,
        "graph": {
            "schema": GRAPH_SCHEMA_VERSION,
            "datasets": [b["graph"] for b in batches],
            "same_classes": len({tuple(b["mesh"]) for b in batches}) == 1,
            "flow": [
                dict({"key": b["name"], "name": b["name"]}, **b["flow_graph"])
                for b in batches
            ],
            "flow_specs": _graph_flow_specs(),
        },
        "zip": _zip_b64(zip_files),
        "zip_name": f"batch_comparison_{datetime.now():%Y%m%d_%H%M}.zip",
    }


# Route dispatch table mapping all calculation, comparison, report & graph API endpoints
CALCULATIONS = {
    "/api/sieve": run_sieve,
    "/api/sieve_report": run_sieve_report,
    "/api/read_sieve_csv": run_read_sieve_csv,
    "/api/sample": run_load_sample,
    "/api/flowability": run_flowability,
    "/api/flowability_import": run_flowability_import,
    "/api/compare": run_compare,
    "/api/graph_query": run_graph_query,
    "/api/graph_reference": run_graph_reference,
    "/api/export_pdf": run_export_pdf,
    "/api/zip_bundle": run_zip_bundle,
}
