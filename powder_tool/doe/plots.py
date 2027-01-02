# ===== DOE: CHARTS =====
# WHAT: Prepares the data for the interactive DoE graphs and draws the same graphs as pictures.
# Pattern: _doe_..._data() returns numbers for the browser, _doe_plot_...() draws the PNG picture.
# USED BY: doe/api.py. The interactive version is drawn by web/doe.js.
# MAIN FUNCTIONS: _doe_build_plots(), _doe_pareto_data(), _doe_contour_data().
"""DoE graphs: Matplotlib pictures for the report and data for the interactive graphs."""

from __future__ import annotations

import math

from matplotlib.figure import Figure
from matplotlib.patches import Rectangle
import numpy as np

from ..plots import (
    COMPARE_COLORS,
    COMPARE_INK,
    COMPARE_INK_SOFT,
    escape_dollar,
    png_with_metadata,
    style_compare_axes,
)
from .analysis import (
    _doe_level_label,
    doe_predict_grid,
)
from .core import (
    DOE_TERM_LETTERS,
    doe_code_value,
)
from .helpers import (
    _doe_factor_label,
)


# =============================================================================
# MODULE E3: DoE PLOTS (Matplotlib PNG for report / ZIP + JSON plot data for the interactive DoE graphs)
# Pareto chart of effects with significance limit, main effects, interactions, residuals vs. fitted,
# contour plot of the fitted model over two selectable numeric factors.
# =============================================================================

DOE_CONTOUR_GRID = 61          # grid points per axis of the contour plot (coded -1 ... +1)
DOE_PLOT_DPI = 110


# OUTPUT per term: significant yes/no, p-value, effect. Controls the colours in all DoE graphs.
# For A² the effect is the coefficient itself: the change from the middle (0) to the edge (1).
def _doe_term_significance(fit: dict) -> dict[str, dict]:
    """
    Per term label: {"sig": True/False/None, "p": p-value or None, "effect": signed effect}.
    Same rule as the interpretation: p < alpha when error df exist, otherwise |effect| > Lenth ME.
    Effect of a two-level term = 2 x coefficient (coded -1 to +1). A squared term and CtPt run from
    0 to 1 only, so their effect is the coefficient itself; Lenth's limit does not apply to them.
    """
    alpha = fit["alpha"]
    df_e = fit["anova"]["error"]["df"]
    p_ok = bool(fit.get("pvalues_available")) and df_e > 0
    me = (fit.get("lenth") or {}).get("me")
    out = {}
    for c in fit["coefficients"]:
        if c["term"] == "Intercept":
            continue
        eff = c["effect"] if c["effect"] is not None else c["coef"]
        if p_ok:
            sig = c["p"] is not None and c["p"] < alpha
        elif me is not None and c["effect"] is not None:
            sig = abs(eff) > me
        else:
            sig = None
        out[c["term"]] = {"sig": sig, "p": c["p"] if p_ok else None, "effect": eff, "coef": c["coef"]}
    return out


