# ===== DRAW CHARTS AS PICTURES (MATPLOTLIB) =====
# WHAT: Draws Q3 curves, q3 bars and comparison charts as PNG pictures.
# WHY: These pictures go into the ZIP reports and replace the interactive graphs without Plotly.
# USED BY: api.py and the DoE files doe/plots.py and doe/api.py.
# MAIN FUNCTIONS: plot_q3_cumulative(), plot_q3_density(), combined_q3(), flow_chart().
"""
Every Matplotlib picture of the tool.

Three groups of figures are drawn here:
    single plots       cumulative curve Q3 and density histogram q3 of one sieve analysis
    comparison plots   several batches in one figure (Q3 curves, mass share per class,
                       one density panel per batch, flowability bars)
    PNG output         a figure becomes a PNG file with a footer of metadata lines

This is the only module that imports pyplot. The numbers come from sieve.py and
flowability.py and are already checked there, so nothing is validated again here.

Words used here:
    table     the pandas table of `analyze_sieve_data` (one row per sieve stage)
    metrics   the dict of `analyze_sieve_data` (D10_um, D50_um, D90_um, x_max_um, ...)
    batch     one file of a comparison: a dict with name, color, table, metrics,
              mesh, balance, flow, ... (built in api.py)
"""

from __future__ import annotations

import base64
import io
import textwrap

import numpy as np
import matplotlib
matplotlib.use("Agg")  # draw into image files only; must come before pyplot
import matplotlib.pyplot as plt

from .export import TOOL_VERSION
from .flowability import COMPARE_FLOW_SPECS

# ===== COLOURS, SYMBOLS AND PICTURE SIZES =====
# Every batch gets its own colour and its own symbol.
# Colours and markers of the batches in a comparison: batch number i uses entry i of both
# lists (and starts again at the front after 10 batches). The colours can be told apart by
# colour-blind readers; the marker shapes help in a black-and-white print.
COMPARE_COLORS = (
    "#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4",
    "#008300", "#6250d6", "#e34948", "#52514e", "#8c8b85",
)
COMPARE_MARKERS = ("o", "s", "^", "D", "v", "P", "X", "h", "<", ">")

# Colours of the single plots
PLOT_COLOR = "#2a78d6"  # blue: Q3 curve and q3 bars
D_COLOR = "#4b3f63"     # dark purple: D10, D50 and D90 markers
BAR_EDGE_COLOR = "#1f2933"

# Colours of the comparison plots
COMPARE_INK = "#0b0b0b"       # titles and values
COMPARE_INK_SOFT = "#52514e"  # axis labels and notes
COMPARE_GRID = "#e4e3de"
COMPARE_AXIS = "#b9b8b2"      # axis lines and the 50 % line
COMPARE_BOX_EDGE = "#cfcec8"  # frame of legends and corner boxes
GOOD_ZONE_COLOR = "#1baf7a"   # shaded "good flow or better" zone
WHITE = "#ffffff"
FOOTER_COLOR = "#444444"

# Resolution of the pictures shown on the page and of the PNG files in a report [dpi]
SCREEN_DPI = 150
REPORT_DPI = 130

# Places where `corner_box` can put its box: (x, y, horizontal anchor, vertical anchor),
# x and y as a fraction of the axes (0 = left/bottom, 1 = right/top)
CORNER_BOX_PLACES = {
    "lower right": (0.985, 0.03, "right", "bottom"),
    "upper right": (0.985, 0.97, "right", "top"),
    "mid right": (0.985, 0.84, "right", "top"),
    "upper left": (0.015, 0.97, "left", "top"),
    "lower left": (0.015, 0.03, "left", "bottom"),
}


# =============================================================================
# Single plots: the empty figure and the D10 / D50 / D90 markers
# =============================================================================

# ===== BASIC CHART AND D10/D50/D90 MARKERS =====
# OUTPUT: empty chart with a logarithmic size axis (equal distances = equal factors).
def new_plot(title: str, x_label: str, y_label: str, x_limits: tuple[float, float], y_top: float):
    """
    Creates an empty figure with a logarithmic size axis from x_limits[0] to
    x_limits[1] and a y axis from 0 to y_top. Returns (figure, axes).
    """
    # 8.6 x 4.6 inch fits the result panel of the web page
    fig, ax = plt.subplots(figsize=(8.6, 4.6))
    # Source: ISO 9276-1; Ph. Eur. 2.9.38 (logarithmic particle size abscissa)
    ax.set_xscale("log")
    ax.set_xlim(x_limits[0], x_limits[1])
    ax.set_ylim(0.0, y_top)
    ax.set_xlabel(x_label, fontsize=11, fontweight="bold")
    ax.set_ylabel(y_label, fontsize=11, fontweight="bold")
    ax.grid(True, which="both", linestyle="--", alpha=0.4)
    ax.set_axisbelow(True)
    ax.set_title(title, fontsize=13, fontweight="bold")
    fig.tight_layout()
    return fig, ax


