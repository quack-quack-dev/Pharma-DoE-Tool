# ===== LINK BETWEEN THE WEB PAGE AND THE CALCULATIONS =====
# WHAT: Every address /api/... has a function run_...() here. It reads the inputs, calls the
# calculation and packs the result as a dictionary (dict) for the browser.
# USED BY: server.py (through the table CALCULATIONS at the very bottom) and the tests.
# MAIN FUNCTIONS: run_sieve(), run_sieve_report(), run_flowability(), run_compare().
# API = agreed interface through which two parts of a program exchange data.
"""
One function per /api/... address of the web page.

Each `run_...` function takes the request of the page as a dict, lets the
calculation modules (sieve.py, flowability.py) do the science, lets plots.py
draw the pictures and returns the answer as a dict. The table CALCULATIONS at
the end of the file says which address belongs to which function.
"""

from __future__ import annotations

from datetime import datetime
import csv
import io
from pathlib import Path
import re
import sys

from .doe import run_doe_analyze, run_doe_design
from .export import (
    TOOL_VERSION,
    details_text,
    hash_sieve_rows,
    metadata_lines,
    run_export_pdf,
    run_zip_bundle,
    safe_filename,
    zip_base64,
)
from .flowability import (
    COMPARE_FLOW_COLUMNS,
    FLOW_CLASS_NAMES,
    FLOW_RUN_FIELDS,
    FLOW_SCALE_EDGES,
    MAX_FLOW_BATCHES,
    MAX_FLOW_NAME_LEN,
    MAX_FLOW_RUNS,
    ORIFICE_CONSTANT_MODES,
    ORIFICE_MODE_FREE,
    ORIFICE_MODES,
    REQUIRED_FLOWABILITY_COLUMNS,
    analyze_flowability_runs,
    flow_from_csv_columns,
    format_flow_value,
    rounded_flow,
    runs_with_orifice_constant,
)
from .graph_data import (
    GRAPH_SCHEMA_VERSION,
    PLOTLY_MARKER_SYMBOLS,
    build_sieve_graph_dataset,
    flow_graph_entry,
    graph_flow_specs,
    run_graph_query,
    run_graph_reference,
)
from .numeric import (
    csv_delimiter,
    format_input_number,
    format_number,
    optional_float,
    parse_finite_float,
    read_csv_table,
    table_from_dataframe,
    write_csv_text,
)
from .paths import executable_base_dir, get_resource_dir
from .plots import (
    COMPARE_COLORS,
    COMPARE_MARKERS,
    PLOT_COLOR,
    chart_payload,
    close_all_figures,
    combined_density,
    combined_q3,
    corner_box,
    figure_to_base64_png,
    flow_chart,
    key_lines,
    plot_q3_cumulative,
    plot_q3_density,
    png_with_metadata,
    single_with_box,
)
from .sieve import (
    MAX_BATCH_FILES,
    REQUIRED_SIEVE_COLUMNS,
    analyze_sieve_data,
    balance_warning,
    check_limits,
    limit_values,
    powder_balance,
    read_limits,
    read_sieve_csv,
    read_sieve_rows,
    read_x_max_and_mode,
    suggested_x_max,
)

# The two charts of a sieve analysis. Reports and comparisons go through this list.
# The two plots of one sieve analysis: (short name, plot function, title, place of the info box)
SIEVE_PLOTS = (
    ("Q3", plot_q3_cumulative, "Cumulative undersize Q3", "lower right"),
    ("q3", plot_q3_density, "Density distribution q3", "mid right"),
)


# =============================================================================
# Small readers shared by several addresses
# =============================================================================

# ===== SMALL HELPERS FOR READING THE INPUTS =====
# Gets the CSV text from the request and reports when it is missing or empty.
def required_text(inputs: dict, message: str) -> str:
    """Returns the CSV text of a request (key "text"), or raises a ValueError when it is missing or empty."""
    if "text" not in inputs:
        raise ValueError("Missing required input field: text.")
    text = inputs["text"]
    if not isinstance(text, str) or not text.strip():
        raise ValueError(message)
    return text


# Keeps only the formulation details that were filled in (Formulation, Binder ...) and cuts long texts.
def clean_details(raw) -> dict[str, str]:
    """Keeps the filled-in formulation details of a request, cut to a sensible length."""
    details = {}
    if not isinstance(raw, dict):
        return details
    for name, value in raw.items():
        name, value = str(name).strip(), str(value).strip()
        if name and value:
            details[name[:60]] = value[:200]
    return details


# Turns three lists of numbers back into rows for the input table of tab 1.
def input_rows(mesh: list[float], empty: list[float], full: list[float]) -> list[list[str]]:
    """Turns three lists of numbers into the text rows of the sieve input table of the page."""
    rows = []
    for mesh_um, empty_g, full_g in zip(mesh, empty, full):
        rows.append([format_input_number(mesh_um), format_input_number(empty_g), format_input_number(full_g)])
    return rows


# OUTPUT: True when two cells are equal, also for "50" and "50,0".
def same_cell_value(cell: str, other: str) -> bool:
    """True when two CSV cells hold the same text or the same number ("50" and "50,0")."""
    if cell == other:
        return True
    try:
        return parse_finite_float(cell, "cell") == parse_finite_float(other, "cell")
    except ValueError:
        return False


# Cuts long cell texts so that error messages stay readable.
def shortened(text: str, length: int = 40) -> str:
    """Cuts a long cell text for a message."""
    return text if len(text) <= length else text[:length] + "..."