# ===== PARETO CHART: WHICH TERMS MATTER MOST? =====
# VALUE: |t| = |coefficient / standard error|, or |effect| when no error can be estimated.
# MEANING: Bar beyond the significance line = the influence is statistically supported.
def _doe_pareto_data(res: dict, factors: list[dict]) -> dict:
    fit = res["fit"]
    rows = [c for c in fit["coefficients"] if c["exponents"] is not None]
    if fit["anova"]["error"]["df"] > 0 and all(c["t"] is not None for c in rows):
        values = [abs(c["t"]) for c in rows]
        xlabel = "Standardized effect |t| = |coefficient / SE|"
        line = fit["t_crit"]
        line_label = (f"t critical = {line:.3f} (alpha = {fit['alpha']:g}, df = {fit['anova']['error']['df']})"
                      if line is not None else "")
        note = "" if line is not None else "No degrees of freedom left for a significance limit."
        line2 = None
    else:
        values = [abs(c["effect"] if c["effect"] is not None else c["coef"]) for c in rows]
        xlabel = "|Effect| (= 2 x |coded coefficient|)"
        lenth = fit.get("lenth") or {}
        line = lenth.get("me")
        line2 = lenth.get("sme")
        line_label = f"Lenth ME = {line:.4g} (orientation only, no error df)" if line is not None else ""
        note = ("No error degrees of freedom: limit from Lenth's pseudo standard error (orientation only)."
                if line is not None else "No significance limit available (no error df).")
    if any(2 in c["exponents"] for c in rows):
        note = (note + " " if note else "") + "Squared terms: change from the middle to the edge."
    order = sorted(range(len(rows)), key=lambda i: values[i], reverse=True)
    labels = [(rows[i]["term"] + ": " + rows[i]["name"]) if rows[i]["term"] != "CtPt" else "CtPt (curvature)" for i in order]
    sig = _doe_term_significance(fit)
    names = [rows[i]["name"] if rows[i]["term"] != "CtPt" else "Curvature (center points)" for i in order]
    return {"labels": labels, "names": names, "terms": [rows[i]["term"] for i in order], "values": [values[i] for i in order],
            "effects": [sig[rows[i]["term"]]["effect"] for i in order],
            "sig": [sig[rows[i]["term"]]["sig"] for i in order],
            "pvals": [sig[rows[i]["term"]]["p"] for i in order],
            "line": line, "line2": line2, "line_label": line_label, "xlabel": xlabel, "note": note}


# ===== MAIN EFFECTS: MEAN PER FACTOR LEVEL =====
# Steep line = strong influence, horizontal line = hardly any influence.
def _doe_main_data(res: dict, factors: list[dict], centers) -> dict:
    panels = []
    sig = _doe_term_significance(res["fit"])
    for f, levels in zip(factors, res["level_means"]):
        info = sig.get(DOE_TERM_LETTERS[f["index"]], {})
        means = [lv["mean"] for lv in levels]
        panels.append({"name": _doe_factor_label(f), "x": [lv["coded"] for lv in levels],
                       "labels": [_doe_level_label(f, lv["coded"]) for lv in levels],
                       "means": means, "change": (means[-1] - means[0]) if len(means) > 1 else 0.0,
                       "sig": info.get("sig"), "p": info.get("p"), "in_model": bool(info)})
    center_mean = None
    if centers is not None and np.any(centers):
        center_mean = float(res["_y"][np.asarray(centers, dtype=bool)].mean())
    return {"panels": panels, "grand_mean": float(np.mean(res["_y"])), "center_mean": center_mean, "ylabel": res["lhs"]}


# ===== INTERACTIONS OF TWO FACTORS =====
# Parallel lines = no interaction, clearly different slopes or crossing lines = interaction.
def _doe_interaction_data(res: dict, factors: list[dict]) -> dict:
    panels = []
    sig = _doe_term_significance(res["fit"])
    for item in res["interaction_means"]:
        fi, fj = factors[item["i"]], factors[item["j"]]
        xs = sorted({m["a"] for m in item["means"]})
        lines = []
        for lj in sorted({m["b"] for m in item["means"]}):
            pts = {m["a"]: m["mean"] for m in item["means"] if m["b"] == lj}
            lines.append({"label": f"{fj['name']} = {_doe_level_label(fj, lj)}",
                          "x": [x for x in xs if x in pts], "y": [pts[x] for x in xs if x in pts]})
        info = sig.get(DOE_TERM_LETTERS[item["i"]] + DOE_TERM_LETTERS[item["j"]], {})
        panels.append({"title": f"{fi['name']} × {fj['name']}", "xname": _doe_factor_label(fi), "x": xs,
                       "labels": [_doe_level_label(fi, x) for x in xs], "lines": lines,
                       "sig": info.get("sig"), "p": info.get("p"), "in_model": bool(info)})
    return {"panels": panels, "ylabel": res["lhs"]}


