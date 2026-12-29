/* =============================================================================
 * Group 5 — Interactive graphs, part 4 of 9: Graph instances (graph.js)
 *
 * The Graph object (one per graph on the page): registry of all graphs, the HTML around
 * the plot, the toolbar, rendering with Plotly, the reading guide and the data table.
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
   * Graph instances: DOM, rendering, interaction, inspector, queries
   * ---------------------------------------------------------------------- */
  const registry = new Map();   // graph id -> Graph
  G5.syncing = false;
  G5.activeGraph = null;      // graph that receives scroll-zoom and keyboard shortcuts
  const HISTORY_MAX = 100;

  /*
   * Zoom limits: the view may extend at most 1 decade (log axes) or half the default span
   * (linear axes) beyond the application's default range on each side; zooming in stops at
   * 0.02 decades or 1/1000 of the default span. `def` and `r` are in Plotly axis units.
   */
  // Outer zoom/pan bounds of an axis in Plotly axis units. On a linear axis whose default
  // range starts at or above 0 the lower bound never goes below 0 (no negative particle
  // sizes, Q3 percentages, q3 densities or flow values are ever shown, on x or y).
  function axisBounds(def, isLog, floorZero) {
    const span0 = def[1] - def[0];
    const margin = isLog ? 0.25 : span0 * 0.5;
    let lo = def[0] - margin;
    const hi = def[1] + margin;
    if (floorZero && !isLog && def[0] >= 0) {
      lo = Math.max(0, lo);
    }
    return [lo, hi];
  }

  // Moves / shrinks the axis range `r` so that it stays inside the zoom limits of the axis.
  function clampRange(r, def, isLog, floorZero) {
    if (!Array.isArray(r) || !Array.isArray(def) || !(def[1] > def[0])) {
      return r;
    }
    const span0 = def[1] - def[0];
    const bounds = axisBounds(def, isLog, floorZero);
    const lo = bounds[0];
    const hi = bounds[1];
    const maxSpan = hi - lo;
    const minSpan = isLog ? 0.02 : span0 / 1000;
    let a = Math.min(r[0], r[1]);
    let b = Math.max(r[0], r[1]);
    if (!isFinite(a) || !isFinite(b)) {
      return [def[0], def[1]];
    }
    const span = b - a;
    if (span > maxSpan) {
      a = lo;
      b = hi;
    } else if (span < minSpan) {
      const center = (a + b) / 2;
      a = center - minSpan / 2;
      b = center + minSpan / 2;
    }
    if (a < lo) {
      b += lo - a;
      a = lo;
    }
    if (b > hi) {
      a -= b - hi;
      b = hi;
    }
    return [a, b];
  }

  // Marks one graph as the active one (it gets the outline, scroll-zoom and shortcuts).
  function setActiveGraph(g) {
    if (G5.activeGraph === g) {
      return;
    }
    if (G5.activeGraph && G5.activeGraph.root) {
      G5.activeGraph.root.classList.remove("g5g-active");
    }
    G5.activeGraph = g;
    if (g && g.root) {
      g.root.classList.add("g5g-active");
    }
  }

  // A click inside a graph activates it (scroll-zoom + shortcuts); a click elsewhere deactivates.
  document.addEventListener("mousedown", function (e) {
    const target = e.target;
    if (!target || !target.closest) {
      return;
    }
    if (target.closest("#g5g-drawer") || target.closest("#g5g-toasts")) {
      return;
    }
    const root = target.closest(".g5g");
    let clickedGraph = null;
    if (root) {
      registry.forEach(function (graph) {
        if (graph.root === root) {
          clickedGraph = graph;
        }
      });
    }
    const inMenu = target.closest(".g5g-more");
    registry.forEach(function (graph) {
      if (!inMenu || !graph.root.contains(inMenu)) {
        graph.toggleMenu(false);
      }
    });
    setActiveGraph(clickedGraph);
  }, true);

  // One interactive graph: `slot` is the page element it is put into, `spec` describes the data.
  function Graph(slot, spec) {
    this.slot = slot;
    this.id = spec.id;
    this.state = {
      pins: [], queries: [], dragmode: "zoom", spikes: false, queryClick: false, max: false, uirev: 1,
      inspector: false, pinSeq: 0
    };
    this.qcache = new Map();
    this._pending = false;
    this._destroyed = false;
    this.buildDom();
    this.setData(spec);
  }

  // The "context" of the graph: everything the figure builders and helpers need to know.
  Graph.prototype.ctx = function () {
    return {
      id: this.id, kind: this.kind, datasets: this.datasets, extra: this.extra, style: this.style,
      state: this.state, qcache: this.qcache
    };
  };

  // Text that identifies the plotted data: it changes when the data (or `stateKey`) changes.
  function dataSignature(datasets, stateKey) {
    const signatures = datasets.map(function (d) {
      return d.signature;
    });
    return signatures.join(",") + (stateKey ? "|" + stateKey : "");
  }

  // Gives the graph (new) data and draws it; resets zoom, pins and history when the data changed.
  Graph.prototype.setData = function (spec) {
    // stateKey (optional): changes when derived content changes without new data (e.g. another reference batch)
    const oldSig = dataSignature(this.datasets || [], this.spec && this.spec.stateKey);
    this.spec = spec;
    this.kind = spec.kind;
    this.datasets = spec.datasets || [];
    this.extra = spec.extra || null;
    this.syncGroup = spec.sync || null;
    this.staticPng = spec.staticPng || null;
    const newSig = dataSignature(this.datasets, spec.stateKey);
    if (spec.freshStyle && this._styleSig !== newSig) {
      // Each new calculation starts from the default ("original") look, exactly like the
      // sieve-comparison graphs; customizations only apply to the data they were made for.
      delete G5.STYLES[this.id];
      G5.persistStyles();
    }
    this._styleSig = newSig;
    this.style = G5.sanitizeStyle(this.ctx(), G5.STYLES[this.id]);
    if (oldSig !== newSig) {
      // New experimental data: forget the old zoom window (Plotly would otherwise keep it via
      // uirevision and show an empty part of the new graph), pins, queries and undo history.
      this.state.uirev += 1;
      this._prevRanges = null;
    }
    if (oldSig && oldSig !== newSig) {
      // New experimental data: pinned values and query results referred to the old dataset
      this.state.pins = [];
      this.state.queries = [];
      this.nav = null;
      this.navRec = null;
      this.hist = { past: [], future: [] };
      this._last = null;
      if (this.updateUndoButtons) {
        this.updateUndoButtons();
      }
    }
    this.root.setAttribute("data-kind", this.kind);
    this.updateToolbar();
    this.render();
    this.ensureCustomQuantiles();
  };

  // Uniform inline SVG icons (1.75px stroke, inherits button text colour)
  const ICO_EDIT = '<svg class="icon-svg" viewBox="0 0 24 24" aria-hidden="true">' +
    '<path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4Z"/></svg>';
  const ICO_READ = '<svg class="icon-svg" viewBox="0 0 24 24" aria-hidden="true">' +
    '<circle cx="12" cy="12" r="8"/><line x1="12" y1="2" x2="12" y2="6"/><line x1="12" y1="18" x2="12" y2="22"/>' +
    '<line x1="2" y1="12" x2="6" y2="12"/><line x1="18" y1="12" x2="22" y2="12"/></svg>';
  const ICO_UNDO = '<svg class="icon-svg" viewBox="0 0 24 24" aria-hidden="true">' +
    '<path d="M9 14 4 9l5-5"/><path d="M4 9h10.5a5.5 5.5 0 0 1 0 11H11"/></svg>';
  const ICO_REDO = '<svg class="icon-svg" viewBox="0 0 24 24" aria-hidden="true">' +
    '<path d="m15 14 5-5-5-5"/><path d="M20 9H9.5a5.5 5.5 0 0 0 0 11H13"/></svg>';
  const ICO_MORE = '<svg class="icon-svg" viewBox="0 0 24 24" aria-hidden="true">' +
    '<circle cx="5" cy="12" r="1.25"/><circle cx="12" cy="12" r="1.25"/><circle cx="19" cy="12" r="1.25"/></svg>';

  // HTML of the toolbar above the plot (main buttons, view buttons and the "More" menu).
  function toolbarHtml() {
    return '<div class="g5g-toolbar" role="toolbar" aria-label="Graph tools">' +
      '<span class="g5g-grp" role="group" aria-label="Main actions">' +
      '<button type="button" class="g5g-btn g5g-btn-main" data-a="edit" ' +
      'title="Change colours, titles, axes, legend … (E)">' + ICO_EDIT + "<span>Edit Graph</span></button>" +
      '<button type="button" class="g5g-btn g5g-read-btn hidden" data-a="read" aria-pressed="false" ' +
      'title="Move the mouse over the graph to see Q₃ at any particle size; click to keep the value">' +
      ICO_READ + "<span>Read values</span></button>" +
      '<button type="button" class="g5g-btn" data-a="inspect" aria-pressed="false" ' +
      'title="Show pinned points and read-outs below the graph">Inspect Data</button>' +
      '<button type="button" class="g5g-btn" data-a="export" ' +
      'title="Save as PNG, SVG, PDF, HTML, CSV or JSON">Export</button>' +
      "</span>" +
      '<span class="g5g-grp" role="group" aria-label="View">' +
      '<button type="button" class="g5g-btn" data-a="undo" title="Undo (Ctrl+Z)" disabled>' +
      ICO_UNDO + "<span>Undo</span></button>" +
      '<button type="button" class="g5g-btn" data-a="redo" title="Redo (Ctrl+Y or Ctrl+Shift+Z)" disabled>' +
      ICO_REDO + "<span>Redo</span></button>" +
      '<span class="g5g-seg"><button type="button" class="g5g-btn" data-a="mode-zoom" aria-pressed="false" ' +
      'title="Drag a rectangle to zoom in">Zoom</button>' +
      '<button type="button" class="g5g-btn" data-a="mode-pan" aria-pressed="false" ' +
      'title="Drag to move the view">Pan</button></span>' +
      '<button type="button" class="g5g-btn" data-a="reset-zoom" ' +
      'title="Back to the default view (0, R or Home; double-click in the graph)">Reset Zoom</button>' +
      '<button type="button" class="g5g-btn" data-a="max" ' +
      'title="Enlarge to full window (F; Esc to close)">Full Screen</button>' +
      "</span>" +
      '<span class="g5g-sep"></span>' +
      '<span class="g5g-more"><button type="button" class="g5g-btn" data-a="more" aria-haspopup="true" ' +
      'aria-expanded="false" title="More view and style options">' + ICO_MORE + "<span>More</span></button>" +
      moreMenuHtml() +
      "</span>" +
      "</div>";
  }

  // HTML of the drop-down menu behind the "More" button.
  function moreMenuHtml() {
    return '<div class="g5g-menu hidden" role="menu" aria-label="More graph options">' +
      '<button type="button" class="g5g-btn" role="menuitem" data-a="spikes">Crosshair: off' +
      '<span class="g5g-menu-hint">Guide lines that follow the cursor</span></button>' +
      '<button type="button" class="g5g-btn" role="menuitem" data-a="autoscale">Fit all data' +
      '<span class="g5g-menu-hint">Zoom so every plotted point is visible (can differ from Reset Zoom)</span>' +
      "</button>" +
      '<button type="button" class="g5g-btn g5g-sync hidden" role="menuitem" data-a="sync">Sync zoom' +
      '<span class="g5g-menu-hint">Zoom the particle-size axis of related graphs together</span></button>' +
      '<div class="g5g-menu-sep"></div>' +
      '<button type="button" class="g5g-btn" role="menuitem" data-a="load-style">Apply a style preset …' +
      '<span class="g5g-menu-hint">Publication, black &amp; white, colour-blind friendly …</span></button>' +
      '<button type="button" class="g5g-btn" role="menuitem" data-a="save-style">Save current style …</button>' +
      '<button type="button" class="g5g-btn" role="menuitem" data-a="reset-style">Reset style to default' +
      '<span class="g5g-menu-hint">Can be undone</span></button>' +
      '<div class="g5g-menu-sep"></div>' +
      '<button type="button" class="g5g-btn g5g-static hidden" role="menuitem" data-a="static">' +
      "Original report image (PNG)</button>" +
      '<button type="button" class="g5g-btn" role="menuitem" data-a="help">' +
      "Keyboard shortcuts &amp; tips</button>" +
      "</div>";
  }

  // HTML of everything below the toolbar: help box, plot area, screen-reader texts, notes, table.
  function plotAreaHtml() {
    return '<div class="g5g-help hidden"></div>' +
      '<div class="g5g-plotwrap" tabindex="0" role="group" aria-roledescription="interactive graph">' +
      '<button type="button" class="g5g-close-max hidden" data-a="max">&times; Close full screen</button>' +
      '<div class="g5g-badge" title="Scroll = zoom, + / − = zoom, Ctrl+Z = undo, ? = all shortcuts">' +
      "Active (Esc to leave)</div>" +
      '<div class="g5g-wheelhint">Click the graph first to zoom with the mouse wheel</div>' +
      '<div class="g5g-plot" aria-hidden="true"></div>' +
      '<div class="g5g-livelayer hidden" aria-hidden="true"></div></div>' +
      '<p class="g5g-sr g5g-summary"></p>' +
      '<p class="g5g-sr g5g-navinfo">Open Inspect Data to step through the data points with the arrow keys: ' +
      "left and right move along a series, up and down switch series, Enter pins the point.</p>" +
      '<div class="g5g-sr g5g-live" role="status" aria-live="polite"></div>' +
      '<div class="g5g-key" aria-label="Value types in this graph"></div>' +
      '<div class="g5g-notes"></div>' +
      '<details class="g5g-tableview"><summary>Show data as table</summary>' +
      '<div class="g5g-tv-body"></div></details>' +
      '<div class="g5g-inspector hidden"></div>';
  }

  // Remembers the important child elements of the graph and links the screen-reader texts.
  function linkGraphElements(graph, root) {
    graph.root = root;
    graph.plot = root.querySelector(".g5g-plot");
    graph.wrap = root.querySelector(".g5g-plotwrap");
    graph.notesEl = root.querySelector(".g5g-notes");
    graph.inspEl = root.querySelector(".g5g-inspector");
    graph.keyEl = root.querySelector(".g5g-key");
    graph.menuEl = root.querySelector(".g5g-menu");
    graph.sumEl = root.querySelector(".g5g-summary");
    graph.liveEl = root.querySelector(".g5g-live");
    graph.liveLayer = root.querySelector(".g5g-livelayer");
    graph.tvEl = root.querySelector(".g5g-tableview");
    const summaryId = "g5g-s-" + G5.uid();
    graph.sumEl.id = summaryId;
    root.querySelector(".g5g-navinfo").id = summaryId + "n";
    graph.wrap.setAttribute("aria-describedby", summaryId + " " + summaryId + "n");
  }

  // Listeners for keyboard focus, the data table and the "How to read this graph" box.
  function bindFocusAndTableEvents(graph) {
    // Keyboard access: focusing the graph activates it (zoom/pan/undo shortcuts, point navigation)
    graph.wrap.addEventListener("focus", function () {
      setActiveGraph(graph);
    });
    graph.wrap.addEventListener("blur", function () {
      try {
        window.Plotly.Fx.unhover(graph.plot);
      } catch (_e) { /* not ready */ }
    });
    graph.tvEl.addEventListener("toggle", function () {
      if (graph.tvEl.open) {
        graph.renderTable(true);
      }
    });
    graph._readOpen = false;
    // Remember whether the "How to read this graph" box is open across re-renders
    graph.notesEl.addEventListener("toggle", function (e) {
      if (e.target && e.target.classList && e.target.classList.contains("g5g-read")) {
        graph._readOpen = e.target.open;
      }
    }, true);
  }

  // Listeners for the toolbar buttons (every element with data-a) and for the inspector panel.
  function bindToolbarAndInspectorEvents(graph, root) {
    root.addEventListener("click", function (e) {
      const button = e.target.closest("[data-a]");
      if (!button || !root.contains(button)) {
        return;
      }
      const actionName = button.getAttribute("data-a");
      if (actionName !== "more") {
        graph.toggleMenu(false);
      }
      graph.action(actionName, button);
    });
    graph.inspEl.addEventListener("click", function (e) {
      graph.inspectorClick(e);
    });
    graph.inspEl.addEventListener("change", function (e) {
      graph.inspectorChange(e);
    });
    graph.inspEl.addEventListener("keydown", function (e) {
      if (e.key === "Enter" && e.target.matches("input[data-q]")) {
        e.preventDefault();
        graph.runQuery(e.target.getAttribute("data-q"));
      }
    });
  }

  // Mouse-wheel zoom only after the graph was clicked: block the wheel before Plotly sees it.
  function bindWheelGuard(graph) {
    graph.wrap.addEventListener("wheel", function (e) {
      if (G5.activeGraph === graph) {
        return;
      }
      e.stopPropagation();
      graph.hintEl.classList.add("is-on");
      clearTimeout(graph._hintTimer);
      graph._hintTimer = setTimeout(function () {
        graph.hintEl.classList.remove("is-on");
      }, 1400);
    }, { capture: true, passive: true });
  }

  // Re-draws the graph when its container changes size (if the browser supports it).
  function watchResize(graph) {
    if (window.ResizeObserver) {
      graph._ro = new ResizeObserver(G5.debounce(function () {
        if (!graph._destroyed) {
          graph.onResize();
        }
      }, 120));
      graph._ro.observe(graph.wrap);
    }
  }

  // Creates the HTML around the plot, puts it into the page and attaches all listeners.
  Graph.prototype.buildDom = function () {
    const root = document.createElement("div");
    root.className = "g5g";
    root.setAttribute("data-gid", this.id);
    root.innerHTML = toolbarHtml() + plotAreaHtml();
    linkGraphElements(this, root);
    bindFocusAndTableEvents(this);
    this.slot.innerHTML = "";
    this.slot.appendChild(root);
    this.slot.setAttribute("data-mounted", "1");
    bindToolbarAndInspectorEvents(this, root);
    this.hist = { past: [], future: [] };
    this._last = null;
    this._commitTimer = null;
    this.helpEl = root.querySelector(".g5g-help");
    this.hintEl = root.querySelector(".g5g-wheelhint");
    bindWheelGuard(this);
    watchResize(this);
  };

  // Updates the toolbar buttons (pressed / hidden / label) to match the current state.
  Graph.prototype.updateToolbar = function () {
    const root = this.root;
    const state = this.state;
    // Shows a button as pressed or not pressed.
    const setPressed = function (actionName, on) {
      const button = root.querySelector('[data-a="' + actionName + '"]');
      if (!button) {
        return;
      }
      button.classList.toggle("is-on", !!on);
      if (button.hasAttribute("aria-pressed")) {
        button.setAttribute("aria-pressed", on ? "true" : "false");
      }
    };
    // Changes the text of a button (its first text node, so a hint inside the button stays).
    const setLabel = function (actionName, text) {
      const button = root.querySelector('[data-a="' + actionName + '"]');
      if (button && button.firstChild) {
        button.firstChild.nodeValue = text;
      }
    };
    setPressed("mode-zoom", state.dragmode === "zoom" && !state.queryClick);
    setPressed("mode-pan", state.dragmode === "pan" && !state.queryClick);
    setPressed("spikes", state.spikes);
    setLabel("spikes", "Crosshair: " + (state.spikes ? "on" : "off"));
    setPressed("inspect", state.inspector);
    setPressed("read", state.queryClick);
    root.querySelector('[data-a="read"]').classList.toggle("hidden", this.kind !== "q3");
    root.classList.toggle("g5g-querying", !!state.queryClick);
    root.querySelector('[data-a="sync"]').classList.toggle("hidden", !this.syncGroup);
    setPressed("sync", G5.PREFS.sync);
    setLabel("sync", "Sync zoom: " + (G5.PREFS.sync ? "on" : "off"));
    root.querySelector('[data-a="static"]').classList.toggle("hidden", !this.staticPng);
    root.querySelector(".g5g-close-max").classList.toggle("hidden", !state.max);
    const noZoom = this.kind === "flow";
    root.querySelector('[data-a="spikes"]').disabled = noZoom;
  };

  // Width and height of the plot in pixels (width null = use the full available width).
  Graph.prototype.plotSize = function () {
    const appearance = this.style.appearance;
    if (this.state.max) {
      const toolbar = this.root.querySelector(".g5g-toolbar");
      return {
        width: null,
        height: Math.max(300, window.innerHeight - (toolbar ? toolbar.offsetHeight : 40) - 70)
      };
    }
    const width = appearance.width > 0 ? appearance.width : (this.wrap.clientWidth || 800);
    const height = appearance.aspect > 0 ? Math.round(width / appearance.aspect) : appearance.height;
    return { width: appearance.width > 0 ? appearance.width : null, height: G5.clamp(height, 200, 4000) };
  };

  // Stores the default axis ranges of a new figure and sets Plotly's hard zoom / pan limits.
  function prepareAxisLimits(graph, figure) {
    // Copy of the default axis ranges (Plotly mutates the layout object while zooming)
    graph._defRanges = {};
    const defaultRanges = graph._defRanges;
    Object.keys(figure.layout).forEach(function (k) {
      if (/^[xy]axis\d*$/.test(k) && Array.isArray(figure.layout[k].range)) {
        defaultRanges[k] = figure.layout[k].range.slice();
      }
    });
    // Hard zoom-out / pan limits: Plotly itself stops wheel zoom, drag zoom and panning at
    // these bounds (minallowed/maxallowed), so the view is physically locked instead of
    // overshooting and snapping back. enforceLimits() remains as a fallback.
    Object.keys(defaultRanges).forEach(function (k) {
      const axis = figure.layout[k];
      if (!axis || axis.type === "category" || !(defaultRanges[k][1] > defaultRanges[k][0])) {
        return;
      }
      const bounds = axisBounds(defaultRanges[k], axis.type === "log", true);
      axis.minallowed = bounds[0];
      axis.maxallowed = bounds[1];
    });
  }

  // Sets the size of the plot element and writes the same size into the figure layout.
  function applyPlotSize(graph, figure) {
    const size = graph.plotSize();
    graph.plot.style.height = size.height + "px";
    graph.plot.style.width = size.width ? size.width + "px" : "100%";
    graph.wrap.classList.toggle("g5g-fixedwidth", !!size.width);
    figure.layout.height = size.height;
    if (size.width) {
      figure.layout.width = size.width;
    }
    figure.layout.autosize = !size.width;
  }

  // Updates the texts around the plot: value-type key, summary, table and reading guide.
  function renderSurroundings(graph, figure) {
    const notes = figure.notes.slice();
    graph.datasets.forEach(function (d) {
      if (d.interpolation_note && (graph.kind === "q3" || graph.kind === "q3d")) {
        notes.push(d.name + ": " + d.interpolation_note);
      }
    });
    const keyHtml = valueTypeKey(graph.ctx());
    if (keyHtml !== graph._keyHtml) {
      graph.keyEl.innerHTML = keyHtml;
      graph._keyHtml = keyHtml;
    }
    const summary = graphSummary(graph.ctx());
    graph.sumEl.textContent = summary;
    graph.wrap.setAttribute("aria-label", G5.graphTitle(graph.ctx()) + " – " + G5.KIND_INFO[graph.kind].label);
    if (graph.tvEl.open) {
      graph.renderTable(false);
    }
    const readHtml = readGuide(graph.kind, notes, graph._readOpen);
    if (readHtml !== graph._readHtml || !graph.notesEl.querySelector(".g5g-read")) {
      graph.notesEl.innerHTML = readHtml;
      graph._readHtml = readHtml;
    }
  }

  // Builds the Plotly figure from data + style and draws it; returns Plotly's promise.
  Graph.prototype.render = function () {
    if (this._destroyed || !G5Graphs.available()) {
      return;
    }
    const self = this;
    let figure;
    try {
      figure = G5.buildFigure(this.ctx());
    } catch (err) {
      this.notesEl.innerHTML = '<div class="g5g-note g5g-note-err">Graph could not be rendered: ' +
        G5.esc(err.message) + "</div>";
      this._readHtml = null;
      return;
    }
    this.fig = figure;
    prepareAxisLimits(this, figure);
    applyPlotSize(this, figure);
    renderSurroundings(this, figure);
    this._internal = true;
    this._textEdit = G5.textEditFor(figure);
    // Plotly shows a grey "Click to enter Plot subtitle" placeholder when the title is editable
    // and no subtitle is set; hide it (subtitles can still be added in Edit Graph → Title & Labels).
    const title = figure.layout.title;
    this.root.classList.toggle("g5g-nosub", !(title && title.subtitle && title.subtitle.text));
    const plotPromise = window.Plotly.react(
      this.plot, figure.data, figure.layout, G5.plotConfig(false, this._textEdit)
    );
    plotPromise.then(function () {
      self._internal = false;
      if (!self._bound) {
        self.bindPlotEvents();
      }
      if (!self._last && !self._applying) {
        self._last = self.snapshot();
      }
      self.rememberRanges();
    }, function (err) {
      self._internal = false;
      self.notesEl.innerHTML += '<div class="g5g-note g5g-note-err">Rendering error: ' +
        G5.esc(err && err.message ? err.message : err) + "</div>";
      self._readHtml = null;
    });
    if (this.state.inspector) {
      this.renderInspector();
    }
    if (G5.Drawer.inst === this && G5.Drawer.needsRefresh) {
      G5.Drawer.needsRefresh = false;
      G5.Drawer.render();
    }
    return plotPromise;
  };

  // Value-type key below the graph: which kinds of numbers the graph shows
  function valueTypeKey(ctx) {
    const style = ctx.style;
    const kind = ctx.kind;
    let list = [];
    const anyQuantile = style.quantiles.D10 || style.quantiles.D50 || style.quantiles.D90 ||
      (style.quantiles.custom || []).length;
    if (kind === "q3") {
      list = ["measured"];
      if (anyQuantile) {
        list.push("interpolated");
      }
      list.push("assumed");
      if (style.axes.x.type !== "log") {
        list.push("definition");
      }
    } else if (kind === "q3d" || kind === "q3dmulti") {
      list = ["calculated"];
      if (anyQuantile) {
        list.push("interpolated");
      }
      list.push("assumed");
    } else if (kind === "dq3grouped") {
      list = ["calculated"];
    } else if (kind === "quantcmp") {
      list = ["interpolated"];
    } else if (kind === "q3diff") {
      list = ["difference", "interpolated", "assumed"];
    } else if (kind === "flow") {
      list = ["calcflow"];
    }
    if (!list.length) {
      return "";
    }
    return list.map(function (typeName) {
      const info = G5.VALUE_TYPES[typeName];
      return '<span class="g5g-key-item"><span class="g5g-key-term">' + info[0] +
        ":</span><span>" + info[1] + "</span></span>";
    }).join("") + '<span class="g5g-key-item">Click any point or bar to pin its exact values.</span>';
  }

  // "How to read this graph" box; the technical notes of the figure are shown inside it
  function readGuide(kind, notes, open) {
    const items = G5.READ_HELP[kind] || [];
    if (!items.length && !notes.length) {
      return "";
    }
    const label = "How to read this graph" +
      (notes.length ? " (" + notes.length + " note" + (notes.length > 1 ? "s" : "") + ")" : "");
    const itemsHtml = items.map(function (t) {
      return "<li>" + t + "</li>";
    }).join("");
    const notesHtml = notes.map(function (n) {
      return "<p>" + G5.esc(n) + "</p>";
    }).join("");
    return '<details class="g5g-read"' + (open ? " open" : "") + "><summary>" + label + "</summary>" +
      (items.length ? "<ul>" + itemsHtml + "</ul>" : "") +
      (notes.length ? '<div class="g5g-read-notes">' + notesHtml + "</div>" : "") +
      "</details>";
  }

  // Removes HTML tags and turns &amp; &lt; &gt; back into plain characters.
  function plainText(s) {
    return String(s == null ? "" : s)
      .replace(/<[^>]+>/g, "")
      .replace(/&amp;/g, "&")
      .replace(/&lt;/g, "<")
      .replace(/&gt;/g, ">");
  }

  // Summary sentence of one batch in the flowability graph (value, rating and limit per parameter).
  function flowSummaryText(ctx, d, name) {
    const flow = ((ctx.extra && ctx.extra.flow) || []).filter(function (z) {
      return z.key === d.key;
    })[0];
    const specs = (ctx.extra && ctx.extra.flow_specs) || [];
    const ratedSpecs = specs.filter(function (sp) {
      return flow && flow[sp.key];
    });
    const vals = ratedSpecs.map(function (sp) {
      return sp.title + " " + G5.fmt(flow[sp.key].value, 2) + (sp.unit ? " " + sp.unit : "") +
        " (" + flow[sp.key].rating + "; good is at most " + sp.good_limit + (sp.unit ? " " + sp.unit : "") + ")";
    });
    return name + ": " + (vals.length ? vals.join(", ") : "no flowability data") + ".";
  }

  // Adds the summary sentence of one batch in the "difference to reference" graph (if there is one).
  function addDiffSummary(ctx, d, name, parts) {
    const reference = G5.refInfo(ctx);
    if (!reference) {
      return;
    }
    if (d.key === reference.key) {
      parts.push(name + " is the reference batch.");
      return;
    }
    const result = G5.refResult(ctx, d.key);
    if (result && result.ok && result.max_abs) {
      parts.push(name + ": largest difference " + G5.sgn(result.max_abs.dq3, 1) + " percentage points at " +
        G5.fmt(result.max_abs.x, 0) + " µm.");
    }
  }

  // Text alternative of the graph for screen readers (read when the graph gets focus)
  function graphSummary(ctx) {
    const kind = ctx.kind;
    const style = ctx.style;
    const shown = ctx.datasets.filter(function (d) {
      return !style.series[d.key] || style.series[d.key].visible;
    });
    const n = shown.length;
    const parts = [
      G5.graphTitle(ctx) + ". " + G5.KIND_INFO[kind].label + ", " + n + (n === 1 ? " batch" : " batches") + "."
    ];
    shown.forEach(function (d) {
      const name = plainText(G5.seriesName(ctx, d));
      if (kind === "flow") {
        parts.push(flowSummaryText(ctx, d, name));
        return;
      }
      if (kind === "dq3grouped") {
        const top = d.classes.slice().sort(function (a, b) {
          return b.dq3_pct - a.dq3_pct;
        })[0];
        if (top) {
          parts.push(name + ": largest mass share in class " + top.label +
            " (" + G5.fmt(top.dq3_pct, 1) + " %).");
        }
        return;
      }
      if (kind === "q3diff") {
        addDiffSummary(ctx, d, name, parts);
        return;
      }
      const quantileText = d.quantiles.map(function (z) {
        return z.name + " = " + G5.fmt(z.value, 1) + " µm";
      }).join(", ");
      const summary = d.summary || {};
      parts.push(name + ": " + quantileText +
        (G5.fin(summary.span_um) ? ", span " + G5.fmt(summary.span_um, 1) + " µm" : "") + ".");
      if (kind === "q3") {
        parts.push("Upper boundary x max assumed at " + G5.fmt(d.x_max_um, 0) + " µm.");
      }
    });
    parts.push("All values: use Show data as table below the graph.");
    return parts.join(" ");
  }

  // Readable column names for the table view (CSV export keeps the machine-readable names)
  const TABLE_HEAD = {
    series: "Series", record_type: "Record", value_type: "Value type", label: "Label", x_um: "x [µm]",
    Q3_pct: "Q₃ [%]",
    class_lower_um: "Class lower [µm]", class_upper_um: "Class upper [µm]", class_width_um: "Class width Δx [µm]",
    class_midpoint_um: "Class midpoint [µm]", retained_mass_g: "Retained mass [g]", dQ3_pct: "ΔQ₃ [%]",
    q3_pct_per_um: "q₃ [%/µm]",
    interpolation: "Interpolation", fallback_to_linear: "Fallback to linear", bracket_x_lower_um: "Lower grid x [µm]",
    bracket_Q3_lower_pct: "Lower grid Q₃ [%]", bracket_x_upper_um: "Upper grid x [µm]",
    bracket_Q3_upper_pct: "Upper grid Q₃ [%]",
    batch: "Batch", parameter: "Parameter", value: "Value", unit: "Unit",
    rating_ph_eur_2_9_36: "Rating (Ph. Eur. 2.9.36)",
    good_or_better_upper_limit: "'Good' upper limit", reference: "Reference", dQ3_pp: "ΔQ₃ [pp]",
    Q3_batch_pct: "Q₃ batch [%]",
    Q3_reference_pct: "Q₃ reference [%]", basis: "Basis", assumed_xmax: "Assumed x_max segment"
  };

  // HTML table of the plotted data (columns that are empty in every row are left out).
  function tableHtml(ctx) {
    const rows = G5.dataRows(ctx);
    const head = rows[0];
    const body = rows.slice(1);
    const decimals = ctx.style.inspector.decimals;
    const columnNumbers = head.map(function (_h, j) {
      return j;
    });
    const columns = columnNumbers.filter(function (j) {
      return body.some(function (row) {
        return row[j] !== "" && row[j] != null;
      });
    });
    const isNumCol = {};
    columns.forEach(function (j) {
      let seen = false;
      let allNum = true;
      for (let r = 0; r < body.length; r++) {
        const v = body[r][j];
        if (v === "" || v == null) {
          continue;
        }
        seen = true;
        if (typeof v !== "number") {
          allNum = false;
          break;
        }
      }
      isNumCol[j] = seen && allNum;
    });
    // One table cell; numbers are rounded and right-aligned.
    const cell = function (value, j) {
      if (typeof value === "number") {
        const digits = head[j] === "q3_pct_per_um" ? decimals + 3 : decimals;
        return '<td class="g5g-num">' + G5.esc(G5.fmt(value, digits)) + "</td>";
      }
      return "<td>" + G5.esc(value == null ? "" : value) + "</td>";
    };
    return '<div class="g5g-tablewrap"><table class="g5g-table"><caption>Plotted data – ' +
      G5.esc(G5.graphTitle(ctx)) + " (rounded to " + decimals +
      " decimals; CSV export keeps full precision)</caption>" +
      "<thead><tr>" +
      columns.map(function (j) {
        return '<th scope="col"' + (isNumCol[j] ? ' class="g5g-num"' : "") + ">" +
          G5.esc(TABLE_HEAD[head[j]] || head[j]) + "</th>";
      }).join("") +
      "</tr></thead><tbody>" +
      body.map(function (row) {
        const cells = columns.map(function (j) {
          return cell(row[j], j);
        });
        return "<tr>" + cells.join("") + "</tr>";
      }).join("") +
      "</tbody></table></div>";
  }

  // Fills the "Show data as table" box (only when the content changed, unless `force` is set).
  Graph.prototype.renderTable = function (force) {
    const html = tableHtml(this.ctx());
    if (!force && html === this._tableHtml) {
      return;
    }
    this._tableHtml = html;
    this.tvEl.querySelector(".g5g-tv-body").innerHTML = html;
  };

  // Screen-reader announcement (re-set so the same text is announced again)
  Graph.prototype.announce = function (text) {
    const el = this.liveEl;
    el.textContent = "";
    setTimeout(function () {
      el.textContent = text;
    }, 30);
  };

  // Shared with the other graph files (they use these names as G5.name)
  G5.registry = registry;
  G5.HISTORY_MAX = HISTORY_MAX;
  G5.axisBounds = axisBounds;
  G5.clampRange = clampRange;
  G5.setActiveGraph = setActiveGraph;
  G5.Graph = Graph;
  G5.plainText = plainText;
})();
