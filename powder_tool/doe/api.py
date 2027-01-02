# ===== DOE: LINK TO THE WEB PAGE =====
# WHAT: Accepts the requests of the DoE tab, calls plan, statistics and charts and builds the ZIP files.
# USED BY: powder_tool/api.py (addresses /api/doe_design and /api/doe_analyze).
# MAIN FUNCTIONS: run_doe_design() (step 2), run_doe_analyze() (steps 3 and 4).
"""Entry points for the web server: run_doe_design (/api/doe_design) and run_doe_analyze (/api/doe_analyze)."""

from __future__ import annotations

from datetime import datetime
import base64
import json

import numpy as np

from ..export import (
    TOOL_VERSION,
    safe_filename,
    zip_base64,
)
from ..numeric import (
    parse_finite_float,
)
from ..plots import (
    png_with_metadata,
)
from ..sieve import (
    read_x_max_and_mode,
)
from .analysis import (
    _doe_analyze_one,
    _doe_back_transform,
    _doe_predict_inputs,
    doe_diagnostics,
    doe_find_optimum,
    doe_interpretation,
    doe_overlay,
)
from .core import (
    DOE_ALPHA,
    DOE_RESPONSES,
    doe_predict,
)
from .data_input import (
    _doe_match_files,
    _doe_match_sieve_table,
    _doe_parse_values,
)
from .helpers import (
    DOE_INDEPENDENCE_NOTE,
    DOE_TEMPLATE_MESH_UM,
    _doe_factor_label,
    _doe_german_csv,
    _doe_json_safe,
    _doe_level_text,
    _doe_plan_from_inputs,
)
from .plots import (
    _doe_build_plots,
    _doe_plot_overlay,
)


# OUTPUT: header and rows of the plan table (coded and real values).
def _doe_plan_table(plan: dict) -> tuple[list[str], list[list]]:
    factors = plan["factors"]
    header = (["Run order", "Std order", "Point type", "Replicate"]
              + [f"{f['letter']} coded" for f in factors] + [_doe_factor_label(f) for f in factors])
    rows = []
    for r in plan["runs"]:
        rows.append([r["run_order"], r["std_order"], r["point_type"], r["replicate"] or "-"]
                    + [round(c, 6) for c in r["coded"]] + list(r["real"]))
    return header, rows


# OUTPUT: empty results table to fill in with Excel.
def _doe_results_table_csv(plan: dict) -> bytes:
    """One table for all results: one row per setting, replicates side by side (Result 1 can be renamed)."""
    groups: dict[tuple, int] = {}
    for r in sorted(plan["runs"], key=lambda r: r["std_order"]):
        key = tuple(r["real"])
        groups[key] = groups.get(key, 0) + 1
    width = max(groups.values())
    names = [f"Result 1 (replicate {k})" for k in range(1, width + 1)] if width > 1 else ["Result 1"]
    return _doe_german_csv([f["name"] for f in plan["factors"]] + names,
                           [list(key) + [""] * n + ["-"] * (width - n) for key, n in groups.items()])


# OUTPUT: empty table for sieve weights to fill in with Excel.
def _doe_sieve_table_csv(plan: dict) -> bytes:
    """One sieve table for all runs: one row per run, one column per sieve, empty sieve masses once in the first row."""
    k, n = len(plan["factors"]), len(DOE_TEMPLATE_MESH_UM)
    header = ["Run", "Replicate"] + [f["name"] for f in plan["factors"]] + [f"{m} µm" if m else "Pan (0 µm)" for m in DOE_TEMPLATE_MESH_UM]
    rows = [["Empty sieve [g]"] + [""] * (1 + k + n)]
    rows += [[r["run_order"], r["replicate"] or "center"] + list(r["real"]) + [""] * n for r in plan["runs"]]
    return _doe_german_csv(header, rows)


