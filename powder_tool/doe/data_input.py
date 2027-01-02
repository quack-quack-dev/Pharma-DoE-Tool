# ===== DOE: READ THE MEASURED RESULTS (STEP 3) =====
# WHAT: Accepts results in three ways and assigns every measurement to the right run of the plan.
# Ways: finished numbers (values), sieve weights in one table, one sieve CSV per run.
# USED BY: doe/api.py. USES: the sieve analysis in sieve.py and the formulas in flowability.py.
# MAIN FUNCTIONS: _doe_match_files(), _doe_match_sieve_table(), _doe_parse_values().
"""Reads the measured results of a DoE: values, sieve table or one CSV file per run."""

from __future__ import annotations

import csv
import io

from ..export import (
    hash_sieve_rows,
)
from ..flowability import (
    COMPARE_ANGLE_COLUMNS,
    COMPARE_DENSITY_COLUMNS,
    COMPARE_FLOW_COLUMNS,
    angle_of_repose,
    carr_hausner,
)
from ..numeric import (
    csv_delimiter,
    parse_finite_float,
)
from ..sieve import (
    analyze_sieve_data,
    read_sieve_csv,
)
from .core import (
    MAX_DOE_RUNS,
    doe_code_value,
    doe_real_value,
)
from .helpers import (
    DOE_MATCH_TOL,
)


# -----------------------------------------------------------------------------
# Analysis inputs: (a) sieve CSV files with factor_ columns, (b) response values
# -----------------------------------------------------------------------------

# OUTPUT: column names and first data row of a CSV file.
def _read_first_csv_data_row(csv_text: str) -> tuple[list[str], list[str]] | None:
    """Column names and first non-empty data row of a CSV text (comma or semicolon), or None without data."""
    if not isinstance(csv_text, str) or not csv_text.strip():
        return None
    cleaned = csv_text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    try:
        rows = [r for r in csv.reader(io.StringIO(cleaned), delimiter=csv_delimiter(cleaned)) if any(c.strip() for c in r)]
    except csv.Error as exc:
        raise ValueError(f"Failed to parse optional CSV columns: {exc}") from exc
    if len(rows) < 2:
        return None
    return [h.lstrip("\ufeff").strip() for h in rows[0]], rows[1]


# OUTPUT: Carr index, Hausner ratio and angle of repose, if the columns for them are present.
def _flow_responses(csv_text: str) -> dict[str, float]:
    """
    Carr index, Hausner ratio and angle of repose of one run from the optional columns of its CSV.
    A test is evaluated only when all its columns are filled. An impossible value (V_f > V_0, ...)
    raises a ValueError; it is never corrected or left out silently (AGENTS.md rules 3 and 8).
    """
    headers, first_row = _read_first_csv_data_row(csv_text) or ([], [])
    cells = {head.lower(): parse_finite_float(value, head) for head, value in zip(headers, first_row)
             if head.lower() in COMPARE_FLOW_COLUMNS and value.strip()}
    out: dict[str, float] = {}
    if all(name in cells for name in COMPARE_DENSITY_COLUMNS):
        density = carr_hausner(*(cells[name] for name in COMPARE_DENSITY_COLUMNS))
        out.update(carr=round(density["carr"], 4), hausner=round(density["hausner"], 4))
    if all(name in cells for name in COMPARE_ANGLE_COLUMNS):
        angle, _cone_height = angle_of_repose(*(cells[name] for name in COMPARE_ANGLE_COLUMNS), cells.get("aor_base_height_mm", 0.0))
        out["aor"] = round(angle, 4)
    return out