# ===== READ THE EXTRA COLUMNS OF A SIEVE CSV =====
# WHAT: Reads optional columns (initial mass, binder, flow values) from the first data row.
# OUTPUT: (formulation details, initial mass, flow columns, warnings).
# If a later row holds a different value, a warning is given instead of ignoring it silently.
def read_first_row_extras(csv_text: str) -> tuple[dict[str, str], float | None, dict[str, str], dict[str, str]]:
    """
    Reads the optional columns of a sieve CSV file. Their values stand in the first data row.

    Returns (details, initial mass, flow cells, warnings):
        details        every extra column that is not a known one, e.g. {"Formulation": "F1"}
        initial mass   the column initial_mass_g as a number, or None
        flow cells     the flowability columns (COMPARE_FLOW_COLUMNS) as {column name: text}
        warnings       {column name: text} for every optional column with a value in a later
                       row that is not used, because it differs from the first data row
    """
    details: dict[str, str] = {}
    initial_mass = None
    flow_cells: dict[str, str] = {}
    warnings: dict[str, str] = {}

    try:
        # Same clean-up as in read_csv_table: remove Excel's invisible start mark, unify the line endings
        cleaned = csv_text.lstrip("﻿").replace("\r\n", "\n").replace("\r", "\n")
        reader = csv.reader(io.StringIO(cleaned), delimiter=csv_delimiter(cleaned))
        # (line number in the file, cells); blank lines are skipped but still counted
        numbered = [(reader.line_num, cells) for cells in reader if any(cell.strip() for cell in cells)]
    except csv.Error as exc:
        raise ValueError(f"Failed to parse optional CSV columns: {exc}") from exc
    if len(numbered) < 2:
        return details, initial_mass, flow_cells, warnings
    header, first_row, later_rows = numbered[0][1], numbered[1][1], numbered[2:]

    for index, column in enumerate(header):
        column = column.lstrip("﻿").strip()
        value = first_row[index].strip() if index < len(first_row) else ""
        if not column or column in REQUIRED_SIEVE_COLUMNS:
            continue
        # A value in a later row is not used. Say so, unless it only repeats the first data row.
        for line_number, cells in later_rows:
            later_value = cells[index].strip() if index < len(cells) else ""
            if not later_value or same_cell_value(later_value, value):
                continue
            if value:
                warnings[column] = (
                    f"Column '{column}': line {line_number} holds '{shortened(later_value)}', but the first "
                    f"data row holds '{shortened(value)}'. Optional columns are read from the first data "
                    f"row only, so '{shortened(value)}' is used."
                )
            else:
                warnings[column] = (
                    f"Column '{column}' is empty in the first data row, so its value in line {line_number} "
                    f"('{shortened(later_value)}') is not used. Optional columns are read from the first "
                    "data row only."
                )
            break
        if not value:
            continue
        if column.lower() == "initial_mass_g":
            initial_mass = parse_finite_float(value, "initial_mass_g")
        elif column.lower() in COMPARE_FLOW_COLUMNS:
            flow_cells[column] = value
        else:
            details[column[:60]] = value[:200]
    return details, initial_mass, flow_cells, warnings


# Turns the texts of the flow columns into checked numbers.
def flow_column_numbers(flow_cells: dict[str, str]) -> dict[str, float]:
    """Turns the flow cells of `read_first_row_extras` into numbers: {column name in lower case: value}."""
    numbers = {}
    for column, value in flow_cells.items():
        numbers[column.lower()] = parse_finite_float(value, column)
    return numbers


# =============================================================================
# Sieve Analysis tab
# =============================================================================

# ===== TAB 1: RUN THE SIEVE ANALYSIS (BUTTON "CALCULATE SIEVE ANALYSIS") =====
# INPUT: sieve table, x_max, type of interpolation. Calculates with analyze_sieve_data() in sieve.py.
# OUTPUT: key figures as text, two pictures, data for the interactive graphs, table.
# IN THE APP: result boxes D10/D50/D90/span, both graphs, summary table.
def run_sieve(inputs: dict) -> dict:
    """
    /api/sieve: analyses the sieve table typed into the page.
    Returns D10/D50/D90 and span as text, both plots as pictures, the data for
    the interactive graphs and the summary table.
    """
    mesh, empty, full = read_sieve_rows(inputs.get("rows"))
    x_max, mode = read_x_max_and_mode(inputs)
    table, metrics = analyze_sieve_data(mesh, empty, full, x_max_um=x_max, interpolation_mode=mode)

    try:
        # Draw the pictures. base64 = picture data packed as text, so that it fits into the JSON answer.
        # "finally" also clears the drawing areas when an error occurs on the way.
        chart_q3 = figure_to_base64_png(plot_q3_cumulative(table, metrics))
        chart_density = figure_to_base64_png(plot_q3_density(table, metrics))
    finally:
        close_all_figures()

    table_header, table_rows = table_from_dataframe(table)
    # Unrounded numbers for the interactive graphs (the pictures above stay as a fallback)
    graph_dataset = build_sieve_graph_dataset(
        table, metrics, key="sample", name="Sample", color=PLOT_COLOR, symbol="circle",
    )

    return {
        "ok": True,
        # Rounding for the display happens only here (e.g. D50 to one decimal).
        "answers": {
            "d10": format_number(metrics["D10_um"], 1),
            "d50": format_number(metrics["D50_um"], 1),
            "d90": format_number(metrics["D90_um"], 1),
            "span": format_number(metrics["span_um"], 1),
            "relative_span": format_number(metrics["relative_span"], 3),
            "mass": format_number(metrics["total_mass_g"], 2),
        },
        "interpolation_mode": metrics["interpolation_mode"],
        "interpolation_note": metrics["interpolation_note"],
        "charts": [chart_q3, chart_density],
        "graph": {"schema": GRAPH_SCHEMA_VERSION, "datasets": [graph_dataset]},
        "table_title": "Sieve Analysis Summary Table (Ph. Eur. 2.9.38 / ISO 9276-1)",
        "table_header": table_header,
        "table_rows": table_rows,
    }


# ===== TAB 1: READ AN UPLOADED SIEVE CSV =====
# INPUT: text of the file. OUTPUT: table rows, initial mass, matching x_max, formulation, warnings
# and flow columns. Nothing is evaluated yet; app.js only fills the input fields with it.
def run_read_sieve_csv(inputs: dict) -> dict:
    """
    /api/read_sieve_csv: reads an uploaded sieve CSV file.
    Returns the table rows for the page, plus the optional initial mass and
    formulation details from the first data row.
    """
    text = required_text(inputs, "Uploaded CSV text must be a non-empty string.")
    mesh, empty, full = read_sieve_csv(text)
    details, initial_mass, flow_cells, column_warnings = read_first_row_extras(text)
    return {
        "ok": True,
        # The flowability columns are not used in this tab, so nothing is said about them
        "warnings": [
            message for column, message in column_warnings.items() if column.lower() not in COMPARE_FLOW_COLUMNS
        ],
        "rows": input_rows(mesh, empty, full),
        "initial_mass": None if initial_mass is None else format_input_number(initial_mass),
        # The page raises its "upper size limit" field to this value if the file has larger sieves
        "x_max_um": format_input_number(suggested_x_max(mesh[0])),
        "formulation": details,
        # Not used in this tab; the page passes them on when the batch is added to Sieve Comparison
        "flow_columns": {column.lower(): value for column, value in flow_cells.items()},
    }