# OUTPUT: description of the plan in lines of text for metadata.txt.
def _doe_design_metadata(plan: dict, inputs: dict) -> list[str]:
    lines = [
        f"{TOOL_VERSION} | DoE plan created {datetime.now():%Y-%m-%d %H:%M}",
        f"Design: {'2^k full factorial' if plan['design_type'] == '2k' else '3^k full factorial'} | "
        f"{len(plan['factors'])} factors | center points: {plan['center_points']} | replicates: {plan['replicates']} | "
        f"runs: {plan['n_runs']} | randomized: {'yes' if plan['randomized'] else 'no'} | seed: {plan['seed']}",
        "Coding: coded = (x - (low + high)/2) / ((high - low)/2); categorical: first level = -1, second level = +1.",
        "Standard order: factor A changes fastest (Yates order); center points at the end.",
    ]
    for f in plan["factors"]:
        lines.append(f"  {f['letter']}: {_doe_factor_label(f)} ({f['type']}) levels {_doe_level_text(f)}")
    const = str(inputs.get("constant_conditions") or (inputs.get("design") or {}).get("constant_conditions") or "").strip()
    if const:
        lines.append("Constant conditions: " + const.replace("\n", " | ")[:1000])
    lines.extend("Note: " + n for n in plan["notes"])
    lines.append("Note: " + DOE_INDEPENDENCE_NOTE)
    return lines


# ===== BUTTON "CREATE PLAN": CREATE THE EXPERIMENTAL PLAN =====
# INPUT: factors, type of plan, center points, replicates, seed.
# OUTPUT: plan table, notes and ZIP with the plan and tables to fill in.
def run_doe_design(inputs: dict) -> dict:
    """
    API adapter for `/api/doe_design`. Builds the plan from the description and returns the
    coded / real plan matrix (run_order = execution order, std_order = analysis order) and a ZIP
    with the plan overview, one results table and one sieve table for all runs (German Excel CSV), the plan
    configuration (JSON), README and metadata.
    """
    plan = _doe_plan_from_inputs(inputs)
    header, rows = _doe_plan_table(plan)
    meta = _doe_design_metadata(plan, inputs)
    files: dict[str, bytes] = {
        "plan_overview.csv": _doe_german_csv(header, rows),
        "results_table.csv": _doe_results_table_csv(plan),
        "sieve_table.csv": _doe_sieve_table_csv(plan),
    }
    desc = inputs.get("design") if isinstance(inputs.get("design"), dict) else inputs
    config = {k: desc.get(k) for k in ("factors", "design_type", "center_points", "replicates", "randomize",
                                       "responses", "model", "constant_conditions") if k in desc}
    config["seed"] = plan["seed"]
    config["schema"] = "g5-doe-plan"
    config["version"] = 1
    files["plan_config.json"] = json.dumps(config, indent=2, ensure_ascii=False).encode("utf-8")
    files["README.txt"] = (
        "DoE plan - Group 5 Powder Characterization Tool\r\n\r\n"
        "Carry out the runs in the order of the column 'Run order' in plan_overview.csv. Then EITHER type the values directly into\r\n"
        "the table of the DoE tab (step 3) OR fill in ONE of these files in Excel:\r\n\r\n"
        "  results_table.csv  finished results (e.g. D50, Carr index). One row per setting,\r\n"
        "                     replicates side by side. 'Result 1' can be renamed (keep '(replicate 1)').\r\n"
        "  sieve_table.csv    sieve weights in g, one row per run. First row: empty sieves (once). Other rows: sieve + powder.\r\n"
        "                     Change the column names if your sieves differ (coarse to fine, last = pan).\r\n\r\n"
        "Save as CSV and open it with 'Load filled table' in step 3. Do not change the factor columns:\r\n"
        "they assign every row to its run. plan_overview.csv shows the complete plan with coded levels.\r\n"
    ).encode("utf-8")
    files["metadata.txt"] = ("\n".join(meta) + "\n").encode("utf-8")
    return _doe_json_safe({
        "ok": True,
        "design_type": plan["design_type"],
        "n_runs": plan["n_runs"],
        "seed": plan["seed"],
        "factors": plan["factors"],
        "runs": plan["runs"],
        "table_header": header,
        "table_rows": rows,
        "notes": plan["notes"],
        "independence_note": DOE_INDEPENDENCE_NOTE,
        "meta_lines": meta,
        "zip": zip_base64(files),
        "zip_name": f"doe_plan_{datetime.now():%Y%m%d_%H%M}.zip",
    })


