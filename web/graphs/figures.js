// ===== INTERACTIVE GRAPHS 3/9: TURN DATA INTO A CHART =====
// WHAT: Translates the data from Python into a description that Plotly can draw.
// Trace = one drawn data series (curve or bars), layout = axes, title, legend.
// USED BY: graph.js (display) and export.js (files).
// MAIN FUNCTIONS: buildFigure(), buildQ3(), buildDensity(), buildFlow().
/* =============================================================================
 * Group 5 — Interactive graphs, part 3 of 9: Figure building (figures.js)
 *
 * Pure functions that turn datasets + style + session state into a Plotly figure
 * (cumulative Q3, density q3, grouped mass shares, quantile comparison, difference to the
 * reference batch, flowability), plus annotations, legend layout and log-axis ticks.
 *
 * How the graph files work together (the same pattern in every file):
 *   - Each file is wrapped in (function () { ... })(); so its names stay private.
 *   - A name that another file needs is listed at the bottom as "G5.name = name;".
 *     G5 is the shared internal object (window.G5, created in core.js).
 *   - A name that comes from another file is written "G5.name" (for example G5.esc(...)).
 *   - Values that are replaced while the page runs (G5.STYLES, G5.PREFS, G5.syncing,
 *     G5.activeGraph) are always read and written as "G5.name", never copied into a
 *     local variable, so every file sees the current value.
 *   - window.G5Graphs is the public object used by app.js.
 * Load order in index.html (fixed, after /vendor/plotly.min.js, before /app.js):
 *   core.js, style.js, figures.js, graph.js, graph-interaction.js,
 *   graph-inspector.js, export.js, drawer.js, api.js
 * ========================================================================== */