# ===== TAB 1: EXTRA REPORT (POWDER BALANCE, LIMITS, ZIP) =====
# INPUT: sieve table plus initial mass, formulation, limits.
# OUTPUT: balance, limit table, metadata and a ZIP file with pictures and metadata.txt.
# IN THE APP: cards below the results and the button for the ZIP download.
def run_sieve_report(inputs: dict) -> dict:
    """
    /api/sieve_report: the report below a sieve analysis.
    Returns the powder balance (retained against initial mass, with the
    Ph. Eur. 2.9.38 check of at most 5 % loss), the check against acceptance
    limits, the metadata lines and a ZIP file with both plots and metadata.txt.
    """
    mesh, empty, full = read_sieve_rows(inputs.get("rows"))
    x_max, mode = read_x_max_and_mode(inputs)
    table, metrics = analyze_sieve_data(mesh, empty, full, x_max_um=x_max, interpolation_mode=mode)

    details = clean_details(inputs.get("formulation"))
    initial_mass = optional_float(inputs.get("initial_mass"), "Initial sample mass [g]")
    balance = powder_balance(metrics["total_mass_g"], initial_mass)
    limit_rows, overall, _failed = check_limits(limit_values(metrics, balance), read_limits(inputs.get("limits")))
    name = details.get("Formulation") or "Sieve table input"
    lines = metadata_lines(name, mesh, empty, full, metrics, balance, details)

    files: dict[str, bytes] = {}
    file_names = {"Q3": "cumulative_Q3.png", "q3": "density_q3.png"}
    try:
        for short_name, plot_function, title, location in SIEVE_PLOTS:
            fig = plot_function(table, metrics)
            corner_box(fig.axes[0], key_lines(metrics, balance), location)
            files[file_names[short_name]] = png_with_metadata(fig, lines, title)
    finally:
        close_all_figures()
    files["metadata.txt"] = ("\n".join(lines) + "\n").encode("utf-8")

    return {
        "ok": True,
        "balance": {
            "retained": metrics["total_mass_g"],
            "initial": None if balance is None else balance["initial"],
            "lost": None if balance is None else balance["lost"],
            "recovery_pct": None if balance is None else balance["recovery_pct"],
            "loss_pct": None if balance is None else balance["loss_pct"],
            "exceeds_loss_limit": False if balance is None else balance["exceeds_loss_limit"],
            "retained_exceeds_initial": False if balance is None else balance["retained_exceeds_initial"],
        },
        "limit_header": ["Parameter", "Value", "Limit", "Status"],
        "limit_rows": limit_rows,
        "overall": overall,
        "meta_lines": lines,
        "zip": zip_base64(files),
        "zip_name": f"sieve_plots_{datetime.now():%Y%m%d_%H%M}.zip",
    }


# =============================================================================
# Sample data (the files in sample_data/)
# =============================================================================

# ===== SAMPLE DATA AND CSV TEMPLATES =====
# Left: the name sent by the buttons "Load sample 1/2/3". Right: the file in sample_data/.
# Name the page asks for -> file in the folder sample_data/
# Source: HHU Düsseldorf Pharmaceutical Technology Lab Dataset — sieve_PD01.csv, sieve_reference.csv,
#         flowability_complete_dataset.csv, flowability_reference.csv (plus synthetic dummy_batch_A.csv
#         and flowability_example.csv for Sample 3)
SAMPLE_FILES = {
    "sieve_pd01": "sieve_PD01.csv",
    "sieve_reference": "sieve_reference.csv",
    "sieve_example": "dummy_batch_A.csv",
    "flowability_batch": "flowability_complete_dataset.csv",
    "flowability_reference": "flowability_reference.csv",
    "flowability_example": "flowability_example.csv",
}
FLOWABILITY_SAMPLES = frozenset({"flowability_batch", "flowability_reference", "flowability_example"})

# Name the page asks for -> downloadable CSV template file in sample_data/
TEMPLATE_FILES = {
    "sieve": "template_sieve.csv",
    "compare": "template_sieve_comparison.csv",
    "flowability": "template_flowability.csv",
}

# In-memory copy of bundled sample and template CSV files populated at server start-up,
# so a running single-file executable keeps working even if the OS cleans its temp folder later.
_PRELOADED_SAMPLE_FILES: dict[str, str] = {}


# Reads a text file and unifies the line endings of Windows, macOS and Linux.
def _read_utf8_text(path: Path) -> str:
    """Reads a UTF-8 CSV file; stored Windows line endings become plain '\\n' line ends."""
    with open(path, encoding="utf-8", newline=None) as file:
        return file.read()


# Loads the sample files into memory at the start (important for the finished .exe).
def preload_sample_files() -> None:
    """Caches available sample and template CSV files in memory when the server starts."""
    for file_name in (*SAMPLE_FILES.values(), *TEMPLATE_FILES.values()):
        path = get_resource_dir("sample_data") / file_name
        if not path.is_file() and getattr(sys, "frozen", False):
            path = executable_base_dir() / "sample_data" / file_name
        if path.is_file():
            try:
                _PRELOADED_SAMPLE_FILES[file_name] = _read_utf8_text(path)
            except OSError:
                continue


# INPUT: file name. OUTPUT: content as text, or a clear message if the file is missing.
def read_sample_file(file_name: str) -> str:
    """Returns the text of one file in sample_data/, or raises a ValueError when the file is missing."""
    path = get_resource_dir("sample_data") / file_name
    if path.is_file():
        return _read_utf8_text(path)

    if getattr(sys, "frozen", False):
        external_path = executable_base_dir() / "sample_data" / file_name
        if external_path.is_file():
            return _read_utf8_text(external_path)
        if file_name in _PRELOADED_SAMPLE_FILES:
            return _PRELOADED_SAMPLE_FILES[file_name]

    raise ValueError(
        f"Sample file '{file_name}' is missing. Put it back into the folder 'sample_data' next to the tool."
    )


# IN THE APP: buttons "Load sample ..." in tabs 1 to 3.
def run_load_sample(inputs: dict) -> dict:
    """
    /api/sample: returns one of the sample data sets that come with the tool.
    A sieve sample is returned as table rows and as CSV text, a flowability sample as CSV text.
    """
    if "sample" not in inputs:
        raise ValueError("Missing required input field: sample.")
    requested = inputs["sample"]
    if not isinstance(requested, str) or not requested.strip():
        raise ValueError("Sample identifier must be a non-empty string.")

    sample = requested.strip().lower()
    if sample not in SAMPLE_FILES:
        valid = ", ".join(f"'{name}'" for name in SAMPLE_FILES)
        raise ValueError(
            f"Unknown sample '{requested}'. Expected one of: {valid}."
        )
    csv_text = read_sample_file(SAMPLE_FILES[sample])
    if sample in FLOWABILITY_SAMPLES:
        return {"ok": True, "sample": sample, "csv_text": csv_text}
    mesh, empty, full = read_sieve_csv(csv_text)
    return {"ok": True, "sample": sample, "rows": input_rows(mesh, empty, full), "csv_text": csv_text}


