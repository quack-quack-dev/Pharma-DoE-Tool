// ===== INTERACTIVE GRAPHS 2/9: APPEARANCE =====
// WHAT: Default values and presets for colours, font, axes and legend; storing in the browser.
// USED BY: almost all graph files, e.g. graph.js, figures.js, drawer.js and export.js.
// MAIN FUNCTIONS: baseStyle(), applyPreset(), sanitizeStyle(). Measured values are never touched.
/* =============================================================================
 * Group 5 — Interactive graphs, part 2 of 9: Style model (style.js)
 *
 * The appearance settings of a graph: default values, presets, checking (sanitising) of
 * stored or imported settings, copy/paste of formatting and saving in browser storage.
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
   * Style model: defaults, presets, sanitising of stored / imported settings
   * ---------------------------------------------------------------------- */
  // Default settings of one axis; type is "log", "linear" or "category"
  function axisDefaults(type) {
    return {
      type: type, auto: true, min: "", max: "", ticks: "outside", tickLen: 5, minorTicks: type === "log", dtick: "",
      tickSize: 11, tickColor: "#444444", decimals: "", sci: false, tickAngle: "", lineColor: "#444444", lineWidth: 1,
      show: true, grid: true, minorGrid: type === "log", box: false
    };
  }

  // True if the graph shows more than one batch
  function isMulti(ctx) {
    return ctx.datasets.length > 1;
  }

  // Default settings of one data series (batch); index is its position in the list of batches
  function seriesDefaults(ctx, dataset, index) {
    const multi = isMulti(ctx);
    const bar = G5.KIND_INFO[ctx.kind].bars;
    return {
      name: null, visible: true,
      color: multi ? G5.MULTI_DEFAULT[index % 10] : (dataset.color || G5.COMPARE_COLORS[index % 10]),
      width: multi ? 2.2 : 2.4, dash: "solid",
      opacity: 1, showLines: true, showMarkers: true, markerColor: "", markerSize: multi ? 6 : 7,
      symbol: dataset.symbol || "circle",
      markerLineColor: multi ? "#ffffff" : "", markerLineWidth: multi ? 1 : 0, showExt: true,
      fillColor: "", barOpacity: bar && ctx.kind !== "flow" ? (multi && ctx.kind !== "q3dmulti" ? 0.85 : 0.88) : 0.9,
      barLineColor: multi || ctx.kind === "flow" ? "#ffffff" : "#1f2933", barLineWidth: 1
    };
  }

  // Default title and axis labels of the cumulative distribution graph (kind "q3")
  function defaultTextsQ3(multi, individual, prefix) {
    if (multi) {
      return {
        title: "Cumulative size distribution Q₃ – batch comparison",
        subtitle: "Dots on the 50 % line mark each batch's D50",
        x: "Sieve aperture x [µm]", y: "Cumulative undersize Q₃ [%]"
      };
    }
    return {
      title: individual ? prefix + "Cumulative undersize Q₃" : "Cumulative Size Distribution Q₃ (Ph. Eur. 2.9.38)",
      subtitle: "", x: "Particle size aperture x [µm]", y: "Cumulative distribution Q₃ [%]"
    };
  }

  // Default title and axis labels of the difference-to-reference graph (kind "q3diff")
  function defaultTextsQ3Diff(ctx) {
    const ref = G5.refInfo(ctx);
    const refDataset = ref
      ? ctx.datasets.filter(function (dataset) {
        return dataset.key === ref.key;
      })[0]
      : null;
    return {
      title: "Difference to reference batch ΔQ₃(x)",
      subtitle: refDataset
        ? "Reference: " + G5.seriesName(ctx, refDataset) + " · above 0 = finer, below 0 = coarser than the reference"
        : "",
      x: "Sieve aperture x [µm]", y: "ΔQ₃ = Q₃(batch) − Q₃(ref.) [pp]"
    };
  }

  // OUTPUT: default title and axis labels for each graph.
  // Default title, subtitle and axis labels for a graph (depends on the graph kind and the number of batches)
  function defaultTexts(ctx) {
    const firstDataset = ctx.datasets[0] || {};
    const multi = isMulti(ctx);
    // Graph ids starting with "cmp.ind." are the per-batch graphs in the comparison view
    const individual = ctx.id.indexOf("cmp.ind.") === 0;
    const prefix = individual ? firstDataset.name + " – " : "";
    switch (ctx.kind) {
      case "q3":
        return defaultTextsQ3(multi, individual, prefix);
      case "q3d":
        return {
          title: individual ? prefix + "Density distribution q₃" : "Density Size Distribution q₃ (ISO 9276-1)",
          subtitle: "", x: "Particle size x [µm]", y: "Density distribution q₃ [%/µm]"
        };
      case "q3dmulti":
        return {
          title: ctx.style && ctx.style.bars && ctx.style.bars.mode === "overlay"
            ? "Density distribution q₃ – overlay of all batches"
            : "Density distribution q₃ – one panel per batch (same axes)",
          subtitle: "", x: "Particle size x [µm]", y: "Density q₃ [%/µm]"
        };
      case "dq3grouped":
        return {
          title: "Mass share per size class – batch comparison",
          subtitle: "Share of the sample mass in each sieve class (ΔQ₃)",
          x: "Size class [µm]", y: "Mass share per class ΔQ₃ [%]"
        };
      case "quantcmp":
        return {
          title: "Characteristic quantiles D10 / D50 / D90 – batch comparison",
          subtitle: "Line spans D10 to D90; large marker = D50", x: "Particle size x [µm]", y: ""
        };
      case "q3diff":
        return defaultTextsQ3Diff(ctx);
      case "flow":
        return {
          title: "Flowability comparison (Ph. Eur. 2.9.36)", subtitle: "Shaded = good flow or better", x: "", y: ""
        };
      default:
        return { title: "Graph", subtitle: "", x: "x", y: "y" };
    }
  }

  // Default graph height in pixels (graphs with one row or panel per batch grow with the number of batches)
  function defaultHeight(ctx) {
    if (ctx.kind === "q3dmulti") {
      return Math.max(380, 150 * ctx.datasets.length + 130);
    }
    if (ctx.kind === "flow") {
      return Math.max(300, 46 * ctx.datasets.length + 190);
    }
    if (ctx.kind === "quantcmp") {
      return Math.max(300, 44 * ctx.datasets.length + 190);
    }
    return 460;
  }

  // Default legend settings for a graph
  function legendDefaults(ctx, multi) {
    let position;
    if (ctx.kind === "dq3grouped" || ctx.kind === "q3dmulti" || ctx.kind === "q3diff") {
      position = "top-right";
    } else {
      position = ctx.kind === "q3" && !multi ? "bottom-right" : "top-left";
    }
    return {
      show: ["quantcmp", "flow"].indexOf(ctx.kind) < 0 && !(ctx.kind === "q3d" && !multi), title: multi ? "Batch" : "",
      position: position,
      inside: ctx.kind !== "q3dmulti", orientation: "v", fontSize: 11, fontColor: "#1c2825", bg: "#ffffff",
      bgOpacity: 0.92, border: "#cfcec8", borderWidth: 1, order: []
    };
  }

  // Default settings of the D10 / D50 / D90 markers for a graph
  function quantileDefaults(ctx, multi) {
    return {
      D10: !multi || ctx.kind === "quantcmp", D50: true, D90: !multi || ctx.kind === "quantcmp",
      style: multi && ctx.kind === "q3" ? "points" : "lines", hLines: ctx.kind === "q3",
      labels: !multi || ctx.kind === "q3dmulti",
      labelSize: 10.5, labelDecimals: 1, labelPos: "top", labelSide: "right", color: G5.ORIGINAL_Q_COLOR,
      width: 1.6, dash: "dash",
      hLineColor: "#8a8a8a", custom: [], series: {}, labelOffsets: {}, refDelta: true
    };
  }

  // ===== DEFAULT APPEARANCE OF A GRAPH =====
  // OUTPUT: complete set of all settings; every change starts from it.
  // Builds the complete default style object for a graph (before a preset is applied)
  function baseStyle(ctx) {
    const info = G5.KIND_INFO[ctx.kind];
    const multi = isMulti(ctx);
    const xType = info.x === "size" ? "log" : (info.x === "category" ? "category" : "linear");
    const yType = info.y === "category" ? "category" : "linear";
    const height = defaultHeight(ctx);
    const st = {
      v: G5.SCHEMA_VERSION,
      preset: "original",
      text: {
        title: null, subtitle: null, showTitle: true, xLabel: null, yLabel: null, titleSize: 16, labelSize: 13,
        fontFamily: G5.FONT_DEFAULT, titleColor: "#1c2825", labelColor: "#1c2825", titleBold: true, titleItalic: false,
        labelBold: true, labelItalic: false, titleAlign: multi ? "left" : "center"
      },
      axes: { x: axisDefaults(xType), y: axisDefaults(yType) },
      legend: legendDefaults(ctx, multi),
      appearance: {
        paperBg: "#ffffff", plotBg: "#ffffff", gridColor: "#9aa5a1", gridWidth: 1, gridOpacity: 0.45,
        gridDash: multi ? "solid" : "dash",
        width: 0, height: height, aspect: 0, marginL: 78, marginR: 28, marginT: 84, marginB: 64,
        fontFamily: G5.FONT_DEFAULT, fontSize: 12, fontColor: "#1c2825"
      },
      series: {},
      highlight: { key: "", dim: 0.2 },
      bars: { mode: ctx.kind === "q3dmulti" ? "panels" : (ctx.kind === "dq3grouped" ? "group" : "overlay") },
      quantiles: quantileDefaults(ctx, multi),
      annotations: [],
      inspector: { decimals: 2, pinHighlight: true, guides: true },
      export: {
        filename: "", format: "png", unit: "cm", width: 17, height: 10, dpi: 300, transparent: false,
        title: true, legend: true, annotations: true, view: "current"
      }
    };
    if (ctx.kind === "q3" && multi) {
      st.quantiles.hLines = true;
    }
    if (ctx.kind === "q3" && multi) {
      st.quantiles.D10 = false;
      st.quantiles.D90 = false;
    }
    if (ctx.kind === "flow") {
      st.axes.x.minorTicks = false;
      st.axes.x.minorGrid = false;
      st.appearance.gridDash = "solid";
    }
    ctx.datasets.forEach(function (dataset, index) {
      st.series[dataset.key] = seriesDefaults(ctx, dataset, index);
    });
    return st;
  }

  // ===== READY-MADE PRESETS =====
  // Built-in appearance presets. In "v", null means "keep the default of the graph".
  const PRESETS = {
    original: {
      label: "Original application style",
      v: {
        paperBg: "#ffffff", plotBg: "#ffffff", fontFamily: G5.FONT_DEFAULT, fontSize: 12, fontColor: "#1c2825",
        titleSize: 16, labelSize: 13, titleColor: "#1c2825", labelColor: "#1c2825", titleBold: true, labelBold: true,
        gridColor: "#9aa5a1", gridOpacity: 0.45, gridWidth: 1, axisLine: "#444444", tickColor: "#444444",
        tickSize: 11, ticks: "outside", box: false, palette: null, lineWidth: null, markerSize: null,
        dashes: null, symbols: null, fills: null, qColor: G5.ORIGINAL_Q_COLOR, legendBg: "#ffffff",
        legendBorder: "#cfcec8", legendFont: "#1c2825", legendSize: 11, barLine: null, qLabelSize: 10.5
      }
    },
    publication: {
      label: "Scientific publication",
      v: {
        paperBg: "#ffffff", plotBg: "#ffffff", fontFamily: "Arial, Helvetica, sans-serif", fontSize: 12,
        fontColor: "#000000", titleSize: 14, labelSize: 13, titleColor: "#000000", labelColor: "#000000",
        titleBold: true, labelBold: false, gridColor: "#bdbdbd", gridOpacity: 0.5, gridWidth: 0.8,
        gridDash: "solid", axisLine: "#000000", tickColor: "#000000", tickSize: 11, ticks: "inside", box: true,
        palette: G5.PUBLICATION, lineWidth: 1.6, markerSize: 6, dashes: null, symbols: null, fills: null,
        qColor: "#000000", legendBg: "#ffffff", legendBorder: "#000000", legendFont: "#000000", legendSize: 10.5,
        barLine: "#000000", qLabelSize: 10
      }
    },
    bw: {
      label: "Minimal black & white",
      v: {
        paperBg: "#ffffff", plotBg: "#ffffff", fontFamily: "Arial, Helvetica, sans-serif", fontSize: 12,
        fontColor: "#000000", titleSize: 15, labelSize: 13, titleColor: "#000000", labelColor: "#000000",
        titleBold: true, labelBold: false, gridColor: "#9e9e9e", gridOpacity: 0.35, gridWidth: 0.8,
        gridDash: "dot", axisLine: "#000000", tickColor: "#000000", tickSize: 11, ticks: "outside", box: true,
        palette: G5.BW_LINES, lineWidth: 1.8, markerSize: 7, dashes: G5.BW_DASHES, symbols: G5.BW_SYMBOLS,
        fills: G5.BW_FILLS, qColor: "#000000", legendBg: "#ffffff", legendBorder: "#000000", legendFont: "#000000",
        legendSize: 10.5, barLine: "#000000", qLabelSize: 10
      }
    },
    colorblind: {
      label: "Colour-blind friendly (Okabe–Ito)",
      v: {
        paperBg: "#ffffff", plotBg: "#ffffff", fontFamily: G5.FONT_DEFAULT, fontSize: 12, fontColor: "#1c2825",
        titleSize: 16, labelSize: 13, titleColor: "#1c2825", labelColor: "#1c2825", titleBold: true, labelBold: true,
        gridColor: "#9aa5a1", gridOpacity: 0.4, gridWidth: 1, axisLine: "#444444", tickColor: "#444444",
        tickSize: 11, ticks: "outside", box: false, palette: G5.OKABE_ITO, lineWidth: 2.4, markerSize: 7,
        dashes: null,
        symbols: [
          "circle", "square", "triangle-up", "diamond", "triangle-down",
          "cross", "x", "hexagon", "triangle-left", "triangle-right"
        ],
        fills: null, qColor: "#000000", legendBg: "#ffffff", legendBorder: "#cfcec8", legendFont: "#1c2825",
        legendSize: 11, barLine: null, qLabelSize: 10.5
      }
    },
    presentation: {
      label: "Presentation (large fonts)",
      v: {
        paperBg: "#ffffff", plotBg: "#ffffff", fontFamily: "Arial, Helvetica, sans-serif", fontSize: 16,
        fontColor: "#111111", titleSize: 24, labelSize: 19, titleColor: "#111111", labelColor: "#111111",
        titleBold: true, labelBold: true, gridColor: "#9aa5a1", gridOpacity: 0.4, gridWidth: 1.2,
        axisLine: "#222222", tickColor: "#222222", tickSize: 15, ticks: "outside", box: false, palette: null,
        lineWidth: 3.6, markerSize: 10, dashes: null, symbols: null, fills: null, qColor: G5.ORIGINAL_Q_COLOR,
        legendBg: "#ffffff", legendBorder: "#9a9a9a", legendFont: "#111111", legendSize: 15, barLine: null,
        qLabelSize: 14
      }
    },
    dark: {
      label: "Dark mode",
      v: {
        paperBg: "#1b1f23", plotBg: "#22272e", fontFamily: G5.FONT_DEFAULT, fontSize: 12, fontColor: "#e6edf3",
        titleSize: 16, labelSize: 13, titleColor: "#e6edf3", labelColor: "#e6edf3", titleBold: true, labelBold: true,
        gridColor: "#8b949e", gridOpacity: 0.3, gridWidth: 1, axisLine: "#8b949e", tickColor: "#c9d1d9",
        tickSize: 11, ticks: "outside", box: false, palette: G5.DARK, lineWidth: null, markerSize: null,
        dashes: null, symbols: null, fills: null, qColor: "#d7a6ff", legendBg: "#22272e", legendBorder: "#444c56",
        legendFont: "#e6edf3", legendSize: 11, barLine: "#0d1117", qLabelSize: 10.5
      }
    }
  };
  G5Graphs.PRESETS = PRESETS;

  // Applies the colours, line widths and marker shapes of a preset to every data series of a style
  function applyPresetToSeries(st, name, values, ctx) {
    ctx.datasets.forEach(function (dataset, index) {
      const series = st.series[dataset.key] || (st.series[dataset.key] = seriesDefaults(ctx, dataset, index));
      const def = seriesDefaults(ctx, dataset, index);
      series.color = values.palette ? values.palette[index % values.palette.length] : def.color;
      if (!isMulti(ctx) && values.palette && name !== "bw") {
        series.color = values.palette[index % values.palette.length];
      }
      series.width = values.lineWidth != null ? values.lineWidth : def.width;
      series.markerSize = values.markerSize != null ? values.markerSize : def.markerSize;
      series.dash = values.dashes ? values.dashes[index % values.dashes.length] : "solid";
      series.symbol = values.symbols ? values.symbols[index % values.symbols.length] : def.symbol;
      series.fillColor = values.fills ? values.fills[index % values.fills.length] : "";
      series.markerColor = "";
      series.opacity = 1;
      series.barLineColor = values.barLine || def.barLineColor;
      series.markerLineColor = name === "dark" && isMulti(ctx) ? "#1b1f23" : def.markerLineColor;
    });
  }

  // Tracks whether the application page is currently in Dark mode
  G5.appDark = typeof document !== "undefined" &&
    document.documentElement.getAttribute("data-theme") === "dark";

  // Keeps the "original" application preset aligned with the active Light / Dark page theme
  // while preserving series colours (such as single-sieve blue #2a78d6 and comparison batch colours).
  function syncOriginalThemeSurface(st, ctx) {
    if (!st || st.preset !== "original") {
      return st;
    }
    const dark = !!G5.appDark;
    const multi = isMulti(ctx);
    st.appearance.paperBg = dark ? "#161b22" : "#ffffff";
    st.appearance.plotBg = dark ? "#1c2128" : "#ffffff";
    st.appearance.fontColor = dark ? "#e6edf3" : "#1c2825";
    st.appearance.gridColor = dark ? "#6e7681" : "#9aa5a1";
    st.appearance.gridOpacity = dark ? 0.32 : 0.45;
    st.text.titleColor = dark ? "#e6edf3" : "#1c2825";
    st.text.labelColor = dark ? "#c9d1d9" : "#1c2825";
    ["x", "y"].forEach(function (axisName) {
      st.axes[axisName].lineColor = dark ? "#8b949e" : "#444444";
      st.axes[axisName].tickColor = dark ? "#c9d1d9" : "#444444";
    });
    st.legend.bg = dark ? "#1c2128" : "#ffffff";
    st.legend.border = dark ? "#30363d" : "#cfcec8";
    st.legend.fontColor = dark ? "#e6edf3" : "#1c2825";
    st.quantiles.color = dark ? "#d2a8ff" : G5.ORIGINAL_Q_COLOR;
    st.quantiles.hLineColor = dark ? "#8b949e" : "#8a8a8a";
    ctx.datasets.forEach(function (dataset) {
      const series = st.series[dataset.key];
      if (!series) {
        return;
      }
      if (multi || ctx.kind === "flow") {
        if (series.barLineColor === "#ffffff" || series.barLineColor === "#161b22") {
          series.barLineColor = dark ? "#161b22" : "#ffffff";
        }
        if (multi && (series.markerLineColor === "#ffffff" || series.markerLineColor === "#161b22")) {
          series.markerLineColor = dark ? "#161b22" : "#ffffff";
        }
      } else if (series.barLineColor === "#1f2933" || series.barLineColor === "#0d1117") {
        series.barLineColor = dark ? "#0d1117" : "#1f2933";
      }
    });
    return st;
  }

  // Applies a preset, e.g. for printing in black and white.
  // Applies a built-in preset (by name) to a style object and returns that style
  function applyPreset(st, name, ctx) {
    const preset = PRESETS[name];
    if (!preset) {
      return st;
    }
    const values = preset.v;
    const appearance = st.appearance;
    const text = st.text;
    const legend = st.legend;
    const quantiles = st.quantiles;
    st.preset = name;
    appearance.paperBg = values.paperBg;
    appearance.plotBg = values.plotBg;
    appearance.fontFamily = values.fontFamily;
    appearance.fontSize = values.fontSize;
    appearance.fontColor = values.fontColor;
    appearance.gridColor = values.gridColor;
    appearance.gridOpacity = values.gridOpacity;
    appearance.gridWidth = values.gridWidth;
    if (values.gridDash) {
      appearance.gridDash = values.gridDash;
    } else {
      appearance.gridDash = isMulti(ctx) ? "solid" : "dash";
    }
    text.fontFamily = values.fontFamily;
    text.titleSize = values.titleSize;
    text.labelSize = values.labelSize;
    text.titleColor = values.titleColor;
    text.labelColor = values.labelColor;
    text.titleBold = values.titleBold;
    text.labelBold = values.labelBold;
    ["x", "y"].forEach(function (axisName) {
      const axis = st.axes[axisName];
      axis.lineColor = values.axisLine;
      axis.tickColor = values.tickColor;
      axis.tickSize = values.tickSize;
      axis.ticks = values.ticks;
      axis.box = values.box;
    });
    legend.bg = values.legendBg;
    legend.border = values.legendBorder;
    legend.fontColor = values.legendFont;
    legend.fontSize = values.legendSize;
    quantiles.color = values.qColor;
    quantiles.labelSize = values.qLabelSize;
    applyPresetToSeries(st, name, values, ctx);
    if (name === "original") {
      syncOriginalThemeSurface(st, ctx);
    }
    return st;
  }

  // Typed shallow merge: only keys known in `def` with a compatible type are taken from `sto`.
  function mergeTyped(def, sto) {
    const out = G5.clone(def);
    if (!G5.isObj(sto)) {
      return out;
    }
    Object.keys(def).forEach(function (key) {
      const defaultValue = def[key];
      const storedValue = sto[key];
      if (storedValue === undefined) {
        return;
      }
      if (defaultValue === null) {
        if (storedValue === null || typeof storedValue === "string") {
          out[key] = storedValue;
        }
        return;
      }
      if (Array.isArray(defaultValue)) {
        if (Array.isArray(storedValue)) {
          out[key] = G5.clone(storedValue);
        }
        return;
      }
      if (G5.isObj(defaultValue)) {
        return; // nested objects are handled explicitly by the caller
      }
      if (typeof defaultValue === "number") {
        if (typeof storedValue === "number" && isFinite(storedValue)) {
          out[key] = storedValue;
        }
        return;
      }
      if (typeof defaultValue === typeof storedValue) {
        out[key] = storedValue;
      }
    });
    return out;
  }

  const ANN_TYPES = ["text", "arrow", "hline", "vline", "point", "xrange", "region"];

  // Checks one stored annotation and returns a clean copy with safe values, or null if it is unusable
  function sanitizeAnnotation(a) {
    if (!G5.isObj(a) || ANN_TYPES.indexOf(a.type) < 0) {
      return null;
    }
    const out = {
      id: typeof a.id === "string" ? a.id.slice(0, 40) : G5.uid(), type: a.type,
      text: typeof a.text === "string" ? a.text.slice(0, 300) : "",
      color: G5.isHex(a.color) ? a.color : "#c0392b", fontSize: G5.clamp(G5.num(a.fontSize, 12), 6, 60),
      width: G5.clamp(G5.num(a.width, 1.5), 0.2, 12),
      dash: G5.DASHES.some(function (d) { return d[0] === a.dash; }) ? a.dash : "solid",
      opacity: G5.clamp(G5.num(a.opacity, a.type === "xrange" || a.type === "region" ? 0.18 : 1), 0, 1),
      x: G5.num(a.x, null), y: G5.num(a.y, null), x2: G5.num(a.x2, null), y2: G5.num(a.y2, null),
      ax: G5.num(a.ax, -40), ay: G5.num(a.ay, -40)
    };
    return out;
  }

  // Takes over the stored axis settings; the axis type may only be changed between "log" and "linear"
  function sanitizeAxes(st, def, stored) {
    if (G5.isObj(stored.axes)) {
      ["x", "y"].forEach(function (axisName) {
        st.axes[axisName] = mergeTyped(def.axes[axisName], stored.axes[axisName]);
        if (def.axes[axisName].type === "category") {
          st.axes[axisName].type = "category";
        } else if (["log", "linear"].indexOf(st.axes[axisName].type) < 0) {
          st.axes[axisName].type = def.axes[axisName].type;
        }
      });
    }
  }

  // Takes over the stored quantile settings (custom quantiles, per-batch settings, moved labels)
  function sanitizeQuantiles(st, def, stored) {
    const quantileDefault = def.quantiles;
    const quantileStored = G5.isObj(stored.quantiles) ? stored.quantiles : {};
    st.quantiles = mergeTyped(quantileDefault, quantileStored);
    st.quantiles.custom = (Array.isArray(quantileStored.custom) ? quantileStored.custom : []).map(Number)
      .filter(function (q) { return isFinite(q) && q > 0 && q < 100; }).slice(0, 12);
    st.quantiles.series = {};
    if (G5.isObj(quantileStored.series)) {
      Object.keys(quantileStored.series).slice(0, 60).forEach(function (key) {
        st.quantiles.series[key] = mergeTyped({ show: true, color: "", dash: "" }, quantileStored.series[key]);
      });
    }
    st.quantiles.labelOffsets = {};
    if (G5.isObj(quantileStored.labelOffsets)) {
      Object.keys(quantileStored.labelOffsets).slice(0, 200).forEach(function (key) {
        const offset = quantileStored.labelOffsets[key];
        if (G5.isObj(offset) && G5.fin(offset.x) && G5.fin(offset.y)) {
          st.quantiles.labelOffsets[key] = { x: offset.x, y: offset.y };
        }
      });
    }
  }

  // Takes over the stored settings of each data series (batch)
  function sanitizeSeries(st, def, stored, ctx) {
    // Series: current datasets get stored settings by key; orphans (renamed batches) are kept but unused.
    st.series = {};
    if (G5.isObj(stored.series)) {
      Object.keys(stored.series).slice(0, 80).forEach(function (key) {
        st.series[key] = mergeTyped(seriesDefaults(ctx, { color: "#2a78d6" }, 0), stored.series[key]);
      });
    }
    ctx.datasets.forEach(function (dataset) {
      st.series[dataset.key] = st.series[dataset.key]
        ? mergeTyped(def.series[dataset.key], stored.series[dataset.key])
        : G5.clone(def.series[dataset.key]);
    });
  }

  // ===== CHECK STORED SETTINGS =====
  // Replaces missing or broken values with default values, so that the graph never crashes.
  // Checks stored or imported settings and returns a complete, valid style (defaults fill every gap)
  function sanitizeStyle(ctx, stored) {
    const def = applyPreset(baseStyle(ctx), "original", ctx);
    if (!G5.isObj(stored) || stored.v !== G5.SCHEMA_VERSION) {
      return def;
    }
    const st = G5.clone(def);
    st.preset = typeof stored.preset === "string" ? stored.preset : def.preset;
    ["text", "legend", "appearance", "highlight", "bars", "inspector", "export"].forEach(function (section) {
      st[section] = mergeTyped(def[section], stored[section]);
    });
    sanitizeAxes(st, def, stored);
    st.legend.order = (st.legend.order || []).filter(function (key) {
      return typeof key === "string";
    }).slice(0, 50);
    sanitizeQuantiles(st, def, stored);
    sanitizeSeries(st, def, stored, ctx);
    st.annotations = (Array.isArray(stored.annotations) ? stored.annotations : [])
      .map(sanitizeAnnotation).filter(Boolean).slice(0, 100);
    if (st.appearance.height < 200) {
      st.appearance.height = 200;
    }
    if (st.preset === "original") {
      syncOriginalThemeSurface(st, ctx);
    }
    return st;
  }

  // Returns a deep copy of an object without the listed keys
  function omitKeys(source, keys) {
    const copy = G5.clone(source);
    keys.forEach(function (key) {
      delete copy[key];
    });
    return copy;
  }

  // Returns the five quantile settings that count as formatting (colour, width, dash, label size, line colour)
  function quantileFormat(quantiles) {
    return {
      color: quantiles.color, width: quantiles.width, dash: quantiles.dash, labelSize: quantiles.labelSize,
      hLineColor: quantiles.hLineColor
    };
  }

  // Formatting = everything except content (titles, labels, names, ranges, visibility, annotations).
  function extractFormat(st, ctx) {
    return {
      schema: G5.SCHEMA + "-format", v: G5.SCHEMA_VERSION, preset: st.preset,
      appearance: omitKeys(st.appearance, ["height", "width", "aspect"]),
      text: omitKeys(st.text, ["title", "subtitle", "xLabel", "yLabel", "showTitle"]),
      legend: omitKeys(st.legend, ["title", "order", "position", "inside", "show"]),
      axes: {
        x: omitKeys(st.axes.x, ["type", "auto", "min", "max", "dtick"]),
        y: omitKeys(st.axes.y, ["type", "auto", "min", "max", "dtick"])
      },
      quantiles: quantileFormat(st.quantiles),
      series: ctx.datasets.map(function (dataset) {
        return omitKeys(st.series[dataset.key], ["name", "visible", "showExt"]);
      })
    };
  }

  // Applies copied formatting (made by extractFormat) to a style; the content of the graph stays as it is
  function applyFormat(st, format, ctx) {
    if (!G5.isObj(format)) {
      return st;
    }
    if (typeof format.preset === "string") {
      st.preset = format.preset;
    }
    ["appearance", "text", "legend"].forEach(function (section) {
      if (G5.isObj(format[section])) {
        st[section] = mergeTyped(st[section], Object.assign({}, st[section], format[section]));
      }
    });
    if (G5.isObj(format.axes)) {
      ["x", "y"].forEach(function (axisName) {
        if (G5.isObj(format.axes[axisName])) {
          const keepType = st.axes[axisName].type;
          st.axes[axisName] = mergeTyped(
            st.axes[axisName], Object.assign({}, st.axes[axisName], format.axes[axisName])
          );
          st.axes[axisName].type = keepType;
        }
      });
    }
    if (G5.isObj(format.quantiles)) {
      st.quantiles = Object.assign(st.quantiles, mergeTyped(quantileFormat(st.quantiles), format.quantiles));
    }
    if (Array.isArray(format.series) && format.series.length) {
      ctx.datasets.forEach(function (dataset, index) {
        const source = format.series[index % format.series.length];
        const current = st.series[dataset.key];
        st.series[dataset.key] = mergeTyped(current, Object.assign(
          {}, current, source, { name: current.name, visible: current.visible, showExt: current.showExt }
        ));
      });
    }
    return st;
  }

  // Load the saved styles and preferences once, when the page starts
  G5.STYLES = G5.lsGet(G5.LS_STYLES, {});
  if (!G5.isObj(G5.STYLES)) {
    G5.STYLES = {};
  }
  G5.PREFS = G5.lsGet(G5.LS_PREFS, {});
  if (!G5.isObj(G5.PREFS)) {
    G5.PREFS = {};
  }
  if (typeof G5.PREFS.sync !== "boolean") {
    G5.PREFS.sync = true;
  }

  // Saves all graph styles in the browser storage (at most once per 300 ms)
  const persistStyles = G5.debounce(function () {
    if (!G5.lsSet(G5.LS_STYLES, G5.STYLES)) {
      G5.toast("Graph settings could not be saved in browser storage (storage full or disabled).", true);
    }
  }, 300);

  // Remembers the appearance of a graph in the browser.
  // Remembers the style of one graph (by graph id) and schedules saving
  function storeStyle(id, st) {
    G5.STYLES[id] = st;
    persistStyles();
  }

  // Returns the presets the user saved (an empty object if there are none)
  function userPresets() {
    const presets = G5.lsGet(G5.LS_PRESETS, {});
    return G5.isObj(presets) ? presets : {};
  }

  // Shared with the other graph files (they use these names as G5.name)
  G5.isMulti = isMulti;
  G5.defaultTexts = defaultTexts;
  G5.PRESETS = PRESETS;
  G5.applyPreset = applyPreset;
  G5.syncOriginalThemeSurface = syncOriginalThemeSurface;
  G5.sanitizeAnnotation = sanitizeAnnotation;
  G5.sanitizeStyle = sanitizeStyle;
  G5.extractFormat = extractFormat;
  G5.applyFormat = applyFormat;
  G5.persistStyles = persistStyles;
  G5.storeStyle = storeStyle;
  G5.userPresets = userPresets;
})();