# ===== ZIP FILE WITH ALL RESULT TABLES =====
# One folder per result with coefficients, ANOVA, residuals, equation and explanation.
def _doe_results_zip(plan: dict, results: list[dict], data: list[dict], meta: list[str], extra_files: dict[str, bytes]) -> str:
    """Result ZIP: German Excel CSV tables per response, equations, runs, results.json, metadata.txt."""
    factors = plan["factors"]
    files: dict[str, bytes] = dict(extra_files)
    for res in results:
        stem = safe_filename(res["key"])
        fit = res["fit"]
        files[f"{stem}/coefficients.csv"] = _doe_german_csv(
            ["Term", "Factor(s)", "Coefficient (coded units)", "Effect (= 2 x coefficient)", "SE coefficient", "t", "p"],
            [[c["term"], c["name"], c["coef"], c["effect"], c["se_coef"], c["t"], c["p"]] for c in fit["coefficients"]],
        )
        an = fit["anova"]
        rows = [[an["model"]["source"], "", an["model"]["ss"], an["model"]["df"], an["model"]["ms"], an["model"]["F"], an["model"]["p"]]]
        rows += [["  " + r["source"], r["name"], r["ss"], r["df"], r["ms"], r["F"], r["p"]] for r in an["terms"]]
        rows.append([an["error"]["source"], "", an["error"]["ss"], an["error"]["df"], an["error"]["ms"], "", ""])
        for extra in (an["lack_of_fit"], an["pure_error"]):
            if extra:
                rows.append(["  " + extra["source"], "", extra["ss"], extra["df"], extra["ms"], extra["F"], extra["p"]])
        rows.append([an["total"]["source"], "", an["total"]["ss"], an["total"]["df"], "", "", ""])
        files[f"{stem}/anova.csv"] = _doe_german_csv(["Source", "Factor(s)", "SS (adjusted)", "df", "MS", "F", "p"], rows)
        summ = [["n", fit["n"]], ["R²", fit["r2"]], ["R² adjusted", fit["r2_adj"]], ["R² predicted", fit["r2_pred"]],
                ["PRESS", fit["press"]], ["S (root MSE)", fit["s"]], ["alpha", fit["alpha"]], ["t critical", fit["t_crit"]]]
        if fit["curvature"]:
            cv = fit["curvature"]
            summ += [["Curvature SS", cv["ss"]], [f"Curvature F (vs {cv['tested_against']})", cv["F"]], ["Curvature p", cv["p"]],
                     ["Mean factorial points", cv["mean_factorial"]], ["Mean center points", cv["mean_center"]]]
        if fit["lenth"]:
            summ += [["Lenth PSE", fit["lenth"]["pse"]], ["Lenth ME", fit["lenth"]["me"]], ["Lenth SME", fit["lenth"]["sme"]]]
        files[f"{stem}/model_summary.csv"] = _doe_german_csv(["Quantity", "Value"], summ)
        files[f"{stem}/residuals.csv"] = _doe_german_csv(
            ["Run / file", "Run order", "Std order"] + [f"{f['letter']} coded" for f in factors] + ["Observed", "Fitted", "Residual"],
            [[r["label"], r["run_order"], r["std_order"]] + r["coded"] + [r["observed"], r["fitted"], r["residual"]] for r in res["runs"]],
        )
        diag = res.get("diagnostics") or {}
        files[f"{stem}/diagnostics.csv"] = _doe_german_csv(
            ["Check", "Result", "Meaning"], [["Summary", diag.get("status"), diag.get("summary")]]
            + [[c["name"], c["status"], c["text"]] for c in diag.get("checks", [])])
        opt = res.get("optimum")
        if opt:
            pr = opt["original"] or opt["prediction"]
            files[f"{stem}/best_setting.txt"] = ("\n".join(
                [f"Goal: {opt['goal']}" + (f" {opt['target']:g}" if opt["target"] is not None else "") + f" - {res['lhs_original']}"]
                + [f"  {q['letter']}: {q['name']} = " + ("free to choose" if q["free"] else (q["value"] if isinstance(q["value"], str) else f"{q['value']:.6g}") + f" {q['unit']}") for q in opt["settings"]]
                + [f"Prediction: {pr['fit']:.6g}" + (f" (prediction interval {pr['pi'][0]:.6g} to {pr['pi'][1]:.6g})" if pr.get("pi") else "")]
                + ["- " + n["text"] for n in opt["notes"]]) + "\n").encode("utf-8")
        eq_lines = [res["equations"]["coded"], "  " + res["equations"]["coded_legend"], ""]
        eq_lines += ["Real units:"] + ["  " + e["text"] for e in res["equations"]["real"]]
        eq_lines += ["", "Real-unit coefficients depend on the units and the coding centre; compare factor importance with the coded coefficients."]
        files[f"{stem}/equations.txt"] = ("\n".join(eq_lines) + "\n").encode("utf-8")
        interp = res.get("interpretation") or {}
        if interp.get("points"):
            files[f"{stem}/interpretation.txt"] = ("What the results mean - " + res["lhs"] + "\n\n" + "\n".join(
                "- " + pt["text"] for pt in interp["points"]) + "\n").encode("utf-8")
    run_header = ["Run / file", "Run order", "Std order", "Replicate"] + [_doe_factor_label(f) for f in factors] + [f"{f['letter']} coded" for f in factors]
    keys = sorted({k for d in data for k in d["responses"] if not k.startswith("_")})
    run_rows = []
    for d in data:
        real = d["run"]["real"] if d["run"] else d.get("real", [""] * len(factors))
        run_rows.append([d["file"], d["run"]["run_order"] if d["run"] else "", d["run"]["std_order"] if d["run"] else "",
                         (d["run"]["replicate"] or "center") if d["run"] else ""]
                        + list(real) + d["coded"] + [d["responses"].get(k) for k in keys])
    files["runs_and_responses.csv"] = _doe_german_csv(run_header + keys, run_rows)
    files["results.json"] = json.dumps(_doe_json_safe({
        "tool": TOOL_VERSION, "created": datetime.now().isoformat(timespec="seconds"),
        "design_type": plan["design_type"], "factors": factors,
        "results": [{k: v for k, v in r.items() if not k.startswith("_") and k != "png"} for r in results],
    }), indent=2, ensure_ascii=False).encode("utf-8")
    files["metadata.txt"] = ("\n".join(meta) + "\n").encode("utf-8")
    return zip_base64(files)