# Reads the columns "factor_..." from the CSV; they tell the tool which run the file belongs to.
def _doe_factor_columns(csv_text: str) -> dict[str, str]:
    """
    Reads 'factor_<name>' columns of the first data row of a CSV (same first-row convention as
    read_first_row_extras() in api.py). Returns {lower-case factor name: raw text}; numeric parsing happens
    when the value is coded (parse_finite_float), otherwise the text is a categorical level.
    """
    parsed = _read_first_csv_data_row(csv_text)
    out: dict[str, str] = {}
    if parsed is None:
        return out
    headers, first_row = parsed
    for head, raw in zip(headers, first_row):
        if head.lower().startswith("factor_") and raw.strip():
            out[head[len("factor_"):].strip().lower()] = raw.strip()
    return out


# ===== LINK TO THE SIEVE ANALYSIS =====
# Calculates with the same function as tab 1. OUTPUT: D10, D50, D90, span and flow values.
def _doe_responses_from_sieve(text: str, x_max: float, mode: str) -> dict[str, float]:
    """All DoE responses one sieve CSV provides (sieve quantiles + optional flowability)."""
    mesh, empty, full = read_sieve_csv(text)
    _df, m = analyze_sieve_data(mesh, empty, full, x_max_um=x_max, interpolation_mode=mode)
    out = {"d10": m["D10_um"], "d50": m["D50_um"], "d90": m["D90_um"], "span": m["span_um"],
           "relative_span": m["relative_span"]}
    out.update(_flow_responses(text))
    out["_hash"] = hash_sieve_rows(mesh, empty, full)
    return out


# ===== WAY 1: ONE CSV FILE PER RUN =====
# INPUT: plan and files. OUTPUT: (assigned runs, notes).
# Duplicate, missing or unsuitable files are reported by name.
def _doe_match_files(plan: dict, files_in, x_max: float, mode: str, allow_incomplete: bool) -> tuple[list[dict], list[str]]:
    """Assigns every uploaded sieve CSV to a planned run through its factor_ columns."""
    factors = plan["factors"]
    if not isinstance(files_in, list) or not files_in:
        raise ValueError("Upload the sieve CSV files of the runs (at least one).")
    if len(files_in) > MAX_DOE_RUNS:
        raise ValueError(f"At most {MAX_DOE_RUNS} files can be analysed at once.")
    free = {r["run_order"]: r for r in plan["runs"]}
    matched: list[dict] = []
    for idx, item in enumerate(files_in, 1):
        if not isinstance(item, dict) or not isinstance(item.get("text"), str) or not item["text"].strip():
            raise ValueError(f"File {idx}: invalid or empty CSV upload.")
        name = str(item.get("name") or f"file_{idx}")
        cols = _doe_factor_columns(item["text"])
        missing = [f["column"] for f in factors if f["name"].lower() not in cols]
        if missing:
            found = ", ".join("factor_" + k for k in cols) or "none"
            raise ValueError(f"{name}: missing factor column(s) {', '.join(missing)} (first data row). "
                             f"The file has: {found}. The factor names in step 1 must match the factor_ "
                             "columns of the file (upper/lower case does not matter).")
        try:
            coded = [doe_code_value(f, cols[f["name"].lower()]) for f in factors]
            resp = _doe_responses_from_sieve(item["text"], x_max, mode)
        except ValueError as exc:
            raise ValueError(f"{name}: {exc}") from exc
        setting = ", ".join(f"{f['name']} = {cols[f['name'].lower()]}" for f in factors)
        same = [r for r in plan["runs"] if all(abs(a - b) <= DOE_MATCH_TOL for a, b in zip(r["coded"], coded))]
        if not same:
            raise ValueError(f"{name}: the factor values ({setting}) do not match any run of the plan. "
                             "Check the factor_ columns and the factor levels of the plan.")
        candidates = [r for r in same if r["run_order"] in free]
        if not candidates:
            raise ValueError(f"{name}: there are more files with the setting ({setting}) than planned runs "
                             f"({len(same)}). Remove the duplicate file.")
        run = candidates[0]
        del free[run["run_order"]]
        matched.append({"file": name, "run": run, "coded": list(run["coded"]), "responses": resp})
    notes: list[str] = []
    if free:
        miss = "; ".join(
            f"run {r['run_order']} (" + ", ".join(f"{f['name']} = {v}" for f, v in zip(factors, r["real"])) + ")"
            for r in sorted(free.values(), key=lambda r: r["run_order"])
        )
        if not allow_incomplete:
            raise ValueError(f"{len(free)} planned run(s) have no file: {miss}.")
        notes.append(f"Analysis without {len(free)} planned run(s): {miss}. The plan is no longer balanced.")
    matched.sort(key=lambda m: m["run"]["std_order"])
    return matched, notes


