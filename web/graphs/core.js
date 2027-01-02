// ===== INTERACTIVE GRAPHS 1/9: BASICS =====
// WHAT: Colours, help texts and small tools for all graph files.
// USED BY: all other files in web/graphs/ (through the shared object G5).
// IMPORTANT: Nothing pharmaceutical is calculated here; the numbers come finished from Python.
/* =============================================================================
 * Group 5 — Interactive graphs, part 1 of 9: Shared basics (core.js)
 *
 * Creates the two global objects, then defines the constants (colour palettes, marker
 * and font lists, help texts, graph kinds) and the small utility functions (formatting,
 * browser storage, CSV, download, toast message, POST request).
 *
 * Offline: uses the locally served /vendor/plotly.min.js only.
 * Layers: (1) numerical data from the Python backend (unrounded JSON),
 *         (2) figure building from data + style (pure functions),
 *         (3) Plotly rendering & interaction, (4) style persistence,
 *         (5) data inspection & Q3 queries, (6) export.
 * Visual settings never modify the experimental datasets.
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

  // Public object: the functions app.js may call (filled by the graph files)
  window.G5Graphs = {};
  // Internal object: functions and values the graph files share with each other
  window.G5 = {};

  // Keys under which settings are saved in the browser storage (localStorage)
  const LS_STYLES = "g5.graphs.styles.v1";
  const LS_PRESETS = "g5.graphs.presets.v1";
  const LS_PREFS = "g5.graphs.prefs.v1";
  const LS_CLIP = "g5.graphs.clipboard.v1";
  // Name and version written into exported settings files
  const SCHEMA = "g5-graph-style";
  const SCHEMA_VERSION = 1;
  const FONT_DEFAULT = "-apple-system, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif";
  const ORIGINAL_Q_COLOR = "#4b3f63";
  // ===== COLOUR PALETTES, SYMBOLS AND TEXTS =====
  // Colour palettes: ten colours each, one per batch
  const COMPARE_COLORS = [
    "#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948", "#52514e", "#8c8b85"
  ];
  const OKABE_ITO = [
    "#0072B2", "#E69F00", "#009E73", "#CC79A7", "#56B4E9", "#D55E00", "#F0E442", "#000000", "#999999", "#882255"
  ];
  // Default for multi-batch graphs: Okabe-Ito (distinguishable with colour-vision deficiencies);
  // the low-contrast yellow is moved to the end so it only appears with 10 batches.
  const MULTI_DEFAULT = [
    "#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#56B4E9", "#000000", "#882255", "#999999", "#F0E442"
  ];
  const PUBLICATION = [
    "#000000", "#c0392b", "#1f5fa8", "#2e8b57", "#7b3f9e", "#8c564b", "#d4a017", "#5f6b6d", "#e377c2", "#17becf"
  ];
  const DARK = [
    "#58c4f6", "#ff8f6b", "#6fdc8c", "#f6c344", "#d7a6ff", "#ff6b9a", "#4dd0c4", "#ff5c5c", "#cfcfcf", "#9ecbff"
  ];
  // Black & white preset: grey shades, line patterns and marker shapes tell the batches apart
  const BW_LINES = [
    "#000000", "#3a3a3a", "#000000", "#5a5a5a", "#000000", "#3a3a3a", "#000000", "#5a5a5a", "#000000", "#3a3a3a"
  ];
  const BW_FILLS = [
    "#2b2b2b", "#8a8a8a", "#c8c8c8", "#565656", "#adadad", "#e0e0e0", "#404040", "#9c9c9c", "#d4d4d4", "#6b6b6b"
  ];
  const BW_DASHES = [
    "solid", "dash", "dot", "dashdot", "longdash", "solid", "dash", "dot", "dashdot", "longdash"
  ];
  const BW_SYMBOLS = [
    "circle", "square", "triangle-up", "diamond", "x",
    "circle-open", "square-open", "triangle-up-open", "diamond-open", "cross"
  ];

  // Choices offered in the Edit Graph drawer: [value used by Plotly, text shown to the user]
  const SYMBOLS = [
    ["circle", "Circle"], ["square", "Square"], ["triangle-up", "Triangle up"], ["triangle-down", "Triangle down"],
    ["triangle-left", "Triangle left"], ["triangle-right", "Triangle right"], ["diamond", "Diamond"],
    ["cross", "Cross (+)"], ["x", "Cross (×)"], ["star", "Star"], ["hexagon", "Hexagon"], ["pentagon", "Pentagon"],
    ["circle-open", "Circle (open)"], ["square-open", "Square (open)"], ["diamond-open", "Diamond (open)"],
    ["triangle-up-open", "Triangle (open)"]
  ];
  const DASHES = [
    ["solid", "Solid"], ["dash", "Dashed"], ["dot", "Dotted"], ["dashdot", "Dash-dotted"], ["longdash", "Long dash"]
  ];
  const FONTS = [
    [FONT_DEFAULT, "System sans-serif (app default)"], ["Arial, Helvetica, sans-serif", "Arial"],
    ["Helvetica, Arial, sans-serif", "Helvetica"], ["Calibri, Carlito, sans-serif", "Calibri"],
    ["Verdana, sans-serif", "Verdana"], ["'DejaVu Sans', Verdana, sans-serif", "DejaVu Sans"],
    ["'Times New Roman', Times, serif", "Times New Roman"], ["Georgia, serif", "Georgia"],
    ["'Courier New', Courier, monospace", "Courier New"]
  ];
  // Characters and markup offered as insert buttons next to text fields
  const SPECIAL_CHARS = [
    "µ", "Δ", "₃", "³", "²", "₁", "₀", "₅", "₉", "⁻", "°", "±", "·", "×", "≤", "≥", "α", "ρ", "σ",
    "<sub></sub>", "<sup></sup>"
  ];

  // Short reading aids for the box "How to read this graph" below every graph.
  // Short reading guides shown in the "How to read this graph" box below each graph
  const READ_HELP = {
    q3: [
      "Each marker is one sieve: Q₃(x) is the mass percentage of the sample that is <b>smaller</b> " +
        "than the aperture x.",
      "The curve rises from fine (left) to coarse (right). A steep section means that much of the mass " +
        "lies in that size range.",
      "D10 / D50 / D90 are the particle sizes below which 10 / 50 / 90 % of the mass lie – where the curve " +
        "crosses 10 / 50 / 90 %.",
      "The dashed segment closes the curve at the assumed upper boundary x<sub>max</sub> (Q₃ = 100 %); " +
        "it is not a measurement.",
      "Use <b>Read values</b> in the toolbar: move the mouse over the graph to see Q₃ at any size, click to " +
        "keep it, or type a size or percentage below the graph (interpolated, never extrapolated)."
    ],
    q3d: [
      "Each bar is one sieve class (between two neighbouring apertures). Its height is the density " +
        "q₃ = ΔQ₃ / Δx in % per µm.",
      "The highest bar marks the most frequent size range (mode); a narrow peak means a narrow size distribution.",
      "On a linear axis the bar <b>area</b> equals the mass share ΔQ₃ of the class.",
      "Vertical lines mark D10 / D50 / D90 taken from the cumulative curve Q₃."
    ],
    q3dmulti: [
      "Each bar is one sieve class; its height is the density q₃ = ΔQ₃ / Δx in % per µm.",
      "All batches use identical axes: compare where each peak lies (coarser = further right) and how wide " +
        "it is (broader = less uniform).",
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
      "Each curve shows ΔQ₃(x) = Q₃(batch) − Q₃(reference) in percentage points (pp) at the sieve apertures " +
        "of both batches.",
      "Above zero: the batch has <b>more</b> mass below x – it is finer at this size. Below zero: it is coarser.",
      "The zero line is the reference batch. The further a curve lies from zero, the larger the difference " +
        "in that size range.",
      "Dashed parts lie between the coarsest sieve and the assumed upper boundary x<sub>max</sub> – not measured.",
      "Values between measured apertures are interpolated with each batch's own method (the same as for " +
        "D10/D50/D90); nothing is extrapolated."
    ],
    flow: [
      "One panel per flow parameter. The shaded green zone up to the dotted line labelled 'good ≤ …' is good " +
        "flow or better (Ph. Eur. 2.9.36).",
      "For Carr index, Hausner ratio and angle of repose, <b>lower</b> values mean better flow – bars inside " +
        "the green zone flow well.",
      "Hover over a bar for the Ph. Eur. rating; click it to pin the details."
    ]
  };

  // Value types that occur in each graph kind (shown as a key below the graph, 2f)
  const VALUE_TYPES = {
    measured: ["Measured", "experimental sieve aperture"],
    calculated: ["Calculated", "derived from measured masses"],
    calcflow: ["Calculated", "derived from measured volumes / cone dimensions"],
    interpolated: ["Interpolated", "D-values and read-outs between data points"],
    assumed: ["Assumed", "upper boundary x<sub>max</sub>, not measured"],
    definition: ["Definition", "collecting pan: 0 µm, Q₃ = 0 %"],
    difference: ["Difference", "Q₃(batch) − Q₃(reference), in percentage points"]
  };

  // ===== KINDS OF GRAPHS =====
  // q3 = cumulative curve, q3d = density, q3dmulti/dq3grouped = comparison, quantcmp = D values,
  // q3diff = difference from the reference, flow = flowability.
  // What each graph kind is called and which features (quantiles, bars, value queries) it has
  const KIND_INFO = {
    q3: {
      label: "Cumulative distribution Q₃", x: "size", y: "value",
      quantiles: true, hLines: true, query: true, bars: false
    },
    q3d: { label: "Density distribution q₃", x: "size", y: "value", quantiles: true, bars: true },
    q3dmulti: {
      label: "Density distribution q₃ (multi-batch)", x: "size", y: "value", quantiles: true, bars: true,
      barModes: [["panels", "One panel per batch (shared axes)"], ["overlay", "Overlaid (same axes, transparent)"]]
    },
    dq3grouped: {
      label: "Mass share per class ΔQ₃", x: "category", y: "value", bars: true,
      barModes: [["group", "Grouped bars side by side"], ["overlay", "Overlaid bars (transparent)"]]
    },
    quantcmp: { label: "Quantile comparison", x: "size", y: "category", quantiles: false },
    q3diff: { label: "Difference to reference ΔQ₃", x: "size", y: "value", quantiles: false, bars: false },
    flow: { label: "Flowability comparison", x: "multi", y: "category", bars: true }
  };

  // ===== SMALL TOOLS =====
  /* ------------------------------------------------------------------------
   * Small utilities
   * ---------------------------------------------------------------------- */
  // True for a plain object ({...}); false for null, arrays and simple values
  function isObj(value) {
    return value !== null && typeof value === "object" && !Array.isArray(value);
  }

  // Makes an independent deep copy of a JSON-like value
  function clone(value) {
    return value === undefined ? undefined : JSON.parse(JSON.stringify(value));
  }

  // Makes text safe to insert into HTML (replaces & < > " ')
  function esc(value) {
    return String(value == null ? "" : value).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }

  // Escaped text that still allows the scientific markup Plotly understands: <sub>, <sup>, <b>, <i>, <br>
  function rich(value) {
    return esc(value).replace(/&lt;(\/?)(sub|sup|b|i|br)\s*\/?&gt;/gi, function (_match, slash, tag) {
      return "<" + slash + tag.toLowerCase() + ">";
    });
  }

  // Text safe inside a Plotly hovertemplate literal
  function hv(value) {
    return rich(value).replace(/%\{/g, "% {");
  }

  // True for a real, finite number (not NaN, not Infinity, not a string)
  function fin(value) {
    return typeof value === "number" && isFinite(value);
  }

  // Converts a value to a number (a decimal comma is accepted); returns the fallback if that fails
  function num(value, fallback) {
    const n = typeof value === "number" ? value : parseFloat(String(value).replace(",", "."));
    return isFinite(n) ? n : fallback;
  }

  // Limits a value to the range from low to high
  function clamp(value, low, high) {
    return Math.max(low, Math.min(high, value));
  }

  // Formats a number with the given decimals (very large or very small numbers in exponent notation)
  function fmt(value, decimals) {
    if (!fin(value)) {
      return value == null ? "—" : String(value);
    }
    const abs = Math.abs(value);
    if (abs !== 0 && (abs >= 1e9 || abs < Math.pow(10, -Math.max(decimals, 1)) / 2)) {
      return value.toExponential(Math.max(decimals, 2));
    }
    return value.toFixed(decimals);
  }

  // Formats a quantile percentage without trailing zeros (for example 50 or 12.5)
  function fmtQ(q) {
    return String(+q.toFixed(6));
  }

  // Logarithm to base 10
  function log10(value) {
    return Math.log(value) / Math.LN10;
  }

  // Turns a hex colour (#rgb or #rrggbb) into "rgba(r,g,b,alpha)"; other colour texts are returned unchanged
  function hexToRgba(hex, alpha) {
    const text = String(hex || "").trim();
    const match = /^#([0-9a-f]{3}|[0-9a-f]{6})$/i.exec(text);
    if (!match) {
      return text || "rgba(0,0,0," + alpha + ")";
    }
    let digits = match[1];
    if (digits.length === 3) {
      digits = digits[0] + digits[0] + digits[1] + digits[1] + digits[2] + digits[2];
    }
    const red = parseInt(digits.slice(0, 2), 16);
    const green = parseInt(digits.slice(2, 4), 16);
    const blue = parseInt(digits.slice(4, 6), 16);
    return "rgba(" + red + "," + green + "," + blue + "," + alpha + ")";
  }

  // True if the text is a hex colour (#rgb or #rrggbb)
  function isHex(color) {
    return /^#([0-9a-f]{3}|[0-9a-f]{6})$/i.test(String(color || ""));
  }

  // Turns any text into a safe file name (letters, digits, _ . - only)
  function safeName(text) {
    return String(text || "graph").replace(/[^A-Za-z0-9_.-]+/g, "_").replace(/^_+|_+$/g, "") || "graph";
  }

  // Reads a stored setting from the browser (localStorage).
  // Reads a saved value from the browser storage; returns the fallback if nothing usable is stored
  function lsGet(key, fallback) {
    try {
      const stored = window.localStorage.getItem(key);
      return stored ? JSON.parse(stored) : fallback;
    } catch (_e) {
      return fallback;
    }
  }

  // Saves a value in the browser storage; returns false if that is not possible (storage full or disabled)
  function lsSet(key, value) {
    try {
      window.localStorage.setItem(key, JSON.stringify(value));
      return true;
    } catch (_e) {
      return false;
    }
  }

  // Returns a version of fn that only runs after it has not been called for `ms` milliseconds
  function debounce(fn, ms) {
    let timer = null;
    return function () {
      const args = arguments;
      const self = this;
      clearTimeout(timer);
      timer = setTimeout(function () {
        fn.apply(self, args);
      }, ms);
    };
  }

  // Creates a short random id (used for annotations)
  function uid() {
    return "a" + Date.now().toString(36) + Math.floor(Math.random() * 1e6).toString(36);
  }

  // Formats one value as a CSV cell (quoted if it contains a quote, comma, semicolon or line break)
  function csvCell(value) {
    let text;
    if (value == null) {
      text = "";
    } else if (typeof value === "number") {
      text = isFinite(value) ? String(value) : "";
    } else {
      text = String(value);
    }
    return /[",\n\r;]/.test(text) ? '"' + text.replace(/"/g, '""') + '"' : text;
  }

  // Turns a list of rows (each a list of values) into CSV text
  function toCsv(rows) {
    return rows.map(function (row) {
      return row.map(csvCell).join(",");
    }).join("\r\n") + "\r\n";
  }

  // Encodes bytes (Uint8Array) as base64 text
  function b64FromBytes(bytes) {
    let binary = "";
    const chunk = 0x8000;
    for (let i = 0; i < bytes.length; i += chunk) {
      binary += String.fromCharCode.apply(null, bytes.subarray(i, i + chunk));
    }
    return btoa(binary);
  }

  // Decodes base64 text into bytes (Uint8Array)
  function bytesFromB64(b64) {
    const binary = atob(b64);
    const out = new Uint8Array(binary.length);
    for (let i = 0; i < binary.length; i++) {
      out[i] = binary.charCodeAt(i);
    }
    return out;
  }

  // Lets the browser save a Blob as a file with the given name
  function downloadBlob(blob, filename) {
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(function () {
      URL.revokeObjectURL(url);
    }, 2000);
  }

  // Short message at the bottom of the page.
  // Shows a short message at the edge of the page (red if isErr is true).
  // action (optional): { label: "Undo", fn: function () {...} } adds a button to the message
  function toast(msg, isErr, action) {
    let host = document.getElementById("g5g-toasts");
    if (!host) {
      host = document.createElement("div");
      host.id = "g5g-toasts";
      document.body.appendChild(host);
    }
    const box = document.createElement("div");
    box.className = "g5g-toast" + (isErr ? " g5g-toast-err" : "");
    const span = document.createElement("span");
    span.textContent = msg;
    box.appendChild(span);
    if (action && typeof action.fn === "function") {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "g5g-toast-act";
      button.textContent = action.label || "Undo";
      button.addEventListener("click", function () {
        box.remove();
        action.fn();
      });
      box.appendChild(button);
    }
    host.appendChild(box);
    const stay = action ? 8000 : (isErr ? 6500 : 3200);
    setTimeout(function () {
      box.classList.add("g5g-toast-out");
    }, stay);
    setTimeout(function () {
      box.remove();
    }, stay + 700);
  }
  G5Graphs.toast = toast;

  // Request to Python, e.g. /api/graph_query.
  // Sends data as JSON to the local server and returns the answer; throws an Error with a readable message
  async function postJson(url, payload) {
    const resp = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload || {})
    });
    let data;
    try {
      data = await resp.json();
    } catch (_e) {
      throw new Error("Server returned an unreadable response (HTTP " + resp.status + ").");
    }
    if (!data || data.ok === false) {
      throw new Error((data && data.error) || ("Request failed (HTTP " + resp.status + ")."));
    }
    return data;
  }

  // Copies text to the clipboard (with a fallback for browsers without the clipboard API); true on success
  async function copyText(text) {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch (_e) {
      const field = document.createElement("textarea");
      field.value = text;
      field.style.position = "fixed";
      field.style.opacity = "0";
      document.body.appendChild(field);
      field.select();
      let ok = false;
      try {
        ok = document.execCommand("copy");
      } catch (_e2) {
        ok = false;
      }
      field.remove();
      return ok;
    }
  }

  // True if the Plotly library was loaded, so interactive graphs can be shown
  G5Graphs.available = function () {
    return !window.__G5_PLOTLY_MISSING && typeof window.Plotly === "object" &&
      typeof window.Plotly.react === "function";
  };
  // Export abilities of the server (replaced by the answer of /api/capabilities in G5Graphs.init)
  G5Graphs.caps = { pdf_vector: false, pdf_raster: true };

  // Shared with the other graph files (they use these names as G5.name)
  G5.LS_STYLES = LS_STYLES;
  G5.LS_PRESETS = LS_PRESETS;
  G5.LS_PREFS = LS_PREFS;
  G5.LS_CLIP = LS_CLIP;
  G5.SCHEMA = SCHEMA;
  G5.SCHEMA_VERSION = SCHEMA_VERSION;
  G5.FONT_DEFAULT = FONT_DEFAULT;
  G5.ORIGINAL_Q_COLOR = ORIGINAL_Q_COLOR;
  G5.COMPARE_COLORS = COMPARE_COLORS;
  G5.OKABE_ITO = OKABE_ITO;
  G5.MULTI_DEFAULT = MULTI_DEFAULT;
  G5.PUBLICATION = PUBLICATION;
  G5.DARK = DARK;
  G5.BW_LINES = BW_LINES;
  G5.BW_FILLS = BW_FILLS;
  G5.BW_DASHES = BW_DASHES;
  G5.BW_SYMBOLS = BW_SYMBOLS;
  G5.SYMBOLS = SYMBOLS;
  G5.DASHES = DASHES;
  G5.FONTS = FONTS;
  G5.SPECIAL_CHARS = SPECIAL_CHARS;
  G5.READ_HELP = READ_HELP;
  G5.VALUE_TYPES = VALUE_TYPES;
  G5.KIND_INFO = KIND_INFO;
  G5.isObj = isObj;
  G5.clone = clone;
  G5.esc = esc;
  G5.rich = rich;
  G5.hv = hv;
  G5.fin = fin;
  G5.num = num;
  G5.clamp = clamp;
  G5.fmt = fmt;
  G5.fmtQ = fmtQ;
  G5.log10 = log10;
  G5.hexToRgba = hexToRgba;
  G5.isHex = isHex;
  G5.safeName = safeName;
  G5.lsGet = lsGet;
  G5.lsSet = lsSet;
  G5.debounce = debounce;
  G5.uid = uid;
  G5.toCsv = toCsv;
  G5.b64FromBytes = b64FromBytes;
  G5.bytesFromB64 = bytesFromB64;
  G5.downloadBlob = downloadBlob;
  G5.toast = toast;
  G5.postJson = postJson;
  G5.copyText = copyText;
})();
