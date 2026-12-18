"""Every Matplotlib figure of the tool."""

from __future__ import annotations

import base64
import io
import math
import textwrap

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")  # draw into image files only; must come before pyplot
import matplotlib.pyplot as plt

from .export import TOOL_VERSION
from .flowability import COMPARE_FLOW_SPECS
from .numeric import _require_finite_float


# Source: Color-blind-safe categorical palette + distinct marker encoding for multi-batch plots
COMPARE_COLORS = (
    "#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4",
    "#008300", "#6250d6", "#e34948", "#52514e", "#8c8b85",
)


COMPARE_MARKERS = ("o", "s", "^", "D", "v", "P", "X", "h", "<", ">")


COMPARE_INK = "#0b0b0b"


COMPARE_INK_SOFT = "#52514e"


COMPARE_GRID = "#e4e3de"


COMPARE_HIST_STYLES = ("grouped", "panels")


# Visualization color constants (Group 5 UI palette specification)
PLOT_COLOR = "#3b8a75"  # Primary teal color for Q3 curves and q3 histogram bars


D_COLOR = "#4b3f63"     # Muted dark purple for D10, D50, and D90 quantile markers


def new_plot(title: str, x_label: str, y_label: str, x_limits: tuple[float, float], y_top: float):
    """
    Creates a formatted Matplotlib figure and axes configured with a logarithmic
    particle size abscissa in accordance with ISO 9276-1 graphical conventions.
    """
    if not hasattr(x_limits, "__len__") or len(x_limits) != 2:
        raise ValueError("x_limits must be a 2-element sequence (x_min, x_max).")

    x_min = _require_finite_float(x_limits[0], "x_limits[0]")
    x_max = _require_finite_float(x_limits[1], "x_limits[1]")
    y_upper = _require_finite_float(y_top, "y_top")

    if not (math.isfinite(x_min) and math.isfinite(x_max)) or x_min <= 0.0 or x_max <= x_min:
        raise ValueError(
            f"Log-scale x_limits must satisfy 0 < x_min < x_max (received ({x_min}, {x_max}))."
        )
    if x_max > 1e100 or x_min < 1e-100:
        raise ValueError(
            f"Log-scale x_limits ({x_min}, {x_max}) exceed safe Matplotlib LogLocator range [1e-100, 1e100]."
        )
    if y_upper <= 0.0:
        raise ValueError(f"y_top must be strictly positive (received {y_upper}).")

    # Visualization layout parameter: 8.6 x 4.6 inch aspect ratio for embedded browser panels
    fig, ax = plt.subplots(figsize=(8.6, 4.6))
    # Source: ISO 9276-1; Ph. Eur. 2.9.38 (logarithmic particle size abscissa)
    ax.set_xscale("log")
    ax.set_xlim(x_min, x_max)
    ax.set_ylim(0.0, y_upper)
    ax.set_xlabel(x_label, fontsize=11, fontweight="bold")
    ax.set_ylabel(y_label, fontsize=11, fontweight="bold")
    ax.grid(True, which="both", linestyle="--", alpha=0.4)
    ax.set_axisbelow(True)
    ax.set_title(title, fontsize=13, fontweight="bold")
    fig.tight_layout()
    return fig, ax


def overlap_area(box_a, box_b) -> float:
    """
    Computes the pixel overlap area between two Matplotlib Bbox objects.
    Returns 0.0 when the boxes do not intersect.
    """
    # Standard 2D axis-aligned rectangle intersection area
    width = min(float(box_a.x1), float(box_b.x1)) - max(float(box_a.x0), float(box_b.x0))
    height = min(float(box_a.y1), float(box_b.y1)) - max(float(box_a.y0), float(box_b.y0))
    return float(max(width, 0.0) * max(height, 0.0))