# ===== BUTTON "ANALYZE RESULTS": COMPLETE ANALYSIS =====
# FLOW: build the plan -> assign the data -> statistics, explanation and checks per result
# -> graphs -> ZIP -> answer. IN THE APP: the whole of step 4.
def run_doe_analyze(inputs: dict) -> dict:
    """
    API adapter for `/api/doe_analyze`.
      source 'csv'   : sieve CSV files -> run assignment via factor_ columns -> responses via the
                       unchanged sieve analysis (analyze_sieve_data, flowability formulas)
      source 'sieve_table': sieve weights of all runs from one table (same sieve analysis)
      source 'values': response values entered directly (table / CSV)
    Per response: coded fit, effects, ANOVA (adjusted SS) with lack of fit / pure error, curvature
    test, R², equations (coded + real units), reduction proposal, residuals, plot data, prediction.
    """
    plan = _doe_plan_from_inputs(inputs)
    factors = plan["factors"]
    source = str(inputs.get("source", "csv")).strip().lower()
    alpha = parse_finite_float(inputs.get("alpha", DOE_ALPHA), "Significance level alpha")
    if not 0.0 < alpha < 0.5:
        raise ValueError("Significance level alpha must be between 0 and 0.5.")
    notes = list(plan["notes"])
    x_max, mode = read_x_max_and_mode(inputs)
    if source == "csv":
        data, more = _doe_match_files(plan, inputs.get("files"), x_max, mode, inputs.get("allow_incomplete") is True)
    elif source == "sieve_table":
        data, more = _doe_match_sieve_table(plan, inputs.get("sieve_table"), x_max, mode)
    elif source == "values":
        data, more = _doe_parse_values(plan, inputs)
    else:
        raise ValueError("Source must be 'csv' (sieve files), 'sieve_table' (sieve weights) or 'values' (entered responses).")
    notes += more

    keys = inputs.get("responses")
    if not isinstance(keys, list) or not keys:
        if source == "values":
            keys = sorted({k for d in data for k in d["responses"]})
        else:
            raise ValueError("Select at least one response.")
    keys = [str(k).strip() for k in keys if str(k).strip()]
    if source in ("csv", "sieve_table"):
        valid = {k for k, _l, _u in DOE_RESPONSES}
        bad = [k for k in keys if k not in valid]
        if bad:
            raise ValueError(f"Unknown response(s): {', '.join(bad)}.")

    # Loop over all results (D50, Carr ...): each one gets its own model.
    pred_coded = _doe_predict_inputs(plan, inputs)
    results = []
    for key in keys:
        res = _doe_analyze_one(plan, data, key, inputs, alpha)
        res["interpretation"] = doe_interpretation(res, factors, alpha)
        res["measured_range"] = [float(np.min(res["_y_raw"])), float(np.max(res["_y_raw"]))]
        res["diagnostics"] = doe_diagnostics(res)
        if res["transform"]["key"] != "none":
            res["interpretation"]["points"].append({"level": "info", "text": (
                f"All effects refer to the transformed result {res['lhs']}. "
                + {"ln": "An effect e means: the result is multiplied by exp(e), e.g. 0.10 = about +10 %.",
                   "inverse": "A larger 1/y means a smaller result.", "sqrt": "A larger square root also means a larger result."}[res["transform"]["key"]]
                + " Predictions and the best setting are also given in the original unit.")})
        want = inputs.get("optimize")
        if isinstance(want, dict) and want.get("key") == key:
            res["optimum"] = doe_find_optimum(res, factors, str(want.get("goal")), want.get("target"), res["_y_raw"])
        res["interpretation"]["points"].append({"level": {"good": "good", "warn": "warn"}.get(res["diagnostics"]["status"], "info"),
                                                "text": res["diagnostics"]["summary"]})
        if pred_coded is not None:
            res["prediction"] = doe_predict(res["fit"], pred_coded)
            res["prediction"]["settings"] = inputs.get("predict")
            res["prediction"]["original"] = _doe_back_transform(res["prediction"], res["transform"]["key"])
            if any(abs(c) > 1.0 + 1e-9 for c in pred_coded):
                res["prediction"]["note"] = "Setting lies outside the studied range (extrapolation)."
        results.append(res)

    const = str(inputs.get("constant_conditions") or "").strip()
    meta = [
        f"{TOOL_VERSION} | DoE analysis created {datetime.now():%Y-%m-%d %H:%M}",
        f"Design: {plan['design_type']} | factors: " + "; ".join(f"{f['letter']} = {_doe_factor_label(f)} [{_doe_level_text(f)}]" for f in factors),
        f"Source: { {'csv': 'sieve CSV files', 'sieve_table': 'sieve weights table'}.get(source, 'entered values')} | runs analysed: {len(data)}"
        + (f" | sieve interpolation: {mode}, x_max {x_max:g} um" if source != "values" else ""),
        "Coding: coded = (x - (low + high)/2) / ((high - low)/2); categorical: first level -1, second +1.",
        "Effects = 2 x coded coefficient. ANOVA: adjusted (Type III) SS; residual = lack of fit + pure error.",
        "Curvature: CtPt indicator term (Minitab convention) in the model when center points exist; separate test "
        "SS = nF nC (yF - yC)^2 / (nF + nC) against pure error (Montgomery). Predictions use CtPt = 0.",
        f"Significance level alpha = {alpha:g}. p-values: built-in F and t distribution (incomplete beta function)",
    ]
    if const:
        meta.append("Constant conditions: " + const.replace("\n", " | ")[:1000])
    for d in data:
        if "_hash" in d["responses"]:
            meta.append(f"  {d['file']} -> run {d['run']['run_order']} (std {d['run']['std_order']}), data hash {d['responses']['_hash']}")
    meta.extend("Note: " + n for n in notes)
    meta.append("Note: " + DOE_INDEPENDENCE_NOTE)

    # Draw the charts and, if wanted, calculate the overlay (design space).
    extra_files: dict[str, bytes] = {}
    contour_req = inputs.get("contour") if isinstance(inputs.get("contour"), dict) else None
    for res in results:
        plot_data, pngs = _doe_build_plots(res, factors, contour_req, meta[:1])
        res["plots"] = plot_data
        res["png"] = {name: base64.b64encode(raw).decode("ascii") for name, raw in pngs.items()}
        for name, raw in pngs.items():
            extra_files[f"{safe_filename(res['key'])}/plots/{name}.png"] = raw
    overlay = None
    if isinstance(inputs.get("overlay"), dict):
        try:
            overlay = doe_overlay(results, factors, inputs["overlay"])
        except ValueError as exc:      # a wrong limit must not hide the other results
            text = str(exc)
            overlay = {"error": text if text.startswith("Overlay") else "Overlay: " + text}
        else:
            png = png_with_metadata(_doe_plot_overlay(overlay), meta[:1], "overlay")
            overlay["png"] = base64.b64encode(png).decode("ascii")
            best = overlay["best"]
            rows = [["Limit", q["label"]] for q in overlay["rules"]] + [["Fixed", h] for h in overlay["held"]]
            rows += [["Safety margin", "yes (prediction interval)" if overlay["safe"] else "no (predicted mean)"],
                     ["Share of the map that fulfils all limits", overlay["share"]], ["Fulfilled somewhere in the studied range", "yes" if overlay["possible"] else "no"]]
            rows += [[f"Best setting: {q['name']}" + (f" [{q['unit']}]" if q["unit"] else ""), "free to choose" if q["free"] else q["value"]] for q in best["settings"]]
            rows += [[f"Expected there: {q['label']}", q["fit"]] for q in best["predictions"]] + [["Note", n] for n in overlay["notes"]]
            extra_files["overlay/overlay.png"] = png
            extra_files["overlay/overlay.csv"] = _doe_german_csv(["Quantity", "Value"], rows)
    zip_b64 = _doe_results_zip(plan, results, data, meta, extra_files)
    assignment = [{"file": d["file"], "run_order": d["run"]["run_order"] if d["run"] else None,
                   "std_order": d["run"]["std_order"] if d["run"] else None,
                   "point_type": d["run"]["point_type"] if d["run"] else None,
                   "responses": {k: v for k, v in d["responses"].items() if not k.startswith("_")}} for d in data]
    return _doe_json_safe({
        "ok": True,
        "design_type": plan["design_type"],
        "factors": factors,
        "source": source,
        "assignment": assignment,
        "results": results,
        "overlay": overlay,
        "notes": notes,
        "independence_note": DOE_INDEPENDENCE_NOTE,
        "pvalues_available": True,
        "meta_lines": meta,
        "zip": zip_b64,
        "zip_name": f"doe_results_{datetime.now():%Y%m%d_%H%M}.zip",
    })
