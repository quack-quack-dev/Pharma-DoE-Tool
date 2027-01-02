// ===== INTERACTIVE GRAPHS 8/9: SIDE PANEL "EDIT GRAPH" =====
// WHAT: Panel for setting colours, title, axes, legend and export size.
// USED BY: graph-inspector.js (opens it with "Edit Graph"), also api.js and graph-interaction.js.
// MAIN FUNCTIONS: Drawer.open(), Drawer.render(), Drawer.onInput(), Drawer.act().
/* =============================================================================
 * Group 5 — Interactive graphs, part 8 of 9: Customization drawer (drawer.js)
 *
 * The shared, collapsible "Edit Graph" side panel with its tabs and input fields.
 *
 * How this file is organised (top to bottom):
 *   1. Small helpers (read/write a nested setting, colour format).
 *   2. Helper functions that build the HTML of each tab, one tab after the other
 *      (Data Series, Title & Labels, Axes, Legend, Appearance, Quantiles,
 *      Annotations, Export, Presets). They all return a piece of HTML text.
 *   3. Helper functions for the buttons of the drawer (one per button action).
 *   4. The Drawer object itself: open/close, render, the input-field builders,
 *      onInput (a field was edited), tab_xxx (one per tab) and act (a button was clicked).
 *   5. Import of a settings file and the special case for annotation coordinates.
 *
 * How an input field is connected to a setting ("binding"):
 *   Drawer.bind(path, type) stores where the value belongs (for example
 *   ["axes", "x", "min"]) and returns a number. That number is written into the
 *   HTML as data-b="...". When the user edits the field, onInput looks the number
 *   up again and writes the new value to that place in the graph's style.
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

  // The tabs of the side panel; without "Advanced options" only four of them are visible.
  /* ------------------------------------------------------------------------
   * Customization drawer (one shared, collapsible side panel)
   * ---------------------------------------------------------------------- */
  // All tabs of the drawer: [internal name, text shown on the tab]
  const TABS = [
    ["series", "Data Series"],
    ["text", "Title & Labels"],
    ["axes", "Axes"],
    ["legend", "Legend"],
    ["appearance", "Appearance"],
    ["quantiles", "Quantiles"],
    ["annotations", "Annotations"],
    ["export", "Export"],
    ["presets", "Presets"]
  ];
  // Tabs shown without "Advanced options"; the rest appears when the option is ticked
  const SIMPLE_TABS = ["series", "text", "legend", "export"];
  if (typeof G5.PREFS.drawerAdvanced !== "boolean") {
    G5.PREFS.drawerAdvanced = false;
  }

  // Tabs that get a "Reset ... settings" button at the bottom: tab name -> settings category
  const RESET_CATEGORY_OF_TAB = {
    series: "series",
    text: "text",
    axes: "axes",
    legend: "legend",
    appearance: "appearance",
    quantiles: "quantiles",
    annotations: "annotations",
    export: "export"
  };

  // Reads a nested value: getPath(style, ["axes", "x", "min"]) gives style.axes.x.min
  function getPath(obj, path) {
    return path.reduce(function (current, key) {
      return current == null ? undefined : current[key];
    }, obj);
  }

  // Writes a nested value: setPath(style, ["axes", "x", "min"], 5) sets style.axes.x.min = 5
  function setPath(obj, path, val) {
    let current = obj;
    for (let i = 0; i < path.length - 1; i++) {
      if (current[path[i]] == null) {
        current[path[i]] = {};
      }
      current = current[path[i]];
    }
    current[path[path.length - 1]] = val;
  }

  // Turns a colour into the long form "#rrggbb" (a colour field needs this form); black if it is no hex colour
  function toHex6(color) {
    const hex = String(color || "");
    if (/^#[0-9a-f]{3}$/i.test(hex)) {
      return "#" + hex[1] + hex[1] + hex[2] + hex[2] + hex[3] + hex[3];
    }
    return G5.isHex(hex) ? hex : "#000000";
  }

  // Returns a function that builds the settings path [group, key, field] for one field name
  function fieldPath(group, key) {
    return function (field) {
      return [group, key, field];
    };
  }

  // Finds an element of the drawer by its data-role attribute (for example the "an-text" input)
  function roleElement(drawer, role) {
    return drawer.el.querySelector('[data-role="' + role + '"]');
  }

  // Puts the saved legend order first and appends every series key that is not in it yet
  function completeLegendOrder(savedOrder, keys) {
    const order = (savedOrder || []).filter(function (key) {
      return keys.indexOf(key) >= 0;
    });
    keys.forEach(function (key) {
      if (order.indexOf(key) < 0) {
        order.push(key);
      }
    });
    return order;
  }

  /* ------------------------------------------------------------------------
   * Frame of the drawer and parts of render()
   * ---------------------------------------------------------------------- */
  // Builds the fixed frame of the drawer: header, "Advanced options" tick box, tab bar and empty body
  function drawerShellHtml() {
    return '<div class="g5d-head"><div><div class="g5d-title">Edit Graph</div><div class="g5d-sub"></div></div>' +
      '<button type="button" class="g5d-x" data-act="close" title="Close (Esc)">&times;</button></div>' +
      '<label class="g5d-adv"><input type="checkbox" data-role="adv"> Advanced options</label>' +
      '<nav class="g5d-tabs"></nav><div class="g5d-body"></div>';
  }

  // Builds the buttons of the tab bar (only the tabs that are available right now)
  function tabButtonsHtml(drawer) {
    const visibleTabs = TABS.filter(function (tab) {
      return drawer.tabAvailable(tab[0]);
    });
    return visibleTabs.map(function (tab) {
      return '<button type="button" data-act="tab" data-arg="' + tab[0] + '" class="' +
        (tab[0] === drawer.tab ? "is-on" : "") + '">' + tab[1] + "</button>";
    }).join("");
  }

  // Builds the "Reset ... settings" button below a tab ("" for the Presets tab, which has its own reset section)
  function resetFooterHtml(drawer) {
    const category = RESET_CATEGORY_OF_TAB[drawer.tab];
    if (!category) {
      return "";
    }
    const tabLabel = TABS.filter(function (tab) {
      return tab[0] === drawer.tab;
    })[0][1];
    return '<div class="g5d-foot"><button type="button" class="g5g-btn" data-act="reset-cat" data-arg="' +
      category + '">Reset ' + G5.esc(tabLabel) + " settings</button></div>";
  }

  // Remembers which input field has the keyboard focus (and where the caret is); null if none in the body
  function rememberFocus(body) {
    const active = document.activeElement;
    if (!(active && body.contains(active) && active.hasAttribute("data-b"))) {
      return null;
    }
    const focus = { key: active.getAttribute("data-b") + "|" + active.type, selStart: null, selEnd: null };
    try {
      focus.selStart = active.selectionStart;
      focus.selEnd = active.selectionEnd;
    } catch (_e) {
      focus.selStart = null;
    }
    return focus;
  }

  // Gives the keyboard focus (and caret) back to the same field after the body was rebuilt
  function restoreFocus(body, focus) {
    if (!focus) {
      return;
    }
    const parts = focus.key.split("|");
    const candidates = body.querySelectorAll('[data-b="' + parts[0] + '"]');
    const field = Array.prototype.filter.call(candidates, function (candidate) {
      return candidate.type === parts[1];
    })[0];
    if (field) {
      field.focus({ preventScroll: true });
      try {
        if (focus.selStart !== null) {
          field.setSelectionRange(focus.selStart, focus.selEnd);
        }
      } catch (_e) { /* not a text field */ }
    }
  }

  // ===== TAB "DATA SERIES": COLOUR, LINE, SYMBOL PER BATCH =====
  /* ------------------------------------------------------------------------
   * Tab "Data Series"
   * ---------------------------------------------------------------------- */
  // Section "Multi-batch tools": highlight one batch, copy the line format of one batch to all
  function multiBatchToolsHtml(drawer, ctx) {
    const st = ctx.style;
    const highlightOptions = [["", "None"]].concat(ctx.datasets.map(function (dataset) {
      return [dataset.key, G5.seriesName(ctx, dataset)];
    }));
    const highlightRow = drawer.row("Highlight batch",
      drawer.select(["highlight", "key"], st.highlight.key, highlightOptions));
    const dimRow = drawer.row("Opacity of other batches",
      drawer.range(["highlight", "dim"], st.highlight.dim, 0.02, 1, 0.02));
    const sourceOptions = ctx.datasets.map(function (dataset) {
      return '<option value="' + G5.esc(dataset.key) + '">' + G5.esc(G5.seriesName(ctx, dataset)) + "</option>";
    }).join("");
    const copyRow = drawer.row("Copy line & marker format of",
      '<select data-role="fmt-src">' + sourceOptions + "</select> " +
      '<button type="button" class="g5g-btn" data-act="fmt-all">Apply to all batches</button>');
    return drawer.section("Multi-batch tools", highlightRow + dimRow + copyRow);
  }

  // Input rows of one series that is drawn as bars (histogram)
  function barSeriesRowsHtml(drawer, series, key, pathOf) {
    // Choosing a bar colour removes a separate fill colour, so the new colour is really used
    const clearFillColor = function (style) {
      style.series[key].fillColor = "";
    };
    return drawer.row("Bar fill colour",
      drawer.color(pathOf("color"), series.fillColor || series.color, { after: clearFillColor })) +
      drawer.row("Bar opacity", drawer.range(pathOf("barOpacity"), series.barOpacity, 0.05, 1, 0.05)) +
      drawer.row("Bar border colour", drawer.color(pathOf("barLineColor"), series.barLineColor)) +
      drawer.row("Bar border width", drawer.range(pathOf("barLineWidth"), series.barLineWidth, 0, 5, 0.1));
  }

  // Input rows of one series that is drawn as a line with markers
  function lineSeriesRowsHtml(drawer, ctx, series, key, pathOf) {
    const sameAsLineButton = ' <button type="button" class="g5g-mini" data-act="same-color" data-arg="' +
      G5.esc(key) + '">= line</button>';
    let rows = drawer.row("Line colour", drawer.color(pathOf("color"), series.color)) +
      drawer.row("Line width", drawer.range(pathOf("width"), series.width, 0.5, 10, 0.1)) +
      drawer.row("Line style", drawer.select(pathOf("dash"), series.dash, G5.DASHES)) +
      drawer.row("Opacity", drawer.range(pathOf("opacity"), series.opacity, 0.05, 1, 0.05)) +
      drawer.row("Connecting line", drawer.check(pathOf("showLines"), series.showLines, "Show")) +
      drawer.row("Markers", drawer.check(pathOf("showMarkers"), series.showMarkers, "Show")) +
      drawer.row("Marker colour",
        drawer.color(pathOf("markerColor"), series.markerColor || series.color) + sameAsLineButton) +
      drawer.row("Marker size", drawer.range(pathOf("markerSize"), series.markerSize, 1, 24, 0.5)) +
      drawer.row("Marker shape", drawer.select(pathOf("symbol"), series.symbol, G5.SYMBOLS)) +
      drawer.row("Marker border colour",
        drawer.color(pathOf("markerLineColor"), series.markerLineColor || series.markerColor || series.color)) +
      drawer.row("Marker border width", drawer.range(pathOf("markerLineWidth"), series.markerLineWidth, 0, 5, 0.1));
    if (ctx.kind === "q3") {
      rows += drawer.row("x<sub>max</sub> closure",
        drawer.check(pathOf("showExt"), series.showExt !== false,
          "Show dashed segment to the assumed upper boundary"));
    }
    return rows;
  }

  // Collapsible section with all settings of one data series (one batch)
  function seriesSectionHtml(drawer, ctx, dataset, index) {
    const info = G5.KIND_INFO[ctx.kind];
    const key = dataset.key;
    const series = ctx.style.series[key];
    const pathOf = fieldPath("series", key);
    let inner = drawer.row("Name (legend)",
      drawer.text(pathOf("name"), series.name, G5.defaultSeriesName(ctx, dataset), "strnull")) +
      drawer.row("Visible", drawer.check(pathOf("visible"), series.visible, "Show this series"));
    if (info.bars) {
      inner += barSeriesRowsHtml(drawer, series, key, pathOf);
    } else {
      inner += lineSeriesRowsHtml(drawer, ctx, series, key, pathOf);
    }
    inner += '<div class="g5d-actions"><button type="button" class="g5g-btn" data-act="reset-series" data-arg="' +
      G5.esc(key) + '">Reset this series</button></div>';
    const title = '<span class="g5d-sw" style="background:' + G5.esc(series.color) + '"></span>' +
      G5.esc(G5.seriesName(ctx, dataset));
    // With many batches only the first section starts opened
    return drawer.section(title, inner, ctx.datasets.length <= 2 || index === 0);
  }

  // ===== TAB "TITLE & LABELS" =====
  /* ------------------------------------------------------------------------
   * Tab "Title & Labels"
   * ---------------------------------------------------------------------- */
  // Small "Auto" button that switches one text back to its automatic default
  function autoTextButtonHtml(field) {
    return ' <button type="button" class="g5g-mini" data-act="auto-text" data-arg="' + field +
      '" title="Use automatic default">Auto</button>';
  }

  // Section "Title": show/hide, title and subtitle
  function titleSectionHtml(drawer, textStyle, defaults) {
    return drawer.section("Title",
      drawer.row("Show title",
        drawer.check(["text", "showTitle"], textStyle.showTitle, "Display title and subtitle")) +
      drawer.row("Title",
        drawer.text(["text", "title"], textStyle.title, defaults.title, "str") + autoTextButtonHtml("title")) +
      drawer.row("Subtitle",
        drawer.text(["text", "subtitle"], textStyle.subtitle, defaults.subtitle || "optional", "str") +
        autoTextButtonHtml("subtitle")));
  }

  // Section "Axis labels": the texts next to the x- and y-axis
  function axisLabelsSectionHtml(drawer, textStyle, xPlaceholder, yPlaceholder) {
    return drawer.section("Axis labels",
      drawer.row("x-axis label",
        drawer.text(["text", "xLabel"], textStyle.xLabel, xPlaceholder, "str") + autoTextButtonHtml("xLabel")) +
      drawer.row("y-axis label",
        drawer.text(["text", "yLabel"], textStyle.yLabel, yPlaceholder, "str") + autoTextButtonHtml("yLabel")));
  }

  // Section "Text formatting": size, colour, bold/italic and font of title and labels
  function textFormatSectionHtml(drawer, textStyle) {
    const alignments = [["left", "Left"], ["center", "Centre"], ["right", "Right"]];
    return drawer.section("Text formatting (size, colour, font)",
      drawer.row("Title size", drawer.range(["text", "titleSize"], textStyle.titleSize, 8, 40, 0.5)) +
      drawer.row("Title colour", drawer.color(["text", "titleColor"], textStyle.titleColor)) +
      drawer.row("Title style",
        drawer.check(["text", "titleBold"], textStyle.titleBold, "Bold") +
        drawer.check(["text", "titleItalic"], textStyle.titleItalic, "Italic")) +
      drawer.row("Alignment", drawer.select(["text", "titleAlign"], textStyle.titleAlign, alignments)) +
      drawer.row("Label size", drawer.range(["text", "labelSize"], textStyle.labelSize, 7, 32, 0.5)) +
      drawer.row("Label colour", drawer.color(["text", "labelColor"], textStyle.labelColor)) +
      drawer.row("Label style",
        drawer.check(["text", "labelBold"], textStyle.labelBold, "Bold") +
        drawer.check(["text", "labelItalic"], textStyle.labelItalic, "Italic")) +
      drawer.row("Font family", drawer.select(["text", "fontFamily"], textStyle.fontFamily, G5.FONTS)), false);
  }

  // ===== TAB "AXES" =====
  /* ------------------------------------------------------------------------
   * Tab "Axes"
   * ---------------------------------------------------------------------- */
  // Rows for scale (log/linear) and range (automatic or minimum/maximum) of one axis
  function axisScaleAndRangeHtml(drawer, ctx, axisKey, axis, isSizeAxis) {
    const pathOf = fieldPath("axes", axisKey);
    const unit = isSizeAxis ? " µm" : "";
    let rows = drawer.row("Scale",
      drawer.select(pathOf("type"), axis.type, [["log", "Logarithmic"], ["linear", "Linear"]], "str",
        { rerender: true }));
    rows += drawer.row("Range",
      drawer.check(pathOf("auto"), axis.auto, "Automatic", { rerender: true }));
    if (!axis.auto) {
      rows += drawer.row("Minimum" + unit, drawer.text(pathOf("min"), axis.min, "", "numstr")) +
        drawer.row("Maximum" + unit, drawer.text(pathOf("max"), axis.max, "", "numstr"));
    }
    rows += '<div class="g5d-actions"><button type="button" class="g5g-btn" data-act="zoom-to-range" data-arg="' +
      axisKey + '">Use current zoom as manual range</button></div>';
    return rows;
  }

  // Rows of the inner section "More ... options": tick marks, number format and axis line
  function axisMoreOptionsHtml(drawer, axis, pathOf, isCategory) {
    const tickPositions = [["outside", "Outside"], ["inside", "Inside"], ["none", "None"]];
    const decimalChoices = [["", "Auto"], ["0", "0"], ["1", "1"], ["2", "2"], ["3", "3"], ["4", "4"]];
    const angleChoices = [
      ["", "Auto"], ["0", "0°"], ["-30", "−30°"], ["-45", "−45°"], ["-60", "−60°"], ["-90", "−90°"],
      ["30", "30°"], ["45", "45°"], ["90", "90°"]
    ];
    let more = drawer.row("Tick marks", drawer.select(pathOf("ticks"), axis.ticks, tickPositions));
    if (!isCategory) {
      const intervalPlaceholder = axis.type === "log" ? "auto (e.g. 1 = per decade, D1, D2)" : "auto (e.g. 10)";
      more += drawer.row("Tick length", drawer.range(pathOf("tickLen"), axis.tickLen, 0, 15, 1)) +
        drawer.row("Minor ticks", drawer.check(pathOf("minorTicks"), axis.minorTicks, "Show")) +
        drawer.row("Tick interval", drawer.text(pathOf("dtick"), axis.dtick, intervalPlaceholder, "str")) +
        drawer.row("Decimals", drawer.select(pathOf("decimals"), axis.decimals, decimalChoices)) +
        drawer.row("Scientific notation", drawer.check(pathOf("sci"), axis.sci, "e.g. 1.0e+3"));
    }
    more += drawer.row("Tick label size", drawer.range(pathOf("tickSize"), axis.tickSize, 6, 28, 0.5)) +
      drawer.row("Tick label colour", drawer.color(pathOf("tickColor"), axis.tickColor)) +
      drawer.row("Tick label rotation", drawer.select(pathOf("tickAngle"), axis.tickAngle, angleChoices)) +
      drawer.row("Axis line colour", drawer.color(pathOf("lineColor"), axis.lineColor)) +
      drawer.row("Axis line width", drawer.range(pathOf("lineWidth"), axis.lineWidth, 0.5, 6, 0.1)) +
      drawer.row("Frame", drawer.check(pathOf("box"), axis.box, "Mirror axis line on the opposite side (box)"));
    return more;
  }

  // Collapsible section with all settings of one axis (axisKey is "x" or "y")
  function axisSectionHtml(drawer, ctx, axisKey, axisLabel) {
    const info = G5.KIND_INFO[ctx.kind];
    const axis = ctx.style.axes[axisKey];
    const pathOf = fieldPath("axes", axisKey);
    const isCategory = axis.type === "category";
    const isSizeAxis = axisKey === "x" && info.x === "size";
    // The flowability graph has one value axis per parameter, so its x-axis has no scale/range settings
    const isFlowValueAxis = axisKey === "x" && ctx.kind === "flow";
    let inner = drawer.row("Show axis", drawer.check(pathOf("show"), axis.show, "Visible"));
    if (!isCategory && !isFlowValueAxis) {
      inner += axisScaleAndRangeHtml(drawer, ctx, axisKey, axis, isSizeAxis);
    } else if (isFlowValueAxis) {
      inner += '<p class="g5d-hint">Each flowability parameter has its own value axis; ' +
        "ranges are set automatically per parameter.</p>";
    }
    inner += drawer.row("Major gridlines", drawer.check(pathOf("grid"), axis.grid, "Show")) +
      (isCategory ? "" : drawer.row("Minor gridlines", drawer.check(pathOf("minorGrid"), axis.minorGrid, "Show")));
    const more = axisMoreOptionsHtml(drawer, axis, pathOf, isCategory);
    inner += drawer.section("More " + axisLabel + " options (ticks, numbers, line)", more, false);
    return drawer.section(axisLabel + (isCategory ? " (categories)" : ""), inner, true);
  }

  // ===== TAB "LEGEND" =====
  /* ------------------------------------------------------------------------
   * Tab "Legend"
   * ---------------------------------------------------------------------- */
  // One row per legend entry: colour, name, visible tick box and the up/down buttons
  function legendEntryRowsHtml(drawer, ctx, order) {
    return order.map(function (key, index) {
      const dataset = ctx.datasets.filter(function (candidate) {
        return candidate.key === key;
      })[0];
      const series = ctx.style.series[key];
      return '<div class="g5d-lgrow"><span class="g5d-sw" style="background:' + G5.esc(series.color) + '"></span>' +
        drawer.text(["series", key, "name"], series.name, G5.defaultSeriesName(ctx, dataset), "strnull") +
        drawer.check(["series", key, "visible"], series.visible, "") +
        '<button type="button" class="g5g-mini" data-act="lg-move" data-arg="' + index + ':-1" ' +
        (index === 0 ? "disabled" : "") + ">&uarr;</button>" +
        '<button type="button" class="g5g-mini" data-act="lg-move" data-arg="' + index + ':1" ' +
        (index === order.length - 1 ? "disabled" : "") + ">&darr;</button></div>";
    }).join("");
  }

  // Section "Legend": show/hide, title, position and orientation
  function legendMainSectionHtml(drawer, legend) {
    const positions = [
      ["top-left", "Top left"], ["top-center", "Top centre"], ["top-right", "Top right"],
      ["middle-left", "Middle left"], ["middle-right", "Middle right"],
      ["bottom-left", "Bottom left"], ["bottom-center", "Bottom centre"], ["bottom-right", "Bottom right"]
    ];
    return drawer.section("Legend",
      drawer.row("Show legend", drawer.check(["legend", "show"], legend.show, "Visible")) +
      drawer.row("Legend title", drawer.text(["legend", "title"], legend.title, "optional")) +
      drawer.row("Position", drawer.select(["legend", "position"], legend.position, positions)) +
      drawer.row("Placement", drawer.check(["legend", "inside"], legend.inside, "Inside the plot area")) +
      drawer.row("Orientation",
        drawer.select(["legend", "orientation"], legend.orientation, [["v", "Vertical"], ["h", "Horizontal"]])));
  }

  // Section "Legend styling": font, background and border of the legend box
  function legendStylingSectionHtml(drawer, legend) {
    return drawer.section("Legend styling",
      drawer.row("Font size", drawer.range(["legend", "fontSize"], legend.fontSize, 6, 28, 0.5)) +
      drawer.row("Font colour", drawer.color(["legend", "fontColor"], legend.fontColor)) +
      drawer.row("Background", drawer.color(["legend", "bg"], legend.bg)) +
      drawer.row("Background opacity", drawer.range(["legend", "bgOpacity"], legend.bgOpacity, 0, 1, 0.05)) +
      drawer.row("Border colour", drawer.color(["legend", "border"], legend.border)) +
      drawer.row("Border width", drawer.range(["legend", "borderWidth"], legend.borderWidth, 0, 5, 0.5)), false);
  }

  // ===== TAB "APPEARANCE" =====
  /* ------------------------------------------------------------------------
   * Tab "Appearance"
   * ---------------------------------------------------------------------- */
  // Section "Colours & grid": background colours and gridlines
  function coloursAndGridSectionHtml(drawer, appearance) {
    return drawer.section("Colours & grid",
      drawer.row("Graph background", drawer.color(["appearance", "paperBg"], appearance.paperBg)) +
      drawer.row("Plot area background", drawer.color(["appearance", "plotBg"], appearance.plotBg)) +
      drawer.row("Gridline colour", drawer.color(["appearance", "gridColor"], appearance.gridColor)) +
      drawer.row("Gridline width", drawer.range(["appearance", "gridWidth"], appearance.gridWidth, 0.2, 4, 0.1)) +
      drawer.row("Gridline opacity",
        drawer.range(["appearance", "gridOpacity"], appearance.gridOpacity, 0, 1, 0.05)) +
      drawer.row("Gridline style", drawer.select(["appearance", "gridDash"], appearance.gridDash, G5.DASHES)));
  }

  // Section "Size & margins": width, height, aspect ratio and the four margins on screen
  function sizeAndMarginsSectionHtml(drawer, appearance) {
    const aspectChoices = [
      [0, "Free (use height)"], [1, "1 : 1"], [1.3333, "4 : 3"], [1.5, "3 : 2"], [1.7778, "16 : 9"], [2, "2 : 1"]
    ];
    return drawer.section("Size & margins",
      drawer.row("Width [px]", drawer.numIn(["appearance", "width"], appearance.width, 0, 4000, 10),
        "0 = fit to the window (responsive)") +
      drawer.row("Height [px]", drawer.numIn(["appearance", "height"], appearance.height, 200, 3000, 10)) +
      drawer.row("Aspect ratio",
        drawer.select(["appearance", "aspect"], appearance.aspect, aspectChoices, "num")) +
      drawer.row("Margin left", drawer.numIn(["appearance", "marginL"], appearance.marginL, 0, 400, 2)) +
      drawer.row("Margin right", drawer.numIn(["appearance", "marginR"], appearance.marginR, 0, 400, 2)) +
      drawer.row("Margin top", drawer.numIn(["appearance", "marginT"], appearance.marginT, 0, 400, 2)) +
      drawer.row("Margin bottom", drawer.numIn(["appearance", "marginB"], appearance.marginB, 0, 400, 2)), false);
  }

  // Section "Overall font": font family, size and colour used for the whole graph
  function overallFontSectionHtml(drawer, appearance) {
    return drawer.section("Overall font",
      drawer.row("Font family", drawer.select(["appearance", "fontFamily"], appearance.fontFamily, G5.FONTS)) +
      drawer.row("Font size", drawer.range(["appearance", "fontSize"], appearance.fontSize, 7, 28, 0.5)) +
      drawer.row("Font colour", drawer.color(["appearance", "fontColor"], appearance.fontColor)), false);
  }

  // ===== TAB "QUANTILES": D10, D50, D90 AND YOUR OWN PERCENTILES =====
  /* ------------------------------------------------------------------------
   * Tab "Quantiles"
   * ---------------------------------------------------------------------- */
  // The three tick boxes D10, D50 and D90
  function quantileChecksHtml(drawer, quantiles) {
    return drawer.check(["quantiles", "D10"], quantiles.D10, "D10") +
      drawer.check(["quantiles", "D50"], quantiles.D50, "D50") +
      drawer.check(["quantiles", "D90"], quantiles.D90, "D90");
  }

  // Row "Label decimals": how many decimals the value labels show
  function labelDecimalsRowHtml(drawer, quantiles) {
    const decimalChoices = [[0, "0"], [1, "1"], [2, "2"], [3, "3"]];
    return drawer.row("Label decimals",
      drawer.select(["quantiles", "labelDecimals"], quantiles.labelDecimals, decimalChoices, "num"));
  }

  // The whole Quantiles tab of the "Quantile comparison" graph (it only has a few settings)
  function quantileComparisonTabHtml(drawer, ctx) {
    const quantiles = ctx.style.quantiles;
    let rows = drawer.row("Quantiles", quantileChecksHtml(drawer, quantiles));
    if (G5.refInfo(ctx)) {
      rows += drawer.row("Reference batch",
        drawer.check(["quantiles", "refDelta"], quantiles.refDelta, "Show ΔD50 labels")) +
        labelDecimalsRowHtml(drawer, quantiles);
    }
    return drawer.section("Shown quantiles", rows);
  }

  // Section "Characteristic quantiles": which D-values are marked and how the markers look
  function characteristicQuantilesSectionHtml(drawer, ctx) {
    const quantiles = ctx.style.quantiles;
    const isQ3 = ctx.kind === "q3";
    const markerStyles = isQ3
      ? [["lines", "Vertical lines"], ["points", "Points on the curve"], ["both", "Lines + points"]]
      : [["lines", "Vertical lines"], ["points", "Markers on the axis only"], ["both", "Lines + axis markers"]];
    let rows = drawer.row("Show", quantileChecksHtml(drawer, quantiles)) +
      drawer.row("Marker style", drawer.select(["quantiles", "style"], quantiles.style, markerStyles));
    if (isQ3) {
      rows += drawer.row("Reference lines",
        drawer.check(["quantiles", "hLines"], quantiles.hLines, "Horizontal lines at the quantile percentages")) +
        drawer.row("Reference line colour", drawer.color(["quantiles", "hLineColor"], quantiles.hLineColor));
    }
    if (!G5.isMulti(ctx)) {
      rows += drawer.row("Marker colour", drawer.color(["quantiles", "color"], quantiles.color));
    }
    rows += drawer.row("Line width", drawer.range(["quantiles", "width"], quantiles.width, 0.3, 6, 0.1)) +
      drawer.row("Line style", drawer.select(["quantiles", "dash"], quantiles.dash, G5.DASHES));
    return drawer.section("Characteristic quantiles", rows);
  }

  // Section "Value labels": the small texts next to the quantile markers
  function quantileLabelsSectionHtml(drawer, quantiles) {
    const verticalPositions = [["top", "Top"], ["middle", "Middle"], ["bottom", "Bottom"]];
    const sides = [["right", "Right"], ["left", "Left"]];
    return drawer.section("Value labels",
      drawer.row("Labels", drawer.check(["quantiles", "labels"], quantiles.labels, "Show value labels")) +
      drawer.row("Label size", drawer.range(["quantiles", "labelSize"], quantiles.labelSize, 6, 24, 0.5)) +
      labelDecimalsRowHtml(drawer, quantiles) +
      drawer.row("Vertical position",
        drawer.select(["quantiles", "labelPos"], quantiles.labelPos, verticalPositions)) +
      drawer.row("Side of the line", drawer.select(["quantiles", "labelSide"], quantiles.labelSide, sides)) +
      '<div class="g5d-actions"><button type="button" class="g5g-btn" data-act="reset-labels">' +
      "Reset dragged label positions</button></div>");
  }

  // Section "Custom percentiles": a text field for extra percentiles such as 25, 75, 95
  function customPercentilesSectionHtml(drawer, quantiles) {
    const currentList = (quantiles.custom || []).map(G5.fmtQ).join(", ");
    return drawer.section("Custom percentiles (e.g. D25, D75, D95)",
      drawer.row("Percentiles [%]",
        '<input type="text" data-role="custom-q" value="' + G5.esc(currentList) +
        '" placeholder="e.g. 25, 75, 95"> <button type="button" class="g5g-btn" data-act="custom-q">Apply</button>'));
  }

  // Section "Per batch" (several batches only): show/hide, colour and line style of each batch's markers
  function quantilesPerBatchSectionHtml(drawer, ctx) {
    const st = ctx.style;
    const quantiles = st.quantiles;
    const rows = ctx.datasets.map(function (dataset) {
      const key = dataset.key;
      // Create the per-batch settings the first time they are needed
      const batchSettings = quantiles.series[key] || (quantiles.series[key] = { show: true, color: "", dash: "" });
      return '<div class="g5d-lgrow"><span class="g5d-sw" style="background:' + G5.esc(st.series[key].color) +
        '"></span><span class="g5d-lgname">' + G5.esc(G5.seriesName(ctx, dataset)) + "</span>" +
        drawer.check(["quantiles", "series", key, "show"], batchSettings.show !== false, "show") +
        drawer.color(["quantiles", "series", key, "color"], batchSettings.color || st.series[key].color) +
        drawer.select(["quantiles", "series", key, "dash"], batchSettings.dash,
          [["", "default"]].concat(G5.DASHES)) + "</div>";
    }).join("");
    return drawer.section("Per batch", rows);
  }

  // ===== TAB "ANNOTATIONS": YOUR OWN TEXTS AND LINES =====
  /* ------------------------------------------------------------------------
   * Tab "Annotations"
   * ---------------------------------------------------------------------- */
  // The annotation types the user can add; graphs without a particle-size x-axis only offer the first three
  function annotationTypeChoices(hasSizeAxis) {
    let types = [
      ["text", "Text label"],
      ["arrow", "Arrow with text (points to x, y)"],
      ["hline", "Horizontal reference line (y)"]
    ];
    if (hasSizeAxis) {
      types = types.concat([
        ["vline", "Vertical reference line (x)"],
        ["point", "Highlight point (x, y)"],
        ["xrange", "Highlight particle-size range (x … x2)"],
        ["region", "Shaded target region (x … x2, y … y2)"]
      ]);
    }
    return types;
  }

  // Section "Add annotation": the form for a new annotation
  function addAnnotationSectionHtml(drawer, types) {
    const typeOptions = types.map(function (type) {
      return '<option value="' + type[0] + '">' + type[1] + "</option>";
    }).join("");
    return drawer.section("Add annotation",
      drawer.row("Type", '<select data-role="an-type">' + typeOptions + "</select>") +
      drawer.row("Text", '<input type="text" data-role="an-text" placeholder="optional label">') +
      drawer.row("x / y",
        '<input type="text" data-role="an-x" placeholder="x (µm)" class="g5d-half">' +
        '<input type="text" data-role="an-y" placeholder="y" class="g5d-half">') +
      drawer.row("x2 / y2",
        '<input type="text" data-role="an-x2" placeholder="x2 (µm)" class="g5d-half">' +
        '<input type="text" data-role="an-y2" placeholder="y2" class="g5d-half">') +
      drawer.row("Colour", '<input type="color" data-role="an-color" value="#c0392b">') +
      '<div class="g5d-actions"><button type="button" class="g5g-btn g5g-btn-main" data-act="an-add">Add</button>' +
      '<button type="button" class="g5g-btn" data-act="an-frompin">Fill x/y from last pinned point</button></div>');
  }

  // The coordinate fields one annotation needs (a horizontal line has no x, a vertical line no y, ...)
  function annotationCoordFieldsHtml(drawer, annotation, pathOf) {
    let coords = "";
    if (annotation.type !== "hline") {
      coords += drawer.text(pathOf("x"), G5.fin(annotation.x) ? annotation.x : "", "x", "numstr2");
    }
    if (annotation.type !== "vline" && annotation.type !== "xrange") {
      coords += drawer.text(pathOf("y"), G5.fin(annotation.y) ? annotation.y : "", "y", "numstr2");
    }
    if (annotation.type === "xrange" || annotation.type === "region") {
      coords += drawer.text(pathOf("x2"), G5.fin(annotation.x2) ? annotation.x2 : "", "x2", "numstr2");
    }
    if (annotation.type === "region") {
      coords += drawer.text(pathOf("y2"), G5.fin(annotation.y2) ? annotation.y2 : "", "y2", "numstr2");
    }
    return coords;
  }

  // Collapsible section to edit or delete one existing annotation
  function existingAnnotationSectionHtml(drawer, annotation, index) {
    const pathOf = fieldPath("annotations", index);
    const type = annotation.type;
    const coords = annotationCoordFieldsHtml(drawer, annotation, pathOf);
    const title = G5.esc(type) + (annotation.text ? ": " + G5.esc(annotation.text.slice(0, 30)) : "");
    let rows = drawer.row("Text", drawer.text(pathOf("text"), annotation.text, "")) +
      drawer.row("Coordinates", '<div class="g5d-coords">' + coords + "</div>") +
      drawer.row("Colour", drawer.color(pathOf("color"), annotation.color));
    if (type === "text" || type === "arrow" || annotation.text) {
      rows += drawer.row("Font size", drawer.range(pathOf("fontSize"), annotation.fontSize, 6, 40, 0.5));
    }
    if (type !== "text") {
      rows += drawer.row("Line width", drawer.range(pathOf("width"), annotation.width, 0.2, 10, 0.1));
    }
    if (type === "hline" || type === "vline") {
      rows += drawer.row("Line style", drawer.select(pathOf("dash"), annotation.dash, G5.DASHES));
    }
    rows += drawer.row("Opacity", drawer.range(pathOf("opacity"), annotation.opacity, 0.02, 1, 0.02)) +
      '<div class="g5d-actions"><button type="button" class="g5g-btn" data-act="an-del" data-arg="' + index +
      '">Delete</button></div>';
    return drawer.section(title, rows, false);
  }

  // ===== TAB "EXPORT" =====
  /* ------------------------------------------------------------------------
   * Tab "Export"
   * ---------------------------------------------------------------------- */
  // Section "File": file name and file format
  function exportFileSectionHtml(drawer, ctx) {
    const exportStyle = ctx.style.export;
    const formats = [
      ["png", "PNG (raster)"], ["svg", "SVG (editable vector)"], ["pdf", "PDF"],
      ["html", "Standalone interactive HTML"], ["csv", "CSV – plotting data"], ["json", "JSON – graph settings"]
    ];
    return drawer.section("File",
      drawer.row("File name",
        drawer.text(["export", "filename"], exportStyle.filename, G5.safeName(G5.graphTitle(ctx)))) +
      drawer.row("Format", drawer.select(["export", "format"], exportStyle.format, formats)));
  }

  // The dpi values offered in the Export tab
  function exportDpiChoices(exportStyle) {
    const dpiChoices = [
      [72, "72 dpi (screen)"], [150, "150 dpi"], [300, "300 dpi (print)"], [600, "600 dpi (publication)"],
      [1200, "1200 dpi"]
    ];
    // A dpi value from an imported settings file that is not in the list is added, so it stays selectable
    const isListed = dpiChoices.some(function (choice) {
      return choice[0] === exportStyle.dpi;
    });
    if (!isListed) {
      dpiChoices.push([exportStyle.dpi, exportStyle.dpi + " dpi"]);
    }
    return dpiChoices;
  }

  // Section "Size & resolution": unit, width, height, dpi and the resulting pixel size
  function exportSizeSectionHtml(drawer, exportStyle, dims, dpiChoices) {
    const inPixels = exportStyle.unit === "px";
    const maxSize = inPixels ? 16000 : 60;
    const sizeStep = inPixels ? 10 : 0.1;
    return drawer.section("Size & resolution",
      drawer.row("Unit",
        drawer.select(["export", "unit"], exportStyle.unit, [["cm", "cm"], ["in", "inch"], ["px", "pixels"]], "str",
          { rerender: true })) +
      drawer.row("Width", drawer.numIn(["export", "width"], exportStyle.width, 1, maxSize, sizeStep, "num"), "") +
      drawer.row("Height", drawer.numIn(["export", "height"], exportStyle.height, 1, maxSize, sizeStep, "num")) +
      drawer.row("Resolution",
        drawer.select(["export", "dpi"], exportStyle.dpi, dpiChoices, "num", { rerender: true })) +
      '<p class="g5d-hint" data-role="dims">PNG output: ' + dims.pxW + " × " + dims.pxH + " px" +
      (inPixels
        ? ""
        : " (" + (dims.inW * 2.54).toFixed(1) + " × " + (dims.inH * 2.54).toFixed(1) + " cm at " + dims.dpi +
          " dpi)") +
      "</p>");
  }

  // Section "Content": what the exported picture contains
  function exportContentSectionHtml(drawer, exportStyle) {
    const views = [["current", "Current zoomed view"], ["full", "Complete graph (default ranges)"]];
    return drawer.section("Content",
      drawer.row("Background",
        drawer.check(["export", "transparent"], exportStyle.transparent, "Transparent (PNG/SVG)")) +
      drawer.row("Include",
        drawer.check(["export", "title"], exportStyle.title, "Title") +
        drawer.check(["export", "legend"], exportStyle.legend, "Legend") +
        drawer.check(["export", "annotations"], exportStyle.annotations, "Annotations")) +
      drawer.row("View", drawer.select(["export", "view"], exportStyle.view, views)));
  }

  // The "Export" button and one quick button per file format
  function exportButtonsHtml() {
    const formatButtons = ["png", "svg", "pdf", "html", "csv", "json"].map(function (format) {
      return '<button type="button" class="g5g-btn" data-act="do-export" data-arg="' + format + '">' +
        format.toUpperCase() + "</button>";
    }).join("");
    return '<div class="g5d-actions g5d-export">' +
      '<button type="button" class="g5g-btn g5g-btn-main" data-act="do-export">Export</button>' +
      formatButtons + "</div>";
  }

  // ===== TAB "PRESETS": SAVE AND LOAD PRESETS =====
  /* ------------------------------------------------------------------------
   * Tab "Presets"
   * ---------------------------------------------------------------------- */
  // One button per built-in preset; the preset in use is highlighted
  function builtinPresetButtonsHtml(ctx) {
    return Object.keys(G5.PRESETS).map(function (presetKey) {
      return '<button type="button" class="g5g-btn' + (ctx.style.preset === presetKey ? " is-on" : "") +
        '" data-act="preset" data-arg="' + presetKey + '">' + G5.esc(G5.PRESETS[presetKey].label) + "</button>";
    }).join("");
  }

  // List of the styles the user saved in this browser, each with "Apply" and "Delete"
  function savedStylesListHtml(names) {
    if (!names.length) {
      return '<p class="g5d-hint">No saved styles yet.</p>';
    }
    return names.map(function (name) {
      return '<div class="g5d-lgrow"><span class="g5d-lgname">' + G5.esc(name) + "</span>" +
        '<button type="button" class="g5g-mini" data-act="upreset" data-arg="' + G5.esc(name) + '">Apply</button>' +
        '<button type="button" class="g5g-mini" data-act="upreset-del" data-arg="' + G5.esc(name) +
        '">Delete</button></div>';
    }).join("");
  }

  // Sections "Copy & apply formatting" and "Settings files (JSON)"
  function copyAndFilesSectionsHtml(drawer, hasCopiedFormat) {
    return drawer.section("Copy & apply formatting",
      '<div class="g5d-actions"><button type="button" class="g5g-btn" data-act="fmt-copy">Copy formatting</button>' +
      '<button type="button" class="g5g-btn" data-act="fmt-paste"' + (hasCopiedFormat ? "" : " disabled") +
      ">Paste formatting</button>" +
      '<button type="button" class="g5g-btn" data-act="fmt-apply-all">' +
      "Apply this formatting to all open graphs</button></div>") +
      drawer.section("Settings files (JSON)",
        '<div class="g5d-actions">' +
        '<button type="button" class="g5g-btn" data-act="do-export" data-arg="json">Export settings (JSON)</button>' +
        '<label class="g5g-btn">Import settings (JSON)' +
        '<input type="file" accept=".json,application/json" data-role="import-json" hidden></label></div>');
  }

  // Section "Reset": reset one chosen category or everything
  function resetSectionHtml(drawer) {
    const categories = [
      ["series", "Data series"], ["text", "Title & labels"], ["axes", "Axes"], ["legend", "Legend"],
      ["appearance", "Appearance"], ["quantiles", "Quantiles"], ["annotations", "Annotations"],
      ["export", "Export settings"]
    ];
    const categoryOptions = categories.map(function (category) {
      return '<option value="' + category[0] + '">' + category[1] + "</option>";
    }).join("");
    return drawer.section("Reset",
      '<div class="g5d-actions"><select data-role="reset-cat">' + categoryOptions + "</select>" +
      '<button type="button" class="g5g-btn" data-act="reset-cat-sel">Reset category</button>' +
      '<button type="button" class="g5g-btn" data-act="reset-all">Reset everything</button></div>');
  }

  // ===== WHAT HAPPENS WHEN A BUTTON IN THE SIDE PANEL IS CLICKED? =====
  /* ------------------------------------------------------------------------
   * Button actions. Each function below handles one button of the drawer
   * (the button's data-act attribute says which one). It returns true when
   * it changed the graph style, so that Drawer.act then redraws the graph
   * and the drawer, and false when there is nothing more to do.
   * ---------------------------------------------------------------------- */
  // "tab": switch to another tab and scroll its content to the top
  function showTab(drawer, tabName) {
    drawer.tab = tabName;
    drawer.el.querySelector(".g5d-body").scrollTop = 0;
    drawer.render();
    return false;
  }

  // Inserts text (or wraps selection in <sub>...</sub> / <sup>...</sup>) into an active contenteditable box
  // such as Plotly's inline title/axis/legend edit box (.plugin-edit-box).
  function insertIntoContentEditable(editable, chars) {
    editable.focus();
    const sel = window.getSelection ? window.getSelection() : null;
    let range = null;
    if (sel && sel.rangeCount > 0 && editable.contains(sel.anchorNode)) {
      range = sel.getRangeAt(0);
    } else if (sel) {
      range = document.createRange();
      range.selectNodeContents(editable);
      range.collapse(false);
      sel.removeAllRanges();
      sel.addRange(range);
    }
    if (!range) {
      editable.textContent = (editable.textContent || "") + chars;
    } else {
      const selectedText = range.toString();
      range.deleteContents();
      if (chars === "<sub></sub>" || chars === "<sup></sup>") {
        const openTag = chars.slice(0, 5);
        const closeTag = chars.slice(5);
        const beforeNode = document.createTextNode(openTag + selectedText);
        const afterNode = document.createTextNode(closeTag);
        range.insertNode(afterNode);
        range.insertNode(beforeNode);
        const caretRange = document.createRange();
        caretRange.setStartAfter(beforeNode);
        caretRange.collapse(true);
        sel.removeAllRanges();
        sel.addRange(caretRange);
      } else {
        const textNode = document.createTextNode(chars);
        range.insertNode(textNode);
        const caretRange = document.createRange();
        caretRange.setStartAfter(textNode);
        caretRange.collapse(true);
        sel.removeAllRanges();
        sel.addRange(caretRange);
      }
    }
    // Notify Plotly's inline edit box listener so it resizes and updates its live text buffer without blurring
    editable.dispatchEvent(new KeyboardEvent("keyup", { bubbles: true, key: "Unidentified", keyCode: 0, which: 0 }));
    return false;
  }

  // Finds the drawer text input to insert into, surviving drawer.render() DOM replacements.
  function resolveDrawerTextField(drawer) {
    const active = document.activeElement;
    if (active && drawer.el.contains(active) &&
        active.matches('input[type="text"]:not(.g5d-hex), textarea')) {
      return active;
    }
    if (drawer.lastText && drawer.el.contains(drawer.lastText)) {
      return drawer.lastText;
    }
    if (drawer.lastTextRef) {
      if (drawer.lastTextRef.role) {
        const byRole = roleElement(drawer, drawer.lastTextRef.role);
        if (byRole) {
          drawer.lastText = byRole;
          return byRole;
        }
      }
      if (drawer.lastTextRef.pathKey) {
        for (let i = 0; i < drawer.binds.length; i++) {
          const b = drawer.binds[i];
          if (b && Array.isArray(b.path) && b.path.join("|") === drawer.lastTextRef.pathKey) {
            const candidate = drawer.el.querySelector('input[type="text"][data-b="' + i + '"]:not(.g5d-hex)');
            if (candidate) {
              drawer.lastText = candidate;
              return candidate;
            }
          }
        }
      }
    }
    return null;
  }

  // "ins": insert a special character (or <sub></sub> / <sup></sup> around the selection) into the active edit box
  function insertSpecialChar(drawer, chars) {
    const active = document.activeElement;
    if (active && active.isContentEditable) {
      return insertIntoContentEditable(active, chars);
    }
    const field = resolveDrawerTextField(drawer);
    if (!field) {
      G5.toast("Click into a text field or graph title first.");
      return false;
    }
    const selStart = typeof field.selectionStart === "number" ? field.selectionStart : field.value.length;
    const selEnd = typeof field.selectionEnd === "number" ? field.selectionEnd : selStart;
    let insert = chars;
    let caret = selStart + insert.length;
    if (insert === "<sub></sub>" || insert === "<sup></sup>") {
      // Wrap the selected text: "<sub>" is 5 characters long, the caret goes right inside it
      const selected = field.value.slice(selStart, selEnd);
      insert = insert.slice(0, 5) + selected + insert.slice(5);
      caret = selStart + 5 + selected.length;
    }
    field.value = field.value.slice(0, selStart) + insert + field.value.slice(selEnd);
    field.focus({ preventScroll: true });
    field.setSelectionRange(caret, caret);
    // Tell the drawer that the field changed, exactly as if the user had typed
    field.dispatchEvent(new Event("input", { bubbles: true }));
    return false;
  }

  // "same-color": the markers of one series use the line colour again
  function useLineColorForMarkers(style, ctx, seriesKey) {
    const series = style.series[seriesKey];
    series.markerColor = "";
    series.markerLineColor = series.markerLineColor && G5.isMulti(ctx) ? series.markerLineColor : "";
    return true;
  }

  // "reset-series": put one series back to its default look (its name is kept)
  function resetSeries(inst, style, ctx, seriesKey) {
    const dataset = inst.datasets.filter(function (candidate) {
      return candidate.key === seriesKey;
    })[0];
    const defaults = G5.sanitizeStyle(ctx, null);
    if (dataset) {
      const keepName = style.series[seriesKey].name;
      style.series[seriesKey] = G5.clone(defaults.series[seriesKey]);
      style.series[seriesKey].name = keepName;
    }
    return true;
  }

  // "fmt-all": copy line and marker format of the chosen batch to all batches (not colours or names)
  function copySeriesFormatToAll(drawer, inst, style) {
    const copiedFields = ["width", "dash", "opacity", "showLines", "showMarkers", "markerSize", "symbol",
      "markerLineWidth", "barOpacity", "barLineWidth"];
    const source = style.series[roleElement(drawer, "fmt-src").value];
    inst.seriesKeys().forEach(function (key) {
      const series = style.series[key];
      copiedFields.forEach(function (field) {
        series[field] = source[field];
      });
    });
    G5.toast("Line and marker formatting applied to all batches.");
    return true;
  }

  // "lg-move": move one legend entry up or down; arg is "position:direction", for example "2:-1"
  function moveLegendEntry(inst, style, arg) {
    const keys = inst.seriesKeys();
    const order = completeLegendOrder(style.legend.order, keys);
    const parts = arg.split(":");
    const from = +parts[0];
    const to = from + (+parts[1]);
    if (to < 0 || to >= order.length) {
      return false;
    }
    const moved = order[from];
    order[from] = order[to];
    order[to] = moved;
    style.legend.order = order;
    return true;
  }

  // "zoom-to-range": take over the currently visible range of one axis as its manual minimum/maximum
  function useZoomAsManualRange(inst, style, axisKey) {
    const fullLayout = inst.plot._fullLayout;
    const plotlyAxisName = axisKey === "x" ? "xaxis" : "yaxis";
    if (!fullLayout || !fullLayout[plotlyAxisName]) {
      return false;
    }
    let range = fullLayout[plotlyAxisName].range.slice();
    if (fullLayout[plotlyAxisName].type === "log") {
      // Plotly stores the range of a logarithmic axis as exponents of 10
      range = [Math.pow(10, range[0]), Math.pow(10, range[1])];
    }
    style.axes[axisKey].auto = false;
    style.axes[axisKey].min = String(+range[0].toPrecision(6));
    style.axes[axisKey].max = String(+range[1].toPrecision(6));
    return true;
  }

  // "custom-q": read the custom percentiles, let Python compute them (this takes a moment) and redraw
  async function applyCustomPercentiles(drawer, inst, style) {
    const values = roleElement(drawer, "custom-q").value.split(/[,;\s]+/).filter(Boolean).map(function (text) {
      return G5.num(text, NaN);
    });
    const invalid = values.filter(function (value) {
      return !(value > 0 && value < 100);
    });
    if (invalid.length) {
      G5.toast("Percentiles must be between 0 and 100 (exclusive).", true);
      return;
    }
    // No duplicates, at most 12 values
    style.quantiles.custom = Array.from(new Set(values)).slice(0, 12);
    inst.styleChanged({ drawer: true });
    await inst.ensureCustomQuantiles();
    drawer.render();
  }

  // "an-add": create a new annotation from the form (after checking that the needed coordinates are filled in)
  function addAnnotation(drawer, style) {
    const type = roleElement(drawer, "an-type").value;
    const annotation = G5.sanitizeAnnotation({
      type: type,
      text: roleElement(drawer, "an-text").value,
      x: G5.num(roleElement(drawer, "an-x").value, null),
      y: G5.num(roleElement(drawer, "an-y").value, null),
      x2: G5.num(roleElement(drawer, "an-x2").value, null),
      y2: G5.num(roleElement(drawer, "an-y2").value, null),
      color: roleElement(drawer, "an-color").value,
      width: type === "point" ? 2.5 : 1.5
    });
    // The coordinates each annotation type cannot do without
    const needed = {
      text: ["x", "y"],
      arrow: ["x", "y"],
      hline: ["y"],
      vline: ["x"],
      point: ["x", "y"],
      xrange: ["x", "x2"],
      region: ["x", "x2", "y", "y2"]
    }[type];
    const missing = needed.filter(function (field) {
      return !G5.fin(annotation[field]);
    });
    if (missing.length) {
      G5.toast("Please enter: " + missing.join(", "), true);
      return false;
    }
    if ((type === "text") && !annotation.text) {
      G5.toast("Please enter a text.", true);
      return false;
    }
    style.annotations.push(annotation);
    G5.toast("Annotation added.");
    return true;
  }

  // "an-frompin": copy the coordinates of the last pinned point into the x / y fields of the form
  function fillAnnotationFromLastPin(drawer, inst) {
    const lastPin = inst.state.pins[inst.state.pins.length - 1];
    if (!lastPin) {
      G5.toast("No pinned point yet – click a point in the graph first.", true);
      return false;
    }
    roleElement(drawer, "an-x").value = lastPin.px;
    roleElement(drawer, "an-y").value = lastPin.py;
    return false;
  }

  // "an-clear": delete all annotations (can be taken back with the "Undo" link in the message)
  function deleteAllAnnotations(drawer, inst, style) {
    inst.flushCommit();
    style.annotations = [];
    inst.styleChanged({ drawer: true });
    inst.commit();
    drawer.render();
    G5.toast("All annotations deleted.", false, {
      label: "Undo",
      fn: function () {
        inst.undo();
      }
    });
    return false;
  }

  // "open-insp": open the data inspector below the graph and scroll to the graph
  function openInspector(inst) {
    inst.state.inspector = true;
    inst.inspEl.classList.remove("hidden");
    inst.renderInspector();
    inst.updateToolbar();
    inst.root.scrollIntoView({ behavior: "smooth", block: "nearest" });
    return false;
  }

  // "do-export": export the graph; the clicked button is switched off while the export runs
  async function exportFromDrawer(inst, style, format, button) {
    button.disabled = true;
    try {
      await G5.exportGraph(inst, format || style.export.format);
    } finally {
      button.disabled = false;
    }
  }

  // "preset": apply one of the built-in presets
  function applyBuiltinPreset(style, ctx, presetKey) {
    G5.applyPreset(style, presetKey, ctx);
    G5.toast("Preset “" + G5.PRESETS[presetKey].label + "” applied – all values remain editable.");
    return true;
  }

  // "upreset": apply a style the user saved earlier
  function applySavedStyle(style, ctx, name) {
    G5.applyFormat(style, G5.userPresets()[name], ctx);
    G5.toast("Style “" + name + "” applied.");
    return true;
  }

  // "upreset-del": delete a saved style
  function deleteSavedStyle(drawer, name) {
    const savedStyles = G5.userPresets();
    delete savedStyles[name];
    G5.lsSet(G5.LS_PRESETS, savedStyles);
    drawer.render();
    return false;
  }

  // "save-preset": save the current formatting under the name typed into the field
  function saveCurrentStyle(drawer, style, ctx) {
    const name = (roleElement(drawer, "preset-name").value || "").trim();
    if (!name) {
      G5.toast("Enter a name for the style.", true);
      return false;
    }
    G5.savePreset(name, G5.extractFormat(style, ctx));
    G5.toast("Style “" + name + "” saved.");
    drawer.render();
    return false;
  }

  // "fmt-copy": remember the formatting of this graph so that it can be pasted into another graph
  function copyFormat(drawer, style, ctx) {
    G5.lsSet(G5.LS_CLIP, G5.extractFormat(style, ctx));
    G5.toast("Formatting copied – open another graph and choose “Paste formatting”.");
    drawer.render();
    return false;
  }

  // "fmt-paste": apply the formatting that was copied before (does nothing if there is none)
  function pasteFormat(style, ctx) {
    const copied = G5.lsGet(G5.LS_CLIP, null);
    if (!copied) {
      return false;
    }
    G5.applyFormat(style, copied, ctx);
    G5.toast("Formatting pasted.");
    return true;
  }

  // "fmt-apply-all": apply the formatting of this graph to every other graph that is on the page
  function applyFormatToAllGraphs(inst, style, ctx) {
    const format = G5.extractFormat(style, ctx);
    let count = 0;
    G5.registry.forEach(function (graph) {
      if (graph === inst || !graph.root.isConnected) {
        return;
      }
      G5.applyFormat(graph.style, format, graph.ctx());
      graph.styleChanged();
      count++;
    });
    G5.toast("Formatting applied to " + count + " other open graph(s).");
    return false;
  }

  // Distributor: the name on the button (data-act) selects the matching function.
  // Runs the action of one drawer button (all actions that finish at once; "custom-q" and "do-export" wait
  // for an answer and are started in Drawer.act). Returns true when the graph style was changed.
  function runAction(drawer, action, arg, inst, style, ctx) {
    switch (action) {
      case "tab": return showTab(drawer, arg);
      case "ins": return insertSpecialChar(drawer, arg);
      case "auto-text":
        style.text[arg] = null;
        return true;
      case "same-color": return useLineColorForMarkers(style, ctx, arg);
      case "reset-series": return resetSeries(inst, style, ctx, arg);
      case "fmt-all": return copySeriesFormatToAll(drawer, inst, style);
      case "lg-move": return moveLegendEntry(inst, style, arg);
      case "zoom-to-range": return useZoomAsManualRange(inst, style, arg);
      case "reset-labels":
        style.quantiles.labelOffsets = {};
        return true;
      case "an-add": return addAnnotation(drawer, style);
      case "an-frompin": return fillAnnotationFromLastPin(drawer, inst);
      case "an-del":
        style.annotations.splice(+arg, 1);
        return true;
      case "an-clear": return deleteAllAnnotations(drawer, inst, style);
      case "open-insp": return openInspector(inst);
      case "preset": return applyBuiltinPreset(style, ctx, arg);
      case "upreset": return applySavedStyle(style, ctx, arg);
      case "upreset-del": return deleteSavedStyle(drawer, arg);
      case "save-preset": return saveCurrentStyle(drawer, style, ctx);
      case "fmt-copy": return copyFormat(drawer, style, ctx);
      case "fmt-paste": return pasteFormat(style, ctx);
      case "fmt-apply-all": return applyFormatToAllGraphs(inst, style, ctx);
      case "reset-cat":
        inst.resetUndoable(arg, "Settings of this tab reset.");
        return false;
      case "reset-cat-sel":
        inst.resetUndoable(roleElement(drawer, "reset-cat").value, "Category reset.");
        return false;
      case "reset-all":
        inst.resetUndoable(null, "All settings of this graph reset.");
        return false;
      default: return false;
    }
  }

  // ===== THE SIDE PANEL ITSELF =====
  // One object with all functions: open, close, draw and take over inputs.
  /* ------------------------------------------------------------------------
   * The drawer itself
   * ---------------------------------------------------------------------- */
  const Drawer = {
    el: null,            // the <aside> element of the drawer (created on first use)
    inst: null,          // the graph that is being edited (null = drawer closed)
    tab: "series",       // name of the tab that is shown
    binds: [],           // connections between input fields and settings, see bind()
    lastText: null,      // the text field that had the focus last (target of the "Insert" buttons)
    needsRefresh: false, // set by the graph when the drawer must be rebuilt after the next redraw
    forcedTab: null,     // an advanced tab that is shown although "Advanced options" is off
    secState: {},        // which collapsible sections are open: "tab|title" -> true/false
    opener: null,

    // Creates the drawer element once and attaches its event listeners
    ensure: function () {
      if (this.el) {
        return;
      }
      const el = document.createElement("aside");
      el.id = "g5g-drawer";
      el.className = "g5g-drawer hidden";
      el.setAttribute("aria-label", "Graph customization");
      el.innerHTML = drawerShellHtml();
      document.body.appendChild(el);
      this.el = el;
      const self = this;
      // Typing or dragging a slider: apply the value at once
      el.addEventListener("input", function (e) {
        self.onInput(e, false);
      });
      // A field was left / a choice was made; also handles the "Advanced options" tick box
      el.addEventListener("change", function (e) {
        if (e.target.matches('[data-role="adv"]')) {
          G5.PREFS.drawerAdvanced = e.target.checked;
          G5.lsSet(G5.LS_PREFS, G5.PREFS);
          self.forcedTab = null;
          if (!self.tabAvailable(self.tab)) {
            self.tab = "series";
          }
          self.render();
          return;
        }
        self.onInput(e, true);
      });
      // Remember which collapsible sections are open, so re-rendering keeps them as they are
      el.addEventListener("toggle", function (e) {
        const sectionKey = e.target && e.target.getAttribute && e.target.getAttribute("data-sec");
        if (sectionKey) {
          self.secState[sectionKey] = e.target.open;
        }
      }, true);
      // Keep focus and caret inside active drawer input or Plotly's inline contenteditable box when clicking Insert buttons
      el.addEventListener("mousedown", function (e) {
        const insBtn = e.target.closest('[data-act="ins"]');
        if (insBtn && el.contains(insBtn)) {
          e.preventDefault();
          e.stopPropagation();
        }
      });
      // Stop mouseup from reaching Plotly's document-level mouseup listener (which otherwise blurs .plugin-edit-box)
      el.addEventListener("mouseup", function (e) {
        const insBtn = e.target.closest('[data-act="ins"]');
        if (insBtn && el.contains(insBtn)) {
          e.stopPropagation();
        }
      });
      // A click on any button with a data-act attribute runs that action
      el.addEventListener("click", function (e) {
        const button = e.target.closest("[data-act]");
        if (button && el.contains(button)) {
          self.act(button.getAttribute("data-act"), button.getAttribute("data-arg"), button);
        }
      });
      // Remember the text field that was used last (for the "Insert" character buttons)
      el.addEventListener("focusin", function (e) {
        if (e.target.matches('input[type="text"]:not(.g5d-hex), textarea')) {
          self.lastText = e.target;
          const role = e.target.getAttribute("data-role");
          const bindAttr = e.target.getAttribute("data-b");
          const binding = bindAttr !== null ? self.binds[+bindAttr] : null;
          self.lastTextRef = {
            role: role || "",
            pathKey: binding && Array.isArray(binding.path) ? binding.path.join("|") : ""
          };
        }
      });
    },

    // Opens the drawer for one graph; force = show this tab even if it is an advanced one
    open: function (inst, tab, force) {
      this.ensure();
      this.inst = inst;
      this.tab = tab || this.tab || "series";
      if (force) {
        this.forcedTab = this.tab;
      }
      if (!this.tabAvailable(this.tab)) {
        this.tab = "series";
      }
      this.el.classList.remove("hidden");
      document.body.classList.add("g5g-drawer-open");
      G5.registry.forEach(function (graph) {
        graph.root.classList.toggle("g5g-editing", graph === inst);
      });
      this.render();
    },

    // Closes the drawer
    close: function () {
      if (!this.el) {
        return;
      }
      this.el.classList.add("hidden");
      document.body.classList.remove("g5g-drawer-open");
      G5.registry.forEach(function (graph) {
        graph.root.classList.remove("g5g-editing");
      });
      this.inst = null;
      this.forcedTab = null;
    },

    // Says whether a tab can be shown for the current graph and the "Advanced options" setting
    tabAvailable: function (tabName) {
      if (!this.inst) {
        return false;
      }
      const kind = this.inst.kind;
      if (tabName === "quantiles" && !(G5.KIND_INFO[kind].quantiles || kind === "quantcmp")) {
        return false;
      }
      const exists = TABS.some(function (tab) {
        return tab[0] === tabName;
      });
      if (!exists) {
        return false;
      }
      return G5.PREFS.drawerAdvanced || SIMPLE_TABS.indexOf(tabName) >= 0 || tabName === this.forcedTab;
    },

    // Registers the connection between an input field and a setting; returns its number (used as data-b)
    bind: function (path, type, extra) {
      this.binds.push(Object.assign({ path: path, type: type }, extra || {}));
      return this.binds.length - 1;
    },

    // Rebuilds the whole content of the drawer for the current graph and tab
    render: function () {
      const inst = this.inst;
      if (!inst || !this.el) {
        return;
      }
      this.binds = [];
      const ctx = inst.ctx();
      this.el.querySelector(".g5d-sub").textContent = G5.graphTitle(ctx) + " · " + G5.KIND_INFO[inst.kind].label;
      this.el.querySelector('[data-role="adv"]').checked = !!G5.PREFS.drawerAdvanced;
      this.el.querySelector(".g5d-tabs").innerHTML = tabButtonsHtml(this);
      this.needsRefresh = false;
      const body = this.el.querySelector(".g5d-body");
      const scroll = body.scrollTop;
      // Keep keyboard focus (and caret) in the field being edited when the panel refreshes
      const focus = rememberFocus(body);
      let html = "";
      try {
        html = this["tab_" + this.tab](ctx);
      } catch (err) {
        html = '<p class="g5g-err">' + G5.esc(err.message) + "</p>";
      }
      html += resetFooterHtml(this);
      body.innerHTML = html;
      body.scrollTop = scroll;
      restoreFocus(body, focus);
    },

    /* --- control builders: each returns the HTML of one kind of input field --- */
    // One labelled row: label on the left, the input field(s) on the right, an optional hint below
    row: function (label, ctl, hint) {
      return '<div class="g5d-row"><label>' + label + '</label><div class="g5d-ctl">' + ctl + "</div>" +
        (hint ? '<div class="g5d-hint">' + hint + "</div>" : "") + "</div>";
    },
    // Text field (ph = grey placeholder text shown while the field is empty)
    text: function (path, val, ph, type) {
      const bindIndex = this.bind(path, type || "str");
      return '<input type="text" data-b="' + bindIndex + '" value="' + G5.esc(val == null ? "" : val) +
        '" placeholder="' + G5.esc(ph || "") + '">';
    },
    // Number field with minimum, maximum and step
    numIn: function (path, val, min, max, step, type) {
      const bindIndex = this.bind(path, type || "num", { min: min, max: max });
      return '<input type="number" data-b="' + bindIndex + '" value="' + G5.esc(val) + '" min="' + min +
        '" max="' + max + '" step="' + (step || 1) + '">';
    },
    // Slider with the current value shown next to it
    range: function (path, val, min, max, step) {
      const bindIndex = this.bind(path, "num", { min: min, max: max });
      return '<input type="range" data-b="' + bindIndex + '" value="' + G5.esc(val) + '" min="' + min +
        '" max="' + max + '" step="' + step + '"><output data-o="' + bindIndex + '">' + G5.esc(val) + "</output>";
    },
    // Colour picker together with a text field for the hex code (both edit the same setting)
    color: function (path, val, extra) {
      const bindIndex = this.bind(path, "color", extra);
      const hex = toHex6(val);
      return '<input type="color" data-b="' + bindIndex + '" value="' + hex + '">' +
        '<input type="text" class="g5d-hex" data-b="' + bindIndex + '" value="' + hex +
        '" maxlength="7" spellcheck="false">';
    },
    // Tick box
    check: function (path, val, label, extra) {
      const bindIndex = this.bind(path, "bool", extra);
      return '<label class="g5d-chk"><input type="checkbox" data-b="' + bindIndex + '"' + (val ? " checked" : "") +
        "> " + (label || "") + "</label>";
    },
    // Drop-down list; opts is a list of [value, text shown]
    select: function (path, val, opts, type, extra) {
      const bindIndex = this.bind(path, type || "str", extra);
      const optionsHtml = opts.map(function (option) {
        return '<option value="' + G5.esc(option[0]) + '"' + (String(option[0]) === String(val) ? " selected" : "") +
          ">" + G5.esc(option[1]) + "</option>";
      }).join("");
      return '<select data-b="' + bindIndex + '">' + optionsHtml + "</select>";
    },
    // Collapsible section; it stays open or closed the way the user left it
    section: function (title, inner, open) {
      const key = this.tab + "|" + String(title).replace(/<[^>]+>/g, "").trim();
      const isOpen = key in this.secState ? this.secState[key] : open !== false;
      return '<details class="g5d-sec" data-sec="' + G5.esc(key) + '"' + (isOpen ? " open" : "") + "><summary>" +
        title + "</summary>" + inner + "</details>";
    },

    // A setting was changed: check the value, store it in the appearance, redraw the graph.
    // An input field of the drawer was edited: check the value and write it into the graph style.
    // isChange is true when the edit is finished (field left, choice made), false while typing.
    onInput: function (e, isChange) {
      const target = e.target;
      if (!target.hasAttribute("data-b") || !this.inst) {
        return;
      }
      const binding = this.binds[+target.getAttribute("data-b")];
      if (!binding) {
        return;
      }
      // While typing a hex colour, wait until it is complete
      if (binding.type === "color" && target.type === "text" && !isChange && !G5.isHex(target.value)) {
        return;
      }
      let value;
      switch (binding.type) {
        case "bool":
          value = target.checked;
          break;
        case "num":
          value = G5.num(target.value, NaN);
          if (!isFinite(value)) {
            return;
          }
          if (binding.min !== undefined) {
            value = G5.clamp(value, binding.min, binding.max);
          }
          break;
        case "color":
          if (!G5.isHex(target.value)) {
            // Not a colour: put the stored colour back into the field
            target.value = toHex6(getPath(this.inst.style, binding.path));
            return;
          }
          value = toHex6(target.value);
          break;
        case "strnull":
          value = target.value === "" ? null : target.value;
          break;
        case "numstr":
          value = target.value.trim();
          if (value !== "" && !isFinite(G5.num(value, NaN))) {
            return;
          }
          break;
        default:
          value = target.value;
      }
      setPath(this.inst.style, binding.path, value);
      if (binding.after) {
        binding.after(this.inst.style, value);
      }
      // Other fields that show the same setting (colour picker + hex field, slider + number) follow
      const bindIndex = target.getAttribute("data-b");
      this.el.querySelectorAll('[data-b="' + bindIndex + '"]').forEach(function (other) {
        if (other !== target && other.type !== "checkbox") {
          other.value = value;
        }
      });
      const output = this.el.querySelector('output[data-o="' + bindIndex + '"]');
      if (output) {
        output.textContent = value;
      }
      this.inst.styleChanged({ drawer: false });
      if (binding.rerender && isChange) {
        this.render();
      }
      if (binding.custom && isChange) {
        this.inst.ensureCustomQuantiles();
      }
    },

    /* --- tabs: each tab_xxx function returns the HTML of one tab --- */
    // Tab "Data Series": one section per series (plus tools for several batches)
    tab_series: function (ctx) {
      const self = this;
      const info = G5.KIND_INFO[ctx.kind];
      let html = "";
      if (info.barModes) {
        html += this.row("Histogram display",
          this.select(["bars", "mode"], ctx.style.bars.mode, info.barModes, "str", { rerender: true }));
      }
      if (G5.isMulti(ctx)) {
        html += multiBatchToolsHtml(this, ctx);
      }
      ctx.datasets.forEach(function (dataset, index) {
        html += seriesSectionHtml(self, ctx, dataset, index);
      });
      return html;
    },
    // The row of "Insert" buttons for special characters (µ, subscript, ...)
    charPalette: function () {
      const buttons = G5.SPECIAL_CHARS.map(function (chars) {
        const buttonText = chars.replace("<sub></sub>", "sub").replace("<sup></sup>", "sup");
        return '<button type="button" class="g5g-mini" data-act="ins" data-arg="' + G5.esc(chars) + '">' +
          G5.esc(buttonText) + "</button>";
      }).join("");
      return '<div class="g5d-chars">Insert symbol: ' + buttons + "</div>";
    },
    // Tab "Title & Labels"
    tab_text: function (ctx) {
      const st = ctx.style;
      const defaults = G5.defaultTexts(ctx);
      const isLogSizeAxis = G5.KIND_INFO[ctx.kind].x === "size" && st.axes.x.type === "log";
      const xPlaceholder = defaults.x + (isLogSizeAxis ? " (log scale)" : "");
      return this.charPalette() +
        titleSectionHtml(this, st.text, defaults) +
        axisLabelsSectionHtml(this, st.text, xPlaceholder, defaults.y) +
        textFormatSectionHtml(this, st.text);
    },
    // Tab "Axes": one section for the x-axis and one for the y-axis
    tab_axes: function (ctx) {
      const self = this;
      let html = "";
      [["x", "x-axis"], ["y", "y-axis"]].forEach(function (axisInfo) {
        html += axisSectionHtml(self, ctx, axisInfo[0], axisInfo[1]);
      });
      return html;
    },
    // Tab "Legend"
    tab_legend: function (ctx) {
      const legend = ctx.style.legend;
      const keys = ctx.datasets.map(function (dataset) {
        return dataset.key;
      });
      const order = completeLegendOrder(legend.order, keys);
      const entryRows = legendEntryRowsHtml(this, ctx, order);
      return legendMainSectionHtml(this, legend) +
        this.section("Entries (name, visibility, order)", entryRows) +
        legendStylingSectionHtml(this, legend);
    },
    // Tab "Appearance"
    tab_appearance: function (ctx) {
      const appearance = ctx.style.appearance;
      return coloursAndGridSectionHtml(this, appearance) +
        sizeAndMarginsSectionHtml(this, appearance) +
        overallFontSectionHtml(this, appearance);
    },
    // Tab "Quantiles" (D10, D50, D90 and custom percentiles)
    tab_quantiles: function (ctx) {
      const quantiles = ctx.style.quantiles;
      if (ctx.kind === "quantcmp") {
        return quantileComparisonTabHtml(this, ctx);
      }
      let html = characteristicQuantilesSectionHtml(this, ctx) +
        quantileLabelsSectionHtml(this, quantiles) +
        customPercentilesSectionHtml(this, quantiles);
      if (G5.isMulti(ctx)) {
        html += quantilesPerBatchSectionHtml(this, ctx);
      }
      return html;
    },
    // Tab "Annotations": form for a new annotation and the list of existing ones
    tab_annotations: function (ctx) {
      const self = this;
      const annotations = ctx.style.annotations;
      const hasSizeAxis = G5.KIND_INFO[ctx.kind].x === "size";
      let html = addAnnotationSectionHtml(this, annotationTypeChoices(hasSizeAxis));
      if (annotations.length) {
        const list = annotations.map(function (annotation, index) {
          return existingAnnotationSectionHtml(self, annotation, index);
        }).join("");
        html += '<div class="g5d-subhead">Existing annotations (' + annotations.length +
          ') <button type="button" class="g5g-mini" data-act="an-clear">Delete all</button></div>' + list;
      }
      return html;
    },
    // Tab "Export"
    tab_export: function (ctx) {
      const exportStyle = ctx.style.export;
      const dims = G5.exportDims(exportStyle);
      const dpiChoices = exportDpiChoices(exportStyle);
      return exportFileSectionHtml(this, ctx) +
        exportSizeSectionHtml(this, exportStyle, dims, dpiChoices) +
        exportContentSectionHtml(this, exportStyle) +
        exportButtonsHtml();
    },
    // Tab "Presets": built-in presets, saved styles, copy/paste of formatting, settings files, reset
    tab_presets: function (ctx) {
      const savedStyles = G5.userPresets();
      const names = Object.keys(savedStyles);
      const builtinButtons = builtinPresetButtonsHtml(ctx);
      const savedList = savedStylesListHtml(names);
      const copiedFormat = G5.lsGet(G5.LS_CLIP, null);
      return this.section("Built-in presets",
        '<div class="g5d-btns">' + builtinButtons + "</div>") +
        this.section("Saved styles (this browser)", savedList +
          '<div class="g5d-actions"><input type="text" data-role="preset-name" placeholder="Name of new style">' +
          '<button type="button" class="g5g-btn" data-act="save-preset">Save current style</button></div>') +
        copyAndFilesSectionsHtml(this, !!copiedFormat) +
        resetSectionHtml(this);
    },

    // A button of the drawer was clicked: action is its data-act attribute, arg its data-arg attribute
    act: async function (action, arg, btn) {
      const inst = this.inst;
      if (action === "close") {
        this.close();
        return;
      }
      if (!inst) {
        return;
      }
      const style = inst.style;
      const ctx = inst.ctx();
      // These two actions wait for an answer (from Python / the export) and do their own redrawing
      if (action === "custom-q") {
        await applyCustomPercentiles(this, inst, style);
        return;
      }
      if (action === "do-export") {
        await exportFromDrawer(inst, style, arg, btn);
        return;
      }
      const styleWasChanged = runAction(this, action, arg, inst, style, ctx);
      if (styleWasChanged) {
        inst.styleChanged({ drawer: true });
        this.render();
      }
    }
  };

  // Import of settings files is handled through the hidden file input in the Presets tab
  document.addEventListener("change", function (e) {
    const input = e.target;
    if (!input.matches || !input.matches('input[data-role="import-json"]') || !Drawer.inst) {
      return;
    }
    const file = input.files && input.files[0];
    // Empty the field so that choosing the same file again triggers a new import
    input.value = "";
    if (!file) {
      return;
    }
    const reader = new FileReader();
    reader.onload = function () {
      try {
        const what = G5.importSettings(Drawer.inst, JSON.parse(String(reader.result || "")));
        Drawer.inst.styleChanged({ drawer: true });
        Drawer.inst.ensureCustomQuantiles();
        Drawer.render();
        G5.toast("Imported " + what + ".");
      } catch (err) {
        G5.toast("Import failed: " + err.message, true);
      }
    };
    reader.readAsText(file);
  });

  // annotation coordinate fields accept empty input (= keep) or numbers
  // (this wraps Drawer.onInput: coordinate fields are handled here, every other field by the original function)
  const _origOnInput = Drawer.onInput;
  Drawer.onInput = function (e, isChange) {
    const target = e.target;
    if (target.hasAttribute && target.hasAttribute("data-b")) {
      const binding = this.binds[+target.getAttribute("data-b")];
      if (binding && binding.type === "numstr2") {
        const value = G5.num(target.value, NaN);
        if (!isFinite(value)) {
          return;
        }
        setPath(this.inst.style, binding.path, value);
        this.inst.styleChanged({ drawer: false });
        return;
      }
    }
    return _origOnInput.call(this, e, isChange);
  };
  G5Graphs.Drawer = Drawer;

  // Shared with the other graph files (they use these names as G5.name)
  G5.Drawer = Drawer;
})();