def mark_quantiles(ax, metrics: dict, quantile_lines: bool = False) -> None:
    """
    Overlays D10, D50, and D90 vertical dashed markers (and optional horizontal
    dotted lines at 10%, 50%, 90%) onto an axes object, placing text callouts
    at candidate positions that minimize overlap with plot lines, bars, other
    labels, and axes boundaries.
    """
    if not isinstance(metrics, dict):
        raise ValueError("metrics must be a dictionary containing D10_um, D50_um, and D90_um.")

    # Source: ISO 9276-1; Ph. Eur. 2.9.38; USP <429> (characteristic quantiles at 10%, 50%, 90%)
    raw_quantiles = [
        (10.0, "D10", metrics.get("D10_um")),
        (50.0, "D50", metrics.get("D50_um")),
        (90.0, "D90", metrics.get("D90_um")),
    ]

    valid_quantiles = []
    for q_pct, name, raw_val in raw_quantiles:
        if quantile_lines:
            ax.axhline(q_pct, color="gray", linestyle=":", alpha=0.6)
        if raw_val is None or isinstance(raw_val, bool):
            continue
        try:
            val = float(raw_val)
        except (TypeError, ValueError):
            continue
        if not math.isfinite(val) or val <= 0.0:
            # Skip non-positive or non-finite values safely on logarithmic abscissa
            continue
        ax.axvline(val, color=D_COLOR, linestyle="--", linewidth=1.6)
        valid_quantiles.append((q_pct, name, val))

    if not valid_quantiles:
        return

    # Force a canvas draw before querying renderer and pixel bounding boxes
    ax.figure.canvas.draw()
    renderer = ax.figure.canvas.get_renderer()
    axes_box = ax.get_window_extent(renderer)

    # Sample plotted line segments in display pixel coordinates for collision scoring
    sampled_segments = []
    for line in ax.lines:
        xydata = np.asarray(line.get_xydata(), dtype=float)
        if xydata.ndim != 2 or xydata.shape[0] < 2:
            continue
        pixels = line.get_transform().transform(xydata)
        for start, end in zip(pixels[:-1], pixels[1:]):
            if np.all(np.isfinite(start)) and np.all(np.isfinite(end)):
                # Visualization collision sampling: 60 points per line segment
                sampled_segments.append(np.linspace(start, end, 60))

    if sampled_segments:
        line_points = np.vstack(sampled_segments)
    else:
        line_points = np.empty((0, 2), dtype=float)

    bar_boxes = [bar.get_window_extent(renderer) for bar in ax.patches]
    label_boxes = []

    y_bottom, y_top = ax.get_ylim()
    y_span = y_top - y_bottom
    if not math.isfinite(y_span) or y_span <= 0.0:
        return

    for q_pct, name, val in valid_quantiles:
        # Visualization layout fractions along vertical quantile guide from top to bottom
        heights = [
            y_bottom + y_span * frac
            for frac in (0.90, 0.75, 0.60, 0.45, 0.30, 0.15)
        ]
        if quantile_lines and y_bottom < q_pct < y_top:
            heights.insert(0, q_pct)

        label = ax.annotate(
            f"{name} = {val:.1f} µm",
            xy=(val, heights[0]),
            xytext=(0, 0),
            textcoords="offset points",
            fontsize=9,
            fontweight="bold",
            color=D_COLOR,
            bbox=dict(facecolor="white", edgecolor="none", alpha=0.82, pad=1.5),
        )

        def move_label(y_pos: float, dx_pt: float, ha: str, dy_pt: float, va: str):
            label.xy = (val, y_pos)
            label.set(position=(dx_pt, dy_pt), ha=ha, va=va)
            # Visualization padding: 3 px safety margin around text bounding box
            return label.get_window_extent(renderer).padded(3.0)

        def penalty(spot) -> float:
            box = move_label(*spot)
            score = 0.0
            if line_points.size > 0:
                score += float(box.count_contains(line_points))
            box_area = float(box.width * box.height)
            if box_area > 0.0 and bar_boxes:
                # Visualization overlap weight: 50x fractional overlap with histogram bars
                score += 50.0 * sum(overlap_area(box, bar_box) for bar_box in bar_boxes) / box_area
            if label_boxes and box.count_overlaps(label_boxes) > 0:
                # Visualization overlap weight: strong penalty (1000) for overlapping another label
                score += 1000.0
            if not (axes_box.contains(box.x0, box.y0) and axes_box.contains(box.x1, box.y1)):
                # Visualization boundary weight: strong penalty (1000) for clipping outside axes
                score += 1000.0
            return score

        # Candidate anchor offsets in points (right/left and above/below each height)
        spots = [
            (y_pos, dx_pt, ha, dy_pt, va)
            for y_pos in heights
            for dx_pt, ha in ((6.0, "left"), (-6.0, "right"))
            for dy_pt, va in ((6.0, "bottom"), (-6.0, "top"))
        ]
        best_spot = min(spots, key=penalty)
        label_boxes.append(move_label(*best_spot))