# Draws dashed vertical lines at D10, D50 and D90.
def draw_quantile_lines(ax, metrics: dict, quantile_lines: bool) -> list[tuple[float, str, float]]:
    """
    Draws a dashed vertical line at D10, D50 and D90 and, if `quantile_lines` is set,
    a dotted horizontal line at 10, 50 and 90 %.
    Returns the three quantiles as (percent, name, size in µm).
    """
    # Source: ISO 9276-1; Ph. Eur. 2.9.38; USP <429> (characteristic quantiles at 10%, 50%, 90%)
    quantiles = [
        (10.0, "D10", metrics["D10_um"]),
        (50.0, "D50", metrics["D50_um"]),
        (90.0, "D90", metrics["D90_um"]),
    ]
    for percent, _name, size in quantiles:
        if quantile_lines:
            ax.axhline(percent, color="gray", linestyle=":", alpha=0.6)
        ax.axvline(size, color=D_COLOR, linestyle="--", linewidth=1.6)
    return quantiles


# The next functions look for places where the labels do not hide anything.
# Here: find many points on the lines that are already drawn.
def sample_line_points(ax) -> np.ndarray:
    """
    Returns many points (in pixels) along every line of the axes.
    A label that covers few of these points hides little of the drawing.
    """
    pieces = []
    for line in ax.lines:
        pixels = line.get_transform().transform(line.get_xydata())
        for start, end in zip(pixels[:-1], pixels[1:]):
            pieces.append(np.linspace(start, end, 60))  # 60 points per straight piece
    return np.vstack(pieces)


# OUTPUT: area shared by two rectangles (0 = no overlap).
def overlap_area(box_a, box_b) -> float:
    """Area [pixels²] that two rectangles share; 0.0 when they do not touch."""
    width = min(box_a.x1, box_b.x1) - max(box_a.x0, box_b.x0)
    height = min(box_a.y1, box_b.y1) - max(box_a.y0, box_b.y0)
    return float(max(width, 0.0) * max(height, 0.0))


# OUTPUT: list of possible places for a label.
def label_spots(heights: list[float]) -> list[tuple]:
    """
    Lists the places a label may take: at each height, right or left of the
    marker line and above or below the height (6 points away each).
    One place is (height, x shift, horizontal anchor, y shift, vertical anchor).
    """
    spots = []
    for height in heights:
        for x_shift, horizontal in ((6.0, "left"), (-6.0, "right")):
            for y_shift, vertical in ((6.0, "bottom"), (-6.0, "top")):
                spots.append((height, x_shift, horizontal, y_shift, vertical))
    return spots


# Moves a label to a place as a trial.
def move_label(label, renderer, size: float, spot: tuple):
    """Moves a label to one place and returns the rectangle it then covers (3 pixels margin)."""
    height, x_shift, horizontal, y_shift, vertical = spot
    label.xy = (size, height)
    label.set(position=(x_shift, y_shift), ha=horizontal, va=vertical)
    return label.get_window_extent(renderer).padded(3.0)


# OUTPUT: "penalty points" of a place; the more is hidden, the higher.
def label_penalty(box, obstacles: dict) -> float:
    """
    Rates one label position: the higher the number, the more the label hides.
    Covering a line point costs 1, covering bars up to 50, touching another
    label or leaving the plot area 1000 each.
    """
    penalty = float(box.count_contains(obstacles["line_points"]))

    shared_with_bars = 0.0
    for bar_box in obstacles["bar_boxes"]:
        shared_with_bars += overlap_area(box, bar_box)
    penalty += 50.0 * shared_with_bars / float(box.width * box.height)

    label_boxes = obstacles["label_boxes"]
    if label_boxes and box.count_overlaps(label_boxes) > 0:
        penalty += 1000.0

    axes_box = obstacles["axes_box"]
    if not (axes_box.contains(box.x0, box.y0) and axes_box.contains(box.x1, box.y1)):
        penalty += 1000.0
    return penalty