# ===== CONTOUR PLOT (HEIGHT MAP OF THE MODEL) =====
# OUTPUT: predicted result for 61 x 61 settings of two factors.
# The other factors are held constant (default: middle or first variant).
def _doe_contour_data(res: dict, factors: list[dict], request: dict | None) -> dict | None:
    numeric = [f["index"] for f in factors if f["type"] == "numeric"]
    if len(numeric) < 2:
        return None
    req = request or {}
    try:
        xi = int(req.get("x", numeric[0]))
        yi = int(req.get("y", numeric[1]))
    except (TypeError, ValueError):
        xi, yi = numeric[0], numeric[1]
    if xi not in numeric or yi not in numeric or xi == yi:
        xi, yi = numeric[0], numeric[1]
    hold = [0.0 if f["type"] == "numeric" else -1.0 for f in factors]
    raw_hold = req.get("hold")
    if isinstance(raw_hold, list) and len(raw_hold) == len(factors):
        for i, (f, v) in enumerate(zip(factors, raw_hold)):
            if v is not None and str(v).strip() != "":
                hold[i] = doe_code_value(f, v)
    g = np.linspace(-1.0, 1.0, DOE_CONTOUR_GRID)
    gx, gy = np.meshgrid(g, g)
    pts = np.tile(np.asarray(hold, dtype=float), (gx.size, 1))
    pts[:, xi] = gx.ravel()
    pts[:, yi] = gy.ravel()
    z = doe_predict_grid(res["fit"], pts).reshape(gx.shape)
    fx, fy = factors[xi], factors[yi]
    held = [f"{f['name']} = {_doe_level_label(f, hold[f['index']])}" for f in factors if f["index"] not in (xi, yi)]
    design = [[r["coded"][xi], r["coded"][yi]] for r in res["runs"]]
    return {"x_index": xi, "y_index": yi, "xname": _doe_factor_label(fx), "yname": _doe_factor_label(fy),
            "x": [fx["center"] + v * fx["half"] for v in g], "y": [fy["center"] + v * fy["half"] for v in g],
            "z": z.tolist(), "held": held, "zlabel": res["lhs"],
            "points_x": [fx["center"] + p[0] * fx["half"] for p in design],
            "points_y": [fy["center"] + p[1] * fy["half"] for p in design]}


# ===== RESIDUALS: DEVIATION BETWEEN MEASUREMENT AND MODEL =====
# Wanted: a random cloud of points around 0 without a pattern.
def _doe_residual_data(res: dict) -> dict:
    return {"fitted": [r["fitted"] for r in res["runs"]], "residuals": [r["residual"] for r in res["runs"]],
            "labels": [str(r["run_order"] if r["run_order"] is not None else r["label"]) for r in res["runs"]],
            "ylabel": "Residual", "xlabel": "Fitted " + res["lhs"], "s": res["fit"].get("s")}


# OUTPUT: empty chart in the common style of the app.
def _doe_new_fig(title: str, w: float = 8.6, h: float = 4.8, ncols: int = 1, nrows: int = 1, **kw):
    fig = Figure(figsize=(w, h))      # not pyplot: only powder_tool/plots.py may import it
    axes = fig.subplots(nrows, ncols, squeeze=False, **kw)
    fig.patch.set_facecolor("#ffffff")
    fig.suptitle(escape_dollar(title), x=0.012, y=0.985, ha="left", fontsize=13, fontweight="bold", color=COMPARE_INK)
    for ax in axes.ravel():
        style_compare_axes(ax)
    return fig, axes


# Colours of the DoE graphs: significant terms in the tool's primary green, others light grey
DOE_SIG_COLOR = "#2c6e5d"
DOE_NS_COLOR = "#c4ccc9"
DOE_LIMIT_COLOR = "#c0392b"
DOE_LEVEL_COLORS = ("#0072B2", "#D55E00", "#7a7a7a")


# OUTPUT: text "significant" or "not significant", with the p-value if available.
def _doe_sig_text(sig, p) -> str:
    if sig is None:
        return ""
    if sig:
        return "significant" + (f" (p = {p:.3f})" if p is not None and p >= 0.001 else " (p < 0.001)" if p is not None else "")
    return "not significant"