def plot_q3_cumulative(df_sieve: pd.DataFrame, metrics: dict, plot_color: str = PLOT_COLOR):
    """
    Plots the cumulative undersize particle size distribution Q3 [%] against
    logarithmic sieve aperture x [µm] according to Ph. Eur. 2.9.38 and ISO 9276-1.
    """
    required_cols = {"Mesh size [µm]", "Q3 (undersize) [%]"}
    if not isinstance(df_sieve, pd.DataFrame) or not required_cols.issubset(df_sieve.columns):
        raise ValueError(f"df_sieve must be a DataFrame containing columns {sorted(required_cols)}.")

    # Exclude pan (0 µm) on logarithmic abscissa and sort ascending by aperture
    # Source: ISO 9276-1 (log10(0) is undefined; plot measured positive sieve apertures ascending)
    df_valid = df_sieve[df_sieve["Mesh size [µm]"] > 0.0].sort_values("Mesh size [µm]")
    if df_valid.empty:
        raise ValueError("No positive sieve mesh sizes available to plot cumulative distribution Q3.")

    x_sizes = df_valid["Mesh size [µm]"].to_numpy(dtype=float)
    q3_cum_vals = df_valid["Q3 (undersize) [%]"].to_numpy(dtype=float)

    x_min = float(x_sizes.min())
    x_max = float(x_sizes.max())
    x_max_um = _require_finite_float(metrics.get("x_max_um", x_max), "metrics['x_max_um']")

    # Visualization axis margins: default 50–2500 µm window expanded with 0.6x / 1.25x padding
    x_limits = (min(50.0, x_min * 0.6), max(2500.0, max(x_max, x_max_um) * 1.25))
    # Visualization y-axis ceiling: 105% provides headroom above the 100% cumulative plateau
    y_top = 105.0

    fig, ax = new_plot(
        title=r"Cumulative Size Distribution $Q_3$ (Ph. Eur. 2.9.38)",
        x_label=r"Particle Size Aperture ($x$) [µm] (log scale)",
        y_label=r"Cumulative Distribution ($Q_3$) [%]",
        x_limits=x_limits,
        y_top=y_top,
    )

    ax.plot(
        x_sizes,
        q3_cum_vals,
        color=plot_color,
        marker="o",
        linewidth=2.4,
        markersize=6.5,
    )

    # Dashed extension to assumed upper particle size boundary (x_max_um, 100%)
    # Source: ISO 9276-1 (closure of cumulative undersize curve at Q3(x_max) = 100%)
    if x_max_um > x_max:
        ax.plot(
            [x_max, x_max_um],
            [float(q3_cum_vals[-1]), 100.0],
            color=plot_color,
            linestyle="--",
            linewidth=1.8,
            marker="o",
            markersize=5.0,
            alpha=0.75,
        )

    mark_quantiles(ax, metrics, quantile_lines=True)
    return fig