# ===== WAY 2: SIEVE WEIGHTS OF ALL RUNS IN ONE TABLE =====
# Builds a small CSV from every row internally and then uses the same calculation as above.
def _doe_match_sieve_table(plan: dict, table, x_max: float, mode: str) -> tuple[list[dict], list[str]]:
    """
    Sieve weights of all runs from one table:
      {"mesh": [...], "empty": [...], "rows": [{"run_order": n, "full": [...], "extra": {column: value}}]}
    Every row is evaluated by the unchanged sieve analysis (same path as an uploaded sieve CSV).
    """
    if not isinstance(table, dict) or not isinstance(table.get("rows"), list) or not table["rows"]:
        raise ValueError("Sieve table: no runs were entered.")
    mesh, empty = table.get("mesh"), table.get("empty")
    if not isinstance(mesh, list) or not isinstance(empty, list) or len(mesh) != len(empty):
        raise ValueError("Sieve table: every sieve needs one empty mass.")
    free = {r["run_order"]: r for r in plan["runs"]}
    matched: list[dict] = []
    for item in table["rows"]:
        full = item.get("full") if isinstance(item, dict) else None
        run = free.pop(item.get("run_order"), None) if isinstance(item, dict) else None
        if run is None:
            raise ValueError("Sieve table: a row does not belong to a run of the plan or appears twice.")
        label = f"Run {run['run_order']}"
        if not isinstance(full, list) or len(full) != len(mesh):
            raise ValueError(f"{label}: expected {len(mesh)} sieve weights.")
        extra = item.get("extra") if isinstance(item.get("extra"), dict) else {}
        extra = {k: str(v) for k, v in extra.items() if k in COMPARE_FLOW_COLUMNS and str(v).strip()}
        sio = io.StringIO()
        writer = csv.writer(sio)
        writer.writerow(["mesh_um", "empty_g", "full_g"] + list(extra))
        for pos, (m, e, f) in enumerate(zip(mesh, empty, full)):
            writer.writerow([m, e, f] + (list(extra.values()) if pos == 0 else [""] * len(extra)))
        try:
            resp = _doe_responses_from_sieve(sio.getvalue(), x_max, mode)
        except ValueError as exc:
            raise ValueError(f"{label}: {exc}") from exc
        matched.append({"file": label, "run": run, "coded": list(run["coded"]), "responses": resp})
    notes = []
    if free:
        notes.append("Analysis without planned run(s) " + ", ".join(str(n) for n in sorted(free)) + ". The plan is no longer balanced.")
    matched.sort(key=lambda m: m["run"]["std_order"])
    return matched, notes