# ===== FROM HERE ON: THE SAME GRAPHS AS PICTURES FOR REPORT AND ZIP =====
# Draws the Pareto chart.
def _doe_plot_pareto(d: dict, lhs: str):
    n = len(d["values"])
    fig, axes = _doe_new_fig(f"Which terms matter most? - {lhs}", w=8.8, h=max(3.0, 0.5 * n + 1.9))
    ax = axes[0, 0]
    ypos = np.arange(n)[::-1]
    colors = [DOE_SIG_COLOR if sg else DOE_NS_COLOR for sg in d["sig"]]
    ax.barh(ypos, d["values"], color=colors, height=0.62, zorder=3)
    vmax = max(d["values"] + ([d["line"]] if d["line"] is not None else [0.0])) or 1.0
    for y, v, eff, sg in zip(ypos, d["values"], d["effects"], d["sig"]):
        arrow = "\u25b2" if eff > 0 else "\u25bc"
        ax.text(1.015, y, f"{arrow} effect {eff:+.3g}", va="center", fontsize=8.5, transform=ax.get_yaxis_transform(),
                color=DOE_SIG_COLOR if sg else "#7b8784", fontweight="bold" if sg else "normal")
    ax.set_yticks(ypos)
    ax.set_yticklabels([escape_dollar(lbl) for lbl in d["names"]], fontsize=9.5)
    ax.set_xlim(0, vmax * 1.08)
    ax.text(1.015, 1.0, "effect (low \u2192 high)", transform=ax.transAxes, fontsize=8, color=COMPARE_INK_SOFT,
            fontweight="bold", va="bottom")
    handles = [Rectangle((0, 0), 1, 1, color=DOE_SIG_COLOR), Rectangle((0, 0), 1, 1, color=DOE_NS_COLOR)]
    names = ["significant", "not significant"]
    if d["line"] is not None:
        handles.append(ax.axvline(d["line"], color=DOE_LIMIT_COLOR, linestyle="--", linewidth=1.6, zorder=4))
        names.append("significance limit")
    ax.legend(handles, names, fontsize=8.5, loc="lower right", frameon=True, facecolor="#ffffff", edgecolor="#cfcec8")
    ax.set_xlabel(escape_dollar(d["xlabel"]), fontsize=9, color=COMPARE_INK_SOFT)
    ax.set_title(escape_dollar("Longer bar = stronger effect. \u25b2 raises, \u25bc lowers the response (low \u2192 high)."
                             + (" " + d["note"] if d["note"] else "")), loc="left", fontsize=8.5, color=COMPARE_INK_SOFT)
    ax.grid(False, axis="y")
    fig.tight_layout(rect=(0, 0, 0.84, 0.95))
    return fig


# Draws the main effects.
def _doe_plot_main(d: dict):
    k = len(d["panels"])
    fig, axes = _doe_new_fig(f"Main effects - {d['ylabel']}", w=max(6.0, 2.9 * k + 1.0), h=4.1, ncols=k, sharey=True)
    for p, ax in zip(d["panels"], axes[0]):
        col = DOE_SIG_COLOR if p["sig"] else ("#7b8784" if p["sig"] is False else COMPARE_COLORS[0])
        ax.plot(p["x"], p["means"], marker="o", color=col, linewidth=2.6, markersize=7, zorder=3)
        for x, m in zip(p["x"], p["means"]):
            up = m >= max(p["means"])
            ax.annotate(f"{m:.4g}", (x, m), xytext=(0, 8 if up else -14), textcoords="offset points", ha="center", fontsize=8, color=col)
        ax.axhline(d["grand_mean"], color="#8c8b85", linestyle=":", linewidth=1.0)
        if d["center_mean"] is not None and 0.0 not in p["x"]:
            ax.plot([0.0], [d["center_mean"]], marker="D", color=COMPARE_COLORS[1], linestyle="none", zorder=4,
                    label="center points")
        ax.set_xticks(p["x"])
        ax.set_xticklabels([escape_dollar(s) for s in p["labels"]], fontsize=8.5)
        ax.set_xlim(-1.35, 1.35)
        ax.set_xlabel(escape_dollar(p["name"]), fontsize=9, color=COMPARE_INK_SOFT)
        ax.set_title(escape_dollar(f"change {p['change']:+.3g}" + (" | " + _doe_sig_text(p["sig"], p["p"]) if p["sig"] is not None else "")),
                     fontsize=8.5, color=col, loc="left", fontweight="bold" if p["sig"] else "normal")
    axes[0, 0].set_ylabel(escape_dollar("Mean " + d["ylabel"]), fontsize=9, color=COMPARE_INK_SOFT)
    if d["center_mean"] is not None:
        axes[0, -1].legend(fontsize=7.5, loc="best")
    fig.tight_layout(rect=(0, 0, 1, 0.92))
    return fig