def plot_q3_density(df_sieve: pd.DataFrame, metrics: dict, plot_color: str = PLOT_COLOR):
    """
    Plots the mass density particle size distribution q3 [%/µm] as a
    class-width histogram against logarithmic particle size x [µm] according
    to ISO 9276-1.
    """
    required_cols = {"Mesh size [µm]", "Class width dx [µm]", "q3 [%/µm]"}
    if not isinstance(df_sieve, pd.DataFrame) or not required_cols.issubset(df_sieve.columns):
        raise ValueError(f"df_sieve must be a DataFrame containing columns {sorted(required_cols)}.")
    if df_sieve.empty:
        raise ValueError("df_sieve is empty; cannot plot density distribution q3.")

    lower = df_sieve["Mesh size [µm]"].to_numpy(dtype=float)
    # Source: ISO 9276-1 (upper interval boundary = lower aperture + class width dx)
    upper = lower + df_sieve["Class width dx [µm]"].to_numpy(dtype=float)
    q3_vals = df_sieve["q3 [%/µm]"].to_numpy(dtype=float)

    positive_lower = lower[lower > 0.0]
    if positive_lower.size == 0:
        raise ValueError("At least one positive mesh size is required for logarithmic density plotting.")

    # Visualization axis margins: pan class lower edge clipped at x_left on log abscissa
    x_left = min(50.0, float(positive_lower.min()) * 0.6)
    lower_plot = np.maximum(lower, x_left)
    x_right = max(2500.0, float(upper.max()) * 1.25)

    q3_max = float(q3_vals.max()) if q3_vals.size > 0 else 0.0
    # Visualization y-axis headroom: 1.25x peak density (fallback to 1.0 if all densities are 0)
    y_top = q3_max * 1.25 if (math.isfinite(q3_max) and q3_max > 0.0) else 1.0

    fig, ax = new_plot(
        title=r"Density Size Distribution $q_3$ (ISO 9276-1)",
        x_label=r"Particle Size ($x$) [µm] (log scale)",
        y_label=r"Density Distribution ($q_3$) [%/µm]",
        x_limits=(x_left, x_right),
        y_top=y_top,
    )

    ax.bar(
        lower_plot,
        q3_vals,
        width=np.maximum(upper - lower_plot, 0.0),
        align="edge",
        color=plot_color,
        edgecolor="#1f2933",
        alpha=0.88,
    )

    mark_quantiles(ax, metrics, quantile_lines=False)
    return fig


def figure_to_base64_png(fig, dpi: int = 150) -> str:
    """
    Encodes a Matplotlib figure as a base64 ASCII PNG string in memory and
    always closes the figure to release resources.
    """
    dpi_val = _require_finite_float(dpi, "dpi")
    if dpi_val <= 0.0:
        plt.close(fig)
        raise ValueError(f"dpi must be strictly positive (received {dpi}).")

    buffer = io.BytesIO()
    try:
        # Visualization export resolution: default 150 dpi raster PNG
        fig.savefig(buffer, format="png", dpi=int(round(dpi_val)))
        return base64.b64encode(buffer.getvalue()).decode("ascii")
    finally:
        plt.close(fig)


def _escape_mpl(text: str) -> str:
    """Escapes literal dollar signs so Matplotlib does not trigger mathtext parsing."""
    return str(text).replace("$", r"\$")


def _png_with_metadata(fig, lines: list[str], title: str) -> bytes:
    """Appends a monospace metadata footer to a Matplotlib figure, embeds PNG tEXt tags, and closes fig."""
    safe_lines = [str(ln) for ln in (lines or [])]
    wrapped = [w for ln in safe_lines for w in (textwrap.wrap(ln, 150) or [""])]
    width, height = fig.get_size_inches()
    extra = 0.14 * max(len(wrapped), 1) + 0.12
    try:
        fig.set_size_inches(width, height + extra)
        fig.tight_layout(rect=(0.0, extra / (height + extra), 1.0, 1.0))
        if wrapped:
            fig.text(
                0.01,
                0.006,
                "\n".join(wrapped),
                fontsize=6.3,
                color="#444444",
                va="bottom",
                ha="left",
                family="monospace",
            )
        desc = " | ".join(safe_lines).encode("ascii", "replace").decode("ascii")
        buf = io.BytesIO()
        fig.savefig(
            buf,
            format="png",
            dpi=130,
            metadata={"Title": str(title), "Software": TOOL_VERSION, "Description": desc},
        )
        return buf.getvalue()
    finally:
        plt.close(fig)


def _chart_payload(
    title: str,
    filename: str,
    fig,
    lines: list[str],
    batch: str | None = None,
) -> tuple[dict, bytes]:
    """Serializes a Matplotlib figure with metadata footer to base64 JSON payload + raw PNG bytes."""
    raw = _png_with_metadata(fig, lines, title)
    return (
        {
            "title": title,
            "filename": filename,
            "batch": batch,
            "png": base64.b64encode(raw).decode("ascii"),
        },
        raw,
    )


def _style_compare_axes(ax) -> None:
    """Applies clean editorial styling (open top/right spines, subtle grid) to comparison plots."""
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color("#b9b8b2")
    ax.tick_params(colors=COMPARE_INK_SOFT, labelsize=9, length=3)
    ax.grid(True, which="major", color=COMPARE_GRID, linewidth=0.9)
    ax.grid(True, which="minor", color=COMPARE_GRID, linewidth=0.4, alpha=0.6)
    ax.set_axisbelow(True)
    ax.set_facecolor("#ffffff")