# Adds lines and labels "D50 = ... µm" and picks the place with the fewest penalty points.
def mark_quantiles(ax, metrics: dict, quantile_lines: bool = False) -> None:
    """
    Marks D10, D50 and D90 in a plot: a dashed line and a label "D50 = ... µm" each.
    Every label is tried at several places and stays where it hides least.
    """
    quantiles = draw_quantile_lines(ax, metrics, quantile_lines)

    # Sizes in pixels are only known after the figure has been drawn once
    ax.figure.canvas.draw()
    renderer = ax.figure.canvas.get_renderer()
    obstacles = {
        "axes_box": ax.get_window_extent(renderer),
        "line_points": sample_line_points(ax),
        "bar_boxes": [bar.get_window_extent(renderer) for bar in ax.patches],
        "label_boxes": [],
    }

    y_bottom, y_top = ax.get_ylim()
    y_span = y_top - y_bottom
    for percent, name, size in quantiles:
        # Heights to try along the marker line, from top to bottom
        heights = [y_bottom + y_span * fraction for fraction in (0.90, 0.75, 0.60, 0.45, 0.30, 0.15)]
        if quantile_lines and y_bottom < percent < y_top:
            heights.insert(0, percent)  # first choice: where the curve crosses the marker line

        label = ax.annotate(
            f"{name} = {size:.1f} µm",
            xy=(size, heights[0]),
            xytext=(0, 0),
            textcoords="offset points",
            fontsize=9,
            fontweight="bold",
            color=D_COLOR,
            bbox=dict(facecolor="white", edgecolor="none", alpha=0.82, pad=1.5),
        )

        best_spot = None
        best_penalty = None
        for spot in label_spots(heights):
            penalty = label_penalty(move_label(label, renderer, size, spot), obstacles)
            if best_penalty is None or penalty < best_penalty:
                best_spot = spot
                best_penalty = penalty
        obstacles["label_boxes"].append(move_label(label, renderer, size, best_spot))


# =============================================================================
# Single plots: cumulative curve Q3 and density histogram q3
# =============================================================================

# ===== DRAW THE CUMULATIVE CURVE Q3 =====
# INPUT: table and key figures from sieve.py. OUTPUT: chart (figure).
# MEANING: The curve shows what % of the mass is finer than a given size.
def plot_q3_cumulative(table, metrics: dict, plot_color: str = PLOT_COLOR):
    """
    Draws the cumulative curve Q3 [%] over the sieve size [µm] (Ph. Eur. 2.9.38, ISO 9276-1)
    with D10, D50 and D90 marked. Returns the figure.
    """
    # Exclude pan (0 µm) on logarithmic abscissa and sort ascending by aperture
    # Source: ISO 9276-1 (log10(0) is undefined; plot measured positive sieve apertures ascending)
    sieves = table[table["Mesh size [µm]"] > 0.0].sort_values("Mesh size [µm]")
    sizes = sieves["Mesh size [µm]"].to_numpy(dtype=float)
    q3_values = sieves["Q3 (undersize) [%]"].to_numpy(dtype=float)

    finest = float(sizes.min())
    coarsest = float(sizes.max())
    x_max_um = metrics["x_max_um"]

    # The axis shows at least 50 ... 2500 µm and leaves some room on both sides of the data
    x_limits = (min(50.0, finest * 0.6), max(2500.0, max(coarsest, x_max_um) * 1.25))

    fig, ax = new_plot(
        title=r"Cumulative Size Distribution $Q_3$ (Ph. Eur. 2.9.38)",
        x_label=r"Particle Size Aperture ($x$) [µm] (log scale)",
        y_label=r"Cumulative Distribution ($Q_3$) [%]",
        x_limits=x_limits,
        y_top=105.0,  # a little room above 100 %
    )

    ax.plot(
        sizes,
        q3_values,
        color=plot_color,
        marker="o",
        linewidth=2.4,
        markersize=6.5,
    )

    # Dashed extension to assumed upper particle size boundary (x_max_um, 100%)
    # Source: ISO 9276-1 (closure of cumulative undersize curve at Q3(x_max) = 100%)
    if x_max_um > coarsest:
        ax.plot(
            [coarsest, x_max_um],
            [float(q3_values[-1]), 100.0],
            color=plot_color,
            linestyle="--",
            linewidth=1.8,
            marker="o",
            markersize=5.0,
            alpha=0.75,
        )

    mark_quantiles(ax, metrics, quantile_lines=True)
    return fig