# Draws the interactions.
def _doe_plot_interaction(d: dict):
    n = len(d["panels"])
    ncols = min(3, n)
    nrows = int(math.ceil(n / ncols))
    fig, axes = _doe_new_fig(f"Interactions - {d['ylabel']}", w=3.7 * ncols + 0.8, h=3.1 * nrows + 0.9,
                             ncols=ncols, nrows=nrows)
    flat = axes.ravel()
    for p, ax in zip(d["panels"], flat):
        for li, line in enumerate(p["lines"]):
            col = DOE_LEVEL_COLORS[li % 3]
            ax.plot(line["x"], line["y"], marker="o", color=col, linewidth=2.2, markersize=6, label=escape_dollar(line["label"]))
        ax.set_xticks(p["x"])
        ax.set_xticklabels([escape_dollar(s) for s in p["labels"]], fontsize=8)
        ax.set_xlim(-1.35, 1.35)
        ax.set_xlabel(escape_dollar(p["xname"]), fontsize=8.5, color=COMPARE_INK_SOFT)
        tag = _doe_sig_text(p["sig"], p["p"]) if p["in_model"] else "not in model"
        ax.set_title(escape_dollar(p["title"] + (f"\n{tag}" if tag else "")), fontsize=9, loc="left",
                     color=DOE_SIG_COLOR if p["sig"] else COMPARE_INK, fontweight="bold" if p["sig"] else "normal")
        ax.legend(fontsize=7, loc="best", frameon=True, facecolor="#ffffff")
    for ax in flat[n:]:
        ax.set_visible(False)
    fig.supylabel(escape_dollar("Mean " + d["ylabel"]), fontsize=9, color=COMPARE_INK_SOFT)
    fig.tight_layout(rect=(0, 0, 1, 0.94))
    return fig


# Draws the residuals.
def _doe_plot_residuals(d: dict):
    fig, axes = _doe_new_fig("Residuals versus fitted values", w=7.6, h=4.4)
    ax = axes[0, 0]
    s_val = d.get("s")
    res = np.asarray(d["residuals"], dtype=float)
    out = np.abs(res) > 2.0 * s_val if s_val else np.zeros(len(res), dtype=bool)
    ax.scatter(np.asarray(d["fitted"])[~out], res[~out], color=COMPARE_COLORS[0], s=38, zorder=3, edgecolor="#ffffff")
    if out.any():
        ax.scatter(np.asarray(d["fitted"])[out], res[out], color="#D55E00", s=48, zorder=4, edgecolor="#ffffff", label="outside \u00b12 S")
    ax.axhline(0.0, color=DOE_LIMIT_COLOR, linestyle="--", linewidth=1.1)
    if s_val:
        for sign in (-1, 1):
            ax.axhline(sign * 2.0 * s_val, color="#8c8b85", linestyle=":", linewidth=1.0)
        ax.text(1.0, 2.0 * s_val, " +2 S", transform=ax.get_yaxis_transform(), fontsize=7.5, color="#8c8b85", va="center")
        ax.text(1.0, -2.0 * s_val, " \u22122 S", transform=ax.get_yaxis_transform(), fontsize=7.5, color="#8c8b85", va="center")
    for x, y, lbl, o in zip(d["fitted"], d["residuals"], d["labels"], out):
        if o:
            ax.annotate(escape_dollar("run " + lbl), (x, y), xytext=(4, 4), textcoords="offset points", fontsize=7.5, color="#D55E00")
    ax.set_xlabel(escape_dollar(d["xlabel"]), fontsize=9.5, color=COMPARE_INK_SOFT)
    ax.set_ylabel("Residual (observed - fitted)", fontsize=9.5, color=COMPARE_INK_SOFT)
    ax.set_title("Points should scatter randomly around 0; points outside \u00b12 S are worth checking.", loc="left", fontsize=8.5, color=COMPARE_INK_SOFT)
    if out.any():
        ax.legend(fontsize=7.5, loc="best")
    fig.tight_layout(rect=(0, 0, 1, 0.93))
    return fig