def _compare_fig_axes(
    title: str,
    subtitle: str,
    xlabel: str,
    ylabel: str,
    x_lo: float,
    x_hi: float,
    y_top: float,
    logx: bool = True,
):
    """Creates a formatted comparison Matplotlib figure and axes with safe log/linear bounds."""
    if not math.isfinite(y_top) or y_top <= 0.0:
        y_top = 1.0
    fig, ax = plt.subplots(figsize=(9.2, 5.0))
    fig.patch.set_facecolor("#ffffff")
    if logx:
        if not (math.isfinite(x_lo) and math.isfinite(x_hi)) or x_lo <= 0.0 or x_hi <= x_lo:
            plt.close(fig)
            raise ValueError(f"Invalid logarithmic x-axis bounds ({x_lo}, {x_hi}).")
        if x_lo < 1e-100 or x_hi > 1e100:
            plt.close(fig)
            raise ValueError("Logarithmic x-axis bounds exceed safe Matplotlib LogLocator range [1e-100, 1e100].")
        # Source: ISO 9276-1; Ph. Eur. 2.9.38 (logarithmic particle size abscissa)
        ax.set_xscale("log")
        ax.set_xlim(x_lo, x_hi)
    ax.set_ylim(0.0, y_top)
    ax.set_xlabel(xlabel, fontsize=10.5, color=COMPARE_INK_SOFT, labelpad=6)
    ax.set_ylabel(ylabel, fontsize=10.5, color=COMPARE_INK_SOFT, labelpad=6)
    fig.suptitle(title, x=0.012, y=0.985, ha="left", fontsize=14, fontweight="bold", color=COMPARE_INK)
    if subtitle:
        ax.set_title(subtitle, loc="left", fontsize=9, color=COMPARE_INK_SOFT, pad=8)
    _style_compare_axes(ax)
    return fig, ax


def _compare_x_range(batches: list[dict]) -> tuple[float, float]:
    """Computes safe common logarithmic x-axis limits spanning all compared batches."""
    positive = [x for b in batches for x in b["mesh"] if x > 0.0]
    if not positive:
        raise ValueError("No positive sieve mesh sizes available for comparison plot.")
    x_lo = min(50.0, min(positive) * 0.6)
    x_hi = max(2500.0, max(float(b["m"]["x_max_um"]) for b in batches) * 1.25)
    if not (math.isfinite(x_lo) and math.isfinite(x_hi)) or x_lo < 1e-100 or x_hi > 1e100:
        raise ValueError("Batch particle sizes exceed safe Matplotlib logarithmic plotting range.")
    return x_lo, x_hi


def _legend_label(b: dict) -> str:
    return _escape_mpl(f"{b['name']}  (D50 {b['m']['D50_um']:.0f} µm)")


def _corner_box(ax, lines: list[str], loc: str = "lower right") -> None:
    """Places a compact white callout box with key batch summary figures in an axes corner."""
    pos_map = {
        "lower right": (0.985, 0.03, "right", "bottom"),
        "upper right": (0.985, 0.97, "right", "top"),
        "mid right": (0.985, 0.84, "right", "top"),
        "upper left": (0.015, 0.97, "left", "top"),
        "lower left": (0.015, 0.03, "left", "bottom"),
    }
    x_pos, y_pos, ha, va = pos_map.get(loc, pos_map["lower right"])
    ax.text(
        x_pos,
        y_pos,
        _escape_mpl("\n".join(lines)),
        transform=ax.transAxes,
        ha=ha,
        va=va,
        multialignment="left",
        fontsize=8.2,
        color=COMPARE_INK,
        linespacing=1.45,
        zorder=10,
        family="DejaVu Sans",
        bbox=dict(
            boxstyle="round,pad=0.55,rounding_size=0.5",
            facecolor="#ffffff",
            edgecolor="#cfcec8",
            linewidth=0.9,
            alpha=0.95,
        ),
    )