# ===== DRAW THE DENSITY DISTRIBUTION q3 =====
# INPUT: as above. OUTPUT: bar chart with one bar per size class.
# MEANING: The highest bar shows the size class with the most mass per µm.
def plot_q3_density(table, metrics: dict, plot_color: str = PLOT_COLOR):
    """
    Draws the density distribution q3 [%/µm] as one bar per size class (ISO 9276-1)
    with D10, D50 and D90 marked. Returns the figure.
    """
    lower = table["Mesh size [µm]"].to_numpy(dtype=float)
    # Source: ISO 9276-1 (upper interval boundary = lower aperture + class width dx)
    upper = lower + table["Class width dx [µm]"].to_numpy(dtype=float)
    q3_values = table["q3 [%/µm]"].to_numpy(dtype=float)

    # The class of the pan starts at 0 µm, which a logarithmic axis cannot show:
    # its bar starts at the left edge of the plot instead
    x_left = min(50.0, float(lower[lower > 0.0].min()) * 0.6)
    lower_drawn = np.maximum(lower, x_left)
    x_right = max(2500.0, float(upper.max()) * 1.25)

    fig, ax = new_plot(
        title=r"Density Size Distribution $q_3$ (ISO 9276-1)",
        x_label=r"Particle Size ($x$) [µm] (log scale)",
        y_label=r"Density Distribution ($q_3$) [%/µm]",
        x_limits=(x_left, x_right),
        y_top=float(q3_values.max()) * 1.25,  # a quarter of room above the tallest bar
    )

    ax.bar(
        lower_drawn,
        q3_values,
        width=np.maximum(upper - lower_drawn, 0.0),
        align="edge",
        color=plot_color,
        edgecolor=BAR_EDGE_COLOR,
        alpha=0.88,
    )

    mark_quantiles(ax, metrics, quantile_lines=False)
    return fig


# =============================================================================
# From a figure to a PNG file
# =============================================================================

# ===== FROM THE CHART TO THE PICTURE FILE =====
# Closes all open charts so that the memory does not fill up.
def close_all_figures() -> None:
    """Closes every open figure, so an interrupted calculation leaves none behind in memory."""
    plt.close("all")


# OUTPUT: picture as text (base64) for the JSON answer to the browser.
def figure_to_base64_png(fig) -> str:
    """Returns the figure as a PNG picture in base64 text (for the web page) and closes it."""
    buffer = io.BytesIO()
    try:
        fig.savefig(buffer, format="png", dpi=SCREEN_DPI)
        return base64.b64encode(buffer.getvalue()).decode("ascii")
    finally:
        plt.close(fig)


# Protects the character $, because Matplotlib would read text between two $ as a formula.
def escape_dollar(text: str) -> str:
    """Puts a backslash before every $, because Matplotlib reads text between two $ as a formula."""
    return str(text).replace("$", r"\$")


# OUTPUT: PNG for the report with the metadata inside the picture.
def png_with_metadata(fig, lines: list[str], title: str) -> bytes:
    """
    Returns the figure as PNG bytes for a report and closes it. The metadata
    lines are printed in small type below the plot and are also stored as text
    tags inside the PNG file.
    """
    wrapped = []
    for line in lines:
        wrapped.extend(textwrap.wrap(line, 150))

    # The figure grows downwards by the height of the footer [inch]
    width, height = fig.get_size_inches()
    footer_height = 0.14 * len(wrapped) + 0.12
    try:
        fig.set_size_inches(width, height + footer_height)
        fig.tight_layout(rect=(0.0, footer_height / (height + footer_height), 1.0, 1.0))
        fig.text(
            0.01,
            0.006,
            escape_dollar("\n".join(wrapped)),  # user text is printed as typed, not read as a formula
            fontsize=6.3,
            color=FOOTER_COLOR,
            va="bottom",
            ha="left",
            family="monospace",
        )
        # PNG text tags may only hold plain ASCII letters: µ and ° become "?"
        description = " | ".join(lines).encode("ascii", "replace").decode("ascii")
        buffer = io.BytesIO()
        fig.savefig(
            buffer,
            format="png",
            dpi=REPORT_DPI,
            metadata={"Title": str(title), "Software": TOOL_VERSION, "Description": description},
        )
        return buffer.getvalue()
    finally:
        plt.close(fig)


# OUTPUT: (entry for the page, PNG for the ZIP file).
def chart_payload(title: str, filename: str, fig, lines: list[str], batch: str | None = None) -> tuple[dict, bytes]:
    """
    Turns a figure into (entry for the web page, PNG bytes for the ZIP file).
    `batch` is the name of the batch the chart belongs to, None for a chart of all batches.
    """
    png_bytes = png_with_metadata(fig, lines, title)
    chart = {
        "title": title,
        "filename": filename,
        "batch": batch,
        "png": base64.b64encode(png_bytes).decode("ascii"),
    }
    return chart, png_bytes


# =============================================================================
# Box with the key figures of one batch
# =============================================================================