# Draws the contour map.
def _doe_plot_contour(d: dict):
    fig, axes = _doe_new_fig(f"Contour plot - {d['zlabel']}", w=7.4, h=5.6)
    ax = axes[0, 0]
    z = np.asarray(d["z"], dtype=float)
    cf = ax.contourf(d["x"], d["y"], z, levels=12, cmap="viridis")
    cs = ax.contour(d["x"], d["y"], z, levels=6, colors="#ffffff", linewidths=1.0)
    ax.clabel(cs, fontsize=8.5, fmt="%.4g")
    ax.scatter(d["points_x"], d["points_y"], color="#ffffff", edgecolor="#0b0b0b", s=28, zorder=4, label="design points", clip_on=False)
    fig.colorbar(cf, ax=ax).set_label(escape_dollar(d["zlabel"]), fontsize=9)
    ax.set_xlabel(escape_dollar(d["xname"]), fontsize=9.5)
    ax.set_ylabel(escape_dollar(d["yname"]), fontsize=9.5)
    ax.grid(False)
    if d["held"]:
        ax.set_title(escape_dollar("Held: " + ", ".join(d["held"])), loc="left", fontsize=8.5, color=COMPARE_INK_SOFT)
    fig.tight_layout(rect=(0, 0, 1, 0.94))
    return fig


# Draws the map of the allowed area (overlay).
def _doe_plot_overlay(d: dict):
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch
    fig, axes = _doe_new_fig("Overlay plot - all limits together", w=7.6, h=6.0)
    ax = axes[0, 0]
    z = np.asarray(d["total"], dtype=float)
    ax.contourf(d["x"], d["y"], np.where(z >= 0, np.maximum(z, 1e-12), z), levels=[-1e9, 0.0, 1e9], colors=["#d5d9d7", "#9fd8a8"])
    handles = [Patch(color="#9fd8a8", label="all limits fulfilled"), Patch(color="#d5d9d7", label="at least one limit not fulfilled")]
    styles = ["-", "--", "-.", ":"]
    for i, r in enumerate(d["rules"]):
        color, style = COMPARE_COLORS[i % len(COMPARE_COLORS)], styles[i % 4]
        if r["crosses"]:
            ax.contour(d["x"], d["y"], np.asarray(r["margin"]), levels=[0.0], colors=[color], linestyles=[style], linewidths=2.0)
        handles.append(Line2D([], [], color=color, linestyle=style, linewidth=2, label=escape_dollar(
            r["label"] + ("" if r["crosses"] else " (fulfilled everywhere)" if r["always"] else " (fulfilled nowhere)"))))
    ax.set_xlabel(escape_dollar(d["xname"]), fontsize=9.5)
    ax.set_ylabel(escape_dollar(d["yname"]), fontsize=9.5)
    ax.grid(False)
    ax.set_title(escape_dollar(("Held: " + ", ".join(d["held"]) if d["held"] else "")
                             + ("   |   with safety margin (prediction interval)" if d["safe"] else "")), loc="left", fontsize=8.5, color=COMPARE_INK_SOFT)
    ax.legend(handles=handles, loc="upper center", bbox_to_anchor=(0.5, -0.13), ncol=2, fontsize=8.5, frameon=False)
    fig.tight_layout(rect=(0, 0, 1, 0.94))
    return fig