def _key_lines(metrics: dict, bal: dict | None = None, flow: dict | None = None) -> list[str]:
    """Formats concise corner-box summary metrics (D10/D50/D90, Relative Span, Recovery, Flow)."""
    lines = [
        f"D10  {metrics['D10_um']:.0f} µm",
        f"D50  {metrics['D50_um']:.0f} µm",
        f"D90  {metrics['D90_um']:.0f} µm",
        f"Rel. span  {metrics['relative_span']:.2f}",
    ]
    if bal is not None:
        lines.append(f"Recovery  {bal['recovery_pct']:.1f} %")
    if flow:
        if "carr" in flow:
            lines.append(f"Carr  {flow['carr']:.1f} %  |  HR  {flow['hausner']:.2f}")
        if "aor" in flow:
            lines.append(f"AoR  {flow['aor']:.0f}°")
    return lines


def _single_with_box(plot_func, b: dict, loc: str):
    """Renders an individual batch sieve plot using its assigned color and key-metrics corner box."""
    fig = plot_func(b["df"], b["m"], plot_color=b["color"])
    _corner_box(fig.axes[0], _key_lines(b["m"], b["bal"], b["flow"]), loc)
    return fig


def _combined_q3(batches: list[dict]):
    """Plots cumulative undersize curves Q3 [%] for multiple batches with D50 median highlights."""
    x_lo, x_hi = _compare_x_range(batches)
    fig, ax = _compare_fig_axes(
        "Cumulative size distribution Q₃ - batch comparison",
        "Dots on the 50 % line mark each batch's D50",
        "Sieve aperture x [µm] (log scale)",
        "Cumulative undersize Q₃ [%]",
        x_lo,
        x_hi,
        105.0,
    )
    # Source: Ph. Eur. 2.9.38 / ISO 9276-1 — 50% cumulative undersize median line (D50)
    ax.axhline(50.0, color="#b9b8b2", linestyle=":", linewidth=1.0, zorder=1)
    for i, b in enumerate(batches):
        color = COMPARE_COLORS[i % len(COMPARE_COLORS)]
        mk = COMPARE_MARKERS[i % len(COMPARE_MARKERS)]
        d = b["df"][b["df"]["Mesh size [µm]"] > 0.0].sort_values("Mesh size [µm]")
        x = list(d["Mesh size [µm]"]) + [b["m"]["x_max_um"]]
        y = list(d["Q3 (undersize) [%]"]) + [100.0]
        ax.plot(
            x,
            y,
            color=color,
            marker=mk,
            markersize=5.5,
            markeredgecolor="#ffffff",
            markeredgewidth=1.0,
            linewidth=2.2,
            solid_capstyle="round",
            zorder=3 + i,
            label=_legend_label(b),
        )
        d50_val = float(b["m"]["D50_um"])
        if math.isfinite(d50_val) and d50_val > 0.0:
            ax.plot(
                [d50_val],
                [50.0],
                marker="o",
                markersize=9,
                markerfacecolor=color,
                markeredgecolor="#ffffff",
                markeredgewidth=2.0,
                zorder=20,
                linestyle="none",
            )
    leg = ax.legend(
        fontsize=8.5,
        loc="upper left",
        frameon=True,
        facecolor="#ffffff",
        edgecolor="#cfcec8",
        framealpha=0.95,
        borderpad=0.8,
        labelspacing=0.55,
        title="Batch",
        title_fontsize=8.5,
    )
    leg._legend_box.align = "left"
    if len(batches) == 1:
        _corner_box(ax, _key_lines(batches[0]["m"], batches[0]["bal"], batches[0]["flow"]), "lower right")
    return fig


def _class_labels(b: dict) -> list[str]:
    """Builds human-readable sieve class interval labels (ascending by lower aperture)."""
    d = b["df"].sort_values("Mesh size [µm]")
    lows = d["Mesh size [µm]"].to_numpy(dtype=float)
    ups = lows + d["Class width dx [µm]"].to_numpy(dtype=float)
    return [f"{lo:g}-{up:g}" if lo > 0.0 else f"<{up:g}" for lo, up in zip(lows, ups)]


