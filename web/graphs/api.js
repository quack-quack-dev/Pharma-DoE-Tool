// ===== INTERACTIVE GRAPHS 9/9: INTERFACE FOR APP.JS =====
// WHAT: Offers the few functions that app.js needs. Everything else stays internal.
// USED BY: app.js (window.G5Graphs). The DoE tab (doe.js) draws its graphs itself.
// MAIN FUNCTIONS: mount (insert a graph), renderCustomFiles (for the ZIP), init (start).
/* =============================================================================
 * Group 5 — Interactive graphs, part 9 of 9: Public API (api.js)
 *
 * The functions the rest of the app (app.js) calls through window.G5Graphs: mount,
 * unmountWithin, resizeWithin, get, count, renderCustomFiles, init.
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

  // Cleans up graphs whose place on the page no longer exists.
  /* ------------------------------------------------------------------------
   * Public API
   * ---------------------------------------------------------------------- */
  // Removes graphs whose page element is no longer part of the page
  function cleanup() {
    G5.registry.forEach(function (graph) {
      if (!graph.root.isConnected) {
        graph.destroy();
      }
    });
  }

  // Shows a graph in the page element `slot`; an existing graph with the same id is updated or replaced
  G5Graphs.mount = function (slot, spec) {
    if (!G5Graphs.available() || !slot || !spec) {
      return null;
    }
    cleanup();
    let graph = G5.registry.get(spec.id);
    if (graph && graph.slot === slot && graph.root.isConnected) {
      graph.setData(spec);
      return graph;
    }
    if (graph) {
      graph.destroy();
    }
    graph = new G5.Graph(slot, spec);
    G5.registry.set(spec.id, graph);
    return graph;
  };

  // Removes all graphs inside the element `el` (all graphs if `el` is empty)
  G5Graphs.unmountWithin = function (el) {
    G5.registry.forEach(function (graph) {
      if (!el || el.contains(graph.root) || !graph.root.isConnected) {
        graph.destroy();
      }
    });
  };

  // Fits all graphs inside the element `el` to their new size
  G5Graphs.resizeWithin = function (el) {
    G5.registry.forEach(function (graph) {
      if (el.contains(graph.root)) {
        graph.onResize();
      }
    });
  };

  // Returns the graph with this id, or null
  G5Graphs.get = function (id) {
    return G5.registry.get(id) || null;
  };

  // Number of graphs currently shown
  G5Graphs.count = function () {
    return G5.registry.size;
  };

  // Renders customized PNG + SVG for each spec (stored settings, export size/dpi of each graph)
  G5Graphs.renderCustomFiles = async function (specs, prefix) {
    prefix = prefix || "customized/";
    const files = [];
    const settings = {};
    const errors = [];
    for (let i = 0; i < specs.length; i++) {
      const spec = specs[i];
      try {
        const graph = G5.registry.get(spec.id);
        let ctx;
        if (graph && graph.root.isConnected) {
          ctx = graph.ctx();
        } else {
          // The graph is not on the page: build what is needed to draw it from the saved settings
          ctx = {
            id: spec.id, kind: spec.kind, datasets: spec.datasets, extra: spec.extra || null, state: null,
            qcache: new Map()
          };
          ctx.style = G5.sanitizeStyle(ctx, G5.STYLES[spec.id]);
          await G5.fillCustomQuantiles(ctx);
        }
        const images = await G5.renderImages(ctx, graph && graph.root.isConnected ? graph : null, true, true);
        const stem = prefix + (spec.file || G5.safeName(spec.id));
        files.push({ name: stem + ".png", b64: G5.b64FromBytes(images.png) });
        files.push({ name: stem + ".svg", text: images.svg });
        settings[spec.id] = ctx.style;
      } catch (err) {
        errors.push(spec.id + ": " + (err && err.message ? err.message : err));
      }
    }
    files.push({
      name: prefix + "graph_settings.json",
      text: JSON.stringify({
        schema: G5.SCHEMA + "-bundle", v: G5.SCHEMA_VERSION, exported_at: new Date().toISOString(), graphs: settings
      }, null, 2)
    });
    files.push({
      name: prefix + "README.txt",
      text: "Customized interactive graphs exported from the Group 5 Powder Characterization Tool.\r\n" +
        "PNG files carry their print resolution (pHYs). SVG files are editable vector graphics.\r\n" +
        "Each graph uses the size/resolution configured in its Export tab. " +
        "graph_settings.json holds the appearance settings (no data).\r\n" +
        "The original Matplotlib report images are kept unchanged in the archive root.\r\n"
    });
    if (errors.length) {
      G5.toast("Some graphs could not be rendered: " + errors.join("; "), true);
    }
    return files;
  };

  // Switches mounted graphs using the default "original" preset between Light and Dark page surfaces
  G5Graphs.setAppTheme = function (isDark) {
    G5.appDark = !!isDark;
    if (!G5.registry) {
      return;
    }
    G5.registry.forEach(function (graph) {
      if (!graph || !graph.root || !graph.root.isConnected || !graph.style) {
        return;
      }
      if (graph.style.preset === "original" && typeof G5.syncOriginalThemeSurface === "function") {
        G5.syncOriginalThemeSurface(graph.style, graph.ctx());
        graph.styleChanged({ drawer: true });
      }
    });
    if (G5.Drawer && G5.Drawer.inst) {
      G5.Drawer.render();
    }
  };

  // Asks the local server once which export formats it supports (for example vector PDF)
  G5Graphs.init = async function () {
    if (!G5Graphs.available()) {
      return;
    }
    try {
      const response = await fetch("/api/capabilities");
      const caps = await response.json();
      if (caps && caps.ok) {
        G5Graphs.caps = caps;
      }
    } catch (_e) { /* offline server unreachable: keep defaults */ }
  };

  // Internal functions made reachable for automated tests
  G5Graphs._internals = {
    sanitizeStyle: G5.sanitizeStyle, applyPreset: G5.applyPreset, extractFormat: G5.extractFormat,
    applyFormat: G5.applyFormat, exportDims: G5.exportDims, pngSetDpi: G5.pngSetDpi, dataCsv: G5.dataCsv,
    registry: G5.registry,
    STYLES: function () { return G5.STYLES; }
  };
})();