# ===== SMALL BOX WITH THE KEY FIGURES =====
# Writes lines of text into a white box in one corner of the chart.
def corner_box(ax, lines: list[str], location: str = "lower right") -> None:
    """Writes the lines into a small white box at one place of `CORNER_BOX_PLACES`."""
    x_position, y_position, horizontal, vertical = CORNER_BOX_PLACES[location]
    ax.text(
        x_position,
        y_position,
        escape_dollar("\n".join(lines)),
        transform=ax.transAxes,
        ha=horizontal,
        va=vertical,
        multialignment="left",
        fontsize=8.2,
        color=COMPARE_INK,
        linespacing=1.45,
        zorder=10,
        family="DejaVu Sans",
        bbox=dict(
            boxstyle="round,pad=0.55,rounding_size=0.5",
            facecolor=WHITE,
            edgecolor=COMPARE_BOX_EDGE,
            linewidth=0.9,
            alpha=0.95,
        ),
    )


# OUTPUT: lines for the box (D10, D50, D90, span; balance and flow values if available).
def key_lines(metrics: dict, balance: dict | None = None, flow: dict | None = None) -> list[str]:
    """
    Returns the text lines of the corner box: D10, D50, D90 and relative span,
    plus recovery and flowability when they were measured.
    """
    lines = [
        f"D10  {metrics['D10_um']:.0f} µm",
        f"D50  {metrics['D50_um']:.0f} µm",
        f"D90  {metrics['D90_um']:.0f} µm",
        f"Rel. span  {metrics['relative_span']:.2f}",
    ]
    if balance is not None:
        lines.append(f"Recovery  {balance['recovery_pct']:.1f} %")
    if flow:
        if "carr" in flow:
            lines.append(f"Carr  {flow['carr']:.1f} %  |  HR  {flow['hausner']:.2f}")
        if "aor" in flow:
            lines.append(f"AoR  {flow['aor']:.0f}°")
    return lines


# Draws a single chart and puts the box into it.
def single_with_box(plot_function, batch: dict, location: str):
    """
    Draws a single plot (`plot_q3_cumulative` or `plot_q3_density`) of one batch
    in the colour of the batch and adds the box with its key figures.
    """
    fig = plot_function(batch["table"], batch["metrics"], plot_color=batch["color"])
    corner_box(fig.axes[0], key_lines(batch["metrics"], batch["balance"], batch["flow"]), location)
    return fig


# =============================================================================
# Comparison plots: shared helpers
# =============================================================================

# ===== HELPERS FOR COMPARISON CHARTS (TAB 2) =====
# OUTPUT: colour of batch number index.
def compare_color(index: int) -> str:
    """Colour of batch number `index` (0 = first batch)."""
    return COMPARE_COLORS[index % len(COMPARE_COLORS)]


# OUTPUT: symbol of batch number index.
def compare_marker(index: int) -> str:
    """Marker shape of batch number `index` (0 = first batch)."""
    return COMPARE_MARKERS[index % len(COMPARE_MARKERS)]


# The same look for all comparison charts.
def style_compare_axes(ax) -> None:
    """Gives comparison axes their look: no frame at the top and right, light grey grid."""
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(COMPARE_AXIS)
    ax.tick_params(colors=COMPARE_INK_SOFT, labelsize=9, length=3)
    ax.grid(True, which="major", color=COMPARE_GRID, linewidth=0.9)
    ax.grid(True, which="minor", color=COMPARE_GRID, linewidth=0.4, alpha=0.6)
    ax.set_axisbelow(True)
    ax.set_facecolor(WHITE)


# OUTPUT: empty comparison chart with title and axes.
def compare_figure(title: str, subtitle: str, x_label: str, y_label: str, y_top: float, x_limits=None):
    """
    Creates an empty comparison figure with a y axis from 0 to y_top. With
    `x_limits` (lowest, highest size) the x axis is a logarithmic size axis.
    Returns (figure, axes).
    """
    fig, ax = plt.subplots(figsize=(9.2, 5.0))
    fig.patch.set_facecolor(WHITE)
    if x_limits is not None:
        # Source: ISO 9276-1; Ph. Eur. 2.9.38 (logarithmic particle size abscissa)
        ax.set_xscale("log")
        ax.set_xlim(x_limits[0], x_limits[1])
    ax.set_ylim(0.0, y_top)
    ax.set_xlabel(x_label, fontsize=10.5, color=COMPARE_INK_SOFT, labelpad=6)
    ax.set_ylabel(y_label, fontsize=10.5, color=COMPARE_INK_SOFT, labelpad=6)
    fig.suptitle(title, x=0.012, y=0.985, ha="left", fontsize=14, fontweight="bold", color=COMPARE_INK)
    ax.set_title(subtitle, loc="left", fontsize=9, color=COMPARE_INK_SOFT, pad=8)
    style_compare_axes(ax)
    return fig, ax