(function () {
  "use strict";

  /* ------------------------------------------------------------------------
   * Figure building (pure: datasets + style + session state -> Plotly figure)
   * ---------------------------------------------------------------------- */
  // The legend name of a batch when the user has not typed one in the Edit Graph drawer
  function defaultSeriesName(ctx, dataset) {
    if (G5.isMulti(ctx)) {
      return dataset.name;
    }
    if (ctx.kind === "q3") {
      return "Q₃ at sieve apertures (measured)";
    }
    if (ctx.kind === "q3d") {
      return "q₃ per size class";
    }
    return dataset.name;
  }

  // The legend name of a batch: the name typed by the user, otherwise the default name
  function seriesName(ctx, dataset) {
    const series = ctx.style.series[dataset.key];
    if (series && typeof series.name === "string" && series.name.trim()) {
      return series.name;
    }
    return defaultSeriesName(ctx, dataset);
  }

  // Opacity of a batch: dimmed when another batch is highlighted (Series tab), otherwise "base"
  function seriesOpacity(ctx, key, base) {
    const highlight = ctx.style.highlight;
    if (highlight && highlight.key && ctx.style.series[highlight.key] && highlight.key !== key) {
      return base * G5.clamp(G5.num(highlight.dim, 0.2), 0.02, 1);
    }
    return base;
  }

  // Position of a batch in the legend: batches sorted by the user come first, in their order
  function legendRank(ctx, key, index) {
    const position = (ctx.style.legend.order || []).indexOf(key);
    return position >= 0 ? 10 + position : 100 + index;
  }

  // Plotly marker settings of a batch; sizeBoost makes the markers a little larger
  function markerObj(series, sizeBoost) {
    const markerColor = series.markerColor || series.color;
    return {
      symbol: series.symbol,
      size: series.showMarkers ? series.markerSize + (sizeBoost || 0) : 0,
      color: markerColor,
      line: { color: series.markerLineColor || markerColor, width: series.markerLineWidth }
    };
  }

  // Plotly drawing mode of a batch: lines, markers, both or nothing
  function lineMode(series) {
    if (series.showLines && series.showMarkers) {
      return "lines+markers";
    }
    if (series.showLines) {
      return "lines";
    }
    if (series.showMarkers) {
      return "markers";
    }
    return "none";
  }

  // Plotly font settings (bold and italic are given as true/false)
  function fontObj(family, size, color, bold, italic) {
    return {
      family: family, size: size, color: color, weight: bold ? 700 : 400, style: italic ? "italic" : "normal"
    };
  }

  // Application default ranges (identical to the original Matplotlib figures)
  // Returns [lowest, highest] particle size in µm that the size axis shows by default
  function sizeLimits(datasets) {
    const positiveSizes = [];
    const upperLimits = [];
    datasets.forEach(function (dataset) {
      dataset.points.forEach(function (point) {
        if (point.kind === "measured" && point.x > 0) {
          positiveSizes.push(point.x);
        }
      });
      dataset.classes.forEach(function (sizeClass) {
        if (sizeClass.lower > 0) {
          positiveSizes.push(sizeClass.lower);
        }
      });
      upperLimits.push(dataset.x_max_um);
    });
    // Start just below the smallest measured aperture (0.8x) and end just above x_max (1.15x),
    // so the curve fills the plot instead of leaving empty decades on either side.
    const lo = (positiveSizes.length ? Math.min.apply(null, positiveSizes) : 50) * 0.8;
    const validUpper = upperLimits.filter(function (v) {
      return isFinite(v) && v > 0;
    });
    let hi = (validUpper.length ? Math.max.apply(null, validUpper) : 2500) * 1.15;
    if (!(hi > lo)) {
      hi = lo * 10;
    }
    return [lo, hi];
  }

  // Range of one axis: the default range, or the minimum/maximum typed in the Axes tab.
  // A logarithmic axis gets the range as powers of ten (that is what Plotly expects).
  function axisRange(axisStyle, defLo, defHi, logAxis) {
    let lo = defLo;
    let hi = defHi;
    if (!axisStyle.auto) {
      const userMin = G5.num(axisStyle.min, NaN);
      const userMax = G5.num(axisStyle.max, NaN);
      if (isFinite(userMin) && (!logAxis || userMin > 0)) {
        lo = userMin;
      }
      if (isFinite(userMax) && (!logAxis || userMax > 0)) {
        hi = userMax;
      }
      if (!(hi > lo)) {
        lo = defLo;
        hi = defHi;
      }
    }
    return logAxis ? [G5.log10(lo), G5.log10(hi)] : [lo, hi];
  }

  // Default [lowest, highest] particle size of the x-axis; a linear axis starts at 0 µm
  function sizeAxisDefaults(ctx) {
    const limits = sizeLimits(ctx.datasets);
    const logAxis = ctx.style.axes.x.type === "log";
    return logAxis ? limits : [0, limits[1]];
  }

  // Left display bound (µm) used to clip the 0 µm pan class on a logarithmic axis (display only)
  function panClipBound(ctx) {
    const axisStyle = ctx.style.axes.x;
    const limits = sizeLimits(ctx.datasets);
    if (!axisStyle.auto) {
      const userMin = G5.num(axisStyle.min, NaN);
      if (isFinite(userMin) && userMin > 0) {
        return Math.min(userMin, limits[0]);
      }
    }
    return limits[0];
  }

  // Adds minor ticks, the number format and the tick spacing to a number axis (not for category axes)
  function applyTickSettings(ax, axisStyle, appearance, type, tickMode) {
    ax.minor = {
      ticks: axisStyle.minorTicks ? (tickMode || "outside") : "",
      ticklen: Math.max(2, Math.round(axisStyle.tickLen * 0.6)),
      tickcolor: axisStyle.lineColor,
      showgrid: !!axisStyle.minorGrid,
      gridcolor: G5.hexToRgba(appearance.gridColor, appearance.gridOpacity * 0.5),
      gridwidth: Math.max(0.4, appearance.gridWidth * 0.6),
      griddash: appearance.gridDash
    };
    const decimals = axisStyle.decimals === "" ? NaN : G5.num(axisStyle.decimals, NaN);
    if (axisStyle.sci) {
      ax.tickformat = "." + (isFinite(decimals) ? G5.clamp(Math.round(decimals), 0, 8) : 1) + "e";
    } else if (isFinite(decimals)) {
      ax.tickformat = "." + G5.clamp(Math.round(decimals), 0, 8) + "f";
    }
    if (axisStyle.dtick !== "") {
      const spacing = String(axisStyle.dtick).trim();
      if (/^D[12]$/.test(spacing) && type === "log") {
        ax.dtick = spacing;
      } else if (isFinite(G5.num(spacing, NaN)) && G5.num(spacing, 0) > 0) {
        ax.dtick = G5.num(spacing, 1);
      }
    }
  }

  // Sets the range of an axis: a fixed range, or automatic scaling (normal or reversed)
  function applyAxisRange(ax, type, opts) {
    if (opts.range && !opts.cat) {
      ax.range = opts.range.slice();
      // Linear axes never start below 0 (also when a negative minimum is typed in the Axes tab):
      // particle sizes, Q3, q3 densities and flow values are all non-negative quantities.
      if (type === "linear" && !opts.allowNegative && ax.range[0] < 0 && ax.range[1] > 0) {
        ax.range[0] = 0;
      }
      ax.autorange = false;
    } else if (opts.reversed) {
      ax.autorange = "reversed";
    } else {
      ax.autorange = true;
    }
    if (type === "linear" && !opts.allowNegative) {
      ax.rangemode = "nonnegative";   // autoscale never goes negative either
    }
    if (opts.allowNegative) {   // differences (ΔQ₃) can be negative
      ax.zeroline = false;
      ax.rangemode = "normal";
    }
  }

  // Builds an axis: linear, logarithmic or with names instead of numbers.
  // Builds the Plotly settings of one axis. which: "x" or "y" (which axis style to use);
  // opts: title, range, cat (category axis), reversed, allowNegative, noSpikes, domain, anchor ...
  function buildAxis(ctx, which, opts) {
    const style = ctx.style;
    const axisStyle = style.axes[which];
    const appearance = style.appearance;
    const text = style.text;
    const type = opts.cat ? "category" : (axisStyle.type === "log" ? "log" : "linear");
    const tickMode = axisStyle.ticks === "none" ? "" : axisStyle.ticks;
    const ax = {
      type: type,
      visible: axisStyle.show,
      showline: true,
      linecolor: axisStyle.lineColor,
      linewidth: axisStyle.lineWidth,
      mirror: axisStyle.box ? "ticks" : false,
      ticks: tickMode,
      ticklen: axisStyle.tickLen,
      tickcolor: axisStyle.lineColor,
      tickwidth: Math.max(1, axisStyle.lineWidth * 0.8),
      tickfont: { family: appearance.fontFamily, size: axisStyle.tickSize, color: axisStyle.tickColor },
      showgrid: axisStyle.grid,
      gridcolor: G5.hexToRgba(appearance.gridColor, appearance.gridOpacity),
      gridwidth: appearance.gridWidth,
      griddash: appearance.gridDash,
      zeroline: false,
      automargin: true,
      exponentformat: "none",
      layer: "above traces",
      title: {
        text: opts.title ? G5.rich(opts.title) : "",
        standoff: 8,
        font: fontObj(text.fontFamily, text.labelSize, text.labelColor, text.labelBold, text.labelItalic)
      }
    };
    if (axisStyle.tickAngle !== "" && isFinite(G5.num(axisStyle.tickAngle, NaN))) {
      ax.tickangle = G5.num(axisStyle.tickAngle, 0);
    }
    if (!opts.cat) {
      applyTickSettings(ax, axisStyle, appearance, type, tickMode);
    }
    applyAxisRange(ax, type, opts);
    if (ctx.state && ctx.state.spikes && !opts.noSpikes) {
      ax.showspikes = true;
      ax.spikemode = "across";
      ax.spikesnap = "cursor";
      ax.spikethickness = 1;
      ax.spikedash = "dot";
      ax.spikecolor = appearance.fontColor;
    }
    if (opts.domain) {
      ax.domain = opts.domain;
    }
    if (opts.anchor) {
      ax.anchor = opts.anchor;
    }
    if (opts.matches) {
      ax.matches = opts.matches;
    }
    if (opts.showticklabels === false) {
      ax.showticklabels = false;
    }
    return ax;
  }

  // Axis title: the text typed by the user, otherwise the default (with a note on a log size axis)
  function autoLabel(ctx, which, defaultLabel) {
    const text = ctx.style.text;
    const userLabel = which === "x" ? text.xLabel : text.yLabel;
    if (userLabel !== null && userLabel !== undefined) {
      return userLabel;
    }
    if (which === "x" && G5.KIND_INFO[ctx.kind].x === "size") {
      return defaultLabel + (ctx.style.axes.x.type === "log" ? " (log scale)" : "");
    }
    return defaultLabel;
  }

  // The quantiles to show for one batch: the switched-on D10/D50/D90 plus the custom percentiles
  function quantileList(ctx, dataset) {
    const quantStyle = ctx.style.quantiles;
    const out = [];
    dataset.quantiles.forEach(function (q) {
      if (quantStyle[q.name]) {
        out.push(Object.assign({ custom: false }, q));
      }
    });
    (quantStyle.custom || []).forEach(function (percent) {
      const hit = ctx.qcache.get(dataset.signature + "|" + percent);
      if (hit && hit.ok) {
        out.push({
          name: "D" + G5.fmtQ(percent), q: percent, value: hit.result, fallback: hit.fallback, mode: hit.mode,
          bracket: hit.bracket, custom: true
        });
      }
    });
    return out;
  }

  // Describes in words how a value was interpolated
  function methodText(mode, fallback) {
    const method = mode === "log" ? "logarithmic (Q₃ linear in log x)" : "linear (Q₃ linear in x)";
    return fallback ? method + " → fell back to linear (lower boundary 0 µm, pan interval)" : method;
  }

  // Works out how the quantiles of one batch are drawn (colour, dash, y-axis, list of quantiles).
  // Returns null when this batch shows no quantiles.
  function quantileLook(ctx, dataset, opts) {
    const style = ctx.style;
    const quantStyle = style.quantiles;
    const xlog = style.axes.x.type === "log";
    const series = style.series[dataset.key];
    if (!series || !series.visible) {
      return null;
    }
    const own = quantStyle.series[dataset.key] || { show: true, color: "", dash: "" };
    if (own.show === false) {
      return null;
    }
    const color = own.color || (G5.isMulti(ctx) ? series.color : quantStyle.color);
    const dash = own.dash || quantStyle.dash;
    const yid = opts.yidFor ? opts.yidFor(dataset.key) : "y";
    const list = quantileList(ctx, dataset).filter(function (q) {
      return G5.fin(q.value) && (!xlog || q.value > 0);
    });
    if (!list.length) {
      return null;
    }
    return { color: color, dash: dash, yid: yid, list: list, opacity: seriesOpacity(ctx, dataset.key, 1) };
  }

  // The text label next to a quantile line ("D50 = 210.0 µm"); labelNumber staggers the labels
  function quantileLabel(ctx, dataset, q, look, labelNumber, opts) {
    const style = ctx.style;
    const quantStyle = style.quantiles;
    const xlog = style.axes.x.type === "log";
    const nameKey = "q|" + dataset.key + "|" + q.name;
    const offset = quantStyle.labelOffsets[nameKey];   // set when the user dragged the label
    let labelY;
    let yanchor;
    if (quantStyle.labelPos === "bottom") {
      labelY = 0.03 + 0.085 * (labelNumber - 1);
      yanchor = "bottom";
    } else if (quantStyle.labelPos === "middle") {
      labelY = 0.62 - 0.085 * (labelNumber - 1);
      yanchor = "middle";
    } else {
      labelY = 0.97 - 0.085 * (labelNumber - 1);
      yanchor = "top";
    }
    const labelX = offset ? offset.x : q.value;
    if (offset) {
      labelY = offset.y;
    }
    const batchPrefix = G5.isMulti(ctx) && !opts.panels ? G5.hv(seriesName(ctx, dataset)) + ": " : "";
    return {
      x: xlog ? G5.log10(labelX) : labelX,
      y: labelY,
      xref: "x",
      yref: look.yid + " domain",
      showarrow: false,
      xanchor: quantStyle.labelSide === "left" ? "right" : "left",
      xshift: quantStyle.labelSide === "left" ? -4 : 4,
      yanchor: yanchor,
      text: batchPrefix + q.name + " = " + G5.fmt(q.value, quantStyle.labelDecimals) + " µm",
      font: { size: quantStyle.labelSize, color: look.color, family: style.appearance.fontFamily, weight: 700 },
      bgcolor: G5.hexToRgba(style.appearance.plotBg, 0.82),
      borderpad: 2,
      opacity: look.opacity,
      name: nameKey
    };
  }

  // The hover/click markers of the quantiles of one batch (always present so values & methods can be inspected)
  function quantileMarkerTrace(ctx, dataset, look, opts) {
    const quantStyle = ctx.style.quantiles;
    const decimals = ctx.style.inspector.decimals;
    const drawPoints = quantStyle.style === "points" || quantStyle.style === "both";
    const list = look.list;
    const color = look.color;
    const yValues = list.map(function (q) {
      return opts.q3 ? q.q : 0;
    });
    return {
      type: "scatter",
      mode: "markers",
      xaxis: "x",
      yaxis: look.yid,
      x: list.map(function (q) { return q.value; }),
      y: yValues,
      text: list.map(function (q) { return q.name; }),
      customdata: list.map(function (q) {
        const b = q.bracket || {};
        return [
          q.value, q.q, q.fallback ? 1 : 0, methodText(q.mode, q.fallback), b.x_l, b.q_l, b.x_u, b.q_u,
          q.custom ? " (custom percentile)" : ""
        ];
      }),
      marker: opts.q3
        ? {
          size: drawPoints ? 11 : 9, color: color, opacity: drawPoints ? 1 : 0,
          line: { color: "#ffffff", width: drawPoints ? 2 : 0 }
        }
        : { size: 10, symbol: "triangle-up", color: color, line: { color: "#ffffff", width: 1 } },
      cliponaxis: false,
      opacity: look.opacity,
      showlegend: false,
      legendgroup: dataset.key,
      hovertemplate: "<b>" + G5.hv(seriesName(ctx, dataset)) + "</b><br>%{text} = %{x:." + decimals +
        "f} µm (at Q₃ = %{customdata[1]} %)<br><i>Interpolated · click for details</i><extra></extra>",
      meta: { key: dataset.key, role: "quant" }
    };
  }

  // Draws the markers D10, D50 and D90.
  // Quantile markers, reference lines, labels; opts.yidFor maps dataset key -> y axis id
  function addQuantiles(ctx, fig, opts) {
    const quantStyle = ctx.style.quantiles;
    const labelCount = {};      // number of labels per y-axis, so that labels do not overlap
    const horizontalLevels = {};   // Q₃ values that get a horizontal dotted line
    const drawLines = quantStyle.style === "lines" || quantStyle.style === "both";
    ctx.datasets.forEach(function (dataset) {
      const look = quantileLook(ctx, dataset, opts);
      if (!look) {
        return;
      }
      look.list.forEach(function (q) {
        if (drawLines) {
          fig.shapes.push({
            type: "line", xref: "x", yref: look.yid + " domain", x0: q.value, x1: q.value, y0: 0, y1: 1,
            line: { color: look.color, width: quantStyle.width, dash: look.dash }, opacity: look.opacity,
            layer: "above"
          });
          fig.shapeMap.push(null);
        }
        if (opts.q3 && quantStyle.hLines) {
          horizontalLevels[q.q] = true;
        }
        if (quantStyle.labels) {
          const labelNumber = labelCount[look.yid] = (labelCount[look.yid] || 0) + 1;
          const label = quantileLabel(ctx, dataset, q, look, labelNumber, opts);
          fig.anns.push(label);
          fig.annMap.push({ type: "q", name: label.name });
        }
      });
      fig.data.push(quantileMarkerTrace(ctx, dataset, look, opts));
      fig.qlists[fig.data.length - 1] = look.list;
    });
    Object.keys(horizontalLevels).forEach(function (level) {
      fig.shapes.push({
        type: "line", xref: "x domain", yref: "y", x0: 0, x1: 1, y0: +level, y1: +level,
        line: { color: quantStyle.hLineColor, width: 1, dash: "dot" }, layer: "below"
      });
      fig.shapeMap.push(null);
    });
  }

  // Q₃ graph: adds the traces of one batch (measured curve, dashed part up to x_max, pan point)
  function addQ3Series(ctx, fig, dataset, index) {
    const style = ctx.style;
    const decimals = style.inspector.decimals;
    const single = !G5.isMulti(ctx);
    const xlog = style.axes.x.type === "log";
    const series = style.series[dataset.key];
    const name = seriesName(ctx, dataset);
    const opacity = seriesOpacity(ctx, dataset.key, series.opacity);
    const measured = dataset.points.filter(function (p) {
      return p.kind === "measured";
    });
    const upper = dataset.points.filter(function (p) {
      return p.kind === "upper";
    })[0];
    const pan = dataset.points.filter(function (p) {
      return p.kind === "pan";
    })[0];
    const rank = legendRank(ctx, dataset.key, index);
    fig.data.push({
      type: "scatter",
      mode: lineMode(series),
      name: G5.rich(name),
      x: measured.map(function (p) { return p.x; }),
      y: measured.map(function (p) { return p.q3; }),
      text: measured.map(function (p) { return p.label; }),
      line: { color: series.color, width: series.width, dash: series.dash },
      marker: markerObj(series),
      opacity: opacity,
      visible: series.visible ? true : "legendonly",
      legendgroup: dataset.key,
      legendrank: rank,
      hovertemplate: "<b>" + G5.hv(name) + "</b><br>x = %{x:." + decimals + "f} µm · Q₃ = %{y:." + decimals +
        "f} %<br><i>Measured · click to pin</i><extra></extra>",
      meta: {
        key: dataset.key, role: "measured",
        idx: measured.map(function (p) { return dataset.points.indexOf(p); })
      }
    });
    const last = measured.length ? measured[measured.length - 1] : pan;
    const showExt = series.visible && series.showExt !== false;
    if (upper && last) {
      fig.data.push({
        type: "scatter", mode: "lines", x: [last.x, upper.x], y: [last.q3, upper.q3],
        line: { color: series.color, width: Math.max(1, series.width * 0.75), dash: "dash" },
        opacity: opacity * 0.75, hoverinfo: "skip", showlegend: false, legendgroup: dataset.key, visible: showExt,
        meta: { key: dataset.key, role: "ext" }
      });
      fig.data.push({
        type: "scatter",
        mode: "markers",
        x: [upper.x],
        y: [upper.q3],
        name: single ? "Assumed upper boundary x<sub>max</sub> (not measured)" : G5.rich(name) + " – x<sub>max</sub>",
        marker: {
          symbol: "diamond-open", size: series.markerSize + 3, color: series.color,
          line: { width: 2, color: series.color }
        },
        opacity: opacity,
        showlegend: single,
        legendgroup: single ? "xmax" : dataset.key,
        legendrank: rank + 1,
        visible: showExt ? true : (single ? "legendonly" : false),
        hovertemplate: "<b>" + G5.hv(name) + "</b><br>x<sub>max</sub> = %{x:." + decimals +
          "f} µm · Q₃ = 100 %<br><i>Assumed – not measured</i><extra></extra>",
        meta: { key: dataset.key, role: "upper" }
      });
    }
    if (!xlog && pan && measured.length) {
      fig.data.push({
        type: "scatter", mode: "lines+markers", x: [pan.x, measured[0].x], y: [pan.q3, measured[0].q3],
        line: { color: series.color, width: Math.max(1, series.width * 0.6), dash: "dot" },
        marker: { symbol: ["square-open", "circle"], size: [series.markerSize + 2, 0], color: series.color },
        opacity: opacity * 0.8, showlegend: false, legendgroup: dataset.key, visible: series.visible,
        hovertemplate: "<b>" + G5.hv(name) +
          "</b><br>Pan: x = 0 µm · Q₃ = 0 %<br><i>Definition – not measured</i><extra></extra>",
        meta: { key: dataset.key, role: "pan" }
      });
    }
  }

  // ===== GRAPH: CUMULATIVE CURVE Q3 (TABS 1 AND 2) =====
  // Cumulative distribution Q₃(x): one curve per batch, quantiles, axes
  function buildQ3(ctx, fig) {
    const style = ctx.style;
    const xlog = style.axes.x.type === "log";
    ctx.datasets.forEach(function (dataset, index) {
      addQ3Series(ctx, fig, dataset, index);
    });
    if (xlog) {
      fig.notes.push("The collecting pan boundary (x = 0 µm, Q₃ = 0 %) cannot be shown on a logarithmic axis; " +
        "switch the x-axis to linear (Axes tab) to display it.");
    }
    addQuantiles(ctx, fig, { q3: true });
    const sizeRange = sizeAxisDefaults(ctx);
    fig.layout.xaxis = buildAxis(ctx, "x", {
      title: autoLabel(ctx, "x", G5.defaultTexts(ctx).x),
      range: axisRange(style.axes.x, sizeRange[0], sizeRange[1], xlog)
    });
    fig.layout.yaxis = buildAxis(ctx, "y", {
      title: autoLabel(ctx, "y", G5.defaultTexts(ctx).y),
      range: axisRange(style.axes.y, 0, 105, style.axes.y.type === "log")
    });
    fig.sizeAxes = ["xaxis"];
  }

  // The numbers of one size class that are shown when hovering over / clicking on its bar
  function classHoverData(sizeClass, note) {
    return [
      sizeClass.lower, sizeClass.upper, sizeClass.width, sizeClass.midpoint, sizeClass.retained_g,
      sizeClass.dq3_pct, sizeClass.q3_density, note, sizeClass.upper_is_xmax ? " (assumed x<sub>max</sub>)" : ""
    ];
  }

  // The bars of the density distribution q₃ of one batch (one bar per size class, true class widths)
  function densityBar(ctx, dataset, index, opts) {
    const style = ctx.style;
    const series = style.series[dataset.key];
    const decimals = style.inspector.decimals;
    const name = seriesName(ctx, dataset);
    const xlog = style.axes.x.type === "log";
    const clip = panClipBound(ctx);
    const widths = [];
    const mids = [];
    const notes = [];
    dataset.classes.forEach(function (sizeClass) {
      let lower = sizeClass.lower;
      let note = "";
      if (xlog && lower <= 0) {
        lower = Math.min(clip, sizeClass.upper * 0.5);
        note = "<br><i>Pan class (0 µm) – drawn from the axis edge</i>";
      }
      widths.push(sizeClass.upper - lower);
      mids.push(lower + (sizeClass.upper - lower) / 2);
      notes.push(note);
    });
    const fill = series.fillColor || series.color;
    const opacity = seriesOpacity(ctx, dataset.key, 1);
    return {
      type: "bar",
      x: mids,
      width: widths,
      base: 0,
      y: dataset.classes.map(function (sizeClass) { return sizeClass.q3_density; }),
      xaxis: "x",
      yaxis: opts.yid || "y",
      name: G5.rich(name),
      text: dataset.classes.map(function (sizeClass) { return sizeClass.label; }),
      textposition: "none",
      customdata: dataset.classes.map(function (sizeClass, j) {
        return classHoverData(sizeClass, notes[j]);
      }),
      marker: {
        color: fill, opacity: opts.overlay ? Math.min(series.barOpacity, 0.6) : series.barOpacity,
        line: { color: series.barLineColor, width: series.barLineWidth }
      },
      opacity: opacity,
      visible: series.visible ? true : "legendonly",
      legendgroup: dataset.key,
      legendrank: legendRank(ctx, dataset.key, index),
      showlegend: opts.showlegend !== false,
      hovertemplate: "<b>" + G5.hv(name) + "</b><br>Class %{text}<br>q₃ = %{customdata[6]:." + (decimals + 3) +
        "f} %/µm · ΔQ₃ = %{customdata[5]:." + decimals +
        "f} %<br><i>Calculated · click for details</i>%{customdata[7]}<extra></extra>",
      meta: { key: dataset.key, role: "bar" }
    };
  }

  // Density graph with one panel per batch (stacked, shared x-axis).
  // Returns a function that gives the y-axis id of a batch key.
  function addDensityPanels(ctx, fig, yRange, xRange, texts) {
    const style = ctx.style;
    const count = ctx.datasets.length;
    const gap = count > 1 ? 0.035 : 0;
    const panelHeight = (1 - gap * (count - 1)) / count;
    const axisIds = {};
    ctx.datasets.forEach(function (dataset, index) {
      const yid = index === 0 ? "y" : "y" + (index + 1);
      axisIds[dataset.key] = yid;
      const top = 1 - index * (panelHeight + gap);
      fig.layout[index === 0 ? "yaxis" : "yaxis" + (index + 1)] = buildAxis(ctx, "y", {
        title: "", range: yRange, domain: [Math.max(0, top - panelHeight), top], anchor: "x"
      });
      fig.data.push(densityBar(ctx, dataset, index, { yid: yid, showlegend: true }));
      const d50 = dataset.quantiles.filter(function (q) {
        return q.name === "D50";
      })[0];
      fig.anns.push({
        xref: "x domain", yref: yid + " domain", x: 0.01, y: 0.97, xanchor: "left", yanchor: "top", showarrow: false,
        text: "<b>" + G5.rich(seriesName(ctx, dataset)) + "</b>" +
          (d50 ? "  |  D50 " + G5.fmt(d50.value, 0) + " µm" : ""),
        font: { size: style.text.labelSize - 1, color: style.text.labelColor, family: style.appearance.fontFamily },
        bgcolor: G5.hexToRgba(style.appearance.plotBg, 0.7)
      });
      fig.annMap.push(null);
    });
    const yLabel = autoLabel(ctx, "y", texts.y);
    if (yLabel) {
      fig.anns.push({
        xref: "paper", yref: "paper", x: 0, y: 0.5, xshift: -58, textangle: -90, showarrow: false,
        xanchor: "center", yanchor: "middle", text: G5.rich(yLabel),
        font: fontObj(style.text.fontFamily, style.text.labelSize, style.text.labelColor, style.text.labelBold,
          style.text.labelItalic)
      });
      fig.annMap.push(null);
    }
    fig.layout.xaxis = buildAxis(ctx, "x", {
      title: autoLabel(ctx, "x", texts.x), range: xRange, anchor: "y" + (count > 1 ? count : "")
    });
    return function (key) {
      return axisIds[key] || "y";
    };
  }

  // ===== GRAPH: DENSITY DISTRIBUTION q3 (TABS 1 AND 2) =====
  // The pan (0 µm) cannot be shown on a log axis; it is cut off for the display only.
  // Density distribution q₃(x): bars for one batch, or panels / overlay for several batches
  function buildDensity(ctx, fig) {
    const style = ctx.style;
    const xlog = style.axes.x.type === "log";
    const panels = ctx.kind === "q3dmulti" && style.bars.mode === "panels";
    const overlay = ctx.kind === "q3dmulti" && style.bars.mode === "overlay";
    let highestDensity = 0;
    ctx.datasets.forEach(function (dataset) {
      dataset.classes.forEach(function (sizeClass) {
        if (sizeClass.q3_density > highestDensity) {
          highestDensity = sizeClass.q3_density;
        }
      });
    });
    const yTop = highestDensity > 0 ? highestDensity * 1.25 : 1;
    const yRange = axisRange(style.axes.y, 0, yTop, false);   // the density axis is always linear
    const sizeRange = sizeAxisDefaults(ctx);
    const xRange = axisRange(style.axes.x, sizeRange[0], sizeRange[1], xlog);
    let yidFor = function () {
      return "y";
    };
    const texts = G5.defaultTexts(ctx);
    if (panels) {
      yidFor = addDensityPanels(ctx, fig, yRange, xRange, texts);
    } else {
      ctx.datasets.forEach(function (dataset, index) {
        fig.data.push(densityBar(ctx, dataset, index, { overlay: overlay }));
      });
      fig.layout.xaxis = buildAxis(ctx, "x", { title: autoLabel(ctx, "x", texts.x), range: xRange });
      fig.layout.yaxis = buildAxis(ctx, "y", { title: autoLabel(ctx, "y", texts.y), range: yRange });
    }
    fig.layout.barmode = "overlay";
    if (xlog) {
      fig.notes.push("Bars show the arithmetic density q₃ = ΔQ₃/Δx [%/µm] at the true class boundaries. " +
        "On a logarithmic axis the bar areas are not proportional to ΔQ₃; the plotted values are not converted " +
        "to a density per log interval. The 0 µm pan class is drawn from the left axis edge (hover shows its " +
        "true boundaries).");
    }
    addQuantiles(ctx, fig, { q3: false, yidFor: yidFor, panels: panels });
    fig.sizeAxes = ["xaxis"];
  }

  // ===== GRAPH: MASS SHARE PER SIZE CLASS, BARS SIDE BY SIDE (TAB 2) =====
  // Mass share ΔQ₃ per size class: bars of all batches side by side (or overlaid)
  function buildGrouped(ctx, fig) {
    const style = ctx.style;
    const decimals = style.inspector.decimals;
    const labels = ctx.datasets[0].classes.map(function (sizeClass) {
      return sizeClass.label;
    });
    let highestShare = 0;
    ctx.datasets.forEach(function (dataset, index) {
      const series = style.series[dataset.key];
      const name = seriesName(ctx, dataset);
      dataset.classes.forEach(function (sizeClass) {
        if (sizeClass.dq3_pct > highestShare) {
          highestShare = sizeClass.dq3_pct;
        }
      });
      fig.data.push({
        type: "bar",
        x: labels,
        y: dataset.classes.map(function (sizeClass) { return sizeClass.dq3_pct; }),
        name: G5.rich(name),
        customdata: dataset.classes.map(function (sizeClass) { return classHoverData(sizeClass, ""); }),
        marker: {
          color: series.fillColor || series.color,
          opacity: style.bars.mode === "overlay" ? Math.min(series.barOpacity, 0.55) : series.barOpacity,
          line: { color: series.barLineColor, width: series.barLineWidth }
        },
        opacity: seriesOpacity(ctx, dataset.key, 1),
        visible: series.visible ? true : "legendonly",
        legendgroup: dataset.key,
        legendrank: legendRank(ctx, dataset.key, index),
        hovertemplate: "<b>" + G5.hv(name) + "</b><br>Class %{x} µm<br>ΔQ₃ = %{y:." + decimals +
          "f} % of the mass<br><i>Calculated · click for details</i><extra></extra>",
        meta: { key: dataset.key, role: "bar" }
      });
    });
    fig.layout.barmode = style.bars.mode === "overlay" ? "overlay" : "group";
    fig.layout.bargap = 0.18;
    fig.layout.bargroupgap = 0.06;
    const texts = G5.defaultTexts(ctx);
    fig.layout.xaxis = buildAxis(ctx, "x", { cat: true, title: autoLabel(ctx, "x", texts.x) });
    fig.layout.xaxis.showgrid = false;
    fig.layout.yaxis = buildAxis(ctx, "y", {
      title: autoLabel(ctx, "y", texts.y),
      range: axisRange(style.axes.y, 0, highestShare > 0 ? highestShare * 1.2 : 1, false)
    });
    fig.notes.push("Size classes are shown as equally spaced categories; their true boundaries and widths differ " +
      "(see hover). Bars show the mass fraction ΔQ₃ per class.");
  }

  /* ----- reference batch helpers (data from /api/graph_reference) ------------ */
  // The reference comparison data of a graph, or null when there is none (or it is malformed)
  function refInfo(ctx) {
    const reference = ctx && ctx.extra && ctx.extra.reference;
    return reference && typeof reference.key === "string" && Array.isArray(reference.results) ? reference : null;
  }

  // The comparison result of one batch (by key) against the reference batch, or null
  function refResult(ctx, key) {
    const reference = refInfo(ctx);
    return reference ? reference.results.filter(function (result) {
      return result.key === key;
    })[0] || null : null;
  }

  // The dataset that was chosen as reference batch, or null
  function refDataset(ctx) {
    const reference = refInfo(ctx);
    return reference
      ? ctx.datasets.filter(function (dataset) { return dataset.key === reference.key; })[0] || null
      : null;
  }

  // Signed number with a real minus sign; "±0" when it rounds to zero
  function sgn(value, decimals) {
    if (!G5.fin(value)) {
      return "—";
    }
    const rounded = Math.abs(value) < 0.5 * Math.pow(10, -decimals) ? 0 : value;
    return (rounded > 0 ? "+" : rounded < 0 ? "−" : "±") + Math.abs(rounded).toFixed(decimals);
  }

  // Explains which kind of point a ΔQ₃ value was calculated at (key = "basis" sent by Python)
  const BASIS_TEXT = {
    both: "measured aperture of both batches",
    batch: "measured aperture of this batch; reference interpolated",
    reference: "measured aperture of the reference; this batch interpolated",
    assumed: "upper boundary x_max (assumed, not measured)"
  };

  // The quantiles of one batch for the quantile comparison, with the differences to the reference added
  function quantCmpList(ctx, dataset, deltas, refName) {
    const quantStyle = ctx.style.quantiles;
    return dataset.quantiles.filter(function (q) {
      return quantStyle[q.name] && G5.fin(q.value) && q.value > 0;
    }).map(function (q) {
      const item = Object.assign({ custom: false }, q);
      const delta = deltas[q.name];
      if (delta && G5.fin(delta.delta_um)) {
        item.delta = delta.delta_um;
        item.deltaRel = delta.delta_rel_pct;
        item.refValue = delta.ref_value;
        item.refName = refName;
      }
      return item;
    });
  }

  // Quantile comparison: the line D10 – D50 – D90 of one batch
  function quantCmpTrace(ctx, dataset, index, list, label, isRef, refName) {
    const style = ctx.style;
    const decimals = style.inspector.decimals;
    const series = style.series[dataset.key];
    const name = seriesName(ctx, dataset);
    return {
      type: "scatter",
      mode: lineMode(series),
      name: G5.rich(name),
      x: list.map(function (q) { return q.value; }),
      y: list.map(function () { return label; }),
      text: list.map(function (q) { return q.name; }),
      customdata: list.map(function (q) {
        const b = q.bracket || {};
        const deltaText = G5.fin(q.delta)
          ? "<br>Δ" + q.name + " vs. " + G5.hv(refName) + " = " + sgn(q.delta, decimals) + " µm" +
            (G5.fin(q.deltaRel) ? " (" + sgn(q.deltaRel, 1) + " %)" : "")
          : (isRef ? "<br>Reference batch" : "");
        return [
          q.value, q.q, q.fallback ? 1 : 0, methodText(q.mode, q.fallback), b.x_l, b.q_l, b.x_u, b.q_u, deltaText
        ];
      }),
      line: { color: series.color, width: series.width + 1.5, dash: series.dash },
      marker: {
        symbol: series.symbol,
        size: list.map(function (q) {
          return series.showMarkers ? series.markerSize + (q.name === "D50" ? 6 : 2) : 0;
        }),
        color: series.markerColor || series.color,
        line: { color: series.markerLineColor || "#ffffff", width: Math.max(1, series.markerLineWidth) }
      },
      opacity: seriesOpacity(ctx, dataset.key, series.opacity),
      visible: series.visible ? true : "legendonly",
      legendgroup: dataset.key,
      legendrank: legendRank(ctx, dataset.key, index),
      hovertemplate: "<b>" + G5.hv(name) + "</b><br>%{text} = %{x:." + decimals +
        "f} µm%{customdata[8]}<br><i>Interpolated · click for details</i><extra></extra>",
      meta: { key: dataset.key, role: "quant" }
    };
  }

  // Quantile comparison: adds one batch (its line and, below the D50 marker, the ΔD50 label)
  function addQuantCmpSeries(ctx, fig, dataset, index, refDs, refName) {
    const style = ctx.style;
    const quantStyle = style.quantiles;
    const xlog = style.axes.x.type === "log";
    const series = style.series[dataset.key];
    const name = seriesName(ctx, dataset);
    const isRef = !!refDs && dataset.key === refDs.key;
    const result = refDs && !isRef ? refResult(ctx, dataset.key) : null;
    const deltas = {};
    if (result && result.ok) {
      result.quantiles.forEach(function (delta) {
        deltas[delta.name] = delta;
      });
    }
    const label = G5.rich(name) + (isRef ? " (ref.)" : "");
    const list = quantCmpList(ctx, dataset, deltas, refName);
    fig.data.push(quantCmpTrace(ctx, dataset, index, list, label, isRef, refName));
    fig.qlists[fig.data.length - 1] = list;
    // ΔD50 label below the D50 marker of every non-reference batch
    const d50 = list.filter(function (q) {
      return q.name === "D50" && G5.fin(q.delta);
    })[0];
    if (refDs && quantStyle.refDelta && series.visible && d50) {
      fig.anns.push({
        x: xlog ? G5.log10(d50.value) : d50.value, y: label, xref: "x", yref: "y", showarrow: false,
        yanchor: "top", yshift: -11, text: "ΔD50 " + sgn(d50.delta, quantStyle.labelDecimals) + " µm",
        font: {
          size: Math.max(9, quantStyle.labelSize - 0.5), color: series.color, family: style.appearance.fontFamily,
          weight: 700
        },
        bgcolor: G5.hexToRgba(style.appearance.plotBg, 0.8), borderpad: 1,
        opacity: seriesOpacity(ctx, dataset.key, 1)
      });
      fig.annMap.push(null);
    }
  }

  // Quantile comparison: the quantiles of the reference batch as dotted vertical lines with a label on top
  function addRefQuantileLines(ctx, fig, refDs, refName) {
    const style = ctx.style;
    const quantStyle = style.quantiles;
    const xlog = style.axes.x.type === "log";
    const refColor = style.series[refDs.key].color;
    refDs.quantiles.forEach(function (q) {
      if (!quantStyle[q.name] || !G5.fin(q.value) || q.value <= 0) {
        return;
      }
      fig.shapes.push({
        type: "line", xref: "x", yref: "y domain", x0: q.value, x1: q.value, y0: 0, y1: 1,
        line: { color: refColor, width: 1.2, dash: "dot" }, opacity: 0.75, layer: "below"
      });
      fig.shapeMap.push(null);
      fig.anns.push({
        x: xlog ? G5.log10(q.value) : q.value, y: 1, xref: "x", yref: "y domain", yanchor: "bottom",
        showarrow: false, yshift: 2, text: "ref. " + q.name,
        font: { size: Math.max(9, quantStyle.labelSize - 1), color: refColor, family: style.appearance.fontFamily }
      });
      fig.annMap.push(null);
    });
    fig.notes.push("Reference batch: " + G5.plainText(refName) + ". Dotted lines mark its quantiles; labels " +
      "ΔD50 = D50(batch) − D50(reference): positive = coarser, negative = finer.");
  }

  // ===== GRAPH: COMPARISON OF D10 / D50 / D90 (TAB 2) =====
  // Quantile comparison: one row per batch with its D10, D50 and D90 on the particle-size axis
  function buildQuantCmp(ctx, fig) {
    const style = ctx.style;
    const xlog = style.axes.x.type === "log";
    const refDs = refDataset(ctx);
    const refName = refDs ? seriesName(ctx, refDs) : "";
    ctx.datasets.forEach(function (dataset, index) {
      addQuantCmpSeries(ctx, fig, dataset, index, refDs, refName);
    });
    // Reference quantiles as dotted vertical lines
    if (refDs && style.series[refDs.key] && style.series[refDs.key].visible) {
      addRefQuantileLines(ctx, fig, refDs, refName);
    }
    const sizeRange = sizeAxisDefaults(ctx);
    const texts = G5.defaultTexts(ctx);
    fig.layout.xaxis = buildAxis(ctx, "x", {
      title: autoLabel(ctx, "x", texts.x), range: axisRange(style.axes.x, sizeRange[0], sizeRange[1], xlog)
    });
    fig.layout.yaxis = buildAxis(ctx, "y", {
      cat: true, title: autoLabel(ctx, "y", texts.y), reversed: true, noSpikes: true
    });
    fig.layout.yaxis.showgrid = false;
    fig.sizeAxes = ["xaxis"];
  }

  // Hover details of one ΔQ₃ point (entry = { p: point sent by Python, j: its position in the list })
  function diffHoverData(entry) {
    const p = entry.p;
    let comparison = "same as the reference";
    if (p.dq3 > 0.0005) {
      comparison = "finer than the reference at this size";
    } else if (p.dq3 < -0.0005) {
      comparison = "coarser than the reference at this size";
    }
    return [
      p.q3, p.q3_ref, BASIS_TEXT[p.basis] || p.basis, comparison,
      p.fallback ? "<br>log → linear fallback in the pan interval" : ""
    ];
  }

  // ΔQ₃ graph: adds the difference curve of one batch. extent = { top, xs } collects the largest
  // |ΔQ₃| and all x values over all batches (used afterwards for the axis range and the zero line).
  function addDiffSeries(ctx, fig, dataset, index, refDs, refName, extent) {
    const style = ctx.style;
    const decimals = style.inspector.decimals;
    const xlog = style.axes.x.type === "log";
    if (!refDs || dataset.key === refDs.key) {
      return;
    }
    const series = style.series[dataset.key];
    const name = seriesName(ctx, dataset);
    const result = refResult(ctx, dataset.key);
    if (!result || !result.ok) {
      if (result) {
        fig.notes.push(G5.plainText(name) + ": " + result.error);
      }
      return;
    }
    const entries = [];
    result.diff.forEach(function (p, j) {
      if (G5.fin(p.x) && G5.fin(p.dq3) && (!xlog || p.x > 0)) {
        entries.push({ p: p, j: j });
      }
    });
    entries.forEach(function (entry) {
      extent.top = Math.max(extent.top, Math.abs(entry.p.dq3));
      extent.xs.push(entry.p.x);
    });
    const main = entries.filter(function (entry) {
      return !entry.p.assumed;
    });
    // "ext" = the part above the coarsest sieve (up to the assumed x_max), drawn dashed
    const ext = entries.filter(function (entry) {
      return entry.p.assumed;
    });
    if (main.length && ext.length) {
      ext.unshift(main[main.length - 1]);
    }
    const hoverTemplate = "<b>" + G5.hv(name) + "</b> vs. " + G5.hv(refName) + "<br>x = %{x:." + decimals +
      "f} µm · ΔQ₃ = %{y:+." + decimals + "f} pp" +
      "<br>Q₃ = %{customdata[0]:." + decimals + "f} % (batch) vs. %{customdata[1]:." + decimals +
      "f} % (reference)<br>%{customdata[3]}<br><i>%{customdata[2]}</i>%{customdata[4]}<extra></extra>";
    const opacity = seriesOpacity(ctx, dataset.key, series.opacity);
    const rank = legendRank(ctx, dataset.key, index);
    fig.data.push({
      type: "scatter",
      mode: lineMode(series),
      name: G5.rich(name),
      x: main.map(function (entry) { return entry.p.x; }),
      y: main.map(function (entry) { return entry.p.dq3; }),
      customdata: main.map(diffHoverData),
      line: { color: series.color, width: series.width, dash: series.dash },
      marker: markerObj(series),
      opacity: opacity,
      visible: series.visible ? true : "legendonly",
      legendgroup: dataset.key,
      legendrank: rank,
      hovertemplate: hoverTemplate,
      meta: { key: dataset.key, role: "diff", idx: main.map(function (entry) { return entry.j; }) }
    });
    if (ext.length > 1) {
      fig.data.push({
        type: "scatter",
        mode: "lines+markers",
        x: ext.map(function (entry) { return entry.p.x; }),
        y: ext.map(function (entry) { return entry.p.dq3; }),
        customdata: ext.map(diffHoverData),
        line: { color: series.color, width: Math.max(1, series.width * 0.75), dash: "dash" },
        marker: {
          symbol: "diamond-open",
          size: ext.map(function (_entry, k) { return k === 0 && main.length ? 0 : series.markerSize + 2; }),
          color: series.color,
          line: { width: 1.5, color: series.color }
        },
        opacity: opacity * 0.8,
        visible: series.visible,
        showlegend: false,
        legendgroup: dataset.key,
        hovertemplate: hoverTemplate,
        meta: { key: dataset.key, role: "diff", idx: ext.map(function (entry) { return entry.j; }) }
      });
    }
  }

  // ΔQ₃ graph: the horizontal zero line that stands for the reference batch, and the two hints
  function addDiffReferenceLine(ctx, fig, refDs, refName, xs) {
    const style = ctx.style;
    const refSeries = style.series[refDs.key];
    fig.data.push({
      type: "scatter", mode: "lines", x: [Math.min.apply(null, xs), Math.max.apply(null, xs)], y: [0, 0],
      name: "Reference: " + G5.rich(refName) + " (ΔQ₃ = 0)",
      line: { color: refSeries.color, width: Math.max(1.5, refSeries.width), dash: refSeries.dash },
      opacity: refSeries.opacity, visible: refSeries.visible ? true : "legendonly", legendgroup: refDs.key,
      legendrank: legendRank(ctx, refDs.key, 0), hoverinfo: "skip", meta: { key: refDs.key, role: "ref" }
    });
    const hintFont = {
      size: Math.max(9, style.axes.y.tickSize - 1), color: style.appearance.fontColor,
      family: style.appearance.fontFamily
    };
    fig.anns.push({
      xref: "x domain", yref: "y domain", x: 0.01, y: 0.99, xanchor: "left", yanchor: "top", showarrow: false,
      text: "↑ finer than reference", font: hintFont, opacity: 0.65
    });
    fig.annMap.push(null);
    fig.anns.push({
      xref: "x domain", yref: "y domain", x: 0.01, y: 0.01, xanchor: "left", yanchor: "bottom", showarrow: false,
      text: "↓ coarser than reference", font: hintFont, opacity: 0.65
    });
    fig.annMap.push(null);
  }

  // ===== GRAPH: DIFFERENCE FROM THE REFERENCE (TAB 2) =====
  // It shows ΔQ3 = Q3(batch) - Q3(reference); graph_data.py calculated it.
  // ΔQ₃(x) = Q₃(batch) − Q₃(reference); values computed in Python (/api/graph_reference)
  function buildQ3Diff(ctx, fig) {
    const style = ctx.style;
    const xlog = style.axes.x.type === "log";
    const refDs = refDataset(ctx);
    const extent = { top: 0, xs: [] };
    if (!refDs) {
      fig.notes.push("Choose a reference batch above the graphs to show the differences.");
    }
    const refName = refDs ? seriesName(ctx, refDs) : "";
    ctx.datasets.forEach(function (dataset, index) {
      addDiffSeries(ctx, fig, dataset, index, refDs, refName, extent);
    });
    if (refDs && extent.xs.length) {
      addDiffReferenceLine(ctx, fig, refDs, refName, extent.xs);
    }
    const limit = Math.max(5, Math.ceil(extent.top * 1.25));
    const sizeRange = sizeAxisDefaults(ctx);
    const texts = G5.defaultTexts(ctx);
    fig.layout.xaxis = buildAxis(ctx, "x", {
      title: autoLabel(ctx, "x", texts.x), range: axisRange(style.axes.x, sizeRange[0], sizeRange[1], xlog)
    });
    fig.layout.yaxis = buildAxis(ctx, "y", {
      title: autoLabel(ctx, "y", texts.y), range: axisRange(style.axes.y, -limit, limit, false), allowNegative: true
    });
    fig.sizeAxes = ["xaxis"];
  }

  // Flowability graph: the horizontal bar of one batch in one panel
  function flowBarTrace(ctx, dataset, index, spec, panelIndex, measurement, xid, rowName) {
    const style = ctx.style;
    const decimals = style.inspector.decimals;
    const series = style.series[dataset.key];
    return {
      type: "bar",
      orientation: "h",
      xaxis: xid,
      yaxis: "y",
      x: [measurement.value - spec.lo],
      base: [spec.lo],
      y: [rowName],
      width: 0.62,
      name: G5.rich(seriesName(ctx, dataset)),
      showlegend: panelIndex === 0,
      legendgroup: dataset.key,
      legendrank: legendRank(ctx, dataset.key, index),
      text: [
        G5.fmt(measurement.value, Math.max(decimals, 2)) +
          (spec.unit === "°" ? "°" : spec.unit ? " " + spec.unit : "")
      ],
      textposition: "outside",
      cliponaxis: false,
      textfont: { size: style.axes.x.tickSize, color: style.appearance.fontColor },
      customdata: [[measurement.value, measurement.rating, spec.good_limit, spec.title, spec.unit]],
      marker: {
        color: series.fillColor || series.color, opacity: series.barOpacity,
        line: { color: series.barLineColor, width: series.barLineWidth }
      },
      opacity: seriesOpacity(ctx, dataset.key, 1),
      visible: series.visible ? true : "legendonly",
      hovertemplate: "<b>" + G5.hv(seriesName(ctx, dataset)) + "</b><br>" + G5.esc(spec.title) +
        " = %{customdata[0]:." + Math.max(decimals, 2) + "f} " + G5.esc(spec.unit) +
        "<br>Rating: %{customdata[1]}<br><i>Calculated · click for details</i><extra></extra>",
      meta: { key: dataset.key, role: "flow", metric: spec.key }
    };
  }

  // Flowability graph: one panel (= one flow property such as the Carr index) with its own x-axis.
  // spec: { key, title, unit, good_limit, lo } from Python; panel: { byKey, names, width, gap }
  function addFlowPanel(ctx, fig, spec, panelIndex, panel) {
    const style = ctx.style;
    const xid = panelIndex === 0 ? "x" : "x" + (panelIndex + 1);
    const values = ctx.datasets.map(function (dataset) {
      const flow = panel.byKey[dataset.key];
      return flow && flow[spec.key] ? flow[spec.key].value : null;
    }).filter(G5.fin);
    let top = Math.max.apply(null, values.concat([spec.good_limit])) * 1.25;
    if (!(top > spec.lo)) {
      top = spec.lo + 1;
    }
    const left = panelIndex * (panel.width + panel.gap);
    const ax = buildAxis(ctx, "x", {
      title: "", range: [spec.lo, top], domain: [left, left + panel.width], anchor: "y"
    });
    fig.layout[panelIndex === 0 ? "xaxis" : "xaxis" + (panelIndex + 1)] = ax;
    fig.shapes.push({
      type: "rect", xref: xid, yref: "y domain", x0: spec.lo, x1: spec.good_limit, y0: 0, y1: 1,
      fillcolor: "#1baf7a", opacity: 0.12, line: { width: 0 }, layer: "below"
    });
    fig.shapeMap.push(null);
    // The "good" zone is not only a colour: dotted limit line + text label (readable in black & white)
    fig.shapes.push({
      type: "line", xref: xid, yref: "y domain", x0: spec.good_limit, x1: spec.good_limit, y0: 0, y1: 1,
      line: { color: "#0b6b47", width: 1.2, dash: "dot" }, layer: "below"
    });
    fig.shapeMap.push(null);
    fig.anns.push({
      xref: xid, yref: "y domain", x: spec.good_limit, y: 1, xanchor: "right", yanchor: "top", xshift: -3,
      yshift: -2, showarrow: false,
      text: "good ≤ " + spec.good_limit + (spec.unit === "°" ? "°" : spec.unit ? " " + G5.esc(spec.unit) : ""),
      font: { size: Math.max(9, style.axes.x.tickSize - 1), color: "#0b6b47", family: style.appearance.fontFamily },
      bgcolor: "rgba(255,255,255,0.8)", borderpad: 1
    });
    fig.annMap.push(null);
    fig.anns.push({
      xref: xid + " domain", yref: "paper", x: 0, y: 1, yanchor: "bottom", xanchor: "left", showarrow: false,
      yshift: 4, text: "<b>" + G5.esc(spec.title) + (spec.unit ? " [" + G5.esc(spec.unit) + "]" : "") + "</b>",
      font: { size: style.text.labelSize, color: style.text.labelColor, family: style.appearance.fontFamily }
    });
    fig.annMap.push(null);
    ctx.datasets.forEach(function (dataset, index) {
      const flow = panel.byKey[dataset.key];
      const measurement = flow && flow[spec.key];
      if (!measurement) {
        fig.anns.push({
          xref: xid, yref: "y", x: spec.lo + (top - spec.lo) * 0.02, y: panel.names[index], text: "n/a",
          showarrow: false, xanchor: "left", font: { size: 11, color: style.appearance.fontColor }
        });
        fig.annMap.push(null);
        return;
      }
      fig.data.push(flowBarTrace(ctx, dataset, index, spec, panelIndex, measurement, xid, panel.names[index]));
    });
  }

  // ===== GRAPH: FLOWABILITY OF ALL BATCHES (TAB 2) =====
  // Flowability comparison: one panel per flow property, one horizontal bar per batch
  function buildFlow(ctx, fig) {
    const flows = (ctx.extra && ctx.extra.flow) || [];
    const specs = ((ctx.extra && ctx.extra.flow_specs) || []).filter(function (spec) {
      return flows.some(function (flow) {
        return flow[spec.key];
      });
    });
    const byKey = {};
    flows.forEach(function (flow) {
      byKey[flow.key] = flow;
    });
    const panelCount = Math.max(specs.length, 1);
    const gap = 0.06;
    const panelWidth = (1 - gap * (panelCount - 1)) / panelCount;
    const names = ctx.datasets.map(function (dataset) {
      return G5.rich(seriesName(ctx, dataset));
    });
    const panel = { byKey: byKey, names: names, width: panelWidth, gap: gap };
    specs.forEach(function (spec, panelIndex) {
      addFlowPanel(ctx, fig, spec, panelIndex, panel);
    });
    fig.layout.yaxis = buildAxis(ctx, "y", {
      cat: true, title: autoLabel(ctx, "y", ""), reversed: true, noSpikes: true
    });
    fig.layout.yaxis.showgrid = false;
    // Keep every batch on the category axis (also those without flowability data -> "n/a")
    fig.layout.yaxis.categoryorder = "array";
    fig.layout.yaxis.categoryarray = names;
    fig.layout.yaxis.range = [names.length - 0.5, -0.5];
    fig.layout.yaxis.autorange = false;
    fig.layout.barmode = "overlay";
    if (!specs.length) {
      fig.notes.push("No flowability columns were found in the uploaded CSV files.");
    }
  }

  // A text or arrow annotation of the user as a Plotly annotation; null when it cannot be drawn
  function userTextAnnotation(style, annotation, xlog) {
    const a = annotation;
    if (!G5.fin(a.x) || !G5.fin(a.y) || (xlog && a.x <= 0)) {
      return null;
    }
    const ann = {
      x: xlog ? G5.log10(a.x) : a.x, y: a.y, xref: "x", yref: "y", text: G5.rich(a.text || " "),
      font: { size: a.fontSize, color: a.color, family: style.appearance.fontFamily },
      opacity: a.opacity, name: "u|" + a.id, captureevents: true
    };
    if (a.type === "arrow") {
      ann.showarrow = true;
      ann.arrowhead = 2;
      ann.arrowsize = 1;
      ann.arrowwidth = a.width;
      ann.arrowcolor = a.color;
      ann.ax = a.ax;
      ann.ay = a.ay;
      ann.bgcolor = G5.hexToRgba(style.appearance.plotBg, 0.8);
    } else {
      ann.showarrow = false;
    }
    return ann;
  }

  // A line / point / range annotation of the user as a Plotly shape; null when it cannot be drawn.
  // xlog: logarithmic size axis (no values <= 0), isCategory: the x-axis has no numbers
  function userShape(annotation, xlog, isCategory) {
    const a = annotation;
    const color = a.color;
    const lineStyle = { color: color, width: a.width, dash: a.dash };
    const xDrawable = G5.fin(a.x) && !(xlog && a.x <= 0) && !isCategory;
    const rangeDrawable = G5.fin(a.x) && G5.fin(a.x2) && !isCategory && !(xlog && (a.x <= 0 || a.x2 <= 0));
    if (a.type === "hline" && G5.fin(a.y)) {
      return { type: "line", xref: "x domain", yref: "y", x0: 0, x1: 1, y0: a.y, y1: a.y, line: lineStyle };
    }
    if (a.type === "vline" && xDrawable) {
      return { type: "line", xref: "x", yref: "y domain", x0: a.x, x1: a.x, y0: 0, y1: 1, line: lineStyle };
    }
    if (a.type === "point" && xDrawable && G5.fin(a.y)) {
      return {
        type: "circle", xref: "x", yref: "y", xsizemode: "pixel", ysizemode: "pixel", xanchor: a.x, yanchor: a.y,
        x0: -9, x1: 9, y0: -9, y1: 9, line: { color: color, width: Math.max(2, a.width) }
      };
    }
    if (a.type === "xrange" && rangeDrawable) {
      return {
        type: "rect", xref: "x", yref: "y domain", x0: a.x, x1: a.x2, y0: 0, y1: 1, fillcolor: color,
        line: { width: 0 }, opacity: a.opacity, layer: "below"
      };
    }
    if (a.type === "region" && rangeDrawable && G5.fin(a.y) && G5.fin(a.y2)) {
      return {
        type: "rect", xref: "x", yref: "y", x0: a.x, x1: a.x2, y0: a.y, y1: a.y2, fillcolor: color,
        line: { color: color, width: a.width, dash: "dash" }, opacity: a.opacity, layer: "below"
      };
    }
    return null;
  }

  // Draws the user's own texts, arrows and lines.
  // Adds the annotations drawn by the user (texts, arrows, lines, points, ranges) to the figure
  function addUserAnnotations(ctx, fig, includeUser) {
    const style = ctx.style;
    if (!includeUser) {
      return;
    }
    const xlog = style.axes.x.type === "log" && G5.KIND_INFO[ctx.kind].x === "size";
    const isCategory = G5.KIND_INFO[ctx.kind].x !== "size";
    style.annotations.forEach(function (a) {
      if (a.type === "text" || a.type === "arrow") {
        const ann = userTextAnnotation(style, a, xlog);
        if (ann) {
          fig.userAnns.push(ann);
          fig.userAnnMap.push({ type: "user", id: a.id });
        }
        return;
      }
      const shape = userShape(a, xlog, isCategory);
      if (!shape) {
        return;
      }
      shape.editable = true;
      shape.name = "u|" + a.id;
      if (a.type === "hline" || a.type === "vline") {
        shape.opacity = a.opacity;
      }
      if (a.text && a.type !== "point") {
        shape.label = {
          text: G5.rich(a.text), font: { size: a.fontSize, color: a.color },
          textposition: a.type === "vline" ? "end" : (a.type === "hline" ? "end" : "top left")
        };
      }
      fig.userShapes.push(shape);
      fig.userShapeMap.push({ type: "user", id: a.id });
    });
  }

  // Red circles with "#1", "#2" ... around the points the user has pinned (one trace per panel)
  function addPinMarkers(fig, pins) {
    const groups = {};
    pins.forEach(function (pin) {
      if (!G5.fin(pin.px) || pin.py === undefined || pin.py === null) {
        return;
      }
      const axesKey = (pin.xaxis || "x") + "|" + (pin.yaxis || "y");
      (groups[axesKey] = groups[axesKey] || []).push(pin);
    });
    Object.keys(groups).forEach(function (axesKey) {
      const group = groups[axesKey];
      const axes = axesKey.split("|");
      fig.data.push({
        type: "scatter", mode: "markers+text", xaxis: axes[0], yaxis: axes[1],
        x: group.map(function (pin) { return pin.px; }),
        y: group.map(function (pin) { return pin.py; }),
        text: group.map(function (pin) { return "#" + pin.n; }),
        textposition: "top right", textfont: { size: 10, color: "#c0392b" },
        marker: { symbol: "circle-open", size: 17, color: "#c0392b", line: { width: 2.2, color: "#c0392b" } },
        hoverinfo: "skip", showlegend: false, cliponaxis: false, meta: { role: "pins" }
      });
    });
  }

  // Dotted guide lines and "x" markers for the values the user has read off the Q₃ curve
  function addQueryGuides(ctx, fig, queries) {
    const style = ctx.style;
    const markerX = [];
    const markerY = [];
    const markerText = [];
    const markerDetails = [];
    const decimals = style.inspector.decimals;
    const xlog = style.axes.x.type === "log";
    const farLeft = xlog ? 1e-6 : -1e9;
    queries.forEach(function (query) {
      query.results.forEach(function (result) {
        if (!result.ok) {
          return;
        }
        const color = (style.series[result.key] && style.series[result.key].color) || "#c0392b";
        if (xlog && !(result.x > 0)) {
          return;
        }
        fig.shapes.push({
          type: "line", xref: "x", yref: "y", x0: result.x, x1: result.x, y0: -1000, y1: result.q3,
          line: { color: color, width: 1.2, dash: "dot" }
        });
        fig.shapeMap.push(null);
        fig.shapes.push({
          type: "line", xref: "x", yref: "y", x0: farLeft, x1: result.x, y0: result.q3, y1: result.q3,
          line: { color: color, width: 1.2, dash: "dot" }
        });
        fig.shapeMap.push(null);
        markerX.push(result.x);
        markerY.push(result.q3);
        markerText.push(result.name || result.key);
        markerDetails.push([
          methodText(result.mode, result.fallback),
          result.type === "size"
            ? "x = " + G5.fmt(result.input, decimals) + " µm (input)"
            : "Q₃ = " + G5.fmt(result.input, decimals) + " % (input)"
        ]);
      });
    });
    if (markerX.length) {
      fig.data.push({
        type: "scatter", mode: "markers", x: markerX, y: markerY, text: markerText, customdata: markerDetails,
        marker: { symbol: "x", size: 11, color: "#c0392b", line: { width: 1, color: "#ffffff" } },
        showlegend: false, cliponaxis: false,
        hovertemplate: "<b>%{text}</b><br>x = %{x:." + decimals + "f} µm · Q₃ = %{y:." + decimals +
          "f} %<br><i>Read-out (interpolated) · details below the graph</i><extra></extra>",
        meta: { role: "query" }
      });
    }
  }

  // Adds what belongs to the current session only (pinned points, read-out guides); never exported
  function addSessionOverlays(ctx, fig, includeUser) {
    const style = ctx.style;
    const state = ctx.state;
    if (!state || !includeUser) {
      return;
    }
    if (style.inspector.pinHighlight && state.pins.length) {
      addPinMarkers(fig, state.pins);
    }
    if (ctx.kind === "q3" && style.inspector.guides && state.queries.length) {
      addQueryGuides(ctx, fig, state.queries);
    }
  }

  // Vertical position (0, 0.5 or 1) -> Plotly anchor name
  function verticalAnchor(v) {
    return v === 1 ? "top" : (v === 0 ? "bottom" : "middle");
  }

  // Plotly legend settings: fonts, colours and the position chosen in the Legend tab
  function legendLayout(style) {
    const legend = style.legend;
    // position name -> [horizontal, vertical] with 0 = left/bottom, 0.5 = centre, 1 = right/top
    const POSITIONS = {
      "top-left": [0, 1], "top-center": [0.5, 1], "top-right": [1, 1], "middle-left": [0, 0.5],
      "middle-right": [1, 0.5], "bottom-left": [0, 0], "bottom-center": [0.5, 0], "bottom-right": [1, 0]
    };
    const p = POSITIONS[legend.position] || POSITIONS["top-left"];
    const out = {
      orientation: legend.orientation === "h" ? "h" : "v",
      font: { size: legend.fontSize, color: legend.fontColor, family: style.appearance.fontFamily },
      bgcolor: G5.hexToRgba(legend.bg, legend.bgOpacity),
      bordercolor: legend.border,
      borderwidth: legend.borderWidth,
      title: {
        text: legend.title ? G5.rich(legend.title) : "",
        font: { size: legend.fontSize, color: legend.fontColor, weight: 700 }
      },
      traceorder: "normal",
      groupclick: "togglegroup",
      itemsizing: "constant"
    };
    if (legend.inside) {
      out.x = p[0] === 0 ? 0.01 : (p[0] === 1 ? 0.99 : 0.5);
      out.y = p[1] === 1 ? 0.99 : (p[1] === 0 ? 0.01 : 0.5);
      out.xanchor = p[0] === 0 ? "left" : (p[0] === 1 ? "right" : "center");
      out.yanchor = verticalAnchor(p[1]);
    } else if (p[0] === 1) {   // outside, to the right of the plot
      out.x = 1.02;
      out.xanchor = "left";
      out.y = p[1] === 1 ? 1 : (p[1] === 0 ? 0 : 0.5);
      out.yanchor = verticalAnchor(p[1]);
    } else if (p[0] === 0) {   // outside, to the left of the plot
      out.x = -0.1;
      out.xanchor = "right";
      out.y = p[1] === 1 ? 1 : (p[1] === 0 ? 0 : 0.5);
      out.yanchor = verticalAnchor(p[1]);
    } else if (p[1] === 1) {   // outside, above the plot
      out.x = 0.5;
      out.xanchor = "center";
      out.y = 1.02;
      out.yanchor = "bottom";
    } else {   // outside, below the plot
      out.x = 0.5;
      out.xanchor = "center";
      out.y = -0.18;
      out.yanchor = "top";
    }
    return out;
  }

  /* Full-number tick labels for logarithmic particle-size axes (50, 100, 200, 500 ... µm)
   * instead of Plotly's abbreviated "2 3 4 ... 9" digits between the decades. The tick set
   * adapts to the visible range: 1-2-5 per decade for wide views, 1...9 per decade for about
   * one decade, and evenly spaced round values when zoomed in further. */
  // Rounds a step width up to a "nice" value (1, 2, 2.5, 5 or 10 times a power of ten)
  function niceStep(raw) {
    const power = Math.pow(10, Math.floor(G5.log10(raw)));
    const mantissa = raw / power;
    return (mantissa <= 1 ? 1 : mantissa <= 2 ? 2 : mantissa <= 2.5 ? 2.5 : mantissa <= 5 ? 5 : 10) * power;
  }

  // Text of a tick label: no decimals from 10 on, more decimals for small values
  function tickLabel(v) {
    const decimals = v >= 10 ? 0 : (v >= 1 ? 1 : Math.min(6, Math.ceil(-G5.log10(v)) + 1));
    return String(+v.toFixed(decimals));
  }

  // Chooses numbers that are easy to read for the logarithmic size axis.
  // Tick positions for a log size axis. range = [log10(lowest), log10(highest)] as Plotly stores it.
  // Returns { vals, text, minor } or null when the range is not usable.
  function logSizeTicks(range) {
    const a = Math.min(range[0], range[1]);
    const b = Math.max(range[0], range[1]);
    const span = b - a;   // width of the view in decades
    const lo = Math.pow(10, a);
    const hi = Math.pow(10, b);
    const vals = [];
    if (!isFinite(span) || span <= 0) {
      return null;
    }
    const minor = [];
    const inside = function (v) {
      return v >= lo * 0.9999 && v <= hi * 1.0001;
    };
    if (span >= 0.75) {
      const wide = span > 1.6;
      const majorMantissas = wide ? [1, 2, 5] : [1, 2, 3, 4, 5, 6, 7, 8, 9];
      const minorMantissas = wide ? [3, 4, 6, 7, 8, 9] : [1.5, 2.5, 3.5, 4.5, 5.5, 6.5, 7.5, 8.5, 9.5];
      for (let exponent = Math.floor(a) - 1; exponent <= Math.ceil(b); exponent++) {
        const decade = Math.pow(10, exponent);
        majorMantissas.forEach(function (m) {
          const v = +(m * decade).toPrecision(12);
          if (inside(v)) {
            vals.push(v);
          }
        });
        if (span <= 2.5 || wide) {
          minorMantissas.forEach(function (m) {
            const v = +(m * decade).toPrecision(12);
            if (inside(v)) {
              minor.push(v);
            }
          });
        }
      }
    } else {
      const step = niceStep((hi - lo) / 6);
      for (let v = Math.ceil(lo / step) * step; v <= hi * 1.0001; v += step) {
        vals.push(+v.toPrecision(12));
      }
      for (let w = Math.ceil(lo / (step / 2)) * (step / 2); w <= hi * 1.0001; w += step / 2) {
        w = +w.toPrecision(12);
        if (vals.indexOf(w) < 0) {
          minor.push(w);
        }
      }
    }
    return { vals: vals, text: vals.map(tickLabel), minor: minor };
  }

  // Layout keys of the x-axes that get the full-number labels (log particle-size axes whose
  // tick spacing / number format has not been set by hand in the Axes tab)
  function logTickAxes(ctx, layout) {
    const axisStyle = ctx.style.axes.x;
    if (G5.KIND_INFO[ctx.kind].x !== "size" || axisStyle.type !== "log" || axisStyle.dtick !== "" ||
        axisStyle.sci || axisStyle.decimals !== "") {
      return [];
    }
    return Object.keys(layout).filter(function (key) {
      return /^xaxis\d*$/.test(key) && layout[key] && layout[key].type === "log";
    });
  }

  // Writes the full-number tick labels for the given range into one Plotly axis
  function applyLogTicks(ax, range) {
    const ticks = Array.isArray(range) ? logSizeTicks(range) : null;
    if (!ticks || !ticks.vals.length) {
      return;
    }
    ax.tickmode = "array";
    ax.tickvals = ticks.vals;
    ax.ticktext = ticks.text;
    if (ax.minor) {
      ax.minor.tickmode = "array";
      ax.minor.tickvals = ticks.minor;
    }
  }

  // ===== DISTRIBUTOR: WHICH GRAPH IS BUILT? =====
  // Calls the builder that belongs to the kind of graph; it fills fig with traces, axes and notes
  function buildKind(ctx, fig) {
    switch (ctx.kind) {
      case "q3":
        buildQ3(ctx, fig);
        break;
      case "q3d":
      case "q3dmulti":
        buildDensity(ctx, fig);
        break;
      case "dq3grouped":
        buildGrouped(ctx, fig);
        break;
      case "quantcmp":
        buildQuantCmp(ctx, fig);
        break;
      case "q3diff":
        buildQ3Diff(ctx, fig);
        break;
      case "flow":
        buildFlow(ctx, fig);
        break;
      default:
        throw new Error("Unknown graph kind " + ctx.kind);
    }
  }

  // Plotly settings of the graph title with its subtitle
  function titleLayout(text, title, subtitle) {
    const align = text.titleAlign;
    const out = {
      text: G5.rich(title || ""),
      xref: "container",
      x: align === "left" ? 0.02 : (align === "right" ? 0.98 : 0.5),
      xanchor: align === "left" ? "left" : (align === "right" ? "right" : "center"),
      yref: "container",
      y: 0.985,
      yanchor: "top",
      font: fontObj(text.fontFamily, text.titleSize, text.titleColor, text.titleBold, text.titleItalic),
      pad: { t: 4, b: 4 }
    };
    if (subtitle) {
      out.subtitle = {
        text: G5.rich(subtitle),
        font: {
          family: text.fontFamily, size: Math.max(9, Math.round(text.titleSize * 0.66)), color: text.titleColor
        }
      };
    }
    return out;
  }

  // ===== PUT THE COMPLETE CHART TOGETHER =====
  // INPUT: data and appearance. OUTPUT: traces and layout for Plotly.
  /*
   * buildFigure(ctx, opt) — opt.export: export settings (title/legend/annotations/transparent),
   * opt.size: {width, height} in layout px, opt.view: axis ranges to freeze (current zoom).
   */
  // Builds the complete Plotly figure (traces + layout) of one graph from its data and style
  function buildFigure(ctx, opt) {
    opt = opt || {};
    const style = ctx.style;
    const appearance = style.appearance;
    const text = style.text;
    const exportOpts = opt.export || null;
    const fig = {
      data: [], layout: {}, shapes: [], shapeMap: [], anns: [], annMap: [], userAnns: [], userAnnMap: [],
      userShapes: [], userShapeMap: [], notes: [], qlists: {}, sizeAxes: []
    };
    const includeUser = !exportOpts || exportOpts.annotations;
    buildKind(ctx, fig);
    addUserAnnotations(ctx, fig, includeUser);
    addSessionOverlays(ctx, fig, includeUser && !exportOpts);
    const layout = fig.layout;
    const defaults = G5.defaultTexts(ctx);
    const title = text.title !== null && text.title !== undefined ? text.title : defaults.title;
    const subtitle = text.subtitle !== null && text.subtitle !== undefined ? text.subtitle : defaults.subtitle;
    const showTitle = text.showTitle && (!exportOpts || exportOpts.title) && (title || subtitle);
    const transparent = exportOpts && exportOpts.transparent;
    layout.font = { family: appearance.fontFamily, size: appearance.fontSize, color: appearance.fontColor };
    layout.paper_bgcolor = transparent ? "rgba(0,0,0,0)" : appearance.paperBg;
    layout.plot_bgcolor = transparent ? "rgba(0,0,0,0)" : appearance.plotBg;
    layout.margin = {
      l: appearance.marginL, r: appearance.marginR,
      t: showTitle ? appearance.marginT : Math.min(appearance.marginT, 36), b: appearance.marginB, pad: 0,
      autoexpand: true
    };
    if (showTitle) {
      layout.title = titleLayout(text, title, subtitle);
    } else {
      layout.title = { text: "" };
    }
    layout.showlegend = style.legend.show && (!exportOpts || exportOpts.legend);
    layout.legend = legendLayout(style);
    layout.hovermode = ctx.state && ctx.state.queryClick ? false : "closest";
    layout.hoverlabel = {
      font: { family: appearance.fontFamily, size: Math.max(11, appearance.fontSize - 1) }, align: "left"
    };
    if (ctx.state && ctx.state.spikes && !exportOpts) {
      layout.spikedistance = -1;
    }
    layout.dragmode = ctx.state ? (ctx.state.queryClick ? false : ctx.state.dragmode) : "zoom";
    layout.uirevision = ctx.id + "|" + (ctx.state ? ctx.state.uirev : 0);
    layout.shapes = fig.userShapes.concat(fig.shapes);
    layout.annotations = fig.userAnns.concat(fig.anns);
    fig.annIndex = fig.userAnnMap.concat(fig.annMap);
    fig.shapeIndex = fig.userShapeMap.concat(fig.shapeMap);
    if (opt.size) {
      layout.width = opt.size.width;
      layout.height = opt.size.height;
      layout.autosize = false;
    }
    if (opt.view) {
      Object.keys(opt.view).forEach(function (key) {
        if (layout[key]) {
          layout[key].range = opt.view[key].slice();
          layout[key].autorange = false;
        }
      });
    }
    fig.logTickAxes = logTickAxes(ctx, layout);
    fig.logTickAxes.forEach(function (key) {
      applyLogTicks(layout[key], layout[key].range);
    });
    return fig;
  }
  G5Graphs._buildFigure = buildFigure;

  // textEdit: { title, axes, legend } - which texts can be edited by clicking them in the graph.
  // The app's own toolbar replaces Plotly's mode bar, so only one toolbar is shown.
  function plotConfig(staticMode, textEdit) {
    const editable = textEdit || {};
    return {
      responsive: true,
      scrollZoom: !staticMode,
      displaylogo: false,
      displayModeBar: false,
      modeBarButtonsToRemove: ["toImage", "sendDataToCloud", "lasso2d", "select2d"],
      edits: {
        annotationPosition: true, annotationTail: true, annotationText: false, axisTitleText: !!editable.axes,
        titleText: !!editable.title, legendText: !!editable.legend, legendPosition: false, shapePosition: false
      },
      doubleClick: "reset+autosize",
      showTips: false
    };
  }

  // Direct text editing only where every editable text exists: Plotly shows a grey
  // "Click to enter ..." placeholder for empty editable titles, which would clutter the graph.
  function textEditFor(fig) {
    const layout = fig.layout;
    let axes = true;
    Object.keys(layout).forEach(function (key) {
      if (/^[xy]axis\d*$/.test(key) && !(layout[key].title && layout[key].title.text)) {
        axes = false;
      }
    });
    return {
      title: !!(layout.title && layout.title.text),
      axes: axes && !!layout.xaxis && !!layout.yaxis && !layout.xaxis2 && !layout.yaxis2,
      legend: !!layout.showlegend
    };
  }

  // Shared with the other graph files (they use these names as G5.name)
  G5.defaultSeriesName = defaultSeriesName;
  G5.seriesName = seriesName;
  G5.methodText = methodText;
  G5.refInfo = refInfo;
  G5.refResult = refResult;
  G5.refDataset = refDataset;
  G5.sgn = sgn;
  G5.BASIS_TEXT = BASIS_TEXT;
  G5.logSizeTicks = logSizeTicks;
  G5.buildFigure = buildFigure;
  G5.plotConfig = plotConfig;
  G5.textEditFor = textEditFor;
})();