# IN THE APP: button for downloading an empty CSV template.
def run_load_template(inputs: dict) -> dict:
    """
    /api/template: returns one of the ready-to-fill CSV template files from sample_data/
    so users can download the exact column schema expected by the upload buttons.
    """
    if "template" not in inputs:
        raise ValueError("Missing required input field: template.")
    requested = inputs["template"]
    if not isinstance(requested, str) or not requested.strip():
        raise ValueError("Template identifier must be a non-empty string.")

    template = requested.strip().lower()
    if template not in TEMPLATE_FILES:
        raise ValueError(
            f"Unknown template '{requested}'. Expected 'sieve', 'compare', or 'flowability'."
        )
    file_name = TEMPLATE_FILES[template]
    return {"ok": True, "template": template, "filename": file_name, "csv_text": read_sample_file(file_name)}


# =============================================================================
# Flowability Calculations tab
# =============================================================================

# ===== TAB 3: FLOWABILITY - COLUMN NAMES FOR EXPORT AND IMPORT =====
# An exported file can be imported again; the column names are translated for this.
FLOW_RUN_CSV_HEADER = [
    "Batch", "Run", "m [g]", "V0 [mL]", "Vf [mL]", "h_total [mm]", "h_base [mm]",
    "d [mm]", "orifice m [g]", "orifice t [s]", "orifice mode", "t100 [s/100 g]",
]

# Columns of a flowability CSV file that carry the orifice test. All three are optional;
# a file without "orifice_mode" (every file written before the modes existed) is read as "free".
#   orifice_mode     "free", "mass" or "time" (ORIFICE_MODES), the same in every line of a batch
#   orifice_mass_g   mass of the run [g]; with the mode "mass" the constant, the same in every line
#   orifice_time_s   time of the run [s]; with the mode "time" the constant, the same in every line
# The batch file exported by the tab (FLOW_RUN_CSV_HEADER) can be imported again: its column
# names are translated into the names of the import file.
FLOW_EXPORT_TO_IMPORT_COLUMNS = dict(zip(FLOW_RUN_CSV_HEADER, (
    "sample_code", "group_run", "mass_g", "v0_ml", "vt_ml", "total_height_mm", "h_base_mm",
    "diameter_mm", "orifice_mass_g", "orifice_time_s", "orifice_mode",
)))

# Batch field of a request that holds the constant of each constant orifice mode
ORIFICE_CONSTANT_FIELDS = {"mass": "orifice_mass_g", "time": "orifice_time_s"}

FLOW_SUMMARY_CSV_HEADER = [
    "Batch", "n", "Carr index mean [%]", "Carr index SD [%]", "Carr index class",
    "Hausner ratio mean", "Hausner ratio SD", "Hausner ratio class",
    "Angle of repose mean [deg]", "Angle of repose SD [deg]", "Angle of repose class",
    "Bulk density mean [g/mL]", "Tapped density mean [g/mL]", "Orifice flow time mean [s/100 g]",
]

# The three results with a flow class: (key in the result, name in the CSV export)
FLOW_METRIC_LABELS = (("ci", "Carr index [%]"), ("hr", "Hausner ratio"), ("aor", "Angle of repose [deg]"))


# OUTPUT: CSV text of one batch: all single runs, then mean, SD and class.
def flow_runs_csv(name: str, runs: list, result: dict, orifice_mode: str = ORIFICE_MODE_FREE, orifice_constant=None) -> str:
    """
    CSV export of one batch: every run as typed, then mean, SD and class of each result.
    In a constant orifice mode the constant stands in every run that has a reading, so the
    file shows the values the result was calculated from.
    """
    runs, _error = runs_with_orifice_constant(runs, orifice_mode, orifice_constant)
    rows = [FLOW_RUN_CSV_HEADER]
    for number, run in enumerate(runs, start=1):
        # A missing value becomes an empty cell; the number 0 stays "0"
        cells = ["" if run.get(key) is None else str(run[key]).strip() for key, _label in FLOW_RUN_FIELDS]
        rows.append(
            [name, number] + cells + [orifice_mode, format_flow_value(result["t100_per_run"][number - 1], 2)]
        )
    for key, label in FLOW_METRIC_LABELS:
        metric = result["metrics"][key]
        if metric is None:
            continue
        rows.append([])
        rows.append([label, "n", "mean", "SD (n >= 3)", "class (Ph. Eur. 2.9.36)"])
        rows.append([
            label,
            metric["n"],
            format_flow_value(metric["mean"], metric["decimals"]),
            format_flow_value(metric["sd"], metric["decimals"]),
            metric["rating"],
        ])
    return write_csv_text(rows)


# OUTPUT: one line for the overview file of all batches.
def flow_summary_row(name: str, result: dict) -> list:
    """One line of the summary CSV: mean, SD and class of each result of one batch."""
    row = [name, result["n_valid"]]
    for key, _label in FLOW_METRIC_LABELS:
        metric = result["metrics"][key]
        if metric is None:
            row += ["", "", ""]
        else:
            row += [
                format_flow_value(metric["mean"], metric["decimals"]),
                format_flow_value(metric["sd"], metric["decimals"]),
                metric["rating"],
            ]
    row += [
        format_flow_value(result["stats"]["bulk"], 4),
        format_flow_value(result["stats"]["tapped"], 4),
        format_flow_value(result["stats"]["t100"], 2),
    ]
    return row