# OUTPUT: smallest and largest particle size, so that all batches fit on the axis.
def compare_x_range(batches: list[dict]) -> tuple[float, float]:
    """Returns the size axis limits (lowest, highest) [µm] that fit every batch."""
    finest_sieve = min(size for batch in batches for size in batch["mesh"] if size > 0.0)
    largest_x_max = max(batch["metrics"]["x_max_um"] for batch in batches)
    # At least 50 ... 2500 µm, with some room on both sides of the data
    return min(50.0, finest_sieve * 0.6), max(2500.0, largest_x_max * 1.25)


# OUTPUT: text in the legend: name of the batch and D50.
def legend_label(batch: dict) -> str:
    """Legend text of one batch: its name and its D50."""
    return escape_dollar(f"{batch['name']}  (D50 {batch['metrics']['D50_um']:.0f} µm)")


# OUTPUT: lower and upper limits of the size classes of a batch.
def size_classes(batch: dict) -> tuple:
    """
    Returns (lower limits, upper limits, table) of the size classes of a batch,
    from the pan upwards. The table is the batch table sorted the same way.
    """
    ascending = batch["table"].sort_values("Mesh size [µm]")
    lower = ascending["Mesh size [µm]"].to_numpy(dtype=float)
    upper = lower + ascending["Class width dx [µm]"].to_numpy(dtype=float)
    return lower, upper, ascending


# OUTPUT: class names such as "<63" or "63-125".
def class_labels(batch: dict) -> list[str]:
    """Names the size classes of a batch from the pan upwards, e.g. "<63", "63-125"."""
    lower, upper, _table = size_classes(batch)
    labels = []
    for low, high in zip(lower, upper):
        labels.append(f"{low:g}-{high:g}" if low > 0.0 else f"<{high:g}")
    return labels


# =============================================================================
# Comparison plots: cumulative curves Q3
# =============================================================================

# ===== Q3 CURVES OF ALL BATCHES IN ONE CHART =====
# Draws one batch and marks its D50 on the 50 % line.
def draw_q3_curve(ax, batch: dict, index: int) -> None:
    """Draws the Q3 curve of one batch and a large dot at its D50 on the 50 % line."""
    color = compare_color(index)
    sieves = batch["table"][batch["table"]["Mesh size [µm]"] > 0.0].sort_values("Mesh size [µm]")
    sizes = list(sieves["Mesh size [µm]"]) + [batch["metrics"]["x_max_um"]]
    q3_values = list(sieves["Q3 (undersize) [%]"]) + [100.0]
    ax.plot(
        sizes,
        q3_values,
        color=color,
        marker=compare_marker(index),
        markersize=5.5,
        markeredgecolor=WHITE,
        markeredgewidth=1.0,
        linewidth=2.2,
        solid_capstyle="round",
        zorder=3 + index,
        label=legend_label(batch),
    )
    ax.plot(
        [batch["metrics"]["D50_um"]],
        [50.0],
        marker="o",
        markersize=9,
        markerfacecolor=color,
        markeredgecolor=WHITE,
        markeredgewidth=2.0,
        zorder=20,
        linestyle="none",
    )


# OUTPUT: comparison chart. A curve further to the left = finer powder.
def combined_q3(batches: list[dict]):
    """Draws the cumulative curves Q3 of all batches in one figure. Returns the figure."""
    fig, ax = compare_figure(
        "Cumulative size distribution Q₃ - batch comparison",
        "Dots on the 50 % line mark each batch's D50",
        "Sieve aperture x [µm] (log scale)",
        "Cumulative undersize Q₃ [%]",
        105.0,
        x_limits=compare_x_range(batches),
    )
    # Source: Ph. Eur. 2.9.38 / ISO 9276-1 — 50% cumulative undersize median line (D50)
    ax.axhline(50.0, color=COMPARE_AXIS, linestyle=":", linewidth=1.0, zorder=1)
    for index, batch in enumerate(batches):
        draw_q3_curve(ax, batch, index)
    legend = ax.legend(
        fontsize=8.5,
        loc="upper left",
        frameon=True,
        facecolor=WHITE,
        edgecolor=COMPARE_BOX_EDGE,
        framealpha=0.95,
        borderpad=0.8,
        labelspacing=0.55,
        title="Batch",
        title_fontsize=8.5,
    )
    legend._legend_box.align = "left"  # legend title above the left edge of the entries
    if len(batches) == 1:
        only = batches[0]
        corner_box(ax, key_lines(only["metrics"], only["balance"], only["flow"]), "lower right")
    return fig


# =============================================================================
# Comparison plots: distribution over the size classes (two styles)
# =============================================================================

