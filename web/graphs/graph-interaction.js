// ===== INTERACTIVE GRAPHS 5/9: MOUSE AND KEYBOARD =====
// WHAT: Zoom, move, undo/redo and read values with the mouse.
// USED BY: graph.js (adds more functions to the Graph object).
// IMPORTANT: Values you read are interpolated in Python (/api/graph_query), not estimated here.
/* =============================================================================
 * Group 5 — Interactive graphs, part 5 of 9: Graph interaction (graph-interaction.js)
 *
 * More Graph methods: keyboard point navigation, the live read-out while hovering,
 * undo / redo, zoom and pan within the limits, Plotly event handling and zoom syncing.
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

  /* ----- keyboard point navigation (Inspect Data open) ---------------------- */
  const NAV_ROLES = ["measured", "upper", "pan", "bar", "quant", "flow", "diff"];

  // Lists the visible series that can be stepped through: trace number `t` and point count `n`.
  G5.Graph.prototype.navTargets = function () {
    const targets = [];
    (this.plot.data || []).forEach(function (trace, traceIndex) {
      const meta = trace.meta || {};
      if (NAV_ROLES.indexOf(meta.role) < 0 || trace.visible === false || trace.visible === "legendonly") {
        return;
      }
      const pointCount = meta.role === "pan" ? 1 : (Array.isArray(trace.x) ? trace.x.length : 0);
      if (pointCount) {
        targets.push({ t: traceIndex, n: pointCount });
      }
    });
    return targets;
  };

  // Moves the keyboard cursor: left/right along a series, up/down to another series.
  G5.Graph.prototype.navStep = function (key) {
    const targets = this.navTargets();
    if (!targets.length) {
      this.announce("No data points to step through.");
      return;
    }
    let nav = this.nav;
    let targetIndex = -1;
    if (nav) {
      for (let i = 0; i < targets.length; i++) {
        if (targets[i].t === nav.t) {
          targetIndex = i;
        }
      }
    }
    if (targetIndex < 0) {
      targetIndex = 0;
      nav = { t: targets[0].t, p: 0 };
    } else if (key === "ArrowRight") {
      nav.p = Math.min(nav.p + 1, targets[targetIndex].n - 1);
    } else if (key === "ArrowLeft") {
      nav.p = Math.max(nav.p - 1, 0);
    } else {
      targetIndex = (targetIndex + (key === "ArrowDown" ? 1 : -1) + targets.length) % targets.length;
      nav = { t: targets[targetIndex].t, p: Math.min(nav.p, targets[targetIndex].n - 1) };
    }
    nav.n = targets[targetIndex].n;
    this.nav = nav;
    this.showNav();
  };

  // Describes the point under the keyboard cursor in the same form as a Plotly click event.
  G5.Graph.prototype.navPoint = function () {
    const nav = this.nav;
    const trace = nav && this.plot.data[nav.t];
    if (!trace) {
      return null;
    }
    const p = nav.p;
    // A trace property can be one value for all points or a list with one value per point.
    const pick = function (v) {
      return Array.isArray(v) ? v[p] : v;
    };
    return {
      data: trace, curveNumber: nav.t, pointNumber: p, pointIndex: p, x: trace.x[p], y: trace.y[p],
      customdata: pick(trace.customdata),
      base: pick(trace.base), text: pick(trace.text), xaxis: { _id: trace.xaxis || "x" },
      yaxis: { _id: trace.yaxis || "y" }
    };
  };

  // Highlights the point under the keyboard cursor and reads its values to screen readers.
  G5.Graph.prototype.showNav = function () {
    const point = this.navPoint();
    const rec = point ? this.recordFromPoint(point) : null;
    this.navRec = rec;
    if (!rec) {
      this.announce("This point has no details.");
      return;
    }
    const trace = point.data;
    try {
      window.Plotly.Fx.hover(
        this.plot,
        [{ curveNumber: point.curveNumber, pointNumber: point.pointNumber }],
        (trace.xaxis || "x") + (trace.yaxis || "y")
      );
    } catch (_e) { /* hover not available */ }
    const decimals = this.style.inspector.decimals;
    // A field is [label, value, unit].
    const vals = rec.fields.map(function (f) {
      return f[0] + " " + (G5.fin(f[1]) ? G5.fmt(f[1], f[2] === "%/µm" ? decimals + 3 : decimals) : f[1]) +
        (f[2] ? " " + f[2] : "");
    }).join(", ");
    this.announce(G5.plainText(rec.series) + ". " + rec.type + ". " + vals + ". Point " + (this.nav.p + 1) +
      " of " + this.nav.n + ". Enter pins it.");
  };

  // Pins the point under the keyboard cursor (Enter key).
  G5.Graph.prototype.navPin = function () {
    const self = this;
    if (!this.navRec) {
      return;
    }
    const rec = JSON.parse(JSON.stringify(this.navRec));
    const before = this.state.pins.length;
    this.addPin(rec);
    if (this.state.pins.length > before) {
      this.announce("Pinned as number " + rec.n + ".");
    }
    setTimeout(function () {
      if (self.nav) {
        self.showNav();
      }
    }, 250);
  };

  // Opens or closes the "More" menu (`force` true/false sets it, without `force` it toggles).
  G5.Graph.prototype.toggleMenu = function (force) {
    if (!this.menuEl) {
      return;
    }
    const show = force !== undefined ? !!force : this.menuEl.classList.contains("hidden");
    this.menuEl.classList.toggle("hidden", !show);
    const moreButton = this.root.querySelector('[data-a="more"]');
    if (moreButton) {
      moreButton.setAttribute("aria-expanded", show ? "true" : "false");
      moreButton.classList.toggle("is-on", show);
    }
    if (show) {
      const first = this.menuEl.querySelector("button:not(.hidden)");
      if (first) {
        first.focus();
      }
    }
  };

  // "Read values" mode on the Q3 graph: a click in the plot area reads Q3 at that size
  G5.Graph.prototype.toggleQueryClick = function (force) {
    if (this.kind !== "q3") {
      return;
    }
    const on = force !== undefined ? !!force : !this.state.queryClick;
    this.state.queryClick = on;
    if (!on) {
      this.hideLiveRead();
    }
    if (on) {
      this.state.inspector = true;
      this.inspEl.classList.remove("hidden");
      G5.toast("Read values: move the mouse over the graph to see Q₃ at that particle size; " +
        "click to keep the value below the graph. Esc ends the mode.");
    } else if (this.state.queries.length) {
      G5.toast("Read values off. Results stay below the graph – remove them there (×, Clear all) or with Undo.");
    }
    this.updateToolbar();
    this.render();
  };

  /* ----- live read-out while hovering ("Read values" mode) ------------------
   * The value is computed by the Python backend (/api/graph_query, same interpolation as
   * D10/D50/D90 and the click read-outs). Requests are serialized: while one is running only
   * the latest cursor position is remembered, so fast mouse moves never queue up requests. */

  // Removes the live read-out (guide lines and tooltip) from the plot.
  G5.Graph.prototype.hideLiveRead = function () {
    this._liveWant = null;
    if (this.liveLayer) {
      this.liveLayer.classList.add("hidden");
      this.liveLayer.innerHTML = "";
    }
  };

  // Mouse moved over the plot: works out the particle size under the cursor and asks for Q3 there.
  G5.Graph.prototype.onPlotMove = function (ev) {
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
      this._liveLast = null;
      this.hideLiveRead();
      return;
    }
    let x = xaxis.p2d(px);
    if (!G5.fin(x) || (xaxis.type === "log" && !(x > 0))) {
      this._liveLast = null;
      this.hideLiveRead();
      return;
    }
    // Near a measured sieve aperture (≤ 6 px) the read-out snaps exactly onto it
    const style = this.style;
    let best = 7;
    this.datasets.forEach(function (d) {
      if (style.series[d.key] && !style.series[d.key].visible) {
        return;
      }
      d.points.forEach(function (p) {
        if (p.kind !== "measured" || (xaxis.type === "log" && !(p.x > 0))) {
          return;
        }
        const dist = Math.abs(xaxis.d2p(p.x) - px);
        if (dist < best) {
          best = dist;
          x = p.x;
        }
      });
    });
    this._liveWant = { x: x, cx: ev.clientX - rect.left, cy: ev.clientY - rect.top };
    this._liveLast = this._liveWant;
    this.requestLiveRead();
  };

  // Asks the Python backend for Q3 at the wanted size (one request at a time) and shows it.
  G5.Graph.prototype.requestLiveRead = async function () {
    if (this._liveBusy) {
      return;
    }
    const want = this._liveWant;
    if (!want) {
      return;
    }
    const items = this.queryItems();
    if (!items.length) {
      this.hideLiveRead();
      return;
    }
    this._liveBusy = true;
    try {
      const data = await G5.postJson(
        "/api/graph_query", { query: { type: "size", value: want.x }, items: items }
      );
      if (this._liveWant && this.state.queryClick && !this._destroyed) {
        this.drawLiveRead(want, data.results);
      }
    } catch (_e) { /* a failed hover read-out is simply not shown */ }
    this._liveBusy = false;
    if (this._liveWant && this._liveWant !== want) {
      this.requestLiveRead();
    }
  };

  // Says whether the value was measured, interpolated or only assumed.
  // Short remark behind a live read-out value saying what kind of value it is.
  function liveReadNote(r) {
    if (r.exact_knot) {
      return " <i>(measured)</i>";
    }
    if (r.segment === "assumed_upper") {
      return " <i>(towards assumed x<sub>max</sub>)</i>";
    }
    if (r.segment === "pan") {
      return " <i>(pan interval)</i>";
    }
    return "";
  }

  // Puts the tooltip next to the cursor, flipped to the other side near the right / bottom edge.
  function placeLiveTip(graph, tip, want, offsetX, offsetY) {
    let tipX = offsetX + want.cx + 16;
    let tipY = offsetY + want.cy + 16;
    if (tipX + tip.offsetWidth > graph.wrap.clientWidth - 4) {
      tipX = offsetX + want.cx - 16 - tip.offsetWidth;
    }
    if (tipY + tip.offsetHeight > graph.wrap.clientHeight - 4) {
      tipY = offsetY + want.cy - 16 - tip.offsetHeight;
    }
    tip.style.left = Math.max(2, tipX) + "px";
    tip.style.top = Math.max(2, tipY) + "px";
  }

  // Draws the live read-out: a vertical line at x, one line + dot per batch and the tooltip.
  G5.Graph.prototype.drawLiveRead = function (want, results) {
    const fullLayout = this.plot._fullLayout;
    const style = this.style;
    const decimals = style.inspector.decimals;
    const self = this;
    if (!fullLayout || !fullLayout.xaxis || !fullLayout.yaxis) {
      return;
    }
    const offsetX = this.plot.offsetLeft;
    const offsetY = this.plot.offsetTop;
    const left = offsetX + fullLayout.xaxis._offset;
    const top = offsetY + fullLayout.yaxis._offset;
    const height = fullLayout.yaxis._length;
    const xPix = left + fullLayout.xaxis.d2p(want.x);
    let html = '<div class="g5g-live-vline" style="left:' + xPix + "px;top:" + top + "px;height:" + height +
      'px"></div>';
    const rows = [];
    const modes = {};
    let allExact = results.length > 0;
    results.forEach(function (r) {
      const dataset = self.datasets.filter(function (z) {
        return z.key === r.key;
      })[0];
      const seriesStyle = style.series[r.key] || {};
      const color = G5.esc(seriesStyle.color || "#c0392b");
      const name = G5.esc(G5.plainText(dataset ? G5.seriesName(self.ctx(), dataset) : r.key));
      const swatch = '<span class="g5g-live-sw" style="background:' + color + '"></span>';
      if (!r.ok) {
        allExact = false;
        rows.push(swatch + name + ": <i>outside the data range</i>");
        return;
      }
      if (!r.exact_knot) {
        allExact = false;
      }
      modes[r.mode === "log" ? "logarithmic" : "linear"] = true;
      const yPix = top + fullLayout.yaxis.d2p(r.result);
      if (yPix >= top - 1 && yPix <= top + height + 1) {
        html += '<div class="g5g-live-hline" style="left:' + left + "px;width:" + Math.max(0, xPix - left) +
          "px;top:" + yPix + 'px"></div>' +
          '<div class="g5g-live-dot" style="left:' + xPix + "px;top:" + yPix + "px;background:" + color +
          '"></div>';
      }
      const note = liveReadNote(r);
      rows.push(swatch + name + ": Q₃ = <b>" + G5.esc(G5.fmt(r.result, decimals)) + " %</b>" + note);
    });
    const modeText = Object.keys(modes).join(" / ") || "linear";
    html += '<div class="g5g-live-tip"><b>x = ' + G5.esc(G5.fmt(want.x, decimals)) + " µm</b><br>" +
      rows.join("<br>") +
      "<br><i>" + (allExact ? "Measured sieve aperture" : "Interpolated (" + modeText + ")") +
      " · click to keep</i></div>";
    const layer = this.liveLayer;
    layer.innerHTML = html;
    layer.classList.remove("hidden");
    // Tooltip next to the cursor, flipped to the other side near the right / bottom edge
    const tip = layer.querySelector(".g5g-live-tip");
    placeLiveTip(this, tip, want, offsetX, offsetY);
  };

  // Re-draws the graph on the next animation frame (several requests become one draw).
  G5.Graph.prototype.scheduleRender = function () {
    const self = this;
    if (this._pending) {
      return;
    }
    this._pending = true;
    window.requestAnimationFrame(function () {
      self._pending = false;
      self.render();
    });
  };

  /* ----- undo / redo history (appearance settings + zoom/pan view) ------- */
  // A history step holds the appearance, the zoom/pan view and the read-outs / pinned points
  G5.Graph.prototype.snapshot = function () {
    return {
      style: JSON.stringify(this.style), view: JSON.stringify(G5.currentView(this) || {}),
      marks: JSON.stringify({ q: this.state.queries, p: this.state.pins })
    };
  };

  // Stores the current state as a new undo step (nothing happens when nothing changed).
  G5.Graph.prototype.commit = function () {
    clearTimeout(this._commitTimer);
    this._commitTimer = null;
    if (this._applying || this._destroyed || !this.fig) {
      return;
    }
    const snap = this.snapshot();
    const last = this._last;
    if (last && last.style === snap.style && last.view === snap.view && last.marks === snap.marks) {
      return;
    }
    if (this._last) {
      this.hist.past.push(this._last);
      if (this.hist.past.length > G5.HISTORY_MAX) {
        this.hist.past.shift();
      }
    }
    this.hist.future = [];
    this._last = snap;
    this.updateUndoButtons();
  };

  // Stores an undo step a little later, so that many quick changes become one step.
  G5.Graph.prototype.commitSoon = function () {
    const self = this;
    clearTimeout(this._commitTimer);
    this._commitTimer = setTimeout(function () {
      self.commit();
    }, 450);   // coalesces slider drags
  };

  // Stores a waiting undo step right now.
  G5.Graph.prototype.flushCommit = function () {
    if (this._commitTimer) {
      this.commit();
    }
  };

  // Enables / disables the Undo and Redo buttons.
  G5.Graph.prototype.updateUndoButtons = function () {
    const undoButton = this.root.querySelector('[data-a="undo"]');
    const redoButton = this.root.querySelector('[data-a="redo"]');
    if (undoButton) {
      undoButton.disabled = !this.hist.past.length;
    }
    if (redoButton) {
      redoButton.disabled = !this.hist.future.length;
    }
  };

  // Restores a history step: style, read-outs / pins and then the zoom/pan view.
  G5.Graph.prototype.applySnapshot = function (snap) {
    const self = this;
    this._applying = true;
    this._last = snap;
    this.style = G5.sanitizeStyle(this.ctx(), JSON.parse(snap.style));
    G5.storeStyle(this.id, this.style);
    if (snap.marks) {
      const marks = JSON.parse(snap.marks);
      this.state.queries = Array.isArray(marks.q) ? marks.q : [];
      this.state.pins = Array.isArray(marks.p) ? marks.p : [];
    }
    const view = JSON.parse(snap.view || "{}");
    Promise.resolve(this.render()).then(function () {
      const update = {};
      Object.keys(view).forEach(function (k) {
        update[k + ".range"] = view[k];
        update[k + ".autorange"] = false;
      });
      if (!Object.keys(update).length) {
        return null;
      }
      self._internal = true;
      return window.Plotly.relayout(self.plot, update);
    }).then(function () {
      self._internal = false;
      self._applying = false;
      self.refreshTicks();
      if (G5.Drawer.inst === self) {
        G5.Drawer.render();
      }
      self.updateUndoButtons();
      self.ensureCustomQuantiles();
    }, function () {
      self._internal = false;
      self._applying = false;
    });
  };

  // Goes one step back in the history.
  G5.Graph.prototype.undo = function () {
    this.flushCommit();
    if (!this.hist.past.length) {
      G5.toast("Nothing to undo.");
      return;
    }
    this.hist.future.push(this._last || this.snapshot());
    this.applySnapshot(this.hist.past.pop());
  };

  // Goes one step forward in the history again.
  G5.Graph.prototype.redo = function () {
    this.flushCommit();
    if (!this.hist.future.length) {
      G5.toast("Nothing to redo.");
      return;
    }
    this.hist.past.push(this._last || this.snapshot());
    this.applySnapshot(this.hist.future.pop());
  };

  /* ----- keyboard zoom / pan within the limits ----------------------------- */

  // Lists the axes that have zoom limits, with their default and current range.
  G5.Graph.prototype.limitedAxes = function () {
    const fullLayout = this.plot._fullLayout;
    const defaultRanges = this._defRanges;
    const axes = [];
    if (!fullLayout || !defaultRanges) {
      return axes;
    }
    Object.keys(defaultRanges).forEach(function (k) {
      if (!fullLayout[k] || fullLayout[k].type === "category") {
        return;
      }
      axes.push({
        key: k, def: defaultRanges[k], cur: fullLayout[k].range.slice(), log: fullLayout[k].type === "log",
        floor: true
      });
    });
    return axes;
  };

  // Zooms all axes around the centre of the view (factor below 1 zooms in, above 1 zooms out).
  G5.Graph.prototype.zoomBy = function (factor) {
    const update = {};
    this.limitedAxes().forEach(function (a) {
      const center = (a.cur[0] + a.cur[1]) / 2;
      const halfSpan = (a.cur[1] - a.cur[0]) / 2 * factor;
      update[a.key + ".range"] = G5.clampRange([center - halfSpan, center + halfSpan], a.def, a.log, a.floor);
    });
    if (Object.keys(update).length) {
      window.Plotly.relayout(this.plot, update);
    }
  };

  // Moves the view along the x or y axes (`letter`) by a fraction of the visible span.
  G5.Graph.prototype.panBy = function (letter, frac) {
    const update = {};
    this.limitedAxes().forEach(function (a) {
      if (a.key.charAt(0) !== letter) {
        return;
      }
      const shift = (a.cur[1] - a.cur[0]) * frac;
      update[a.key + ".range"] = G5.clampRange([a.cur[0] + shift, a.cur[1] + shift], a.def, a.log, a.floor);
    });
    if (Object.keys(update).length) {
      window.Plotly.relayout(this.plot, update);
    }
  };

  // Returns the range corrections needed to bring the view back inside the limits (or null).
  G5.Graph.prototype.enforceLimits = function () {
    let update = null;
    this.limitedAxes().forEach(function (a) {
      const clamped = G5.clampRange(a.cur, a.def, a.log, a.floor);
      if (Math.abs(clamped[0] - a.cur[0]) > 1e-9 || Math.abs(clamped[1] - a.cur[1]) > 1e-9) {
        update = update || {};
        update[a.key + ".range"] = clamped;
      }
    });
    return update;
  };

  // Resets style and view to the defaults (can be undone).
  G5.Graph.prototype.resetAll = function () {
    this.resetUndoable(null, "Graph reset to defaults.");
  };

  // Text of the help for keyboard shortcuts.
  // HTML of the "Keyboard shortcuts & tips" box.
  function helpHtml(kind) {
    return '<strong>Keyboard shortcuts</strong> (click the graph first; it is then outlined):' +
      '<table class="g5g-keys"><tr><td><kbd>+</kbd></td><td>Zoom in</td><td><kbd>&minus;</kbd></td>' +
      "<td>Zoom out (limited to a sensible range)</td></tr>" +
      "<tr><td><kbd>&larr;</kbd> <kbd>&rarr;</kbd> <kbd>&uarr;</kbd> <kbd>&darr;</kbd></td><td>Pan</td>" +
      "<td><kbd>0</kbd> / <kbd>R</kbd> / <kbd>Home</kbd></td><td>Reset zoom</td></tr>" +
      "<tr><td><kbd>Ctrl</kbd>+<kbd>Z</kbd></td><td>Undo (zoom, pan, style changes)</td>" +
      "<td><kbd>Ctrl</kbd>+<kbd>Y</kbd> / <kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>Z</kbd></td><td>Redo</td></tr>" +
      "<tr><td><kbd>Shift</kbd>+<kbd>R</kbd></td><td>Reset everything to default (undoable)</td>" +
      "<td><kbd>F</kbd></td><td>Full screen on/off</td></tr>" +
      "<tr><td><kbd>E</kbd></td><td>Edit Graph panel</td><td><kbd>Esc</kbd></td>" +
      "<td>Leave full screen / close panel / deactivate graph</td></tr>" +
      "<tr><td>Mouse wheel</td><td>Zoom (only while the graph is active)</td><td>Drag</td>" +
      "<td>Zoom into a rectangle (or pan in Pan mode)</td></tr>" +
      "<tr><td><kbd>Tab</kbd></td><td>Move the keyboard focus onto the graph (activates it)</td>" +
      "<td>With Inspect Data open: <kbd>&larr;</kbd> <kbd>&rarr;</kbd> / <kbd>&uarr;</kbd> <kbd>&darr;</kbd></td>" +
      "<td>Step through points / switch series; <kbd>Enter</kbd> pins the point</td></tr></table>" +
      '<strong>Tips</strong><ul class="g5d-list" style="margin-left:18px">' +
      "<li>Click the title, an axis title or a legend name directly in the graph to rename it " +
      "(where the text is shown).</li>" +
      "<li>Click a legend symbol to hide/show a series; double-click to show only that series.</li>" +
      "<li>Click any point or bar to pin its exact values below the graph.</li>" +
      (kind === "q3"
        ? "<li><b>Read values</b>: click into the graph to read Q₃ at that particle size " +
          "(Esc ends the mode).</li>"
        : "") +
      "</ul>" +
      '<span class="g5g-hint">On a Mac use &#8984; instead of Ctrl.</span>';
  }

  // Shows or hides the "Keyboard shortcuts & tips" box.
  G5.Graph.prototype.toggleHelp = function (force) {
    const show = force !== undefined ? force : this.helpEl.classList.contains("hidden");
    this.helpEl.classList.toggle("hidden", !show);
    this.root.querySelector('[data-a="help"]').classList.toggle("is-on", show);
    if (show) {
      this.helpEl.innerHTML = helpHtml(this.kind);
    }
  };

  // Called after every style change: saves the style, plans an undo step and a re-draw.
  G5.Graph.prototype.styleChanged = function (opts) {
    this.commitSoon();
    G5.storeStyle(this.id, this.style);
    if (opts && opts.drawer) {
      G5.Drawer.needsRefresh = true;
    }
    this.scheduleRender();
  };

  // The container changed size: re-draw (fixed aspect ratio / full screen) or let Plotly resize.
  G5.Graph.prototype.onResize = function () {
    if (!this.plot || !this.plot.isConnected) {
      return;
    }
    const appearance = this.style.appearance;
    if (appearance.aspect > 0 || this.state.max) {
      this.scheduleRender();
      return;
    }
    try {
      window.Plotly.Plots.resize(this.plot);
    } catch (_e) { /* plot not ready */ }
  };

  // Connects the Plotly events and mouse events of the plot to the Graph methods (done once).
  G5.Graph.prototype.bindPlotEvents = function () {
    const self = this;
    const plotDiv = this.plot;
    this._bound = true;
    plotDiv.on("plotly_click", function (ev) {
      self.onPointClick(ev);
    });
    plotDiv.on("plotly_legendclick", function (ev) {
      return self.onLegendClick(ev, false);
    });
    plotDiv.on("plotly_legenddoubleclick", function (ev) {
      return self.onLegendClick(ev, true);
    });
    plotDiv.on("plotly_relayout", function (ev) {
      self.onRelayout(ev);
    });
    plotDiv.on("plotly_restyle", function (ev) {
      self.onRestyle(ev);
    });
    plotDiv.addEventListener("click", function (ev) {
      self.onCanvasClick(ev);
    });
    plotDiv.addEventListener("mousemove", function (ev) {
      self.onPlotMove(ev);
    });
    plotDiv.addEventListener("mouseleave", function (ev) {
      // Plotly re-renders can fire a spurious mouseleave while the pointer is still over the plot
      const r = plotDiv.getBoundingClientRect();
      if (ev.clientX > r.left && ev.clientX < r.right && ev.clientY > r.top && ev.clientY < r.bottom) {
        return;
      }
      self._liveLast = null;
      self.hideLiveRead();
    });
  };

  // Legend entry renamed by clicking its text in the graph
  G5.Graph.prototype.onRestyle = function (ev) {
    if (this._internal || !Array.isArray(ev) || !ev[0] || !("name" in ev[0])) {
      return;
    }
    const names = [].concat(ev[0].name);
    const traceIndexes = [].concat(ev[1] || []);
    const style = this.style;
    const self = this;
    traceIndexes.forEach(function (traceIndex, j) {
      const trace = self.plot.data[traceIndex];
      const meta = (trace && trace.meta) || {};
      if (!meta.key || !style.series[meta.key] ||
          ["measured", "bar", "flow", "quant", "diff"].indexOf(meta.role) < 0) {
        return;
      }
      const newName = String(names[j % names.length] == null ? "" : names[j % names.length]).trim();
      style.series[meta.key].name = newName ? newName : null;
    });
    this.styleChanged({ drawer: true });
  };

  // Keys of all batches / series of this graph.
  G5.Graph.prototype.seriesKeys = function () {
    return this.datasets.map(function (d) {
      return d.key;
    });
  };

  // Legend click hides/shows a series; double-click shows only that series (or all again).
  G5.Graph.prototype.onLegendClick = function (ev, dbl) {
    const trace = ev && ev.data ? ev.data[ev.curveNumber] : null;
    const meta = (trace && trace.meta) || {};
    const style = this.style;
    if (!meta.key || !style.series[meta.key]) {
      return false;
    }
    if (dbl) {
      const keys = this.seriesKeys();
      const others = keys.filter(function (k) {
        return k !== meta.key;
      });
      const isolated = style.series[meta.key].visible && others.every(function (k) {
        return !style.series[k].visible;
      });
      keys.forEach(function (k) {
        style.series[k].visible = isolated ? true : k === meta.key;
      });
    } else if (meta.role === "upper" && !G5.isMulti(this.ctx())) {
      style.series[meta.key].showExt = style.series[meta.key].showExt === false;
    } else {
      style.series[meta.key].visible = !style.series[meta.key].visible;
    }
    this.styleChanged({ drawer: true });
    return false;
  };

  // Plotly gives positions on a log axis as log10(x); this turns them back into µm.
  function xFromAnnotation(ctx, v) {
    return ctx.style.axes.x.type === "log" && G5.KIND_INFO[ctx.kind].x === "size" ? Math.pow(10, v) : v;
  }

  // Takes over titles that were clicked and changed directly in the graph.
  // Title / axis titles edited by clicking them in the graph; returns true when one was edited.
  function applyTextEdits(style, ev) {
    const textKeys = {
      "title.text": "title", "title.subtitle.text": "subtitle", "xaxis.title.text": "xLabel",
      "yaxis.title.text": "yLabel"
    };
    let textEdited = false;
    Object.keys(textKeys).forEach(function (k) {
      if (k in ev) {
        style.text[textKeys[k]] = String(ev[k] == null ? "" : ev[k]);
        textEdited = true;
      }
    });
    return textEdited;
  }

  // A text label was dragged (`match` = annotation number + moved property); true when stored.
  function applyAnnotationMove(graph, style, figure, ev, k, match) {
    const info = figure.annIndex[+match[1]];
    if (!info) {
      return false;
    }
    if (info.type === "user") {
      const annotation = style.annotations.filter(function (z) {
        return z.id === info.id;
      })[0];
      if (!annotation) {
        return false;
      }
      if (match[2] === "x") {
        annotation.x = xFromAnnotation(graph.ctx(), ev[k]);
      } else {
        annotation[match[2]] = ev[k];
      }
      return true;
    }
    if (info.type === "q") {
      const current = graph.plot.layout.annotations[+match[1]];
      if (current) {
        style.quantiles.labelOffsets[info.name] = { x: xFromAnnotation(graph.ctx(), current.x), y: current.y };
        return true;
      }
    }
    return false;
  }

  // A user-drawn shape (point, line, range, region) was dragged; true when the new place is stored.
  function applyShapeMove(graph, style, figure, match) {
    const info = figure.shapeIndex[+match[1]];
    if (!info || info.type !== "user") {
      return false;
    }
    const annotation = style.annotations.filter(function (z) {
      return z.id === info.id;
    })[0];
    const shape = graph.plot.layout.shapes[+match[1]];
    if (!annotation || !shape) {
      return false;
    }
    if (annotation.type === "point") {
      annotation.x = +shape.xanchor;
      annotation.y = +shape.yanchor;
    } else if (annotation.type === "vline") {
      annotation.x = +shape.x0;
    } else if (annotation.type === "hline") {
      annotation.y = +shape.y0;
    } else if (annotation.type === "xrange") {
      annotation.x = +shape.x0;
      annotation.x2 = +shape.x1;
    } else if (annotation.type === "region") {
      annotation.x = +shape.x0;
      annotation.x2 = +shape.x1;
      annotation.y = +shape.y0;
      annotation.y2 = +shape.y1;
    }
    return true;
  }

  // Copies the entries of `extra` into the relayout update `update` (either may be null).
  function mergeUpdate(update, extra) {
    if (extra) {
      update = update || {};
      Object.keys(extra).forEach(function (k) {
        update[k] = extra[k];
      });
    }
    return update;
  }

  // Plotly reports a layout change: edited titles, dragged labels / shapes, or zoom / pan.
  G5.Graph.prototype.onRelayout = function (ev) {
    if (this._internal || !ev) {
      return;
    }
    const self = this;
    const style = this.style;
    let changed = false;
    const figure = this.fig;
    // Title / axis titles edited by clicking them in the graph
    if (applyTextEdits(style, ev)) {
      this.styleChanged({ drawer: true });
      return;
    }
    Object.keys(ev).forEach(function (k) {
      const annotationMatch = /^annotations\[(\d+)\]\.(x|y|ax|ay)$/.exec(k);
      if (annotationMatch && figure) {
        if (applyAnnotationMove(self, style, figure, ev, k, annotationMatch)) {
          changed = true;
        }
        return;
      }
      const shapeMatch = /^shapes\[(\d+)\]\.(x0|x1|y0|y1|xanchor|yanchor)$/.exec(k);
      if (shapeMatch && figure) {
        if (applyShapeMove(self, style, figure, shapeMatch)) {
          changed = true;
        }
      }
    });
    if (changed) {
      G5.storeStyle(this.id, style);
      G5.Drawer.needsRefresh = G5.Drawer.inst === this;
      if (G5.Drawer.inst === this) {
        G5.Drawer.needsRefresh = false;
        G5.Drawer.render();
      }
    }
    const rangeEvent = Object.keys(ev).some(function (k) {
      return /^[xy]axis\d*\.(range|autorange)/.test(k);
    });
    if (rangeEvent) {
      this.hideLiveRead();
    }
    if (!rangeEvent || this._applying) {
      return;
    }
    const xEvent = ("xaxis.range[0]" in ev) || ("xaxis.range" in ev) || ("xaxis.autorange" in ev);
    // Runs when the zoom / pan step is complete (after a possible correction of the ranges).
    const done = function () {
      self.rememberRanges();
      self.commitSoon();   // a burst of wheel/keyboard zoom steps becomes one undo step
      // Zoom synchronisation of the particle-size axis between related graphs
      if (xEvent && !G5.syncing && G5.PREFS.sync && self.syncGroup && figure && figure.sizeAxes &&
          figure.sizeAxes.length) {
        self.broadcastZoom();
      }
    };
    let limits = this.enforceLimits();
    limits = mergeUpdate(limits, this.panSpanFix());
    limits = mergeUpdate(limits, this.tickUpdate(limits));
    if (limits) {
      this._internal = true;
      window.Plotly.relayout(this.plot, limits).then(function () {
        self._internal = false;
        done();
      }, function () {
        self._internal = false;
      });
    } else {
      done();
    }
  };

  // True when two lists of numbers are equal (apart from tiny rounding differences).
  function sameNums(a, b) {
    if (!Array.isArray(a) || !Array.isArray(b) || a.length !== b.length) {
      return false;
    }
    for (let i = 0; i < a.length; i++) {
      if (Math.abs(+a[i] - +b[i]) > 1e-9 * Math.max(1, Math.abs(+b[i]))) {
        return false;
      }
    }
    return true;
  }

  // Tick values/labels for the visible range of the log particle-size axes (`pending` holds
  // range corrections that are about to be applied in the same relayout call).
  G5.Graph.prototype.tickUpdate = function (pending) {
    const fullLayout = this.plot._fullLayout;
    const figure = this.fig;
    let update = null;
    if (!fullLayout || !figure || !figure.logTickAxes || !figure.logTickAxes.length) {
      return null;
    }
    figure.logTickAxes.forEach(function (k) {
      if (!fullLayout[k]) {
        return;
      }
      const range = (pending && pending[k + ".range"]) || fullLayout[k].range;
      const ticks = G5.logSizeTicks(range);
      if (!ticks || !ticks.vals.length) {
        return;
      }
      // Only relayout when the ticks really change: Plotly.js v4 reports a tick-only relayout
      // as a new relayout event, so an unconditional update would loop forever.
      const currentVals = fullLayout[k].tickvals;
      const currentMinor = fullLayout[k].minor && fullLayout[k].minor.tickvals;
      if (fullLayout[k].tickmode === "array" && sameNums(currentVals, ticks.vals) &&
          sameNums(currentMinor, ticks.minor)) {
        return;
      }
      update = update || {};
      update[k + ".tickmode"] = "array";
      update[k + ".tickvals"] = ticks.vals;
      update[k + ".ticktext"] = ticks.text;
      update[k + ".minor.tickmode"] = "array";
      update[k + ".minor.tickvals"] = ticks.minor;
    });
    return update;
  };

  // Applies new tick labels for the current view (returns a promise).
  G5.Graph.prototype.refreshTicks = function () {
    const self = this;
    const update = this.tickUpdate(null);
    if (!update) {
      return Promise.resolve();
    }
    this._internal = true;
    return window.Plotly.relayout(this.plot, update).then(function () {
      self._internal = false;
    }, function () {
      self._internal = false;
    });
  };

  // Ranges after the last completed zoom/pan step (used to keep the zoom level when panning
  // against a limit: Plotly stops the edge at minallowed/maxallowed but would otherwise keep
  // moving the opposite edge and squeeze the view).
  G5.Graph.prototype.rememberRanges = function () {
    const previous = this._prevRanges = {};
    this.limitedAxes().forEach(function (a) {
      previous[a.key] = a.cur;
    });
  };

  // Panning against a limit must not squeeze the view: returns the ranges that keep the old span.
  G5.Graph.prototype.panSpanFix = function () {
    if (this.state.dragmode !== "pan" || this.state.queryClick || !this._prevRanges) {
      return null;
    }
    const previous = this._prevRanges;
    let update = null;
    this.limitedAxes().forEach(function (a) {
      const prevRange = previous[a.key];
      if (!prevRange || !(a.def[1] > a.def[0])) {
        return;
      }
      const prevSpan = prevRange[1] - prevRange[0];
      const curSpan = a.cur[1] - a.cur[0];
      if (!(curSpan < prevSpan * (1 - 1e-6))) {
        return;            // span unchanged: an ordinary pan
      }
      const bounds = G5.axisBounds(a.def, a.log, a.floor);
      const eps = (bounds[1] - bounds[0]) * 1e-6;
      if (a.cur[0] <= bounds[0] + eps) {
        update = update || {};
        update[a.key + ".range"] = [bounds[0], Math.min(bounds[0] + prevSpan, bounds[1])];
      } else if (a.cur[1] >= bounds[1] - eps) {
        update = update || {};
        update[a.key + ".range"] = [Math.max(bounds[1] - prevSpan, bounds[0]), bounds[1]];
      }
    });
    return update;
  };

  // Visible particle-size range of the x axis in µm (also when the axis is logarithmic).
  G5.Graph.prototype.currentSizeRange = function () {
    const fullLayout = this.plot._fullLayout;
    if (!fullLayout || !fullLayout.xaxis) {
      return null;
    }
    const r = fullLayout.xaxis.range.slice();
    return fullLayout.xaxis.type === "log" ? [Math.pow(10, r[0]), Math.pow(10, r[1])] : r;
  };

  // Gives the related graphs (same sync group) the same particle-size range as this graph.
  G5.Graph.prototype.broadcastZoom = function () {
    const self = this;
    const sizeRange = this.currentSizeRange();
    if (!sizeRange) {
      return;
    }
    G5.syncing = true;
    const jobs = [];
    G5.registry.forEach(function (g) {
      if (g === self || g.syncGroup !== self.syncGroup || !g.fig || !g.fig.sizeAxes.length ||
          !g.plot.isConnected) {
        return;
      }
      const fullLayout = g.plot._fullLayout;
      if (!fullLayout || !fullLayout.xaxis) {
        return;
      }
      let lo = sizeRange[0];
      const hi = sizeRange[1];
      if (fullLayout.xaxis.type === "log") {
        if (!(lo > 0)) {
          lo = Math.max(hi / 1e4, 1e-3);
        }
        jobs.push(window.Plotly.relayout(g.plot, { "xaxis.range": [G5.log10(lo), G5.log10(hi)] }));
      } else {
        jobs.push(window.Plotly.relayout(g.plot, { "xaxis.range": [lo, hi] }));
      }
    });
    Promise.all(jobs).then(function () {
      G5.syncing = false;
    }, function () {
      G5.syncing = false;
    });
  };

  // Back to the default view (and the related graphs follow when zoom sync is on).
  G5.Graph.prototype.resetZoom = function () {
    const self = this;
    if (!this.fig) {
      return;
    }
    this.state.uirev += 1;
    Promise.resolve(this.render()).then(function () {
      self.commit();
      if (G5.PREFS.sync && self.syncGroup) {
        self.broadcastZoom();
      }
    });
  };

  // "Fit all data": lets Plotly choose the ranges so that every plotted point is visible.
  G5.Graph.prototype.autoscale = function () {
    const update = {};
    const layout = this.fig ? this.fig.layout : {};
    Object.keys(layout).forEach(function (k) {
      if (/^[xy]axis\d*$/.test(k)) {
        update[k + ".autorange"] = layout[k].autorange === "reversed" ? "reversed" : true;
      }
    });
    window.Plotly.relayout(this.plot, update);
  };
})();