# Draws the charts for checking the assumptions.
def _doe_plot_diag(diag: dict, kind: str, lhs: str):
    """Normal probability plot ('normal') or residuals versus run order ('run_order') of the studentized residuals."""
    normal = kind == "normal"
    fig, axes = _doe_new_fig("Normal probability plot of the residuals" if normal else "Residuals versus run order", w=7.6, h=4.4)
    ax = axes[0, 0]
    pts = sorted(diag["points"], key=lambda p: p["z"] if normal else p["run_order"])
    x = [p["z"] if normal else p["run_order"] for p in pts]
    y = [p["r"] for p in pts]
    if normal:
        lim = max(map(abs, x)) * 1.15
        ax.plot([-lim, lim], [-lim, lim], color=DOE_LIMIT_COLOR, linestyle="--", linewidth=1.1)
        ax.set_xlabel("Expected value for a normal distribution", fontsize=9.5, color=COMPARE_INK_SOFT)
        hint = "The points should lie roughly on the dashed line."
    else:
        ax.plot(x, y, color="#9aa5a1", linewidth=1.0, zorder=2)
        ax.axhline(0.0, color=DOE_LIMIT_COLOR, linestyle="--", linewidth=1.1)
        ax.set_xlabel("Run order", fontsize=9.5, color=COMPARE_INK_SOFT)
        hint = "There should be no trend over time."
    ax.scatter(x, y, color=COMPARE_COLORS[0], s=38, zorder=3, edgecolor="#ffffff")
    ax.set_ylabel("Studentized residual", fontsize=9.5, color=COMPARE_INK_SOFT)
    ax.set_title(escape_dollar(f"{lhs}: {hint}"), loc="left", fontsize=8.5, color=COMPARE_INK_SOFT)
    fig.tight_layout(rect=(0, 0, 1, 0.93))
    return fig


# ===== CREATE ALL CHARTS OF ONE RESULT =====
# OUTPUT: (data for the browser, PNG pictures for the ZIP file).
def _doe_build_plots(res: dict, factors: list[dict], contour_req: dict | None, footer: list[str]) -> tuple[dict, dict[str, bytes]]:
    """Plot data (JSON) for the interactive graphs + Matplotlib PNGs (with metadata footer) for UI fallback / ZIP."""
    centers = res.get("_flags")
    data = {
        "pareto": _doe_pareto_data(res, factors),
        "main": _doe_main_data(res, factors, centers),
        "interaction": _doe_interaction_data(res, factors),
        "residuals": _doe_residual_data(res),
        "contour": _doe_contour_data(res, factors, contour_req),
    }
    pngs: dict[str, bytes] = {}
    builders = [("pareto", lambda: _doe_plot_pareto(data["pareto"], res["lhs"])),
                ("main_effects", lambda: _doe_plot_main(data["main"])),
                ("interactions", lambda: _doe_plot_interaction(data["interaction"])),
                ("residuals", lambda: _doe_plot_residuals(data["residuals"]))]
    diag = res.get("diagnostics") or {}
    if diag.get("points"):
        builders.append(("normal_plot", lambda: _doe_plot_diag(diag, "normal", res["lhs"])))
        if diag["run_order_known"]:
            builders.append(("residuals_run_order", lambda: _doe_plot_diag(diag, "run_order", res["lhs"])))
    if data["contour"] is not None:
        builders.append(("contour", lambda: _doe_plot_contour(data["contour"])))
    lines = footer + [f"Response: {res['lhs']} | model terms: {', '.join(res['terms'])}"
                      + (" + CtPt" if res["fit"]["curvature_term"] else "")]
    for name, build in builders:
        if name == "interactions" and not data["interaction"]["panels"]:
            continue
        pngs[name] = png_with_metadata(build(), lines, f"{name} - {res['lhs']}")
    return data, pngs