# ===== DISTRIBUTION OVER THE SIZE CLASSES (TWO STYLES) =====
# Chooses between "grouped" (bars side by side) and "panels" (one panel per batch).
def combined_density(batches: list[dict], style: str = "grouped"):
    """
    Draws how the powder mass of every batch is spread over the size classes.

    style "grouped"   bars side by side per size class (mass share dQ3 [%]);
                      only possible when all batches used the same sieves
    style "panels"    one density histogram q3 [%/µm] per batch, one below the other
    """
    if style == "grouped":
        return density_grouped(batches)
    return density_panels(batches)


# Bars of all batches side by side, mass share per size class in %.
def density_grouped(batches: list[dict]):
    """Draws the mass share per size class [%] with the bars of all batches side by side."""
    labels = class_labels(batches[0])
    class_positions = np.arange(len(labels))
    bar_width = 0.82 / len(batches)
    highest_share = max(float(batch["table"]["dQ3 [%]"].max()) for batch in batches)

    # Source: ISO 9276-1, Section 4.1 — differential mass fraction dQ3 [%] per size class
    fig, ax = compare_figure(
        "Mass share per size class - batch comparison",
        "Bars side by side per sieve class (no overlap); share of the sample mass in each class",
        "Size class [µm]",
        "Mass share per class [%]",
        highest_share * 1.2,
    )
    ax.grid(False, axis="x")
    for index, batch in enumerate(batches):
        _lower, _upper, ascending = size_classes(batch)
        ax.bar(
            class_positions - 0.41 + bar_width * (index + 0.5),
            ascending["dQ3 [%]"].to_numpy(dtype=float),
            width=bar_width * 0.92,
            color=compare_color(index),
            edgecolor=WHITE,
            linewidth=1.0,
            label=legend_label(batch),
            zorder=3,
        )
    ax.set_xticks(class_positions)
    many_classes = len(labels) > 6  # long rows of labels are turned so they do not overlap
    ax.set_xticklabels(labels, rotation=30 if many_classes else 0, ha="right" if many_classes else "center")
    ax.set_xlim(-0.6, len(labels) - 0.4)
    ax.legend(
        fontsize=8.5,
        loc="upper right",
        frameon=True,
        facecolor=WHITE,
        edgecolor=COMPARE_BOX_EDGE,
        framealpha=0.95,
        title="Batch",
        title_fontsize=8.5,
    )
    return fig


# Draws the panel of one batch.
def draw_density_panel(ax, batch: dict, index: int, x_limits: tuple[float, float], y_top: float) -> None:
    """Draws the density histogram q3 of one batch into its panel, with a dashed line at D50."""
    lower, upper, ascending = size_classes(batch)
    lower_drawn = np.maximum(lower, x_limits[0])  # the pan class starts at the left edge of the plot
    ax.set_xscale("log")
    ax.set_xlim(x_limits[0], x_limits[1])
    ax.set_ylim(0.0, y_top)
    ax.bar(
        lower_drawn,
        ascending["q3 [%/µm]"].to_numpy(dtype=float),
        width=np.maximum(upper - lower_drawn, 0.0),
        align="edge",
        color=compare_color(index),
        edgecolor=WHITE,
        linewidth=0.8,
        zorder=3,
    )
    d50 = batch["metrics"]["D50_um"]
    ax.axvline(d50, color=COMPARE_INK_SOFT, linestyle="--", linewidth=1.0, zorder=4)
    ax.text(
        0.01,
        0.9,
        escape_dollar(f"{batch['name']}  |  D50 {d50:.0f} µm"),
        transform=ax.transAxes,
        fontsize=9,
        fontweight="bold",
        color=COMPARE_INK,
        va="top",
    )
    style_compare_axes(ax)


# One panel per batch, all with the same axes, so that they can be compared directly.
def density_panels(batches: list[dict]):
    """Draws one density histogram q3 [%/µm] per batch, all with the same axes."""
    x_limits = compare_x_range(batches)
    highest_density = max(float(batch["table"]["q3 [%/µm]"].max()) for batch in batches)
    y_top = highest_density * 1.25

    # Source: ISO 9276-1, Eq. 5 — density distribution q3(x) = dQ3 / dx [%/µm] on shared log abscissa
    count = len(batches)
    fig, axes = plt.subplots(count, 1, figsize=(9.2, max(3.2, 1.9 * count + 0.9)), sharex=True)
    axes = np.atleast_1d(axes)  # with one batch pyplot returns a single axes instead of a list
    fig.patch.set_facecolor(WHITE)
    fig.suptitle(
        "Density distribution q₃ - one panel per batch (same axes)",
        x=0.012,
        y=0.995,
        ha="left",
        fontsize=14,
        fontweight="bold",
        color=COMPARE_INK,
    )
    for index, (batch, ax) in enumerate(zip(batches, axes)):
        draw_density_panel(ax, batch, index, x_limits, y_top)
    axes[-1].set_xlabel("Particle size x [µm] (log scale)", fontsize=10.5, color=COMPARE_INK_SOFT)
    fig.supylabel("Density q₃ [%/µm]", fontsize=10.5, color=COMPARE_INK_SOFT)
    fig.tight_layout(rect=(0.0, 0.0, 1.0, 0.965))
    return fig