# ===== TAB 3: EVALUATE ALL BATCHES =====
# INPUT: list of batches with single runs (fields m, v0, vf, ht, hb, d, fm, ft).
# OUTPUT: results per batch, limits of the scales, finished CSV texts.
# IN THE APP: called automatically shortly after every input; there is no calculate button.
def run_flowability(inputs: dict) -> dict:
    """
    /api/flowability: evaluates the batches of the Flowability Calculations tab.
    Expects {"batches": [{"name": text, "runs": [{m, v0, vf, ht, hb, d, fm, ft}, ...]}, ...]}.
    A batch may also hold "orifice_mode" ("free" when missing, "mass" or "time") and the
    constant of that mode in "orifice_mass_g" or "orifice_time_s".
    Returns the results of every batch, the class scales and the CSV exports.
    """
    batches = inputs.get("batches")
    if not isinstance(batches, list) or not batches:
        raise ValueError("'batches' must be a non-empty list of batches.")
    if len(batches) > MAX_FLOW_BATCHES:
        raise ValueError(f"At most {MAX_FLOW_BATCHES} batches are supported (received {len(batches)}).")

    results = []
    summary_rows = [FLOW_SUMMARY_CSV_HEADER]
    for number, batch in enumerate(batches, start=1):
        if not isinstance(batch, dict):
            raise ValueError(f"Batch {number} must be an object with 'name' and 'runs'.")
        name = batch.get("name", "")
        if not isinstance(name, str):
            raise ValueError(f"Batch {number}: name must be text.")
        name = name.strip()[:MAX_FLOW_NAME_LEN] or f"Batch {number}"
        runs = batch.get("runs", [])
        orifice_mode = batch.get("orifice_mode", ORIFICE_MODE_FREE)
        if not isinstance(orifice_mode, str) or orifice_mode not in ORIFICE_MODES:
            raise ValueError(
                f"Batch {number}: the orifice mode must be 'free', 'mass' or 'time' (received {orifice_mode!r})."
            )
        orifice_constant = batch.get(ORIFICE_CONSTANT_FIELDS.get(orifice_mode, ""))

        result = analyze_flowability_runs(runs, orifice_mode, orifice_constant)
        result["name"] = name
        result["csv_runs"] = flow_runs_csv(name, runs, result, orifice_mode, orifice_constant)
        summary_rows.append(flow_summary_row(name, result))
        results.append(result)

    return {
        "ok": True,
        "class_names": list(FLOW_CLASS_NAMES),
        "scale_edges": {key: list(edges) for key, edges in FLOW_SCALE_EDGES.items()},
        "batches": results,
        "csv_summary": write_csv_text(summary_rows),
    }


# Makes a file exported by the app importable again (only the table of runs is kept).
def exported_flow_runs_as_import_text(text: str) -> str:
    """
    Makes the batch file exported by the tab ("Batch, Run, m [g], ...") readable for the import.

    Such a file holds the run table, an empty line and then the mean, SD and class of each
    result. Only the run table is kept, and its column names are translated into the names of
    the import file. Any other text is returned unchanged.
    """
    lines = text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n").lstrip("\n").split("\n")
    delimiter = csv_delimiter(lines[0])
    try:
        columns = [name.strip() for name in next(csv.reader([lines[0]], delimiter=delimiter))]
    except (csv.Error, StopIteration):
        return text
    if "Batch" not in columns or "Run" not in columns or "sample_code" in columns:
        return text
    run_lines = []
    for line in lines[1:]:
        # The run table ends at the first empty line (Excel saves it as a line of separators only)
        if not line.strip(" \t;,"):
            break
        run_lines.append(line)
    header = delimiter.join(FLOW_EXPORT_TO_IMPORT_COLUMNS.get(name, name) for name in columns)
    return "\n".join([header, *run_lines]) + "\n"


# OUTPUT: True when two cells hold the same value ("100" and "100,0").
def same_number_or_text(first: str, second: str) -> bool:
    """True when two cells hold the same value: "100" and "100,0" are the same number."""
    try:
        return parse_finite_float(first, "value") == parse_finite_float(second, "value")
    except ValueError:
        return first == second


# ===== TAB 3: READ AN UPLOADED FLOWABILITY CSV =====
# INPUT: text of the file. OUTPUT: runs, grouped into batches by sample_code.
# Contradictions within one batch are reported with the line number.
def run_flowability_import(inputs: dict) -> dict:
    """
    /api/flowability_import: reads a flowability CSV file (REQUIRED_FLOWABILITY_COLUMNS,
    optionally orifice_mode, orifice_mass_g and orifice_time_s) and groups its lines into
    batches by sample_code. The batch file exported by the tab is read as well. The values
    stay text; `analyze_flowability_runs` checks them later.

    Every batch comes back with its "orifice_mode" ("free" for a file without that column)
    and, in a constant mode, with the constant in "orifice_mass_g" or "orifice_time_s".
    """
    text = exported_flow_runs_as_import_text(
        required_text(inputs, "Flowability CSV text must be a non-empty string.")
    )
    batches: dict[str, dict] = {}
    for line_number, row in enumerate(read_csv_table(text, REQUIRED_FLOWABILITY_COLUMNS), start=2):
        code = row["sample_code"].strip()
        if not code:
            raise ValueError(f"CSV line {line_number}: 'sample_code' cannot be empty.")
        name = code[:MAX_FLOW_NAME_LEN]
        batch = batches.setdefault(name, {"name": name, "runs": [], "lines": [], "orifice_mode": ""})

        orifice_mode = row.get("orifice_mode", "").strip().lower()
        if orifice_mode:
            if orifice_mode not in ORIFICE_MODES:
                raise ValueError(
                    f"CSV line {line_number}: 'orifice_mode' must be 'free', 'mass' or 'time' "
                    f"(received '{row['orifice_mode'].strip()}')."
                )
            if batch["orifice_mode"] and orifice_mode != batch["orifice_mode"]:
                raise ValueError(
                    f"CSV line {line_number}: 'orifice_mode' is '{orifice_mode}', but an earlier line of the "
                    f"batch '{name}' holds '{batch['orifice_mode']}'. A batch has one orifice mode."
                )
            batch["orifice_mode"] = orifice_mode

        batch["lines"].append(line_number)
        batch["runs"].append({
            "m": row["mass_g"].strip(),
            "v0": row["v0_ml"].strip(),
            "vf": row["vt_ml"].strip(),
            "ht": row["total_height_mm"].strip(),
            "hb": row["h_base_mm"].strip(),
            "d": row["diameter_mm"].strip(),
            "fm": row.get("orifice_mass_g", "").strip(),
            "ft": row.get("orifice_time_s", "").strip(),
        })
        if len(batches) > MAX_FLOW_BATCHES or len(batch["runs"]) > MAX_FLOW_RUNS:
            raise ValueError(
                f"CSV exceeds {MAX_FLOW_BATCHES} batches or {MAX_FLOW_RUNS} runs per batch."
            )
    return {"ok": True, "batches": [imported_flow_batch(batch) for batch in batches.values()]}


