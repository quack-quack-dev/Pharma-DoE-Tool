// ===== INTERACTIVE GRAPHS 6/9: LOOK AT DATA POINTS CLOSELY =====
// WHAT: Area below the graph with point details, Q3 queries and pinned points (pins).
// Also holds the actions of the toolbar and the keyboard shortcuts.
// USED BY: graph.js (adds functions to the Graph object).
/* =============================================================================
 * Group 5 — Interactive graphs, part 6 of 9: Graph inspector and toolbar actions (graph-inspector.js)
 *
 * More Graph methods: point inspection (pins), Q3 queries, the Data Inspector panel, the
 * toolbar actions, reset / maximise / destroy, the keyboard shortcuts and saving presets.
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

  /* ----- small helpers used in this file ---------------------------------- */

  // Returns the first item of a list whose property has the given value (or undefined).
  function firstWith(list, property, value) {
    return list.filter(function (item) {
      return item[property] === value;
    })[0];
  }

  // Readable name of an interpolation mode ("log" -> "logarithmic", anything else -> "linear").
  function interpolationName(mode) {
    return mode === "log" ? "logarithmic" : "linear";
  }

  // Describes one dataset for the server's /api/graph_query request.
  function queryItem(dataset) {
    return { key: dataset.key, x: dataset.grid.x, q3: dataset.grid.q3, mode: dataset.interpolation_mode };
  }

  /* ----- point inspection ------------------------------------------------ */

  // ===== DETAILS OF A CLICKED POINT =====
  // It always says which kind: measured, calculated, interpolated, assumed or by definition.
  // Fills the record for a measured point (a real sieve aperture).
  function fillMeasuredRecord(rec, point) {
    rec.type = "Measured (experimental sieve aperture)";
    rec.code = "measured";
    rec.fields = [
      ["Point", point.label, ""],
      ["Particle size x", point.x, "µm"],
      ["Cumulative undersize Q₃", point.q3, "%"]
    ];
  }

  // Fills the record for the assumed upper boundary x_max (not a measured value).
  function fillUpperBoundaryRecord(rec, upperPoint) {
    rec.type = "Assumed boundary x_max (not measured)";
    rec.code = "assumed";
    rec.fields = [["Assumed upper boundary x_max", upperPoint.x, "µm"], ["Q₃ (closure)", upperPoint.q3, "%"]];
  }

  // Fills the record for the collecting pan (x = 0 µm, Q3 = 0 % by definition).
  function fillPanRecord(rec) {
    rec.type = "Definition (collecting pan)";
    rec.code = "definition";
    rec.fields = [["Pan boundary x", 0, "µm"], ["Q₃", 0, "%"]];
  }

  // Fills the record for one bar (one size class between two sieves).
  function fillSizeClassRecord(rec, sizeClass) {
    rec.type = "Calculated class value (from measured masses)";
    rec.code = "calculated";
    rec.fields = [
      ["Size class", sizeClass.label, ""],
      ["Lower boundary", sizeClass.lower, "µm"],
      ["Upper boundary" + (sizeClass.upper_is_xmax ? " (assumed x_max)" : ""), sizeClass.upper, "µm"],
      ["Class width Δx", sizeClass.width, "µm"],
      ["Class midpoint", sizeClass.midpoint, "µm"],
      ["Retained mass", sizeClass.retained_g, "g"],
      ["Mass fraction ΔQ₃", sizeClass.dq3_pct, "%"],
      ["Density q₃", sizeClass.q3_density, "%/µm"]
    ];
  }

  // Fills the record for a quantile marker (D10, D50, D90 or a custom percentile).
  function fillQuantileRecord(rec, quantile) {
    const name = quantile.name;
    rec.type = "Interpolated quantile (" + interpolationName(quantile.mode) +
      (quantile.fallback ? ", fallback to linear" : "") + ")";
    rec.code = "interpolated";
    const bracket = quantile.bracket || {};
    rec.fields = [
      ["Quantile", name, ""],
      [name, quantile.value, "µm"],
      ["at Q₃", quantile.q, "%"],
      ["Method", G5.methodText(quantile.mode, quantile.fallback), ""],
      ["Lower grid point x", bracket.x_l, "µm"],
      ["Lower grid point Q₃", bracket.q_l, "%"],
      ["Upper grid point x", bracket.x_u, "µm"],
      ["Upper grid point Q₃", bracket.q_u, "%"]
    ];
    if (G5.fin(quantile.delta)) {
      rec.fields.push(
        ["Reference batch", G5.plainText(quantile.refName), ""],
        [name + " of the reference", quantile.refValue, "µm"],
        ["Δ" + name + " (batch − reference)", quantile.delta, "µm"]
      );
      if (G5.fin(quantile.deltaRel)) {
        rec.fields.push(["Δ" + name + " relative to the reference", quantile.deltaRel, "%"]);
      }
    }
    rec.px = quantile.value;
  }

  // Fills the record for a point of the "difference to the reference batch" graph.
  function fillDifferenceRecord(rec, ctx, diffPoint, referenceDataset) {
    rec.type = "Difference to reference (" + (G5.BASIS_TEXT[diffPoint.basis] || diffPoint.basis) + ")";
    rec.code = diffPoint.assumed ? "assumed" : (diffPoint.basis === "both" ? "measured" : "interpolated");
    rec.fields = [
      ["Reference batch", referenceDataset ? G5.plainText(G5.seriesName(ctx, referenceDataset)) : "", ""],
      ["Particle size x", diffPoint.x, "µm"],
      ["ΔQ₃ (batch − reference)", diffPoint.dq3, "pp"],
      ["Q₃ batch", diffPoint.q3, "%"],
      ["Q₃ reference", diffPoint.q3_ref, "%"]
    ];
    if (diffPoint.fallback) {
      rec.fields.push(["Note", "log → linear fallback in the pan interval", ""]);
    }
  }

  // Fills the record for a bar of the flowability graph.
  function fillFlowRecord(rec, pt) {
    const custom = pt.customdata || [];
    rec.type = "Calculated flowability value";
    rec.code = "calculated";
    rec.fields = [
      ["Parameter", custom[3], ""],
      [custom[3], custom[0], custom[4]],
      ["Rating (Ph. Eur. 2.9.36)", custom[1], ""],
      ["Good-or-better upper limit", custom[2], custom[4]]
    ];
    rec.px = pt.base != null ? pt.x + pt.base : pt.x;
    if (pt.data && pt.data.base) {
      rec.px = pt.data.base[0] + pt.data.x[0];
    }
  }

  // Turns a clicked Plotly point into a record (series, value type, original values) for the inspector.
  G5.Graph.prototype.recordFromPoint = function (pt) {
    const meta = (pt.data && pt.data.meta) || {};
    const dataset = firstWith(this.datasets, "key", meta.key);
    const ctx = this.ctx();
    const index = pt.pointNumber != null ? pt.pointNumber : pt.pointIndex;
    const rec = {
      series: dataset ? G5.seriesName(ctx, dataset) : (pt.text || ""),
      key: meta.key || "",
      xaxis: pt.xaxis ? pt.xaxis._id : "x",
      yaxis: pt.yaxis ? pt.yaxis._id : "y",
      px: pt.x,
      py: pt.y
    };
    if (meta.role === "measured" && dataset) {
      fillMeasuredRecord(rec, dataset.points[meta.idx[index]]);
    } else if (meta.role === "upper" && dataset) {
      fillUpperBoundaryRecord(rec, firstWith(dataset.points, "kind", "upper"));
    } else if (meta.role === "pan" && dataset) {
      fillPanRecord(rec);
    } else if (meta.role === "bar" && dataset) {
      fillSizeClassRecord(rec, dataset.classes[index]);
    } else if (meta.role === "quant" && dataset) {
      const quantile = (this.fig.qlists[pt.curveNumber] || [])[index];
      if (!quantile) {
        return null;
      }
      fillQuantileRecord(rec, quantile);
    } else if (meta.role === "diff" && dataset) {
      const refResult = G5.refResult(ctx, dataset.key);
      const diffPoint = refResult && refResult.diff ? refResult.diff[meta.idx[index]] : null;
      const referenceDataset = G5.refDataset(ctx);
      if (!diffPoint) {
        return null;
      }
      fillDifferenceRecord(rec, ctx, diffPoint, referenceDataset);
    } else if (meta.role === "flow") {
      fillFlowRecord(rec, pt);
    } else {
      return null;
    }
    return rec;
  };

  // Plotly click on a marker or bar: pin the point (not while "read values by clicking" is on).
  G5.Graph.prototype.onPointClick = function (ev) {
    if (this.state.queryClick || !ev || !ev.points || !ev.points.length) {
      return;
    }
    const rec = this.recordFromPoint(ev.points[0]);
    if (!rec) {
      return;
    }
    this.addPin(rec);
  };

  // Adds a record to the list of pinned points (unless it is already pinned) and opens the inspector.
  G5.Graph.prototype.addPin = function (rec) {
    const alreadyPinned = this.state.pins.some(function (pin) {
      return pin.series === rec.series && pin.type === rec.type &&
        JSON.stringify(pin.fields) === JSON.stringify(rec.fields);
    });
    if (alreadyPinned) {
      G5.toast("This point is already pinned.");
      return;
    }
    rec.n = ++this.state.pinSeq;
    rec.id = G5.uid();
    this.state.pins.push(rec);
    this.state.inspector = true;
    this.inspEl.classList.remove("hidden");
    this.updateToolbar();
    this.render();
    this.commit();
  };

  // Click on empty plot area in query mode: the cursor x is the *input*; Q3 is computed from the data.
  G5.Graph.prototype.onCanvasClick = function (ev) {
    if (!this.state.queryClick || this.kind !== "q3") {
      return;
    }
    const fullLayout = this.plot._fullLayout;
    if (!fullLayout || !fullLayout.xaxis || !fullLayout.yaxis) {
      return;
    }
    const xaxis = fullLayout.xaxis;
    const yaxis = fullLayout.yaxis;
    const rect = this.plot.getBoundingClientRect();
    const px = ev.clientX - rect.left - xaxis._offset;
    const py = ev.clientY - rect.top - yaxis._offset;
    if (px < 0 || px > xaxis._length || py < 0 || py > yaxis._length) {
      return;
    }
    const x = xaxis.p2d(px);
    if (xaxis.type === "log" && typeof x === "number" && x < 1e-300) {
      return;
    }
    if (!G5.fin(x)) {
      return;
    }
    this.runQuery("size", x, "cursor");
  };

  // Lists the visible datasets in the form the server needs for a Q3 query.
  G5.Graph.prototype.queryItems = function () {
    const style = this.style;
    return this.datasets.filter(function (dataset) {
      return style.series[dataset.key] && style.series[dataset.key].visible;
    }).map(queryItem);
  };

  // One sentence per batch for screen readers, e.g. "Batch 1: Q₃ = 61.00 % at x = 250.00 µm".
  function queryResultSentence(result, type, value) {
    if (!result.ok) {
      return result.name + ": " + result.error;
    }
    if (type === "size") {
      return result.name + ": Q₃ = " + G5.fmt(result.result, 2) + " % at x = " + G5.fmt(value, 2) + " µm";
    }
    return result.name + ": x = " + G5.fmt(result.result, 2) + " µm at Q₃ = " + G5.fmt(value, 2) + " %";
  }

  // Asks the server for Q3 at a particle size (type "size") or for x at a Q3 value (type "percent").
  G5.Graph.prototype.runQuery = async function (type, value, origin) {
    const self = this;
    if (value === undefined) {
      const input = this.inspEl.querySelector('input[data-q="' + type + '"]');
      value = input ? G5.num(input.value, NaN) : NaN;
    }
    if (!G5.fin(value)) {
      G5.toast("Enter a numeric value first.", true);
      return;
    }
    const items = this.queryItems();
    if (!items.length) {
      G5.toast("No visible dataset to query.", true);
      return;
    }
    try {
      const data = await G5.postJson("/api/graph_query", { query: { type: type, value: value }, items: items });
      const results = data.results.map(function (result) {
        const dataset = firstWith(self.datasets, "key", result.key);
        result.name = dataset ? G5.seriesName(self.ctx(), dataset) : result.key;
        return result;
      });
      this.state.queries.push({
        id: G5.uid(), type: type, value: value, origin: origin || "typed", results: results
      });
      this.commit();
      this.announce(results.map(function (result) {
        return queryResultSentence(result, type, value);
      }).join(". "));
      this.state.inspector = true;
      this.inspEl.classList.remove("hidden");
      this.updateToolbar();
      const renderPromise = this.render();
      // Keep the live read-out visible after a click (the re-render briefly resets the axes)
      if (origin === "cursor" && this._liveLast) {
        Promise.resolve(renderPromise).then(function () {
          setTimeout(function () {
            if (self._liveLast && self.state.queryClick) {
              self._liveWant = self._liveLast;
              self.requestLiveRead();
            }
          }, 60);
        });
      }
    } catch (err) {
      G5.toast(err.message || "Query failed.", true);
    }
  };

  // Computes the user's custom percentiles (for example D25) that are not in the cache yet.
  G5.Graph.prototype.ensureCustomQuantiles = async function () {
    const self = this;
    const quantileStyle = this.style.quantiles;
    if (!G5.KIND_INFO[this.kind].quantiles || !(quantileStyle.custom || []).length) {
      return;
    }
    let missing = false;
    for (let i = 0; i < quantileStyle.custom.length; i++) {
      const percent = quantileStyle.custom[i];
      const need = this.datasets.filter(function (dataset) {
        return !self.qcache.has(dataset.signature + "|" + percent);
      });
      if (!need.length) {
        continue;
      }
      missing = true;
      try {
        const data = await G5.postJson("/api/graph_query", {
          query: { type: "percent", value: percent },
          items: need.map(queryItem)
        });
        data.results.forEach(function (result) {
          const dataset = firstWith(need, "key", result.key);
          if (dataset) {
            self.qcache.set(dataset.signature + "|" + percent, result);
          }
          if (!result.ok) {
            G5.toast((dataset ? dataset.name + ": " : "") + "D" + G5.fmtQ(percent) + " – " + result.error, true);
          }
        });
      } catch (err) {
        G5.toast("Custom percentile D" + G5.fmtQ(percent) + ": " + err.message, true);
      }
    }
    if (missing && !this._destroyed) {
      this.render();
    }
  };

  /* ----- inspector panel -------------------------------------------------- */

  // HTML of the inspector's head row: title, number of decimals, highlight switch and a hint.
  function inspectorHeadHtml(inspectorStyle, dec) {
    const decimalOptions = [0, 1, 2, 3, 4, 5, 6, 8].map(function (n) {
      return '<option value="' + n + '"' + (n === dec ? " selected" : "") + ">" + n + "</option>";
    }).join("");
    return '<div class="g5g-insp-head"><strong>Data Inspector</strong>' +
      '<label class="g5g-inl">Decimals <select data-i="decimals">' + decimalOptions + "</select></label>" +
      '<label class="g5g-inl"><input type="checkbox" data-i="pinHighlight"' +
      (inspectorStyle.pinHighlight ? " checked" : "") + "> Highlight pinned points</label>" +
      '<span class="g5g-hint">Click any marker, bar or quantile marker to pin its original values – or focus ' +
      "the graph and use the arrow keys, Enter pins. Values are rounded for display only; CSV export keeps " +
      "full precision.</span></div>";
  }

  // HTML of the two input rows of the Q3 data query (text fields and buttons).
  function queryControlsHtml(graph) {
    const style = graph.style;
    const state = graph.state;
    const modes = Array.from(new Set(graph.datasets.map(function (dataset) {
      return dataset.interpolation_mode;
    })));
    const modeNames = modes.map(function (mode) {
      return interpolationName(mode);
    }).join(", ");
    return '<div class="g5g-query-row"><strong>Q₃ data query</strong> <span class="g5g-hint">interpolation: ' +
      G5.esc(modeNames) + " (same method as D10/D50/D90, no extrapolation)</span></div>" +
      '<div class="g5g-query-row">' +
      '<label class="g5g-inl">x = <input type="text" inputmode="decimal" data-q="size" placeholder="e.g. 500">' +
      ' µm</label><button type="button" class="g5g-btn" data-qa="size">→ Q₃</button>' +
      '<label class="g5g-inl">Q₃ = <input type="text" inputmode="decimal" data-q="percent" ' +
      'placeholder="e.g. 25"> %</label><button type="button" class="g5g-btn" data-qa="percent">→ x</button>' +
      '<button type="button" class="g5g-btn' + (state.queryClick ? " is-on" : "") + '" data-qa="click" ' +
      'aria-pressed="' + (state.queryClick ? "true" : "false") + '">' +
      "&#128205; Read values by clicking the graph</button>" +
      '<label class="g5g-inl"><input type="checkbox" data-i="guides"' + (style.inspector.guides ? " checked" : "") +
      "> Show read-outs in the graph</label>" +
      '<button type="button" class="g5g-btn" data-qa="undo-query"' + (state.queries.length ? "" : " disabled") +
      ">&#8630; Remove last read-out</button>" +
      '<button type="button" class="g5g-btn" data-qa="clear-queries"' + (state.queries.length ? "" : " disabled") +
      ">Clear all read-outs</button></div>" +
      (state.queries.length ? '<p class="g5g-hint">Remove single read-outs with &times;. Every read-out and ' +
        "removal can also be undone with Undo / Ctrl+Z.</p>" : "");
  }

  // HTML of one table row of the read-out table (one batch of one query).
  function queryRowHtml(query, result, resultIndex, dec) {
    const rowRef = query.id + ":" + resultIndex;
    const inputText = query.type === "size"
      ? "x = " + G5.fmt(query.value, dec) + " µm" + (query.origin === "cursor" ? " (cursor input)" : "")
      : "Q₃ = " + G5.fmt(query.value, dec) + " %";
    if (!result.ok) {
      return "<tr><td>" + G5.esc(result.name) + "</td><td>" + G5.esc(inputText) +
        '</td><td colspan="4" class="g5g-err">' + G5.esc(result.error) +
        '</td><td><button type="button" class="g5g-mini" data-rmq="' + rowRef +
        '" title="Remove" aria-label="Remove this row">&times;</button></td></tr>';
    }
    const resultText = query.type === "size"
      ? "Q₃ = " + G5.fmt(result.result, dec) + " %"
      : "x = " + G5.fmt(result.result, dec) + " µm";
    const bracket = result.bracket;
    const notes = [];
    if (result.exact_knot) {
      notes.push("exact grid point");
    }
    if (result.segment === "assumed_upper") {
      notes.push("between coarsest sieve and assumed x_max (not measured)");
    }
    if (result.segment === "pan") {
      notes.push("pan interval (lower boundary 0 µm)");
    }
    if (result.fallback) {
      notes.push("log → linear fallback");
    }
    return "<tr><td>" + G5.esc(result.name) + "</td><td>" + G5.esc(inputText) + "</td><td><strong>" +
      G5.esc(resultText) + "</strong></td><td>" + G5.esc(interpolationName(result.mode)) + "</td>" +
      "<td>(" + G5.fmt(bracket.x_l, dec) + " µm, " + G5.fmt(bracket.q_l, dec) + " %) – (" +
      G5.fmt(bracket.x_u, dec) + " µm, " + G5.fmt(bracket.q_u, dec) + " %)</td><td>" +
      G5.esc(notes.join("; ") || "interpolated") + "</td>" +
      '<td><button type="button" class="g5g-mini" data-pinq="' + rowRef + '">Pin</button> ' +
      '<button type="button" class="g5g-mini" data-rmq="' + rowRef + '" title="Remove this read-out" ' +
      'aria-label="Remove read-out ' + G5.esc(result.name) + " " + G5.esc(inputText) +
      '">&times;</button></td></tr>';
  }

  // ===== Q3 QUERY: SIZE -> PERCENT OR PERCENT -> SIZE =====
  // HTML of the whole "Q3 data query" block: controls plus the table of read-outs (newest first).
  function queryPanelHtml(graph, dec) {
    let html = '<div class="g5g-query">' + queryControlsHtml(graph);
    if (graph.state.queries.length) {
      html += '<div class="g5g-tablewrap"><table class="g5g-table"><thead><tr><th>Batch</th>' +
        "<th>Query (input)</th><th>Result</th><th>Interpolation</th><th>Experimental grid points used</th>" +
        "<th>Notes</th><th></th></tr></thead><tbody>";
      graph.state.queries.slice().reverse().forEach(function (query) {
        query.results.forEach(function (result, resultIndex) {
          html += queryRowHtml(query, result, resultIndex, dec);
        });
      });
      html += "</tbody></table></div>";
    }
    html += "</div>";
    return html;
  }

  // HTML of one table row of the pinned-points table.
  function pinRowHtml(pin, dec) {
    const values = pin.fields.map(function (field) {
      const shown = G5.fin(field[1]) ? G5.fmt(field[1], field[2] === "%/µm" ? dec + 3 : dec) : field[1];
      return G5.esc(field[0]) + " = <strong>" + G5.esc(shown) + "</strong>" +
        (field[2] ? " " + G5.esc(field[2]) : "");
    }).join("<br>");
    return '<tr><td><input type="checkbox" data-sel="' + pin.id + '"' + (pin.sel ? " checked" : "") +
      "></td><td>" + pin.n + "</td><td>" + G5.esc(pin.series) +
      '</td><td><span class="g5g-type g5g-type-' + pin.code + '">' + G5.esc(pin.type) + "</span></td><td>" +
      values + '</td><td><button type="button" class="g5g-mini" data-rm="' + pin.id +
      '" title="Remove" aria-label="Remove pinned point ' + pin.n + '">&times;</button></td></tr>';
  }

  // Table of the pinned points.
  // HTML of the "Pinned points" block: action buttons plus the table of pinned points.
  function pinsPanelHtml(pins, dec) {
    let html = '<div class="g5g-pins"><div class="g5g-query-row"><strong>Pinned points (' + pins.length +
      ")</strong>" +
      '<button type="button" class="g5g-btn" data-pa="copy">Copy</button>' +
      '<button type="button" class="g5g-btn" data-pa="csv">Export CSV</button>' +
      '<button type="button" class="g5g-btn" data-pa="annotate">Highlight as annotation</button>' +
      '<button type="button" class="g5g-btn" data-pa="remove">Remove selected</button>' +
      '<button type="button" class="g5g-btn" data-pa="clear">Clear all</button>' +
      '<span class="g5g-hint">Actions apply to the ticked rows, or to all rows if none is ticked.</span></div>';
    if (pins.length) {
      html += '<div class="g5g-tablewrap"><table class="g5g-table"><thead><tr><th></th><th>#</th>' +
        "<th>Series</th><th>Value type</th><th>Values</th><th></th></tr></thead><tbody>";
      pins.forEach(function (pin) {
        html += pinRowHtml(pin, dec);
      });
      html += "</tbody></table></div>";
    } else {
      html += '<p class="g5g-hint">No points pinned yet.</p>';
    }
    html += "</div>";
    return html;
  }

  // Rebuilds the Data Inspector panel below the graph (Q3 query block and pinned points).
  G5.Graph.prototype.renderInspector = function () {
    const style = this.style;
    const dec = style.inspector.decimals;
    let html = inspectorHeadHtml(style.inspector, dec);
    if (this.kind === "q3") {
      html += queryPanelHtml(this, dec);
    }
    html += pinsPanelHtml(this.state.pins, dec);
    this.inspEl.innerHTML = html;
  };

  // Returns the ticked pinned points, or all pinned points if none is ticked.
  G5.Graph.prototype.selectedPins = function () {
    const selected = this.state.pins.filter(function (pin) {
      return pin.sel;
    });
    return selected.length ? selected : this.state.pins.slice();
  };

  // Table (list of rows) of pinned points for copying (rounded) or CSV export (full = unrounded).
  G5.Graph.prototype.pinsTable = function (pins, full) {
    const dec = this.style.inspector.decimals;
    const rows = [["#", "Graph", "Series", "Value type", "Quantity", "Value", "Unit"]];
    const graphId = this.id;
    pins.forEach(function (pin) {
      pin.fields.forEach(function (field) {
        const value = field[1];
        let shown = value;
        if (G5.fin(value)) {
          shown = full ? value : G5.fmt(value, field[2] === "%/µm" ? dec + 3 : dec);
        }
        rows.push([pin.n, graphId, pin.series, pin.type, field[0], shown, field[2]]);
      });
    });
    return rows;
  };

  // A checkbox or select in the inspector changed (tick a pin, decimals, highlight / read-out switches).
  G5.Graph.prototype.inspectorChange = function (e) {
    const target = e.target;
    const style = this.style;
    if (target.matches("[data-sel]")) {
      const pin = this.state.pins.filter(function (candidate) {
        return candidate.id === target.getAttribute("data-sel");
      })[0];
      if (pin) {
        pin.sel = target.checked;
      }
      return;
    }
    const setting = target.getAttribute("data-i");
    if (!setting) {
      return;
    }
    if (setting === "decimals") {
      style.inspector.decimals = G5.clamp(Math.round(G5.num(target.value, 2)), 0, 8);
    } else {
      style.inspector[setting] = target.checked;
    }
    this.styleChanged({ drawer: true });
  };

  // Shows a toast with an "Undo" button that reverts the last change of this graph.
  function toastWithUndo(graph, message) {
    G5.toast(message, false, {
      label: "Undo",
      fn: function () {
        graph.undo();
      }
    });
  }

  // Buttons of the Q3 query block: run a query, toggle click reading, remove the last / all read-outs.
  function queryButtonClicked(graph, queryAction) {
    if (queryAction === "size" || queryAction === "percent") {
      graph.runQuery(queryAction);
    } else if (queryAction === "click") {
      graph.toggleQueryClick();
    } else if (queryAction === "clear-queries") {
      if (!graph.state.queries.length) {
        return;
      }
      graph.flushCommit();
      graph.state.queries = [];
      graph.render();
      graph.commit();
      toastWithUndo(graph, "All read-outs removed.");
    } else if (queryAction === "undo-query") {
      if (!graph.state.queries.length) {
        return;
      }
      graph.flushCommit();
      graph.state.queries.pop();
      graph.render();
      graph.commit();
      graph.announce("Last read-out removed.");
    }
  }

  // "Pin" button of a read-out row: rowRef is "<query id>:<result index>".
  function pinQueryResult(graph, rowRef) {
    const parts = rowRef.split(":");
    const query = firstWith(graph.state.queries, "id", parts[0]);
    const result = query && query.results[+parts[1]];
    if (!result || !result.ok) {
      return;
    }
    const bracket = result.bracket;
    graph.addPin({
      series: result.name,
      key: result.key,
      xaxis: "x",
      yaxis: "y",
      px: result.x,
      py: result.q3,
      code: "interpolated",
      type: "Interpolated query (" + interpolationName(result.mode) +
        (result.fallback ? ", fallback to linear" : "") + ")" +
        (query.origin === "cursor" ? ", cursor-selected x" : ""),
      fields: [
        ["Input", result.type === "size" ? "x = " + result.input + " µm" : "Q₃ = " + result.input + " %", ""],
        ["Particle size x", result.x, "µm"],
        ["Cumulative undersize Q₃", result.q3, "%"],
        ["Lower grid point x", bracket.x_l, "µm"],
        ["Lower grid point Q₃", bracket.q_l, "%"],
        ["Upper grid point x", bracket.x_u, "µm"],
        ["Upper grid point Q₃", bracket.q_u, "%"]
      ]
    });
  }

  // "×" button of a read-out row: removes one batch result (and the query once it is empty).
  function removeQueryResult(graph, rowRef) {
    const parts = rowRef.split(":");
    const query = firstWith(graph.state.queries, "id", parts[0]);
    if (!query) {
      return;
    }
    graph.flushCommit();
    query.results.splice(+parts[1], 1);
    if (!query.results.length) {
      graph.state.queries = graph.state.queries.filter(function (other) {
        return other !== query;
      });
    }
    graph.render();
    graph.commit();
    graph.announce("Read-out removed.");
  }

  // "×" button of a pinned-point row: removes that pinned point.
  function removePin(graph, pinId) {
    graph.flushCommit();
    graph.state.pins = graph.state.pins.filter(function (pin) {
      return pin.id !== pinId;
    });
    graph.render();
    graph.commit();
  }

  // "Highlight as annotation": adds a point annotation for every pin that lies on a size axis.
  function annotatePins(graph, pins) {
    let added = 0;
    pins.forEach(function (pin) {
      if (!G5.fin(pin.px) || !G5.fin(pin.py) || pin.xaxis !== "x" || pin.yaxis !== "y" ||
          G5.KIND_INFO[graph.kind].x !== "size") {
        return;
      }
      graph.style.annotations.push(
        G5.sanitizeAnnotation({ type: "point", x: pin.px, y: pin.py, color: "#c0392b", width: 2 })
      );
      added++;
    });
    if (added) {
      graph.styleChanged({ drawer: true });
      G5.toast(added + " point highlight(s) added (Annotations tab).");
    } else {
      G5.toast("These points cannot be highlighted on this graph type.", true);
    }
  }

  // Buttons above the pinned-points table: clear, copy, export CSV, remove selected, annotate.
  async function pinsButtonClicked(graph, pinsAction) {
    const pins = graph.selectedPins();
    if (pinsAction === "clear") {
      if (!graph.state.pins.length) {
        return;
      }
      graph.flushCommit();
      graph.state.pins = [];
      graph.render();
      graph.commit();
      toastWithUndo(graph, "All pinned points removed.");
      return;
    }
    if (!pins.length) {
      G5.toast("No pinned points.");
      return;
    }
    if (pinsAction === "copy") {
      const tsv = graph.pinsTable(pins, false).map(function (row) {
        return row.join("\t");
      }).join("\n");
      const copied = await G5.copyText(tsv);
      G5.toast(copied ? "Copied " + pins.length + " point(s) to the clipboard." : "Clipboard not available.", false);
    } else if (pinsAction === "csv") {
      // "\uFEFF" is the byte order mark: it makes Excel read the file as UTF-8
      const blob = new Blob(["\uFEFF" + G5.toCsv(graph.pinsTable(pins, true))], { type: "text/csv;charset=utf-8" });
      G5.downloadBlob(blob, G5.safeName(graph.id) + "_pinned_points.csv");
    } else if (pinsAction === "remove") {
      const ids = pins.map(function (pin) {
        return pin.id;
      });
      graph.flushCommit();
      graph.state.pins = graph.state.pins.filter(function (pin) {
        return ids.indexOf(pin.id) < 0;
      });
      graph.render();
      graph.commit();
    } else if (pinsAction === "annotate") {
      annotatePins(graph, pins);
    }
  }

  // A button inside the inspector was clicked: find out which kind it is and run its action.
  G5.Graph.prototype.inspectorClick = async function (e) {
    const button = e.target.closest("button");
    if (!button) {
      return;
    }
    if (button.hasAttribute("data-qa")) {
      queryButtonClicked(this, button.getAttribute("data-qa"));
      return;
    }
    if (button.hasAttribute("data-pinq")) {
      pinQueryResult(this, button.getAttribute("data-pinq"));
      return;
    }
    if (button.hasAttribute("data-rmq")) {
      removeQueryResult(this, button.getAttribute("data-rmq"));
      return;
    }
    if (button.hasAttribute("data-rm")) {
      removePin(this, button.getAttribute("data-rm"));
      return;
    }
    const pinsAction = button.getAttribute("data-pa");
    if (!pinsAction) {
      return;
    }
    await pinsButtonClicked(this, pinsAction);
  };

  /* ----- toolbar actions ---------------------------------------------------- */

  // Switches between the drag modes "zoom" and "pan" (this also ends click reading).
  function setDragMode(graph, mode) {
    graph.state.dragmode = mode;
    graph.state.queryClick = false;
    graph.updateToolbar();
    graph.render();
  }

  // Opens the Presets tab of the Edit Graph drawer and puts the cursor into the preset name field.
  function openSavePreset(graph) {
    G5.Drawer.open(graph, "presets", true);
    const nameInput = G5.Drawer.el.querySelector('[data-role="preset-name"]');
    if (nameInput) {
      nameInput.focus();
      nameInput.scrollIntoView({ block: "center" });
    }
  }

  // Links the zoom of several graphs so that all show the same section.
  // Turns zoom synchronisation between the graphs on or off and remembers the choice.
  function toggleZoomSync() {
    G5.PREFS.sync = !G5.PREFS.sync;
    G5.lsSet(G5.LS_PREFS, G5.PREFS);
    G5.registry.forEach(function (graph) {
      graph.updateToolbar();
    });
    G5.toast("Zoom synchronisation " + (G5.PREFS.sync ? "enabled" : "disabled") + ".");
  }

  // Downloads the static PNG (the Matplotlib image made by the server), if the graph has one.
  function downloadStaticPng(graph) {
    if (graph.staticPng) {
      G5.downloadBlob(
        new Blob([G5.bytesFromB64(graph.staticPng.b64)], { type: "image/png" }),
        graph.staticPng.filename || G5.safeName(graph.id) + ".png"
      );
    }
  }

  // Runs a toolbar or menu action; the name comes from the button's data-a attribute.
  G5.Graph.prototype.action = function (a) {
    switch (a) {
      case "edit":
        G5.Drawer.open(this, G5.Drawer.tab || "series");
        break;
      case "more":
        this.toggleMenu();
        break;
      case "read":
        this.toggleQueryClick();
        break;
      case "reset-zoom":
        this.resetZoom();
        break;
      case "undo":
        this.undo();
        break;
      case "redo":
        this.redo();
        break;
      case "help":
        this.toggleHelp();
        break;
      case "autoscale":
        this.autoscale();
        break;
      case "mode-zoom":
        setDragMode(this, "zoom");
        break;
      case "mode-pan":
        setDragMode(this, "pan");
        break;
      case "spikes":
        this.state.spikes = !this.state.spikes;
        this.updateToolbar();
        this.render();
        break;
      case "max":
        this.toggleMax();
        break;
      case "inspect":
        this.state.inspector = !this.state.inspector;
        this.inspEl.classList.toggle("hidden", !this.state.inspector);
        if (this.state.inspector) {
          this.renderInspector();
        }
        this.updateToolbar();
        break;
      case "export":
        G5.Drawer.open(this, "export");
        break;
      case "save-style":
        openSavePreset(this);
        break;
      case "load-style":
        G5.Drawer.open(this, "presets", true);
        break;
      case "reset-style":
        this.resetUndoable(null, "Style reset to default.");
        break;
      case "sync":
        toggleZoomSync();
        break;
      case "static":
        downloadStaticPng(this);
        break;
      default:
        break;
    }
  };

  // Reset without a confirmation dialog; the toast offers an immediate Undo instead
  G5.Graph.prototype.resetUndoable = function (category, msg) {
    this.flushCommit();
    this.resetStyle(category);
    this.flushCommit();
    toastWithUndo(this, msg || "Settings reset.");
  };

  // Sets the whole style (no category) or one part of it (e.g. "axes") back to the defaults.
  G5.Graph.prototype.resetStyle = function (category) {
    const defaults = G5.sanitizeStyle(this.ctx(), null);
    if (!category) {
      this.style = defaults;
    } else if (category === "axes") {
      this.style.axes = defaults.axes;
    } else if (category === "quantiles") {
      this.style.quantiles = defaults.quantiles;
    } else if (category === "series") {
      this.style.series = defaults.series;
      this.style.highlight = defaults.highlight;
      this.style.bars = defaults.bars;
    } else if (category === "text") {
      this.style.text = defaults.text;
    } else {
      this.style[category] = defaults[category];
    }
    this.state.uirev += 1;
    this.styleChanged({ drawer: true });
    this.commit();
    if (G5.Drawer.inst === this) {
      G5.Drawer.render();
    }
    this.ensureCustomQuantiles();
  };

  // Switches the graph between its normal size and filling the whole window.
  G5.Graph.prototype.toggleMax = function () {
    this.state.max = !this.state.max;
    this.root.classList.toggle("g5g-max", this.state.max);
    document.body.classList.toggle("g5g-has-max", document.querySelector(".g5g.g5g-max") !== null);
    this.updateToolbar();
    this.render();
  };

  // Removes the graph: stops timers and observers, frees the Plotly plot, forgets the graph.
  G5.Graph.prototype.destroy = function () {
    this._destroyed = true;
    if (G5.activeGraph === this) {
      G5.activeGraph = null;
    }
    clearTimeout(this._commitTimer);
    if (this._ro) {
      this._ro.disconnect();
    }
    try {
      window.Plotly.purge(this.plot);
    } catch (_e) { /* already gone */ }
    if (G5.Drawer.inst === this) {
      G5.Drawer.close();
    }
    if (G5.registry.get(this.id) === this) {
      G5.registry.delete(this.id);
    }
  };

  /* ----- keyboard shortcuts ------------------------------------------------- */

  // True if the key was pressed inside a text field (then the shortcuts must stay out of the way).
  function isTypingTarget(target) {
    const tag = (target.tagName || "").toUpperCase();
    return tag === "TEXTAREA" || target.isContentEditable ||
      (tag === "INPUT" && /^(text|number|search|email|password|url|tel|)$/i.test(target.type || ""));
  }

  // Escape closes one thing at a time: open menu, click reading, maximised graph, drawer, active graph.
  function handleEscapeKey(e) {
    let menuOpen = null;
    G5.registry.forEach(function (graph) {
      if (graph.menuEl && !graph.menuEl.classList.contains("hidden")) {
        menuOpen = graph;
      }
    });
    if (menuOpen) {
      menuOpen.toggleMenu(false);
      const moreButton = menuOpen.root.querySelector('[data-a="more"]');
      if (moreButton) {
        moreButton.focus();
      }
      e.preventDefault();
      return;
    }
    let reading = G5.activeGraph && G5.activeGraph.state.queryClick ? G5.activeGraph : null;
    if (!reading) {
      G5.registry.forEach(function (graph) {
        if (graph.state.queryClick) {
          reading = graph;
        }
      });
    }
    if (reading) {
      reading.toggleQueryClick(false);
      e.preventDefault();
      return;
    }
    let maxed = null;
    G5.registry.forEach(function (graph) {
      if (graph.state.max) {
        maxed = graph;
      }
    });
    if (maxed) {
      maxed.toggleMax();
      e.preventDefault();
      return;
    }
    if (G5.Drawer.inst) {
      G5.Drawer.close();
      return;
    }
    G5.setActiveGraph(null);
  }

  // Keyboard shortcuts for zoom, moving, reset and full screen.
  // Single-key shortcuts for zoom, pan, reset, maximise, edit and help. Returns true if the key was used.
  function runViewShortcut(e, graph) {
    const key = e.key;
    if (key === "+" || key === "=" || key === "Add") {
      graph.zoomBy(0.8);
    } else if (key === "-" || key === "_" || key === "Subtract") {
      graph.zoomBy(1.25);
    } else if (key === "ArrowLeft") {
      graph.panBy("x", -0.1);
    } else if (key === "ArrowRight") {
      graph.panBy("x", 0.1);
    } else if (key === "ArrowUp") {
      graph.panBy("y", 0.1);
    } else if (key === "ArrowDown") {
      graph.panBy("y", -0.1);
    } else if (key === "0" || key === "Home" || key === "r") {
      graph.resetZoom();
    } else if (key === "R" && e.shiftKey) {
      graph.resetAll();
    } else if (key === "f" || key === "F") {
      graph.toggleMax();
    } else if (key === "e" || key === "E") {
      G5.Drawer.open(graph, G5.Drawer.tab || "series");
    } else if (key === "?") {
      graph.toggleHelp();
    } else {
      return false;
    }
    return true;
  }

  // Keyboard shortcuts for the active graph (or for the graph that is open in the drawer).
  document.addEventListener("keydown", function (e) {
    const target = e.target || {};
    const typing = isTypingTarget(target);
    if (e.key === "Escape") {
      if (typing) {
        return;
      }
      handleEscapeKey(e);
      return;
    }
    if (typing) {
      return;   // never steal keys from text fields (browser text undo stays intact)
    }
    const inDrawer = !!(G5.Drawer.el && G5.Drawer.el.contains(target));
    let graph = G5.activeGraph && G5.activeGraph.root.isConnected ? G5.activeGraph : null;
    if (inDrawer) {
      graph = G5.Drawer.inst;
    }
    if (!graph || !graph.fig) {
      return;
    }
    const mod = e.ctrlKey || e.metaKey;
    const key = e.key;
    if (mod && !e.altKey && (key === "z" || key === "Z")) {
      e.preventDefault();
      if (e.shiftKey) {
        graph.redo();
      } else {
        graph.undo();
      }
      return;
    }
    if (mod && !e.altKey && (key === "y" || key === "Y")) {
      e.preventDefault();
      graph.redo();
      return;
    }
    if (mod || e.altKey || inDrawer) {
      return;
    }
    // With Inspect Data open, the arrow keys step through the data points (announced for screen readers)
    const onGraph = target === graph.wrap || target === document.body ||
      (graph.wrap.contains(target) && !(target.closest && target.closest("button, input, select, a")));
    if (graph.state.inspector && onGraph && /^Arrow(Left|Right|Up|Down)$/.test(key)) {
      e.preventDefault();
      graph.navStep(key);
      return;
    }
    if (graph.state.inspector && onGraph && key === "Enter" && graph.navRec) {
      e.preventDefault();
      graph.navPin();
      return;
    }
    if (runViewShortcut(e, graph)) {
      e.preventDefault();
    }
  });

  /* ----- presets ------------------------------------------------------------ */

  // Stores a named formatting preset in the browser's localStorage (names are cut to 60 characters).
  function savePreset(name, fmtObj) {
    const presets = G5.userPresets();
    presets[name.slice(0, 60)] = fmtObj;
    if (!G5.lsSet(G5.LS_PRESETS, presets)) {
      G5.toast("Preset could not be stored (browser storage full or disabled).", true);
    }
  }

  // Shared with the other graph files (they use these names as G5.name)
  G5.savePreset = savePreset;
})();