def _combined_density(batches: list[dict], style: str = "grouped"):
    """
    Plots multi-batch particle-size distribution comparison in two switchable styles:
      - 'grouped': side-by-side bars of differential mass share dQ3 [%] per size class
                   (requires identical sieve stacks across batches; falls back to 'panels').
      - 'panels':  one shared-axis density histogram q3 [%/µm] panel per batch.
    """
    style = style if style in COMPARE_HIST_STYLES else "grouped"
    same_classes = len({tuple(b["mesh"]) for b in batches}) == 1
    if style == "grouped" and not same_classes:
        style = "panels"

    x_lo, x_hi = _compare_x_range(batches)
    q3_max = max(float(b["df"]["q3 [%/µm]"].max()) for b in batches)
    q3_top = q3_max * 1.25 if (math.isfinite(q3_max) and q3_max > 0.0) else 1.0

    def _edges(b: dict):
        d = b["df"].sort_values("Mesh size [µm]")
        lows = d["Mesh size [µm]"].to_numpy(dtype=float)
        ups = lows + d["Class width dx [µm]"].to_numpy(dtype=float)
        return np.maximum(lows, x_lo), ups, d["q3 [%/µm]"].to_numpy(dtype=float)

    if style == "grouped":
        labels = _class_labels(batches[0])
        n_classes = len(labels)
        n_batches = len(batches)
        width = 0.82 / max(n_batches, 1)
        raw_top = max(float(b["df"]["dQ3 [%]"].max()) for b in batches) if "dQ3 [%]" in batches[0]["df"] else 0.0
        top = raw_top * 1.2 if (math.isfinite(raw_top) and raw_top > 0.0) else 1.0
        # Source: ISO 9276-1, Section 4.1 — differential mass fraction dQ3 [%] per size class
        fig, ax = _compare_fig_axes(
            "Mass share per size class - batch comparison",
            "Bars side by side per sieve class (no overlap); share of the sample mass in each class",
            "Size class [µm]",
            "Mass share per class [%]",
            0.0,
            1.0,
            top,
            logx=False,
        )
        ax.grid(False, axis="x")
        for i, b in enumerate(batches):
            d = b["df"].sort_values("Mesh size [µm]")
            pos = np.arange(n_classes) - 0.41 + width * (i + 0.5)
            ax.bar(
                pos,
                d["dQ3 [%]"].to_numpy(dtype=float),
                width=width * 0.92,
                color=COMPARE_COLORS[i % len(COMPARE_COLORS)],
                edgecolor="#ffffff",
                linewidth=1.0,
                label=_legend_label(b),
                zorder=3,
            )
        ax.set_xticks(np.arange(n_classes))
        ax.set_xticklabels(labels, rotation=30 if n_classes > 6 else 0, ha="right" if n_classes > 6 else "center")
        ax.set_xlim(-0.6, n_classes - 0.4)
        ax.legend(
            fontsize=8.5,
            loc="upper right",
            frameon=True,
            facecolor="#ffffff",
            edgecolor="#cfcec8",
            framealpha=0.95,
            title="Batch",
            title_fontsize=8.5,
        )
        return fig

    # Source: ISO 9276-1, Eq. 5 — density distribution q3(x) = dQ3 / dx [%/µm] on shared log abscissa
    n_batches = len(batches)
    fig, axes = plt.subplots(n_batches, 1, figsize=(9.2, max(3.2, 1.9 * n_batches + 0.9)), sharex=True)
    axes = np.atleast_1d(axes)
    fig.patch.set_facecolor("#ffffff")
    fig.suptitle(
        "Density distribution q₃ - one panel per batch (same axes)",
        x=0.012,
        y=0.995,
        ha="left",
        fontsize=14,
        fontweight="bold",
        color=COMPARE_INK,
    )
    for i, (b, ax) in enumerate(zip(batches, axes)):
        lows, ups, vals = _edges(b)
        ax.set_xscale("log")
        ax.set_xlim(x_lo, x_hi)
        ax.set_ylim(0.0, q3_top)
        ax.bar(
            lows,
            vals,
            width=np.maximum(ups - lows, 0.0),
            align="edge",
            color=COMPARE_COLORS[i % len(COMPARE_COLORS)],
            edgecolor="#ffffff",
            linewidth=0.8,
            zorder=3,
        )
        d50_val = float(b["m"]["D50_um"])
        if math.isfinite(d50_val) and d50_val > 0.0:
            ax.axvline(d50_val, color=COMPARE_INK_SOFT, linestyle="--", linewidth=1.0, zorder=4)
        ax.text(
            0.01,
            0.9,
            _escape_mpl(f"{b['name']}  |  D50 {b['m']['D50_um']:.0f} µm"),
            transform=ax.transAxes,
            fontsize=9,
            fontweight="bold",
            color=COMPARE_INK,
            va="top",
        )
        _style_compare_axes(ax)
    axes[-1].set_xlabel("Particle size x [µm] (log scale)", fontsize=10.5, color=COMPARE_INK_SOFT)
    fig.supylabel("Density q₃ [%/µm]", fontsize=10.5, color=COMPARE_INK_SOFT)
    fig.tight_layout(rect=(0.0, 0.0, 1.0, 0.965))
    return fig