# With a constant mass/time the constant is stored once per batch instead of in every run.
def imported_flow_batch(batch: dict) -> dict:
    """
    One batch of a flowability CSV file as the page keeps it. In a constant orifice mode the
    constant is taken out of the runs: it must be the same in every line that holds it.
    """
    orifice_mode = batch["orifice_mode"] or ORIFICE_MODE_FREE
    imported = {"name": batch["name"], "runs": batch["runs"], "orifice_mode": orifice_mode}
    if orifice_mode == ORIFICE_MODE_FREE:
        return imported

    key = ORIFICE_CONSTANT_MODES[orifice_mode]["constant_key"]
    column = ORIFICE_CONSTANT_FIELDS[orifice_mode]
    constant = ""
    for line_number, run in zip(batch["lines"], batch["runs"]):
        value, run[key] = run[key], ""
        if not value:
            continue
        if constant and not same_number_or_text(value, constant):
            raise ValueError(
                f"CSV line {line_number}: '{column}' is '{value}', but an earlier line of the batch "
                f"'{batch['name']}' holds '{constant}'. With the orifice mode '{orifice_mode}' this value "
                "is the same in every line of a batch; use the mode 'free' for a value per run."
            )
        constant = constant or value
    imported[column] = constant
    return imported


# =============================================================================
# Sieve Comparison tab
# =============================================================================

# ===== TAB 2: COMPARISON - WHICH PICTURE BELONGS TO WHICH INTERACTIVE GRAPH? =====
# Fixed identifiers (id), so that your graph settings survive a new calculation.
# Interactive graph that belongs to each combined picture (fixed ids, so that the
# settings a user made in a graph survive a new calculation)
COMBINED_GRAPHS = {
    "compare_Q3.png": {"id": "cmp.q3", "kind": "q3", "sync": "cmp"},
    "compare_distribution_grouped.png": {"id": "cmp.dq3grouped", "kind": "dq3grouped", "sync": None},
    "compare_distribution_panels.png": {"id": "cmp.q3dmulti", "kind": "q3dmulti", "sync": "cmp"},
    "compare_flowability.png": {"id": "cmp.flow", "kind": "flow", "sync": None},
}


# Every batch needs its own name: the second "a" becomes "a (2)".
def unique_batch_name(file_name: str, number: int, used_names: set[str]) -> str:
    """
    Makes the batch name from the file name (without ".csv") and remembers it.
    Every batch needs its own name: a second "a" becomes "a (2)", a third "a (3)".
    """
    base_name = re.sub(r"\.csv$", "", file_name, flags=re.I).strip() or f"batch_{number}"
    name = base_name
    copy_number = 1
    while name in used_names:
        copy_number += 1
        name = f"{base_name} ({copy_number})"
    used_names.add(name)
    return name


# ===== TAB 2: EVALUATE ONE FILE COMPLETELY =====
# INPUT: name, CSV text, x_max, mode, limits. OUTPUT: everything about this batch in one dict.
# Uses the same calculation functions as tabs 1 and 3. Error texts start with the file name.
def read_compare_batch(name: str, number: int, csv_text: str, x_max: float, mode: str, limits: dict) -> dict:
    """Analyses one uploaded sieve CSV file and returns everything known about this batch as a dict."""
    color = COMPARE_COLORS[(number - 1) % len(COMPARE_COLORS)]
    marker = COMPARE_MARKERS[(number - 1) % len(COMPARE_MARKERS)]
    try:
        mesh, empty, full = read_sieve_csv(csv_text)
        table, metrics = analyze_sieve_data(mesh, empty, full, x_max_um=x_max, interpolation_mode=mode)
        details, initial_mass, flow_cells, column_warnings = read_first_row_extras(csv_text)
        balance = powder_balance(metrics["total_mass_g"], initial_mass)
        unrounded_flow, flow_warnings = flow_from_csv_columns(flow_column_numbers(flow_cells))
        flow = rounded_flow(unrounded_flow)
        graph = build_sieve_graph_dataset(
            table, metrics, key=name, name=name, color=color, symbol=PLOTLY_MARKER_SYMBOLS.get(marker, "circle"),
        )
    except (ValueError, KeyError, TypeError, OverflowError) as exc:
        # The message names the file, so the user knows which of the uploads is wrong
        raise ValueError(f"{name}: {exc}") from exc

    _limit_rows, overall, failed = check_limits(limit_values(metrics, balance, flow), limits)
    return {
        "color": color,
        "name": name,
        "table": table,
        "metrics": metrics,
        "mesh": mesh,
        "empty": empty,
        "full": full,
        "details": details,
        "balance": balance,
        "flow": flow,
        "overall": overall,
        "failed": failed,
        "graph": graph,
        "flow_graph": flow_graph_entry(name, unrounded_flow),
        # Every warning names the batch, so the user knows which of the uploads it is about
        "warnings": [f"{name}: {message}" for message in [*column_warnings.values(), *flow_warnings]],
    }


# Goes through all files and evaluates them one after another.
def read_compare_batches(files: list, x_max: float, mode: str, limits: dict) -> list[dict]:
    """Analyses the uploaded files [{"name": ..., "text": ...}, ...] and gives every batch its own name."""
    batches = []
    used_names: set[str] = set()
    for number, item in enumerate(files, start=1):
        if not isinstance(item, dict) or not isinstance(item.get("text"), str) or not item["text"].strip():
            raise ValueError(f"File {number}: invalid or empty CSV upload.")
        name = unique_batch_name(str(item.get("name") or ""), number, used_names)
        batches.append(read_compare_batch(name, number, item["text"], x_max, mode, limits))
    return batches


# ===== TAB 2: BUILD THE COMPARISON TABLE =====
# OUTPUT: column headings; extra columns appear only when they are needed.
def compare_table_header(shown: dict) -> list[str]:
    """Column titles of the comparison table. `shown` says which optional column groups appear."""
    header = ["Batch"]
    if shown["details"]:
        header.append("Formulation details")
    header += ["D10 [µm]", "D50 [µm]", "D90 [µm]", "Span [µm]", "Relative span [-]", "Retained [g]"]
    if shown["balance"]:
        header += ["Initial [g]", "Lost [g]", "Recovery [%]"]
    if shown["carr"]:
        header += ["Bulk dens. [g/mL]", "Tapped dens. [g/mL]", "Carr index [%]", "Hausner ratio [-]"]
    if shown["aor"]:
        header.append("Angle of repose [°]")
    if shown["limits"]:
        header.append("Limits")
    return header