# =============================================================================
# Comparison plots: flowability
# =============================================================================

# ===== COMPARE THE FLOWABILITY OF ALL BATCHES =====
# Draws one panel (Carr, Hausner or angle) with the zone "Good" or better.
def draw_flow_panel(ax, spec: tuple, batches: list[dict], names: list[str]) -> None:
    """
    Draws one flowability measure (one entry of COMPARE_FLOW_SPECS) as a
    horizontal bar per batch, the first batch at the top. `names` are the
    batch names written at the y axis; an empty list writes none.
    """
    key, title, unit, good_limit = spec
    values = [batch["flow"].get(key) for batch in batches]  # None: not measured for this batch
    measured = [value for value in values if value is not None]
    y_positions = np.arange(len(batches))[::-1]

    # Source: Ph. Eur. 2.9.36 — Hausner Ratio physical lower bound is 1.0; CI and AoR start at 0.0
    lowest = 1.0 if key == "hausner" else 0.0
    highest = max(measured + [good_limit]) * 1.25
    ax.set_xlim(lowest, highest)
    # Source: Ph. Eur. 2.9.36 Tables 2.9.36.-1 & 2.9.36.-2 — Good-or-better shaded zone
    ax.axvspan(lowest, good_limit, color=GOOD_ZONE_COLOR, alpha=0.10, zorder=1, linewidth=0)
    ax.set_ylim(-0.6, len(batches) - 0.4)
    ax.text(
        lowest + (highest - lowest) * 0.01,
        0.985,
        "shaded = good flow or better",
        transform=ax.get_xaxis_transform(),
        fontsize=7.2,
        color=COMPARE_INK_SOFT,
        ha="left",
        va="top",
        zorder=5,
    )
    for index, (y_position, value) in enumerate(zip(y_positions, values)):
        if value is None:
            ax.text(
                lowest + (highest - lowest) * 0.02, y_position, "n/a",
                va="center", fontsize=8.5, color=COMPARE_INK_SOFT,
            )
            continue
        ax.barh(
            y_position,
            value - lowest,
            left=lowest,
            height=0.62,
            color=compare_color(index),
            edgecolor=WHITE,
            zorder=3,
        )
        ax.text(
            value + (highest - lowest) * 0.015, y_position, f"{value:.2f}{unit}",
            va="center", fontsize=8.5, color=COMPARE_INK,
        )
    ax.set_yticks(y_positions)
    ax.set_yticklabels(names, fontsize=9, color=COMPARE_INK)
    ax.set_title(f"{title} [{unit}]" if unit else title, loc="left", fontsize=10, color=COMPARE_INK_SOFT, pad=8)
    style_compare_axes(ax)
    ax.grid(False, axis="y")


# OUTPUT: chart with up to three panels for all batches with flow values.
def flow_chart(batches: list[dict]):
    """
    Draws Carr index, Hausner ratio and angle of repose of all batches as bars,
    one panel per measure that at least one batch has (Ph. Eur. 2.9.36).
    At least one batch must have flowability results. Returns the figure.
    """
    specs = []
    for spec in COMPARE_FLOW_SPECS:
        if any(spec[0] in batch["flow"] for batch in batches):
            specs.append(spec)

    fig, axes = plt.subplots(1, len(specs), figsize=(4.2 * len(specs) + 1.0, 0.55 * len(batches) + 2.6))
    axes = np.atleast_1d(axes)  # with one measure pyplot returns a single axes instead of a list
    fig.patch.set_facecolor(WHITE)
    fig.suptitle(
        "Flowability comparison (Ph. Eur. 2.9.36)",
        x=0.012,
        y=0.985,
        ha="left",
        fontsize=14,
        fontweight="bold",
        color=COMPARE_INK,
    )
    names = [escape_dollar(batch["name"]) for batch in batches]
    for position, (ax, spec) in enumerate(zip(axes, specs)):
        # The batch names are written only once, at the leftmost panel
        draw_flow_panel(ax, spec, batches, names if position == 0 else [])
    fig.tight_layout(rect=(0.0, 0.0, 1.0, 0.94))
    return fig
