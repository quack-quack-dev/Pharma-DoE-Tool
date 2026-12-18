/* =============================================================================
 * Group 5 — Interactive graph rendering & customization system (graphs.js)
 * Offline: uses the locally served /vendor/plotly.min.js only.
 * Layers: (1) numerical data from the Python backend (unrounded JSON),
 *         (2) figure building from data + style (pure functions),
 *         (3) Plotly rendering & interaction, (4) style persistence,
 *         (5) data inspection & Q3 queries, (6) export.
 * Visual settings never modify the experimental datasets.
 * ========================================================================== */
(function () {
  "use strict";

  var G = {};
  window.G5Graphs = G;

  var LS_STYLES = "g5.graphs.styles.v1";
  var LS_PRESETS = "g5.graphs.presets.v1";
  var LS_PREFS = "g5.graphs.prefs.v1";
  var LS_CLIP = "g5.graphs.clipboard.v1";
  var SCHEMA = "g5-graph-style";
  var SCHEMA_VERSION = 1;
  var FONT_DEFAULT = "-apple-system, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif";
  var ORIGINAL_Q_COLOR = "#4b3f63";
  var COMPARE_COLORS = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948", "#52514e", "#8c8b85"];
  var OKABE_ITO = ["#0072B2", "#E69F00", "#009E73", "#CC79A7", "#56B4E9", "#D55E00", "#F0E442", "#000000", "#999999", "#882255"];
  // Default for multi-batch graphs: Okabe-Ito (distinguishable with colour-vision deficiencies);
  // the low-contrast yellow is moved to the end so it only appears with 10 batches.
  var MULTI_DEFAULT = ["#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#56B4E9", "#000000", "#882255", "#999999", "#F0E442"];
  var PUBLICATION = ["#000000", "#c0392b", "#1f5fa8", "#2e8b57", "#7b3f9e", "#8c564b", "#d4a017", "#5f6b6d", "#e377c2", "#17becf"];
  var DARK = ["#58c4f6", "#ff8f6b", "#6fdc8c", "#f6c344", "#d7a6ff", "#ff6b9a", "#4dd0c4", "#ff5c5c", "#cfcfcf", "#9ecbff"];
  var BW_LINES = ["#000000", "#3a3a3a", "#000000", "#5a5a5a", "#000000", "#3a3a3a", "#000000", "#5a5a5a", "#000000", "#3a3a3a"];
  var BW_FILLS = ["#2b2b2b", "#8a8a8a", "#c8c8c8", "#565656", "#adadad", "#e0e0e0", "#404040", "#9c9c9c", "#d4d4d4", "#6b6b6b"];
  var BW_DASHES = ["solid", "dash", "dot", "dashdot", "longdash", "solid", "dash", "dot", "dashdot", "longdash"];
  var BW_SYMBOLS = ["circle", "square", "triangle-up", "diamond", "x", "circle-open", "square-open", "triangle-up-open", "diamond-open", "cross"];

  var SYMBOLS = [
    ["circle", "Circle"], ["square", "Square"], ["triangle-up", "Triangle up"], ["triangle-down", "Triangle down"],
    ["triangle-left", "Triangle left"], ["triangle-right", "Triangle right"], ["diamond", "Diamond"], ["cross", "Cross (+)"],
    ["x", "Cross (×)"], ["star", "Star"], ["hexagon", "Hexagon"], ["pentagon", "Pentagon"],
    ["circle-open", "Circle (open)"], ["square-open", "Square (open)"], ["diamond-open", "Diamond (open)"],
    ["triangle-up-open", "Triangle (open)"]
  ];
  var DASHES = [["solid", "Solid"], ["dash", "Dashed"], ["dot", "Dotted"], ["dashdot", "Dash-dotted"], ["longdash", "Long dash"]];
  var FONTS = [
    [FONT_DEFAULT, "System sans-serif (app default)"], ["Arial, Helvetica, sans-serif", "Arial"],
    ["Helvetica, Arial, sans-serif", "Helvetica"], ["Calibri, Carlito, sans-serif", "Calibri"],
    ["Verdana, sans-serif", "Verdana"], ["'DejaVu Sans', Verdana, sans-serif", "DejaVu Sans"],
    ["'Times New Roman', Times, serif", "Times New Roman"], ["Georgia, serif", "Georgia"],
    ["'Courier New', Courier, monospace", "Courier New"]
  ];
  var SPECIAL_CHARS = ["µ", "Δ", "₃", "³", "²", "₁", "₀", "₅", "₉", "⁻", "°", "±", "·", "×", "≤", "≥", "α", "ρ", "σ", "<sub></sub>", "<sup></sup>"];

  // Short reading guides shown in the "How to read this graph" box below each graph
  var READ_HELP = {
    q3: [
      "Each marker is one sieve: Q₃(x) is the mass percentage of the sample that is <b>smaller</b> than the aperture x.",
      "The curve rises from fine (left) to coarse (right). A steep section means that much of the mass lies in that size range.",
      "D10 / D50 / D90 are the particle sizes below which 10 / 50 / 90 % of the mass lie – where the curve crosses 10 / 50 / 90 %.",
      "The dashed segment closes the curve at the assumed upper boundary x<sub>max</sub> (Q₃ = 100 %); it is not a measurement.",
      "Use <b>Read values</b> in the toolbar: move the mouse over the graph to see Q₃ at any size, click to keep it, or type a size or percentage below the graph (interpolated, never extrapolated)."
    ],
    q3d: [
      "Each bar is one sieve class (between two neighbouring apertures). Its height is the density q₃ = ΔQ₃ / Δx in % per µm.",
      "The highest bar marks the most frequent size range (mode); a narrow peak means a narrow size distribution.",
      "On a linear axis the bar <b>area</b> equals the mass share ΔQ₃ of the class.",
      "Vertical lines mark D10 / D50 / D90 taken from the cumulative curve Q₃."
    ],
    q3dmulti: [
      "Each bar is one sieve class; its height is the density q₃ = ΔQ₃ / Δx in % per µm.",
      "All batches use identical axes: compare where each peak lies (coarser = further right) and how wide it is (broader = less uniform).",
      "Vertical lines mark each batch's D50 (more quantiles in Edit Graph → Quantiles)."
    ],
    dq3grouped: [
      "Bars show the mass share ΔQ₃ of each sieve class per batch; the shares of one batch add up to 100 %.",
      "Classes are drawn as equally spaced categories – their true widths differ (see the tooltip).",
      "Compare which batch has more fines (left classes) or more coarse material (right classes)."
    ],
    quantcmp: [
      "Each row is one batch: the line runs from D10 to D90, the large marker is D50.",
      "A row further to the right is a coarser batch; a longer line means a broader distribution (larger span)."
    ],
    q3diff: [
      "Each curve shows ΔQ₃(x) = Q₃(batch) − Q₃(reference) in percentage points (pp) at the sieve apertures of both batches.",
      "Above zero: the batch has <b>more</b> mass below x – it is finer at this size. Below zero: it is coarser.",
      "The zero line is the reference batch. The further a curve lies from zero, the larger the difference in that size range.",
      "Dashed parts lie between the coarsest sieve and the assumed upper boundary x<sub>max</sub> – not measured.",
      "Values between measured apertures are interpolated with each batch's own method (the same as for D10/D50/D90); nothing is extrapolated."
    ],
    flow: [
      "One panel per flow parameter. The shaded green zone up to the dotted line labelled 'good ≤ …' is good flow or better (Ph. Eur. 2.9.36).",
      "For Carr index, Hausner ratio and angle of repose, <b>lower</b> values mean better flow – bars inside the green zone flow well.",
      "Hover over a bar for the Ph. Eur. rating; click it to pin the details."
    ]
  };

  // Value types that occur in each graph kind (shown as a key below the graph, 2f)
  var VALUE_TYPES = {
    measured: ["Measured", "experimental sieve aperture"],
    calculated: ["Calculated", "derived from measured masses"],
    calcflow: ["Calculated", "derived from measured volumes / cone dimensions"],
    interpolated: ["Interpolated", "D-values and read-outs between data points"],
    assumed: ["Assumed", "upper boundary x<sub>max</sub>, not measured"],
    definition: ["Definition", "collecting pan: 0 µm, Q₃ = 0 %"],
    difference: ["Difference", "Q₃(batch) − Q₃(reference), in percentage points"]
  };

  var KIND_INFO = {
    q3: { label: "Cumulative distribution Q₃", x: "size", y: "value", quantiles: true, hLines: true, query: true, bars: false },
    q3d: { label: "Density distribution q₃", x: "size", y: "value", quantiles: true, bars: true },
    q3dmulti: { label: "Density distribution q₃ (multi-batch)", x: "size", y: "value", quantiles: true, bars: true, barModes: [["panels", "One panel per batch (shared axes)"], ["overlay", "Overlaid (same axes, transparent)"]] },
    dq3grouped: { label: "Mass share per class ΔQ₃", x: "category", y: "value", bars: true, barModes: [["group", "Grouped bars side by side"], ["overlay", "Overlaid bars (transparent)"]] },
    quantcmp: { label: "Quantile comparison", x: "size", y: "category", quantiles: false },
    q3diff: { label: "Difference to reference ΔQ₃", x: "size", y: "value", quantiles: false, bars: false },
    flow: { label: "Flowability comparison", x: "multi", y: "category", bars: true }
  };

  /* ------------------------------------------------------------------------
   * Small utilities
   * ---------------------------------------------------------------------- */
  function isObj(v) { return v !== null && typeof v === "object" && !Array.isArray(v); }
  function clone(v) { return v === undefined ? undefined : JSON.parse(JSON.stringify(v)); }
  function esc(v) {
    return String(v == null ? "" : v).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }
  // Escaped text that still allows the scientific markup Plotly understands: <sub>, <sup>, <b>, <i>, <br>
  function rich(v) {
    return esc(v).replace(/&lt;(\/?)(sub|sup|b|i|br)\s*\/?&gt;/gi, function (_m, sl, t) { return "<" + sl + t.toLowerCase() + ">"; });
  }
  // Text safe inside a Plotly hovertemplate literal
  function hv(v) { return rich(v).replace(/%\{/g, "% {"); }
  function fin(v) { return typeof v === "number" && isFinite(v); }
  function num(v, fb) { var n = typeof v === "number" ? v : parseFloat(String(v).replace(",", ".")); return isFinite(n) ? n : fb; }
  function clamp(v, a, b) { return Math.max(a, Math.min(b, v)); }
  function fmt(v, d) {
    if (!fin(v)) return v == null ? "—" : String(v);
    var a = Math.abs(v);
    if (a !== 0 && (a >= 1e9 || a < Math.pow(10, -Math.max(d, 1)) / 2)) return v.toExponential(Math.max(d, 2));
    return v.toFixed(d);
  }
  function fmtQ(q) { return String(+q.toFixed(6)); }
  function log10(v) { return Math.log(v) / Math.LN10; }
  function hexToRgba(hex, a) {
    var h = String(hex || "").trim();
    var m = /^#([0-9a-f]{3}|[0-9a-f]{6})$/i.exec(h);
    if (!m) return h || "rgba(0,0,0," + a + ")";
    var s = m[1];
    if (s.length === 3) s = s[0] + s[0] + s[1] + s[1] + s[2] + s[2];
    return "rgba(" + parseInt(s.slice(0, 2), 16) + "," + parseInt(s.slice(2, 4), 16) + "," + parseInt(s.slice(4, 6), 16) + "," + a + ")";
  }
  function isHex(c) { return /^#([0-9a-f]{3}|[0-9a-f]{6})$/i.test(String(c || "")); }
  function safeName(s) { return String(s || "graph").replace(/[^A-Za-z0-9_.-]+/g, "_").replace(/^_+|_+$/g, "") || "graph"; }
  function lsGet(k, fb) { try { var v = window.localStorage.getItem(k); return v ? JSON.parse(v) : fb; } catch (_e) { return fb; } }
  function lsSet(k, v) { try { window.localStorage.setItem(k, JSON.stringify(v)); return true; } catch (_e) { return false; } }
  function debounce(fn, ms) { var t = null; return function () { var a = arguments, s = this; clearTimeout(t); t = setTimeout(function () { fn.apply(s, a); }, ms); }; }
  function uid() { return "a" + Date.now().toString(36) + Math.floor(Math.random() * 1e6).toString(36); }
  function csvCell(v) {
    var s = v == null ? "" : (typeof v === "number" ? (isFinite(v) ? String(v) : "") : String(v));
    return /[",\n\r;]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
  }
  function toCsv(rows) { return rows.map(function (r) { return r.map(csvCell).join(","); }).join("\r\n") + "\r\n"; }
  function b64FromBytes(bytes) {
    var bin = "", chunk = 0x8000;
    for (var i = 0; i < bytes.length; i += chunk) bin += String.fromCharCode.apply(null, bytes.subarray(i, i + chunk));
    return btoa(bin);
  }
  function bytesFromB64(b64) { var bin = atob(b64), out = new Uint8Array(bin.length); for (var i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i); return out; }
  function downloadBlob(blob, filename) {
    var url = URL.createObjectURL(blob);
    var a = document.createElement("a");
    a.href = url; a.download = filename;
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(function () { URL.revokeObjectURL(url); }, 2000);
  }
  // action (optional): { label: "Undo", fn: function () {...} } adds a button to the message
  function toast(msg, isErr, action) {
    var host = document.getElementById("g5g-toasts");
    if (!host) { host = document.createElement("div"); host.id = "g5g-toasts"; document.body.appendChild(host); }
    var t = document.createElement("div");
    t.className = "g5g-toast" + (isErr ? " g5g-toast-err" : "");
    var span = document.createElement("span");
    span.textContent = msg;
    t.appendChild(span);
    if (action && typeof action.fn === "function") {
      var b = document.createElement("button");
      b.type = "button"; b.className = "g5g-toast-act"; b.textContent = action.label || "Undo";
      b.addEventListener("click", function () { t.remove(); action.fn(); });
      t.appendChild(b);
    }
    host.appendChild(t);
    var stay = action ? 8000 : (isErr ? 6500 : 3200);
    setTimeout(function () { t.classList.add("g5g-toast-out"); }, stay);
    setTimeout(function () { t.remove(); }, stay + 700);
  }
  G.toast = toast;
  async function postJson(url, payload) {
    var resp = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload || {}) });
    var data;
    try { data = await resp.json(); } catch (_e) { throw new Error("Server returned an unreadable response (HTTP " + resp.status + ")."); }
    if (!data || data.ok === false) throw new Error((data && data.error) || ("Request failed (HTTP " + resp.status + ")."));
    return data;
  }
  async function copyText(text) {
    try { await navigator.clipboard.writeText(text); return true; } catch (_e) {
      var ta = document.createElement("textarea"); ta.value = text; ta.style.position = "fixed"; ta.style.opacity = "0";
      document.body.appendChild(ta); ta.select();
      var ok = false; try { ok = document.execCommand("copy"); } catch (_e2) { ok = false; }
      ta.remove(); return ok;
    }
  }

  G.available = function () {
    return !window.__G5_PLOTLY_MISSING && typeof window.Plotly === "object" && typeof window.Plotly.react === "function";
  };
  G.caps = { pdf_vector: false, pdf_raster: true };

  /* ------------------------------------------------------------------------
   * Style model: defaults, presets, sanitising of stored / imported settings
   * ---------------------------------------------------------------------- */
  function axisDefaults(type) {
    return {
      type: type, auto: true, min: "", max: "", ticks: "outside", tickLen: 5, minorTicks: type === "log", dtick: "",
      tickSize: 11, tickColor: "#444444", decimals: "", sci: false, tickAngle: "", lineColor: "#444444", lineWidth: 1,
      show: true, grid: true, minorGrid: type === "log", box: false
    };
  }

  function isMulti(ctx) { return ctx.datasets.length > 1; }

  function seriesDefaults(ctx, d, i) {
    var multi = isMulti(ctx);
    var bar = KIND_INFO[ctx.kind].bars;
    return {
      name: null, visible: true, color: multi ? MULTI_DEFAULT[i % 10] : (d.color || COMPARE_COLORS[i % 10]), width: multi ? 2.2 : 2.4, dash: "solid",
      opacity: 1, showLines: true, showMarkers: true, markerColor: "", markerSize: multi ? 6 : 7, symbol: d.symbol || "circle",
      markerLineColor: multi ? "#ffffff" : "", markerLineWidth: multi ? 1 : 0, showExt: true,
      fillColor: "", barOpacity: bar && ctx.kind !== "flow" ? (multi && ctx.kind !== "q3dmulti" ? 0.85 : 0.88) : 0.9,
      barLineColor: multi || ctx.kind === "flow" ? "#ffffff" : "#1f2933", barLineWidth: 1
    };
  }

  function defaultTexts(ctx) {
    var d0 = ctx.datasets[0] || {};
    var multi = isMulti(ctx);
    var ind = ctx.id.indexOf("cmp.ind.") === 0;
    var pre = ind ? d0.name + " – " : "";
    switch (ctx.kind) {
      case "q3":
        return multi
          ? { title: "Cumulative size distribution Q₃ – batch comparison", subtitle: "Dots on the 50 % line mark each batch's D50", x: "Sieve aperture x [µm]", y: "Cumulative undersize Q₃ [%]" }
          : { title: ind ? pre + "Cumulative undersize Q₃" : "Cumulative Size Distribution Q₃ (Ph. Eur. 2.9.38)", subtitle: "", x: "Particle size aperture x [µm]", y: "Cumulative distribution Q₃ [%]" };
      case "q3d":
        return { title: ind ? pre + "Density distribution q₃" : "Density Size Distribution q₃ (ISO 9276-1)", subtitle: "", x: "Particle size x [µm]", y: "Density distribution q₃ [%/µm]" };
      case "q3dmulti":
        return { title: ctx.style && ctx.style.bars && ctx.style.bars.mode === "overlay" ? "Density distribution q₃ – overlay of all batches" : "Density distribution q₃ – one panel per batch (same axes)", subtitle: "", x: "Particle size x [µm]", y: "Density q₃ [%/µm]" };
      case "dq3grouped":
        return { title: "Mass share per size class – batch comparison", subtitle: "Share of the sample mass in each sieve class (ΔQ₃)", x: "Size class [µm]", y: "Mass share per class ΔQ₃ [%]" };
      case "quantcmp":
        return { title: "Characteristic quantiles D10 / D50 / D90 – batch comparison", subtitle: "Line spans D10 to D90; large marker = D50", x: "Particle size x [µm]", y: "" };
      case "q3diff": {
        var rf = refInfo(ctx), rd = rf ? ctx.datasets.filter(function (z) { return z.key === rf.key; })[0] : null;
        return { title: "Difference to reference batch ΔQ₃(x)",
          subtitle: rd ? "Reference: " + seriesName(ctx, rd) + " · above 0 = finer, below 0 = coarser than the reference" : "",
          x: "Sieve aperture x [µm]", y: "ΔQ₃ = Q₃(batch) − Q₃(ref.) [pp]" };
      }
      case "flow":
        return { title: "Flowability comparison (Ph. Eur. 2.9.36)", subtitle: "Shaded = good flow or better", x: "", y: "" };
      default:
        return { title: "Graph", subtitle: "", x: "x", y: "y" };
    }
  }

  function baseStyle(ctx) {
    var info = KIND_INFO[ctx.kind];
    var multi = isMulti(ctx);
    var xType = info.x === "size" ? "log" : (info.x === "category" ? "category" : "linear");
    var yType = info.y === "category" ? "category" : "linear";
    var height = ctx.kind === "q3dmulti" ? Math.max(380, 150 * ctx.datasets.length + 130)
      : (ctx.kind === "flow" ? Math.max(300, 46 * ctx.datasets.length + 190)
        : (ctx.kind === "quantcmp" ? Math.max(300, 44 * ctx.datasets.length + 190) : 460));
    var st = {
      v: SCHEMA_VERSION,
      preset: "original",
      text: {
        title: null, subtitle: null, showTitle: true, xLabel: null, yLabel: null, titleSize: 16, labelSize: 13,
        fontFamily: FONT_DEFAULT, titleColor: "#1c2825", labelColor: "#1c2825", titleBold: true, titleItalic: false,
        labelBold: true, labelItalic: false, titleAlign: multi ? "left" : "center"
      },
      axes: { x: axisDefaults(xType), y: axisDefaults(yType) },
      legend: {
        show: ["quantcmp", "flow"].indexOf(ctx.kind) < 0 && !(ctx.kind === "q3d" && !multi), title: multi ? "Batch" : "",
        position: ctx.kind === "dq3grouped" || ctx.kind === "q3dmulti" || ctx.kind === "q3diff" ? "top-right" : (ctx.kind === "q3" && !multi ? "bottom-right" : "top-left"),
        inside: ctx.kind !== "q3dmulti", orientation: "v", fontSize: 11, fontColor: "#1c2825", bg: "#ffffff", bgOpacity: 0.92,
        border: "#cfcec8", borderWidth: 1, order: []
      },
      appearance: {
        paperBg: "#ffffff", plotBg: "#ffffff", gridColor: "#9aa5a1", gridWidth: 1, gridOpacity: 0.45, gridDash: multi ? "solid" : "dash",
        width: 0, height: height, aspect: 0, marginL: 78, marginR: 28, marginT: 84, marginB: 64,
        fontFamily: FONT_DEFAULT, fontSize: 12, fontColor: "#1c2825"
      },
      series: {},
      highlight: { key: "", dim: 0.2 },
      bars: { mode: ctx.kind === "q3dmulti" ? "panels" : (ctx.kind === "dq3grouped" ? "group" : "overlay") },
      quantiles: {
        D10: !multi || ctx.kind === "quantcmp", D50: true, D90: !multi || ctx.kind === "quantcmp",
        style: multi && ctx.kind === "q3" ? "points" : "lines", hLines: ctx.kind === "q3", labels: !multi || ctx.kind === "q3dmulti",
        labelSize: 10.5, labelDecimals: 1, labelPos: "top", labelSide: "right", color: ORIGINAL_Q_COLOR, width: 1.6, dash: "dash",
        hLineColor: "#8a8a8a", custom: [], series: {}, labelOffsets: {}, refDelta: true
      },
      annotations: [],
      inspector: { decimals: 2, pinHighlight: true, guides: true },
      export: {
        filename: "", format: "png", unit: "cm", width: 17, height: 10, dpi: 300, transparent: false,
        title: true, legend: true, annotations: true, view: "current"
      }
    };
    if (ctx.kind === "q3" && multi) st.quantiles.hLines = true;
    if (ctx.kind === "q3" && multi) { st.quantiles.D10 = false; st.quantiles.D90 = false; }
    if (ctx.kind === "flow") { st.axes.x.minorTicks = false; st.axes.x.minorGrid = false; st.appearance.gridDash = "solid"; }
    ctx.datasets.forEach(function (d, i) { st.series[d.key] = seriesDefaults(ctx, d, i); });
    return st;
  }

  var PRESETS = {
    original: {
      label: "Original application style",
      v: { paperBg: "#ffffff", plotBg: "#ffffff", fontFamily: FONT_DEFAULT, fontSize: 12, fontColor: "#1c2825", titleSize: 16, labelSize: 13,
        titleColor: "#1c2825", labelColor: "#1c2825", titleBold: true, labelBold: true, gridColor: "#9aa5a1", gridOpacity: 0.45, gridWidth: 1,
        axisLine: "#444444", tickColor: "#444444", tickSize: 11, ticks: "outside", box: false, palette: null, lineWidth: null, markerSize: null,
        dashes: null, symbols: null, fills: null, qColor: ORIGINAL_Q_COLOR, legendBg: "#ffffff", legendBorder: "#cfcec8", legendFont: "#1c2825",
        legendSize: 11, barLine: null, qLabelSize: 10.5 }
    },
    publication: {
      label: "Scientific publication",
      v: { paperBg: "#ffffff", plotBg: "#ffffff", fontFamily: "Arial, Helvetica, sans-serif", fontSize: 12, fontColor: "#000000", titleSize: 14,
        labelSize: 13, titleColor: "#000000", labelColor: "#000000", titleBold: true, labelBold: false, gridColor: "#bdbdbd", gridOpacity: 0.5,
        gridWidth: 0.8, gridDash: "solid", axisLine: "#000000", tickColor: "#000000", tickSize: 11, ticks: "inside", box: true,
        palette: PUBLICATION, lineWidth: 1.6, markerSize: 6, dashes: null, symbols: null, fills: null, qColor: "#000000",
        legendBg: "#ffffff", legendBorder: "#000000", legendFont: "#000000", legendSize: 10.5, barLine: "#000000", qLabelSize: 10 }
    },
    bw: {
      label: "Minimal black & white",
      v: { paperBg: "#ffffff", plotBg: "#ffffff", fontFamily: "Arial, Helvetica, sans-serif", fontSize: 12, fontColor: "#000000", titleSize: 15,
        labelSize: 13, titleColor: "#000000", labelColor: "#000000", titleBold: true, labelBold: false, gridColor: "#9e9e9e", gridOpacity: 0.35,
        gridWidth: 0.8, gridDash: "dot", axisLine: "#000000", tickColor: "#000000", tickSize: 11, ticks: "outside", box: true,
        palette: BW_LINES, lineWidth: 1.8, markerSize: 7, dashes: BW_DASHES, symbols: BW_SYMBOLS, fills: BW_FILLS, qColor: "#000000",
        legendBg: "#ffffff", legendBorder: "#000000", legendFont: "#000000", legendSize: 10.5, barLine: "#000000", qLabelSize: 10 }
    },
    colorblind: {
      label: "Colour-blind friendly (Okabe–Ito)",
      v: { paperBg: "#ffffff", plotBg: "#ffffff", fontFamily: FONT_DEFAULT, fontSize: 12, fontColor: "#1c2825", titleSize: 16, labelSize: 13,
        titleColor: "#1c2825", labelColor: "#1c2825", titleBold: true, labelBold: true, gridColor: "#9aa5a1", gridOpacity: 0.4, gridWidth: 1,
        axisLine: "#444444", tickColor: "#444444", tickSize: 11, ticks: "outside", box: false, palette: OKABE_ITO, lineWidth: 2.4,
        markerSize: 7, dashes: null, symbols: ["circle", "square", "triangle-up", "diamond", "triangle-down", "cross", "x", "hexagon", "triangle-left", "triangle-right"],
        fills: null, qColor: "#000000", legendBg: "#ffffff", legendBorder: "#cfcec8", legendFont: "#1c2825", legendSize: 11, barLine: null, qLabelSize: 10.5 }
    },
    presentation: {
      label: "Presentation (large fonts)",
      v: { paperBg: "#ffffff", plotBg: "#ffffff", fontFamily: "Arial, Helvetica, sans-serif", fontSize: 16, fontColor: "#111111", titleSize: 24,
        labelSize: 19, titleColor: "#111111", labelColor: "#111111", titleBold: true, labelBold: true, gridColor: "#9aa5a1", gridOpacity: 0.4,
        gridWidth: 1.2, axisLine: "#222222", tickColor: "#222222", tickSize: 15, ticks: "outside", box: false, palette: null, lineWidth: 3.6,
        markerSize: 10, dashes: null, symbols: null, fills: null, qColor: ORIGINAL_Q_COLOR, legendBg: "#ffffff", legendBorder: "#9a9a9a",
        legendFont: "#111111", legendSize: 15, barLine: null, qLabelSize: 14 }
    },
    dark: {
      label: "Dark mode",
      v: { paperBg: "#1b1f23", plotBg: "#22272e", fontFamily: FONT_DEFAULT, fontSize: 12, fontColor: "#e6edf3", titleSize: 16, labelSize: 13,
        titleColor: "#e6edf3", labelColor: "#e6edf3", titleBold: true, labelBold: true, gridColor: "#8b949e", gridOpacity: 0.3, gridWidth: 1,
        axisLine: "#8b949e", tickColor: "#c9d1d9", tickSize: 11, ticks: "outside", box: false, palette: DARK, lineWidth: null, markerSize: null,
        dashes: null, symbols: null, fills: null, qColor: "#d7a6ff", legendBg: "#22272e", legendBorder: "#444c56", legendFont: "#e6edf3",
        legendSize: 11, barLine: "#0d1117", qLabelSize: 10.5 }
    }
  };
  G.PRESETS = PRESETS;

  function applyPreset(st, name, ctx) {
    var p = PRESETS[name];
    if (!p) return st;
    var v = p.v;
    var ap = st.appearance, tx = st.text, lg = st.legend, q = st.quantiles;
    st.preset = name;
    ap.paperBg = v.paperBg; ap.plotBg = v.plotBg; ap.fontFamily = v.fontFamily; ap.fontSize = v.fontSize; ap.fontColor = v.fontColor;
    ap.gridColor = v.gridColor; ap.gridOpacity = v.gridOpacity; ap.gridWidth = v.gridWidth;
    if (v.gridDash) ap.gridDash = v.gridDash; else ap.gridDash = isMulti(ctx) ? "solid" : "dash";
    tx.fontFamily = v.fontFamily; tx.titleSize = v.titleSize; tx.labelSize = v.labelSize; tx.titleColor = v.titleColor;
    tx.labelColor = v.labelColor; tx.titleBold = v.titleBold; tx.labelBold = v.labelBold;
    ["x", "y"].forEach(function (k) {
      var a = st.axes[k];
      a.lineColor = v.axisLine; a.tickColor = v.tickColor; a.tickSize = v.tickSize; a.ticks = v.ticks; a.box = v.box;
    });
    lg.bg = v.legendBg; lg.border = v.legendBorder; lg.fontColor = v.legendFont; lg.fontSize = v.legendSize;
    q.color = v.qColor; q.labelSize = v.qLabelSize;
    ctx.datasets.forEach(function (d, i) {
      var s = st.series[d.key] || (st.series[d.key] = seriesDefaults(ctx, d, i));
      var def = seriesDefaults(ctx, d, i);
      s.color = v.palette ? v.palette[i % v.palette.length] : def.color;
      if (!isMulti(ctx) && v.palette && name !== "bw") s.color = v.palette[i % v.palette.length];
      s.width = v.lineWidth != null ? v.lineWidth : def.width;
      s.markerSize = v.markerSize != null ? v.markerSize : def.markerSize;
      s.dash = v.dashes ? v.dashes[i % v.dashes.length] : "solid";
      s.symbol = v.symbols ? v.symbols[i % v.symbols.length] : def.symbol;
      s.fillColor = v.fills ? v.fills[i % v.fills.length] : "";
      s.markerColor = ""; s.opacity = 1;
      s.barLineColor = v.barLine || def.barLineColor;
      s.markerLineColor = name === "dark" && isMulti(ctx) ? "#1b1f23" : def.markerLineColor;
    });
    return st;
  }

  // Typed shallow merge: only keys known in `def` with a compatible type are taken from `sto`.
  function mergeTyped(def, sto) {
    var out = clone(def);
    if (!isObj(sto)) return out;
    Object.keys(def).forEach(function (k) {
      var dv = def[k], sv = sto[k];
      if (sv === undefined) return;
      if (dv === null) { if (sv === null || typeof sv === "string") out[k] = sv; return; }
      if (Array.isArray(dv)) { if (Array.isArray(sv)) out[k] = clone(sv); return; }
      if (isObj(dv)) return; // nested objects are handled explicitly by the caller
      if (typeof dv === "number") { if (typeof sv === "number" && isFinite(sv)) out[k] = sv; return; }
      if (typeof dv === typeof sv) out[k] = sv;
    });
    return out;
  }

  var ANN_TYPES = ["text", "arrow", "hline", "vline", "point", "xrange", "region"];
  function sanitizeAnnotation(a) {
    if (!isObj(a) || ANN_TYPES.indexOf(a.type) < 0) return null;
    var out = {
      id: typeof a.id === "string" ? a.id.slice(0, 40) : uid(), type: a.type,
      text: typeof a.text === "string" ? a.text.slice(0, 300) : "",
      color: isHex(a.color) ? a.color : "#c0392b", fontSize: clamp(num(a.fontSize, 12), 6, 60),
      width: clamp(num(a.width, 1.5), 0.2, 12), dash: DASHES.some(function (d) { return d[0] === a.dash; }) ? a.dash : "solid",
      opacity: clamp(num(a.opacity, a.type === "xrange" || a.type === "region" ? 0.18 : 1), 0, 1),
      x: num(a.x, null), y: num(a.y, null), x2: num(a.x2, null), y2: num(a.y2, null),
      ax: num(a.ax, -40), ay: num(a.ay, -40)
    };
    return out;
  }

  function sanitizeStyle(ctx, stored) {
    var def = applyPreset(baseStyle(ctx), "original", ctx);
    if (!isObj(stored) || stored.v !== SCHEMA_VERSION) return def;
    var st = clone(def);
    st.preset = typeof stored.preset === "string" ? stored.preset : def.preset;
    ["text", "legend", "appearance", "highlight", "bars", "inspector", "export"].forEach(function (k) { st[k] = mergeTyped(def[k], stored[k]); });
    if (isObj(stored.axes)) ["x", "y"].forEach(function (k) {
      st.axes[k] = mergeTyped(def.axes[k], stored.axes[k]);
      if (def.axes[k].type === "category") st.axes[k].type = "category";
      else if (["log", "linear"].indexOf(st.axes[k].type) < 0) st.axes[k].type = def.axes[k].type;
    });
    st.legend.order = (st.legend.order || []).filter(function (k) { return typeof k === "string"; }).slice(0, 50);
    var qd = def.quantiles, qs = isObj(stored.quantiles) ? stored.quantiles : {};
    st.quantiles = mergeTyped(qd, qs);
    st.quantiles.custom = (Array.isArray(qs.custom) ? qs.custom : []).map(Number)
      .filter(function (q) { return isFinite(q) && q > 0 && q < 100; }).slice(0, 12);
    st.quantiles.series = {};
    if (isObj(qs.series)) Object.keys(qs.series).slice(0, 60).forEach(function (k) {
      st.quantiles.series[k] = mergeTyped({ show: true, color: "", dash: "" }, qs.series[k]);
    });
    st.quantiles.labelOffsets = {};
    if (isObj(qs.labelOffsets)) Object.keys(qs.labelOffsets).slice(0, 200).forEach(function (k) {
      var o = qs.labelOffsets[k];
      if (isObj(o) && fin(o.x) && fin(o.y)) st.quantiles.labelOffsets[k] = { x: o.x, y: o.y };
    });
    // Series: current datasets get stored settings by key; orphans (renamed batches) are kept but unused.
    st.series = {};
    if (isObj(stored.series)) Object.keys(stored.series).slice(0, 80).forEach(function (k) {
      st.series[k] = mergeTyped(seriesDefaults(ctx, { color: "#2a78d6" }, 0), stored.series[k]);
    });
    ctx.datasets.forEach(function (d, i) {
      st.series[d.key] = st.series[d.key] ? mergeTyped(def.series[d.key], stored.series[d.key]) : clone(def.series[d.key]);
    });
    st.annotations = (Array.isArray(stored.annotations) ? stored.annotations : []).map(sanitizeAnnotation).filter(Boolean).slice(0, 100);
    if (st.appearance.height < 200) st.appearance.height = 200;
    return st;
  }

  // Formatting = everything except content (titles, labels, names, ranges, visibility, annotations).
  function extractFormat(st, ctx) {
    function omit(o, keys) { var c = clone(o); keys.forEach(function (k) { delete c[k]; }); return c; }
    return {
      schema: SCHEMA + "-format", v: SCHEMA_VERSION, preset: st.preset,
      appearance: omit(st.appearance, ["height", "width", "aspect"]),
      text: omit(st.text, ["title", "subtitle", "xLabel", "yLabel", "showTitle"]),
      legend: omit(st.legend, ["title", "order", "position", "inside", "show"]),
      axes: { x: omit(st.axes.x, ["type", "auto", "min", "max", "dtick"]), y: omit(st.axes.y, ["type", "auto", "min", "max", "dtick"]) },
      quantiles: { color: st.quantiles.color, width: st.quantiles.width, dash: st.quantiles.dash, labelSize: st.quantiles.labelSize, hLineColor: st.quantiles.hLineColor },
      series: ctx.datasets.map(function (d) { return omit(st.series[d.key], ["name", "visible", "showExt"]); })
    };
  }
  function applyFormat(st, f, ctx) {
    if (!isObj(f)) return st;
    if (typeof f.preset === "string") st.preset = f.preset;
    ["appearance", "text", "legend"].forEach(function (k) { if (isObj(f[k])) st[k] = mergeTyped(st[k], Object.assign({}, st[k], f[k])); });
    if (isObj(f.axes)) ["x", "y"].forEach(function (k) {
      if (isObj(f.axes[k])) { var keep = st.axes[k].type; st.axes[k] = mergeTyped(st.axes[k], Object.assign({}, st.axes[k], f.axes[k])); st.axes[k].type = keep; }
    });
    if (isObj(f.quantiles)) st.quantiles = Object.assign(st.quantiles, mergeTyped({ color: st.quantiles.color, width: st.quantiles.width, dash: st.quantiles.dash, labelSize: st.quantiles.labelSize, hLineColor: st.quantiles.hLineColor }, f.quantiles));
    if (Array.isArray(f.series) && f.series.length) ctx.datasets.forEach(function (d, i) {
      var src = f.series[i % f.series.length];
      var cur = st.series[d.key];
      st.series[d.key] = mergeTyped(cur, Object.assign({}, cur, src, { name: cur.name, visible: cur.visible, showExt: cur.showExt }));
    });
    return st;
  }

  var STYLES = lsGet(LS_STYLES, {});
  if (!isObj(STYLES)) STYLES = {};
  var PREFS = lsGet(LS_PREFS, {});
  if (!isObj(PREFS)) PREFS = {};
  if (typeof PREFS.sync !== "boolean") PREFS.sync = true;
  var persistStyles = debounce(function () {
    if (!lsSet(LS_STYLES, STYLES)) toast("Graph settings could not be saved in browser storage (storage full or disabled).", true);
  }, 300);
  function storeStyle(id, st) { STYLES[id] = st; persistStyles(); }
  function userPresets() { var p = lsGet(LS_PRESETS, {}); return isObj(p) ? p : {}; }

  /* ------------------------------------------------------------------------
   * Figure building (pure: datasets + style + session state -> Plotly figure)
   * ---------------------------------------------------------------------- */
  function defaultSeriesName(ctx, d) {
    if (isMulti(ctx)) return d.name;
    if (ctx.kind === "q3") return "Q₃ at sieve apertures (measured)";
    if (ctx.kind === "q3d") return "q₃ per size class";
    return d.name;
  }
  function seriesName(ctx, d) {
    var s = ctx.style.series[d.key];
    if (s && typeof s.name === "string" && s.name.trim()) return s.name;
    return defaultSeriesName(ctx, d);
  }
  function seriesOpacity(ctx, key, base) {
    var h = ctx.style.highlight;
    if (h && h.key && ctx.style.series[h.key] && h.key !== key) return base * clamp(num(h.dim, 0.2), 0.02, 1);
    return base;
  }
  function legendRank(ctx, key, i) {
    var idx = (ctx.style.legend.order || []).indexOf(key);
    return idx >= 0 ? 10 + idx : 100 + i;
  }
  function markerObj(s, sizeBoost) {
    var mc = s.markerColor || s.color;
    return {
      symbol: s.symbol, size: s.showMarkers ? s.markerSize + (sizeBoost || 0) : 0, color: mc,
      line: { color: s.markerLineColor || mc, width: s.markerLineWidth }
    };
  }
  function lineMode(s) {
    if (s.showLines && s.showMarkers) return "lines+markers";
    if (s.showLines) return "lines";
    if (s.showMarkers) return "markers";
    return "none";
  }
  function fontObj(family, size, color, bold, italic) {
    return { family: family, size: size, color: color, weight: bold ? 700 : 400, style: italic ? "italic" : "normal" };
  }

  // Application default ranges (identical to the original Matplotlib figures)
  function sizeLimits(datasets) {
    var pos = [], xmax = [];
    datasets.forEach(function (d) {
      d.points.forEach(function (p) { if (p.kind === "measured" && p.x > 0) pos.push(p.x); });
      d.classes.forEach(function (c) { if (c.lower > 0) pos.push(c.lower); });
      xmax.push(d.x_max_um);
    });
    // Start just below the smallest measured aperture (0.8x) and end just above x_max (1.15x),
    // so the curve fills the plot instead of leaving empty decades on either side.
    var lo = (pos.length ? Math.min.apply(null, pos) : 50) * 0.8;
    var top = xmax.filter(function (v) { return isFinite(v) && v > 0; });
    var hi = (top.length ? Math.max.apply(null, top) : 2500) * 1.15;
    if (!(hi > lo)) hi = lo * 10;
    return [lo, hi];
  }
  function axisRange(a, defLo, defHi, logAx) {
    var lo = defLo, hi = defHi;
    if (!a.auto) {
      var mn = num(a.min, NaN), mx = num(a.max, NaN);
      if (isFinite(mn) && (!logAx || mn > 0)) lo = mn;
      if (isFinite(mx) && (!logAx || mx > 0)) hi = mx;
      if (!(hi > lo)) { lo = defLo; hi = defHi; }
    }
    return logAx ? [log10(lo), log10(hi)] : [lo, hi];
  }
  function sizeAxisDefaults(ctx) {
    var lim = sizeLimits(ctx.datasets);
    var logAx = ctx.style.axes.x.type === "log";
    return logAx ? lim : [0, lim[1]];
  }
  // Left display bound (µm) used to clip the 0 µm pan class on a logarithmic axis (display only)
  function panClipBound(ctx) {
    var a = ctx.style.axes.x;
    var lim = sizeLimits(ctx.datasets);
    if (!a.auto) { var mn = num(a.min, NaN); if (isFinite(mn) && mn > 0) return Math.min(mn, lim[0]); }
    return lim[0];
  }

  function buildAxis(ctx, which, opts) {
    var st = ctx.style, a = st.axes[which], ap = st.appearance, tx = st.text;
    var type = opts.cat ? "category" : (a.type === "log" ? "log" : "linear");
    var tickMode = a.ticks === "none" ? "" : a.ticks;
    var ax = {
      type: type, visible: a.show, showline: true, linecolor: a.lineColor, linewidth: a.lineWidth,
      mirror: a.box ? "ticks" : false, ticks: tickMode, ticklen: a.tickLen, tickcolor: a.lineColor, tickwidth: Math.max(1, a.lineWidth * 0.8),
      tickfont: { family: ap.fontFamily, size: a.tickSize, color: a.tickColor },
      showgrid: a.grid, gridcolor: hexToRgba(ap.gridColor, ap.gridOpacity), gridwidth: ap.gridWidth, griddash: ap.gridDash,
      zeroline: false, automargin: true, exponentformat: "none", layer: "above traces",
      title: { text: opts.title ? rich(opts.title) : "", standoff: 8, font: fontObj(tx.fontFamily, tx.labelSize, tx.labelColor, tx.labelBold, tx.labelItalic) }
    };
    if (a.tickAngle !== "" && isFinite(num(a.tickAngle, NaN))) ax.tickangle = num(a.tickAngle, 0);
    if (!opts.cat) {
      ax.minor = {
        ticks: a.minorTicks ? (tickMode || "outside") : "", ticklen: Math.max(2, Math.round(a.tickLen * 0.6)), tickcolor: a.lineColor,
        showgrid: !!a.minorGrid, gridcolor: hexToRgba(ap.gridColor, ap.gridOpacity * 0.5), gridwidth: Math.max(0.4, ap.gridWidth * 0.6), griddash: ap.gridDash
      };
      var dec = a.decimals === "" ? NaN : num(a.decimals, NaN);
      if (a.sci) { ax.tickformat = "." + (isFinite(dec) ? clamp(Math.round(dec), 0, 8) : 1) + "e"; }
      else if (isFinite(dec)) ax.tickformat = "." + clamp(Math.round(dec), 0, 8) + "f";
      if (a.dtick !== "") {
        var dt = String(a.dtick).trim();
        if (/^D[12]$/.test(dt) && type === "log") ax.dtick = dt;
        else if (isFinite(num(dt, NaN)) && num(dt, 0) > 0) ax.dtick = num(dt, 1);
      }
    }
    if (opts.range && !opts.cat) {
      ax.range = opts.range.slice();
      // Linear axes never start below 0 (also when a negative minimum is typed in the Axes tab):
      // particle sizes, Q3, q3 densities and flow values are all non-negative quantities.
      if (type === "linear" && !opts.allowNegative && ax.range[0] < 0 && ax.range[1] > 0) ax.range[0] = 0;
      ax.autorange = false;
    }
    else if (opts.reversed) ax.autorange = "reversed";
    else ax.autorange = true;
    if (type === "linear" && !opts.allowNegative) ax.rangemode = "nonnegative";   // autoscale never goes negative either
    if (opts.allowNegative) { ax.zeroline = false; ax.rangemode = "normal"; }   // differences (ΔQ₃) can be negative
    if (ctx.state && ctx.state.spikes && !opts.noSpikes) {
      ax.showspikes = true; ax.spikemode = "across"; ax.spikesnap = "cursor"; ax.spikethickness = 1;
      ax.spikedash = "dot"; ax.spikecolor = ap.fontColor;
    }
    if (opts.domain) ax.domain = opts.domain;
    if (opts.anchor) ax.anchor = opts.anchor;
    if (opts.matches) ax.matches = opts.matches;
    if (opts.showticklabels === false) ax.showticklabels = false;
    return ax;
  }

  function autoLabel(ctx, which, def) {
    var tx = ctx.style.text;
    var userVal = which === "x" ? tx.xLabel : tx.yLabel;
    if (userVal !== null && userVal !== undefined) return userVal;
    if (which === "x" && KIND_INFO[ctx.kind].x === "size") return def + (ctx.style.axes.x.type === "log" ? " (log scale)" : "");
    return def;
  }

  function quantileList(ctx, d) {
    var Q = ctx.style.quantiles, out = [];
    d.quantiles.forEach(function (q) { if (Q[q.name]) out.push(Object.assign({ custom: false }, q)); });
    (Q.custom || []).forEach(function (qv) {
      var hit = ctx.qcache.get(d.signature + "|" + qv);
      if (hit && hit.ok) out.push({ name: "D" + fmtQ(qv), q: qv, value: hit.result, fallback: hit.fallback, mode: hit.mode, bracket: hit.bracket, custom: true });
    });
    return out;
  }
  function methodText(mode, fallback) {
    var m = mode === "log" ? "logarithmic (Q₃ linear in log x)" : "linear (Q₃ linear in x)";
    return fallback ? m + " → fell back to linear (lower boundary 0 µm, pan interval)" : m;
  }

  // Quantile markers, reference lines, labels; yidFor maps dataset key -> y axis id
  function addQuantiles(ctx, F, o) {
    var st = ctx.style, Q = st.quantiles, dec = st.inspector.decimals;
    var xlog = st.axes.x.type === "log";
    var multi = isMulti(ctx);
    var stagger = {};
    var drawLines = Q.style === "lines" || Q.style === "both";
    var drawPoints = Q.style === "points" || Q.style === "both";
    var hSet = {};
    ctx.datasets.forEach(function (d, i) {
      var s = st.series[d.key];
      if (!s || !s.visible) return;
      var qs = Q.series[d.key] || { show: true, color: "", dash: "" };
      if (qs.show === false) return;
      var color = qs.color || (multi ? s.color : Q.color);
      var dash = qs.dash || Q.dash;
      var yid = o.yidFor ? o.yidFor(d.key) : "y";
      var list = quantileList(ctx, d).filter(function (q) { return fin(q.value) && (!xlog || q.value > 0); });
      if (!list.length) return;
      var op = seriesOpacity(ctx, d.key, 1);
      list.forEach(function (q) {
        if (drawLines) {
          F.shapes.push({ type: "line", xref: "x", yref: yid + " domain", x0: q.value, x1: q.value, y0: 0, y1: 1,
            line: { color: color, width: Q.width, dash: dash }, opacity: op, layer: "above" });
          F.shapeMap.push(null);
        }
        if (o.q3 && Q.hLines) hSet[q.q] = true;
        if (Q.labels) {
          var k = stagger[yid] = (stagger[yid] || 0) + 1;
          var nameKey = "q|" + d.key + "|" + q.name;
          var off = Q.labelOffsets[nameKey];
          var yy, yanchor;
          if (Q.labelPos === "bottom") { yy = 0.03 + 0.085 * (k - 1); yanchor = "bottom"; }
          else if (Q.labelPos === "middle") { yy = 0.62 - 0.085 * (k - 1); yanchor = "middle"; }
          else { yy = 0.97 - 0.085 * (k - 1); yanchor = "top"; }
          var xv = off ? off.x : q.value;
          if (off) yy = off.y;
          F.anns.push({
            x: xlog ? log10(xv) : xv, y: yy, xref: "x", yref: yid + " domain", showarrow: false,
            xanchor: Q.labelSide === "left" ? "right" : "left", xshift: Q.labelSide === "left" ? -4 : 4, yanchor: yanchor,
            text: (multi && !o.panels ? hv(seriesName(ctx, d)) + ": " : "") + q.name + " = " + fmt(q.value, Q.labelDecimals) + " µm",
            font: { size: Q.labelSize, color: color, family: st.appearance.fontFamily, weight: 700 },
            bgcolor: hexToRgba(st.appearance.plotBg, 0.82), borderpad: 2, opacity: op, name: nameKey
          });
          F.annMap.push({ type: "q", name: nameKey });
        }
      });
      // Hover/click markers (always present so values & methods can be inspected)
      var yv = list.map(function (q) { return o.q3 ? q.q : 0; });
      F.data.push({
        type: "scatter", mode: "markers", xaxis: "x", yaxis: yid, x: list.map(function (q) { return q.value; }), y: yv,
        text: list.map(function (q) { return q.name; }),
        customdata: list.map(function (q) {
          var b = q.bracket || {};
          return [q.value, q.q, q.fallback ? 1 : 0, methodText(q.mode, q.fallback), b.x_l, b.q_l, b.x_u, b.q_u, q.custom ? " (custom percentile)" : ""];
        }),
        marker: o.q3
          ? { size: drawPoints ? 11 : 9, color: color, opacity: drawPoints ? 1 : 0, line: { color: "#ffffff", width: drawPoints ? 2 : 0 } }
          : { size: 10, symbol: "triangle-up", color: color, line: { color: "#ffffff", width: 1 } },
        cliponaxis: false, opacity: op, showlegend: false, legendgroup: d.key,
        hovertemplate: "<b>" + hv(seriesName(ctx, d)) + "</b><br>%{text} = %{x:." + dec + "f} µm (at Q₃ = %{customdata[1]} %)<br><i>Interpolated · click for details</i><extra></extra>",
        meta: { key: d.key, role: "quant" }
      });
      F.qlists[F.data.length - 1] = list;
    });
    Object.keys(hSet).forEach(function (q) {
      F.shapes.push({ type: "line", xref: "x domain", yref: "y", x0: 0, x1: 1, y0: +q, y1: +q, line: { color: Q.hLineColor, width: 1, dash: "dot" }, layer: "below" });
      F.shapeMap.push(null);
    });
  }

  function buildQ3(ctx, F) {
    var st = ctx.style, dec = st.inspector.decimals, single = !isMulti(ctx);
    var xlog = st.axes.x.type === "log";
    ctx.datasets.forEach(function (d, i) {
      var s = st.series[d.key], name = seriesName(ctx, d), op = seriesOpacity(ctx, d.key, s.opacity);
      var meas = d.points.filter(function (p) { return p.kind === "measured"; });
      var up = d.points.filter(function (p) { return p.kind === "upper"; })[0];
      var pan = d.points.filter(function (p) { return p.kind === "pan"; })[0];
      var rank = legendRank(ctx, d.key, i);
      F.data.push({
        type: "scatter", mode: lineMode(s), name: rich(name), x: meas.map(function (p) { return p.x; }), y: meas.map(function (p) { return p.q3; }),
        text: meas.map(function (p) { return p.label; }), line: { color: s.color, width: s.width, dash: s.dash }, marker: markerObj(s),
        opacity: op, visible: s.visible ? true : "legendonly", legendgroup: d.key, legendrank: rank,
        hovertemplate: "<b>" + hv(name) + "</b><br>x = %{x:." + dec + "f} µm · Q₃ = %{y:." + dec + "f} %<br><i>Measured · click to pin</i><extra></extra>",
        meta: { key: d.key, role: "measured", idx: meas.map(function (p) { return d.points.indexOf(p); }) }
      });
      var last = meas.length ? meas[meas.length - 1] : pan;
      var showExt = s.visible && s.showExt !== false;
      if (up && last) {
        F.data.push({
          type: "scatter", mode: "lines", x: [last.x, up.x], y: [last.q3, up.q3], line: { color: s.color, width: Math.max(1, s.width * 0.75), dash: "dash" },
          opacity: op * 0.75, hoverinfo: "skip", showlegend: false, legendgroup: d.key, visible: showExt, meta: { key: d.key, role: "ext" }
        });
        F.data.push({
          type: "scatter", mode: "markers", x: [up.x], y: [up.q3],
          name: single ? "Assumed upper boundary x<sub>max</sub> (not measured)" : rich(name) + " – x<sub>max</sub>",
          marker: { symbol: "diamond-open", size: s.markerSize + 3, color: s.color, line: { width: 2, color: s.color } },
          opacity: op, showlegend: single, legendgroup: single ? "xmax" : d.key, legendrank: rank + 1,
          visible: showExt ? true : (single ? "legendonly" : false),
          hovertemplate: "<b>" + hv(name) + "</b><br>x<sub>max</sub> = %{x:." + dec + "f} µm · Q₃ = 100 %<br><i>Assumed – not measured</i><extra></extra>",
          meta: { key: d.key, role: "upper" }
        });
      }
      if (!xlog && pan && meas.length) {
        F.data.push({
          type: "scatter", mode: "lines+markers", x: [pan.x, meas[0].x], y: [pan.q3, meas[0].q3],
          line: { color: s.color, width: Math.max(1, s.width * 0.6), dash: "dot" }, marker: { symbol: ["square-open", "circle"], size: [s.markerSize + 2, 0], color: s.color },
          opacity: op * 0.8, showlegend: false, legendgroup: d.key, visible: s.visible,
          hovertemplate: "<b>" + hv(name) + "</b><br>Pan: x = 0 µm · Q₃ = 0 %<br><i>Definition – not measured</i><extra></extra>",
          meta: { key: d.key, role: "pan" }
        });
      }
    });
    if (xlog) F.notes.push("The collecting pan boundary (x = 0 µm, Q₃ = 0 %) cannot be shown on a logarithmic axis; switch the x-axis to linear (Axes tab) to display it.");
    addQuantiles(ctx, F, { q3: true });
    var xr = sizeAxisDefaults(ctx);
    F.layout.xaxis = buildAxis(ctx, "x", { title: autoLabel(ctx, "x", defaultTexts(ctx).x), range: axisRange(st.axes.x, xr[0], xr[1], xlog) });
    F.layout.yaxis = buildAxis(ctx, "y", { title: autoLabel(ctx, "y", defaultTexts(ctx).y), range: axisRange(st.axes.y, 0, 105, st.axes.y.type === "log") });
    F.sizeAxes = ["xaxis"];
  }

  function densityBar(ctx, d, i, opts) {
    var st = ctx.style, s = st.series[d.key], dec = st.inspector.decimals, name = seriesName(ctx, d);
    var xlog = st.axes.x.type === "log";
    var clip = panClipBound(ctx);
    var lows = [], widths = [], mids = [], notes = [];
    d.classes.forEach(function (c) {
      var lo = c.lower;
      var note = "";
      if (xlog && lo <= 0) { lo = Math.min(clip, c.upper * 0.5); note = "<br><i>Pan class (0 µm) – drawn from the axis edge</i>"; }
      lows.push(lo); widths.push(c.upper - lo); mids.push(lo + (c.upper - lo) / 2); notes.push(note);
    });
    var fill = s.fillColor || s.color;
    var op = seriesOpacity(ctx, d.key, 1);
    return {
      type: "bar", x: mids, width: widths, base: 0, y: d.classes.map(function (c) { return c.q3_density; }), xaxis: "x", yaxis: opts.yid || "y",
      name: rich(name), text: d.classes.map(function (c) { return c.label; }), textposition: "none",
      customdata: d.classes.map(function (c, j) {
        return [c.lower, c.upper, c.width, c.midpoint, c.retained_g, c.dq3_pct, c.q3_density, notes[j], c.upper_is_xmax ? " (assumed x<sub>max</sub>)" : ""];
      }),
      marker: { color: fill, opacity: opts.overlay ? Math.min(s.barOpacity, 0.6) : s.barOpacity, line: { color: s.barLineColor, width: s.barLineWidth } },
      opacity: op, visible: s.visible ? true : "legendonly", legendgroup: d.key, legendrank: legendRank(ctx, d.key, i), showlegend: opts.showlegend !== false,
      hovertemplate: "<b>" + hv(name) + "</b><br>Class %{text}<br>q₃ = %{customdata[6]:." + (dec + 3) + "f} %/µm · ΔQ₃ = %{customdata[5]:." + dec + "f} %<br><i>Calculated · click for details</i>%{customdata[7]}<extra></extra>",
      meta: { key: d.key, role: "bar" }
    };
  }

  function buildDensity(ctx, F) {
    var st = ctx.style, xlog = st.axes.x.type === "log";
    var panels = ctx.kind === "q3dmulti" && st.bars.mode === "panels";
    var overlay = ctx.kind === "q3dmulti" && st.bars.mode === "overlay";
    var n = ctx.datasets.length;
    var qmax = 0;
    ctx.datasets.forEach(function (d) { d.classes.forEach(function (c) { if (c.q3_density > qmax) qmax = c.q3_density; }); });
    var ytop = qmax > 0 ? qmax * 1.25 : 1;
    var yRange = axisRange(st.axes.y, 0, ytop, st.axes.y.type === "log" && false);
    var xr = sizeAxisDefaults(ctx);
    var xrange = axisRange(st.axes.x, xr[0], xr[1], xlog);
    var yidFor = function () { return "y"; };
    var tx = defaultTexts(ctx);
    if (panels) {
      var gap = n > 1 ? 0.035 : 0;
      var h = (1 - gap * (n - 1)) / n;
      var ids = {};
      ctx.datasets.forEach(function (d, i) {
        var yid = i === 0 ? "y" : "y" + (i + 1);
        ids[d.key] = yid;
        var top = 1 - i * (h + gap);
        F.layout[i === 0 ? "yaxis" : "yaxis" + (i + 1)] = buildAxis(ctx, "y", { title: "", range: yRange, domain: [Math.max(0, top - h), top], anchor: "x" });
        F.data.push(densityBar(ctx, d, i, { yid: yid, showlegend: true }));
        var d50 = d.quantiles.filter(function (q) { return q.name === "D50"; })[0];
        F.anns.push({ xref: "x domain", yref: yid + " domain", x: 0.01, y: 0.97, xanchor: "left", yanchor: "top", showarrow: false,
          text: "<b>" + rich(seriesName(ctx, d)) + "</b>" + (d50 ? "  |  D50 " + fmt(d50.value, 0) + " µm" : ""),
          font: { size: st.text.labelSize - 1, color: st.text.labelColor, family: st.appearance.fontFamily }, bgcolor: hexToRgba(st.appearance.plotBg, 0.7) });
        F.annMap.push(null);
      });
      yidFor = function (k) { return ids[k] || "y"; };
      var yl = autoLabel(ctx, "y", tx.y);
      if (yl) {
        F.anns.push({ xref: "paper", yref: "paper", x: 0, y: 0.5, xshift: -58, textangle: -90, showarrow: false, xanchor: "center", yanchor: "middle",
          text: rich(yl), font: fontObj(st.text.fontFamily, st.text.labelSize, st.text.labelColor, st.text.labelBold, st.text.labelItalic) });
        F.annMap.push(null);
      }
      F.layout.xaxis = buildAxis(ctx, "x", { title: autoLabel(ctx, "x", tx.x), range: xrange, anchor: "y" + (n > 1 ? n : "") });
    } else {
      ctx.datasets.forEach(function (d, i) { F.data.push(densityBar(ctx, d, i, { overlay: overlay })); });
      F.layout.xaxis = buildAxis(ctx, "x", { title: autoLabel(ctx, "x", tx.x), range: xrange });
      F.layout.yaxis = buildAxis(ctx, "y", { title: autoLabel(ctx, "y", tx.y), range: yRange });
    }
    F.layout.barmode = "overlay";
    if (xlog) F.notes.push("Bars show the arithmetic density q₃ = ΔQ₃/Δx [%/µm] at the true class boundaries. On a logarithmic axis the bar areas are not proportional to ΔQ₃; the plotted values are not converted to a density per log interval. The 0 µm pan class is drawn from the left axis edge (hover shows its true boundaries).");
    addQuantiles(ctx, F, { q3: false, yidFor: yidFor, panels: panels });
    F.sizeAxes = ["xaxis"];
  }

  function buildGrouped(ctx, F) {
    var st = ctx.style, dec = st.inspector.decimals;
    var labels = ctx.datasets[0].classes.map(function (c) { return c.label; });
    var top = 0;
    ctx.datasets.forEach(function (d, i) {
      var s = st.series[d.key], name = seriesName(ctx, d);
      d.classes.forEach(function (c) { if (c.dq3_pct > top) top = c.dq3_pct; });
      F.data.push({
        type: "bar", x: labels, y: d.classes.map(function (c) { return c.dq3_pct; }), name: rich(name),
        customdata: d.classes.map(function (c) { return [c.lower, c.upper, c.width, c.midpoint, c.retained_g, c.dq3_pct, c.q3_density, "", c.upper_is_xmax ? " (assumed x<sub>max</sub>)" : ""]; }),
        marker: { color: s.fillColor || s.color, opacity: st.bars.mode === "overlay" ? Math.min(s.barOpacity, 0.55) : s.barOpacity, line: { color: s.barLineColor, width: s.barLineWidth } },
        opacity: seriesOpacity(ctx, d.key, 1), visible: s.visible ? true : "legendonly", legendgroup: d.key, legendrank: legendRank(ctx, d.key, i),
        hovertemplate: "<b>" + hv(name) + "</b><br>Class %{x} µm<br>ΔQ₃ = %{y:." + dec + "f} % of the mass<br><i>Calculated · click for details</i><extra></extra>",
        meta: { key: d.key, role: "bar" }
      });
    });
    F.layout.barmode = st.bars.mode === "overlay" ? "overlay" : "group";
    F.layout.bargap = 0.18; F.layout.bargroupgap = 0.06;
    var tx = defaultTexts(ctx);
    F.layout.xaxis = buildAxis(ctx, "x", { cat: true, title: autoLabel(ctx, "x", tx.x) });
    F.layout.xaxis.showgrid = false;
    F.layout.yaxis = buildAxis(ctx, "y", { title: autoLabel(ctx, "y", tx.y), range: axisRange(st.axes.y, 0, top > 0 ? top * 1.2 : 1, false) });
    F.notes.push("Size classes are shown as equally spaced categories; their true boundaries and widths differ (see hover). Bars show the mass fraction ΔQ₃ per class.");
  }

  /* ----- reference batch helpers (data from /api/graph_reference) ------------ */
  function refInfo(ctx) {
    var r = ctx && ctx.extra && ctx.extra.reference;
    return r && typeof r.key === "string" && Array.isArray(r.results) ? r : null;
  }
  function refResult(ctx, key) {
    var r = refInfo(ctx);
    return r ? r.results.filter(function (z) { return z.key === key; })[0] || null : null;
  }
  function refDataset(ctx) {
    var r = refInfo(ctx);
    return r ? ctx.datasets.filter(function (d) { return d.key === r.key; })[0] || null : null;
  }
  // Signed number with a real minus sign; "±0" when it rounds to zero
  function sgn(v, d) {
    if (!fin(v)) return "—";
    var t = Math.abs(v) < 0.5 * Math.pow(10, -d) ? 0 : v;
    return (t > 0 ? "+" : t < 0 ? "−" : "±") + Math.abs(t).toFixed(d);
  }
  var BASIS_TEXT = {
    both: "measured aperture of both batches",
    batch: "measured aperture of this batch; reference interpolated",
    reference: "measured aperture of the reference; this batch interpolated",
    assumed: "upper boundary x_max (assumed, not measured)"
  };

  function buildQuantCmp(ctx, F) {
    var st = ctx.style, dec = st.inspector.decimals, Q = st.quantiles;
    var xlog = st.axes.x.type === "log";
    var refDs = refDataset(ctx);
    var refName = refDs ? seriesName(ctx, refDs) : "";
    ctx.datasets.forEach(function (d, i) {
      var s = st.series[d.key], name = seriesName(ctx, d);
      var isRef = !!refDs && d.key === refDs.key;
      var rr = refDs && !isRef ? refResult(ctx, d.key) : null;
      var deltas = {};
      if (rr && rr.ok) rr.quantiles.forEach(function (z) { deltas[z.name] = z; });
      var label = rich(name) + (isRef ? " (ref.)" : "");
      var list = d.quantiles.filter(function (q) { return st.quantiles[q.name] && fin(q.value) && q.value > 0; }).map(function (q) {
        var o = Object.assign({ custom: false }, q), z = deltas[q.name];
        if (z && fin(z.delta_um)) { o.delta = z.delta_um; o.deltaRel = z.delta_rel_pct; o.refValue = z.ref_value; o.refName = refName; }
        return o;
      });
      F.data.push({
        type: "scatter", mode: lineMode(s), name: rich(name), x: list.map(function (q) { return q.value; }), y: list.map(function () { return label; }),
        text: list.map(function (q) { return q.name; }),
        customdata: list.map(function (q) {
          var b = q.bracket || {};
          var dtxt = fin(q.delta) ? "<br>Δ" + q.name + " vs. " + hv(refName) + " = " + sgn(q.delta, dec) + " µm" + (fin(q.deltaRel) ? " (" + sgn(q.deltaRel, 1) + " %)" : "")
            : (isRef ? "<br>Reference batch" : "");
          return [q.value, q.q, q.fallback ? 1 : 0, methodText(q.mode, q.fallback), b.x_l, b.q_l, b.x_u, b.q_u, dtxt];
        }),
        line: { color: s.color, width: s.width + 1.5, dash: s.dash },
        marker: { symbol: s.symbol, size: list.map(function (q) { return s.showMarkers ? s.markerSize + (q.name === "D50" ? 6 : 2) : 0; }), color: s.markerColor || s.color, line: { color: s.markerLineColor || "#ffffff", width: Math.max(1, s.markerLineWidth) } },
        opacity: seriesOpacity(ctx, d.key, s.opacity), visible: s.visible ? true : "legendonly", legendgroup: d.key, legendrank: legendRank(ctx, d.key, i),
        hovertemplate: "<b>" + hv(name) + "</b><br>%{text} = %{x:." + dec + "f} µm%{customdata[8]}<br><i>Interpolated · click for details</i><extra></extra>",
        meta: { key: d.key, role: "quant" }
      });
      F.qlists[F.data.length - 1] = list;
      // ΔD50 label below the D50 marker of every non-reference batch
      var d50 = list.filter(function (q) { return q.name === "D50" && fin(q.delta); })[0];
      if (refDs && Q.refDelta && s.visible && d50) {
        F.anns.push({ x: xlog ? log10(d50.value) : d50.value, y: label, xref: "x", yref: "y", showarrow: false, yanchor: "top", yshift: -11,
          text: "ΔD50 " + sgn(d50.delta, Q.labelDecimals) + " µm", font: { size: Math.max(9, Q.labelSize - 0.5), color: s.color, family: st.appearance.fontFamily, weight: 700 },
          bgcolor: hexToRgba(st.appearance.plotBg, 0.8), borderpad: 1, opacity: seriesOpacity(ctx, d.key, 1) });
        F.annMap.push(null);
      }
    });
    // Reference quantiles as dotted vertical lines
    if (refDs && st.series[refDs.key] && st.series[refDs.key].visible) {
      var rc = st.series[refDs.key].color;
      refDs.quantiles.forEach(function (q) {
        if (!st.quantiles[q.name] || !fin(q.value) || q.value <= 0) return;
        F.shapes.push({ type: "line", xref: "x", yref: "y domain", x0: q.value, x1: q.value, y0: 0, y1: 1, line: { color: rc, width: 1.2, dash: "dot" }, opacity: 0.75, layer: "below" });
        F.shapeMap.push(null);
        F.anns.push({ x: xlog ? log10(q.value) : q.value, y: 1, xref: "x", yref: "y domain", yanchor: "bottom", showarrow: false, yshift: 2,
          text: "ref. " + q.name, font: { size: Math.max(9, Q.labelSize - 1), color: rc, family: st.appearance.fontFamily } });
        F.annMap.push(null);
      });
      F.notes.push("Reference batch: " + plainText(refName) + ". Dotted lines mark its quantiles; labels ΔD50 = D50(batch) − D50(reference): positive = coarser, negative = finer.");
    }
    var xr = sizeAxisDefaults(ctx), tx = defaultTexts(ctx);
    F.layout.xaxis = buildAxis(ctx, "x", { title: autoLabel(ctx, "x", tx.x), range: axisRange(st.axes.x, xr[0], xr[1], xlog) });
    F.layout.yaxis = buildAxis(ctx, "y", { cat: true, title: autoLabel(ctx, "y", tx.y), reversed: true, noSpikes: true });
    F.layout.yaxis.showgrid = false;
    F.sizeAxes = ["xaxis"];
  }

  // ΔQ₃(x) = Q₃(batch) − Q₃(reference); values computed in Python (/api/graph_reference)
  function buildQ3Diff(ctx, F) {
    var st = ctx.style, dec = st.inspector.decimals;
    var xlog = st.axes.x.type === "log";
    var refDs = refDataset(ctx);
    var top = 0, xs = [];
    if (!refDs) F.notes.push("Choose a reference batch above the graphs to show the differences.");
    var refName = refDs ? seriesName(ctx, refDs) : "";
    ctx.datasets.forEach(function (d, i) {
      if (!refDs || d.key === refDs.key) return;
      var s = st.series[d.key], name = seriesName(ctx, d), r = refResult(ctx, d.key);
      if (!r || !r.ok) { if (r) F.notes.push(plainText(name) + ": " + r.error); return; }
      var pts = [];
      r.diff.forEach(function (p, j) { if (fin(p.x) && fin(p.dq3) && (!xlog || p.x > 0)) pts.push({ p: p, j: j }); });
      pts.forEach(function (o) { top = Math.max(top, Math.abs(o.p.dq3)); xs.push(o.p.x); });
      var main = pts.filter(function (o) { return !o.p.assumed; });
      var ext = pts.filter(function (o) { return o.p.assumed; });
      if (main.length && ext.length) ext.unshift(main[main.length - 1]);
      var cd = function (o) {
        var p = o.p;
        return [p.q3, p.q3_ref, BASIS_TEXT[p.basis] || p.basis,
          p.dq3 > 0.0005 ? "finer than the reference at this size" : (p.dq3 < -0.0005 ? "coarser than the reference at this size" : "same as the reference"),
          p.fallback ? "<br>log → linear fallback in the pan interval" : ""];
      };
      var ht = "<b>" + hv(name) + "</b> vs. " + hv(refName) + "<br>x = %{x:." + dec + "f} µm · ΔQ₃ = %{y:+." + dec + "f} pp" +
        "<br>Q₃ = %{customdata[0]:." + dec + "f} % (batch) vs. %{customdata[1]:." + dec + "f} % (reference)<br>%{customdata[3]}<br><i>%{customdata[2]}</i>%{customdata[4]}<extra></extra>";
      var op = seriesOpacity(ctx, d.key, s.opacity), rank = legendRank(ctx, d.key, i);
      F.data.push({
        type: "scatter", mode: lineMode(s), name: rich(name), x: main.map(function (o) { return o.p.x; }), y: main.map(function (o) { return o.p.dq3; }),
        customdata: main.map(cd), line: { color: s.color, width: s.width, dash: s.dash }, marker: markerObj(s),
        opacity: op, visible: s.visible ? true : "legendonly", legendgroup: d.key, legendrank: rank, hovertemplate: ht,
        meta: { key: d.key, role: "diff", idx: main.map(function (o) { return o.j; }) }
      });
      if (ext.length > 1) {
        F.data.push({
          type: "scatter", mode: "lines+markers", x: ext.map(function (o) { return o.p.x; }), y: ext.map(function (o) { return o.p.dq3; }),
          customdata: ext.map(cd), line: { color: s.color, width: Math.max(1, s.width * 0.75), dash: "dash" },
          marker: { symbol: "diamond-open", size: ext.map(function (_o, k) { return k === 0 && main.length ? 0 : s.markerSize + 2; }), color: s.color, line: { width: 1.5, color: s.color } },
          opacity: op * 0.8, visible: s.visible, showlegend: false, legendgroup: d.key, hovertemplate: ht,
          meta: { key: d.key, role: "diff", idx: ext.map(function (o) { return o.j; }) }
        });
      }
    });
    if (refDs && xs.length) {
      var rs = st.series[refDs.key];
      F.data.push({
        type: "scatter", mode: "lines", x: [Math.min.apply(null, xs), Math.max.apply(null, xs)], y: [0, 0],
        name: "Reference: " + rich(refName) + " (ΔQ₃ = 0)", line: { color: rs.color, width: Math.max(1.5, rs.width), dash: rs.dash },
        opacity: rs.opacity, visible: rs.visible ? true : "legendonly", legendgroup: refDs.key, legendrank: legendRank(ctx, refDs.key, 0),
        hoverinfo: "skip", meta: { key: refDs.key, role: "ref" }
      });
      var hint = { size: Math.max(9, st.axes.y.tickSize - 1), color: st.appearance.fontColor, family: st.appearance.fontFamily };
      F.anns.push({ xref: "x domain", yref: "y domain", x: 0.01, y: 0.99, xanchor: "left", yanchor: "top", showarrow: false, text: "↑ finer than reference", font: hint, opacity: 0.65 });
      F.annMap.push(null);
      F.anns.push({ xref: "x domain", yref: "y domain", x: 0.01, y: 0.01, xanchor: "left", yanchor: "bottom", showarrow: false, text: "↓ coarser than reference", font: hint, opacity: 0.65 });
      F.annMap.push(null);
    }
    var lim = Math.max(5, Math.ceil(top * 1.25));
    var xr = sizeAxisDefaults(ctx), tx = defaultTexts(ctx);
    F.layout.xaxis = buildAxis(ctx, "x", { title: autoLabel(ctx, "x", tx.x), range: axisRange(st.axes.x, xr[0], xr[1], xlog) });
    F.layout.yaxis = buildAxis(ctx, "y", { title: autoLabel(ctx, "y", tx.y), range: axisRange(st.axes.y, -lim, lim, false), allowNegative: true });
    F.sizeAxes = ["xaxis"];
  }

  function buildFlow(ctx, F) {
    var st = ctx.style, dec = st.inspector.decimals;
    var flows = (ctx.extra && ctx.extra.flow) || [];
    var specs = ((ctx.extra && ctx.extra.flow_specs) || []).filter(function (sp) { return flows.some(function (f) { return f[sp.key]; }); });
    var byKey = {};
    flows.forEach(function (f) { byKey[f.key] = f; });
    var n = Math.max(specs.length, 1), gap = 0.06, w = (1 - gap * (n - 1)) / n;
    var names = ctx.datasets.map(function (d) { return rich(seriesName(ctx, d)); });
    specs.forEach(function (sp, j) {
      var xid = j === 0 ? "x" : "x" + (j + 1);
      var vals = ctx.datasets.map(function (d) { var f = byKey[d.key]; return f && f[sp.key] ? f[sp.key].value : null; }).filter(fin);
      var top = Math.max.apply(null, vals.concat([sp.good_limit])) * 1.25;
      if (!(top > sp.lo)) top = sp.lo + 1;
      var ax = buildAxis(ctx, "x", { title: "", range: [sp.lo, top], domain: [j * (w + gap), j * (w + gap) + w], anchor: "y" });
      F.layout[j === 0 ? "xaxis" : "xaxis" + (j + 1)] = ax;
      F.shapes.push({ type: "rect", xref: xid, yref: "y domain", x0: sp.lo, x1: sp.good_limit, y0: 0, y1: 1, fillcolor: "#1baf7a", opacity: 0.12, line: { width: 0 }, layer: "below" });
      F.shapeMap.push(null);
      // The "good" zone is not only a colour: dotted limit line + text label (readable in black & white)
      F.shapes.push({ type: "line", xref: xid, yref: "y domain", x0: sp.good_limit, x1: sp.good_limit, y0: 0, y1: 1, line: { color: "#0b6b47", width: 1.2, dash: "dot" }, layer: "below" });
      F.shapeMap.push(null);
      F.anns.push({ xref: xid, yref: "y domain", x: sp.good_limit, y: 1, xanchor: "right", yanchor: "top", xshift: -3, yshift: -2, showarrow: false,
        text: "good ≤ " + sp.good_limit + (sp.unit === "°" ? "°" : sp.unit ? " " + esc(sp.unit) : ""),
        font: { size: Math.max(9, st.axes.x.tickSize - 1), color: "#0b6b47", family: st.appearance.fontFamily }, bgcolor: "rgba(255,255,255,0.8)", borderpad: 1 });
      F.annMap.push(null);
      F.anns.push({ xref: xid + " domain", yref: "paper", x: 0, y: 1, yanchor: "bottom", xanchor: "left", showarrow: false, yshift: 4,
        text: "<b>" + esc(sp.title) + (sp.unit ? " [" + esc(sp.unit) + "]" : "") + "</b>", font: { size: st.text.labelSize, color: st.text.labelColor, family: st.appearance.fontFamily } });
      F.annMap.push(null);
      ctx.datasets.forEach(function (d, i) {
        var s = st.series[d.key], f = byKey[d.key], m = f && f[sp.key];
        if (!m) {
          F.anns.push({ xref: xid, yref: "y", x: sp.lo + (top - sp.lo) * 0.02, y: names[i], text: "n/a", showarrow: false, xanchor: "left", font: { size: 11, color: st.appearance.fontColor } });
          F.annMap.push(null);
          return;
        }
        F.data.push({
          type: "bar", orientation: "h", xaxis: xid, yaxis: "y", x: [m.value - sp.lo], base: [sp.lo], y: [names[i]], width: 0.62,
          name: rich(seriesName(ctx, d)), showlegend: j === 0, legendgroup: d.key, legendrank: legendRank(ctx, d.key, i),
          text: [fmt(m.value, Math.max(dec, 2)) + (sp.unit === "°" ? "°" : sp.unit ? " " + sp.unit : "")], textposition: "outside", cliponaxis: false,
          textfont: { size: st.axes.x.tickSize, color: st.appearance.fontColor },
          customdata: [[m.value, m.rating, sp.good_limit, sp.title, sp.unit]],
          marker: { color: s.fillColor || s.color, opacity: s.barOpacity, line: { color: s.barLineColor, width: s.barLineWidth } },
          opacity: seriesOpacity(ctx, d.key, 1), visible: s.visible ? true : "legendonly",
          hovertemplate: "<b>" + hv(seriesName(ctx, d)) + "</b><br>" + esc(sp.title) + " = %{customdata[0]:." + Math.max(dec, 2) + "f} " + esc(sp.unit) +
            "<br>Rating: %{customdata[1]}<br><i>Calculated · click for details</i><extra></extra>",
          meta: { key: d.key, role: "flow", metric: sp.key }
        });
      });
    });
    F.layout.yaxis = buildAxis(ctx, "y", { cat: true, title: autoLabel(ctx, "y", ""), reversed: true, noSpikes: true });
    F.layout.yaxis.showgrid = false;
    // Keep every batch on the category axis (also those without flowability data -> "n/a")
    F.layout.yaxis.categoryorder = "array"; F.layout.yaxis.categoryarray = names;
    F.layout.yaxis.range = [names.length - 0.5, -0.5]; F.layout.yaxis.autorange = false;
    F.layout.barmode = "overlay";
    if (!specs.length) F.notes.push("No flowability columns were found in the uploaded CSV files.");
  }

  function addUserAnnotations(ctx, F, includeUser) {
    var st = ctx.style;
    if (!includeUser) return;
    var xlog = st.axes.x.type === "log" && KIND_INFO[ctx.kind].x === "size";
    var cat = KIND_INFO[ctx.kind].x !== "size";
    st.annotations.forEach(function (a) {
      var color = a.color;
      var lineSt = { color: color, width: a.width, dash: a.dash };
      if (a.type === "text" || a.type === "arrow") {
        if (!fin(a.x) || !fin(a.y) || (xlog && a.x <= 0)) return;
        var ann = { x: xlog ? log10(a.x) : a.x, y: a.y, xref: "x", yref: "y", text: rich(a.text || " "), font: { size: a.fontSize, color: color, family: st.appearance.fontFamily },
          opacity: a.opacity, name: "u|" + a.id, captureevents: true };
        if (a.type === "arrow") { ann.showarrow = true; ann.arrowhead = 2; ann.arrowsize = 1; ann.arrowwidth = a.width; ann.arrowcolor = color; ann.ax = a.ax; ann.ay = a.ay; ann.bgcolor = hexToRgba(st.appearance.plotBg, 0.8); }
        else { ann.showarrow = false; }
        F.userAnns.push(ann); F.userAnnMap.push({ type: "user", id: a.id });
        return;
      }
      var sh = null;
      if (a.type === "hline" && fin(a.y)) sh = { type: "line", xref: "x domain", yref: "y", x0: 0, x1: 1, y0: a.y, y1: a.y, line: lineSt };
      else if (a.type === "vline" && fin(a.x) && !(xlog && a.x <= 0) && !cat) sh = { type: "line", xref: "x", yref: "y domain", x0: a.x, x1: a.x, y0: 0, y1: 1, line: lineSt };
      else if (a.type === "point" && fin(a.x) && fin(a.y) && !(xlog && a.x <= 0) && !cat) sh = { type: "circle", xref: "x", yref: "y", xsizemode: "pixel", ysizemode: "pixel", xanchor: a.x, yanchor: a.y, x0: -9, x1: 9, y0: -9, y1: 9, line: { color: color, width: Math.max(2, a.width) } };
      else if (a.type === "xrange" && fin(a.x) && fin(a.x2) && !cat && !(xlog && (a.x <= 0 || a.x2 <= 0))) sh = { type: "rect", xref: "x", yref: "y domain", x0: a.x, x1: a.x2, y0: 0, y1: 1, fillcolor: color, line: { width: 0 }, opacity: a.opacity, layer: "below" };
      else if (a.type === "region" && fin(a.x) && fin(a.x2) && fin(a.y) && fin(a.y2) && !cat && !(xlog && (a.x <= 0 || a.x2 <= 0))) sh = { type: "rect", xref: "x", yref: "y", x0: a.x, x1: a.x2, y0: a.y, y1: a.y2, fillcolor: color, line: { color: color, width: a.width, dash: "dash" }, opacity: a.opacity, layer: "below" };
      if (!sh) return;
      sh.editable = true;
      sh.name = "u|" + a.id;
      if (a.type === "hline" || a.type === "vline") sh.opacity = a.opacity;
      if (a.text && a.type !== "point") sh.label = { text: rich(a.text), font: { size: a.fontSize, color: color }, textposition: a.type === "vline" ? "end" : (a.type === "hline" ? "end" : "top left") };
      F.userShapes.push(sh); F.userShapeMap.push({ type: "user", id: a.id });
    });
  }

  function addSessionOverlays(ctx, F, includeUser) {
    var st = ctx.style, state = ctx.state;
    if (!state || !includeUser) return;
    if (st.inspector.pinHighlight && state.pins.length) {
      var groups = {};
      state.pins.forEach(function (p) {
        if (!fin(p.px) || p.py === undefined || p.py === null) return;
        var k = (p.xaxis || "x") + "|" + (p.yaxis || "y");
        (groups[k] = groups[k] || []).push(p);
      });
      Object.keys(groups).forEach(function (k) {
        var ps = groups[k], ax = k.split("|");
        F.data.push({ type: "scatter", mode: "markers+text", xaxis: ax[0], yaxis: ax[1], x: ps.map(function (p) { return p.px; }), y: ps.map(function (p) { return p.py; }),
          text: ps.map(function (p) { return "#" + p.n; }), textposition: "top right", textfont: { size: 10, color: "#c0392b" },
          marker: { symbol: "circle-open", size: 17, color: "#c0392b", line: { width: 2.2, color: "#c0392b" } }, hoverinfo: "skip", showlegend: false, cliponaxis: false, meta: { role: "pins" } });
      });
    }
    if (ctx.kind === "q3" && st.inspector.guides && state.queries.length) {
      var gx = [], gy = [], tx = [], cd = [];
      var dec = st.inspector.decimals;
      var xlog = st.axes.x.type === "log";
      var farLeft = xlog ? 1e-6 : -1e9;
      state.queries.forEach(function (q) {
        q.results.forEach(function (r) {
          if (!r.ok) return;
          var color = (st.series[r.key] && st.series[r.key].color) || "#c0392b";
          if (xlog && !(r.x > 0)) return;
          F.shapes.push({ type: "line", xref: "x", yref: "y", x0: r.x, x1: r.x, y0: -1000, y1: r.q3, line: { color: color, width: 1.2, dash: "dot" } });
          F.shapeMap.push(null);
          F.shapes.push({ type: "line", xref: "x", yref: "y", x0: farLeft, x1: r.x, y0: r.q3, y1: r.q3, line: { color: color, width: 1.2, dash: "dot" } });
          F.shapeMap.push(null);
          gx.push(r.x); gy.push(r.q3); tx.push(r.name || r.key);
          cd.push([methodText(r.mode, r.fallback), r.type === "size" ? "x = " + fmt(r.input, dec) + " µm (input)" : "Q₃ = " + fmt(r.input, dec) + " % (input)"]);
        });
      });
      if (gx.length) F.data.push({ type: "scatter", mode: "markers", x: gx, y: gy, text: tx, customdata: cd,
        marker: { symbol: "x", size: 11, color: "#c0392b", line: { width: 1, color: "#ffffff" } }, showlegend: false, cliponaxis: false,
        hovertemplate: "<b>%{text}</b><br>x = %{x:." + dec + "f} µm · Q₃ = %{y:." + dec + "f} %<br><i>Read-out (interpolated) · details below the graph</i><extra></extra>",
        meta: { role: "query" } });
    }
  }

  function legendLayout(st) {
    var lg = st.legend;
    var P = { "top-left": [0, 1], "top-center": [0.5, 1], "top-right": [1, 1], "middle-left": [0, 0.5], "middle-right": [1, 0.5], "bottom-left": [0, 0], "bottom-center": [0.5, 0], "bottom-right": [1, 0] };
    var p = P[lg.position] || P["top-left"];
    var out = {
      orientation: lg.orientation === "h" ? "h" : "v", font: { size: lg.fontSize, color: lg.fontColor, family: st.appearance.fontFamily },
      bgcolor: hexToRgba(lg.bg, lg.bgOpacity), bordercolor: lg.border, borderwidth: lg.borderWidth,
      title: { text: lg.title ? rich(lg.title) : "", font: { size: lg.fontSize, color: lg.fontColor, weight: 700 } },
      traceorder: "normal", groupclick: "togglegroup", itemsizing: "constant"
    };
    if (lg.inside) {
      out.x = p[0] === 0 ? 0.01 : (p[0] === 1 ? 0.99 : 0.5); out.y = p[1] === 1 ? 0.99 : (p[1] === 0 ? 0.01 : 0.5);
      out.xanchor = p[0] === 0 ? "left" : (p[0] === 1 ? "right" : "center"); out.yanchor = p[1] === 1 ? "top" : (p[1] === 0 ? "bottom" : "middle");
    } else if (p[0] === 1) { out.x = 1.02; out.xanchor = "left"; out.y = p[1] === 1 ? 1 : (p[1] === 0 ? 0 : 0.5); out.yanchor = p[1] === 1 ? "top" : (p[1] === 0 ? "bottom" : "middle"); }
    else if (p[0] === 0) { out.x = -0.1; out.xanchor = "right"; out.y = p[1] === 1 ? 1 : (p[1] === 0 ? 0 : 0.5); out.yanchor = p[1] === 1 ? "top" : (p[1] === 0 ? "bottom" : "middle"); }
    else if (p[1] === 1) { out.x = 0.5; out.xanchor = "center"; out.y = 1.02; out.yanchor = "bottom"; }
    else { out.x = 0.5; out.xanchor = "center"; out.y = -0.18; out.yanchor = "top"; }
    return out;
  }

  /*
   * buildFigure(ctx, opt) — opt.export: export settings (title/legend/annotations/transparent),
   * opt.size: {width, height} in layout px, opt.view: axis ranges to freeze (current zoom).
   */
  /* Full-number tick labels for logarithmic particle-size axes (50, 100, 200, 500 ... µm)
   * instead of Plotly's abbreviated "2 3 4 ... 9" digits between the decades. The tick set
   * adapts to the visible range: 1-2-5 per decade for wide views, 1...9 per decade for about
   * one decade, and evenly spaced round values when zoomed in further. */
  function niceStep(raw) {
    var p = Math.pow(10, Math.floor(log10(raw))), m = raw / p;
    return (m <= 1 ? 1 : m <= 2 ? 2 : m <= 2.5 ? 2.5 : m <= 5 ? 5 : 10) * p;
  }
  function tickLabel(v) {
    var d = v >= 10 ? 0 : (v >= 1 ? 1 : Math.min(6, Math.ceil(-log10(v)) + 1));
    return String(+v.toFixed(d));
  }
  function logSizeTicks(r) {
    var a = Math.min(r[0], r[1]), b = Math.max(r[0], r[1]), span = b - a;
    var lo = Math.pow(10, a), hi = Math.pow(10, b), vals = [];
    if (!isFinite(span) || span <= 0) return null;
    var minor = [];
    var inside = function (v) { return v >= lo * 0.9999 && v <= hi * 1.0001; };
    if (span >= 0.75) {
      var wide = span > 1.6;
      var mant = wide ? [1, 2, 5] : [1, 2, 3, 4, 5, 6, 7, 8, 9];
      var mmin = wide ? [3, 4, 6, 7, 8, 9] : [1.5, 2.5, 3.5, 4.5, 5.5, 6.5, 7.5, 8.5, 9.5];
      for (var e = Math.floor(a) - 1; e <= Math.ceil(b); e++) {
        var p10 = Math.pow(10, e);
        mant.forEach(function (m) { var v = +(m * p10).toPrecision(12); if (inside(v)) vals.push(v); });
        if (span <= 2.5 || wide) mmin.forEach(function (m) { var v = +(m * p10).toPrecision(12); if (inside(v)) minor.push(v); });
      }
    } else {
      var step = niceStep((hi - lo) / 6);
      for (var v = Math.ceil(lo / step) * step; v <= hi * 1.0001; v += step) vals.push(+v.toPrecision(12));
      for (var w = Math.ceil(lo / (step / 2)) * (step / 2); w <= hi * 1.0001; w += step / 2) {
        w = +w.toPrecision(12); if (vals.indexOf(w) < 0) minor.push(w);
      }
    }
    return { vals: vals, text: vals.map(tickLabel), minor: minor };
  }
  // Layout keys of the x-axes that get the full-number labels (log particle-size axes whose
  // tick spacing / number format has not been set by hand in the Axes tab)
  function logTickAxes(ctx, L) {
    var a = ctx.style.axes.x;
    if (KIND_INFO[ctx.kind].x !== "size" || a.type !== "log" || a.dtick !== "" || a.sci || a.decimals !== "") return [];
    return Object.keys(L).filter(function (k) { return /^xaxis\d*$/.test(k) && L[k] && L[k].type === "log"; });
  }
  function applyLogTicks(ax, range) {
    var t = Array.isArray(range) ? logSizeTicks(range) : null;
    if (!t || !t.vals.length) return;
    ax.tickmode = "array"; ax.tickvals = t.vals; ax.ticktext = t.text;
    if (ax.minor) { ax.minor.tickmode = "array"; ax.minor.tickvals = t.minor; }
  }

  function buildFigure(ctx, opt) {
    opt = opt || {};
    var st = ctx.style, ap = st.appearance, tx = st.text;
    var ex = opt.export || null;
    var F = { data: [], layout: {}, shapes: [], shapeMap: [], anns: [], annMap: [], userAnns: [], userAnnMap: [], userShapes: [], userShapeMap: [], notes: [], qlists: {}, sizeAxes: [] };
    var includeUser = !ex || ex.annotations;
    switch (ctx.kind) {
      case "q3": buildQ3(ctx, F); break;
      case "q3d": case "q3dmulti": buildDensity(ctx, F); break;
      case "dq3grouped": buildGrouped(ctx, F); break;
      case "quantcmp": buildQuantCmp(ctx, F); break;
      case "q3diff": buildQ3Diff(ctx, F); break;
      case "flow": buildFlow(ctx, F); break;
      default: throw new Error("Unknown graph kind " + ctx.kind);
    }
    addUserAnnotations(ctx, F, includeUser);
    addSessionOverlays(ctx, F, includeUser && !ex);
    var L = F.layout;
    var deft = defaultTexts(ctx);
    var title = tx.title !== null && tx.title !== undefined ? tx.title : deft.title;
    var subtitle = tx.subtitle !== null && tx.subtitle !== undefined ? tx.subtitle : deft.subtitle;
    var showTitle = tx.showTitle && (!ex || ex.title) && (title || subtitle);
    L.font = { family: ap.fontFamily, size: ap.fontSize, color: ap.fontColor };
    L.paper_bgcolor = ex && ex.transparent ? "rgba(0,0,0,0)" : ap.paperBg;
    L.plot_bgcolor = ex && ex.transparent ? "rgba(0,0,0,0)" : ap.plotBg;
    L.margin = { l: ap.marginL, r: ap.marginR, t: showTitle ? ap.marginT : Math.min(ap.marginT, 36), b: ap.marginB, pad: 0, autoexpand: true };
    if (showTitle) {
      var align = tx.titleAlign;
      L.title = {
        text: rich(title || ""), xref: "container", x: align === "left" ? 0.02 : (align === "right" ? 0.98 : 0.5),
        xanchor: align === "left" ? "left" : (align === "right" ? "right" : "center"), yref: "container", y: 0.985, yanchor: "top",
        font: fontObj(tx.fontFamily, tx.titleSize, tx.titleColor, tx.titleBold, tx.titleItalic), pad: { t: 4, b: 4 }
      };
      if (subtitle) L.title.subtitle = { text: rich(subtitle), font: { family: tx.fontFamily, size: Math.max(9, Math.round(tx.titleSize * 0.66)), color: tx.titleColor } };
    } else {
      L.title = { text: "" };
    }
    L.showlegend = st.legend.show && (!ex || ex.legend);
    L.legend = legendLayout(st);
    L.hovermode = ctx.state && ctx.state.queryClick ? false : "closest";
    L.hoverlabel = { font: { family: ap.fontFamily, size: Math.max(11, ap.fontSize - 1) }, align: "left" };
    if (ctx.state && ctx.state.spikes && !ex) L.spikedistance = -1;
    L.dragmode = ctx.state ? (ctx.state.queryClick ? false : ctx.state.dragmode) : "zoom";
    L.uirevision = ctx.id + "|" + (ctx.state ? ctx.state.uirev : 0);
    L.shapes = F.userShapes.concat(F.shapes);
    L.annotations = F.userAnns.concat(F.anns);
    F.annIndex = F.userAnnMap.concat(F.annMap);
    F.shapeIndex = F.userShapeMap.concat(F.shapeMap);
    if (opt.size) { L.width = opt.size.width; L.height = opt.size.height; L.autosize = false; }
    if (opt.view) Object.keys(opt.view).forEach(function (k) {
      if (L[k]) { L[k].range = opt.view[k].slice(); L[k].autorange = false; }
    });
    F.logTickAxes = logTickAxes(ctx, L);
    F.logTickAxes.forEach(function (k) { applyLogTicks(L[k], L[k].range); });
    return F;
  }
  G._buildFigure = buildFigure;

  // textEdit: { title, axes, legend } - which texts can be edited by clicking them in the graph.
  // The app's own toolbar replaces Plotly's mode bar, so only one toolbar is shown.
  function plotConfig(staticMode, textEdit) {
    var te = textEdit || {};
    return {
      responsive: true, scrollZoom: !staticMode, displaylogo: false, displayModeBar: false,
      modeBarButtonsToRemove: ["toImage", "sendDataToCloud", "lasso2d", "select2d"],
      edits: { annotationPosition: true, annotationTail: true, annotationText: false, axisTitleText: !!te.axes, titleText: !!te.title,
        legendText: !!te.legend, legendPosition: false, shapePosition: false },
      doubleClick: "reset+autosize", showTips: false
    };
  }
  // Direct text editing only where every editable text exists: Plotly shows a grey
  // "Click to enter ..." placeholder for empty editable titles, which would clutter the graph.
  function textEditFor(F) {
    var L = F.layout, axes = true;
    Object.keys(L).forEach(function (k) {
      if (/^[xy]axis\d*$/.test(k) && !(L[k].title && L[k].title.text)) axes = false;
    });
    return { title: !!(L.title && L.title.text), axes: axes && !!L.xaxis && !!L.yaxis && !L.xaxis2 && !L.yaxis2, legend: !!L.showlegend };
  }

  /* ------------------------------------------------------------------------
   * Graph instances: DOM, rendering, interaction, inspector, queries
   * ---------------------------------------------------------------------- */
  var registry = new Map();   // graph id -> Graph
  var syncing = false;
  var activeGraph = null;      // graph that receives scroll-zoom and keyboard shortcuts
  var HISTORY_MAX = 100;

  /*
   * Zoom limits: the view may extend at most 1 decade (log axes) or half the default span
   * (linear axes) beyond the application's default range on each side; zooming in stops at
   * 0.02 decades or 1/1000 of the default span. `def` and `r` are in Plotly axis units.
   */
  // Outer zoom/pan bounds of an axis in Plotly axis units. On a linear axis whose default
  // range starts at or above 0 the lower bound never goes below 0 (no negative particle
  // sizes, Q3 percentages, q3 densities or flow values are ever shown, on x or y).
  function axisBounds(def, isLog, floorZero) {
    var span0 = def[1] - def[0];
    var margin = isLog ? 0.25 : span0 * 0.5;
    var lo = def[0] - margin, hi = def[1] + margin;
    if (floorZero && !isLog && def[0] >= 0) lo = Math.max(0, lo);
    return [lo, hi];
  }
  function clampRange(r, def, isLog, floorZero) {
    if (!Array.isArray(r) || !Array.isArray(def) || !(def[1] > def[0])) return r;
    var span0 = def[1] - def[0];
    var bd = axisBounds(def, isLog, floorZero);
    var lo = bd[0], hi = bd[1];
    var maxSpan = hi - lo, minSpan = isLog ? 0.02 : span0 / 1000;
    var a = Math.min(r[0], r[1]), b = Math.max(r[0], r[1]);
    if (!isFinite(a) || !isFinite(b)) return [def[0], def[1]];
    var span = b - a;
    if (span > maxSpan) { a = lo; b = hi; }
    else if (span < minSpan) { var c = (a + b) / 2; a = c - minSpan / 2; b = c + minSpan / 2; }
    if (a < lo) { b += lo - a; a = lo; }
    if (b > hi) { a -= b - hi; b = hi; }
    return [a, b];
  }

  function setActiveGraph(g) {
    if (activeGraph === g) return;
    if (activeGraph && activeGraph.root) activeGraph.root.classList.remove("g5g-active");
    activeGraph = g;
    if (g && g.root) g.root.classList.add("g5g-active");
  }
  // A click inside a graph activates it (scroll-zoom + shortcuts); a click elsewhere deactivates.
  document.addEventListener("mousedown", function (e) {
    var t = e.target;
    if (!t || !t.closest) return;
    if (t.closest("#g5g-drawer") || t.closest("#g5g-toasts")) return;
    var root = t.closest(".g5g");
    var g = null;
    if (root) registry.forEach(function (x) { if (x.root === root) g = x; });
    var inMenu = t.closest(".g5g-more");
    registry.forEach(function (x) { if (!inMenu || !x.root.contains(inMenu)) x.toggleMenu(false); });
    setActiveGraph(g);
  }, true);

  function Graph(slot, spec) {
    this.slot = slot;
    this.id = spec.id;
    this.state = { pins: [], queries: [], dragmode: "zoom", spikes: false, queryClick: false, max: false, uirev: 1, inspector: false, pinSeq: 0 };
    this.qcache = new Map();
    this._pending = false;
    this._destroyed = false;
    this.buildDom();
    this.setData(spec);
  }

  Graph.prototype.ctx = function () {
    return { id: this.id, kind: this.kind, datasets: this.datasets, extra: this.extra, style: this.style, state: this.state, qcache: this.qcache };
  };

  Graph.prototype.setData = function (spec) {
    // stateKey (optional): changes when derived content changes without new data (e.g. another reference batch)
    var oldSig = (this.datasets || []).map(function (d) { return d.signature; }).join(",") + ((this.spec && this.spec.stateKey) ? "|" + this.spec.stateKey : "");
    this.spec = spec;
    this.kind = spec.kind;
    this.datasets = spec.datasets || [];
    this.extra = spec.extra || null;
    this.syncGroup = spec.sync || null;
    this.staticPng = spec.staticPng || null;
    var newSig = this.datasets.map(function (d) { return d.signature; }).join(",") + (spec.stateKey ? "|" + spec.stateKey : "");
    if (spec.freshStyle && this._styleSig !== newSig) {
      // Each new calculation starts from the default ("original") look, exactly like the
      // sieve-comparison graphs; customizations only apply to the data they were made for.
      delete STYLES[this.id]; persistStyles();
    }
    this._styleSig = newSig;
    this.style = sanitizeStyle(this.ctx(), STYLES[this.id]);
    if (oldSig !== newSig) {
      // New experimental data: forget the old zoom window (Plotly would otherwise keep it via
      // uirevision and show an empty part of the new graph), pins, queries and undo history.
      this.state.uirev += 1;
      this._prevRanges = null;
    }
    if (oldSig && oldSig !== newSig) {
      // New experimental data: pinned values and query results referred to the old dataset
      this.state.pins = []; this.state.queries = []; this.nav = null; this.navRec = null;
      this.hist = { past: [], future: [] }; this._last = null;
      if (this.updateUndoButtons) this.updateUndoButtons();
    }
    this.root.setAttribute("data-kind", this.kind);
    this.updateToolbar();
    this.render();
    this.ensureCustomQuantiles();
  };

  Graph.prototype.buildDom = function () {
    var self = this;
    var root = document.createElement("div");
    root.className = "g5g";
    root.setAttribute("data-gid", this.id);
    root.innerHTML =
      '<div class="g5g-toolbar" role="toolbar" aria-label="Graph tools">' +
      '<span class="g5g-grp" role="group" aria-label="Main actions">' +
      '<button type="button" class="g5g-btn g5g-btn-main" data-a="edit" title="Change colours, titles, axes, legend … (E)">&#9998; Edit Graph</button>' +
      '<button type="button" class="g5g-btn g5g-read-btn hidden" data-a="read" aria-pressed="false" title="Move the mouse over the graph to see Q₃ at any particle size; click to keep the value">&#128205; Read values</button>' +
      '<button type="button" class="g5g-btn" data-a="inspect" aria-pressed="false" title="Show pinned points and read-outs below the graph">Inspect Data</button>' +
      '<button type="button" class="g5g-btn" data-a="export" title="Save as PNG, SVG, PDF, HTML, CSV or JSON">Export</button>' +
      "</span>" +
      '<span class="g5g-grp" role="group" aria-label="View">' +
      '<button type="button" class="g5g-btn" data-a="undo" title="Undo (Ctrl+Z)" disabled>&#8630; Undo</button>' +
      '<button type="button" class="g5g-btn" data-a="redo" title="Redo (Ctrl+Y or Ctrl+Shift+Z)" disabled>&#8631; Redo</button>' +
      '<span class="g5g-seg"><button type="button" class="g5g-btn" data-a="mode-zoom" aria-pressed="false" title="Drag a rectangle to zoom in">Zoom</button><button type="button" class="g5g-btn" data-a="mode-pan" aria-pressed="false" title="Drag to move the view">Pan</button></span>' +
      '<button type="button" class="g5g-btn" data-a="reset-zoom" title="Back to the default view (0, R or Home; double-click in the graph)">Reset Zoom</button>' +
      '<button type="button" class="g5g-btn" data-a="max" title="Enlarge to full window (F; Esc to close)">Full Screen</button>' +
      "</span>" +
      '<span class="g5g-sep"></span>' +
      '<span class="g5g-more"><button type="button" class="g5g-btn" data-a="more" aria-haspopup="true" aria-expanded="false" title="More view and style options">&#8943; More</button>' +
      '<div class="g5g-menu hidden" role="menu" aria-label="More graph options">' +
      '<button type="button" class="g5g-btn" role="menuitem" data-a="spikes">Crosshair: off<span class="g5g-menu-hint">Guide lines that follow the cursor</span></button>' +
      '<button type="button" class="g5g-btn" role="menuitem" data-a="autoscale">Fit all data<span class="g5g-menu-hint">Zoom so every plotted point is visible (can differ from Reset Zoom)</span></button>' +
      '<button type="button" class="g5g-btn g5g-sync hidden" role="menuitem" data-a="sync">Sync zoom<span class="g5g-menu-hint">Zoom the particle-size axis of related graphs together</span></button>' +
      '<div class="g5g-menu-sep"></div>' +
      '<button type="button" class="g5g-btn" role="menuitem" data-a="load-style">Apply a style preset …<span class="g5g-menu-hint">Publication, black &amp; white, colour-blind friendly …</span></button>' +
      '<button type="button" class="g5g-btn" role="menuitem" data-a="save-style">Save current style …</button>' +
      '<button type="button" class="g5g-btn" role="menuitem" data-a="reset-style">Reset style to default<span class="g5g-menu-hint">Can be undone</span></button>' +
      '<div class="g5g-menu-sep"></div>' +
      '<button type="button" class="g5g-btn g5g-static hidden" role="menuitem" data-a="static">&#11015; Original report image (PNG)</button>' +
      '<button type="button" class="g5g-btn" role="menuitem" data-a="help">&#9000; Keyboard shortcuts &amp; tips</button>' +
      "</div></span>" +
      "</div>" +
      '<div class="g5g-help hidden"></div>' +
      '<div class="g5g-plotwrap" tabindex="0" role="group" aria-roledescription="interactive graph"><button type="button" class="g5g-close-max hidden" data-a="max">&times; Close full screen</button>' +
      '<div class="g5g-badge" title="Scroll = zoom, + / − = zoom, Ctrl+Z = undo, ? = all shortcuts">&#9679; Active &middot; Esc to leave</div>' +
      '<div class="g5g-wheelhint">Click the graph first to zoom with the mouse wheel</div>' +
      '<div class="g5g-plot" aria-hidden="true"></div><div class="g5g-livelayer hidden" aria-hidden="true"></div></div>' +
      '<p class="g5g-sr g5g-summary"></p>' +
      '<p class="g5g-sr g5g-navinfo">Open Inspect Data to step through the data points with the arrow keys: left and right move along a series, up and down switch series, Enter pins the point.</p>' +
      '<div class="g5g-sr g5g-live" role="status" aria-live="polite"></div>' +
      '<div class="g5g-key" aria-label="Value types in this graph"></div>' +
      '<div class="g5g-notes"></div>' +
      '<details class="g5g-tableview"><summary>&#9638; Show data as table</summary><div class="g5g-tv-body"></div></details>' +
      '<div class="g5g-inspector hidden"></div>';
    this.root = root;
    this.plot = root.querySelector(".g5g-plot");
    this.wrap = root.querySelector(".g5g-plotwrap");
    this.notesEl = root.querySelector(".g5g-notes");
    this.inspEl = root.querySelector(".g5g-inspector");
    this.keyEl = root.querySelector(".g5g-key");
    this.menuEl = root.querySelector(".g5g-menu");
    this.sumEl = root.querySelector(".g5g-summary");
    this.liveEl = root.querySelector(".g5g-live");
    this.liveLayer = root.querySelector(".g5g-livelayer");
    this.tvEl = root.querySelector(".g5g-tableview");
    var sid = "g5g-s-" + uid();
    this.sumEl.id = sid;
    root.querySelector(".g5g-navinfo").id = sid + "n";
    this.wrap.setAttribute("aria-describedby", sid + " " + sid + "n");
    // Keyboard access: focusing the graph activates it (zoom/pan/undo shortcuts, point navigation)
    this.wrap.addEventListener("focus", function () { setActiveGraph(self); });
    this.wrap.addEventListener("blur", function () { try { window.Plotly.Fx.unhover(self.plot); } catch (_e) { /* not ready */ } });
    this.tvEl.addEventListener("toggle", function () { if (self.tvEl.open) self.renderTable(true); });
    this._readOpen = false;
    // Remember whether the "How to read this graph" box is open across re-renders
    this.notesEl.addEventListener("toggle", function (e) {
      if (e.target && e.target.classList && e.target.classList.contains("g5g-read")) self._readOpen = e.target.open;
    }, true);
    this.slot.innerHTML = "";
    this.slot.appendChild(root);
    this.slot.setAttribute("data-mounted", "1");
    root.addEventListener("click", function (e) {
      var b = e.target.closest("[data-a]");
      if (!b || !root.contains(b)) return;
      var a = b.getAttribute("data-a");
      if (a !== "more") self.toggleMenu(false);
      self.action(a, b);
    });
    this.inspEl.addEventListener("click", function (e) { self.inspectorClick(e); });
    this.inspEl.addEventListener("change", function (e) { self.inspectorChange(e); });
    this.inspEl.addEventListener("keydown", function (e) {
      if (e.key === "Enter" && e.target.matches("input[data-q]")) { e.preventDefault(); self.runQuery(e.target.getAttribute("data-q")); }
    });
    this.hist = { past: [], future: [] };
    this._last = null;
    this._commitTimer = null;
    this.helpEl = root.querySelector(".g5g-help");
    this.hintEl = root.querySelector(".g5g-wheelhint");
    // Mouse-wheel zoom only after the graph was clicked: block the wheel before Plotly sees it.
    this.wrap.addEventListener("wheel", function (e) {
      if (activeGraph === self) return;
      e.stopPropagation();
      self.hintEl.classList.add("is-on");
      clearTimeout(self._hintTimer);
      self._hintTimer = setTimeout(function () { self.hintEl.classList.remove("is-on"); }, 1400);
    }, { capture: true, passive: true });
    if (window.ResizeObserver) {
      this._ro = new ResizeObserver(debounce(function () { if (!self._destroyed) self.onResize(); }, 120));
      this._ro.observe(this.wrap);
    }
  };

  Graph.prototype.updateToolbar = function () {
    var r = this.root, st = this.state;
    var set = function (a, on) {
      var b = r.querySelector('[data-a="' + a + '"]');
      if (!b) return;
      b.classList.toggle("is-on", !!on);
      if (b.hasAttribute("aria-pressed")) b.setAttribute("aria-pressed", on ? "true" : "false");
    };
    var label = function (a, text) { var b = r.querySelector('[data-a="' + a + '"]'); if (b && b.firstChild) b.firstChild.nodeValue = text; };
    set("mode-zoom", st.dragmode === "zoom" && !st.queryClick);
    set("mode-pan", st.dragmode === "pan" && !st.queryClick);
    set("spikes", st.spikes);
    label("spikes", "Crosshair: " + (st.spikes ? "on" : "off"));
    set("inspect", st.inspector);
    set("read", st.queryClick);
    r.querySelector('[data-a="read"]').classList.toggle("hidden", this.kind !== "q3");
    r.classList.toggle("g5g-querying", !!st.queryClick);
    r.querySelector('[data-a="sync"]').classList.toggle("hidden", !this.syncGroup);
    set("sync", PREFS.sync);
    label("sync", "Sync zoom: " + (PREFS.sync ? "on" : "off"));
    r.querySelector('[data-a="static"]').classList.toggle("hidden", !this.staticPng);
    r.querySelector(".g5g-close-max").classList.toggle("hidden", !st.max);
    var noZoom = this.kind === "flow";
    r.querySelector('[data-a="spikes"]').disabled = noZoom;
  };

  Graph.prototype.plotSize = function () {
    var ap = this.style.appearance;
    if (this.state.max) {
      var tb = this.root.querySelector(".g5g-toolbar");
      return { width: null, height: Math.max(300, window.innerHeight - (tb ? tb.offsetHeight : 40) - 70) };
    }
    var w = ap.width > 0 ? ap.width : (this.wrap.clientWidth || 800);
    var h = ap.aspect > 0 ? Math.round(w / ap.aspect) : ap.height;
    return { width: ap.width > 0 ? ap.width : null, height: clamp(h, 200, 4000) };
  };

  Graph.prototype.render = function () {
    if (this._destroyed || !G.available()) return;
    var self = this;
    var F;
    try {
      F = buildFigure(this.ctx());
    } catch (err) {
      this.notesEl.innerHTML = '<div class="g5g-note g5g-note-err">Graph could not be rendered: ' + esc(err.message) + "</div>";
      this._readHtml = null;
      return;
    }
    this.fig = F;
    // Copy of the default axis ranges (Plotly mutates the layout object while zooming)
    this._defRanges = {};
    var defs = this._defRanges;
    Object.keys(F.layout).forEach(function (k) {
      if (/^[xy]axis\d*$/.test(k) && Array.isArray(F.layout[k].range)) defs[k] = F.layout[k].range.slice();
    });
    // Hard zoom-out / pan limits: Plotly itself stops wheel zoom, drag zoom and panning at
    // these bounds (minallowed/maxallowed), so the view is physically locked instead of
    // overshooting and snapping back. enforceLimits() remains as a fallback.
    Object.keys(defs).forEach(function (k) {
      var ax = F.layout[k];
      if (!ax || ax.type === "category" || !(defs[k][1] > defs[k][0])) return;
      var bd = axisBounds(defs[k], ax.type === "log", true);
      ax.minallowed = bd[0];
      ax.maxallowed = bd[1];
    });
    var size = this.plotSize();
    this.plot.style.height = size.height + "px";
    this.plot.style.width = size.width ? size.width + "px" : "100%";
    this.wrap.classList.toggle("g5g-fixedwidth", !!size.width);
    F.layout.height = size.height;
    if (size.width) F.layout.width = size.width;
    F.layout.autosize = !size.width;
    var notes = F.notes.slice();
    this.datasets.forEach(function (d) { if (d.interpolation_note && (self.kind === "q3" || self.kind === "q3d")) notes.push(d.name + ": " + d.interpolation_note); });
    var keyHtml = valueTypeKey(this.ctx());
    if (keyHtml !== this._keyHtml) { this.keyEl.innerHTML = keyHtml; this._keyHtml = keyHtml; }
    var summary = graphSummary(this.ctx());
    this.sumEl.textContent = summary;
    this.wrap.setAttribute("aria-label", graphTitle(this.ctx()) + " – " + KIND_INFO[this.kind].label);
    if (this.tvEl.open) this.renderTable(false);
    var readHtml = readGuide(this.kind, notes, this._readOpen);
    if (readHtml !== this._readHtml || !this.notesEl.querySelector(".g5g-read")) { this.notesEl.innerHTML = readHtml; this._readHtml = readHtml; }
    this._internal = true;
    this._textEdit = textEditFor(F);
    // Plotly shows a grey "Click to enter Plot subtitle" placeholder when the title is editable
    // and no subtitle is set; hide it (subtitles can still be added in Edit Graph → Title & Labels).
    this.root.classList.toggle("g5g-nosub", !(F.layout.title && F.layout.title.subtitle && F.layout.title.subtitle.text));
    var p = window.Plotly.react(this.plot, F.data, F.layout, plotConfig(false, this._textEdit));
    p.then(function () {
      self._internal = false;
      if (!self._bound) self.bindPlotEvents();
      if (!self._last && !self._applying) self._last = self.snapshot();
      self.rememberRanges();
    }, function (err) {
      self._internal = false;
      self.notesEl.innerHTML += '<div class="g5g-note g5g-note-err">Rendering error: ' + esc(err && err.message ? err.message : err) + "</div>";
      self._readHtml = null;
    });
    if (this.state.inspector) this.renderInspector();
    if (Drawer.inst === this && Drawer.needsRefresh) { Drawer.needsRefresh = false; Drawer.render(); }
    return p;
  };

  // Value-type key below the graph: which kinds of numbers the graph shows
  function valueTypeKey(ctx) {
    var st = ctx.style, kind = ctx.kind, list = [];
    var anyQ = st.quantiles.D10 || st.quantiles.D50 || st.quantiles.D90 || (st.quantiles.custom || []).length;
    if (kind === "q3") {
      list = ["measured"];
      if (anyQ) list.push("interpolated");
      list.push("assumed");
      if (st.axes.x.type !== "log") list.push("definition");
    } else if (kind === "q3d" || kind === "q3dmulti") {
      list = ["calculated"];
      if (anyQ) list.push("interpolated");
      list.push("assumed");
    } else if (kind === "dq3grouped") list = ["calculated"];
    else if (kind === "quantcmp") list = ["interpolated"];
    else if (kind === "q3diff") list = ["difference", "interpolated", "assumed"];
    else if (kind === "flow") list = ["calcflow"];
    if (!list.length) return "";
    return list.map(function (t) {
      var v = VALUE_TYPES[t], code = t === "calcflow" || t === "difference" ? "calculated" : t;
      return '<span class="g5g-key-item"><span class="g5g-type g5g-type-' + code + '">' + v[0] + "</span><span>" + v[1] + "</span></span>";
    }).join("") + '<span class="g5g-key-item">Click any point or bar to pin its exact values.</span>';
  }
  // "How to read this graph" box; the technical notes of the figure are shown inside it
  function readGuide(kind, notes, open) {
    var items = READ_HELP[kind] || [];
    if (!items.length && !notes.length) return "";
    var label = "How to read this graph" + (notes.length ? " · " + notes.length + " note" + (notes.length > 1 ? "s" : "") : "");
    return '<details class="g5g-read"' + (open ? " open" : "") + "><summary>&#9432; " + label + "</summary>" +
      (items.length ? "<ul>" + items.map(function (t) { return "<li>" + t + "</li>"; }).join("") + "</ul>" : "") +
      (notes.length ? '<div class="g5g-read-notes">' + notes.map(function (n) { return "<p>" + esc(n) + "</p>"; }).join("") + "</div>" : "") +
      "</details>";
  }

  function plainText(s) { return String(s == null ? "" : s).replace(/<[^>]+>/g, "").replace(/&amp;/g, "&").replace(/&lt;/g, "<").replace(/&gt;/g, ">"); }

  // Text alternative of the graph for screen readers (read when the graph gets focus)
  function graphSummary(ctx) {
    var kind = ctx.kind, st = ctx.style;
    var shown = ctx.datasets.filter(function (d) { return !st.series[d.key] || st.series[d.key].visible; });
    var n = shown.length;
    var parts = [graphTitle(ctx) + ". " + KIND_INFO[kind].label + ", " + n + (n === 1 ? " batch" : " batches") + "."];
    shown.forEach(function (d) {
      var name = plainText(seriesName(ctx, d));
      if (kind === "flow") {
        var f = ((ctx.extra && ctx.extra.flow) || []).filter(function (z) { return z.key === d.key; })[0];
        var specs = (ctx.extra && ctx.extra.flow_specs) || [];
        var vals = specs.filter(function (sp) { return f && f[sp.key]; }).map(function (sp) {
          return sp.title + " " + fmt(f[sp.key].value, 2) + (sp.unit ? " " + sp.unit : "") + " (" + f[sp.key].rating + "; good is at most " + sp.good_limit + (sp.unit ? " " + sp.unit : "") + ")";
        });
        parts.push(name + ": " + (vals.length ? vals.join(", ") : "no flowability data") + ".");
        return;
      }
      if (kind === "dq3grouped") {
        var top = d.classes.slice().sort(function (a, b) { return b.dq3_pct - a.dq3_pct; })[0];
        if (top) parts.push(name + ": largest mass share in class " + top.label + " (" + fmt(top.dq3_pct, 1) + " %).");
        return;
      }
      if (kind === "q3diff") {
        var rf = refInfo(ctx);
        if (!rf) return;
        if (d.key === rf.key) { parts.push(name + " is the reference batch."); return; }
        var rr = refResult(ctx, d.key);
        if (rr && rr.ok && rr.max_abs) parts.push(name + ": largest difference " + sgn(rr.max_abs.dq3, 1) + " percentage points at " + fmt(rr.max_abs.x, 0) + " µm.");
        return;
      }
      var q = d.quantiles.map(function (z) { return z.name + " = " + fmt(z.value, 1) + " µm"; }).join(", ");
      var s = d.summary || {};
      parts.push(name + ": " + q + (fin(s.span_um) ? ", span " + fmt(s.span_um, 1) + " µm" : "") + ".");
      if (kind === "q3") parts.push("Upper boundary x max assumed at " + fmt(d.x_max_um, 0) + " µm.");
    });
    parts.push("All values: use Show data as table below the graph.");
    return parts.join(" ");
  }

  // Readable column names for the table view (CSV export keeps the machine-readable names)
  var TABLE_HEAD = {
    series: "Series", record_type: "Record", value_type: "Value type", label: "Label", x_um: "x [µm]", Q3_pct: "Q₃ [%]",
    class_lower_um: "Class lower [µm]", class_upper_um: "Class upper [µm]", class_width_um: "Class width Δx [µm]",
    class_midpoint_um: "Class midpoint [µm]", retained_mass_g: "Retained mass [g]", dQ3_pct: "ΔQ₃ [%]", q3_pct_per_um: "q₃ [%/µm]",
    interpolation: "Interpolation", fallback_to_linear: "Fallback to linear", bracket_x_lower_um: "Lower grid x [µm]",
    bracket_Q3_lower_pct: "Lower grid Q₃ [%]", bracket_x_upper_um: "Upper grid x [µm]", bracket_Q3_upper_pct: "Upper grid Q₃ [%]",
    batch: "Batch", parameter: "Parameter", value: "Value", unit: "Unit", rating_ph_eur_2_9_36: "Rating (Ph. Eur. 2.9.36)",
    good_or_better_upper_limit: "'Good' upper limit", reference: "Reference", dQ3_pp: "ΔQ₃ [pp]", Q3_batch_pct: "Q₃ batch [%]",
    Q3_reference_pct: "Q₃ reference [%]", basis: "Basis", assumed_xmax: "Assumed x_max segment"
  };
  function tableHtml(ctx) {
    var rows = dataRows(ctx), head = rows[0], body = rows.slice(1), dec = ctx.style.inspector.decimals;
    var cols = head.map(function (_h, j) { return j; }).filter(function (j) { return body.some(function (r) { return r[j] !== "" && r[j] != null; }); });
    var cell = function (v, j) {
      if (typeof v === "number") return '<td class="g5g-num">' + esc(fmt(v, head[j] === "q3_pct_per_um" ? dec + 3 : dec)) + "</td>";
      return "<td>" + esc(v == null ? "" : v) + "</td>";
    };
    return '<div class="g5g-tablewrap"><table class="g5g-table"><caption>Plotted data – ' + esc(graphTitle(ctx)) + " (rounded to " + dec + " decimals; CSV export keeps full precision)</caption>" +
      "<thead><tr>" + cols.map(function (j) { return '<th scope="col">' + esc(TABLE_HEAD[head[j]] || head[j]) + "</th>"; }).join("") + "</tr></thead><tbody>" +
      body.map(function (r) { return "<tr>" + cols.map(function (j) { return cell(r[j], j); }).join("") + "</tr>"; }).join("") + "</tbody></table></div>";
  }
  Graph.prototype.renderTable = function (force) {
    var html = tableHtml(this.ctx());
    if (!force && html === this._tableHtml) return;
    this._tableHtml = html;
    this.tvEl.querySelector(".g5g-tv-body").innerHTML = html;
  };

  // Screen-reader announcement (re-set so the same text is announced again)
  Graph.prototype.announce = function (text) {
    var el = this.liveEl;
    el.textContent = "";
    setTimeout(function () { el.textContent = text; }, 30);
  };

  /* ----- keyboard point navigation (Inspect Data open) ---------------------- */
  var NAV_ROLES = ["measured", "upper", "pan", "bar", "quant", "flow", "diff"];
  Graph.prototype.navTargets = function () {
    var out = [];
    (this.plot.data || []).forEach(function (tr, t) {
      var m = tr.meta || {};
      if (NAV_ROLES.indexOf(m.role) < 0 || tr.visible === false || tr.visible === "legendonly") return;
      var n = m.role === "pan" ? 1 : (Array.isArray(tr.x) ? tr.x.length : 0);
      if (n) out.push({ t: t, n: n });
    });
    return out;
  };
  Graph.prototype.navStep = function (key) {
    var T = this.navTargets();
    if (!T.length) { this.announce("No data points to step through."); return; }
    var nav = this.nav, ti = -1;
    if (nav) for (var i = 0; i < T.length; i++) if (T[i].t === nav.t) ti = i;
    if (ti < 0) { ti = 0; nav = { t: T[0].t, p: 0 }; }
    else if (key === "ArrowRight") nav.p = Math.min(nav.p + 1, T[ti].n - 1);
    else if (key === "ArrowLeft") nav.p = Math.max(nav.p - 1, 0);
    else {
      ti = (ti + (key === "ArrowDown" ? 1 : -1) + T.length) % T.length;
      nav = { t: T[ti].t, p: Math.min(nav.p, T[ti].n - 1) };
    }
    nav.n = T[ti].n;
    this.nav = nav;
    this.showNav();
  };
  Graph.prototype.navPoint = function () {
    var nav = this.nav, tr = nav && this.plot.data[nav.t];
    if (!tr) return null;
    var p = nav.p, pick = function (v) { return Array.isArray(v) ? v[p] : v; };
    return { data: tr, curveNumber: nav.t, pointNumber: p, pointIndex: p, x: tr.x[p], y: tr.y[p], customdata: pick(tr.customdata),
      base: pick(tr.base), text: pick(tr.text), xaxis: { _id: tr.xaxis || "x" }, yaxis: { _id: tr.yaxis || "y" } };
  };
  Graph.prototype.showNav = function () {
    var pt = this.navPoint();
    var rec = pt ? this.recordFromPoint(pt) : null;
    this.navRec = rec;
    if (!rec) { this.announce("This point has no details."); return; }
    var tr = pt.data;
    try { window.Plotly.Fx.hover(this.plot, [{ curveNumber: pt.curveNumber, pointNumber: pt.pointNumber }], (tr.xaxis || "x") + (tr.yaxis || "y")); } catch (_e) { /* hover not available */ }
    var dec = this.style.inspector.decimals;
    var vals = rec.fields.map(function (f) { return f[0] + " " + (fin(f[1]) ? fmt(f[1], f[2] === "%/µm" ? dec + 3 : dec) : f[1]) + (f[2] ? " " + f[2] : ""); }).join(", ");
    this.announce(plainText(rec.series) + ". " + rec.type + ". " + vals + ". Point " + (this.nav.p + 1) + " of " + this.nav.n + ". Enter pins it.");
  };
  Graph.prototype.navPin = function () {
    var self = this;
    if (!this.navRec) return;
    var rec = JSON.parse(JSON.stringify(this.navRec));
    var before = this.state.pins.length;
    this.addPin(rec);
    if (this.state.pins.length > before) this.announce("Pinned as number " + rec.n + ".");
    setTimeout(function () { if (self.nav) self.showNav(); }, 250);
  };

  Graph.prototype.toggleMenu = function (force) {
    if (!this.menuEl) return;
    var show = force !== undefined ? !!force : this.menuEl.classList.contains("hidden");
    this.menuEl.classList.toggle("hidden", !show);
    var b = this.root.querySelector('[data-a="more"]');
    if (b) { b.setAttribute("aria-expanded", show ? "true" : "false"); b.classList.toggle("is-on", show); }
    if (show) { var first = this.menuEl.querySelector("button:not(.hidden)"); if (first) first.focus(); }
  };

  // "Read values" mode on the Q3 graph: a click in the plot area reads Q3 at that size
  Graph.prototype.toggleQueryClick = function (force) {
    if (this.kind !== "q3") return;
    var on = force !== undefined ? !!force : !this.state.queryClick;
    this.state.queryClick = on;
    if (!on) this.hideLiveRead();
    if (on) {
      this.state.inspector = true;
      this.inspEl.classList.remove("hidden");
      toast("Read values: move the mouse over the graph to see Q₃ at that particle size; click to keep the value below the graph. Esc ends the mode.");
    } else if (this.state.queries.length) {
      toast("Read values off. Results stay below the graph – remove them there (×, Clear all) or with Undo.");
    }
    this.updateToolbar();
    this.render();
  };

  /* ----- live read-out while hovering ("Read values" mode) ------------------
   * The value is computed by the Python backend (/api/graph_query, same interpolation as
   * D10/D50/D90 and the click read-outs). Requests are serialized: while one is running only
   * the latest cursor position is remembered, so fast mouse moves never queue up requests. */
  Graph.prototype.hideLiveRead = function () {
    this._liveWant = null;
    if (this.liveLayer) { this.liveLayer.classList.add("hidden"); this.liveLayer.innerHTML = ""; }
  };
  Graph.prototype.onPlotMove = function (ev) {
    if (!this.state.queryClick || this.kind !== "q3") return;
    var fl = this.plot._fullLayout;
    if (!fl || !fl.xaxis || !fl.yaxis) return;
    var rect = this.plot.getBoundingClientRect();
    var px = ev.clientX - rect.left - fl.xaxis._offset, py = ev.clientY - rect.top - fl.yaxis._offset;
    if (px < 0 || px > fl.xaxis._length || py < 0 || py > fl.yaxis._length) { this._liveLast = null; this.hideLiveRead(); return; }
    var x = fl.xaxis.p2d(px);
    if (!fin(x) || (fl.xaxis.type === "log" && !(x > 0))) { this._liveLast = null; this.hideLiveRead(); return; }
    // Near a measured sieve aperture (≤ 6 px) the read-out snaps exactly onto it
    var st = this.style, best = 7;
    this.datasets.forEach(function (d) {
      if (st.series[d.key] && !st.series[d.key].visible) return;
      d.points.forEach(function (p) {
        if (p.kind !== "measured" || (fl.xaxis.type === "log" && !(p.x > 0))) return;
        var dist = Math.abs(fl.xaxis.d2p(p.x) - px);
        if (dist < best) { best = dist; x = p.x; }
      });
    });
    this._liveWant = { x: x, cx: ev.clientX - rect.left, cy: ev.clientY - rect.top };
    this._liveLast = this._liveWant;
    this.requestLiveRead();
  };
  Graph.prototype.requestLiveRead = async function () {
    if (this._liveBusy) return;
    var want = this._liveWant;
    if (!want) return;
    var items = this.queryItems();
    if (!items.length) { this.hideLiveRead(); return; }
    this._liveBusy = true;
    try {
      var data = await postJson("/api/graph_query", { query: { type: "size", value: want.x }, items: items });
      if (this._liveWant && this.state.queryClick && !this._destroyed) this.drawLiveRead(want, data.results);
    } catch (_e) { /* a failed hover read-out is simply not shown */ }
    this._liveBusy = false;
    if (this._liveWant && this._liveWant !== want) this.requestLiveRead();
  };
  Graph.prototype.drawLiveRead = function (want, results) {
    var fl = this.plot._fullLayout, st = this.style, dec = st.inspector.decimals, self = this;
    if (!fl || !fl.xaxis || !fl.yaxis) return;
    var ox = this.plot.offsetLeft, oy = this.plot.offsetTop;
    var left = ox + fl.xaxis._offset, top = oy + fl.yaxis._offset, w = fl.xaxis._length, h = fl.yaxis._length;
    var xPix = left + fl.xaxis.d2p(want.x);
    var html = '<div class="g5g-live-vline" style="left:' + xPix + "px;top:" + top + "px;height:" + h + 'px"></div>';
    var rows = [], modes = {}, allExact = results.length > 0;
    results.forEach(function (r) {
      var d = self.datasets.filter(function (z) { return z.key === r.key; })[0];
      var s = st.series[r.key] || {};
      var color = esc(s.color || "#c0392b");
      var name = esc(plainText(d ? seriesName(self.ctx(), d) : r.key));
      var sw = '<span class="g5g-live-sw" style="background:' + color + '"></span>';
      if (!r.ok) { allExact = false; rows.push(sw + name + ": <i>outside the data range</i>"); return; }
      if (!r.exact_knot) allExact = false;
      modes[r.mode === "log" ? "logarithmic" : "linear"] = true;
      var yPix = top + fl.yaxis.d2p(r.result);
      if (yPix >= top - 1 && yPix <= top + h + 1) {
        html += '<div class="g5g-live-hline" style="left:' + left + "px;width:" + Math.max(0, xPix - left) + "px;top:" + yPix + 'px"></div>' +
          '<div class="g5g-live-dot" style="left:' + xPix + "px;top:" + yPix + "px;background:" + color + '"></div>';
      }
      var note = r.exact_knot ? " <i>(measured)</i>" : (r.segment === "assumed_upper" ? " <i>(towards assumed x<sub>max</sub>)</i>" : (r.segment === "pan" ? " <i>(pan interval)</i>" : ""));
      rows.push(sw + name + ": Q₃ = <b>" + esc(fmt(r.result, dec)) + " %</b>" + note);
    });
    var modeTxt = Object.keys(modes).join(" / ") || "linear";
    html += '<div class="g5g-live-tip"><b>x = ' + esc(fmt(want.x, dec)) + " µm</b><br>" + rows.join("<br>") +
      "<br><i>" + (allExact ? "Measured sieve aperture" : "Interpolated (" + modeTxt + ")") + " · click to keep</i></div>";
    var layer = this.liveLayer;
    layer.innerHTML = html;
    layer.classList.remove("hidden");
    // Tooltip next to the cursor, flipped to the other side near the right / bottom edge
    var tip = layer.querySelector(".g5g-live-tip");
    var tx = ox + want.cx + 16, ty = oy + want.cy + 16;
    if (tx + tip.offsetWidth > this.wrap.clientWidth - 4) tx = ox + want.cx - 16 - tip.offsetWidth;
    if (ty + tip.offsetHeight > this.wrap.clientHeight - 4) ty = oy + want.cy - 16 - tip.offsetHeight;
    tip.style.left = Math.max(2, tx) + "px";
    tip.style.top = Math.max(2, ty) + "px";
  };

  Graph.prototype.scheduleRender = function () {
    var self = this;
    if (this._pending) return;
    this._pending = true;
    window.requestAnimationFrame(function () { self._pending = false; self.render(); });
  };

  /* ----- undo / redo history (appearance settings + zoom/pan view) ------- */
  // A history step holds the appearance, the zoom/pan view and the read-outs / pinned points
  Graph.prototype.snapshot = function () {
    return { style: JSON.stringify(this.style), view: JSON.stringify(currentView(this) || {}),
      marks: JSON.stringify({ q: this.state.queries, p: this.state.pins }) };
  };
  Graph.prototype.commit = function () {
    clearTimeout(this._commitTimer); this._commitTimer = null;
    if (this._applying || this._destroyed || !this.fig) return;
    var s = this.snapshot();
    if (this._last && this._last.style === s.style && this._last.view === s.view && this._last.marks === s.marks) return;
    if (this._last) { this.hist.past.push(this._last); if (this.hist.past.length > HISTORY_MAX) this.hist.past.shift(); }
    this.hist.future = [];
    this._last = s;
    this.updateUndoButtons();
  };
  Graph.prototype.commitSoon = function () {
    var self = this;
    clearTimeout(this._commitTimer);
    this._commitTimer = setTimeout(function () { self.commit(); }, 450);   // coalesces slider drags
  };
  Graph.prototype.flushCommit = function () { if (this._commitTimer) this.commit(); };
  Graph.prototype.updateUndoButtons = function () {
    var u = this.root.querySelector('[data-a="undo"]'), r = this.root.querySelector('[data-a="redo"]');
    if (u) u.disabled = !this.hist.past.length;
    if (r) r.disabled = !this.hist.future.length;
  };
  Graph.prototype.applySnapshot = function (snap) {
    var self = this;
    this._applying = true;
    this._last = snap;
    this.style = sanitizeStyle(this.ctx(), JSON.parse(snap.style));
    storeStyle(this.id, this.style);
    if (snap.marks) {
      var mk = JSON.parse(snap.marks);
      this.state.queries = Array.isArray(mk.q) ? mk.q : [];
      this.state.pins = Array.isArray(mk.p) ? mk.p : [];
    }
    var view = JSON.parse(snap.view || "{}");
    Promise.resolve(this.render()).then(function () {
      var upd = {};
      Object.keys(view).forEach(function (k) { upd[k + ".range"] = view[k]; upd[k + ".autorange"] = false; });
      if (!Object.keys(upd).length) return null;
      self._internal = true;
      return window.Plotly.relayout(self.plot, upd);
    }).then(function () {
      self._internal = false; self._applying = false;
      self.refreshTicks();
      if (Drawer.inst === self) Drawer.render();
      self.updateUndoButtons();
      self.ensureCustomQuantiles();
    }, function () { self._internal = false; self._applying = false; });
  };
  Graph.prototype.undo = function () {
    this.flushCommit();
    if (!this.hist.past.length) { toast("Nothing to undo."); return; }
    this.hist.future.push(this._last || this.snapshot());
    this.applySnapshot(this.hist.past.pop());
  };
  Graph.prototype.redo = function () {
    this.flushCommit();
    if (!this.hist.future.length) { toast("Nothing to redo."); return; }
    this.hist.past.push(this._last || this.snapshot());
    this.applySnapshot(this.hist.future.pop());
  };

  /* ----- keyboard zoom / pan within the limits ----------------------------- */
  Graph.prototype.limitedAxes = function () {
    var fl = this.plot._fullLayout, D = this._defRanges, out = [];
    if (!fl || !D) return out;
    Object.keys(D).forEach(function (k) {
      if (!fl[k] || fl[k].type === "category") return;
      out.push({ key: k, def: D[k], cur: fl[k].range.slice(), log: fl[k].type === "log", floor: true });
    });
    return out;
  };
  Graph.prototype.zoomBy = function (factor) {
    var upd = {};
    this.limitedAxes().forEach(function (a) {
      var c = (a.cur[0] + a.cur[1]) / 2, h = (a.cur[1] - a.cur[0]) / 2 * factor;
      upd[a.key + ".range"] = clampRange([c - h, c + h], a.def, a.log, a.floor);
    });
    if (Object.keys(upd).length) window.Plotly.relayout(this.plot, upd);
  };
  Graph.prototype.panBy = function (letter, frac) {
    var upd = {};
    this.limitedAxes().forEach(function (a) {
      if (a.key.charAt(0) !== letter) return;
      var d = (a.cur[1] - a.cur[0]) * frac;
      upd[a.key + ".range"] = clampRange([a.cur[0] + d, a.cur[1] + d], a.def, a.log, a.floor);
    });
    if (Object.keys(upd).length) window.Plotly.relayout(this.plot, upd);
  };
  Graph.prototype.enforceLimits = function () {
    var upd = null;
    this.limitedAxes().forEach(function (a) {
      var c = clampRange(a.cur, a.def, a.log, a.floor);
      if (Math.abs(c[0] - a.cur[0]) > 1e-9 || Math.abs(c[1] - a.cur[1]) > 1e-9) { upd = upd || {}; upd[a.key + ".range"] = c; }
    });
    return upd;
  };
  Graph.prototype.resetAll = function () {
    this.resetUndoable(null, "Graph reset to defaults.");
  };
  Graph.prototype.toggleHelp = function (force) {
    var show = force !== undefined ? force : this.helpEl.classList.contains("hidden");
    this.helpEl.classList.toggle("hidden", !show);
    this.root.querySelector('[data-a="help"]').classList.toggle("is-on", show);
    if (show) this.helpEl.innerHTML = '<strong>Keyboard shortcuts</strong> (click the graph first; it is then outlined):' +
      '<table class="g5g-keys"><tr><td><kbd>+</kbd></td><td>Zoom in</td><td><kbd>&minus;</kbd></td><td>Zoom out (limited to a sensible range)</td></tr>' +
      '<tr><td><kbd>&larr;</kbd> <kbd>&rarr;</kbd> <kbd>&uarr;</kbd> <kbd>&darr;</kbd></td><td>Pan</td><td><kbd>0</kbd> / <kbd>R</kbd> / <kbd>Home</kbd></td><td>Reset zoom</td></tr>' +
      '<tr><td><kbd>Ctrl</kbd>+<kbd>Z</kbd></td><td>Undo (zoom, pan, style changes)</td><td><kbd>Ctrl</kbd>+<kbd>Y</kbd> / <kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>Z</kbd></td><td>Redo</td></tr>' +
      '<tr><td><kbd>Shift</kbd>+<kbd>R</kbd></td><td>Reset everything to default (undoable)</td><td><kbd>F</kbd></td><td>Full screen on/off</td></tr>' +
      '<tr><td><kbd>E</kbd></td><td>Edit Graph panel</td><td><kbd>Esc</kbd></td><td>Leave full screen / close panel / deactivate graph</td></tr>' +
      '<tr><td>Mouse wheel</td><td>Zoom (only while the graph is active)</td><td>Drag</td><td>Zoom into a rectangle (or pan in Pan mode)</td></tr>' +
      '<tr><td><kbd>Tab</kbd></td><td>Move the keyboard focus onto the graph (activates it)</td><td>With Inspect Data open: <kbd>&larr;</kbd> <kbd>&rarr;</kbd> / <kbd>&uarr;</kbd> <kbd>&darr;</kbd></td><td>Step through points / switch series; <kbd>Enter</kbd> pins the point</td></tr></table>' +
      '<strong>Tips</strong><ul class="g5d-list" style="margin-left:18px">' +
      "<li>Click the title, an axis title or a legend name directly in the graph to rename it (where the text is shown).</li>" +
      "<li>Click a legend symbol to hide/show a series; double-click to show only that series.</li>" +
      "<li>Click any point or bar to pin its exact values below the graph.</li>" +
      (this.kind === "q3" ? "<li><b>Read values</b>: click into the graph to read Q₃ at that particle size (Esc ends the mode).</li>" : "") +
      "</ul>" +
      '<span class="g5g-hint">On a Mac use &#8984; instead of Ctrl.</span>';
  };

  Graph.prototype.styleChanged = function (opts) {
    this.commitSoon();
    storeStyle(this.id, this.style);
    if (opts && opts.drawer) Drawer.needsRefresh = true;
    this.scheduleRender();
  };

  Graph.prototype.onResize = function () {
    if (!this.plot || !this.plot.isConnected) return;
    var ap = this.style.appearance;
    if (ap.aspect > 0 || this.state.max) { this.scheduleRender(); return; }
    try { window.Plotly.Plots.resize(this.plot); } catch (_e) { /* plot not ready */ }
  };

  Graph.prototype.bindPlotEvents = function () {
    var self = this, gd = this.plot;
    this._bound = true;
    gd.on("plotly_click", function (ev) { self.onPointClick(ev); });
    gd.on("plotly_legendclick", function (ev) { return self.onLegendClick(ev, false); });
    gd.on("plotly_legenddoubleclick", function (ev) { return self.onLegendClick(ev, true); });
    gd.on("plotly_relayout", function (ev) { self.onRelayout(ev); });
    gd.on("plotly_restyle", function (ev) { self.onRestyle(ev); });
    gd.addEventListener("click", function (ev) { self.onCanvasClick(ev); });
    gd.addEventListener("mousemove", function (ev) { self.onPlotMove(ev); });
    gd.addEventListener("mouseleave", function (ev) {
      // Plotly re-renders can fire a spurious mouseleave while the pointer is still over the plot
      var r = gd.getBoundingClientRect();
      if (ev.clientX > r.left && ev.clientX < r.right && ev.clientY > r.top && ev.clientY < r.bottom) return;
      self._liveLast = null; self.hideLiveRead();
    });
  };

  // Legend entry renamed by clicking its text in the graph
  Graph.prototype.onRestyle = function (ev) {
    if (this._internal || !Array.isArray(ev) || !ev[0] || !("name" in ev[0])) return;
    var names = [].concat(ev[0].name), idx = [].concat(ev[1] || []), st = this.style, self = this;
    idx.forEach(function (ti, j) {
      var tr = self.plot.data[ti], meta = (tr && tr.meta) || {};
      if (!meta.key || !st.series[meta.key] || ["measured", "bar", "flow", "quant", "diff"].indexOf(meta.role) < 0) return;
      var nm = String(names[j % names.length] == null ? "" : names[j % names.length]).trim();
      st.series[meta.key].name = nm ? nm : null;
    });
    this.styleChanged({ drawer: true });
  };

  Graph.prototype.seriesKeys = function () { return this.datasets.map(function (d) { return d.key; }); };

  Graph.prototype.onLegendClick = function (ev, dbl) {
    var tr = ev && ev.data ? ev.data[ev.curveNumber] : null;
    var meta = (tr && tr.meta) || {};
    var st = this.style;
    if (!meta.key || !st.series[meta.key]) return false;
    if (dbl) {
      var keys = this.seriesKeys();
      var others = keys.filter(function (k) { return k !== meta.key; });
      var isolated = st.series[meta.key].visible && others.every(function (k) { return !st.series[k].visible; });
      keys.forEach(function (k) { st.series[k].visible = isolated ? true : k === meta.key; });
    } else if (meta.role === "upper" && !isMulti(this.ctx())) {
      st.series[meta.key].showExt = st.series[meta.key].showExt === false;
    } else {
      st.series[meta.key].visible = !st.series[meta.key].visible;
    }
    this.styleChanged({ drawer: true });
    return false;
  };

  function xFromAnnotation(ctx, v) { return ctx.style.axes.x.type === "log" && KIND_INFO[ctx.kind].x === "size" ? Math.pow(10, v) : v; }

  Graph.prototype.onRelayout = function (ev) {
    if (this._internal || !ev) return;
    var self = this, st = this.style, changed = false;
    var F = this.fig;
    // Title / axis titles edited by clicking them in the graph
    var textKeys = { "title.text": "title", "title.subtitle.text": "subtitle", "xaxis.title.text": "xLabel", "yaxis.title.text": "yLabel" };
    var textEdited = false;
    Object.keys(textKeys).forEach(function (k) {
      if (k in ev) { st.text[textKeys[k]] = String(ev[k] == null ? "" : ev[k]); textEdited = true; }
    });
    if (textEdited) { this.styleChanged({ drawer: true }); return; }
    Object.keys(ev).forEach(function (k) {
      var m = /^annotations\[(\d+)\]\.(x|y|ax|ay)$/.exec(k);
      if (m && F) {
        var info = F.annIndex[+m[1]];
        if (!info) return;
        if (info.type === "user") {
          var a = st.annotations.filter(function (z) { return z.id === info.id; })[0];
          if (!a) return;
          if (m[2] === "x") a.x = xFromAnnotation(self.ctx(), ev[k]);
          else a[m[2]] = ev[k];
          changed = true;
        } else if (info.type === "q") {
          var cur = self.plot.layout.annotations[+m[1]];
          if (cur) { st.quantiles.labelOffsets[info.name] = { x: xFromAnnotation(self.ctx(), cur.x), y: cur.y }; changed = true; }
        }
        return;
      }
      var s = /^shapes\[(\d+)\]\.(x0|x1|y0|y1|xanchor|yanchor)$/.exec(k);
      if (s && F) {
        var sinfo = F.shapeIndex[+s[1]];
        if (!sinfo || sinfo.type !== "user") return;
        var an = st.annotations.filter(function (z) { return z.id === sinfo.id; })[0];
        var sh = self.plot.layout.shapes[+s[1]];
        if (!an || !sh) return;
        if (an.type === "point") { an.x = +sh.xanchor; an.y = +sh.yanchor; }
        else if (an.type === "vline") { an.x = +sh.x0; }
        else if (an.type === "hline") { an.y = +sh.y0; }
        else if (an.type === "xrange") { an.x = +sh.x0; an.x2 = +sh.x1; }
        else if (an.type === "region") { an.x = +sh.x0; an.x2 = +sh.x1; an.y = +sh.y0; an.y2 = +sh.y1; }
        changed = true;
      }
    });
    if (changed) { storeStyle(this.id, st); Drawer.needsRefresh = Drawer.inst === this; if (Drawer.inst === this) { Drawer.needsRefresh = false; Drawer.render(); } }
    var rangeEvent = Object.keys(ev).some(function (k) { return /^[xy]axis\d*\.(range|autorange)/.test(k); });
    if (rangeEvent) this.hideLiveRead();
    if (!rangeEvent || this._applying) return;
    var xEvent = ("xaxis.range[0]" in ev) || ("xaxis.range" in ev) || ("xaxis.autorange" in ev);
    var after = function () {
      self.commitSoon();   // a burst of wheel/keyboard zoom steps becomes one undo step
      // Zoom synchronisation of the particle-size axis between related graphs
      if (xEvent && !syncing && PREFS.sync && self.syncGroup && F && F.sizeAxes && F.sizeAxes.length) self.broadcastZoom();
    };
    var lim = this.enforceLimits();
    var fix = this.panSpanFix();
    if (fix) { lim = lim || {}; Object.keys(fix).forEach(function (k) { lim[k] = fix[k]; }); }
    var tk = this.tickUpdate(lim);
    if (tk) { lim = lim || {}; Object.keys(tk).forEach(function (k) { lim[k] = tk[k]; }); }
    var done = function () { self.rememberRanges(); after(); };
    if (lim) {
      this._internal = true;
      window.Plotly.relayout(this.plot, lim).then(function () { self._internal = false; done(); }, function () { self._internal = false; });
    } else done();
  };

  // Ranges after the last completed zoom/pan step (used to keep the zoom level when panning
  // against a limit: Plotly stops the edge at minallowed/maxallowed but would otherwise keep
  // moving the opposite edge and squeeze the view).
  // Tick values/labels for the visible range of the log particle-size axes (`pending` holds
  // range corrections that are about to be applied in the same relayout call).
  function sameNums(a, b) {
    if (!Array.isArray(a) || !Array.isArray(b) || a.length !== b.length) return false;
    for (var i = 0; i < a.length; i++) if (Math.abs(+a[i] - +b[i]) > 1e-9 * Math.max(1, Math.abs(+b[i]))) return false;
    return true;
  }
  Graph.prototype.tickUpdate = function (pending) {
    var fl = this.plot._fullLayout, F = this.fig, upd = null;
    if (!fl || !F || !F.logTickAxes || !F.logTickAxes.length) return null;
    F.logTickAxes.forEach(function (k) {
      if (!fl[k]) return;
      var r = (pending && pending[k + ".range"]) || fl[k].range;
      var t = logSizeTicks(r);
      if (!t || !t.vals.length) return;
      // Only relayout when the ticks really change: Plotly.js v4 reports a tick-only relayout
      // as a new relayout event, so an unconditional update would loop forever.
      var curV = fl[k].tickvals, curM = fl[k].minor && fl[k].minor.tickvals;
      if (fl[k].tickmode === "array" && sameNums(curV, t.vals) && sameNums(curM, t.minor)) return;
      upd = upd || {};
      upd[k + ".tickmode"] = "array"; upd[k + ".tickvals"] = t.vals; upd[k + ".ticktext"] = t.text;
      upd[k + ".minor.tickmode"] = "array"; upd[k + ".minor.tickvals"] = t.minor;
    });
    return upd;
  };
  Graph.prototype.refreshTicks = function () {
    var self = this, upd = this.tickUpdate(null);
    if (!upd) return Promise.resolve();
    this._internal = true;
    return window.Plotly.relayout(this.plot, upd).then(function () { self._internal = false; }, function () { self._internal = false; });
  };
  Graph.prototype.rememberRanges = function () {
    var prev = this._prevRanges = {};
    this.limitedAxes().forEach(function (a) { prev[a.key] = a.cur; });
  };
  Graph.prototype.panSpanFix = function () {
    if (this.state.dragmode !== "pan" || this.state.queryClick || !this._prevRanges) return null;
    var prev = this._prevRanges, upd = null;
    this.limitedAxes().forEach(function (a) {
      var p = prev[a.key];
      if (!p || !(a.def[1] > a.def[0])) return;
      var ps = p[1] - p[0], cs = a.cur[1] - a.cur[0];
      if (!(cs < ps * (1 - 1e-6))) return;            // span unchanged: an ordinary pan
      var bd = axisBounds(a.def, a.log, a.floor), eps = (bd[1] - bd[0]) * 1e-6;
      if (a.cur[0] <= bd[0] + eps) { upd = upd || {}; upd[a.key + ".range"] = [bd[0], Math.min(bd[0] + ps, bd[1])]; }
      else if (a.cur[1] >= bd[1] - eps) { upd = upd || {}; upd[a.key + ".range"] = [Math.max(bd[1] - ps, bd[0]), bd[1]]; }
    });
    return upd;
  };

  Graph.prototype.currentSizeRange = function () {
    var fl = this.plot._fullLayout;
    if (!fl || !fl.xaxis) return null;
    var r = fl.xaxis.range.slice();
    return fl.xaxis.type === "log" ? [Math.pow(10, r[0]), Math.pow(10, r[1])] : r;
  };

  Graph.prototype.broadcastZoom = function () {
    var self = this, r = this.currentSizeRange();
    if (!r) return;
    syncing = true;
    var jobs = [];
    registry.forEach(function (g) {
      if (g === self || g.syncGroup !== self.syncGroup || !g.fig || !g.fig.sizeAxes.length || !g.plot.isConnected) return;
      var fl = g.plot._fullLayout;
      if (!fl || !fl.xaxis) return;
      var lo = r[0], hi = r[1];
      if (fl.xaxis.type === "log") { if (!(lo > 0)) lo = Math.max(hi / 1e4, 1e-3); jobs.push(window.Plotly.relayout(g.plot, { "xaxis.range": [log10(lo), log10(hi)] })); }
      else jobs.push(window.Plotly.relayout(g.plot, { "xaxis.range": [lo, hi] }));
    });
    Promise.all(jobs).then(function () { syncing = false; }, function () { syncing = false; });
  };

  Graph.prototype.resetZoom = function () {
    var self = this;
    if (!this.fig) return;
    this.state.uirev += 1;
    Promise.resolve(this.render()).then(function () {
      self.commit();
      if (PREFS.sync && self.syncGroup) self.broadcastZoom();
    });
  };

  Graph.prototype.autoscale = function () {
    var upd = {}, L = this.fig ? this.fig.layout : {};
    Object.keys(L).forEach(function (k) { if (/^[xy]axis\d*$/.test(k)) upd[k + ".autorange"] = L[k].autorange === "reversed" ? "reversed" : true; });
    window.Plotly.relayout(this.plot, upd);
  };

  /* ----- point inspection ------------------------------------------------ */
  Graph.prototype.recordFromPoint = function (pt) {
    var meta = (pt.data && pt.data.meta) || {};
    var d = this.datasets.filter(function (z) { return z.key === meta.key; })[0];
    var ctx = this.ctx();
    var i = pt.pointNumber != null ? pt.pointNumber : pt.pointIndex;
    var rec = { series: d ? seriesName(ctx, d) : (pt.text || ""), key: meta.key || "", xaxis: pt.xaxis ? pt.xaxis._id : "x", yaxis: pt.yaxis ? pt.yaxis._id : "y", px: pt.x, py: pt.y };
    if (meta.role === "measured" && d) {
      var p = d.points[meta.idx[i]];
      rec.type = "Measured (experimental sieve aperture)"; rec.code = "measured";
      rec.fields = [["Point", p.label, ""], ["Particle size x", p.x, "µm"], ["Cumulative undersize Q₃", p.q3, "%"]];
    } else if (meta.role === "upper" && d) {
      var u = d.points.filter(function (z) { return z.kind === "upper"; })[0];
      rec.type = "Assumed boundary x_max (not measured)"; rec.code = "assumed";
      rec.fields = [["Assumed upper boundary x_max", u.x, "µm"], ["Q₃ (closure)", u.q3, "%"]];
    } else if (meta.role === "pan" && d) {
      rec.type = "Definition (collecting pan)"; rec.code = "definition";
      rec.fields = [["Pan boundary x", 0, "µm"], ["Q₃", 0, "%"]];
    } else if (meta.role === "bar" && d) {
      var c = d.classes[i];
      rec.type = "Calculated class value (from measured masses)"; rec.code = "calculated";
      rec.fields = [["Size class", c.label, ""], ["Lower boundary", c.lower, "µm"], ["Upper boundary" + (c.upper_is_xmax ? " (assumed x_max)" : ""), c.upper, "µm"],
        ["Class width Δx", c.width, "µm"], ["Class midpoint", c.midpoint, "µm"], ["Retained mass", c.retained_g, "g"],
        ["Mass fraction ΔQ₃", c.dq3_pct, "%"], ["Density q₃", c.q3_density, "%/µm"]];
    } else if (meta.role === "quant" && d) {
      var q = (this.fig.qlists[pt.curveNumber] || [])[i];
      if (!q) return null;
      rec.type = "Interpolated quantile (" + (q.mode === "log" ? "logarithmic" : "linear") + (q.fallback ? ", fallback to linear" : "") + ")"; rec.code = "interpolated";
      var b = q.bracket || {};
      rec.fields = [["Quantile", q.name, ""], [q.name, q.value, "µm"], ["at Q₃", q.q, "%"], ["Method", methodText(q.mode, q.fallback), ""],
        ["Lower grid point x", b.x_l, "µm"], ["Lower grid point Q₃", b.q_l, "%"], ["Upper grid point x", b.x_u, "µm"], ["Upper grid point Q₃", b.q_u, "%"]];
      if (fin(q.delta)) {
        rec.fields.push(["Reference batch", plainText(q.refName), ""], [q.name + " of the reference", q.refValue, "µm"], ["Δ" + q.name + " (batch − reference)", q.delta, "µm"]);
        if (fin(q.deltaRel)) rec.fields.push(["Δ" + q.name + " relative to the reference", q.deltaRel, "%"]);
      }
      rec.px = q.value;
    } else if (meta.role === "diff" && d) {
      var dr = refResult(ctx, d.key), dp = dr && dr.diff ? dr.diff[meta.idx[i]] : null, rds = refDataset(ctx);
      if (!dp) return null;
      rec.type = "Difference to reference (" + (BASIS_TEXT[dp.basis] || dp.basis) + ")";
      rec.code = dp.assumed ? "assumed" : (dp.basis === "both" ? "measured" : "interpolated");
      rec.fields = [["Reference batch", rds ? plainText(seriesName(ctx, rds)) : "", ""], ["Particle size x", dp.x, "µm"], ["ΔQ₃ (batch − reference)", dp.dq3, "pp"],
        ["Q₃ batch", dp.q3, "%"], ["Q₃ reference", dp.q3_ref, "%"]];
      if (dp.fallback) rec.fields.push(["Note", "log → linear fallback in the pan interval", ""]);
    } else if (meta.role === "flow") {
      var cd = pt.customdata || [];
      rec.type = "Calculated flowability value"; rec.code = "calculated";
      rec.fields = [["Parameter", cd[3], ""], [cd[3], cd[0], cd[4]], ["Rating (Ph. Eur. 2.9.36)", cd[1], ""], ["Good-or-better upper limit", cd[2], cd[4]]];
      rec.px = pt.base != null ? pt.x + pt.base : pt.x;
      if (pt.data && pt.data.base) rec.px = pt.data.base[0] + pt.data.x[0];
    } else {
      return null;
    }
    return rec;
  };

  Graph.prototype.onPointClick = function (ev) {
    if (this.state.queryClick || !ev || !ev.points || !ev.points.length) return;
    var rec = this.recordFromPoint(ev.points[0]);
    if (!rec) return;
    this.addPin(rec);
  };

  Graph.prototype.addPin = function (rec) {
    var dup = this.state.pins.some(function (p) { return p.series === rec.series && p.type === rec.type && JSON.stringify(p.fields) === JSON.stringify(rec.fields); });
    if (dup) { toast("This point is already pinned."); return; }
    rec.n = ++this.state.pinSeq;
    rec.id = uid();
    this.state.pins.push(rec);
    this.state.inspector = true;
    this.inspEl.classList.remove("hidden");
    this.updateToolbar();
    this.render();
    this.commit();
  };

  // Click on empty plot area in query mode: the cursor x is the *input*; Q3 is computed from the data.
  Graph.prototype.onCanvasClick = function (ev) {
    if (!this.state.queryClick || this.kind !== "q3") return;
    var fl = this.plot._fullLayout;
    if (!fl || !fl.xaxis || !fl.yaxis) return;
    var rect = this.plot.getBoundingClientRect();
    var px = ev.clientX - rect.left - fl.xaxis._offset, py = ev.clientY - rect.top - fl.yaxis._offset;
    if (px < 0 || px > fl.xaxis._length || py < 0 || py > fl.yaxis._length) return;
    var x = fl.xaxis.p2d(px);
    if (fl.xaxis.type === "log" && typeof x === "number" && x < 1e-300) return;
    if (!fin(x)) return;
    this.runQuery("size", x, "cursor");
  };

  Graph.prototype.queryItems = function () {
    var st = this.style;
    return this.datasets.filter(function (d) { return st.series[d.key] && st.series[d.key].visible; })
      .map(function (d) { return { key: d.key, x: d.grid.x, q3: d.grid.q3, mode: d.interpolation_mode }; });
  };

  Graph.prototype.runQuery = async function (type, value, origin) {
    var self = this;
    if (value === undefined) {
      var inp = this.inspEl.querySelector('input[data-q="' + type + '"]');
      value = inp ? num(inp.value, NaN) : NaN;
    }
    if (!fin(value)) { toast("Enter a numeric value first.", true); return; }
    var items = this.queryItems();
    if (!items.length) { toast("No visible dataset to query.", true); return; }
    try {
      var data = await postJson("/api/graph_query", { query: { type: type, value: value }, items: items });
      var results = data.results.map(function (r) {
        var d = self.datasets.filter(function (z) { return z.key === r.key; })[0];
        r.name = d ? seriesName(self.ctx(), d) : r.key;
        return r;
      });
      this.state.queries.push({ id: uid(), type: type, value: value, origin: origin || "typed", results: results });
      this.commit();
      this.announce(results.map(function (r) {
        if (!r.ok) return r.name + ": " + r.error;
        return r.name + ": " + (type === "size" ? "Q₃ = " + fmt(r.result, 2) + " % at x = " + fmt(value, 2) + " µm" : "x = " + fmt(r.result, 2) + " µm at Q₃ = " + fmt(value, 2) + " %");
      }).join(". "));
      this.state.inspector = true;
      this.inspEl.classList.remove("hidden");
      this.updateToolbar();
      var rp = this.render();
      // Keep the live read-out visible after a click (the re-render briefly resets the axes)
      if (origin === "cursor" && this._liveLast) {
        Promise.resolve(rp).then(function () {
          setTimeout(function () { if (self._liveLast && self.state.queryClick) { self._liveWant = self._liveLast; self.requestLiveRead(); } }, 60);
        });
      }
    } catch (err) {
      toast(err.message || "Query failed.", true);
    }
  };

  Graph.prototype.ensureCustomQuantiles = async function () {
    var self = this, Q = this.style.quantiles;
    if (!KIND_INFO[this.kind].quantiles || !(Q.custom || []).length) return;
    var missing = false;
    for (var qi = 0; qi < Q.custom.length; qi++) {
      var qv = Q.custom[qi];
      var need = this.datasets.filter(function (d) { return !self.qcache.has(d.signature + "|" + qv); });
      if (!need.length) continue;
      missing = true;
      try {
        var data = await postJson("/api/graph_query", { query: { type: "percent", value: qv }, items: need.map(function (d) { return { key: d.key, x: d.grid.x, q3: d.grid.q3, mode: d.interpolation_mode }; }) });
        data.results.forEach(function (r) {
          var d = need.filter(function (z) { return z.key === r.key; })[0];
          if (d) self.qcache.set(d.signature + "|" + qv, r);
          if (!r.ok) toast((d ? d.name + ": " : "") + "D" + fmtQ(qv) + " – " + r.error, true);
        });
      } catch (err) { toast("Custom percentile D" + fmtQ(qv) + ": " + err.message, true); }
    }
    if (missing && !this._destroyed) this.render();
  };

  /* ----- inspector panel -------------------------------------------------- */
  Graph.prototype.renderInspector = function () {
    var st = this.style, dec = st.inspector.decimals, self = this;
    var h = '<div class="g5g-insp-head"><strong>Data Inspector</strong>' +
      '<label class="g5g-inl">Decimals <select data-i="decimals">' + [0, 1, 2, 3, 4, 5, 6, 8].map(function (n) { return '<option value="' + n + '"' + (n === dec ? " selected" : "") + ">" + n + "</option>"; }).join("") + "</select></label>" +
      '<label class="g5g-inl"><input type="checkbox" data-i="pinHighlight"' + (st.inspector.pinHighlight ? " checked" : "") + "> Highlight pinned points</label>" +
      '<span class="g5g-hint">Click any marker, bar or quantile marker to pin its original values – or focus the graph and use the arrow keys, Enter pins. Values are rounded for display only; CSV export keeps full precision.</span></div>';
    if (this.kind === "q3") {
      var modes = Array.from(new Set(this.datasets.map(function (d) { return d.interpolation_mode; })));
      h += '<div class="g5g-query"><div class="g5g-query-row"><strong>Q₃ data query</strong> <span class="g5g-hint">interpolation: ' + esc(modes.map(function (m) { return m === "log" ? "logarithmic" : "linear"; }).join(", ")) + " (same method as D10/D50/D90, no extrapolation)</span></div>" +
        '<div class="g5g-query-row">' +
        '<label class="g5g-inl">x = <input type="text" inputmode="decimal" data-q="size" placeholder="e.g. 500"> µm</label><button type="button" class="g5g-btn" data-qa="size">→ Q₃</button>' +
        '<label class="g5g-inl">Q₃ = <input type="text" inputmode="decimal" data-q="percent" placeholder="e.g. 25"> %</label><button type="button" class="g5g-btn" data-qa="percent">→ x</button>' +
        '<button type="button" class="g5g-btn' + (this.state.queryClick ? " is-on" : "") + '" data-qa="click" aria-pressed="' + (this.state.queryClick ? "true" : "false") + '">&#128205; Read values by clicking the graph</button>' +
        '<label class="g5g-inl"><input type="checkbox" data-i="guides"' + (st.inspector.guides ? " checked" : "") + "> Show read-outs in the graph</label>" +
        '<button type="button" class="g5g-btn" data-qa="undo-query"' + (this.state.queries.length ? "" : " disabled") + '>&#8630; Remove last read-out</button>' +
        '<button type="button" class="g5g-btn" data-qa="clear-queries"' + (this.state.queries.length ? "" : " disabled") + ">Clear all read-outs</button></div>" +
        (this.state.queries.length ? '<p class="g5g-hint">Remove single read-outs with &times;. Every read-out and removal can also be undone with Undo / Ctrl+Z.</p>' : "");
      if (this.state.queries.length) {
        h += '<div class="g5g-tablewrap"><table class="g5g-table"><thead><tr><th>Batch</th><th>Query (input)</th><th>Result</th><th>Interpolation</th><th>Experimental grid points used</th><th>Notes</th><th></th></tr></thead><tbody>';
        this.state.queries.slice().reverse().forEach(function (q) {
          q.results.forEach(function (r, ri) {
            var inTxt = q.type === "size" ? "x = " + fmt(q.value, dec) + " µm" + (q.origin === "cursor" ? " (cursor input)" : "") : "Q₃ = " + fmt(q.value, dec) + " %";
            if (!r.ok) { h += "<tr><td>" + esc(r.name) + "</td><td>" + esc(inTxt) + '</td><td colspan="4" class="g5g-err">' + esc(r.error) + '</td><td><button type="button" class="g5g-mini" data-rmq="' + q.id + ":" + ri + '" title="Remove" aria-label="Remove this row">&times;</button></td></tr>'; return; }
            var res = q.type === "size" ? "Q₃ = " + fmt(r.result, dec) + " %" : "x = " + fmt(r.result, dec) + " µm";
            var b = r.bracket;
            var notes = [];
            if (r.exact_knot) notes.push("exact grid point");
            if (r.segment === "assumed_upper") notes.push("between coarsest sieve and assumed x_max (not measured)");
            if (r.segment === "pan") notes.push("pan interval (lower boundary 0 µm)");
            if (r.fallback) notes.push("log → linear fallback");
            h += "<tr><td>" + esc(r.name) + "</td><td>" + esc(inTxt) + "</td><td><strong>" + esc(res) + "</strong></td><td>" + esc(r.mode === "log" ? "logarithmic" : "linear") + "</td>" +
              "<td>(" + fmt(b.x_l, dec) + " µm, " + fmt(b.q_l, dec) + " %) – (" + fmt(b.x_u, dec) + " µm, " + fmt(b.q_u, dec) + " %)</td><td>" + esc(notes.join("; ") || "interpolated") + "</td>" +
              '<td><button type="button" class="g5g-mini" data-pinq="' + q.id + ":" + ri + '">Pin</button> <button type="button" class="g5g-mini" data-rmq="' + q.id + ":" + ri + '" title="Remove this read-out" aria-label="Remove read-out ' + esc(r.name) + " " + esc(inTxt) + '">&times;</button></td></tr>';
          });
        });
        h += "</tbody></table></div>";
      }
      h += "</div>";
    }
    var pins = this.state.pins;
    h += '<div class="g5g-pins"><div class="g5g-query-row"><strong>Pinned points (' + pins.length + ")</strong>" +
      '<button type="button" class="g5g-btn" data-pa="copy">Copy</button><button type="button" class="g5g-btn" data-pa="csv">Export CSV</button>' +
      '<button type="button" class="g5g-btn" data-pa="annotate">Highlight as annotation</button>' +
      '<button type="button" class="g5g-btn" data-pa="remove">Remove selected</button><button type="button" class="g5g-btn" data-pa="clear">Clear all</button>' +
      '<span class="g5g-hint">Actions apply to the ticked rows, or to all rows if none is ticked.</span></div>';
    if (pins.length) {
      h += '<div class="g5g-tablewrap"><table class="g5g-table"><thead><tr><th></th><th>#</th><th>Series</th><th>Value type</th><th>Values</th><th></th></tr></thead><tbody>';
      pins.forEach(function (p) {
        var vals = p.fields.map(function (f) { return esc(f[0]) + " = <strong>" + esc(fin(f[1]) ? fmt(f[1], f[2] === "%/µm" ? dec + 3 : dec) : f[1]) + "</strong>" + (f[2] ? " " + esc(f[2]) : ""); }).join("<br>");
        h += '<tr><td><input type="checkbox" data-sel="' + p.id + '"' + (p.sel ? " checked" : "") + "></td><td>" + p.n + "</td><td>" + esc(p.series) + '</td><td><span class="g5g-type g5g-type-' + p.code + '">' + esc(p.type) + "</span></td><td>" + vals + '</td><td><button type="button" class="g5g-mini" data-rm="' + p.id + '" title="Remove" aria-label="Remove pinned point ' + p.n + '">&times;</button></td></tr>';
      });
      h += "</tbody></table></div>";
    } else {
      h += '<p class="g5g-hint">No points pinned yet.</p>';
    }
    h += "</div>";
    this.inspEl.innerHTML = h;
    void self;
  };

  Graph.prototype.selectedPins = function () {
    var sel = this.state.pins.filter(function (p) { return p.sel; });
    return sel.length ? sel : this.state.pins.slice();
  };

  Graph.prototype.pinsTable = function (pins, full) {
    var dec = this.style.inspector.decimals;
    var rows = [["#", "Graph", "Series", "Value type", "Quantity", "Value", "Unit"]];
    var gid = this.id;
    pins.forEach(function (p) {
      p.fields.forEach(function (f) {
        var v = f[1];
        rows.push([p.n, gid, p.series, p.type, f[0], fin(v) ? (full ? v : fmt(v, f[2] === "%/µm" ? dec + 3 : dec)) : v, f[2]]);
      });
    });
    return rows;
  };

  Graph.prototype.inspectorChange = function (e) {
    var t = e.target, st = this.style;
    if (t.matches("[data-sel]")) {
      var p = this.state.pins.filter(function (z) { return z.id === t.getAttribute("data-sel"); })[0];
      if (p) p.sel = t.checked;
      return;
    }
    var k = t.getAttribute("data-i");
    if (!k) return;
    if (k === "decimals") st.inspector.decimals = clamp(Math.round(num(t.value, 2)), 0, 8);
    else st.inspector[k] = t.checked;
    this.styleChanged({ drawer: true });
  };

  Graph.prototype.inspectorClick = async function (e) {
    var self = this, t = e.target.closest("button");
    if (!t) return;
    if (t.hasAttribute("data-qa")) {
      var qa = t.getAttribute("data-qa");
      if (qa === "size" || qa === "percent") this.runQuery(qa);
      else if (qa === "click") this.toggleQueryClick();
      else if (qa === "clear-queries") {
        if (!this.state.queries.length) return;
        this.flushCommit();
        this.state.queries = []; this.render(); this.commit();
        toast("All read-outs removed.", false, { label: "Undo", fn: function () { self.undo(); } });
      } else if (qa === "undo-query") {
        if (!this.state.queries.length) return;
        this.flushCommit();
        this.state.queries.pop(); this.render(); this.commit();
        this.announce("Last read-out removed.");
      }
      return;
    }
    if (t.hasAttribute("data-pinq")) {
      var parts = t.getAttribute("data-pinq").split(":");
      var q = this.state.queries.filter(function (z) { return z.id === parts[0]; })[0];
      var r = q && q.results[+parts[1]];
      if (!r || !r.ok) return;
      var b = r.bracket;
      this.addPin({ series: r.name, key: r.key, xaxis: "x", yaxis: "y", px: r.x, py: r.q3, code: "interpolated",
        type: "Interpolated query (" + (r.mode === "log" ? "logarithmic" : "linear") + (r.fallback ? ", fallback to linear" : "") + ")" + (q.origin === "cursor" ? ", cursor-selected x" : ""),
        fields: [["Input", r.type === "size" ? "x = " + r.input + " µm" : "Q₃ = " + r.input + " %", ""], ["Particle size x", r.x, "µm"], ["Cumulative undersize Q₃", r.q3, "%"],
          ["Lower grid point x", b.x_l, "µm"], ["Lower grid point Q₃", b.q_l, "%"], ["Upper grid point x", b.x_u, "µm"], ["Upper grid point Q₃", b.q_u, "%"]] });
      return;
    }
    if (t.hasAttribute("data-rmq")) {
      var rq = t.getAttribute("data-rmq").split(":");
      var qq = this.state.queries.filter(function (z) { return z.id === rq[0]; })[0];
      if (!qq) return;
      this.flushCommit();
      qq.results.splice(+rq[1], 1);
      if (!qq.results.length) this.state.queries = this.state.queries.filter(function (z) { return z !== qq; });
      this.render(); this.commit();
      this.announce("Read-out removed.");
      return;
    }
    if (t.hasAttribute("data-rm")) {
      var id = t.getAttribute("data-rm");
      this.flushCommit();
      this.state.pins = this.state.pins.filter(function (p) { return p.id !== id; });
      this.render(); this.commit();
      return;
    }
    var pa = t.getAttribute("data-pa");
    if (!pa) return;
    var pins = this.selectedPins();
    if (pa === "clear") {
      if (!this.state.pins.length) return;
      this.flushCommit();
      this.state.pins = []; this.render(); this.commit();
      toast("All pinned points removed.", false, { label: "Undo", fn: function () { self.undo(); } });
      return;
    }
    if (!pins.length) { toast("No pinned points."); return; }
    if (pa === "copy") {
      var tsv = this.pinsTable(pins, false).map(function (r) { return r.join("\t"); }).join("\n");
      toast((await copyText(tsv)) ? "Copied " + pins.length + " point(s) to the clipboard." : "Clipboard not available.", false);
    } else if (pa === "csv") {
      downloadBlob(new Blob(["﻿" + toCsv(this.pinsTable(pins, true))], { type: "text/csv;charset=utf-8" }), safeName(this.id) + "_pinned_points.csv");
    } else if (pa === "remove") {
      var ids = pins.map(function (p) { return p.id; });
      this.flushCommit();
      this.state.pins = this.state.pins.filter(function (p) { return ids.indexOf(p.id) < 0; });
      this.render(); this.commit();
    } else if (pa === "annotate") {
      var added = 0;
      pins.forEach(function (p) {
        if (!fin(p.px) || !fin(p.py) || p.xaxis !== "x" || p.yaxis !== "y" || KIND_INFO[self.kind].x !== "size") return;
        self.style.annotations.push(sanitizeAnnotation({ type: "point", x: p.px, y: p.py, color: "#c0392b", width: 2 }));
        added++;
      });
      if (added) { this.styleChanged({ drawer: true }); toast(added + " point highlight(s) added (Annotations tab)."); }
      else toast("These points cannot be highlighted on this graph type.", true);
    }
  };

  /* ----- toolbar actions ---------------------------------------------------- */
  Graph.prototype.action = function (a) {
    var self = this;
    switch (a) {
      case "edit": Drawer.open(this, Drawer.tab || "series"); break;
      case "more": this.toggleMenu(); break;
      case "read": this.toggleQueryClick(); break;
      case "reset-zoom": this.resetZoom(); break;
      case "undo": this.undo(); break;
      case "redo": this.redo(); break;
      case "help": this.toggleHelp(); break;
      case "autoscale": this.autoscale(); break;
      case "mode-zoom": this.state.dragmode = "zoom"; this.state.queryClick = false; this.updateToolbar(); this.render(); break;
      case "mode-pan": this.state.dragmode = "pan"; this.state.queryClick = false; this.updateToolbar(); this.render(); break;
      case "spikes": this.state.spikes = !this.state.spikes; this.updateToolbar(); this.render(); break;
      case "max": this.toggleMax(); break;
      case "inspect":
        this.state.inspector = !this.state.inspector;
        this.inspEl.classList.toggle("hidden", !this.state.inspector);
        if (this.state.inspector) this.renderInspector();
        this.updateToolbar();
        break;
      case "export": Drawer.open(this, "export"); break;
      case "save-style": {
        Drawer.open(this, "presets", true);
        var nameIn = Drawer.el.querySelector('[data-role="preset-name"]');
        if (nameIn) { nameIn.focus(); nameIn.scrollIntoView({ block: "center" }); }
        break;
      }
      case "load-style": Drawer.open(this, "presets", true); break;
      case "reset-style": this.resetUndoable(null, "Style reset to default."); break;
      case "sync":
        PREFS.sync = !PREFS.sync; lsSet(LS_PREFS, PREFS);
        registry.forEach(function (g) { g.updateToolbar(); });
        toast("Zoom synchronisation " + (PREFS.sync ? "enabled" : "disabled") + ".");
        break;
      case "static":
        if (this.staticPng) downloadBlob(new Blob([bytesFromB64(this.staticPng.b64)], { type: "image/png" }), this.staticPng.filename || safeName(this.id) + ".png");
        break;
      default: break;
    }
    void self;
  };

  // Reset without a confirmation dialog; the toast offers an immediate Undo instead
  Graph.prototype.resetUndoable = function (category, msg) {
    var self = this;
    this.flushCommit();
    this.resetStyle(category);
    this.flushCommit();
    toast(msg || "Settings reset.", false, { label: "Undo", fn: function () { self.undo(); } });
  };

  Graph.prototype.resetStyle = function (category) {
    var def = sanitizeStyle(this.ctx(), null);
    if (!category) this.style = def;
    else if (category === "axes") this.style.axes = def.axes;
    else if (category === "quantiles") this.style.quantiles = def.quantiles;
    else if (category === "series") { this.style.series = def.series; this.style.highlight = def.highlight; this.style.bars = def.bars; }
    else if (category === "text") this.style.text = def.text;
    else this.style[category] = def[category];
    this.state.uirev += 1;
    this.styleChanged({ drawer: true });
    this.commit();
    if (Drawer.inst === this) Drawer.render();
    this.ensureCustomQuantiles();
  };

  Graph.prototype.toggleMax = function () {
    this.state.max = !this.state.max;
    this.root.classList.toggle("g5g-max", this.state.max);
    document.body.classList.toggle("g5g-has-max", document.querySelector(".g5g.g5g-max") !== null);
    this.updateToolbar();
    this.render();
  };

  Graph.prototype.destroy = function () {
    this._destroyed = true;
    if (activeGraph === this) activeGraph = null;
    clearTimeout(this._commitTimer);
    if (this._ro) this._ro.disconnect();
    try { window.Plotly.purge(this.plot); } catch (_e) { /* already gone */ }
    if (Drawer.inst === this) Drawer.close();
    if (registry.get(this.id) === this) registry.delete(this.id);
  };

  document.addEventListener("keydown", function (e) {
    var t = e.target || {}, tag = (t.tagName || "").toUpperCase();
    var typing = tag === "TEXTAREA" || t.isContentEditable ||
      (tag === "INPUT" && /^(text|number|search|email|password|url|tel|)$/i.test(t.type || ""));
    if (e.key === "Escape") {
      if (typing) return;
      var menuOpen = null;
      registry.forEach(function (x) { if (x.menuEl && !x.menuEl.classList.contains("hidden")) menuOpen = x; });
      if (menuOpen) { menuOpen.toggleMenu(false); var mb = menuOpen.root.querySelector('[data-a="more"]'); if (mb) mb.focus(); e.preventDefault(); return; }
      var reading = activeGraph && activeGraph.state.queryClick ? activeGraph : null;
      if (!reading) registry.forEach(function (x) { if (x.state.queryClick) reading = x; });
      if (reading) { reading.toggleQueryClick(false); e.preventDefault(); return; }
      var maxed = null;
      registry.forEach(function (g) { if (g.state.max) maxed = g; });
      if (maxed) { maxed.toggleMax(); e.preventDefault(); return; }
      if (Drawer.inst) { Drawer.close(); return; }
      setActiveGraph(null);
      return;
    }
    if (typing) return;   // never steal keys from text fields (browser text undo stays intact)
    var inDrawer = !!(Drawer.el && Drawer.el.contains(t));
    var g = activeGraph && activeGraph.root.isConnected ? activeGraph : null;
    if (inDrawer) g = Drawer.inst;
    if (!g || !g.fig) return;
    var mod = e.ctrlKey || e.metaKey, k = e.key;
    if (mod && !e.altKey && (k === "z" || k === "Z")) { e.preventDefault(); if (e.shiftKey) g.redo(); else g.undo(); return; }
    if (mod && !e.altKey && (k === "y" || k === "Y")) { e.preventDefault(); g.redo(); return; }
    if (mod || e.altKey || inDrawer) return;
    // With Inspect Data open, the arrow keys step through the data points (announced for screen readers)
    var onGraph = t === g.wrap || t === document.body || (g.wrap.contains(t) && !(t.closest && t.closest("button, input, select, a")));
    if (g.state.inspector && onGraph && /^Arrow(Left|Right|Up|Down)$/.test(k)) { e.preventDefault(); g.navStep(k); return; }
    if (g.state.inspector && onGraph && k === "Enter" && g.navRec) { e.preventDefault(); g.navPin(); return; }
    if (k === "+" || k === "=" || k === "Add") g.zoomBy(0.8);
    else if (k === "-" || k === "_" || k === "Subtract") g.zoomBy(1.25);
    else if (k === "ArrowLeft") g.panBy("x", -0.1);
    else if (k === "ArrowRight") g.panBy("x", 0.1);
    else if (k === "ArrowUp") g.panBy("y", 0.1);
    else if (k === "ArrowDown") g.panBy("y", -0.1);
    else if (k === "0" || k === "Home" || k === "r") g.resetZoom();
    else if (k === "R" && e.shiftKey) g.resetAll();
    else if (k === "f" || k === "F") g.toggleMax();
    else if (k === "e" || k === "E") Drawer.open(g, Drawer.tab || "series");
    else if (k === "?") g.toggleHelp();
    else return;
    e.preventDefault();
  });

  function savePreset(name, fmtObj) {
    var p = userPresets();
    p[name.slice(0, 60)] = fmtObj;
    if (!lsSet(LS_PRESETS, p)) toast("Preset could not be stored (browser storage full or disabled).", true);
  }

  /* ------------------------------------------------------------------------
   * Custom percentile computation (shared by live graphs and ZIP rendering)
   * ---------------------------------------------------------------------- */
  async function fillCustomQuantiles(ctx) {
    var Q = ctx.style.quantiles;
    if (!KIND_INFO[ctx.kind].quantiles || !(Q.custom || []).length) return;
    for (var i = 0; i < Q.custom.length; i++) {
      var qv = Q.custom[i];
      var need = ctx.datasets.filter(function (d) { return !ctx.qcache.has(d.signature + "|" + qv); });
      if (!need.length) continue;
      try {
        var data = await postJson("/api/graph_query", { query: { type: "percent", value: qv }, items: need.map(function (d) { return { key: d.key, x: d.grid.x, q3: d.grid.q3, mode: d.interpolation_mode }; }) });
        data.results.forEach(function (r) { var d = need.filter(function (z) { return z.key === r.key; })[0]; if (d) ctx.qcache.set(d.signature + "|" + qv, r); });
      } catch (_e) { /* reported in the live graph */ }
    }
  }

  /* ------------------------------------------------------------------------
   * Export helpers
   * ---------------------------------------------------------------------- */
  var CRC_TABLE = (function () {
    var t = new Uint32Array(256);
    for (var n = 0; n < 256; n++) { var c = n; for (var k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1; t[n] = c >>> 0; }
    return t;
  })();
  function crc32(bytes) { var c = 0xffffffff; for (var i = 0; i < bytes.length; i++) c = CRC_TABLE[(c ^ bytes[i]) & 0xff] ^ (c >>> 8); return (c ^ 0xffffffff) >>> 0; }
  // Writes the physical resolution (pHYs chunk) so 300/600 dpi PNGs print at the intended size.
  function pngSetDpi(bytes, dpi) {
    var sig = [137, 80, 78, 71, 13, 10, 26, 10];
    for (var s = 0; s < 8; s++) if (bytes[s] !== sig[s]) return bytes;
    var ppm = Math.round(dpi / 0.0254);
    var chunk = new Uint8Array(21);
    var dv = new DataView(chunk.buffer);
    dv.setUint32(0, 9);
    chunk.set([112, 72, 89, 115], 4); // "pHYs"
    dv.setUint32(8, ppm); dv.setUint32(12, ppm); chunk[16] = 1;
    dv.setUint32(17, crc32(chunk.subarray(4, 17)));
    var pos = 8, out = [];
    var view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    var inserted = false;
    while (pos + 8 <= bytes.length) {
      var len = view.getUint32(pos);
      var type = String.fromCharCode(bytes[pos + 4], bytes[pos + 5], bytes[pos + 6], bytes[pos + 7]);
      var end = pos + 12 + len;
      if (type !== "pHYs") out.push(bytes.subarray(pos, end));
      if (type === "IHDR" && !inserted) { out.push(chunk); inserted = true; }
      pos = end;
      if (type === "IEND") break;
    }
    var total = 8 + out.reduce(function (a, b) { return a + b.length; }, 0);
    var res = new Uint8Array(total);
    res.set(sig, 0);
    var o = 8;
    out.forEach(function (b) { res.set(b, o); o += b.length; });
    return res;
  }

  function exportDims(ex) {
    var dpi = clamp(num(ex.dpi, 300), 36, 1200);
    var w, h, lw, lh, scale;
    if (ex.unit === "px") {
      w = clamp(Math.round(num(ex.width, 1600)), 100, 16000); h = clamp(Math.round(num(ex.height, 1000)), 100, 16000);
      lw = w; lh = h; scale = 1;
      return { layoutW: lw, layoutH: lh, scale: scale, pxW: w, pxH: h, inW: w / dpi, inH: h / dpi, dpi: dpi };
    }
    var f = ex.unit === "in" ? 1 : 1 / 2.54;
    var inW = clamp(num(ex.width, 17) * f, 1, 60), inH = clamp(num(ex.height, 10) * f, 1, 60);
    lw = Math.round(inW * 96); lh = Math.round(inH * 96);
    scale = dpi / 96;
    var maxScale = 16000 / Math.max(lw, lh);
    if (scale > maxScale) scale = maxScale;
    return { layoutW: lw, layoutH: lh, scale: scale, pxW: Math.round(lw * scale), pxH: Math.round(lh * scale), inW: inW, inH: inH, dpi: dpi };
  }

  function currentView(inst) {
    var fl = inst.plot && inst.plot._fullLayout, out = {};
    if (!fl || !inst.fig) return null;
    Object.keys(inst.fig.layout).forEach(function (k) {
      if (/^[xy]axis\d*$/.test(k) && fl[k] && Array.isArray(fl[k].range) && fl[k].type !== "category") out[k] = fl[k].range.slice();
    });
    return out;
  }

  function graphTitle(ctx) {
    var t = ctx.style.text.title;
    return (t !== null && t !== undefined && String(t).trim()) ? String(t).replace(/<[^>]+>/g, "") : defaultTexts(ctx).title;
  }

  async function renderImages(ctx, inst, wantPng, wantSvg) {
    var ex = ctx.style.export;
    var dims = exportDims(ex);
    var view = inst && ex.view === "current" ? currentView(inst) : null;
    var F = buildFigure(ctx, { export: ex, size: { width: dims.layoutW, height: dims.layoutH }, view: view });
    var fig = { data: F.data, layout: F.layout, config: { staticPlot: true } };
    var out = { dims: dims };
    if (wantPng) {
      var url = await window.Plotly.toImage(fig, { format: "png", width: dims.layoutW, height: dims.layoutH, scale: dims.scale });
      out.png = pngSetDpi(bytesFromB64(url.slice(url.indexOf(",") + 1)), dims.dpi);
    }
    if (wantSvg) {
      var surl = await window.Plotly.toImage(fig, { format: "svg", width: dims.layoutW, height: dims.layoutH, scale: 1 });
      var svg = decodeURIComponent(surl.slice(surl.indexOf(",") + 1));
      if (ex.unit !== "px") {
        svg = svg.replace(/<svg[^>]*>/, function (tag) {
          var t = tag.replace(/\swidth="[^"]*"/, ' width="' + dims.inW.toFixed(4) + 'in"').replace(/\sheight="[^"]*"/, ' height="' + dims.inH.toFixed(4) + 'in"');
          if (!/viewBox=/.test(t)) t = t.replace(/>$/, ' viewBox="0 0 ' + dims.layoutW + " " + dims.layoutH + '">');
          return t;
        });
      }
      out.svg = svg;
    }
    return out;
  }

  function dataCsv(ctx) { return toCsv(dataRows(ctx)); }
  function dataRows(ctx) {
    if (ctx.kind === "q3diff") {
      var drows = [["series", "reference", "x_um", "dQ3_pp", "Q3_batch_pct", "Q3_reference_pct", "basis", "assumed_xmax", "fallback_to_linear"]];
      var rf = refInfo(ctx), rds = refDataset(ctx);
      if (!rf) return drows;
      var refNm = rds ? plainText(seriesName(ctx, rds)) : rf.key;
      ctx.datasets.forEach(function (d) {
        if (d.key === rf.key) return;
        var r = refResult(ctx, d.key);
        if (!r || !r.ok) return;
        r.diff.forEach(function (p) {
          drows.push([plainText(seriesName(ctx, d)), refNm, p.x, p.dq3, p.q3, p.q3_ref, p.basis, p.assumed ? "yes" : "no", p.fallback ? "yes" : "no"]);
        });
      });
      return drows;
    }
    if (ctx.kind === "flow") {
      var rows = [["batch", "parameter", "value", "unit", "rating_ph_eur_2_9_36", "good_or_better_upper_limit", "value_type"]];
      var flows = (ctx.extra && ctx.extra.flow) || [];
      var specs = (ctx.extra && ctx.extra.flow_specs) || [];
      flows.forEach(function (f) {
        specs.forEach(function (sp) { if (f[sp.key]) rows.push([f.name, sp.title, f[sp.key].value, sp.unit, f[sp.key].rating, sp.good_limit, "calculated"]); });
      });
      return rows;
    }
    var head = ["series", "record_type", "value_type", "label", "x_um", "Q3_pct", "class_lower_um", "class_upper_um", "class_width_um",
      "class_midpoint_um", "retained_mass_g", "dQ3_pct", "q3_pct_per_um", "interpolation", "fallback_to_linear",
      "bracket_x_lower_um", "bracket_Q3_lower_pct", "bracket_x_upper_um", "bracket_Q3_upper_pct"];
    var out = [head];
    var blank = function () { return head.map(function () { return ""; }); };
    ctx.datasets.forEach(function (d) {
      var nm = seriesName(ctx, d);
      d.points.forEach(function (p) {
        var r = blank(); r[0] = nm; r[1] = "Q3 grid point";
        r[2] = p.kind === "measured" ? "measured" : (p.kind === "upper" ? "assumed (x_max)" : "definition (pan)");
        r[3] = p.label; r[4] = p.x; r[5] = p.q3; out.push(r);
      });
      d.classes.forEach(function (c) {
        var r = blank(); r[0] = nm; r[1] = "size class"; r[2] = "calculated"; r[3] = c.label; r[6] = c.lower; r[7] = c.upper; r[8] = c.width;
        r[9] = c.midpoint; r[10] = c.retained_g; r[11] = c.dq3_pct; r[12] = c.q3_density; out.push(r);
      });
      var qs = d.quantiles.map(function (q) { return Object.assign({ custom: false }, q); });
      (ctx.style.quantiles.custom || []).forEach(function (qv) {
        var hit = ctx.qcache && ctx.qcache.get(d.signature + "|" + qv);
        if (hit && hit.ok) qs.push({ name: "D" + fmtQ(qv), q: qv, value: hit.result, fallback: hit.fallback, mode: hit.mode, bracket: hit.bracket, custom: true });
      });
      qs.forEach(function (q) {
        var b = q.bracket || {};
        var r = blank(); r[0] = nm; r[1] = q.custom ? "custom percentile" : "characteristic quantile"; r[2] = "interpolated"; r[3] = q.name;
        r[4] = q.value; r[5] = q.q; r[13] = q.mode; r[14] = q.fallback ? "yes" : "no"; r[15] = b.x_l; r[16] = b.q_l; r[17] = b.x_u; r[18] = b.q_u; out.push(r);
      });
    });
    return out;
  }

  function settingsObject(ctx) {
    return { schema: SCHEMA, v: SCHEMA_VERSION, tool: "Group 5 Powder Characterization Tool", graph_id: ctx.id, graph_kind: ctx.kind,
      exported_at: new Date().toISOString(), note: "Appearance settings only - contains no experimental data.", style: ctx.style };
  }

  async function standaloneHtml(inst) {
    var ctx = inst.ctx();
    var resp = await fetch("/vendor/plotly.min.js");
    if (!resp.ok) throw new Error("Local Plotly library not available.");
    var lib = await resp.text();
    var ex = ctx.style.export;
    var view = ex.view === "current" ? currentView(inst) : null;
    var F = buildFigure(ctx, { export: Object.assign({}, ex, { transparent: false }), view: view });
    delete F.layout.width; delete F.layout.height; F.layout.autosize = true;
    var cfg = plotConfig(false); cfg.edits = {}; cfg.displayModeBar = true;
    var title = graphTitle(ctx);
    var fig = JSON.stringify({ data: F.data, layout: F.layout, config: cfg }).replace(/</g, "\\u003c");
    return "<!DOCTYPE html>\n<html lang=\"en\"><head><meta charset=\"utf-8\"><title>" + esc(title) + "</title>" +
      "<meta name=\"generator\" content=\"Group 5 Powder Characterization Tool (offline)\">" +
      "<style>html,body{margin:0;height:100%;font-family:Arial,sans-serif;background:" + esc(ctx.style.appearance.paperBg) + "}#g{width:100vw;height:96vh}p{margin:4px 10px;font-size:11px;color:#777}</style>" +
      "<script>" + lib.replace(/<\/script/gi, "<\\/script") + "</script></head><body><div id=\"g\"></div>" +
      "<p>Standalone interactive graph exported " + esc(new Date().toISOString().slice(0, 16).replace("T", " ")) + " – works offline (Plotly.js embedded).</p>" +
      "<script>var f=" + fig + ";Plotly.newPlot('g',f.data,f.layout,f.config);</script></body></html>\n";
  }

  async function exportGraph(inst, format) {
    var ctx = inst.ctx(), ex = ctx.style.export;
    var base = safeName(ex.filename || graphTitle(ctx));
    try {
      if (format === "png") {
        var r = await renderImages(ctx, inst, true, false);
        downloadBlob(new Blob([r.png], { type: "image/png" }), base + ".png");
        toast("PNG exported: " + r.dims.pxW + " × " + r.dims.pxH + " px at " + r.dims.dpi + " dpi.");
      } else if (format === "svg") {
        var s = await renderImages(ctx, inst, false, true);
        downloadBlob(new Blob([s.svg], { type: "image/svg+xml" }), base + ".svg");
        toast("SVG (editable vector graphic) exported.");
      } else if (format === "pdf") {
        var both = await renderImages(ctx, inst, true, true);
        var res = await postJson("/api/export_pdf", { svg: both.svg, png: b64FromBytes(both.png), dpi: both.dims.dpi, vector: true });
        downloadBlob(new Blob([bytesFromB64(res.pdf)], { type: "application/pdf" }), base + ".pdf");
        toast("PDF exported via " + res.method + ".", !res.vector);
      } else if (format === "html") {
        var html = await standaloneHtml(inst);
        downloadBlob(new Blob([html], { type: "text/html;charset=utf-8" }), base + ".html");
        toast("Standalone interactive HTML exported.");
      } else if (format === "csv") {
        downloadBlob(new Blob(["﻿" + dataCsv(ctx)], { type: "text/csv;charset=utf-8" }), base + "_data.csv");
        toast("Plotting data exported as CSV (full precision).");
      } else if (format === "json") {
        downloadBlob(new Blob([JSON.stringify(settingsObject(ctx), null, 2)], { type: "application/json" }), base + "_settings.json");
        toast("Graph settings exported as JSON.");
      }
    } catch (err) {
      toast("Export failed: " + (err && err.message ? err.message : err), true);
    }
  }

  function importSettings(inst, obj) {
    var ctx = inst.ctx();
    if (!isObj(obj)) throw new Error("Not a JSON object.");
    if (obj.schema === SCHEMA + "-format") { applyFormat(inst.style, obj, ctx); return "formatting"; }
    if (obj.schema !== SCHEMA || !isObj(obj.style)) throw new Error("This file is not a Group 5 graph settings file.");
    var src = clone(obj.style);
    if (obj.graph_kind === inst.kind) {
      var cur = inst.seriesKeys();
      var spare = Object.keys(src.series || {}).filter(function (k) { return cur.indexOf(k) < 0; });
      cur.forEach(function (k) { if (!(src.series || {})[k] && spare.length) { src.series[k] = src.series[spare.shift()]; } });
      inst.style = sanitizeStyle(ctx, src);
      return "all settings";
    }
    var srcSeries = isObj(src.series) ? Object.keys(src.series).map(function (k) { return src.series[k]; }) : [];
    applyFormat(inst.style, { preset: src.preset, appearance: src.appearance, text: src.text && Object.assign({}, src.text, { title: undefined, subtitle: undefined, xLabel: undefined, yLabel: undefined }),
      legend: src.legend && Object.assign({}, src.legend, { title: undefined, order: undefined }), axes: src.axes, quantiles: src.quantiles, series: srcSeries }, ctx);
    return "formatting (different graph type)";
  }

  /* ------------------------------------------------------------------------
   * Customization drawer (one shared, collapsible side panel)
   * ---------------------------------------------------------------------- */
  var TABS = [["series", "Data Series"], ["text", "Title & Labels"], ["axes", "Axes"], ["legend", "Legend"], ["appearance", "Appearance"],
    ["quantiles", "Quantiles"], ["annotations", "Annotations"], ["export", "Export"], ["presets", "Presets"]];
  // Tabs shown without "Advanced options"; the rest appears when the option is ticked
  var SIMPLE_TABS = ["series", "text", "legend", "export"];
  if (typeof PREFS.drawerAdvanced !== "boolean") PREFS.drawerAdvanced = false;

  function getPath(obj, path) { return path.reduce(function (o, k) { return o == null ? undefined : o[k]; }, obj); }
  function setPath(obj, path, val) { var o = obj; for (var i = 0; i < path.length - 1; i++) { if (o[path[i]] == null) o[path[i]] = {}; o = o[path[i]]; } o[path[path.length - 1]] = val; }
  function toHex6(c) { var h = String(c || ""); if (/^#[0-9a-f]{3}$/i.test(h)) return "#" + h[1] + h[1] + h[2] + h[2] + h[3] + h[3]; return isHex(h) ? h : "#000000"; }

  var Drawer = {
    el: null, inst: null, tab: "series", binds: [], lastText: null, needsRefresh: false, forcedTab: null, secState: {}, opener: null,
    ensure: function () {
      if (this.el) return;
      var el = document.createElement("aside");
      el.id = "g5g-drawer"; el.className = "g5g-drawer hidden"; el.setAttribute("aria-label", "Graph customization");
      el.innerHTML = '<div class="g5d-head"><div><div class="g5d-title">Edit Graph</div><div class="g5d-sub"></div></div><button type="button" class="g5d-x" data-act="close" title="Close (Esc)">&times;</button></div>' +
        '<label class="g5d-adv"><input type="checkbox" data-role="adv"> Advanced options <span class="g5d-hint">(axes, appearance, quantiles, annotations, presets)</span></label>' +
        '<nav class="g5d-tabs"></nav><div class="g5d-body"></div>';
      document.body.appendChild(el);
      this.el = el;
      var self = this;
      el.addEventListener("input", function (e) { self.onInput(e, false); });
      el.addEventListener("change", function (e) {
        if (e.target.matches('[data-role="adv"]')) {
          PREFS.drawerAdvanced = e.target.checked; lsSet(LS_PREFS, PREFS);
          self.forcedTab = null;
          if (!self.tabAvailable(self.tab)) self.tab = "series";
          self.render();
          return;
        }
        self.onInput(e, true);
      });
      // Remember which collapsible sections are open, so re-rendering keeps them as they are
      el.addEventListener("toggle", function (e) {
        var k = e.target && e.target.getAttribute && e.target.getAttribute("data-sec");
        if (k) self.secState[k] = e.target.open;
      }, true);
      el.addEventListener("click", function (e) { var b = e.target.closest("[data-act]"); if (b && el.contains(b)) self.act(b.getAttribute("data-act"), b.getAttribute("data-arg"), b); });
      el.addEventListener("focusin", function (e) { if (e.target.matches('input[type="text"][data-b]')) self.lastText = e.target; });
    },
    open: function (inst, tab, force) {
      this.ensure();
      this.inst = inst;
      this.tab = tab || this.tab || "series";
      if (force) this.forcedTab = this.tab;
      if (!this.tabAvailable(this.tab)) this.tab = "series";
      this.el.classList.remove("hidden");
      document.body.classList.add("g5g-drawer-open");
      registry.forEach(function (g) { g.root.classList.toggle("g5g-editing", g === inst); });
      this.render();
    },
    close: function () {
      if (!this.el) return;
      this.el.classList.add("hidden");
      document.body.classList.remove("g5g-drawer-open");
      registry.forEach(function (g) { g.root.classList.remove("g5g-editing"); });
      this.inst = null;
      this.forcedTab = null;
    },
    tabAvailable: function (t) {
      if (!this.inst) return false;
      if (t === "quantiles" && !(KIND_INFO[this.inst.kind].quantiles || this.inst.kind === "quantcmp")) return false;
      if (!TABS.some(function (x) { return x[0] === t; })) return false;
      return PREFS.drawerAdvanced || SIMPLE_TABS.indexOf(t) >= 0 || t === this.forcedTab;
    },
    bind: function (path, type, extra) { this.binds.push(Object.assign({ path: path, type: type }, extra || {})); return this.binds.length - 1; },
    render: function () {
      var inst = this.inst;
      if (!inst || !this.el) return;
      this.binds = [];
      var self = this;
      var ctx = inst.ctx();
      this.el.querySelector(".g5d-sub").textContent = graphTitle(ctx) + " · " + KIND_INFO[inst.kind].label;
      this.el.querySelector('[data-role="adv"]').checked = !!PREFS.drawerAdvanced;
      this.el.querySelector(".g5d-tabs").innerHTML = TABS.filter(function (t) { return self.tabAvailable(t[0]); }).map(function (t) {
        return '<button type="button" data-act="tab" data-arg="' + t[0] + '" class="' + (t[0] === self.tab ? "is-on" : "") + '">' + t[1] + "</button>";
      }).join("");
      this.needsRefresh = false;
      var body = this.el.querySelector(".g5d-body");
      var scroll = body.scrollTop;
      // Keep keyboard focus (and caret) in the field being edited when the panel refreshes
      var ae = document.activeElement, keepB = null, selS = null, selE = null;
      if (ae && body.contains(ae) && ae.hasAttribute("data-b")) {
        keepB = ae.getAttribute("data-b") + "|" + ae.type;
        try { selS = ae.selectionStart; selE = ae.selectionEnd; } catch (_e) { selS = null; }
      }
      var html = "";
      try { html = this["tab_" + this.tab](ctx); } catch (err) { html = '<p class="g5g-err">' + esc(err.message) + "</p>"; }
      var reset = { series: "series", text: "text", axes: "axes", legend: "legend", appearance: "appearance", quantiles: "quantiles", annotations: "annotations", export: "export" }[this.tab];
      if (reset) html += '<div class="g5d-foot"><button type="button" class="g5g-btn" data-act="reset-cat" data-arg="' + reset + '">Reset ' + esc(TABS.filter(function (t) { return t[0] === self.tab; })[0][1]) + " settings</button></div>";
      body.innerHTML = html;
      body.scrollTop = scroll;
      if (keepB) {
        var parts = keepB.split("|");
        var el2 = Array.prototype.filter.call(body.querySelectorAll('[data-b="' + parts[0] + '"]'), function (x) { return x.type === parts[1]; })[0];
        if (el2) { el2.focus({ preventScroll: true }); try { if (selS !== null) el2.setSelectionRange(selS, selE); } catch (_e) { /* not a text field */ } }
      }
    },
    /* --- control builders --- */
    row: function (label, ctl, hint) { return '<div class="g5d-row"><label>' + label + '</label><div class="g5d-ctl">' + ctl + "</div>" + (hint ? '<div class="g5d-hint">' + hint + "</div>" : "") + "</div>"; },
    text: function (path, val, ph, type) { var b = this.bind(path, type || "str"); return '<input type="text" data-b="' + b + '" value="' + esc(val == null ? "" : val) + '" placeholder="' + esc(ph || "") + '">'; },
    numIn: function (path, val, min, max, step, type) { var b = this.bind(path, type || "num", { min: min, max: max }); return '<input type="number" data-b="' + b + '" value="' + esc(val) + '" min="' + min + '" max="' + max + '" step="' + (step || 1) + '">'; },
    range: function (path, val, min, max, step) { var b = this.bind(path, "num", { min: min, max: max }); return '<input type="range" data-b="' + b + '" value="' + esc(val) + '" min="' + min + '" max="' + max + '" step="' + step + '"><output data-o="' + b + '">' + esc(val) + "</output>"; },
    color: function (path, val, extra) { var b = this.bind(path, "color", extra); var v = toHex6(val); return '<input type="color" data-b="' + b + '" value="' + v + '"><input type="text" class="g5d-hex" data-b="' + b + '" value="' + v + '" maxlength="7" spellcheck="false">'; },
    check: function (path, val, label, extra) { var b = this.bind(path, "bool", extra); return '<label class="g5d-chk"><input type="checkbox" data-b="' + b + '"' + (val ? " checked" : "") + "> " + (label || "") + "</label>"; },
    select: function (path, val, opts, type, extra) {
      var b = this.bind(path, type || "str", extra);
      return '<select data-b="' + b + '">' + opts.map(function (o) { return '<option value="' + esc(o[0]) + '"' + (String(o[0]) === String(val) ? " selected" : "") + ">" + esc(o[1]) + "</option>"; }).join("") + "</select>";
    },
    section: function (title, inner, open) {
      var key = this.tab + "|" + String(title).replace(/<[^>]+>/g, "").trim();
      var isOpen = key in this.secState ? this.secState[key] : open !== false;
      return '<details class="g5d-sec" data-sec="' + esc(key) + '"' + (isOpen ? " open" : "") + "><summary>" + title + "</summary>" + inner + "</details>";
    },

    onInput: function (e, isChange) {
      var t = e.target;
      if (!t.hasAttribute("data-b") || !this.inst) return;
      var b = this.binds[+t.getAttribute("data-b")];
      if (!b) return;
      if (b.type === "color" && t.type === "text" && !isChange && !isHex(t.value)) return;
      var v;
      switch (b.type) {
        case "bool": v = t.checked; break;
        case "num": v = num(t.value, NaN); if (!isFinite(v)) return; if (b.min !== undefined) v = clamp(v, b.min, b.max); break;
        case "color": if (!isHex(t.value)) { t.value = toHex6(getPath(this.inst.style, b.path)); return; } v = toHex6(t.value); break;
        case "strnull": v = t.value === "" ? null : t.value; break;
        case "numstr": v = t.value.trim(); if (v !== "" && !isFinite(num(v, NaN))) return; break;
        default: v = t.value;
      }
      setPath(this.inst.style, b.path, v);
      if (b.after) b.after(this.inst.style, v);
      var idx = t.getAttribute("data-b");
      this.el.querySelectorAll('[data-b="' + idx + '"]').forEach(function (o) { if (o !== t && o.type !== "checkbox") o.value = v; });
      var out = this.el.querySelector('output[data-o="' + idx + '"]');
      if (out) out.textContent = v;
      this.inst.styleChanged({ drawer: false });
      if (b.rerender && isChange) this.render();
      if (b.custom && isChange) this.inst.ensureCustomQuantiles();
    },

    /* --- tabs --- */
    tab_series: function (ctx) {
      var self = this, st = ctx.style, info = KIND_INFO[ctx.kind], h = "", multi = isMulti(ctx);
      if (info.barModes) h += this.row("Histogram display", this.select(["bars", "mode"], st.bars.mode, info.barModes, "str", { rerender: true }),
        "Cosmetic only: class boundaries, widths and values are unchanged.");
      if (multi) {
        var opts = [["", "None"]].concat(ctx.datasets.map(function (d) { return [d.key, seriesName(ctx, d)]; }));
        h += this.section("Multi-batch tools",
          this.row("Highlight batch", this.select(["highlight", "key"], st.highlight.key, opts)) +
          this.row("Opacity of other batches", this.range(["highlight", "dim"], st.highlight.dim, 0.02, 1, 0.02)) +
          this.row("Copy line & marker format of", '<select data-role="fmt-src">' + ctx.datasets.map(function (d) { return '<option value="' + esc(d.key) + '">' + esc(seriesName(ctx, d)) + "</option>"; }).join("") + '</select> <button type="button" class="g5g-btn" data-act="fmt-all">Apply to all batches</button>', "Copies widths, styles, sizes, symbols and opacity (not colours or names)."));
      }
      ctx.datasets.forEach(function (d, i) {
        var k = d.key, s = st.series[k], P = function (f) { return ["series", k, f]; };
        var inner = self.row("Name (legend)", self.text(P("name"), s.name, defaultSeriesName(ctx, d), "strnull")) +
          self.row("Visible", self.check(P("visible"), s.visible, "Show this series"));
        if (info.bars) {
          inner += self.row("Bar fill colour", self.color(P("color"), s.fillColor || s.color, { after: function (style) { style.series[k].fillColor = ""; } })) +
            self.row("Bar opacity", self.range(P("barOpacity"), s.barOpacity, 0.05, 1, 0.05)) +
            self.row("Bar border colour", self.color(P("barLineColor"), s.barLineColor)) +
            self.row("Bar border width", self.range(P("barLineWidth"), s.barLineWidth, 0, 5, 0.1));
        } else {
          inner += self.row("Line colour", self.color(P("color"), s.color)) +
            self.row("Line width", self.range(P("width"), s.width, 0.5, 10, 0.1)) +
            self.row("Line style", self.select(P("dash"), s.dash, DASHES)) +
            self.row("Opacity", self.range(P("opacity"), s.opacity, 0.05, 1, 0.05)) +
            self.row("Connecting line", self.check(P("showLines"), s.showLines, "Show")) +
            self.row("Markers", self.check(P("showMarkers"), s.showMarkers, "Show")) +
            self.row("Marker colour", self.color(P("markerColor"), s.markerColor || s.color) + ' <button type="button" class="g5g-mini" data-act="same-color" data-arg="' + esc(k) + '">= line</button>') +
            self.row("Marker size", self.range(P("markerSize"), s.markerSize, 1, 24, 0.5)) +
            self.row("Marker shape", self.select(P("symbol"), s.symbol, SYMBOLS)) +
            self.row("Marker border colour", self.color(P("markerLineColor"), s.markerLineColor || s.markerColor || s.color)) +
            self.row("Marker border width", self.range(P("markerLineWidth"), s.markerLineWidth, 0, 5, 0.1));
          if (ctx.kind === "q3") inner += self.row("x<sub>max</sub> closure", self.check(P("showExt"), s.showExt !== false, "Show dashed segment to the assumed upper boundary"));
        }
        inner += '<div class="g5d-actions"><button type="button" class="g5g-btn" data-act="reset-series" data-arg="' + esc(k) + '">Reset this series</button></div>';
        h += self.section('<span class="g5d-sw" style="background:' + esc(s.color) + '"></span>' + esc(seriesName(ctx, d)), inner, ctx.datasets.length <= 2 || i === 0);
      });
      return h;
    },
    charPalette: function () {
      return '<div class="g5d-chars">Insert: ' + SPECIAL_CHARS.map(function (c) { return '<button type="button" class="g5g-mini" data-act="ins" data-arg="' + esc(c) + '">' + esc(c.replace("<sub></sub>", "sub").replace("<sup></sup>", "sup")) + "</button>"; }).join("") +
        '<div class="g5d-hint">Click a text field first. &lt;sub&gt;…&lt;/sub&gt; and &lt;sup&gt;…&lt;/sup&gt; create sub-/superscripts, &lt;br&gt; a line break.</div></div>';
    },
    tab_text: function (ctx) {
      var st = ctx.style, tx = st.text, d = defaultTexts(ctx);
      var autoBtn = function (f) { return ' <button type="button" class="g5g-mini" data-act="auto-text" data-arg="' + f + '" title="Use automatic default">Auto</button>'; };
      var fx = d.x + (KIND_INFO[ctx.kind].x === "size" && st.axes.x.type === "log" ? " (log scale)" : "");
      return '<p class="g5d-hint">Tip: you can also click the title or an axis title directly in the graph and type.</p>' +
        this.charPalette() +
        this.section("Title",
          this.row("Show title", this.check(["text", "showTitle"], tx.showTitle, "Display title and subtitle")) +
          this.row("Title", this.text(["text", "title"], tx.title, d.title, "str") + autoBtn("title"), tx.title === null ? "Automatic default in use." : "") +
          this.row("Subtitle", this.text(["text", "subtitle"], tx.subtitle, d.subtitle || "optional", "str") + autoBtn("subtitle"))) +
        this.section("Axis labels",
          this.row("x-axis label", this.text(["text", "xLabel"], tx.xLabel, fx, "str") + autoBtn("xLabel")) +
          this.row("y-axis label", this.text(["text", "yLabel"], tx.yLabel, d.y, "str") + autoBtn("yLabel"))) +
        this.section("Text formatting (size, colour, font)",
          this.row("Title size", this.range(["text", "titleSize"], tx.titleSize, 8, 40, 0.5)) +
          this.row("Title colour", this.color(["text", "titleColor"], tx.titleColor)) +
          this.row("Title style", this.check(["text", "titleBold"], tx.titleBold, "Bold") + this.check(["text", "titleItalic"], tx.titleItalic, "Italic")) +
          this.row("Alignment", this.select(["text", "titleAlign"], tx.titleAlign, [["left", "Left"], ["center", "Centre"], ["right", "Right"]])) +
          this.row("Label size", this.range(["text", "labelSize"], tx.labelSize, 7, 32, 0.5)) +
          this.row("Label colour", this.color(["text", "labelColor"], tx.labelColor)) +
          this.row("Label style", this.check(["text", "labelBold"], tx.labelBold, "Bold") + this.check(["text", "labelItalic"], tx.labelItalic, "Italic")) +
          this.row("Font family", this.select(["text", "fontFamily"], tx.fontFamily, FONTS)), false);
    },
    tab_axes: function (ctx) {
      var self = this, st = ctx.style, info = KIND_INFO[ctx.kind], h = "";
      [["x", "x-axis"], ["y", "y-axis"]].forEach(function (w) {
        var k = w[0], a = st.axes[k], P = function (f) { return ["axes", k, f]; };
        var cat = a.type === "category";
        var isSize = k === "x" && info.x === "size";
        var unit = isSize ? " µm" : "";
        var inner = self.row("Show axis", self.check(P("show"), a.show, "Visible"));
        if (!cat && !(k === "x" && ctx.kind === "flow")) {
          inner += self.row("Scale", self.select(P("type"), a.type, [["log", "Logarithmic"], ["linear", "Linear"]], "str", { rerender: true }),
            isSize ? "Visual only: switching the scale never changes the interpolation method, the D-values or the data." + (ctx.kind !== "q3" ? " q₃ stays a density per µm." : "") : "");
          inner += self.row("Range", self.check(P("auto"), a.auto, "Automatic (application default)", { rerender: true }));
          if (!a.auto) inner += self.row("Minimum" + unit, self.text(P("min"), a.min, "", "numstr")) + self.row("Maximum" + unit, self.text(P("max"), a.max, "", "numstr"));
          inner += '<div class="g5d-actions"><button type="button" class="g5g-btn" data-act="zoom-to-range" data-arg="' + k + '">Use current zoom as manual range</button></div>';
        } else if (k === "x" && ctx.kind === "flow") {
          inner += '<p class="g5d-hint">Each flowability parameter has its own value axis; ranges are set automatically per parameter.</p>';
        }
        inner += self.row("Major gridlines", self.check(P("grid"), a.grid, "Show")) +
          (cat ? "" : self.row("Minor gridlines", self.check(P("minorGrid"), a.minorGrid, "Show")));
        var more = self.row("Tick marks", self.select(P("ticks"), a.ticks, [["outside", "Outside"], ["inside", "Inside"], ["none", "None"]]));
        if (!cat) {
          more += self.row("Tick length", self.range(P("tickLen"), a.tickLen, 0, 15, 1)) +
            self.row("Minor ticks", self.check(P("minorTicks"), a.minorTicks, "Show")) +
            self.row("Tick interval", self.text(P("dtick"), a.dtick, a.type === "log" ? "auto (e.g. 1 = per decade, D1, D2)" : "auto (e.g. 10)", "str")) +
            self.row("Decimals", self.select(P("decimals"), a.decimals, [["", "Auto"], ["0", "0"], ["1", "1"], ["2", "2"], ["3", "3"], ["4", "4"]])) +
            self.row("Scientific notation", self.check(P("sci"), a.sci, "e.g. 1.0e+3"));
        }
        more += self.row("Tick label size", self.range(P("tickSize"), a.tickSize, 6, 28, 0.5)) +
          self.row("Tick label colour", self.color(P("tickColor"), a.tickColor)) +
          self.row("Tick label rotation", self.select(P("tickAngle"), a.tickAngle, [["", "Auto"], ["0", "0°"], ["-30", "−30°"], ["-45", "−45°"], ["-60", "−60°"], ["-90", "−90°"], ["30", "30°"], ["45", "45°"], ["90", "90°"]])) +
          self.row("Axis line colour", self.color(P("lineColor"), a.lineColor)) +
          self.row("Axis line width", self.range(P("lineWidth"), a.lineWidth, 0.5, 6, 0.1)) +
          self.row("Frame", self.check(P("box"), a.box, "Mirror axis line on the opposite side (box)"));
        inner += self.section("More " + w[1] + " options (ticks, numbers, line)", more, false);
        h += self.section(w[1] + (cat ? " (categories)" : ""), inner, true);
      });
      return h;
    },
    tab_legend: function (ctx) {
      var self = this, st = ctx.style, lg = st.legend;
      var keys = ctx.datasets.map(function (d) { return d.key; });
      var order = (lg.order || []).filter(function (k) { return keys.indexOf(k) >= 0; });
      keys.forEach(function (k) { if (order.indexOf(k) < 0) order.push(k); });
      var list = order.map(function (k, i) {
        var d = ctx.datasets.filter(function (z) { return z.key === k; })[0];
        var s = st.series[k];
        return '<div class="g5d-lgrow"><span class="g5d-sw" style="background:' + esc(s.color) + '"></span>' + self.text(["series", k, "name"], s.name, defaultSeriesName(ctx, d), "strnull") +
          self.check(["series", k, "visible"], s.visible, "") +
          '<button type="button" class="g5g-mini" data-act="lg-move" data-arg="' + i + ':-1" ' + (i === 0 ? "disabled" : "") + ">&uarr;</button>" +
          '<button type="button" class="g5g-mini" data-act="lg-move" data-arg="' + i + ':1" ' + (i === order.length - 1 ? "disabled" : "") + ">&darr;</button></div>";
      }).join("");
      return this.section("Legend",
        this.row("Show legend", this.check(["legend", "show"], lg.show, "Visible")) +
        this.row("Legend title", this.text(["legend", "title"], lg.title, "optional")) +
        this.row("Position", this.select(["legend", "position"], lg.position, [["top-left", "Top left"], ["top-center", "Top centre"], ["top-right", "Top right"], ["middle-left", "Middle left"], ["middle-right", "Middle right"], ["bottom-left", "Bottom left"], ["bottom-center", "Bottom centre"], ["bottom-right", "Bottom right"]])) +
        this.row("Placement", this.check(["legend", "inside"], lg.inside, "Inside the plot area")) +
        this.row("Orientation", this.select(["legend", "orientation"], lg.orientation, [["v", "Vertical"], ["h", "Horizontal"]]))) +
        this.section("Entries (name, visibility, order)", list + '<p class="g5d-hint">In the graph: click a legend symbol to hide/show a series, double-click to show only that series. Click the name to rename it.</p>') +
        this.section("Legend styling",
        this.row("Font size", this.range(["legend", "fontSize"], lg.fontSize, 6, 28, 0.5)) +
        this.row("Font colour", this.color(["legend", "fontColor"], lg.fontColor)) +
        this.row("Background", this.color(["legend", "bg"], lg.bg)) +
        this.row("Background opacity", this.range(["legend", "bgOpacity"], lg.bgOpacity, 0, 1, 0.05)) +
        this.row("Border colour", this.color(["legend", "border"], lg.border)) +
        this.row("Border width", this.range(["legend", "borderWidth"], lg.borderWidth, 0, 5, 0.5)), false);
    },
    tab_appearance: function (ctx) {
      var ap = ctx.style.appearance;
      return this.section("Colours & grid",
        this.row("Graph background", this.color(["appearance", "paperBg"], ap.paperBg)) +
        this.row("Plot area background", this.color(["appearance", "plotBg"], ap.plotBg)) +
        this.row("Gridline colour", this.color(["appearance", "gridColor"], ap.gridColor)) +
        this.row("Gridline width", this.range(["appearance", "gridWidth"], ap.gridWidth, 0.2, 4, 0.1)) +
        this.row("Gridline opacity", this.range(["appearance", "gridOpacity"], ap.gridOpacity, 0, 1, 0.05)) +
        this.row("Gridline style", this.select(["appearance", "gridDash"], ap.gridDash, DASHES))) +
        this.section("Size & margins",
          this.row("Width [px]", this.numIn(["appearance", "width"], ap.width, 0, 4000, 10), "0 = fit to the window (responsive)") +
          this.row("Height [px]", this.numIn(["appearance", "height"], ap.height, 200, 3000, 10)) +
          this.row("Aspect ratio", this.select(["appearance", "aspect"], ap.aspect, [[0, "Free (use height)"], [1, "1 : 1"], [1.3333, "4 : 3"], [1.5, "3 : 2"], [1.7778, "16 : 9"], [2, "2 : 1"]], "num")) +
          this.row("Margin left", this.numIn(["appearance", "marginL"], ap.marginL, 0, 400, 2)) +
          this.row("Margin right", this.numIn(["appearance", "marginR"], ap.marginR, 0, 400, 2)) +
          this.row("Margin top", this.numIn(["appearance", "marginT"], ap.marginT, 0, 400, 2)) +
          this.row("Margin bottom", this.numIn(["appearance", "marginB"], ap.marginB, 0, 400, 2)), false) +
        this.section("Overall font",
          this.row("Font family", this.select(["appearance", "fontFamily"], ap.fontFamily, FONTS)) +
          this.row("Font size", this.range(["appearance", "fontSize"], ap.fontSize, 7, 28, 0.5)) +
          this.row("Font colour", this.color(["appearance", "fontColor"], ap.fontColor)) +
          '<p class="g5d-hint">The plot-area border (box) is set per axis in the Axes tab.</p>', false);
    },
    tab_quantiles: function (ctx) {
      var self = this, st = ctx.style, Q = st.quantiles, multi = isMulti(ctx);
      if (ctx.kind === "quantcmp") {
        return this.section("Shown quantiles", this.row("Quantiles", this.check(["quantiles", "D10"], Q.D10, "D10") + this.check(["quantiles", "D50"], Q.D50, "D50") + this.check(["quantiles", "D90"], Q.D90, "D90")) +
          (refInfo(ctx) ? this.row("Reference batch", this.check(["quantiles", "refDelta"], Q.refDelta, "Show ΔD50 labels")) +
            this.row("Label decimals", this.select(["quantiles", "labelDecimals"], Q.labelDecimals, [[0, "0"], [1, "1"], [2, "2"], [3, "3"]], "num")) : ""));
      }
      var h = this.section("Characteristic quantiles",
        this.row("Show", this.check(["quantiles", "D10"], Q.D10, "D10") + this.check(["quantiles", "D50"], Q.D50, "D50") + this.check(["quantiles", "D90"], Q.D90, "D90")) +
        this.row("Marker style", this.select(["quantiles", "style"], Q.style, ctx.kind === "q3" ? [["lines", "Vertical lines"], ["points", "Points on the curve"], ["both", "Lines + points"]] : [["lines", "Vertical lines"], ["points", "Markers on the axis only"], ["both", "Lines + axis markers"]])) +
        (ctx.kind === "q3" ? this.row("Reference lines", this.check(["quantiles", "hLines"], Q.hLines, "Horizontal lines at the quantile percentages")) + this.row("Reference line colour", this.color(["quantiles", "hLineColor"], Q.hLineColor)) : "") +
        (multi ? "" : this.row("Marker colour", this.color(["quantiles", "color"], Q.color))) +
        this.row("Line width", this.range(["quantiles", "width"], Q.width, 0.3, 6, 0.1)) +
        this.row("Line style", this.select(["quantiles", "dash"], Q.dash, DASHES))) +
        this.section("Value labels",
          this.row("Labels", this.check(["quantiles", "labels"], Q.labels, "Show value labels")) +
          this.row("Label size", this.range(["quantiles", "labelSize"], Q.labelSize, 6, 24, 0.5)) +
          this.row("Label decimals", this.select(["quantiles", "labelDecimals"], Q.labelDecimals, [[0, "0"], [1, "1"], [2, "2"], [3, "3"]], "num")) +
          this.row("Vertical position", this.select(["quantiles", "labelPos"], Q.labelPos, [["top", "Top"], ["middle", "Middle"], ["bottom", "Bottom"]])) +
          this.row("Side of the line", this.select(["quantiles", "labelSide"], Q.labelSide, [["right", "Right"], ["left", "Left"]])) +
          '<div class="g5d-actions"><button type="button" class="g5g-btn" data-act="reset-labels">Reset dragged label positions</button></div>' +
          '<p class="g5d-hint">Labels can be dragged directly in the graph.</p>') +
        this.section("Custom percentiles (e.g. D25, D75, D95)",
          this.row("Percentiles [%]", '<input type="text" data-role="custom-q" value="' + esc((Q.custom || []).map(fmtQ).join(", ")) + '" placeholder="e.g. 25, 75, 95"> <button type="button" class="g5g-btn" data-act="custom-q">Apply</button>',
            "Computed in Python with the existing interpolate_quantile() and each dataset's interpolation mode. Values outside the data range are rejected, not extrapolated."));
      if (multi) {
        var rows = ctx.datasets.map(function (d) {
          var qs = Q.series[d.key] || (Q.series[d.key] = { show: true, color: "", dash: "" });
          return '<div class="g5d-lgrow"><span class="g5d-sw" style="background:' + esc(st.series[d.key].color) + '"></span><span class="g5d-lgname">' + esc(seriesName(ctx, d)) + "</span>" +
            self.check(["quantiles", "series", d.key, "show"], qs.show !== false, "show") +
            self.color(["quantiles", "series", d.key, "color"], qs.color || st.series[d.key].color) +
            self.select(["quantiles", "series", d.key, "dash"], qs.dash, [["", "default"]].concat(DASHES)) + "</div>";
        }).join("");
        h += this.section("Per batch", rows + '<p class="g5d-hint">By default quantile markers use the batch colour.</p>');
      }
      return h;
    },
    tab_annotations: function (ctx) {
      var self = this, st = ctx.style, cat = KIND_INFO[ctx.kind].x !== "size";
      var types = [["text", "Text label"], ["arrow", "Arrow with text (points to x, y)"], ["hline", "Horizontal reference line (y)"]];
      if (!cat) types = types.concat([["vline", "Vertical reference line (x)"], ["point", "Highlight point (x, y)"], ["xrange", "Highlight particle-size range (x … x2)"], ["region", "Shaded target region (x … x2, y … y2)"]]);
      var h = this.section("Add annotation",
        this.row("Type", '<select data-role="an-type">' + types.map(function (t) { return '<option value="' + t[0] + '">' + t[1] + "</option>"; }).join("") + "</select>") +
        this.row("Text", '<input type="text" data-role="an-text" placeholder="optional label">') +
        this.row("x / y", '<input type="text" data-role="an-x" placeholder="x (µm)" class="g5d-half"><input type="text" data-role="an-y" placeholder="y" class="g5d-half">') +
        this.row("x2 / y2", '<input type="text" data-role="an-x2" placeholder="x2 (µm)" class="g5d-half"><input type="text" data-role="an-y2" placeholder="y2" class="g5d-half">', "Coordinates in data units (µm, %, %/µm). For range/region types x … x2 (and y … y2).") +
        this.row("Colour", '<input type="color" data-role="an-color" value="#c0392b">') +
        '<div class="g5d-actions"><button type="button" class="g5g-btn g5g-btn-main" data-act="an-add">Add</button><button type="button" class="g5g-btn" data-act="an-frompin">Fill x/y from last pinned point</button></div>' +
        '<p class="g5d-hint">Annotations are drawings on top of the graph; they never change the dataset. Text and arrows can be dragged; lines, ranges and regions can be clicked and dragged.</p>');
      if (st.annotations.length) {
        var list = st.annotations.map(function (a, i) {
          var P = function (f) { return ["annotations", i, f]; };
          var coords = "";
          if (a.type !== "hline") coords += self.text(P("x"), fin(a.x) ? a.x : "", "x", "numstr2");
          if (a.type !== "vline" && a.type !== "xrange") coords += self.text(P("y"), fin(a.y) ? a.y : "", "y", "numstr2");
          if (a.type === "xrange" || a.type === "region") coords += self.text(P("x2"), fin(a.x2) ? a.x2 : "", "x2", "numstr2");
          if (a.type === "region") coords += self.text(P("y2"), fin(a.y2) ? a.y2 : "", "y2", "numstr2");
          return self.section(esc(a.type) + (a.text ? ": " + esc(a.text.slice(0, 30)) : ""),
            self.row("Text", self.text(P("text"), a.text, "")) +
            self.row("Coordinates", '<div class="g5d-coords">' + coords + "</div>") +
            self.row("Colour", self.color(P("color"), a.color)) +
            (a.type === "text" || a.type === "arrow" || a.text ? self.row("Font size", self.range(P("fontSize"), a.fontSize, 6, 40, 0.5)) : "") +
            (a.type !== "text" ? self.row("Line width", self.range(P("width"), a.width, 0.2, 10, 0.1)) : "") +
            (a.type === "hline" || a.type === "vline" ? self.row("Line style", self.select(P("dash"), a.dash, DASHES)) : "") +
            self.row("Opacity", self.range(P("opacity"), a.opacity, 0.02, 1, 0.02)) +
            '<div class="g5d-actions"><button type="button" class="g5g-btn" data-act="an-del" data-arg="' + i + '">Delete</button></div>', false);
        }).join("");
        h += '<div class="g5d-subhead">Existing annotations (' + st.annotations.length + ') <button type="button" class="g5g-mini" data-act="an-clear">Delete all</button></div>' + list;
      }
      return h;
    },
    tab_export: function (ctx) {
      var ex = ctx.style.export, dims = exportDims(ex);
      var dpiOpts = [[72, "72 dpi (screen)"], [150, "150 dpi"], [300, "300 dpi (print)"], [600, "600 dpi (publication)"], [1200, "1200 dpi"]];
      if (!dpiOpts.some(function (o) { return o[0] === ex.dpi; })) dpiOpts.push([ex.dpi, ex.dpi + " dpi"]);
      var pdfNote = G.caps.pdf_vector ? "PDF is created as vector graphics (cairosvg/svglib available)." : "Vector PDF converter not installed – PDF falls back to a high-resolution raster at the chosen dpi (pip install cairosvg for vector PDF).";
      return this.section("File",
        this.row("File name", this.text(["export", "filename"], ex.filename, safeName(graphTitle(ctx)))) +
        this.row("Format", this.select(["export", "format"], ex.format, [["png", "PNG (raster)"], ["svg", "SVG (editable vector)"], ["pdf", "PDF"], ["html", "Standalone interactive HTML"], ["csv", "CSV – plotting data"], ["json", "JSON – graph settings"]]))) +
        this.section("Size & resolution",
          this.row("Unit", this.select(["export", "unit"], ex.unit, [["cm", "cm"], ["in", "inch"], ["px", "pixels"]], "str", { rerender: true })) +
          this.row("Width", this.numIn(["export", "width"], ex.width, 1, ex.unit === "px" ? 16000 : 60, ex.unit === "px" ? 10 : 0.1, "num"), "", "") +
          this.row("Height", this.numIn(["export", "height"], ex.height, 1, ex.unit === "px" ? 16000 : 60, ex.unit === "px" ? 10 : 0.1, "num")) +
          this.row("Resolution", this.select(["export", "dpi"], ex.dpi, dpiOpts, "num", { rerender: true })) +
          '<p class="g5d-hint" data-role="dims">PNG output: ' + dims.pxW + " × " + dims.pxH + " px" + (ex.unit !== "px" ? " (" + (dims.inW * 2.54).toFixed(1) + " × " + (dims.inH * 2.54).toFixed(1) + " cm at " + dims.dpi + " dpi)" : "") + "</p>") +
        this.section("Content",
          this.row("Background", this.check(["export", "transparent"], ex.transparent, "Transparent (PNG/SVG)")) +
          this.row("Include", this.check(["export", "title"], ex.title, "Title") + this.check(["export", "legend"], ex.legend, "Legend") + this.check(["export", "annotations"], ex.annotations, "Annotations")) +
          this.row("View", this.select(["export", "view"], ex.view, [["current", "Current zoomed view"], ["full", "Complete graph (default ranges)"]]))) +
        '<div class="g5d-actions g5d-export"><button type="button" class="g5g-btn g5g-btn-main" data-act="do-export">Export</button>' +
        ["png", "svg", "pdf", "html", "csv", "json"].map(function (f) { return '<button type="button" class="g5g-btn" data-act="do-export" data-arg="' + f + '">' + f.toUpperCase() + "</button>"; }).join("") + "</div>" +
        '<p class="g5d-hint">' + esc(pdfNote) + " Exports always reflect the current customized appearance.</p>";
    },
    tab_presets: function (ctx) {
      var up = userPresets(), names = Object.keys(up);
      var builtin = Object.keys(PRESETS).map(function (k) {
        return '<button type="button" class="g5g-btn' + (ctx.style.preset === k ? " is-on" : "") + '" data-act="preset" data-arg="' + k + '">' + esc(PRESETS[k].label) + "</button>";
      }).join("");
      var users = names.length ? names.map(function (n) {
        return '<div class="g5d-lgrow"><span class="g5d-lgname">' + esc(n) + '</span><button type="button" class="g5g-mini" data-act="upreset" data-arg="' + esc(n) + '">Apply</button><button type="button" class="g5g-mini" data-act="upreset-del" data-arg="' + esc(n) + '">Delete</button></div>';
      }).join("") : '<p class="g5d-hint">No saved styles yet.</p>';
      var clip = lsGet(LS_CLIP, null);
      return this.section("Built-in presets", '<div class="g5d-btns">' + builtin + '</div><p class="g5d-hint">A preset changes formatting only (colours, fonts, lines, grid). Titles, names, ranges and annotations are kept, and every value stays editable afterwards.</p>') +
        this.section("Saved styles (this browser)", users +
          '<div class="g5d-actions"><input type="text" data-role="preset-name" placeholder="Name of new style"><button type="button" class="g5g-btn" data-act="save-preset">Save current style</button></div>') +
        this.section("Copy & apply formatting",
          '<div class="g5d-actions"><button type="button" class="g5g-btn" data-act="fmt-copy">Copy formatting</button><button type="button" class="g5g-btn" data-act="fmt-paste"' + (clip ? "" : " disabled") + '>Paste formatting</button><button type="button" class="g5g-btn" data-act="fmt-apply-all">Apply this formatting to all open graphs</button></div>') +
        this.section("Settings files (JSON)",
          '<div class="g5d-actions"><button type="button" class="g5g-btn" data-act="do-export" data-arg="json">Export settings (JSON)</button><label class="g5g-btn">Import settings (JSON)<input type="file" accept=".json,application/json" data-role="import-json" hidden></label></div>') +
        this.section("Reset",
          '<div class="g5d-actions"><select data-role="reset-cat">' + [["series", "Data series"], ["text", "Title & labels"], ["axes", "Axes"], ["legend", "Legend"], ["appearance", "Appearance"], ["quantiles", "Quantiles"], ["annotations", "Annotations"], ["export", "Export settings"]].map(function (o) { return '<option value="' + o[0] + '">' + o[1] + "</option>"; }).join("") +
          '</select><button type="button" class="g5g-btn" data-act="reset-cat-sel">Reset category</button><button type="button" class="g5g-btn" data-act="reset-all">Reset everything</button></div>');
    },

    act: async function (a, arg, btn) {
      var inst = this.inst, self = this;
      if (a === "close") { this.close(); return; }
      if (!inst) return;
      var st = inst.style, ctx = inst.ctx();
      var q = function (role) { return self.el.querySelector('[data-role="' + role + '"]'); };
      switch (a) {
        case "tab": this.tab = arg; this.el.querySelector(".g5d-body").scrollTop = 0; this.render(); return;
        case "ins": {
          var t = this.lastText;
          if (!t || !this.el.contains(t)) { toast("Click into a text field first."); return; }
          var s0 = t.selectionStart || t.value.length, s1 = t.selectionEnd || s0;
          var ins = arg, caret = s0 + ins.length;
          if (ins === "<sub></sub>" || ins === "<sup></sup>") { var sel = t.value.slice(s0, s1); ins = ins.slice(0, 5) + sel + ins.slice(5); caret = s0 + 5 + sel.length; }
          t.value = t.value.slice(0, s0) + ins + t.value.slice(s1);
          t.focus(); t.setSelectionRange(caret, caret);
          t.dispatchEvent(new Event("input", { bubbles: true }));
          return;
        }
        case "auto-text": st.text[arg] = null; break;
        case "same-color": st.series[arg].markerColor = ""; st.series[arg].markerLineColor = st.series[arg].markerLineColor && isMulti(ctx) ? st.series[arg].markerLineColor : ""; break;
        case "reset-series": {
          var d = inst.datasets.filter(function (z) { return z.key === arg; })[0];
          var defs = sanitizeStyle(ctx, null);
          if (d) { var keepName = st.series[arg].name; st.series[arg] = clone(defs.series[arg]); st.series[arg].name = keepName; }
          break;
        }
        case "fmt-all": {
          var src = st.series[q("fmt-src").value];
          inst.seriesKeys().forEach(function (k) {
            var s = st.series[k];
            ["width", "dash", "opacity", "showLines", "showMarkers", "markerSize", "symbol", "markerLineWidth", "barOpacity", "barLineWidth"].forEach(function (f) { s[f] = src[f]; });
          });
          toast("Line and marker formatting applied to all batches.");
          break;
        }
        case "lg-move": {
          var keys = inst.seriesKeys();
          var order = (st.legend.order || []).filter(function (k) { return keys.indexOf(k) >= 0; });
          keys.forEach(function (k) { if (order.indexOf(k) < 0) order.push(k); });
          var p = arg.split(":"), i = +p[0], j = i + (+p[1]);
          if (j < 0 || j >= order.length) return;
          var tmp = order[i]; order[i] = order[j]; order[j] = tmp;
          st.legend.order = order;
          break;
        }
        case "zoom-to-range": {
          var fl = inst.plot._fullLayout, axk = arg === "x" ? "xaxis" : "yaxis";
          if (!fl || !fl[axk]) return;
          var r = fl[axk].range.slice();
          if (fl[axk].type === "log") r = [Math.pow(10, r[0]), Math.pow(10, r[1])];
          st.axes[arg].auto = false; st.axes[arg].min = String(+r[0].toPrecision(6)); st.axes[arg].max = String(+r[1].toPrecision(6));
          break;
        }
        case "reset-labels": st.quantiles.labelOffsets = {}; break;
        case "custom-q": {
          var vals = q("custom-q").value.split(/[,;\s]+/).filter(Boolean).map(function (v) { return num(v, NaN); });
          var bad = vals.filter(function (v) { return !(v > 0 && v < 100); });
          if (bad.length) { toast("Percentiles must be between 0 and 100 (exclusive).", true); return; }
          st.quantiles.custom = Array.from(new Set(vals)).slice(0, 12);
          inst.styleChanged({ drawer: true });
          await inst.ensureCustomQuantiles();
          this.render();
          return;
        }
        case "an-add": {
          var type = q("an-type").value;
          var a0 = sanitizeAnnotation({ type: type, text: q("an-text").value, x: num(q("an-x").value, null), y: num(q("an-y").value, null), x2: num(q("an-x2").value, null), y2: num(q("an-y2").value, null), color: q("an-color").value, width: type === "point" ? 2.5 : 1.5 });
          var need = { text: ["x", "y"], arrow: ["x", "y"], hline: ["y"], vline: ["x"], point: ["x", "y"], xrange: ["x", "x2"], region: ["x", "x2", "y", "y2"] }[type];
          var miss = need.filter(function (f) { return !fin(a0[f]); });
          if (miss.length) { toast("Please enter: " + miss.join(", "), true); return; }
          if ((type === "text") && !a0.text) { toast("Please enter a text.", true); return; }
          st.annotations.push(a0);
          toast("Annotation added.");
          break;
        }
        case "an-frompin": {
          var last = inst.state.pins[inst.state.pins.length - 1];
          if (!last) { toast("No pinned point yet – click a point in the graph first.", true); return; }
          q("an-x").value = last.px; q("an-y").value = last.py;
          return;
        }
        case "an-del": st.annotations.splice(+arg, 1); break;
        case "an-clear": {
          inst.flushCommit();
          st.annotations = [];
          inst.styleChanged({ drawer: true }); inst.commit(); this.render();
          toast("All annotations deleted.", false, { label: "Undo", fn: function () { inst.undo(); } });
          return;
        }
        case "open-insp": inst.state.inspector = true; inst.inspEl.classList.remove("hidden"); inst.renderInspector(); inst.updateToolbar(); inst.root.scrollIntoView({ behavior: "smooth", block: "nearest" }); return;
        case "do-export": {
          btn.disabled = true;
          try { await exportGraph(inst, arg || st.export.format); } finally { btn.disabled = false; }
          return;
        }
        case "preset": applyPreset(st, arg, ctx); toast("Preset “" + PRESETS[arg].label + "” applied – all values remain editable."); break;
        case "upreset": applyFormat(st, userPresets()[arg], ctx); toast("Style “" + arg + "” applied."); break;
        case "upreset-del": { var ups = userPresets(); delete ups[arg]; lsSet(LS_PRESETS, ups); this.render(); return; }
        case "save-preset": {
          var nm = (q("preset-name").value || "").trim();
          if (!nm) { toast("Enter a name for the style.", true); return; }
          savePreset(nm, extractFormat(st, ctx)); toast("Style “" + nm + "” saved."); this.render(); return;
        }
        case "fmt-copy": lsSet(LS_CLIP, extractFormat(st, ctx)); toast("Formatting copied – open another graph and choose “Paste formatting”."); this.render(); return;
        case "fmt-paste": { var c = lsGet(LS_CLIP, null); if (!c) return; applyFormat(st, c, ctx); toast("Formatting pasted."); break; }
        case "fmt-apply-all": {
          var f = extractFormat(st, ctx), n = 0;
          registry.forEach(function (g) { if (g === inst || !g.root.isConnected) return; applyFormat(g.style, f, g.ctx()); g.styleChanged(); n++; });
          toast("Formatting applied to " + n + " other open graph(s).");
          return;
        }
        case "reset-cat": inst.resetUndoable(arg, "Settings of this tab reset."); return;
        case "reset-cat-sel": inst.resetUndoable(q("reset-cat").value, "Category reset."); return;
        case "reset-all": inst.resetUndoable(null, "All settings of this graph reset."); return;
        default: return;
      }
      inst.styleChanged({ drawer: true });
      this.render();
    }
  };
  // Import of settings files is handled through the hidden file input in the Presets tab
  document.addEventListener("change", function (e) {
    var t = e.target;
    if (!t.matches || !t.matches('input[data-role="import-json"]') || !Drawer.inst) return;
    var file = t.files && t.files[0];
    t.value = "";
    if (!file) return;
    var reader = new FileReader();
    reader.onload = function () {
      try {
        var what = importSettings(Drawer.inst, JSON.parse(String(reader.result || "")));
        Drawer.inst.styleChanged({ drawer: true });
        Drawer.inst.ensureCustomQuantiles();
        Drawer.render();
        toast("Imported " + what + ".");
      } catch (err) { toast("Import failed: " + err.message, true); }
    };
    reader.readAsText(file);
  });
  // annotation coordinate fields accept empty input (= keep) or numbers
  var _origOnInput = Drawer.onInput;
  Drawer.onInput = function (e, isChange) {
    var t = e.target;
    if (t.hasAttribute && t.hasAttribute("data-b")) {
      var b = this.binds[+t.getAttribute("data-b")];
      if (b && b.type === "numstr2") {
        var v = num(t.value, NaN);
        if (!isFinite(v)) return;
        setPath(this.inst.style, b.path, v);
        this.inst.styleChanged({ drawer: false });
        return;
      }
    }
    return _origOnInput.call(this, e, isChange);
  };
  G.Drawer = Drawer;

  /* ------------------------------------------------------------------------
   * Public API
   * ---------------------------------------------------------------------- */
  function cleanup() { registry.forEach(function (g) { if (!g.root.isConnected) g.destroy(); }); }

  G.mount = function (slot, spec) {
    if (!G.available() || !slot || !spec) return null;
    cleanup();
    var g = registry.get(spec.id);
    if (g && g.slot === slot && g.root.isConnected) { g.setData(spec); return g; }
    if (g) g.destroy();
    g = new Graph(slot, spec);
    registry.set(spec.id, g);
    return g;
  };
  G.unmountWithin = function (el) { registry.forEach(function (g) { if (!el || el.contains(g.root) || !g.root.isConnected) g.destroy(); }); };
  G.resizeWithin = function (el) { registry.forEach(function (g) { if (el.contains(g.root)) g.onResize(); }); };
  G.get = function (id) { return registry.get(id) || null; };
  G.count = function () { return registry.size; };

  // Renders customized PNG + SVG for each spec (stored settings, export size/dpi of each graph)
  G.renderCustomFiles = async function (specs, prefix) {
    prefix = prefix || "customized/";
    var files = [], settings = {}, errors = [];
    for (var i = 0; i < specs.length; i++) {
      var spec = specs[i];
      try {
        var inst = registry.get(spec.id), ctx;
        if (inst && inst.root.isConnected) ctx = inst.ctx();
        else {
          ctx = { id: spec.id, kind: spec.kind, datasets: spec.datasets, extra: spec.extra || null, state: null, qcache: new Map() };
          ctx.style = sanitizeStyle(ctx, STYLES[spec.id]);
          await fillCustomQuantiles(ctx);
        }
        var r = await renderImages(ctx, inst && inst.root.isConnected ? inst : null, true, true);
        var stem = prefix + (spec.file || safeName(spec.id));
        files.push({ name: stem + ".png", b64: b64FromBytes(r.png) });
        files.push({ name: stem + ".svg", text: r.svg });
        settings[spec.id] = ctx.style;
      } catch (err) { errors.push(spec.id + ": " + (err && err.message ? err.message : err)); }
    }
    files.push({ name: prefix + "graph_settings.json", text: JSON.stringify({ schema: SCHEMA + "-bundle", v: SCHEMA_VERSION, exported_at: new Date().toISOString(), graphs: settings }, null, 2) });
    files.push({ name: prefix + "README.txt", text: "Customized interactive graphs exported from the Group 5 Powder Characterization Tool.\r\n" +
      "PNG files carry their print resolution (pHYs). SVG files are editable vector graphics.\r\n" +
      "Each graph uses the size/resolution configured in its Export tab. graph_settings.json holds the appearance settings (no data).\r\n" +
      "The original Matplotlib report images are kept unchanged in the archive root.\r\n" });
    if (errors.length) toast("Some graphs could not be rendered: " + errors.join("; "), true);
    return files;
  };

  G.init = async function () {
    if (!G.available()) return;
    try {
      var r = await fetch("/api/capabilities");
      var c = await r.json();
      if (c && c.ok) G.caps = c;
    } catch (_e) { /* offline server unreachable: keep defaults */ }
  };

  G._internals = { sanitizeStyle: sanitizeStyle, applyPreset: applyPreset, extractFormat: extractFormat, applyFormat: applyFormat, exportDims: exportDims, pngSetDpi: pngSetDpi, dataCsv: dataCsv, registry: registry, STYLES: function () { return STYLES; } };
})();