# OUTPUT: one table row per batch; missing values appear as "N/A".
def compare_table_row(batch: dict, shown: dict) -> list[str]:
    """One line of the comparison table; a value the batch does not have is written as "N/A"."""
    metrics, balance, flow = batch["metrics"], batch["balance"], batch["flow"]
    row = [batch["name"]]
    if shown["details"]:
        row.append(details_text(batch["details"]) or "-")
    row += [
        f"{metrics['D10_um']:.1f}",
        f"{metrics['D50_um']:.1f}",
        f"{metrics['D90_um']:.1f}",
        f"{metrics['span_um']:.1f}",
        f"{metrics['relative_span']:.3f}",
        f"{metrics['total_mass_g']:.2f}",
    ]
    if shown["balance"]:
        if balance is None:
            row += ["N/A", "N/A", "N/A"]
        else:
            recovery = f"{balance['recovery_pct']:.1f}"
            if balance["retained_exceeds_initial"]:
                recovery += " (retained > initial)"
            elif balance["exceeds_loss_limit"]:
                recovery += " (>5% loss)"
            row += [f"{balance['initial']:.2f}", f"{balance['lost']:.2f}", recovery]
    if shown["carr"]:
        if "carr" not in flow:
            row += ["N/A", "N/A", "N/A", "N/A"]
        else:
            row += [
                f"{flow['bulk']:.3f}",
                f"{flow['tapped']:.3f}",
                f"{flow['carr']:.1f} ({flow['carr_rating']})",
                f"{flow['hausner']:.3f} ({flow['hausner_rating']})",
            ]
    if shown["aor"]:
        row.append("N/A" if "aor" not in flow else f"{flow['aor']:.1f} ({flow['aor_rating']})")
    if shown["limits"]:
        if batch["overall"] == "Outside limits":
            row.append(f"Outside limits ({', '.join(batch['failed'])})")
        else:
            row.append(batch["overall"] or "N/A")
    return row


# Combines headings and rows. IN THE APP: "Batch comparison table".
def compare_table(batches: list[dict], limits: dict) -> tuple[list[str], list[list[str]]]:
    """
    Builds the comparison table: (column titles, one row per batch).
    An optional column group is shown only if at least one batch has values for it.
    """
    shown = {
        "details": any(batch["details"] for batch in batches),
        "balance": any(batch["balance"] is not None for batch in batches),
        "carr": any("carr" in batch["flow"] for batch in batches),
        "aor": any("aor" in batch["flow"] for batch in batches),
        "limits": bool(limits),
    }
    return compare_table_header(shown), [compare_table_row(batch, shown) for batch in batches]


# OUTPUT: lines for metadata.txt: version, date, settings, D50 and data hash per batch.
def compare_metadata(batches: list[dict], x_max: float, mode: str) -> list[str]:
    """Metadata lines of a comparison: tool version, settings, then one line per batch with its data hash."""
    lines = [
        f"{TOOL_VERSION} | created {datetime.now():%Y-%m-%d %H:%M} | interpolation: {mode}"
        f" | x_max: {x_max:g} um | {len(batches)} batch(es)"
    ]
    for batch in batches:
        line = (
            f"{batch['name']}: D50 {batch['metrics']['D50_um']:.1f} um,"
            f" retained {batch['metrics']['total_mass_g']:.2f} g,"
            f" hash {hash_sieve_rows(batch['mesh'], batch['empty'], batch['full'])}"
        )
        if batch["details"]:
            line += " | " + details_text(batch["details"])
        lines.append(line)
    return lines


# OUTPUT: True when all batches were measured with the same sieves.
# Only then does the grouped bar chart make sense.
def same_size_classes(batches: list[dict]) -> bool:
    """True when all batches were sieved with the same sieve stack."""
    return len({tuple(batch["mesh"]) for batch in batches}) == 1


# ===== TAB 2: DRAW THE CHARTS =====
# Charts that show all batches together; the pictures are also added to the ZIP file.
def combined_charts(batches: list[dict], metadata: list[str], zip_files: dict[str, bytes]) -> list[dict]:
    """
    Draws the plots that show all batches together and adds their PNG files to `zip_files`.
    Returns one dict per plot for the page.
    """
    # (title, file name, figure, variant of the distribution plot)
    plots = [("Cumulative undersize Q3 - all batches", "compare_Q3.png", combined_q3(batches), None)]
    if same_size_classes(batches):
        plots.append((
            "Mass share per size class - all batches",
            "compare_distribution_grouped.png",
            combined_density(batches, "grouped"),
            "grouped",
        ))
    plots.append((
        "Density distribution q3 - one panel per batch",
        "compare_distribution_panels.png",
        combined_density(batches, "panels"),
        "panels",
    ))
    if any(batch["flow"] for batch in batches):
        plots.append(("Flowability comparison", "compare_flowability.png", flow_chart(batches), None))

    all_names = [batch["name"] for batch in batches]
    charts = []
    for title, file_name, fig, variant in plots:
        chart, png = chart_payload(title, file_name, fig, metadata)
        chart["variant"] = variant
        chart["graph"] = dict(COMBINED_GRAPHS[file_name], keys=all_names)
        charts.append(chart)
        zip_files[file_name] = png
    return charts


# Two single charts per batch (view "Individual").
def individual_charts(batches: list[dict], zip_files: dict[str, bytes]) -> list[dict]:
    """
    Draws the two plots of every single batch and adds their PNG files to `zip_files`
    (folder individual/). Returns one dict per plot for the page.
    """
    charts = []
    for number, batch in enumerate(batches, start=1):
        name = batch["name"]
        lines = metadata_lines(
            name, batch["mesh"], batch["empty"], batch["full"],
            batch["metrics"], batch["balance"], batch["details"], batch["flow"],
        )
        for short_name, plot_function, title, location in SIEVE_PLOTS:
            kind = "q3" if short_name == "Q3" else "q3d"
            file_name = f"{number:02d}_{safe_filename(name)}_{short_name}.png"
            fig = single_with_box(plot_function, batch, location)
            chart, png = chart_payload(f"{name} - {title}", file_name, fig, lines, name)
            chart["idx"] = len(charts)
            chart["graph"] = {
                "id": f"cmp.ind.{name}.{kind}",
                "kind": kind,
                "sync": f"cmp.ind.{name}",
                "keys": [name],
            }
            charts.append(chart)
            zip_files["individual/" + file_name] = png
    return charts