def _flow_chart(batches: list[dict]):
    """
    Plots multi-batch Carr's Index, Hausner Ratio, and Angle of Repose comparison bars
    with shaded Ph. Eur. 2.9.36 'Good or better' reference zones.
    """
    specs = [sp for sp in COMPARE_FLOW_SPECS if any(sp[0] in b["flow"] for b in batches)]
    if not specs:
        raise ValueError("No flowability metrics available to plot.")

    fig, axes = plt.subplots(1, len(specs), figsize=(4.2 * len(specs) + 1.0, 0.55 * len(batches) + 2.6))
    axes = np.atleast_1d(axes)
    fig.patch.set_facecolor("#ffffff")
    fig.suptitle(
        "Flowability comparison (Ph. Eur. 2.9.36)",
        x=0.012,
        y=0.985,
        ha="left",
        fontsize=14,
        fontweight="bold",
        color=COMPARE_INK,
    )
    names = [_escape_mpl(b["name"]) for b in batches]
    ypos = np.arange(len(batches))[::-1]
    for ax, (key, title, unit, good_limit) in zip(axes, specs):
        vals = [b["flow"].get(key) for b in batches]
        finite_vals = [float(v) for v in vals if v is not None and math.isfinite(float(v))]
        # Source: Ph. Eur. 2.9.36 — Hausner Ratio physical lower bound is 1.0; CI and AoR start at 0.0
        lo = 1.0 if key == "hausner" else 0.0
        raw_top = max(finite_vals + [good_limit]) * 1.25
        top = raw_top if (math.isfinite(raw_top) and raw_top > lo) else (lo + 1.0)
        ax.set_xlim(lo, top)
        # Source: Ph. Eur. 2.9.36 Tables 2.9.36.-1 & 2.9.36.-2 — Good-or-better shaded zone
        ax.axvspan(lo, good_limit, color="#1baf7a", alpha=0.10, zorder=1, linewidth=0)
        ax.set_ylim(-0.6, len(batches) - 0.4)
        ax.text(
            lo + (top - lo) * 0.01,
            0.985,
            "shaded = good flow or better",
            transform=ax.get_xaxis_transform(),
            fontsize=7.2,
            color=COMPARE_INK_SOFT,
            ha="left",
            va="top",
            zorder=5,
        )
        for i, (y_pos, val) in enumerate(zip(ypos, vals)):
            if val is None or not math.isfinite(float(val)):
                ax.text(lo + (top - lo) * 0.02, y_pos, "n/a", va="center", fontsize=8.5, color=COMPARE_INK_SOFT)
                continue
            fval = float(val)
            ax.barh(
                y_pos,
                max(fval - lo, 0.0),
                left=lo,
                height=0.62,
                color=COMPARE_COLORS[i % len(COMPARE_COLORS)],
                edgecolor="#ffffff",
                zorder=3,
            )
            ax.text(fval + (top - lo) * 0.015, y_pos, f"{fval:.2f}{unit}", va="center", fontsize=8.5, color=COMPARE_INK)
        ax.set_yticks(ypos)
        ax.set_yticklabels(names if ax is axes[0] else [], fontsize=9, color=COMPARE_INK)
        ax.set_title(f"{title} [{unit}]" if unit else title, loc="left", fontsize=10, color=COMPARE_INK_SOFT, pad=8)
        _style_compare_axes(ax)
        ax.grid(False, axis="y")
    fig.tight_layout(rect=(0.0, 0.0, 1.0, 0.94))
    return fig
