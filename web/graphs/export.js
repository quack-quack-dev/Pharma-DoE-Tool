// ===== INTERACTIVE GRAPHS 7/9: SAVE GRAPHS =====
// WHAT: Saves graphs as PNG, SVG, PDF, HTML, CSV or settings file (JSON).
// USED BY: drawer.js (tab Export) and api.js (ZIP with your own graphs).
// MAIN FUNCTIONS: exportGraph(), renderImages(), dataCsv().
/* =============================================================================
 * Group 5 — Interactive graphs, part 7 of 9: Export (export.js)
 *
 * Custom percentile computation and everything needed to export a graph: PNG resolution
 * (dpi), image rendering, data CSV, settings file, standalone HTML, settings import.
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
   * Custom percentile computation (shared by live graphs and ZIP rendering)
   * ---------------------------------------------------------------------- */

  // Describes one dataset for the server's /api/graph_query request.
  function queryItem(dataset) {
    return { key: dataset.key, x: dataset.grid.x, q3: dataset.grid.q3, mode: dataset.interpolation_mode };
  }

  // Lets Python calculate your own percentiles (e.g. D25).
  // Asks the server for the custom percentiles (for example D25) that are not in ctx.qcache yet.
  async function fillCustomQuantiles(ctx) {
    const quantileStyle = ctx.style.quantiles;
    if (!G5.KIND_INFO[ctx.kind].quantiles || !(quantileStyle.custom || []).length) {
      return;
    }
    for (let i = 0; i < quantileStyle.custom.length; i++) {
      const percent = quantileStyle.custom[i];
      const need = ctx.datasets.filter(function (dataset) {
        return !ctx.qcache.has(dataset.signature + "|" + percent);
      });
      if (!need.length) {
        continue;
      }
      try {
        const data = await G5.postJson("/api/graph_query", {
          query: { type: "percent", value: percent },
          items: need.map(queryItem)
        });
        data.results.forEach(function (result) {
          const dataset = need.filter(function (candidate) {
            return candidate.key === result.key;
          })[0];
          if (dataset) {
            ctx.qcache.set(dataset.signature + "|" + percent, result);
          }
        });
      } catch (_e) { /* reported in the live graph */ }
    }
  }

  /* ------------------------------------------------------------------------
   * Export helpers
   * ---------------------------------------------------------------------- */

  // Lookup table for the CRC-32 checksum that every PNG chunk carries (built once when the file loads).
  const CRC_TABLE = (function () {
    const table = new Uint32Array(256);
    for (let n = 0; n < 256; n++) {
      let c = n;
      for (let k = 0; k < 8; k++) {
        c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
      }
      table[n] = c >>> 0;
    }
    return table;
  })();

  // CRC-32 checksum of a byte array (the checksum used inside PNG files).
  function crc32(bytes) {
    let c = 0xffffffff;
    for (let i = 0; i < bytes.length; i++) {
      c = CRC_TABLE[(c ^ bytes[i]) & 0xff] ^ (c >>> 8);
    }
    return (c ^ 0xffffffff) >>> 0;
  }

  // Builds the 21-byte pHYs chunk of a PNG: length, name, pixels per metre in x and y, unit, checksum.
  function physChunk(dpi) {
    const pixelsPerMetre = Math.round(dpi / 0.0254);   // 1 inch = 0.0254 m
    const chunk = new Uint8Array(21);
    const chunkView = new DataView(chunk.buffer);
    chunkView.setUint32(0, 9);
    chunk.set([112, 72, 89, 115], 4); // "pHYs"
    chunkView.setUint32(8, pixelsPerMetre);
    chunkView.setUint32(12, pixelsPerMetre);
    chunk[16] = 1;
    chunkView.setUint32(17, crc32(chunk.subarray(4, 17)));
    return chunk;
  }

  // Writes the resolution into the PNG file so that it is printed in the right size.
  // Writes the physical resolution (pHYs chunk) so 300/600 dpi PNGs print at the intended size.
  function pngSetDpi(bytes, dpi) {
    const signature = [137, 80, 78, 71, 13, 10, 26, 10];
    for (let s = 0; s < 8; s++) {
      if (bytes[s] !== signature[s]) {
        return bytes;
      }
    }
    const chunk = physChunk(dpi);
    let pos = 8;
    const parts = [];
    const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    let inserted = false;
    while (pos + 8 <= bytes.length) {
      const len = view.getUint32(pos);
      const type = String.fromCharCode(bytes[pos + 4], bytes[pos + 5], bytes[pos + 6], bytes[pos + 7]);
      const end = pos + 12 + len;
      if (type !== "pHYs") {
        parts.push(bytes.subarray(pos, end));
      }
      if (type === "IHDR" && !inserted) {
        parts.push(chunk);
        inserted = true;
      }
      pos = end;
      if (type === "IEND") {
        break;
      }
    }
    const total = 8 + parts.reduce(function (sum, part) {
      return sum + part.length;
    }, 0);
    const result = new Uint8Array(total);
    result.set(signature, 0);
    let offset = 8;
    parts.forEach(function (part) {
      result.set(part, offset);
      offset += part.length;
    });
    return result;
  }

  // Works out the export size: layout size in CSS pixels, scale factor, final pixels, inches and dpi.
  function exportDims(ex) {
    const dpi = G5.clamp(G5.num(ex.dpi, 300), 36, 1200);
    if (ex.unit === "px") {
      const w = G5.clamp(Math.round(G5.num(ex.width, 1600)), 100, 16000);
      const h = G5.clamp(Math.round(G5.num(ex.height, 1000)), 100, 16000);
      return { layoutW: w, layoutH: h, scale: 1, pxW: w, pxH: h, inW: w / dpi, inH: h / dpi, dpi: dpi };
    }
    const toInches = ex.unit === "in" ? 1 : 1 / 2.54;   // 1 inch = 2.54 cm
    const inW = G5.clamp(G5.num(ex.width, 17) * toInches, 1, 60);
    const inH = G5.clamp(G5.num(ex.height, 10) * toInches, 1, 60);
    // The layout is drawn at 96 CSS pixels per inch and then scaled up to the wanted dpi
    const layoutW = Math.round(inW * 96);
    const layoutH = Math.round(inH * 96);
    let scale = dpi / 96;
    const maxScale = 16000 / Math.max(layoutW, layoutH);
    if (scale > maxScale) {
      scale = maxScale;
    }
    return {
      layoutW: layoutW,
      layoutH: layoutH,
      scale: scale,
      pxW: Math.round(layoutW * scale),
      pxH: Math.round(layoutH * scale),
      inW: inW,
      inH: inH,
      dpi: dpi
    };
  }

  // Reads the axis ranges the user currently sees (zoom state) from the live Plotly plot.
  function currentView(inst) {
    const fullLayout = inst.plot && inst.plot._fullLayout;
    const ranges = {};
    if (!fullLayout || !inst.fig) {
      return null;
    }
    Object.keys(inst.fig.layout).forEach(function (name) {
      const axis = fullLayout[name];
      if (/^[xy]axis\d*$/.test(name) && axis && Array.isArray(axis.range) && axis.type !== "category") {
        ranges[name] = axis.range.slice();
      }
    });
    return ranges;
  }

  // The graph title as plain text: the user's title without HTML tags, or else the default title.
  function graphTitle(ctx) {
    const title = ctx.style.text.title;
    if (title !== null && title !== undefined && String(title).trim()) {
      return String(title).replace(/<[^>]+>/g, "");
    }
    return G5.defaultTexts(ctx).title;
  }

  // Gives the <svg> tag a physical size in inches (and a viewBox) so the SVG prints at the intended size.
  function svgWithPhysicalSize(svg, dims) {
    return svg.replace(/<svg[^>]*>/, function (tag) {
      let sized = tag
        .replace(/\swidth="[^"]*"/, ' width="' + dims.inW.toFixed(4) + 'in"')
        .replace(/\sheight="[^"]*"/, ' height="' + dims.inH.toFixed(4) + 'in"');
      if (!/viewBox=/.test(sized)) {
        sized = sized.replace(/>$/, ' viewBox="0 0 ' + dims.layoutW + " " + dims.layoutH + '">');
      }
      return sized;
    });
  }

  // Renders the graph with the export settings as PNG bytes and/or SVG text.
  async function renderImages(ctx, inst, wantPng, wantSvg) {
    const ex = ctx.style.export;
    const dims = exportDims(ex);
    const view = inst && ex.view === "current" ? currentView(inst) : null;
    const built = G5.buildFigure(ctx, {
      export: ex,
      size: { width: dims.layoutW, height: dims.layoutH },
      view: view
    });
    const fig = { data: built.data, layout: built.layout, config: { staticPlot: true } };
    const out = { dims: dims };
    if (wantPng) {
      const pngUrl = await window.Plotly.toImage(fig, {
        format: "png", width: dims.layoutW, height: dims.layoutH, scale: dims.scale
      });
      out.png = pngSetDpi(G5.bytesFromB64(pngUrl.slice(pngUrl.indexOf(",") + 1)), dims.dpi);
    }
    if (wantSvg) {
      const svgUrl = await window.Plotly.toImage(fig, {
        format: "svg", width: dims.layoutW, height: dims.layoutH, scale: 1
      });
      let svg = decodeURIComponent(svgUrl.slice(svgUrl.indexOf(",") + 1));
      if (ex.unit !== "px") {
        svg = svgWithPhysicalSize(svg, dims);
      }
      out.svg = svg;
    }
    return out;
  }

  // OUTPUT: the drawn numbers as CSV text.
  // The plotted data of a graph as CSV text.
  function dataCsv(ctx) {
    return G5.toCsv(dataRows(ctx));
  }

  // CSV rows of the "difference to the reference batch" graph.
  function differenceRows(ctx) {
    const rows = [[
      "series", "reference", "x_um", "dQ3_pp", "Q3_batch_pct", "Q3_reference_pct", "basis", "assumed_xmax",
      "fallback_to_linear"
    ]];
    const reference = G5.refInfo(ctx);
    const referenceDataset = G5.refDataset(ctx);
    if (!reference) {
      return rows;
    }
    const referenceName = referenceDataset ? G5.plainText(G5.seriesName(ctx, referenceDataset)) : reference.key;
    ctx.datasets.forEach(function (dataset) {
      if (dataset.key === reference.key) {
        return;
      }
      const result = G5.refResult(ctx, dataset.key);
      if (!result || !result.ok) {
        return;
      }
      result.diff.forEach(function (point) {
        rows.push([
          G5.plainText(G5.seriesName(ctx, dataset)), referenceName, point.x, point.dq3, point.q3, point.q3_ref,
          point.basis, point.assumed ? "yes" : "no", point.fallback ? "yes" : "no"
        ]);
      });
    });
    return rows;
  }

  // CSV rows of the flowability graph (one row per batch and parameter).
  function flowRows(ctx) {
    const rows = [[
      "batch", "parameter", "value", "unit", "rating_ph_eur_2_9_36", "good_or_better_upper_limit", "value_type"
    ]];
    const flows = (ctx.extra && ctx.extra.flow) || [];
    const specs = (ctx.extra && ctx.extra.flow_specs) || [];
    flows.forEach(function (flow) {
      specs.forEach(function (spec) {
        if (flow[spec.key]) {
          rows.push([
            flow.name, spec.title, flow[spec.key].value, spec.unit, flow[spec.key].rating, spec.good_limit,
            "calculated"
          ]);
        }
      });
    });
    return rows;
  }

  // Column names of the particle size CSV. The numbers in the row helpers below are positions in this list.
  const DISTRIBUTION_HEAD = [
    "series", "record_type", "value_type", "label", "x_um", "Q3_pct", "class_lower_um", "class_upper_um",
    "class_width_um", "class_midpoint_um", "retained_mass_g", "dQ3_pct", "q3_pct_per_um", "interpolation",
    "fallback_to_linear", "bracket_x_lower_um", "bracket_Q3_lower_pct", "bracket_x_upper_um",
    "bracket_Q3_upper_pct"
  ];

  // A CSV row with one empty cell per column.
  function blankRow(head) {
    return head.map(function () {
      return "";
    });
  }

  // CSV row for one point of the Q3 curve (measured, assumed x_max or pan).
  function gridPointRow(head, seriesName, point) {
    const row = blankRow(head);
    row[0] = seriesName;
    row[1] = "Q3 grid point";
    row[2] = point.kind === "measured" ? "measured" : (point.kind === "upper" ? "assumed (x_max)" : "definition (pan)");
    row[3] = point.label;
    row[4] = point.x;
    row[5] = point.q3;
    return row;
  }

  // CSV row for one size class (the range between two neighbouring sieves).
  function sizeClassRow(head, seriesName, sizeClass) {
    const row = blankRow(head);
    row[0] = seriesName;
    row[1] = "size class";
    row[2] = "calculated";
    row[3] = sizeClass.label;
    row[6] = sizeClass.lower;
    row[7] = sizeClass.upper;
    row[8] = sizeClass.width;
    row[9] = sizeClass.midpoint;
    row[10] = sizeClass.retained_g;
    row[11] = sizeClass.dq3_pct;
    row[12] = sizeClass.q3_density;
    return row;
  }

  // CSV row for one quantile (D10/D50/D90 or a custom percentile).
  function quantileRow(head, seriesName, quantile) {
    const bracket = quantile.bracket || {};
    const row = blankRow(head);
    row[0] = seriesName;
    row[1] = quantile.custom ? "custom percentile" : "characteristic quantile";
    row[2] = "interpolated";
    row[3] = quantile.name;
    row[4] = quantile.value;
    row[5] = quantile.q;
    row[13] = quantile.mode;
    row[14] = quantile.fallback ? "yes" : "no";
    row[15] = bracket.x_l;
    row[16] = bracket.q_l;
    row[17] = bracket.x_u;
    row[18] = bracket.q_u;
    return row;
  }

  // The dataset's own quantiles plus the user's custom percentiles that were already computed.
  function allQuantiles(ctx, dataset) {
    const quantiles = dataset.quantiles.map(function (quantile) {
      return Object.assign({ custom: false }, quantile);
    });
    (ctx.style.quantiles.custom || []).forEach(function (percent) {
      const hit = ctx.qcache && ctx.qcache.get(dataset.signature + "|" + percent);
      if (hit && hit.ok) {
        quantiles.push({
          name: "D" + G5.fmtQ(percent),
          q: percent,
          value: hit.result,
          fallback: hit.fallback,
          mode: hit.mode,
          bracket: hit.bracket,
          custom: true
        });
      }
    });
    return quantiles;
  }

  // CSV rows of a particle size graph: grid points, size classes and quantiles of every dataset.
  function distributionRows(ctx) {
    const head = DISTRIBUTION_HEAD.slice();
    const rows = [head];
    ctx.datasets.forEach(function (dataset) {
      const seriesName = G5.seriesName(ctx, dataset);
      dataset.points.forEach(function (point) {
        rows.push(gridPointRow(head, seriesName, point));
      });
      dataset.classes.forEach(function (sizeClass) {
        rows.push(sizeClassRow(head, seriesName, sizeClass));
      });
      allQuantiles(ctx, dataset).forEach(function (quantile) {
        rows.push(quantileRow(head, seriesName, quantile));
      });
    });
    return rows;
  }

  // The plotted data of a graph as a table: a header row followed by one row per value.
  function dataRows(ctx) {
    if (ctx.kind === "q3diff") {
      return differenceRows(ctx);
    }
    if (ctx.kind === "flow") {
      return flowRows(ctx);
    }
    return distributionRows(ctx);
  }

  // The content of the settings file (.json): the graph's appearance, never any measured data.
  function settingsObject(ctx) {
    return {
      schema: G5.SCHEMA,
      v: G5.SCHEMA_VERSION,
      tool: "Group 5 Powder Characterization Tool",
      graph_id: ctx.id,
      graph_kind: ctx.kind,
      exported_at: new Date().toISOString(),
      note: "Appearance settings only - contains no experimental data.",
      style: ctx.style
    };
  }

  // One single HTML file with graph and Plotly that also works without the tool.
  // Builds one HTML file that contains the Plotly library and the graph, so it works without the tool.
  async function standaloneHtml(inst) {
    const ctx = inst.ctx();
    const resp = await fetch("/vendor/plotly.min.js");
    if (!resp.ok) {
      throw new Error("Local Plotly library not available.");
    }
    const lib = await resp.text();
    const ex = ctx.style.export;
    const view = ex.view === "current" ? currentView(inst) : null;
    const built = G5.buildFigure(ctx, { export: Object.assign({}, ex, { transparent: false }), view: view });
    delete built.layout.width;
    delete built.layout.height;
    built.layout.autosize = true;
    const config = G5.plotConfig(false);
    config.edits = {};
    config.displayModeBar = true;
    const title = graphTitle(ctx);
    // "<" is written as its escape code so that no text inside the figure can end the <script> block early
    const fig = JSON.stringify({ data: built.data, layout: built.layout, config: config }).replace(/</g, "\\u003c");
    return "<!DOCTYPE html>\n<html lang=\"en\"><head><meta charset=\"utf-8\"><title>" + G5.esc(title) + "</title>" +
      "<meta name=\"generator\" content=\"Group 5 Powder Characterization Tool (offline)\">" +
      "<style>html,body{margin:0;height:100%;font-family:Arial,sans-serif;background:" +
      G5.esc(ctx.style.appearance.paperBg) +
      "}#g{width:100vw;height:96vh}p{margin:4px 10px;font-size:11px;color:#777}</style>" +
      "<script>" + lib.replace(/<\/script/gi, "<\\/script") + "</script></head><body><div id=\"g\"></div>" +
      "<p>Standalone interactive graph exported " +
      G5.esc(new Date().toISOString().slice(0, 16).replace("T", " ")) +
      " – works offline (Plotly.js embedded).</p>" +
      "<script>var f=" + fig + ";Plotly.newPlot('g',f.data,f.layout,f.config);</script></body></html>\n";
  }

  // PDF: Python converts the picture (/api/export_pdf in export.py).
  // Exports the PDF: the server converts the SVG (vector) and falls back to the PNG if it has to.
  async function exportPdf(ctx, inst, base) {
    const both = await renderImages(ctx, inst, true, true);
    const res = await G5.postJson("/api/export_pdf", {
      svg: both.svg, png: G5.b64FromBytes(both.png), dpi: both.dims.dpi, vector: true
    });
    G5.downloadBlob(new Blob([G5.bytesFromB64(res.pdf)], { type: "application/pdf" }), base + ".pdf");
    G5.toast("PDF exported via " + res.method + ".", !res.vector);
  }

  // ===== EXPORT IN ONE OF SIX FORMATS =====
  // INPUT: graph and format. OUTPUT: downloaded file.
  // Exports the graph in one format ("png", "svg", "pdf", "html", "csv" or "json") as a download.
  async function exportGraph(inst, format) {
    const ctx = inst.ctx();
    const ex = ctx.style.export;
    const base = G5.safeName(ex.filename || graphTitle(ctx));
    try {
      if (format === "png") {
        const rendered = await renderImages(ctx, inst, true, false);
        G5.downloadBlob(new Blob([rendered.png], { type: "image/png" }), base + ".png");
        G5.toast("PNG exported: " + rendered.dims.pxW + " × " + rendered.dims.pxH + " px at " +
          rendered.dims.dpi + " dpi.");
      } else if (format === "svg") {
        const rendered = await renderImages(ctx, inst, false, true);
        G5.downloadBlob(new Blob([rendered.svg], { type: "image/svg+xml" }), base + ".svg");
        G5.toast("SVG (editable vector graphic) exported.");
      } else if (format === "pdf") {
        await exportPdf(ctx, inst, base);
      } else if (format === "html") {
        const html = await standaloneHtml(inst);
        G5.downloadBlob(new Blob([html], { type: "text/html;charset=utf-8" }), base + ".html");
        G5.toast("Standalone interactive HTML exported.");
      } else if (format === "csv") {
        // "\uFEFF" is the byte order mark: it makes Excel read the file as UTF-8
        G5.downloadBlob(new Blob(["\uFEFF" + dataCsv(ctx)], { type: "text/csv;charset=utf-8" }), base + "_data.csv");
        G5.toast("Plotting data exported as CSV (full precision).");
      } else if (format === "json") {
        const json = JSON.stringify(settingsObject(ctx), null, 2);
        G5.downloadBlob(new Blob([json], { type: "application/json" }), base + "_settings.json");
        G5.toast("Graph settings exported as JSON.");
      }
    } catch (err) {
      G5.toast("Export failed: " + (err && err.message ? err.message : err), true);
    }
  }

  // Applies only the formatting of a settings file that was saved from a different graph type.
  function applyForeignSettings(inst, ctx, src) {
    const srcSeries = G5.isObj(src.series)
      ? Object.keys(src.series).map(function (key) {
        return src.series[key];
      })
      : [];
    G5.applyFormat(inst.style, {
      preset: src.preset,
      appearance: src.appearance,
      text: src.text && Object.assign({}, src.text, {
        title: undefined, subtitle: undefined, xLabel: undefined, yLabel: undefined
      }),
      legend: src.legend && Object.assign({}, src.legend, { title: undefined, order: undefined }),
      axes: src.axes,
      quantiles: src.quantiles,
      series: srcSeries
    }, ctx);
  }

  // Loads stored settings back into a graph.
  // Loads a settings or formatting file into the graph and returns a short text saying what was applied.
  function importSettings(inst, obj) {
    const ctx = inst.ctx();
    if (!G5.isObj(obj)) {
      throw new Error("Not a JSON object.");
    }
    if (obj.schema === G5.SCHEMA + "-format") {
      G5.applyFormat(inst.style, obj, ctx);
      return "formatting";
    }
    if (obj.schema !== G5.SCHEMA || !G5.isObj(obj.style)) {
      throw new Error("This file is not a Group 5 graph settings file.");
    }
    const src = G5.clone(obj.style);
    if (obj.graph_kind === inst.kind) {
      // Same graph type: series saved under names that no longer exist are handed to the current series
      const currentKeys = inst.seriesKeys();
      const spare = Object.keys(src.series || {}).filter(function (key) {
        return currentKeys.indexOf(key) < 0;
      });
      currentKeys.forEach(function (key) {
        if (!(src.series || {})[key] && spare.length) {
          src.series[key] = src.series[spare.shift()];
        }
      });
      inst.style = G5.sanitizeStyle(ctx, src);
      return "all settings";
    }
    applyForeignSettings(inst, ctx, src);
    return "formatting (different graph type)";
  }

  // Shared with the other graph files (they use these names as G5.name)
  G5.fillCustomQuantiles = fillCustomQuantiles;
  G5.pngSetDpi = pngSetDpi;
  G5.exportDims = exportDims;
  G5.currentView = currentView;
  G5.graphTitle = graphTitle;
  G5.renderImages = renderImages;
  G5.dataCsv = dataCsv;
  G5.dataRows = dataRows;
  G5.exportGraph = exportGraph;
  G5.importSettings = importSettings;
})();