# OUTPUT: content of the block of one batch in the view "Individual".
def detail_card(batch: dict, individual: list[dict]) -> dict:
    """The detail card of one batch on the page: key values, extra lines, sieve table and its plots."""
    metrics, balance, flow = batch["metrics"], batch["balance"], batch["flow"]
    extra = []
    if balance is not None:
        warning = balance_warning(balance)
        extra.append(
            f"Initial {balance['initial']:.2f} g | lost {balance['lost']:.2f} g | "
            f"recovery {balance['recovery_pct']:.1f} %" + (f" [{warning}]" if warning else "")
        )
    if "carr" in flow:
        extra.append(
            f"Carr {flow['carr']:.1f} % ({flow['carr_rating']}) | "
            f"Hausner {flow['hausner']:.3f} ({flow['hausner_rating']})"
        )
    if "aor" in flow:
        extra.append(f"Angle of repose {flow['aor']:.1f}° ({flow['aor_rating']})")
    if batch["details"]:
        extra.append(details_text(batch["details"]))

    table_header, table_rows = table_from_dataframe(batch["table"])
    return {
        "name": batch["name"],
        "color": batch["color"],
        "extra": extra,
        "kpis": [
            ["D10 [µm]", format_number(metrics["D10_um"], 1), False],
            ["D50 (Median) [µm]", format_number(metrics["D50_um"], 1), True],
            ["D90 [µm]", format_number(metrics["D90_um"], 1), False],
            ["Span (D90 − D10) [µm]", format_number(metrics["span_um"], 1), False],
            ["Relative Span [−]", format_number(metrics["relative_span"], 3), False],
            ["Total Retained Mass [g]", format_number(metrics["total_mass_g"], 2), False],
        ],
        "note": metrics["interpolation_note"],
        "table_header": table_header,
        "table_rows": table_rows,
        "charts": [chart["idx"] for chart in individual if chart["batch"] == batch["name"]],
    }


# ===== CSV FOR GERMAN EXCEL =====
# Semicolon as separator, decimal comma and an invisible start mark (BOM) for special characters.
def german_excel_csv(header: list[str], rows: list[list[str]]) -> bytes:
    """
    Writes the comparison table as a CSV file that German Excel opens correctly:
    semicolons between columns, decimal commas and a UTF-8 mark at the start of the file.
    """
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=";")
    writer.writerow(header)
    # The number at the start of every value cell gets a decimal comma ("141.0" and also
    # "16.0 (Fair)"); batch names and formulation details are text and stay as they are.
    text_columns = [title in ("Batch", "Formulation details") for title in header]
    for row in rows:
        cells = []
        for cell, is_text in zip(row, text_columns):
            cells.append(cell if is_text else re.sub(r"^(-?\d+)\.(\d+)", r"\1,\2", cell))
        writer.writerow(cells)
    return ("﻿" + buffer.getvalue()).encode("utf-8")


# ===== TAB 2: RUN THE WHOLE COMPARISON =====
# INPUT: 1 to 10 CSV files, x_max, mode, limits.
# FLOW: evaluate the files -> table -> charts -> ZIP -> answer.
# IN THE APP: the complete result area of "Sieve comparison".
def run_compare(inputs: dict) -> dict:
    """
    /api/compare: compares 1 to MAX_BATCH_FILES uploaded sieve CSV files.
    Returns the comparison table, the combined and the individual plots, a detail
    card per batch, the data for the interactive graphs and a ZIP file with all
    plots, the table as CSV (for German Excel) and metadata.txt.

    A batch with an impossible flowability value (V_f > V_0, ...) does not stop the
    comparison: it is left out of the affected result and named in "warnings".
    """
    files = inputs.get("files")
    if not isinstance(files, list) or len(files) < 1:
        raise ValueError("Add at least 1 sieve CSV file.")
    if len(files) > MAX_BATCH_FILES:
        raise ValueError(f"At most {MAX_BATCH_FILES} files can be compared at once.")

    x_max, mode = read_x_max_and_mode(inputs)
    limits = read_limits(inputs.get("limits"))
    batches = read_compare_batches(files, x_max, mode, limits)

    header, rows = compare_table(batches, limits)
    metadata = compare_metadata(batches, x_max, mode)

    zip_files: dict[str, bytes] = {}
    try:
        combined = combined_charts(batches, metadata, zip_files)
        individual = individual_charts(batches, zip_files)
    finally:
        close_all_figures()
    zip_files["comparison_table.csv"] = german_excel_csv(header, rows)
    # The warnings are also written into metadata.txt, so the ZIP file explains every "N/A" of its table
    warnings = [warning for batch in batches for warning in batch["warnings"]]
    metadata_file = metadata + [f"Warning: {warning}" for warning in warnings]
    zip_files["metadata.txt"] = ("\n".join(metadata_file) + "\n").encode("utf-8")

    return {
        "ok": True,
        "table_header": header,
        "table_rows": rows,
        "combined": combined,
        "individual": individual,
        "detail": [detail_card(batch, individual) for batch in batches],
        # Values that were not used and batches left out of a result
        "warnings": warnings,
        "graph": {
            "schema": GRAPH_SCHEMA_VERSION,
            "datasets": [batch["graph"] for batch in batches],
            "same_classes": same_size_classes(batches),
            "flow": [batch["flow_graph"] for batch in batches],
            "flow_specs": graph_flow_specs(),
        },
        "zip": zip_base64(zip_files),
        "zip_name": f"batch_comparison_{datetime.now():%Y%m%d_%H%M}.zip",
    }


# =============================================================================
# Which address runs which function
# =============================================================================

# ===== DISTRIBUTOR: WHICH ADDRESS STARTS WHICH FUNCTION? =====
# The most important place for finding a function of the app in the code.
# server.py looks it up here: left the address from the browser, right the Python function.
CALCULATIONS = {
    "/api/sieve": run_sieve,
    "/api/sieve_report": run_sieve_report,
    "/api/read_sieve_csv": run_read_sieve_csv,
    "/api/sample": run_load_sample,
    "/api/template": run_load_template,
    "/api/flowability": run_flowability,
    "/api/flowability_import": run_flowability_import,
    "/api/compare": run_compare,
    "/api/graph_query": run_graph_query,
    "/api/graph_reference": run_graph_reference,
    "/api/export_pdf": run_export_pdf,
    "/api/zip_bundle": run_zip_bundle,
    "/api/doe_design": run_doe_design,
    "/api/doe_analyze": run_doe_analyze,
}