# ===== WAY 3: ENTER FINISHED RESULTS DIRECTLY =====
# Allows any result (e.g. friability), including literature data outside the plan.
def _doe_parse_values(plan: dict, inputs: dict) -> tuple[list[dict], list[str]]:
    """
    Direct response values (literature data, other instruments). Accepts
      'values': [{"factors": [...real settings...], "responses": {key: value}, "run_order": n (optional)}]  or
      'values_csv': CSV text with one column per factor (factor_<name> or <name>) and one per response.
    Any response name is allowed here (e.g. 'friability'); the settings need not be plan runs.
    """
    factors = plan["factors"]
    rows: list[dict] = []
    if isinstance(inputs.get("values_csv"), str) and inputs["values_csv"].strip():
        text = inputs["values_csv"].lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
        sample = text.split("\n", 1)[0]
        delim = ";" if sample.count(";") > sample.count(",") else ("\t" if "\t" in sample else ",")
        reader = [r for r in csv.reader(io.StringIO(text), delimiter=delim) if r and any(c.strip() for c in r)]
        if len(reader) < 2:
            raise ValueError("The values table needs a header row and at least one data row.")
        head = [h.strip() for h in reader[0]]
        lower = [h.lower() for h in head]
        fpos = []
        for f in factors:
            for cand in (f["column"].lower(), f["name"].lower()):
                if cand in lower:
                    fpos.append(lower.index(cand))
                    break
            else:
                raise ValueError(f"Values table: no column for factor {f['name']!r} (use '{f['column']}' or '{f['name']}').")
        skip = set(fpos) | {i for i, h in enumerate(lower) if h in ("run", "run order", "run_order", "std order", "std_order", "doe_run_order")}
        rpos = [i for i in range(len(head)) if i not in skip]
        if not rpos:
            raise ValueError("Values table: no response column found.")
        for line, r in enumerate(reader[1:], 2):
            if len(r) != len(head):
                raise ValueError(f"Values table line {line}: {len(r)} cells, expected {len(head)}.")
            rows.append({"factors": [r[i] for i in fpos],
                         "responses": {head[i]: r[i] for i in rpos}, "label": f"line {line}"})
    elif isinstance(inputs.get("values"), list):
        for i, item in enumerate(inputs["values"], 1):
            if not isinstance(item, dict) or not isinstance(item.get("factors"), list):
                raise ValueError(f"Values row {i}: expected {{factors: [...], responses: {{...}}}}.")
            rows.append({"factors": item["factors"], "responses": item.get("responses") or {},
                         "label": str(item.get("label") or f"row {i}"), "run_order": item.get("run_order")})
    else:
        raise ValueError("Enter response values (table or CSV) or upload sieve CSV files.")
    if not rows:
        raise ValueError("No response values were entered.")
    if len(rows) > MAX_DOE_RUNS:
        raise ValueError(f"At most {MAX_DOE_RUNS} runs can be analysed.")
    out = []
    planned = {r["run_order"]: r for r in plan["runs"]}
    for r in rows:
        if len(r["factors"]) != len(factors):
            raise ValueError(f"{r['label']}: expected {len(factors)} factor settings.")
        try:
            coded = [doe_code_value(f, v) for f, v in zip(factors, r["factors"])]
        except ValueError as exc:
            raise ValueError(f"{r['label']}: {exc}") from exc
        resp = {}
        for key, val in r["responses"].items():
            if val is None or (isinstance(val, str) and not val.strip()):
                continue
            resp[str(key).strip()] = parse_finite_float(val, f"{r['label']} {key}")
        run = planned.get(r.get("run_order"))
        if run is not None and all(abs(a - b) <= DOE_MATCH_TOL for a, b in zip(run["coded"], coded)):
            del planned[run["run_order"]]
            coded = list(run["coded"])
        else:
            run = None
        out.append({"file": r["label"], "run": run, "coded": coded, "responses": resp,
                    "real": [doe_real_value(f, c) if f["type"] == "categorical" else parse_finite_float(v, f["name"])
                             for f, c, v in zip(factors, coded, r["factors"])]})
    notes = []
    if planned and any(m["run"] for m in out):
        notes.append("Analysis without planned run(s) " + ", ".join(str(n) for n in sorted(planned)) + ". The plan is no longer balanced.")
    outside = [m["file"] for m in out if any(abs(c) > 1.0 + 1e-9 for c in m["coded"])]
    if outside:
        notes.append("Settings outside the low/high range of the plan: " + ", ".join(outside[:10]) + ".")
    return out, notes
