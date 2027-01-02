// ===== CONTROL OF THE PAGE: TABS 1 TO 3 =====
// WHAT: Reads the inputs, sends them to the Python server and shows the answers.
// The calculations are NOT done here but in Python (powder_tool/). Tab 4 (DoE) is in doe.js.
// USED BY: index.html (loads this file as a script). USES: the graph files in web/graphs/.
// MAIN FUNCTIONS: postJson(), calculateSieve(), runCompareBatches(), recalculateFlow().
// $("name") always gets the element of the page with this id (short form of getElementById).
/*
 * Group 5 Powder Characterization Tool - browser code of the page (index.html).
 *
 * This file reads what the user types or uploads, sends it to the local Python
 * server ("/api/..." addresses) and shows the answers. All calculations are done
 * in Python; this file only collects input and displays results.
 *
 * Order of this file:
 *   1. Helpers                 (small tools used by all tabs)
 *   2. Sieve Analysis tab
 *   3. Sieve Comparison tab
 *   4. Flowability Calculations tab
 *   5. Media                   (experiment pictures and videos from the media/ folder)
 *   6. Start-up                (tab switching, Quit button, first actions after loading)
 *
 * Everything is wrapped in one function that runs immediately, so the names used
 * here stay private and cannot collide with the graph code (the files in graphs/).
 */
(function () {
  "use strict";

  // ===== HELPER FUNCTIONS FOR ALL TABS =====
  /* =======================================================================
   * 1. HELPERS
   * ===================================================================== */

  // Short form of document.getElementById: returns the page element with this id.
  function $(id) {
    return document.getElementById(id);
  }

  // Security: characters such as < are made harmless before text is written into the page.
  // Makes a value safe to insert into HTML (replaces the characters & < > " ').
  function escapeHtml(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  // INPUT: tab and text. IN THE APP: red error box in the matching tab.
  // Shows an error message in the red box of one tab ("sieve", "compare" or "flowability").
  function showError(tabKey, message) {
    const errorBox = $("error-" + tabKey);
    if (!errorBox) {
      return;
    }
    errorBox.textContent = message;
    errorBox.classList.remove("hidden");
    errorBox.scrollIntoView({ block: "nearest" });
  }

  // Empties and hides the error box of one tab.
  function clearError(tabKey) {
    const errorBox = $("error-" + tabKey);
    if (!errorBox) {
      return;
    }
    errorBox.textContent = "";
    errorBox.classList.add("hidden");
  }

  // Chooses the colour for a rating (e.g. green for "Good", red for "Poor").
  // Chooses the badge colour class that fits a rating text such as "Good" or "Poor".
  function ratingBadgeClass(ratingText) {
    const rating = String(ratingText || "").toLowerCase();
    if (!rating || rating === "n/a" || rating === "-") {
      return "badge-neutral";
    }
    if (rating.includes("poor")) {
      return "badge-poor";
    }
    if (rating.includes("excellent") || rating.includes("good")) {
      return "badge-good";
    }
    if (rating.includes("fair") || rating.includes("passable")) {
      return "badge-warn";
    }
    return "badge-neutral";
  }

  // Builds the HTML of a coloured rating badge.
  function renderBadgeHtml(text) {
    const badgeClass = ratingBadgeClass(text);
    return '<span class="badge ' + badgeClass + '">' + escapeHtml(text) + "</span>";
  }

  // Tells whether a table column holds ratings (decided from its header text).
  function isRatingHeader(header) {
    const headerText = String(header || "").toLowerCase();
    return headerText.includes("rating") || headerText.includes("flowability") ||
      headerText.includes("property") || headerText.includes("class");
  }

  // WHAT: Builds a table on the page from headings and rows.
  // Fills a table (head and body given by their ids) with header texts and rows of cells.
  function renderDataTable(headId, bodyId, headers, rows, badgeRatingCols) {
    const thead = $(headId);
    const tbody = $(bodyId);
    if (!thead || !tbody) {
      return;
    }

    const headCells = headers.map(function (header) {
      return "<th>" + escapeHtml(header) + "</th>";
    }).join("");
    thead.innerHTML = "<tr>" + headCells + "</tr>";

    const bodyRows = rows.map(function (row) {
      const cells = row.map(function (cell, columnIndex) {
        const text = cell == null ? "" : String(cell);
        if (badgeRatingCols && isRatingHeader(headers[columnIndex]) && text && text !== "N/A") {
          return "<td>" + renderBadgeHtml(text) + "</td>";
        }
        return "<td>" + escapeHtml(text) + "</td>";
      }).join("");
      return "<tr>" + cells + "</tr>";
    }).join("");
    tbody.innerHTML = bodyRows;
  }

  // ===== CONNECTION TO PYTHON: SEND A REQUEST, WAIT FOR THE ANSWER =====
  // INPUT: address (e.g. "/api/sieve") and data. OUTPUT: answer of the server or an error.
  // The counterpart is do_POST() in server.py. "await" = wait for the answer without blocking the page.
  // Sends data as JSON to the Python server and returns the answer; throws an Error if the server reports one.
  async function postJson(endpoint, payload) {
    const response = await fetch(endpoint, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload || {})
    });

    let data;
    try {
      data = await response.json();
    } catch (_err) {
      throw new Error("Server returned an unreadable response (HTTP " + response.status + ").");
    }

    if (!response.ok && (!data || !data.error)) {
      throw new Error("Request failed with HTTP " + response.status + ".");
    }
    if (!data || data.ok === false) {
      throw new Error((data && data.error) ? data.error : "Calculation failed.");
    }
    return data;
  }

  // Turns base64 text (the form in which the server sends ZIP and PNG files) into raw bytes.
  function base64ToBytes(base64Text) {
    const binary = atob(base64Text);
    const bytes = new Uint8Array(binary.length);
    for (let i = 0; i < binary.length; i++) {
      bytes[i] = binary.charCodeAt(i);
    }
    return bytes;
  }

  // Saves text or data as a file in the download folder of the browser.
  // Saves content (a text or raw bytes) as a file through the browser's download function.
  function downloadFile(content, filename, mimeType) {
    const url = URL.createObjectURL(new Blob([content], { type: mimeType }));
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(function () {
      URL.revokeObjectURL(url);
    }, 1500);
  }

  // Fetches one of the ready-to-fill CSV template files from the server and downloads it.
  async function downloadCsvTemplate(templateKey, errorTabKey) {
    clearError(errorTabKey);
    try {
      const data = await postJson("/api/template", { template: templateKey });
      downloadFile(data.csv_text, data.filename, "text/csv;charset=utf-8");
    } catch (err) {
      showError(errorTabKey, err.message || "Could not download CSV template.");
    }
  }

  // Manages the "Load example" dropdown menus across tabs (open/close, checkmark, Escape & outside click).
  const exampleDropdowns = {};

  function closeAllExampleDropdowns(exceptKey) {
    Object.keys(exampleDropdowns).forEach(function (key) {
      if (key === exceptKey) {
        return;
      }
      exampleDropdowns[key].close(false);
    });
  }

  function setExampleDropdownSelection(key, sampleKey) {
    const controller = exampleDropdowns[key];
    if (controller) {
      controller.setSelected(sampleKey || "");
    }
  }

  function getExampleDropdownSelection(key) {
    const controller = exampleDropdowns[key];
    return controller ? controller.getSelected() : "";
  }

  function initExampleDropdown(key, onSelect) {
    const root = document.querySelector('.example-dropdown[data-example-dropdown="' + key + '"]');
    if (!root) {
      return null;
    }
    const toggle = root.querySelector(".example-dropdown-toggle");
    const menu = root.querySelector(".example-dropdown-menu");
    const items = Array.prototype.slice.call(root.querySelectorAll(".example-dropdown-item"));
    let selectedSample = "";

    function isOpen() {
      return !menu.classList.contains("hidden");
    }

    function open() {
      if (toggle.disabled) {
        return;
      }
      closeAllExampleDropdowns(key);
      menu.classList.remove("hidden");
      toggle.setAttribute("aria-expanded", "true");
    }

    function close(restoreFocus) {
      if (!isOpen()) {
        return;
      }
      menu.classList.add("hidden");
      toggle.setAttribute("aria-expanded", "false");
      if (restoreFocus) {
        toggle.focus();
      }
    }

    function setSelected(sampleKey) {
      selectedSample = sampleKey || "";
      items.forEach(function (item) {
        const isChosen = selectedSample !== "" && item.getAttribute("data-sample") === selectedSample;
        item.classList.toggle("is-selected", isChosen);
        item.setAttribute("aria-checked", isChosen ? "true" : "false");
      });
    }

    toggle.addEventListener("click", function (event) {
      event.stopPropagation();
      if (isOpen()) {
        close(false);
      } else {
        open();
      }
    });

    toggle.addEventListener("keydown", function (event) {
      if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        event.preventDefault();
        if (!isOpen()) {
          open();
        }
        if (items.length) {
          const targetIdx = event.key === "ArrowUp" ? items.length - 1 : 0;
          items[targetIdx].focus();
        }
      }
    });

    menu.addEventListener("keydown", function (event) {
      if (event.key === "Escape") {
        event.preventDefault();
        close(true);
        return;
      }
      const idx = items.indexOf(document.activeElement);
      if (event.key === "ArrowDown") {
        event.preventDefault();
        if (items.length) {
          items[(idx + 1 + items.length) % items.length].focus();
        }
      } else if (event.key === "ArrowUp") {
        event.preventDefault();
        if (items.length) {
          items[(idx - 1 + items.length) % items.length].focus();
        }
      } else if (event.key === "Home" && items.length) {
        event.preventDefault();
        items[0].focus();
      } else if (event.key === "End" && items.length) {
        event.preventDefault();
        items[items.length - 1].focus();
      } else if (event.key === "Tab") {
        close(false);
      }
    });

    items.forEach(function (item) {
      item.addEventListener("click", function () {
        const sampleKey = item.getAttribute("data-sample") || "";
        close(false);
        if (sampleKey && typeof onSelect === "function") {
          onSelect(sampleKey, toggle);
        }
      });
    });

    const controller = {
      root: root,
      toggle: toggle,
      isOpen: isOpen,
      open: open,
      close: close,
      getSelected: function () {
        return selectedSample;
      },
      setSelected: setSelected
    };
    exampleDropdowns[key] = controller;
    return controller;
  }

  function initExampleDropdownGlobalListeners() {
    document.addEventListener("click", function (event) {
      Object.keys(exampleDropdowns).forEach(function (key) {
        const controller = exampleDropdowns[key];
        if (controller.isOpen() && !controller.root.contains(event.target)) {
          controller.close(false);
        }
      });
    });

    document.addEventListener("keydown", function (event) {
      if (event.key !== "Escape") {
        return;
      }
      Object.keys(exampleDropdowns).forEach(function (key) {
        const controller = exampleDropdowns[key];
        if (controller.isOpen()) {
          const focusInside = controller.root.contains(document.activeElement);
          controller.close(focusInside);
        }
      });
    });
  }

  // OUTPUT: true when Plotly is loaded. Otherwise the page shows the pictures from Python.
  // Tells whether the interactive graphs (Plotly.js, graphs/) can be used; otherwise PNG images are shown.
  function interactiveGraphs() {
    return !!(window.G5Graphs && window.G5Graphs.available());
  }

  // Adds graphs that you customized yourself to the ZIP file.
  // Adds the customized interactive graphs to a ZIP from the server and downloads the new ZIP.
  async function downloadZipWithCustomGraphs(baseZipBase64, zipName, specs, button) {
    const buttonLabel = button.innerHTML;
    button.disabled = true;
    button.textContent = "Rendering customized graphs ...";
    try {
      const files = await window.G5Graphs.renderCustomFiles(specs, "customized/");
      const hasZipEnding = String(zipName || "graphs.zip").toLowerCase().endsWith(".zip");
      const stem = hasZipEnding ? String(zipName).slice(0, -4) : String(zipName || "graphs");
      const answer = await postJson("/api/zip_bundle", {
        base_zip: baseZipBase64,
        files: files,
        zip_name: stem + "_customized"
      });
      downloadFile(base64ToBytes(answer.zip), answer.zip_name, "application/zip");
    } catch (err) {
      window.G5Graphs.toast("ZIP export failed: " + (err.message || err), true);
    } finally {
      button.disabled = false;
      button.innerHTML = buttonLabel;
    }
  }

  // Builds the min/max fields for your own limits ("Acceptance limits").
  // Builds the HTML of the fold-out "Acceptance limits" box: one min and one max field per limit.
  function buildLimitsHtml(prefix, limitDefs) {
    const rows = limitDefs.map(function (limitDef) {
      const idStart = prefix + "-lim-" + limitDef[0];
      return (
        '<div class="lim-row"><span>' + escapeHtml(limitDef[1]) + "</span>" +
        '<input type="text" inputmode="decimal" id="' + idStart + '-min" placeholder="min">' +
        '<input type="text" inputmode="decimal" id="' + idStart + '-max" placeholder="max"></div>'
      );
    }).join("");
    return (
      '<details class="opt-details"><summary>Acceptance limits (optional)</summary><div class="lim-grid">' +
      rows +
      '</div><span class="field-hint">Leave a field empty to skip that limit. ' +
      "Results are marked &ldquo;Within limits&rdquo; or &ldquo;Outside limits&rdquo;.</span></details>"
    );
  }

  // Reads these fields; they are checked in Python with check_limits() in sieve.py.
  // Reads the min/max limit fields and returns them in the form the server expects.
  function collectLimitInputs(prefix, limitDefs) {
    const limits = {};
    limitDefs.forEach(function (limitDef) {
      const minField = $(prefix + "-lim-" + limitDef[0] + "-min");
      const maxField = $(prefix + "-lim-" + limitDef[0] + "-max");
      limits[limitDef[0]] = {
        min: minField ? minField.value.trim() : "",
        max: maxField ? maxField.value.trim() : ""
      };
    });
    return limits;
  }

  // Colours "Within limits" green and "Outside limits" red.
  // Fills a table and shows "Within limits" / "Outside limits" cells as green / red badges.
  function renderLimitStatusTable(headEl, bodyEl, header, rows) {
    if (!headEl || !bodyEl) {
      return;
    }
    headEl.innerHTML = "<tr>" + header.map(function (headerText) {
      return "<th>" + escapeHtml(headerText) + "</th>";
    }).join("") + "</tr>";
    bodyEl.innerHTML = rows.map(function (row) {
      return "<tr>" + row.map(function (cell) {
        const text = String(cell == null ? "" : cell);
        if (text === "Within limits") {
          return '<td><span class="badge badge-good">' + escapeHtml(text) + "</span></td>";
        }
        if (text.indexOf("Outside limits") === 0) {
          return '<td><span class="badge badge-poor">' + escapeHtml(text) + "</span></td>";
        }
        return "<td>" + escapeHtml(text) + "</td>";
      }).join("") + "</tr>";
    }).join("");
  }

  // ===== TAB 1: SIEVE ANALYSIS =====
  /* =======================================================================
   * 2. SIEVE ANALYSIS TAB
   * Saved batch strip, input table, calculation, graphs, and report options
   * (powder balance, limit check, plot metadata, ZIP export).
   * ===================================================================== */

  // Acceptance limits of this tab: [key sent to the server, label shown to the user].
  const LIMIT_DEFS_SIEVE = [
    ["d10", "D10 / µm"],
    ["d50", "D50 / µm"],
    ["d90", "D90 / µm"],
    ["relative_span", "Relative span / –"],
    ["recovery_pct", "Recovery / %"]
  ];
  // Formulation fields under "Report Options": [id of the input field, name sent to the server].
  const FORMULATION_FIELDS = [
    ["sieve-f-name", "Formulation"],
    ["sieve-f-batch", "Batch ID"],
    ["sieve-f-binder", "Binder / excipients"],
    ["sieve-f-ls", "L/S ratio"],
    ["sieve-f-notes", "Notes"]
  ];
  // Built-in examples shared by Sieve Analysis and Sieve Comparison.
  const SIEVE_SAMPLES = {
    sieve_pd01: { label: "Example 1 (PD01)", fileName: "Example_1_PD01.csv" },
    sieve_reference: { label: "Example 2 (Reference)", fileName: "Example_2_Reference.csv" },
    sieve_example: { label: "Example 3 (Synthetic)", fileName: "Example_3_Synthetic.csv" }
  };
  // Mesh sizes (µm) of the sieve stack shown at start, coarsest first; 0 is the pan.
  // These are the sieves of the built-in samples (sample_data/sieve_PD01.csv).
  const DEFAULT_SIEVE_MESH_UM = ["1600", "1400", "1000", "800", "630", "400", "315", "125", "0"];

  // Data of the currently displayed calculation, kept for the interactive graphs and the ZIP export.
  let sieveGraphData = null;
  let sieveStaticCharts = [];

  // Saved batches in the Sieve Analysis tab so manual and loaded batches appear in the Batches bar.
  let sieveBatchSeq = 1;
  // ===== MEMORY OF TAB 1 =====
  // Holds all batches and the number of the batch that is selected at the moment.
  const sieveState = {
    batches: [],
    selectedIndex: 0
  };

  function emptySieveFormulation() {
    const out = {};
    FORMULATION_FIELDS.forEach(function (fieldDef) {
      out[fieldDef[1]] = "";
    });
    return out;
  }

  function emptySieveLimits() {
    const out = {};
    LIMIT_DEFS_SIEVE.forEach(function (limitDef) {
      out[limitDef[0]] = { min: "", max: "" };
    });
    return out;
  }

  // Finds a free name for a new batch, so that two batches do not get the same name by accident.
  // Returns "Batch 1", "Batch 2", ... with the lowest number that no batch in the list uses yet.
  function nextBatchName(batches) {
    const used = batches.map(function (batch, index) {
      return String(batch.name || "").trim() || ("Batch " + (index + 1));
    });
    let number = 1;
    while (used.indexOf("Batch " + number) >= 0) {
      number++;
    }
    return "Batch " + number;
  }

  // OUTPUT: an empty new batch with the usual sieve stack.
  function blankSieveBatch(name) {
    return {
      uid: "sieve-" + (sieveBatchSeq++),
      name: name || "Batch 1",
      sampleKey: "",
      rows: DEFAULT_SIEVE_MESH_UM.map(function (mesh) {
        return [mesh, "", ""];
      }),
      xMax: "2000",
      interp: "linear",
      initialMass: "",
      formulation: emptySieveFormulation(),
      limits: emptySieveLimits(),
      flowColumns: {},      // flowability columns of an uploaded CSV file; only Sieve Comparison uses them
      revision: 0,          // counts the changes, so a late answer for old inputs can be recognised
      lastSieve: null,
      lastReport: null
    };
  }

  function currentSieveBatch() {
    return sieveState.batches[sieveState.selectedIndex];
  }

  function sieveBatchDisplayName(batch, index) {
    const trimmed = batch && batch.name ? String(batch.name).trim() : "";
    return trimmed || ("Batch " + (index + 1));
  }

  function sieveBatchHasWeights(batch) {
    if (!batch || !Array.isArray(batch.rows)) {
      return false;
    }
    return batch.rows.some(function (row) {
      return String(row[1] == null ? "" : row[1]).trim() !== "" ||
        String(row[2] == null ? "" : row[2]).trim() !== "";
    });
  }

  function isSieveBatchUntouched(batch) {
    if (!batch || sieveBatchHasWeights(batch)) {
      return false;
    }
    if (String(batch.initialMass || "").trim() !== "") {
      return false;
    }
    const form = batch.formulation || {};
    return Object.keys(form).every(function (k) {
      return String(form[k] || "").trim() === "";
    });
  }

  // Discards stored results because the inputs have changed.
  function invalidateCurrentSieveCalc() {
    const batch = currentSieveBatch();
    if (batch) {
      batch.revision++;
      batch.lastSieve = null;
      batch.lastReport = null;
    }
  }

  // Discards only the report. IN THE APP: hint "The report options have changed".
  // Runs when only an input of the report changes (initial mass, formulation, limits, batch name):
  // D10, D50 and D90 stay valid, but the report below them does not.
  function invalidateCurrentSieveReport() {
    const batch = currentSieveBatch();
    if (!batch) {
      return;
    }
    batch.revision++;
    batch.lastReport = null;
    if (batch.lastSieve) {
      showReportOutdatedNote();
    }
  }

  // Replaces the report by a hint that it has to be calculated again.
  function showReportOutdatedNote() {
    const extras = $("sieve-extras");
    extras.innerHTML = '<div class="alert alert-info">The report options have changed. Click &ldquo;Calculate sieve ' +
      "analysis&rdquo; to update the report.</div>";
    extras.classList.remove("hidden");
  }

  // Writes "Sieve 1", "Sieve 2", ... in the first column; the last row is called "Pan" if its mesh size is 0.
  function updateSieveStageLabels() {
    const tbody = $("sieve-tbody");
    const rows = tbody.querySelectorAll("tr");
    rows.forEach(function (tr, rowIndex) {
      const meshInput = tr.querySelector('input[data-col="mesh"]');
      const stageEl = tr.querySelector(".stage-tag");
      const meshVal = meshInput ? meshInput.value.trim().replace(",", ".") : "";
      const isLastRow = rowIndex === rows.length - 1;
      const isPan = (isLastRow && meshVal !== "" && (meshVal === "0" || Number(meshVal) === 0));
      if (stageEl) {
        stageEl.textContent = isPan ? "Pan" : ("Sieve " + (rowIndex + 1));
      }
    });
  }

  // Builds one row of the input table: mesh size, empty sieve, sieve with powder, button "Remove".
  // Creates one row of the sieve input table (mesh size, empty weight, full weight, Remove button).
  function createSieveRow(mesh, emptyWeight, fullWeight) {
    const tr = document.createElement("tr");
    tr.innerHTML =
      '<td><span class="stage-tag"></span></td>' +
      '<td><input type="text" inputmode="decimal" data-col="mesh" value="' + escapeHtml(mesh) +
      '" placeholder="e.g. 500"></td>' +
      '<td><input type="text" inputmode="decimal" data-col="empty" value="' + escapeHtml(emptyWeight) +
      '" placeholder="e.g. 320.0"></td>' +
      '<td><input type="text" inputmode="decimal" data-col="full" value="' + escapeHtml(fullWeight) +
      '" placeholder="e.g. 325.0"></td>' +
      '<td class="col-action"><button type="button" class="btn-row-remove" title="Remove row">Remove</button></td>';

    const meshInput = tr.querySelector('input[data-col="mesh"]');
    meshInput.addEventListener("input", function () {
      updateSieveStageLabels();
      invalidateCurrentSieveCalc();
    });
    tr.querySelectorAll('input[data-col="empty"], input[data-col="full"]').forEach(function (weightInput) {
      weightInput.addEventListener("input", function () {
        invalidateCurrentSieveCalc();
        renderSieveBatchChips();
      });
    });

    const removeBtn = tr.querySelector(".btn-row-remove");
    removeBtn.addEventListener("click", function () {
      const tbody = $("sieve-tbody");
      if (tbody.querySelectorAll("tr").length <= 2) {
        showError("sieve", "At least 2 rows (sieve + pan) are required.");
        return;
      }
      clearError("sieve");
      tr.remove();
      updateSieveStageLabels();
      invalidateCurrentSieveCalc();
      saveCurrentSieveBatchFromDom();
      renderSieveBatchChips();
    });

    return tr;
  }

  // Replaces all rows of the sieve input table; each row is [mesh, empty weight, full weight].
  function setSieveTableRows(rows) {
    const tbody = $("sieve-tbody");
    tbody.innerHTML = "";
    rows.forEach(function (row) {
      tbody.appendChild(createSieveRow(row[0], row[1], row[2]));
    });
    updateSieveStageLabels();
  }

  // Adds an empty row to the sieve input table (above the pan row, if there is one).
  function addSieveRow() {
    clearError("sieve");
    const tbody = $("sieve-tbody");
    const newRow = createSieveRow("", "", "");
    const existingRows = tbody.querySelectorAll("tr");
    if (existingRows.length > 0) {
      const lastRow = existingRows[existingRows.length - 1];
      const lastMesh = lastRow.querySelector('input[data-col="mesh"]');
      if (lastMesh && lastMesh.value.trim().replace(",", ".") === "0") {
        tbody.insertBefore(newRow, lastRow);
        updateSieveStageLabels();
        invalidateCurrentSieveCalc();
        saveCurrentSieveBatchFromDom();
        return;
      }
    }
    tbody.appendChild(newRow);
    updateSieveStageLabels();
    invalidateCurrentSieveCalc();
    saveCurrentSieveBatchFromDom();
  }

  // ===== READ THE INPUT TABLE =====
  // OUTPUT: list [mesh size, empty, full] as text; Python checks it and calculates with it later.
  // Reads the sieve input table and returns a list of [mesh, empty weight, full weight] texts.
  function collectSieveRows() {
    const tbody = $("sieve-tbody");
    const rows = [];
    tbody.querySelectorAll("tr").forEach(function (tr) {
      const mesh = tr.querySelector('input[data-col="mesh"]').value.trim();
      const emptyWeight = tr.querySelector('input[data-col="empty"]').value.trim();
      const fullWeight = tr.querySelector('input[data-col="full"]').value.trim();
      rows.push([mesh, emptyWeight, fullWeight]);
    });
    return rows;
  }

  // Stores all input fields in the current batch (DOM = the visible elements of the page).
  // Copies the current DOM fields into the selected Sieve batch object.
  function saveCurrentSieveBatchFromDom() {
    const batch = currentSieveBatch();
    if (!batch) {
      return;
    }
    const nameField = $("sieve-batch-name");
    if (nameField) {
      batch.name = nameField.value;
    }
    batch.rows = collectSieveRows();
    batch.xMax = $("sieve-xmax") ? $("sieve-xmax").value.trim() : "2000";
    batch.interp = $("sieve-interp") ? $("sieve-interp").value : "linear";
    batch.initialMass = $("sieve-initial") ? $("sieve-initial").value.trim() : "";
    const formulation = {};
    FORMULATION_FIELDS.forEach(function (fieldDef) {
      const field = $(fieldDef[0]);
      formulation[fieldDef[1]] = field ? field.value.trim() : "";
    });
    batch.formulation = formulation;
    batch.limits = collectLimitInputs("sieve", LIMIT_DEFS_SIEVE);
  }

  function clearSieveResultsDisplay() {
    if (interactiveGraphs()) {
      window.G5Graphs.unmountWithin($("results-sieve"));
    }
    sieveGraphData = null;
    sieveStaticCharts = [];
    $("results-sieve").classList.add("hidden");
    $("sieve-extras").classList.add("hidden");
  }

  // The opposite: writes a stored batch back into the fields, e.g. when you switch the batch.
  // Writes a saved Sieve batch object back into the DOM fields (and restores cached results if available).
  function applySieveBatchToDom(batch) {
    if (!batch) {
      return;
    }
    clearError("sieve");
    if ($("sieve-batch-name")) {
      $("sieve-batch-name").value = batch.name || "";
    }
    if ($("sieve-xmax")) {
      $("sieve-xmax").value = batch.xMax || "2000";
    }
    if ($("sieve-xmax-note")) {
      $("sieve-xmax-note").classList.add("hidden");
    }
    if ($("sieve-interp")) {
      $("sieve-interp").value = batch.interp || "linear";
    }
    setSieveTableRows(batch.rows || []);
    if ($("sieve-initial")) {
      $("sieve-initial").value = batch.initialMass || "";
    }
    const formulation = batch.formulation || {};
    FORMULATION_FIELDS.forEach(function (fieldDef) {
      const field = $(fieldDef[0]);
      if (field) {
        field.value = formulation[fieldDef[1]] || "";
      }
    });
    const limits = batch.limits || {};
    LIMIT_DEFS_SIEVE.forEach(function (limitDef) {
      const lim = limits[limitDef[0]] || {};
      const minField = $("sieve-lim-" + limitDef[0] + "-min");
      const maxField = $("sieve-lim-" + limitDef[0] + "-max");
      if (minField) {
        minField.value = lim.min || "";
      }
      if (maxField) {
        maxField.value = lim.max || "";
      }
    });

    if (batch.lastSieve) {
      displaySieveCalculationResult(batch.lastSieve);
      if (batch.lastReport) {
        renderSieveExtras(batch.lastReport);
      } else {
        showReportOutdatedNote();
      }
    } else {
      clearSieveResultsDisplay();
    }
    setExampleDropdownSelection("sieve", batch.sampleKey || "");
  }

  // Draws the bar "Batches" with one button per batch.
  // Renders the unified Batches strip at the top of the Sieve Analysis tab.
  function renderSieveBatchChips() {
    const slot = $("sieve-batches");
    if (!slot) {
      return;
    }
    const currentDomRows = $("sieve-tbody") && $("sieve-tbody").children.length ? collectSieveRows() : null;
    const chipsHtml = sieveState.batches.map(function (batch, batchIndex) {
      const isSelected = batchIndex === sieveState.selectedIndex;
      const label = sieveBatchDisplayName(batch, batchIndex);
      let meta = "";
      if (batch.lastSieve && batch.lastSieve.answers && batch.lastSieve.answers.d50) {
        meta = "D50 = " + batch.lastSieve.answers.d50 + " µm";
      } else {
        const rowsToCheck = isSelected && currentDomRows ? { rows: currentDomRows } : batch;
        meta = sieveBatchHasWeights(rowsToCheck) ? "ready" : "empty";
      }
      return '<div class="fl-chip' + (isSelected ? " active" : "") + '">' +
        '<button type="button" class="fl-chip-select" data-sieve-batch="' + batchIndex +
        '" aria-pressed="' + (isSelected ? "true" : "false") + '">' + escapeHtml(label) +
        ' <span class="fl-n">' + escapeHtml(meta) + "</span></button>" +
        '<button type="button" class="fl-chip-rm" data-rm-sieve-batch="' + batchIndex +
        '" title="Remove batch" aria-label="Remove ' + escapeHtml(label) + '">&times;</button></div>';
    }).join("");
    const clearAllHtml = sieveState.batches.length > 1
      ? '<button type="button" class="btn btn-secondary fl-chip-new" id="sieve-btn-clear-all">Clear all</button>'
      : "";
    slot.innerHTML = chipsHtml +
      '<button type="button" class="btn btn-secondary fl-chip-new" id="sieve-btn-new">+ New batch</button>' +
      clearAllHtml;
  }

  // Escapes one CSV field according to RFC 4180.
  function csvEscapeField(val) {
    const str = String(val == null ? "" : val).trim();
    if (/[",\r\n]/.test(str)) {
      return '"' + str.replace(/"/g, '""') + '"';
    }
    return str;
  }

  // Normalizes a decimal string so standard comma-separated CSV rows never split a decimal comma.
  function normalizeDecimalCell(val) {
    return String(val == null ? "" : val).trim().replace(",", ".");
  }

  // Turns a batch into CSV text so that tab 2 can treat it like an uploaded file.
  // Flow columns of the original file (e.g. v0_ml) are passed on as well.
  // Serializes a saved Sieve Analysis batch to standard CSV text so Sieve Comparison can compare it directly.
  function sieveBatchToCsvFile(batch, batchIndex) {
    const label = sieveBatchDisplayName(batch, batchIndex);
    const safeFileName = /\.csv$/i.test(label) ? label : (label + ".csv");
    const form = batch.formulation || {};
    const header = [
      "mesh_um", "empty_g", "full_g",
      "initial_mass_g", "formulation", "batch_id", "binder", "ls_ratio", "notes"
    ];
    const flowColumns = batch.flowColumns || {};
    const flowNames = Object.keys(flowColumns);
    const lines = [header.concat(flowNames).join(",")];
    (batch.rows || []).forEach(function (row, rowIndex) {
      const baseCols = [
        csvEscapeField(normalizeDecimalCell(row[0])),
        csvEscapeField(normalizeDecimalCell(row[1])),
        csvEscapeField(normalizeDecimalCell(row[2]))
      ];
      if (rowIndex === 0) {
        baseCols.push(
          csvEscapeField(normalizeDecimalCell(batch.initialMass)),
          csvEscapeField(form["Formulation"] || ""),
          csvEscapeField(form["Batch ID"] || ""),
          csvEscapeField(form["Binder / excipients"] || ""),
          csvEscapeField(form["L/S ratio"] || ""),
          csvEscapeField(form["Notes"] || "")
        );
      } else {
        baseCols.push("", "", "", "", "", "");
      }
      flowNames.forEach(function (name) {
        baseCols.push(rowIndex === 0 ? csvEscapeField(normalizeDecimalCell(flowColumns[name])) : "");
      });
      lines.push(baseCols.join(","));
    });
    return {
      name: safeFileName,
      text: lines.join("\n") + "\n",
      sieveUid: batch.uid
    };
  }

  // Raises x_max automatically when the file contains a coarser sieve, and says so.
  // The upper size limit must be larger than the coarsest sieve. If an uploaded
  // file has larger sieves than the current limit allows, raise it and say so.
  function fitUpperSizeLimit(coarsestSieve, suggestedLimit) {
    const field = $("sieve-xmax");
    const note = $("sieve-xmax-note");
    const current = Number(field.value.trim().replace(",", "."));
    if (current > Number(coarsestSieve)) {
      note.classList.add("hidden");
      return;
    }
    field.value = suggestedLimit;
    note.textContent = "Raised to " + suggestedLimit + " µm, because the uploaded file contains a " +
      coarsestSieve + " µm sieve.";
    note.classList.remove("hidden");
  }

  // Writes a value into an input field (clears the field when value is empty).
  function setFieldValue(id, value) {
    const field = $(id);
    if (field) {
      field.value = (value != null && String(value).trim() !== "") ? String(value).trim() : "";
    }
  }

  // Fills the "Report Options" fields from the formulation details found in a CSV file.
  function fillFormulationFields(formulation) {
    const f = formulation || {};
    setFieldValue("sieve-f-name", f.formulation || f.Formulation);
    setFieldValue("sieve-f-batch", f.batch || f.batch_id || f["Batch ID"]);
    setFieldValue("sieve-f-binder", f.binder || f["Binder / excipients"]);
    setFieldValue("sieve-f-ls", f.ls_ratio || f["L/S ratio"]);
    setFieldValue("sieve-f-notes", f.notes || f.Notes);
  }

  // Selects or creates a batch slot for a loaded sample or uploaded CSV.
  function activateOrCreateSieveBatch(batchName, sampleKey) {
    saveCurrentSieveBatchFromDom();
    if (sampleKey) {
      const existingIdx = sieveState.batches.findIndex(function (b) {
        return b.sampleKey === sampleKey;
      });
      if (existingIdx >= 0) {
        sieveState.selectedIndex = existingIdx;
        return sieveState.batches[existingIdx];
      }
    }
    if (sieveState.batches.length === 1 && isSieveBatchUntouched(sieveState.batches[0])) {
      const first = sieveState.batches[0];
      first.name = batchName;
      first.sampleKey = sampleKey || "";
      first.flowColumns = {};
      first.lastSieve = null;
      first.lastReport = null;
      sieveState.selectedIndex = 0;
      return first;
    }
    const created = blankSieveBatch(batchName);
    created.sampleKey = sampleKey || "";
    sieveState.batches.push(created);
    sieveState.selectedIndex = sieveState.batches.length - 1;
    return created;
  }

  // IN THE APP: "Load example" menu. Gets the data through /api/sample.
  // Loads one of the built-in example data sets into the Sieve Analysis Batches bar and input table.
  async function loadSieveSample(sampleKey) {
    clearError("sieve");
    try {
      const sampleMeta = SIEVE_SAMPLES[sampleKey] || { label: sampleKey };
      const data = await postJson("/api/sample", { sample: sampleKey });
      if (!Array.isArray(data.rows) || data.rows.length === 0) {
        throw new Error("Example returned no sieve rows.");
      }
      const parsed = await postJson("/api/read_sieve_csv", { text: data.csv_text });
      const batch = activateOrCreateSieveBatch(sampleMeta.label, sampleKey);
      batch.flowColumns = parsed.flow_columns || {};
      invalidateCurrentSieveCalc();

      if ($("sieve-batch-name")) {
        $("sieve-batch-name").value = batch.name;
      }
      setSieveTableRows(parsed.rows);
      fitUpperSizeLimit(parsed.rows[0][0], parsed.x_max_um);
      setFieldValue("sieve-initial", parsed.initial_mass);
      fillFormulationFields(parsed.formulation || {});
      if (parsed.initial_mass && $("sieve-report-details")) {
        $("sieve-report-details").open = true;
      }
      clearSieveResultsDisplay();
      saveCurrentSieveBatchFromDom();
      renderSieveBatchChips();
      setExampleDropdownSelection("sieve", batch.sampleKey || "");
    } catch (err) {
      showError("sieve", err.message || "Could not load example data.");
    }
  }

  // Puts the content of an uploaded sieve CSV file (already read by the server) into the page and calculates.
  async function applySieveCsvData(data, fileName) {
    const cleanName = String(fileName || "").replace(/\.csv$/i, "").trim() ||
      ((data.formulation && (data.formulation.formulation || data.formulation.batch_id)) || "Uploaded batch");
    const batch = activateOrCreateSieveBatch(cleanName, "");
    batch.flowColumns = data.flow_columns || {};
    invalidateCurrentSieveCalc();
    if ($("sieve-batch-name")) {
      $("sieve-batch-name").value = batch.name;
    }
    setSieveTableRows(data.rows);
    fitUpperSizeLimit(data.rows[0][0], data.x_max_um);
    setFieldValue("sieve-initial", data.initial_mass);
    fillFormulationFields(data.formulation || {});
    if (data.initial_mass && $("sieve-report-details")) {
      $("sieve-report-details").open = true;
    }
    saveCurrentSieveBatchFromDom();
    renderSieveBatchChips();
    setExampleDropdownSelection("sieve", "");

    // Auto-calculate immediately after valid CSV upload
    await calculateSieve();
  }

  // IN THE APP: CSV upload. Reads the file and lets Python check it.
  // Runs when the user picks a sieve CSV file: reads it and lets the server check and split it.
  function handleSieveCsvUpload(event) {
    const file = event.target.files && event.target.files[0];
    event.target.value = "";
    if (!file) {
      return;
    }
    clearError("sieve");

    const reader = new FileReader();
    reader.onload = async function (loadEvent) {
      try {
        const text = String(loadEvent.target.result || "");
        const data = await postJson("/api/read_sieve_csv", { text: text });
        await applySieveCsvData(data, file.name);
      } catch (err) {
        showError("sieve", err.message || "Could not parse sieve CSV file.");
      }
    };
    reader.onerror = function () {
      showError("sieve", "Failed to read the selected CSV file.");
    };
    reader.readAsText(file);
  }

  // Describes the two graphs (Q3 and q3) for the graph code in web/graphs/.
  // Describes the two interactive sieve graphs (Q3 and q3 density) for the graph code in graphs/.
  function sieveGraphSpecs() {
    if (!sieveGraphData) {
      return [];
    }
    const datasets = sieveGraphData.datasets;
    return [
      {
        id: "sieve.q3",
        kind: "q3",
        datasets: datasets,
        sync: "sieve",
        freshStyle: true,
        file: "cumulative_Q3_customized",
        staticPng: sieveStaticCharts[0]
          ? { b64: sieveStaticCharts[0], filename: "cumulative_Q3_static.png" }
          : null
      },
      {
        id: "sieve.q3d",
        kind: "q3d",
        datasets: datasets,
        sync: "sieve",
        freshStyle: true,
        file: "density_q3_customized",
        staticPng: sieveStaticCharts[1]
          ? { b64: sieveStaticCharts[1], filename: "density_q3_static.png" }
          : null
      }
    ];
  }

  // Shows interactive graphs or, without Plotly, the pictures from plots.py.
  // Shows the two sieve graphs: interactive if possible, otherwise the PNG images made by Python (matplotlib).
  function renderSieveCharts(data) {
    const charts = Array.isArray(data.charts) ? data.charts : [];
    sieveStaticCharts = charts;
    if (charts.length >= 2) {
      $("sieve-chart-q3").src = "data:image/png;base64," + charts[0];
      $("sieve-chart-density").src = "data:image/png;base64," + charts[1];
    }
    const useInteractive = interactiveGraphs() && data.graph &&
      Array.isArray(data.graph.datasets) && data.graph.datasets.length > 0;
    $("sieve-charts").classList.toggle("g5-interactive", !!useInteractive);
    ["q3", "density"].forEach(function (chartName) {
      $("sieve-chart-" + chartName).classList.toggle("hidden", !!useInteractive);
      $("sieve-graph-" + chartName).classList.toggle("hidden", !useInteractive);
    });
    if (!useInteractive) {
      sieveGraphData = null;
      return;
    }
    sieveGraphData = data.graph;
    // The results block must be visible before Plotly measures the container width.
    $("results-sieve").classList.remove("hidden");
    const specs = sieveGraphSpecs();
    window.G5Graphs.mount($("sieve-graph-q3"), specs[0]);
    window.G5Graphs.mount($("sieve-graph-density"), specs[1]);
  }

  // Returns the value, or "N/A" if the server sent no value.
  function valueOrDash(value) {
    return value != null ? value : "N/A";
  }

  // Writes D10, D50, D90, span and mass into the result boxes.
  // Writes the main results (D10, D50, D90, span, relative span, mass) into the result boxes.
  function showSieveAnswers(answers) {
    $("sieve-ans-d10").textContent = valueOrDash(answers.d10);
    $("sieve-ans-d50").textContent = valueOrDash(answers.d50);
    $("sieve-ans-d90").textContent = valueOrDash(answers.d90);
    $("sieve-ans-span").textContent = valueOrDash(answers.span);
    $("sieve-ans-relspan").textContent = valueOrDash(answers.relative_span);
    $("sieve-ans-mass").textContent = valueOrDash(answers.mass);
  }

  // Shows the note about the interpolation, or hides the note box if there is none.
  function showInterpolationNote(noteText) {
    const noteEl = $("sieve-interp-note");
    if (noteText) {
      noteEl.textContent = noteText;
      noteEl.classList.remove("hidden");
    } else {
      noteEl.textContent = "";
      noteEl.classList.add("hidden");
    }
  }

  // Shows a complete answer of /api/sieve: boxes, note, graphs, table.
  // Displays a /api/sieve answer (KPIs, interpolation note, graphs, summary table).
  function displaySieveCalculationResult(data) {
    showSieveAnswers(data.answers || {});
    showInterpolationNote(data.interpolation_note);
    renderSieveCharts(data);

    $("sieve-summary-title").textContent = data.table_title || "Sieve analysis summary table";
    renderDataTable(
      "sieve-summary-head",
      "sieve-summary-body",
      data.table_header || [],
      data.table_rows || [],
      false
    );
    $("results-sieve").classList.remove("hidden");
  }

  // ===== BUTTON "CALCULATE SIEVE ANALYSIS" =====
  // FLOW: remember batch and inputs -> /api/sieve -> show result -> load report (loadSieveReport).
  // Errors from Python end up in the catch part: old results are hidden, the red box appears.
  // Sends the sieve table to the server and shows results, graphs, summary table and report extras.
  async function calculateSieve() {
    clearError("sieve");
    saveCurrentSieveBatchFromDom();
    // The user may switch to another batch before the answer arrives, so the batch is remembered here.
    const batch = currentSieveBatch();
    const revision = batch.revision;
    const inputs = { rows: batch.rows, x_max_um: batch.xMax, interp_mode: batch.interp };
    const calcButton = $("btn-calc-sieve");
    const loadingEl = $("sieve-loading");
    calcButton.disabled = true;
    const loadingTimer = setTimeout(function () {
      if (loadingEl) {
        loadingEl.classList.remove("hidden");
      }
    }, 300);
    try {
      const reportInputs = sieveReportInputs(batch, inputs);
      const data = await postJson("/api/sieve", inputs);
      if (data.graph && Array.isArray(data.graph.datasets) && data.graph.datasets[0]) {
        data.graph.datasets[0].name = sieveBatchDisplayName(batch, sieveState.batches.indexOf(batch));
      }

      if (batch.revision === revision) {
        batch.lastSieve = data;
      }
      if (batch === currentSieveBatch()) {
        displaySieveCalculationResult(data);
      }
      await loadSieveReport(batch, revision, reportInputs);
      renderSieveBatchChips();
    } catch (err) {
      const message = err.message || "Sieve calculation failed.";
      if (batch.revision === revision) {
        batch.lastSieve = null;
        batch.lastReport = null;
      }
      if (batch === currentSieveBatch()) {
        // Old results must not stay next to the error message: they do not belong to these inputs
        clearSieveResultsDisplay();
        showError("sieve", message);
      } else {
        showError("sieve", sieveBatchDisplayName(batch, sieveState.batches.indexOf(batch)) + ": " + message);
      }
      renderSieveBatchChips();
    } finally {
      clearTimeout(loadingTimer);
      if (loadingEl) {
        loadingEl.classList.add("hidden");
      }
      calcButton.disabled = false;
    }
  }

  // OUTPUT: data package for /api/sieve_report, taken from the stored batch and not from the page.
  // Collects the inputs of the report from a saved batch: the sieve inputs plus the report options.
  function sieveReportInputs(batch, sieveInputs) {
    const formulation = Object.assign({}, batch.formulation);
    if (!formulation["Formulation"]) {
      formulation["Formulation"] = sieveBatchDisplayName(batch, sieveState.batches.indexOf(batch));
    }
    return Object.assign({}, sieveInputs, {
      initial_mass: batch.initialMass,
      limits: batch.limits,
      formulation: formulation
    });
  }

  // Gets powder balance, limit check, metadata and ZIP through /api/sieve_report.
  // "revision" is a change counter: an answer for old inputs is recognised and dropped.
  // Asks the server for the report extras (powder balance, limit check, metadata, ZIP) and shows them.
  // The answer is dropped when the inputs of the batch were changed in the meantime (other revision).
  async function loadSieveReport(batch, revision, inputs) {
    const extras = $("sieve-extras");
    try {
      const data = await postJson("/api/sieve_report", inputs);
      if (batch.revision !== revision) {
        return;
      }
      batch.lastReport = data;
      if (batch === currentSieveBatch()) {
        renderSieveExtras(data);
      }
    } catch (err) {
      if (batch !== currentSieveBatch() || batch.revision !== revision) {
        return;
      }
      extras.innerHTML = '<div class="alert alert-error">' +
        escapeHtml(err.message || "Report could not be created.") + "</div>";
      extras.classList.remove("hidden");
    }
  }

  // Builds the HTML of the bar with the ZIP download buttons.
  function sieveDownloadBarHtml() {
    let customZipButton = "";
    if (interactiveGraphs() && sieveGraphData) {
      customZipButton =
        '<button type="button" class="btn btn-secondary" id="btn-sieve-zip-custom" ' +
        'title="Adds the customized interactive graphs (PNG + SVG) to the report ZIP">' +
        "ZIP incl. customized graphs</button>";
    }
    return (
      '<div class="download-bar">' +
      '<div class="download-bar-controls"><span class="field-hint">Report archive includes both plots as PNG with metadata footers, plus metadata.txt.</span></div>' +
      '<div class="download-bar-actions">' +
      customZipButton +
      '<button type="button" class="btn btn-download" id="btn-sieve-zip">' +
      "Download plots + metadata (ZIP)</button>" +
      "</div></div>"
    );
  }

  // Builds the badge of the powder-loss check; the server decides which of the three cases applies.
  function lossCheckBadgeHtml(balance) {
    if (balance.exceeds_loss_limit) {
      return '<span class="badge badge-poor">Exceeds 5 % loss limit</span>';
    }
    if (balance.retained_exceeds_initial) {
      return '<span class="badge badge-warn">Check weights (retained &gt; initial)</span>';
    }
    return '<span class="badge badge-good">Within 5 % limit</span>';
  }

  // Builds the bar "retained / lost" and the small table for it.
  // Builds the bar and the table that show how much powder was retained and how much was lost.
  function powderBalanceDetailsHtml(balance) {
    const recovery = Math.max(0, Math.min(100, balance.recovery_pct));
    const lostPct = 100 - recovery;
    let lostBar = "";
    if (lostPct > 0) {
      lostBar = '<span class="bal-lost" style="width:' + lostPct + '%">Lost ' + lostPct.toFixed(1) + " %</span>";
    }
    let html =
      '<div class="bal-bar">' +
      '<span class="bal-ok" style="width:' + recovery + '%">Retained ' + balance.recovery_pct.toFixed(1) +
      " %</span>" +
      lostBar +
      "</div>" +
      '<div class="table-scroll"><table class="data-table"><thead><tr>' +
      "<th>Initial mass / g</th><th>Retained / g</th><th>Lost / g</th><th>Recovery / %</th>" +
      "<th>Ph. Eur. 2.9.38 loss check (&le; 5 %)</th>" +
      "</tr></thead><tbody><tr>" +
      "<td>" + balance.initial.toFixed(2) + "</td>" +
      "<td>" + balance.retained.toFixed(2) + "</td>" +
      "<td>" + balance.lost.toFixed(2) + "</td>" +
      "<td>" + balance.recovery_pct.toFixed(1) + "</td>" +
      "<td>" + lossCheckBadgeHtml(balance) +
      "</td></tr></tbody></table></div>";
    if (balance.retained_exceeds_initial) {
      html += '<p class="field-hint">Retained mass exceeds the initial mass &mdash; please check the weights.</p>';
    } else if (balance.exceeds_loss_limit) {
      html += '<p class="field-hint">Warning: Powder loss (' + balance.loss_pct.toFixed(1) +
        " %) exceeds the 5 % analytical sieving limit specified in Ph. Eur. 2.9.38.</p>";
    }
    return html;
  }

  // Builds the card "Powder retained vs. lost" (needs the initial sample mass for the full picture).
  function powderBalanceCardHtml(balance) {
    let html = '<div class="card"><h3>Powder retained vs. lost</h3>';
    if (balance.initial != null) {
      html += powderBalanceDetailsHtml(balance);
    } else {
      html += '<p class="card-desc">Retained powder: <strong>' + Number(balance.retained || 0).toFixed(2) +
        " g</strong>. Open &ldquo;Report options&rdquo; above Calculate, enter the initial sample mass, and calculate " +
        "to evaluate Ph. Eur. 2.9.38 (&le; 5 %) sieving mass loss.</p>";
    }
    html += "</div>";
    return html;
  }

  // Builds the card "Limit check"; without limits it is left out.
  // Builds the card "Limit check" with an empty table (filled afterwards); empty text if no limits were set.
  function limitCheckCardHtml(data) {
    if (!(data.limit_rows && data.limit_rows.length)) {
      return "";
    }
    let badgeClass = "badge-neutral";
    if (data.overall === "Within limits") {
      badgeClass = "badge-good";
    } else if (data.overall === "Outside limits") {
      badgeClass = "badge-poor";
    }
    return (
      '<div class="card"><h3>Limit check <span class="badge ' + badgeClass + '">' + escapeHtml(data.overall) +
      "</span></h3>" +
      '<div class="table-scroll"><table class="data-table"><thead id="sieve-lim-head"></thead>' +
      '<tbody id="sieve-lim-body"></tbody></table></div></div>'
    );
  }

  // Shows all extra cards and connects the ZIP buttons.
  // Shows the report extras below the sieve results and connects the ZIP download buttons.
  function renderSieveExtras(data) {
    const html =
      sieveDownloadBarHtml() +
      powderBalanceCardHtml(data.balance || {}) +
      limitCheckCardHtml(data) +
      '<div class="card"><h3>Plot metadata</h3><pre class="meta-pre">' +
      escapeHtml((data.meta_lines || []).join("\n")) + "</pre></div>";

    const extras = $("sieve-extras");
    extras.innerHTML = html;
    extras.classList.remove("hidden");

    if (data.limit_rows && data.limit_rows.length) {
      renderLimitStatusTable($("sieve-lim-head"), $("sieve-lim-body"), data.limit_header || [], data.limit_rows);
    }
    const zipBtn = $("btn-sieve-zip");
    if (zipBtn) {
      zipBtn.addEventListener("click", function () {
        downloadFile(base64ToBytes(data.zip), data.zip_name, "application/zip");
      });
    }
    const zipCustomBtn = $("btn-sieve-zip-custom");
    if (zipCustomBtn) {
      zipCustomBtn.addEventListener("click", function () {
        downloadZipWithCustomGraphs(data.zip, data.zip_name, sieveGraphSpecs(), zipCustomBtn);
      });
    }
  }

  // Reacts to clicks in the bar of batches: select, delete, new, clear all.
  // Handles clicks in the Sieve Analysis Batches bar (select batch, remove batch, + New batch, Clear all).
  function handleSieveBatchesClick(event) {
    const button = event.target.closest("button");
    if (!button) {
      return;
    }
    if (button.hasAttribute("data-rm-sieve-batch")) {
      saveCurrentSieveBatchFromDom();
      const rmIdx = Number(button.getAttribute("data-rm-sieve-batch"));
      if (sieveState.batches.length <= 1) {
        sieveState.batches = [blankSieveBatch("Batch 1")];
        sieveState.selectedIndex = 0;
      } else {
        sieveState.batches.splice(rmIdx, 1);
        if (rmIdx < sieveState.selectedIndex) {
          sieveState.selectedIndex -= 1;
        } else if (sieveState.selectedIndex >= sieveState.batches.length) {
          sieveState.selectedIndex = sieveState.batches.length - 1;
        }
      }
      applySieveBatchToDom(currentSieveBatch());
      renderSieveBatchChips();
      return;
    }
    if (button.id === "sieve-btn-clear-all") {
      sieveState.batches = [blankSieveBatch("Batch 1")];
      sieveState.selectedIndex = 0;
      applySieveBatchToDom(currentSieveBatch());
      renderSieveBatchChips();
      return;
    }
    if (button.id === "sieve-btn-new") {
      saveCurrentSieveBatchFromDom();
      sieveState.batches.push(blankSieveBatch(nextBatchName(sieveState.batches)));
      sieveState.selectedIndex = sieveState.batches.length - 1;
      applySieveBatchToDom(currentSieveBatch());
      renderSieveBatchChips();
      return;
    }
    if (button.hasAttribute("data-sieve-batch")) {
      const targetIdx = Number(button.getAttribute("data-sieve-batch"));
      if (targetIdx === sieveState.selectedIndex) {
        return;
      }
      saveCurrentSieveBatchFromDom();
      sieveState.selectedIndex = targetIdx;
      applySieveBatchToDom(currentSieveBatch());
      renderSieveBatchChips();
    }
  }

  // Inserts the "Acceptance limits" fields into the Report Options of the sieve tab.
  function initSieveReportOptions() {
    const slot = $("sieve-limits-slot");
    if (slot) {
      slot.innerHTML = buildLimitsHtml("sieve", LIMIT_DEFS_SIEVE);
    }
  }

  // ===== CONNECT THE BUTTONS OF TAB 1 =====
  // addEventListener = "When this button is clicked, run this function".
  // Connects the buttons, batch strip, and input fields of the Sieve Analysis tab.
  function initSieveTab() {
    initSieveReportOptions();
    sieveState.batches = [blankSieveBatch("Batch 1")];
    sieveState.selectedIndex = 0;
    applySieveBatchToDom(currentSieveBatch());
    renderSieveBatchChips();

    $("sieve-batches").addEventListener("click", handleSieveBatchesClick);
    $("sieve-batch-name").addEventListener("input", function (event) {
      const batch = currentSieveBatch();
      if (batch) {
        batch.name = event.target.value;
        batch.sampleKey = "";
      }
      setExampleDropdownSelection("sieve", "");
      invalidateCurrentSieveReport();
      renderSieveBatchChips();
    });
    $("sieve-xmax").addEventListener("input", invalidateCurrentSieveCalc);
    $("sieve-interp").addEventListener("change", invalidateCurrentSieveCalc);
    // Initial mass, formulation and acceptance limits all lie inside the box "Report options"
    $("sieve-report-details").addEventListener("input", invalidateCurrentSieveReport);

    $("sieve-csv-input").addEventListener("change", handleSieveCsvUpload);
    $("btn-sieve-template").addEventListener("click", function () {
      downloadCsvTemplate("sieve", "sieve");
    });
    initExampleDropdown("sieve", function (sampleKey) {
      loadSieveSample(sampleKey);
    });
    $("btn-add-sieve-row").addEventListener("click", addSieveRow);
    $("btn-calc-sieve").addEventListener("click", calculateSieve);
  }

  // ===== TAB 2: SIEVE COMPARISON =====
  /* =======================================================================
   * 3. SIEVE COMPARISON TAB
   * Several sieve CSV files (batches) are compared in combined and individual
   * graphs; one batch can be chosen as the reference for the others.
   * ===================================================================== */

  // Acceptance limits of this tab: the sieve limits plus three flowability limits.
  const LIMIT_DEFS_COMPARE = LIMIT_DEFS_SIEVE.concat([
    ["carr", "Carr index / %"],
    ["hausner", "Hausner ratio / –"],
    ["aor", "Angle of repose / °"]
  ]);
  // At most 10 batches at once; the same limit is in sieve.py (MAX_BATCH_FILES).
  const MAX_COMPARE_FILES = 10;   // same limit as MAX_BATCH_FILES on the server
  let compareFiles = [];          // uploaded files: { name, text }
  let compareGraph = null;        // data for the interactive graphs (from /api/compare)
  // Charts of the last comparison; the keys are also used in the data-grp attributes of the page.
  const compareCharts = { combined: [], individual: [], detail: [] };
  let compareZip = null;          // { b64, name } of the ZIP with all plots
  let compareHistMode = "grouped";
  let referenceKey = "";          // key of the selected reference batch ("" = none)
  let reference = null;           // { key, results } from /api/graph_reference

  // Shows a status text (for example "comparing ...") or hides it if the text is empty.
  function setCompareStatus(message) {
    const statusEl = $("status-compare");
    if (!statusEl) {
      return;
    }
    statusEl.textContent = message;
    statusEl.classList.toggle("hidden", !message);
  }

  // Palette used for batch chips in Sieve Comparison (matches COMPARE_COLORS in plots.py / graphs/core.js).
  const COMPARE_CHIP_COLORS = [
    "#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4",
    "#008300", "#6250d6", "#e34948", "#52514e", "#8c8b85"
  ];

  // Draws the list of loaded batches.
  // Shows the loaded comparison batches in the unified Batches strip, each with a × remove button.
  function renderCompareFileList() {
    const slot = $("cmp-batches");
    if (!slot) {
      return;
    }
    const chipsHtml = compareFiles.length === 0
      ? '<span class="fl-batches-empty">No batches added yet</span>'
      : compareFiles.map(function (file, fileIndex) {
        const displayLabel = String(file.name || "").replace(/\.csv$/i, "");
        const detailColor = compareCharts.detail[fileIndex] && compareCharts.detail[fileIndex].color;
        const swatchColor = detailColor || COMPARE_CHIP_COLORS[fileIndex % COMPARE_CHIP_COLORS.length];
        return '<div class="fl-chip active">' +
          '<span class="fl-chip-label"><span class="fl-chip-dot" style="background:' + escapeHtml(swatchColor) +
          '"></span>' + escapeHtml(displayLabel) + "</span>" +
          '<button type="button" class="fl-chip-rm" data-rm="' + fileIndex +
          '" title="Remove batch" aria-label="Remove ' + escapeHtml(displayLabel) + '">&times;</button></div>';
      }).join("");
    const clearHtml = compareFiles.length > 0
      ? '<button type="button" class="btn btn-secondary fl-chip-new" id="btn-cmp-clear">Clear all</button>'
      : "";
    slot.innerHTML = chipsHtml +
      '<button type="button" class="btn btn-secondary fl-chip-new" id="btn-cmp-from-sieve">' +
      "+ Add from Sieve analysis</button>" +
      clearHtml;
  }

  // Reads all selected CSV files as text; the result is a list of { name, text }.
  function readUploadedCsvFiles(fileList) {
    return Promise.all(Array.prototype.slice.call(fileList).map(function (file) {
      return new Promise(function (resolve, reject) {
        const reader = new FileReader();
        reader.onload = function (loadEvent) {
          resolve({ name: file.name, text: String(loadEvent.target.result || "") });
        };
        reader.onerror = function () {
          reject(new Error("Could not read " + file.name));
        };
        reader.readAsText(file);
      });
    }));
  }

  // Returns the graph datasets that belong to the given batch keys (in the same order).
  function compareDatasetsFor(keys) {
    if (!compareGraph) {
      return [];
    }
    return keys.map(function (key) {
      return compareGraph.datasets.filter(function (dataset) {
        return dataset.key === key;
      })[0];
    }).filter(Boolean);
  }

  // Describes the interactive graph "Quantile comparison D10 / D50 / D90" for the graph code in graphs/.
  function quantileGraphSpec() {
    return {
      id: "cmp.quantcmp",
      kind: "quantcmp",
      datasets: compareGraph.datasets,
      sync: "cmp",
      file: "compare_quantiles_customized",
      extra: reference ? { reference: reference } : null,
      stateKey: reference ? "ref:" + reference.key : ""
    };
  }

  // Describes the interactive graph "Difference to reference batch"; null if no reference is chosen.
  function differenceGraphSpec() {
    if (!reference) {
      return null;
    }
    return {
      id: "cmp.q3diff",
      kind: "q3diff",
      datasets: compareGraph.datasets,
      sync: "cmp",
      file: "compare_difference_to_reference_customized",
      extra: { reference: reference },
      stateKey: "ref:" + reference.key
    };
  }

  // Describes one comparison graph for web/graphs/. OUTPUT: null if it does not exist.
  // Describes one interactive comparison graph for the graph code in graphs/; null if that graph cannot be drawn.
  function compareGraphSpec(groupKey, chartIndex) {
    if (!compareGraph) {
      return null;
    }
    if (groupKey === "extra" && chartIndex === "quantcmp") {
      return quantileGraphSpec();
    }
    if (groupKey === "extra" && chartIndex === "q3diff") {
      return differenceGraphSpec();
    }
    const chart = (compareCharts[groupKey] || [])[Number(chartIndex)];
    if (!chart || !chart.graph) {
      return null;
    }
    const graph = chart.graph;
    return {
      id: graph.id,
      kind: graph.kind,
      datasets: compareDatasetsFor(graph.keys),
      sync: graph.sync,
      extra: graph.kind === "flow" ? { flow: compareGraph.flow, flow_specs: compareGraph.flow_specs } : null,
      staticPng: { b64: chart.png, filename: chart.filename },
      file: String(chart.filename || graph.id).replace(".png", "") + "_customized"
    };
  }

  /* ----- reference batch (Delta D-values, Delta Q3 difference graph) ----- */

  // Formats a number with a fixed count of decimals; "N/A" if it is not a usable number.
  function formatNumber(value, decimals) {
    return typeof value === "number" && isFinite(value) ? value.toFixed(decimals) : "N/A";
  }

  // Formats a difference with its sign in front (+, − or ± for zero); "N/A" if it is not a usable number.
  function formatSigned(value, decimals) {
    if (!(typeof value === "number" && isFinite(value))) {
      return "N/A";
    }
    // A difference that would be displayed as 0 counts as exactly 0.
    const rounded = Math.abs(value) < 0.5 * Math.pow(10, -decimals) ? 0 : value;
    let sign = "±";
    if (rounded > 0) {
      sign = "+";
    } else if (rounded < 0) {
      sign = "−";
    }
    return sign + Math.abs(rounded).toFixed(decimals);
  }

  // Fills the drop-down list for the reference batch; the card is hidden if there are fewer than 2 batches.
  function populateReferenceSelect() {
    const card = $("cmp-ref-card");
    const select = $("cmp-ref");
    if (!card || !select) {
      return;
    }
    const datasets = compareGraph && Array.isArray(compareGraph.datasets) ? compareGraph.datasets : [];
    const referenceStillLoaded = datasets.some(function (dataset) {
      return dataset.key === referenceKey;
    });
    if (!referenceStillLoaded) {
      referenceKey = "";
    }
    select.innerHTML = '<option value="">No reference batch</option>' + datasets.map(function (dataset) {
      return '<option value="' + escapeHtml(dataset.key) + '"' +
        (dataset.key === referenceKey ? " selected" : "") + ">" + escapeHtml(dataset.name) + "</option>";
    }).join("");
    card.classList.toggle("hidden", datasets.length < 2);
  }

  // Builds one table row from the HTML of its cells.
  function tableRowHtml(cells) {
    return "<tr><td>" + cells.join("</td><td>") + "</td></tr>";
  }

  // Builds the table row of one batch in the reference comparison table.
  function referenceRowHtml(result, batchNames) {
    const name = escapeHtml(batchNames[result.key] || result.key);
    if (!result.ok) {
      return "<tr><td>" + name + '</td><td colspan="10">' + escapeHtml(result.error) + "</td></tr>";
    }
    const quantiles = {};
    result.quantiles.forEach(function (quantile) {
      quantiles[quantile.name] = quantile;
    });
    if (result.is_reference) {
      return tableRowHtml([
        "<strong>" + name + "</strong> (reference)",
        formatNumber(quantiles.D10.value, 1),
        "&ndash;",
        formatNumber(quantiles.D50.value, 1),
        "&ndash;",
        "&ndash;",
        formatNumber(quantiles.D90.value, 1),
        "&ndash;",
        "&ndash;",
        "&ndash;",
        "Reference"
      ]);
    }
    const d50Delta = quantiles.D50.delta_um;
    // D50 values closer than 0.5 % of the reference D50 are called "practically equal" (display wording only).
    const tolerance = 0.005 * Math.abs(quantiles.D50.ref_value || 0);
    let interpretation = "finer than reference";
    if (Math.abs(d50Delta) <= tolerance) {
      interpretation = "D50 practically equal";
    } else if (d50Delta > 0) {
      interpretation = "coarser than reference";
    }
    const largestDifference = result.max_abs
      ? formatSigned(result.max_abs.dq3, 1) + " pp at " + formatNumber(result.max_abs.x, 0) + " &micro;m"
      : "N/A";
    return tableRowHtml([
      name,
      formatNumber(quantiles.D10.value, 1),
      formatSigned(quantiles.D10.delta_um, 1),
      formatNumber(quantiles.D50.value, 1),
      "<strong>" + formatSigned(d50Delta, 1) + "</strong>",
      formatSigned(quantiles.D50.delta_rel_pct, 1),
      formatNumber(quantiles.D90.value, 1),
      formatSigned(quantiles.D90.delta_um, 1),
      formatSigned(result.delta_span_um, 1),
      largestDifference,
      interpretation
    ]);
  }

  // Shows the table with the differences of D10/D50/D90 from the reference.
  // Shows the table with the differences of every batch to the reference batch (hidden without a reference).
  function renderReferenceTable() {
    const resultBox = $("cmp-ref-result");
    const errorBox = $("error-cmp-ref");
    if (!resultBox) {
      return;
    }
    if (!reference) {
      resultBox.classList.add("hidden");
      return;
    }
    if (errorBox) {
      errorBox.classList.add("hidden");
    }
    const batchNames = {};
    (compareGraph ? compareGraph.datasets : []).forEach(function (dataset) {
      batchNames[dataset.key] = dataset.name;
    });
    $("cmp-ref-head").innerHTML = "<tr><th>" + [
      "Batch",
      "D10 / &micro;m",
      "&Delta;D10 / &micro;m",
      "D50 / &micro;m",
      "&Delta;D50 / &micro;m",
      "&Delta;D50 / %",
      "D90 / &micro;m",
      "&Delta;D90 / &micro;m",
      "&Delta;Span / &micro;m",
      "Largest |&Delta;Q<sub>3</sub>| (measured range)",
      "Interpretation"
    ].join("</th><th>") + "</th></tr>";
    $("cmp-ref-body").innerHTML = reference.results.map(function (result) {
      return referenceRowHtml(result, batchNames);
    }).join("");
    resultBox.classList.remove("hidden");
  }

  // ===== REFERENCE BATCH: GET THE DIFFERENCES FROM PYTHON =====
  // Sends all curves to /api/graph_reference; the calculation is in graph_data.py.
  // Asks the Python backend for the differences to the selected reference (no rendering)
  async function loadReference() {
    const errorBox = $("error-cmp-ref");
    if (errorBox) {
      errorBox.classList.add("hidden");
    }
    if (!referenceKey || !compareGraph || !Array.isArray(compareGraph.datasets) ||
        compareGraph.datasets.length < 2) {
      reference = null;
      renderReferenceTable();
      return;
    }
    try {
      const data = await postJson("/api/graph_reference", {
        reference: referenceKey,
        items: compareGraph.datasets.map(function (dataset) {
          return { key: dataset.key, x: dataset.grid.x, q3: dataset.grid.q3, mode: dataset.interpolation_mode };
        })
      });
      reference = { key: data.reference, results: data.results };
    } catch (err) {
      reference = null;
      if (errorBox) {
        errorBox.textContent = err.message || "Reference comparison failed.";
        errorBox.classList.remove("hidden");
      }
    }
    renderReferenceTable();
  }

  // Builds the HTML of the card that holds the "Difference to reference batch" graph.
  function diffCardHtml() {
    return '<div class="card chart-card" id="cmp-diff-card">' +
      "<h3>Difference to reference batch &Delta;Q<sub>3</sub>(x)</h3>" +
      '<div class="g5g-slot" data-grp="extra" data-idx="q3diff"></div></div>';
  }

  // Adds / removes the difference graph and updates the quantile graph in place
  // (the other graphs keep their zoom, pins and read-outs).
  function refreshReferenceGraphs() {
    if (!interactiveGraphs() || !compareGraph) {
      return;
    }
    const container = $("cmp-combined");
    let card = $("cmp-diff-card");
    if (reference && !card) {
      const quantileSlot = container.querySelector('.g5g-slot[data-grp="extra"][data-idx="quantcmp"]');
      const anchor = quantileSlot ? quantileSlot.closest(".chart-card") : null;
      const wrapper = document.createElement("div");
      wrapper.innerHTML = diffCardHtml();
      card = wrapper.firstChild;
      if (anchor) {
        anchor.insertAdjacentElement("afterend", card);
      } else {
        container.appendChild(card);
      }
    } else if (!reference && card) {
      window.G5Graphs.unmountWithin(card);
      card.remove();
    }
    container.querySelectorAll('.g5g-slot[data-grp="extra"][data-mounted]').forEach(function (slot) {
      const spec = compareGraphSpec("extra", slot.getAttribute("data-idx"));
      if (spec) {
        window.G5Graphs.mount(slot, spec);
      }
    });
    mountCompareSlots(container);
  }

  // IN THE APP: drop-down list "Reference batch".
  // Runs when the user chooses another reference batch: loads the differences and updates the graphs.
  async function setReference(key) {
    referenceKey = key || "";
    await loadReference();
    refreshReferenceGraphs();
  }

  // Draws graphs only when their place is visible (Plotly has to measure the width).
  // Draws the interactive graphs into all empty graph places of a visible container.
  function mountCompareSlots(container) {
    if (!interactiveGraphs() || !container || container.offsetParent === null) {
      return;
    }
    container.querySelectorAll(".g5g-slot:not([data-mounted])").forEach(function (slot) {
      const spec = compareGraphSpec(slot.getAttribute("data-grp"), slot.getAttribute("data-idx"));
      if (spec) {
        window.G5Graphs.mount(slot, spec);
      }
    });
    window.G5Graphs.resizeWithin(container);
  }

  // Collects the descriptions of all comparison graphs (for the ZIP with customized graphs).
  function allCompareGraphSpecs() {
    const specs = [];
    compareCharts.combined.forEach(function (_chart, chartIndex) {
      const spec = compareGraphSpec("combined", chartIndex);
      if (spec) {
        specs.push(spec);
      }
    });
    const quantileSpec = compareGraphSpec("extra", "quantcmp");
    if (quantileSpec) {
      specs.push(quantileSpec);
    }
    const differenceSpec = compareGraphSpec("extra", "q3diff");
    if (differenceSpec) {
      specs.push(differenceSpec);
    }
    compareCharts.individual.forEach(function (_chart, chartIndex) {
      const spec = compareGraphSpec("individual", chartIndex);
      if (spec) {
        specs.push(spec);
      }
    });
    return specs;
  }

  // Builds the card of one chart: a place for the interactive graph, or the PNG image with a download button.
  function renderCompareChartCard(chart, groupKey, chartIndex) {
    if (interactiveGraphs() && compareGraph && chart.graph) {
      return (
        '<div class="card chart-card"><h3>' + escapeHtml(chart.title) + "</h3>" +
        '<div class="g5g-slot" data-grp="' + groupKey + '" data-idx="' + chartIndex + '"></div></div>'
      );
    }
    return (
      '<div class="card chart-card"><h3>' + escapeHtml(chart.title) + "</h3>" +
      '<img class="chart-img" alt="' + escapeHtml(chart.title) + '" src="data:image/png;base64,' + chart.png + '">' +
      '<div class="chart-actions"><button type="button" class="btn btn-secondary btn-dl" data-grp="' + groupKey +
      '" data-idx="' + chartIndex + '">&#11015; Download PNG</button></div></div>'
    );
  }

  // View "Combined": charts with all batches together.
  // Shows the charts that contain all batches together ("Combined" view).
  function renderCompareCombined() {
    const container = $("cmp-combined");
    const interactive = interactiveGraphs() && !!compareGraph;
    if (interactive) {
      window.G5Graphs.unmountWithin(container);
    }
    let html = "";
    compareCharts.combined.forEach(function (chart, chartIndex) {
      // A histogram exists in two variants (grouped / panels); only the chosen one is shown.
      if (chart.variant && chart.variant !== compareHistMode) {
        return;
      }
      html += renderCompareChartCard(chart, "combined", chartIndex);
      if (interactive && chartIndex === 0) {
        html +=
          '<div class="card chart-card"><h3>Quantile comparison D10 / D50 / D90</h3>' +
          '<div class="g5g-slot" data-grp="extra" data-idx="quantcmp"></div></div>';
        if (reference) {
          html += diffCardHtml();
        }
      }
    });
    container.innerHTML = html;
    container.classList.toggle("g5-interactive", interactive);
    mountCompareSlots(container);
  }

  // Switches between grouped bars and one panel per batch.
  // Switches the histogram between "grouped" bars and separate "panels".
  function setCompareHistMode(mode) {
    compareHistMode = mode;
    $("cmp-hist-grouped").classList.toggle("active", mode === "grouped");
    $("cmp-hist-panels").classList.toggle("active", mode === "panels");
    renderCompareCombined();
  }

  // Builds the block of one batch in the "Individual" view: name, key figures, charts and summary table.
  function compareBatchHtml(detail, interactive) {
    const kpis = detail.kpis.map(function (kpi) {
      return '<div class="kpi-card' + (kpi[2] ? " kpi-highlight" : "") + '"><span class="kpi-label">' +
        escapeHtml(kpi[0]) + '</span><span class="kpi-value">' + escapeHtml(kpi[1]) + "</span></div>";
    }).join("");
    const charts = detail.charts.map(function (chartIndex) {
      return renderCompareChartCard(compareCharts.individual[chartIndex], "individual", chartIndex);
    }).join("");
    const head = "<tr>" + detail.table_header.map(function (headerText) {
      return "<th>" + escapeHtml(headerText) + "</th>";
    }).join("") + "</tr>";
    const body = detail.table_rows.map(function (row) {
      return "<tr>" + row.map(function (cell) {
        return "<td>" + escapeHtml(cell) + "</td>";
      }).join("") + "</tr>";
    }).join("");
    return (
      '<div class="batch-head"><span class="batch-swatch" style="background:' + escapeHtml(detail.color) +
      '"></span>' + escapeHtml(detail.name) + "</div>" +
      (detail.extra.length ? '<div class="batch-extra">' + escapeHtml(detail.extra.join("  |  ")) + "</div>" : "") +
      (detail.note ? '<div class="alert alert-info">' + escapeHtml(detail.note) + "</div>" : "") +
      '<div class="kpi-grid kpi-grid-6">' + kpis + "</div>" +
      '<div class="charts-grid' + (interactive ? " g5-interactive" : "") + '">' + charts + "</div>" +
      '<div class="card"><h3>Sieve analysis summary table</h3><div class="table-scroll">' +
      '<table class="data-table"><thead>' + head + "</thead><tbody>" + body + "</tbody></table></div></div>"
    );
  }

  // View "Individual": one block per batch.
  // Shows one block per batch ("Individual" view).
  function renderCompareIndividual() {
    const interactive = interactiveGraphs() && !!compareGraph;
    if (interactive) {
      window.G5Graphs.unmountWithin($("cmp-individual"));
    }
    $("cmp-individual").innerHTML = compareCharts.detail.map(function (detail) {
      return compareBatchHtml(detail, interactive);
    }).join("");
  }

  // Switches between the "combined" and the "individual" view of the comparison results.
  function setCompareDisplayMode(mode) {
    const isCombined = mode === "combined";
    $("cmp-combined").classList.toggle("hidden", !isCombined);
    $("cmp-individual").classList.toggle("hidden", isCombined);
    $("cmp-mode-combined").classList.toggle("active", isCombined);
    $("cmp-mode-individual").classList.toggle("active", !isCombined);
    const histToggle = $("cmp-hist-toggle");
    if (histToggle) {
      histToggle.classList.toggle("hidden", !isCombined);
    }
    mountCompareSlots(isCombined ? $("cmp-combined") : $("cmp-individual"));
  }

  // Shows or hides non-fatal comparison warnings (for example when V_f > V_0 leaves density out as N/A).
  function renderCompareWarnings(warnings) {
    const warningsBox = $("warnings-compare");
    if (!warningsBox) {
      return;
    }
    if (Array.isArray(warnings) && warnings.length > 0) {
      warningsBox.innerHTML = warnings.map(function (warningText) {
        return "<div>" + escapeHtml(warningText) + "</div>";
      }).join("");
      warningsBox.classList.remove("hidden");
    } else {
      warningsBox.innerHTML = "";
      warningsBox.classList.add("hidden");
    }
  }

  // ===== RUN THE COMPARISON =====
  // FLOW: files + settings -> /api/compare -> reference -> charts -> tables.
  // The counterpart in Python is run_compare() in api.py. After an error old results are hidden.
  // Sends all loaded files to the server and shows the comparison (charts, tables, limit check).
  async function runCompareBatches() {
    clearError("compare");
    if (compareFiles.length < 1) {
      showError("compare", "Add at least 1 sieve CSV file.");
      return;
    }
    const runButton = $("btn-cmp-run");
    const loadingEl = $("cmp-loading");
    runButton.disabled = true;
    const loadingTimer = setTimeout(function () {
      if (loadingEl) {
        loadingEl.classList.remove("hidden");
      }
    }, 300);
    try {
      const data = await postJson("/api/compare", {
        files: compareFiles,
        x_max_um: $("cmp-xmax").value.trim(),
        interp_mode: $("cmp-interp").value,
        limits: collectLimitInputs("cmp", LIMIT_DEFS_COMPARE)
      });
      compareCharts.combined = data.combined || [];
      compareCharts.individual = data.individual || [];
      compareCharts.detail = data.detail || [];
      compareGraph = data.graph || null;
      compareZip = { b64: data.zip, name: data.zip_name };
      renderCompareWarnings(data.warnings);
      // Keep the chosen reference batch when the same batch is still present
      populateReferenceSelect();
      await loadReference();
      const customZipBtn = $("btn-cmp-zip-custom");
      if (customZipBtn) {
        customZipBtn.classList.toggle("hidden", !(interactiveGraphs() && compareGraph));
      }

      const hasGrouped = compareCharts.combined.some(function (chart) {
        return chart.variant === "grouped";
      });
      $("cmp-hist-grouped").classList.toggle("hidden", !hasGrouped);
      if (!hasGrouped) {
        compareHistMode = "panels";
      } else if (compareHistMode !== "panels") {
        compareHistMode = "grouped";
      }
      setCompareHistMode(compareHistMode);
      renderCompareIndividual();
      renderLimitStatusTable(
        $("cmp-table-head"),
        $("cmp-table-body"),
        data.table_header || [],
        data.table_rows || []
      );
      renderCompareFileList();
      $("results-compare").classList.remove("hidden");
      setCompareDisplayMode("combined");
    } catch (err) {
      // Old results must not stay next to the error message: they do not belong to the current list
      $("results-compare").classList.add("hidden");
      renderCompareWarnings([]);
      showError("compare", err.message || "Comparison failed.");
    } finally {
      clearTimeout(loadingTimer);
      if (loadingEl) {
        loadingEl.classList.add("hidden");
      }
      runButton.disabled = false;
    }
  }

  // Adds uploaded CSV files to the list and starts the comparison at once.
  // Runs when the user picks CSV files: adds them to the list (at most 10 in total) and compares at once.
  async function handleCompareFilesSelected(event) {
    const selected = event.target.files;
    if (!selected || selected.length === 0) {
      return;
    }
    clearError("compare");
    try {
      const added = await readUploadedCsvFiles(selected);
      event.target.value = "";
      if (compareFiles.length + added.length > MAX_COMPARE_FILES) {
        showError("compare", "At most " + MAX_COMPARE_FILES + " files can be compared at once. " +
          compareFiles.length + " file(s) are already loaded, so the " + added.length +
          " selected file(s) were not added.");
        return;
      }
      compareFiles = compareFiles.concat(added);
      setExampleDropdownSelection("compare", "");
      renderCompareFileList();
      event.target.value = "";
      setCompareStatus(added.length + " file(s) loaded - comparing ...");
      await runCompareBatches();
      setCompareStatus("");
    } catch (err) {
      setCompareStatus("");
      showError("compare", err.message || "Could not read selected CSV files.");
    }
    event.target.value = "";
  }

  // Removes all loaded files and hides the comparison results.
  function clearCompare() {
    if (interactiveGraphs()) {
      window.G5Graphs.unmountWithin($("results-compare"));
    }
    compareFiles = [];
    compareCharts.combined = [];
    compareCharts.individual = [];
    compareCharts.detail = [];
    compareGraph = null;
    compareZip = null;
    referenceKey = "";
    reference = null;
    setExampleDropdownSelection("compare", "");
    renderReferenceTable();
    renderCompareWarnings([]);
    $("cmp-ref-card").classList.add("hidden");
    renderCompareFileList();
    clearError("compare");
    setCompareStatus("");
    $("results-compare").classList.add("hidden");
  }

  // Adds one built-in example (Example 1, 2 or 3) to the comparison Batches strip and runs comparison.
  async function loadCompareSample(sampleKey) {
    clearError("compare");
    try {
      const meta = SIEVE_SAMPLES[sampleKey] || { label: sampleKey, fileName: sampleKey + ".csv" };
      const sample = await postJson("/api/sample", { sample: sampleKey });
      const fileName = meta.label + ".csv";
      const existingIdx = compareFiles.findIndex(function (f) {
        return f.sampleKey === sampleKey || f.name === fileName;
      });
      if (existingIdx >= 0) {
        compareFiles[existingIdx] = { name: fileName, text: sample.csv_text, sampleKey: sampleKey };
      } else {
        if (compareFiles.length >= MAX_COMPARE_FILES) {
          showError("compare", "At most " + MAX_COMPARE_FILES + " batches can be compared at once.");
          return;
        }
        compareFiles.push({ name: fileName, text: sample.csv_text, sampleKey: sampleKey });
      }
      setExampleDropdownSelection("compare", sampleKey);
      renderCompareFileList();
      await runCompareBatches();
    } catch (err) {
      showError("compare", err.message || "Could not load example batch.");
    }
  }

  // IN THE APP: button "+ Add from Sieve analysis". Takes over all batches with weights from tab 1.
  // Batches are recognised by a hidden id, so two batches may have the same name.
  // Imports all batches that have sieve weights from the Sieve Analysis tab into the comparison Batches strip.
  async function addSieveBatchesToCompare() {
    clearError("compare");
    saveCurrentSieveBatchFromDom();
    const candidates = [];
    sieveState.batches.forEach(function (batch, index) {
      if (sieveBatchHasWeights(batch)) {
        candidates.push(sieveBatchToCsvFile(batch, index));
      }
    });
    if (candidates.length === 0) {
      showError("compare", "Enter sieve weights or load an example in the Sieve analysis tab first.");
      return;
    }
    let addedOrUpdated = 0;
    for (let i = 0; i < candidates.length; i++) {
      const item = candidates[i];
      const existingIdx = compareFiles.findIndex(function (f) {
        // Two batches of the Sieve Analysis tab may have the same name; they stay two batches here.
        return f.sieveUid ? f.sieveUid === item.sieveUid : f.name === item.name;
      });
      if (existingIdx >= 0) {
        compareFiles[existingIdx] = item;
        addedOrUpdated++;
      } else {
        if (compareFiles.length >= MAX_COMPARE_FILES) {
          showError("compare", "At most " + MAX_COMPARE_FILES + " batches can be compared at once.");
          break;
        }
        compareFiles.push(item);
        addedOrUpdated++;
      }
    }
    renderCompareFileList();
    if (addedOrUpdated > 0) {
      await runCompareBatches();
    }
  }

  // Handles clicks in the Sieve Comparison Batches strip (× remove, + Add from Sieve analysis, Clear all).
  async function handleCompareBatchesClick(event) {
    const button = event.target.closest("button");
    if (!button) {
      return;
    }
    if (button.id === "btn-cmp-clear") {
      clearCompare();
      return;
    }
    if (button.id === "btn-cmp-from-sieve") {
      await addSieveBatchesToCompare();
      return;
    }
    const fileIndex = button.getAttribute("data-rm");
    if (fileIndex !== null) {
      const removed = compareFiles.splice(Number(fileIndex), 1)[0];
      if (compareFiles.length === 0) {
        clearCompare();
      } else {
        if (removed && removed.sampleKey && removed.sampleKey === getExampleDropdownSelection("compare")) {
          setExampleDropdownSelection("compare", "");
        }
        renderCompareFileList();
        await runCompareBatches();
      }
    }
  }

  // Runs on a click inside the results: downloads the PNG of the chart whose "Download PNG" button was clicked.
  function handleCompareResultsClick(event) {
    const button = event.target.closest(".btn-dl");
    if (!button) {
      return;
    }
    const group = compareCharts[button.getAttribute("data-grp")];
    const chart = group ? group[Number(button.getAttribute("data-idx"))] : null;
    if (chart) {
      downloadFile(base64ToBytes(chart.png), chart.filename, "image/png");
    }
  }

  // ===== CONNECT THE BUTTONS OF TAB 2 =====
  // Connects the buttons, the file input and the Batches strip of the Sieve Comparison tab.
  function initCompareTab() {
    if (!$("panel-compare")) {
      return;
    }
    const limitsSlot = $("cmp-limits-slot");
    if (limitsSlot) {
      limitsSlot.innerHTML = buildLimitsHtml("cmp", LIMIT_DEFS_COMPARE);
    }
    renderCompareFileList();

    $("cmp-file-input").addEventListener("change", handleCompareFilesSelected);
    $("btn-cmp-template").addEventListener("click", function () {
      downloadCsvTemplate("compare", "compare");
    });
    initExampleDropdown("compare", function (sampleKey) {
      loadCompareSample(sampleKey);
    });
    $("cmp-batches").addEventListener("click", handleCompareBatchesClick);
    $("btn-cmp-run").addEventListener("click", runCompareBatches);
    $("cmp-ref").addEventListener("change", function (event) {
      setReference(event.target.value);
    });
    $("cmp-hist-grouped").addEventListener("click", function () {
      setCompareHistMode("grouped");
    });
    $("cmp-hist-panels").addEventListener("click", function () {
      setCompareHistMode("panels");
    });
    $("cmp-mode-combined").addEventListener("click", function () {
      setCompareDisplayMode("combined");
    });
    $("cmp-mode-individual").addEventListener("click", function () {
      setCompareDisplayMode("individual");
    });
    $("btn-cmp-zip").addEventListener("click", function () {
      if (compareZip) {
        downloadFile(base64ToBytes(compareZip.b64), compareZip.name, "application/zip");
      }
    });
    $("btn-cmp-zip-custom").addEventListener("click", function () {
      if (compareZip && interactiveGraphs()) {
        downloadZipWithCustomGraphs(compareZip.b64, compareZip.name, allCompareGraphSpecs(), $("btn-cmp-zip-custom"));
      }
    });
    $("results-compare").addEventListener("click", handleCompareResultsClick);
  }

  // ===== TAB 3: FLOWABILITY CALCULATIONS =====
  /* =======================================================================
   * 4. FLOWABILITY CALCULATIONS TAB (Carr & Hausner, angle of repose, orifice)
   * All maths runs on the server (/api/flowability); this code only keeps the
   * entered runs, draws the Ph. Eur. 2.9.36 relative-ranking scale and exports.
   * ===================================================================== */

  // Describes the input columns of the three tests. key = short field name that Python knows too.
  // The three tests. keys: names of the run values sent to the server.
  // heads: column headers as [quantity, subscript, unit], shown as "quantity / unit" ("m / g").
  // The sources of the three tests are shown once for the whole tab, in web/index.html (class "fl-sources").
  const FLOW_TESTS = {
    density: {
      keys: ["m", "v0", "vf"],
      heads: [["m", "", "g"], ["V", "0", "mL"], ["V", "f", "mL"]]
    },
    angle: {
      keys: ["ht", "hb", "d"],
      heads: [["h", "total", "mm"], ["h", "base", "mm"], ["d", "", "mm"]]
    },
    orifice: {
      // The input columns of this test depend on the orifice mode of the batch: see flowTestColumns().
      keys: ["fm", "ft"],
      heads: [["m", "", "g"], ["t", "", "s"]],
      // Calculated column behind the input columns (flow time per 100 g).
      calcHead: ["Flow time per 100 g", "", "s"]
    }
  };
  // Constants of the orifice test that a new batch starts with. The user can change them.
  // Source: Ph. Eur. 2.9.36 (Flow through an orifice)
  const ORIFICE_DEFAULT_MASS_G = "100";
  const ORIFICE_DEFAULT_TIME_S = "10";
  // The two constant modes of the orifice test (the third mode, "free", has no constant).
  // field: batch value that holds the constant. column: position in FLOW_TESTS.orifice of the
  // value that is still entered per run. The one-decimal reading is checked by the server.
  // Source: Ph. Eur. 2.9.36 (Flow through an orifice)
  const ORIFICE_CONSTANT_MODES = {
    mass: {
      field: "orifice_mass_g", column: 1, label: "Mass m / g, the same for every run",
      hint: "Enter the time of each run to one decimal (nearest tenth of a second)."
    },
    time: {
      field: "orifice_time_s", column: 0, label: "Time t / s, the same for every run",
      hint: "Enter the mass of each run to one decimal (nearest tenth of a gram)."
    }
  };
  // Orifice mode of a new, empty batch. A batch read from a CSV file has the mode of its file
  // ("free" for a file without a mode).
  const ORIFICE_MODE_OF_NEW_BATCH = "mass";
  // The three results shown on the ranking scale: [key in the server answer, label as "quantity / unit",
  // unit behind a value in a tooltip]. The Hausner ratio has no unit ("–").
  const FLOW_METRICS = [
    ["ci", "Carr index / %", " %"], ["hr", "Hausner ratio / –", ""], ["aor", "Angle of repose / °", "°"]
  ];
  // "Loading ..." is shown when an action of a button takes longer than this (milliseconds).
  const FLOW_LOADING_DELAY_MS = 300;
  // Everything this tab has to remember.
  const flowState = {
    batches: [],        // entered batches: { name, runs, orifice_mode, orifice_mass_g, orifice_time_s },
                        // sent to the server as they are
    selectedIndex: 0,   // position of the batch that is shown
    test: "density",    // test that is shown: "density", "angle" or "orifice"
    result: null,       // last answer of /api/flowability
    timer: null,        // timer that delays the calculation while the user is typing
    requestCount: 0,    // number of calculations started (to ignore outdated answers)
    media: null         // experiment media: { exps, note }, set by loadExperimentMedia
  };

  // OUTPUT: one empty run.
  // Returns a run with all fields empty.
  function blankFlowRun() {
    return { m: "", v0: "", vf: "", ht: "", hb: "", d: "", fm: "", ft: "" };
  }

  // OUTPUT: a new batch with three empty runs (an SD needs at least n = 3).
  // Returns a batch with three empty runs.
  function blankFlowBatch(name) {
    return {
      name: name,
      runs: [blankFlowRun(), blankFlowRun(), blankFlowRun()],
      orifice_mode: ORIFICE_MODE_OF_NEW_BATCH,
      orifice_mass_g: ORIFICE_DEFAULT_MASS_G,
      orifice_time_s: ORIFICE_DEFAULT_TIME_S
    };
  }

  // Returns the columns of the run table for a given test: { keys, heads, calcHead }.
  // In a constant mode of the orifice test only the value that differs from run to run is a column.
  function flowTestColumnsFor(batch, testKey) {
    const test = FLOW_TESTS[testKey];
    const constantMode = testKey === "orifice" && ORIFICE_CONSTANT_MODES[batch.orifice_mode];
    if (!constantMode) {
      return test;
    }
    return {
      keys: [test.keys[constantMode.column]],
      heads: [test.heads[constantMode.column]],
      calcHead: test.calcHead
    };
  }

  // Returns the columns of the run table for the chosen test.
  function flowTestColumns(batch) {
    return flowTestColumnsFor(batch, flowState.test);
  }

  // True when at least one run of the batch has a non-empty input cell for the given test.
  function batchHasTestInputs(batch, testKey) {
    if (!batch || !Array.isArray(batch.runs)) {
      return false;
    }
    const activeKeys = flowTestColumnsFor(batch, testKey).keys;
    return batch.runs.some(function (run) {
      return activeKeys.some(function (key) {
        return String(run[key] == null ? "" : run[key]).trim() !== "";
      });
    });
  }

  // If the batch has no measurements in the currently shown test (for example a pre-granulation
  // powder mix with angle of repose only), switch automatically to the first test that has inputs.
  function selectMeasuredFlowTest(batch) {
    if (batchHasTestInputs(batch, flowState.test)) {
      return;
    }
    const testOrder = ["density", "angle", "orifice"];
    for (let i = 0; i < testOrder.length; i++) {
      if (batchHasTestInputs(batch, testOrder[i])) {
        flowState.test = testOrder[i];
        return;
      }
    }
  }

  // Returns the batch that is shown at the moment.
  function currentFlowBatch() {
    return flowState.batches[flowState.selectedIndex];
  }

  // Returns the name of a batch, or "Batch 1", "Batch 2", ... if it has no name.
  function flowBatchName(batch, batchIndex) {
    return (batch && batch.name && batch.name.trim()) ? batch.name.trim() : "Batch " + (batchIndex + 1);
  }

  // FORMULA: position in % on the colour scale; each of the seven classes is drawn equally wide.
  // So the distance on the scale does not directly match the distance between the numbers.
  // Display position (0-100 %) on 7 equal-width class bands; the edges come from the server.
  function scalePosition(value, edges) {
    if (value <= edges[0]) {
      return 0;
    }
    if (value >= edges[7]) {
      return 100;
    }
    for (let i = 0; i < 7; i++) {
      if (value <= edges[i + 1]) {
        return (i + (value - edges[i]) / (edges[i + 1] - edges[i])) * 100 / 7;
      }
    }
    return 100;
  }

  // Formats a number with a fixed count of decimals; "N/A" if there is no value.
  function formatFlowNumber(value, decimals) {
    return (value === null || value === undefined) ? "N/A" : Number(value).toFixed(decimals);
  }

  // Builds the HTML of one column header from [quantity, subscript, unit]: "quantity / unit".
  function flowHeadHtml(head) {
    return escapeHtml(head[0]) + (head[1] ? "<sub>" + escapeHtml(head[1]) + "</sub>" : "") + " / " +
      escapeHtml(head[2]);
  }

  // Shows one chip per batch (with its number of valid runs and × remove button) and "+ New batch".
  function renderFlowBatchChips() {
    const batchResults = flowState.result ? flowState.result.batches : [];
    const chipsHtml = flowState.batches.map(function (batch, batchIndex) {
      const validRuns = batchResults[batchIndex] ? batchResults[batchIndex].n_valid : 0;
      const isSelected = batchIndex === flowState.selectedIndex;
      const label = flowBatchName(batch, batchIndex);
      return '<div class="fl-chip' + (isSelected ? " active" : "") + '">' +
        '<button type="button" class="fl-chip-select" data-batch="' + batchIndex +
        '" aria-pressed="' + (isSelected ? "true" : "false") + '">' + escapeHtml(label) +
        ' <span class="fl-n">n = ' + validRuns + "</span></button>" +
        '<button type="button" class="fl-chip-rm" data-rm-batch="' + batchIndex +
        '" title="Remove batch" aria-label="Remove ' + escapeHtml(label) + '">&times;</button></div>';
    }).join("");
    const clearAllHtml = flowState.batches.length > 1
      ? '<button type="button" class="btn btn-secondary fl-chip-new" id="fl-btn-clear-batches">Clear all</button>'
      : "";
    $("fl-batches").innerHTML = chipsHtml +
      '<button type="button" class="btn btn-secondary fl-chip-new" id="fl-btn-new">+ New batch</button>' +
      clearAllHtml;
  }

  // Builds one row of the runs table: the run number and one input field per measured value.
  function flowRunRowHtml(run, runIndex, test, batchResult) {
    let cells = test.keys.map(function (key, columnIndex) {
      const head = test.heads[columnIndex];
      return '<td><input type="text" inputmode="decimal" data-run="' + runIndex + '" data-key="' + key +
        '" aria-label="Run ' + (runIndex + 1) + " " + escapeHtml(head[0] + head[1] + " " + head[2]) +
        '" value="' + escapeHtml(run[key]) + '"></td>';
    }).join("");
    // The orifice test has a calculated column behind its input columns (flow time per 100 g).
    if (test.calcHead) {
      const flowTimePer100g = batchResult && batchResult.t100_per_run ? batchResult.t100_per_run[runIndex] : null;
      cells += '<td class="fl-calc" data-t100="' + runIndex + '">' + formatFlowNumber(flowTimePer100g, 1) + "</td>";
    }
    return '<tr><th scope="row">' + (runIndex + 1) + "</th>" + cells + "</tr>";
  }

  // Draws the input table for the chosen test.
  // Shows the runs table of the current batch for the chosen test and marks the chosen test button.
  function renderFlowRuns() {
    const batch = currentFlowBatch();
    const test = flowTestColumns(batch);
    $("fl-name").value = batch.name;
    renderOrificeSetup(batch);
    $("fl-runs-head").innerHTML = "<tr><th>No.</th>" + test.heads.concat(test.calcHead ? [test.calcHead] : [])
      .map(function (head) {
        return "<th>" + flowHeadHtml(head) + "</th>";
      }).join("") + "</tr>";
    const batchResult = flowState.result && flowState.result.batches[flowState.selectedIndex];
    $("fl-runs-body").innerHTML = batch.runs.map(function (run, runIndex) {
      return flowRunRowHtml(run, runIndex, test, batchResult);
    }).join("");
    document.querySelectorAll("#fl-tests button").forEach(function (button) {
      const isChosen = button.getAttribute("data-test") === flowState.test;
      button.classList.toggle("active", isChosen);
      button.setAttribute("aria-pressed", isChosen ? "true" : "false");
    });
    renderFlowMedia();
  }

  // Shows the mode choice of the orifice test and, in a constant mode, the field of the constant.
  function renderOrificeSetup(batch) {
    $("fl-orifice-setup").classList.toggle("hidden", flowState.test !== "orifice");
    document.querySelectorAll("#fl-orifice-modes button").forEach(function (button) {
      const isChosen = button.getAttribute("data-orifice-mode") === batch.orifice_mode;
      button.classList.toggle("active", isChosen);
      button.setAttribute("aria-pressed", isChosen ? "true" : "false");
    });
    const constantMode = ORIFICE_CONSTANT_MODES[batch.orifice_mode];
    $("fl-orifice-constant-field").classList.toggle("hidden", !constantMode);
    if (constantMode) {
      $("fl-orifice-constant-label").textContent = constantMode.label;
      $("fl-orifice-constant").value = batch[constantMode.field];
    }
    $("fl-orifice-hint").textContent = constantMode ? constantMode.hint : "Enter mass and time of each run.";
  }

  // Changes the input mode: constant mass, constant time or free input.
  // Runs when the user chooses a mode of the orifice test. No entered value is deleted: a value
  // that is not a column in the new mode is kept and comes back with its mode.
  function setOrificeMode(newMode) {
    const batch = currentFlowBatch();
    const oldConstantMode = ORIFICE_CONSTANT_MODES[batch.orifice_mode];
    if (newMode === batch.orifice_mode) {
      return;
    }
    if (newMode === "free" && oldConstantMode) {
      // The constant is written into every run that has a reading and no value of its own,
      // so the runs entered with the constant stay complete.
      const orificeKeys = FLOW_TESTS.orifice.keys;
      const constantKey = orificeKeys[1 - oldConstantMode.column];
      const readingKey = orificeKeys[oldConstantMode.column];
      batch.runs.forEach(function (run) {
        if (String(run[readingKey]).trim() !== "" && String(run[constantKey]).trim() === "") {
          run[constantKey] = batch[oldConstantMode.field];
        }
      });
    }
    batch.orifice_mode = newMode;
    renderFlowRuns();
    recalculateFlow();
  }

  // Runs when the user types into the field of the orifice constant.
  function handleOrificeConstantInput(event) {
    const batch = currentFlowBatch();
    const constantMode = ORIFICE_CONSTANT_MODES[batch.orifice_mode];
    if (constantMode) {
      batch[constantMode.field] = event.target.value;
      scheduleFlowRecalc();
    }
  }

  // Builds one marker on the ranking scale (mean diamond or run dot) with a tooltip text.
  function flowMarkHtml(markClass, position, tooltip) {
    return '<button type="button" class="fl-mark ' + markClass + '" style="left:' + position.toFixed(2) +
      '%" aria-label="' + escapeHtml(tooltip) + '"><i aria-hidden="true"></i>' +
      '<span class="fl-tip" aria-hidden="true" style="transform:translateX(-' +
      position.toFixed(2) + '%)">' + escapeHtml(tooltip) + "</span></button>";
  }

  // Builds the bar that shows mean ± SD on the scale; the server sends no SD for 2 or fewer valid runs.
  function flowSdBandHtml(metric, edges) {
    if (!(metric.sd !== null && metric.sd > 0)) {
      return "";
    }
    const low = scalePosition(metric.mean - metric.sd, edges);
    const high = scalePosition(metric.mean + metric.sd, edges);
    return '<span class="fl-sd" style="left:' + low.toFixed(2) + "%;width:" + (high - low).toFixed(2) +
      '%"></span>' +
      '<span class="fl-cap" style="left:' + low.toFixed(2) + '%"></span>' +
      '<span class="fl-cap" style="left:' + high.toFixed(2) + '%"></span>';
  }

  // Builds the dots of the single runs; runs that show the same value share one dot.
  function flowRunDotsHtml(metric, edges, unit) {
    const groups = [];
    metric.runs.forEach(function (run) {
      const text = formatFlowNumber(run.value, metric.decimals);
      const group = groups.find(function (candidate) {
        return candidate.text === text;
      });
      if (group) {
        group.runNumbers.push(run.run);
      } else {
        groups.push({ text: text, value: run.value, runNumbers: [run.run] });
      }
    });
    let html = "";
    groups.forEach(function (group) {
      const tooltip = (group.runNumbers.length > 1 ? "Runs " : "Run ") + group.runNumbers.join(", ") + ": " +
        group.text + unit;
      html += flowMarkHtml("fl-dot", scalePosition(group.value, edges), tooltip);
    });
    return html;
  }

  // ===== COLOUR SCALE WITH MEAN, SD AND SINGLE VALUES =====
  // Diamond = mean, line = SD, dots = single runs; plus the number and the flow class.
  // Builds one ranking scale (7 class bands, markers, value and class name) for one result.
  // The mean diamond is drawn from 2 valid runs, the SD bar from 3. The label names the unit
  // ("Carr index / %"), so the value is shown without it; a tooltip still says "12.1 %".
  function flowStripHtml(label, unit, metric, edges, classNames) {
    let track = '<div class="fl-bands" aria-hidden="true">' + [0, 1, 2, 3, 4, 5, 6].map(function (bandIndex) {
      return '<span class="fl-c' + bandIndex + '"></span>';
    }).join("") + "</div>";
    let value = "N/A";
    let className = "not measured";
    let noSdNote = "";
    if (metric) {
      const decimals = metric.decimals;
      className = classNames[metric.class_index];
      // metric.n counts the valid runs of this result, not the rows of the table.
      if (metric.n === 1) {
        // One valid run is not a mean: show its value and its dot only, without the mean marker.
        value = formatFlowNumber(metric.runs[0].value, decimals);
        noSdNote = '<span class="fl-nosd">n = 1, single run</span>';
      } else {
        value = formatFlowNumber(metric.mean, decimals) +
          (metric.sd !== null ? " ± " + formatFlowNumber(metric.sd, decimals) : "");
        if (metric.n === 2) {
          noSdNote = '<span class="fl-nosd">n = 2, no SD</span>';
        }
        track += flowSdBandHtml(metric, edges);
        const meanTooltip = flowBatchName(currentFlowBatch(), flowState.selectedIndex) + ": " +
          formatFlowNumber(metric.mean, decimals) + unit;
        track += flowMarkHtml("fl-mean", scalePosition(metric.mean, edges), meanTooltip);
      }
      track += flowRunDotsHtml(metric, edges, unit);
    }
    return '<div class="fl-row"><span class="fl-lab">' + escapeHtml(label) + '</span><div class="fl-trk">' + track +
      '</div><span class="fl-val"><span class="fl-num">' + escapeHtml(value) + '</span><span class="fl-cls">' +
      escapeHtml(className) + "</span>" + noSdNote + "</span></div>";
  }

  // Shows reported measuring errors, e.g. Vf larger than V0 in run 2.
  // Shows or hides the warning flags and the error messages of single runs.
  function renderFlowWarnings(batchResult) {
    const flagBox = $("fl-flag");
    if (batchResult.flags.length) {
      flagBox.innerHTML = "<strong>" + escapeHtml(batchResult.flags.join(" ")) + "</strong> " +
        escapeHtml(batchResult.flag_message);
      flagBox.classList.remove("hidden");
    } else {
      flagBox.classList.add("hidden");
    }
    const errorsBox = $("fl-run-errors");
    if (batchResult.errors.length) {
      errorsBox.innerHTML = batchResult.errors.map(function (errorText) {
        return "<div>" + escapeHtml(errorText) + "</div>";
      }).join("");
      errorsBox.classList.remove("hidden");
    } else {
      errorsBox.classList.add("hidden");
    }
  }

  // Shows bulk density, tapped density, cone height and flow time per 100 g.
  // Shows the four small result boxes (densities, cone height, orifice flow time).
  function renderFlowStats(stats) {
    $("fl-stats").innerHTML = [
      ["Bulk density", formatFlowNumber(stats.bulk, 3), "g/mL"],
      ["Tapped density", formatFlowNumber(stats.tapped, 3), "g/mL"],
      ["Cone height", formatFlowNumber(stats.hcone, 1), "mm"],
      [
        "Orifice flow time",
        formatFlowNumber(stats.t100, 1),
        stats.t100_n ? "s per 100 g / n = " + stats.t100_n : "not measured"
      ]
    ].map(function (stat) {
      return '<div class="fl-stat"><span class="fl-k2">' + stat[0] + '</span><span class="fl-sv">' + stat[1] +
        '</span><span class="field-hint">' + escapeHtml(stat[2]) + "</span></div>";
    }).join("");
  }

  // Builds one cell of the "all batches" table: colour mark, value and class name of one result.
  // The value is the mean of the valid runs; with one valid run it is the value of that run.
  // The unit stands in the table header.
  function flowSummaryCellHtml(batchResult, metricKey, classNames) {
    const metric = batchResult.metrics[metricKey];
    if (!metric) {
      return "<td>N/A</td>";
    }
    return '<td><span class="fl-sw fl-c' + metric.class_index + '" aria-hidden="true"></span>' +
      formatFlowNumber(metric.mean, metric.decimals) + " " +
      escapeHtml(classNames[metric.class_index]) + "</td>";
  }

  // Table "All batches": overview of all batches.
  // Shows the table that compares all batches; the row of the current batch is highlighted.
  function renderFlowAllBatchesTable(result) {
    $("fl-all-body").innerHTML = result.batches.map(function (batchResult, batchIndex) {
      return "<tr" + (batchIndex === flowState.selectedIndex ? ' class="fl-sel"' : "") + '><th scope="row">' +
        escapeHtml(batchResult.name) + "</th><td>" + batchResult.n_valid + "</td>" +
        flowSummaryCellHtml(batchResult, "ci", result.class_names) +
        flowSummaryCellHtml(batchResult, "hr", result.class_names) +
        flowSummaryCellHtml(batchResult, "aor", result.class_names) + "</tr>";
    }).join("");
  }

  // Rebuilds the whole result area of the selected batch.
  // Shows the results of the current batch: ranking scales, warnings, result boxes and the all-batches table.
  function renderFlowResult() {
    const result = flowState.result;
    if (!result || !result.batches[flowState.selectedIndex]) {
      return;
    }
    const batchResult = result.batches[flowState.selectedIndex];
    $("fl-result-title").textContent = flowBatchName(currentFlowBatch(), flowState.selectedIndex) + " results";
    $("fl-strips").innerHTML = FLOW_METRICS.map(function (metricDef) {
      const metricKey = metricDef[0];
      return flowStripHtml(
        metricDef[1],
        metricDef[2],
        batchResult.metrics[metricKey],
        result.scale_edges[metricKey],
        result.class_names
      );
    }).join("");
    renderFlowWarnings(batchResult);
    renderFlowStats(batchResult.stats);
    renderFlowAllBatchesTable(result);
    document.querySelectorAll("#fl-runs-body [data-t100]").forEach(function (cell) {
      cell.textContent = formatFlowNumber(batchResult.t100_per_run[Number(cell.getAttribute("data-t100"))], 1);
    });
    renderFlowBatchChips();
  }

  // The two places for an error message of this tab, each next to what caused it:
  // "flowability" below the three buttons at the top, "flowability-runs" below the run table.
  function showFlowError(errorKey, message) {
    showError(errorKey, message);
    // The message is brought into view if it is outside the visible part of the page.
    $("error-" + errorKey).scrollIntoView({ block: "nearest" });
  }

  // Runs the action of one button that can take long (load example, CSV upload, export).
  // control: the button, or the file field of an upload button. Until the action has ended
  // the control cannot be used a second time; "Loading ..." appears next to it when the
  // action takes longer than FLOW_LOADING_DELAY_MS.
  async function runFlowAction(control, loadingId, action) {
    if (control.disabled) {
      return;
    }
    const loadingText = $(loadingId);
    // An upload button is a label around its file field: the label gets the look of a disabled button.
    const shownButton = control.closest("label") || control;
    control.disabled = true;
    shownButton.classList.add("fl-busy");
    const timer = setTimeout(function () {
      loadingText.classList.remove("hidden");
    }, FLOW_LOADING_DELAY_MS);
    try {
      await action();
    } finally {
      clearTimeout(timer);
      loadingText.classList.add("hidden");
      shownButton.classList.remove("fl-busy");
      control.disabled = false;
    }
  }

  // ===== START THE CALCULATION (/api/flowability) =====
  // Every request gets a number. An outdated answer that arrives too late is ignored.
  // Sends all batches to the server and shows the answer; an answer that arrives late (outdated) is ignored.
  // errorKey: where an error is shown (default: below the run table, because typing caused it).
  // Returns false when the calculation failed.
  async function recalculateFlow(errorKey) {
    const requestNumber = ++flowState.requestCount;
    try {
      const data = await postJson("/api/flowability", { batches: flowState.batches });
      if (requestNumber !== flowState.requestCount) {
        return true;
      }
      flowState.result = data;
      clearError("flowability");
      clearError("flowability-runs");
      renderFlowResult();
      return true;
    } catch (err) {
      if (requestNumber === flowState.requestCount) {
        showFlowError(errorKey || "flowability-runs", err.message || "Flowability calculation failed.");
      }
      return false;
    }
  }

  // ===== RECALCULATE AUTOMATICALLY WHILE TYPING =====
  // Waits 0.25 seconds after the last key press, so that not every digit triggers a request.
  // Starts the calculation a quarter of a second after the last key press (not on every single key).
  function scheduleFlowRecalc() {
    clearTimeout(flowState.timer);
    flowState.timer = setTimeout(function () {
      recalculateFlow();
    }, 250);
  }

  // At most 50 batches, the same limit as in flowability.py.
  const MAX_FLOW_BATCHES = 50; // same limit as MAX_FLOW_BATCHES in powder_tool/flowability.py

  function normalizeImportedFlowBatch(batch) {
    return {
      name: String(batch.name || ""),
      runs: (batch.runs || []).map(function (run) {
        return Object.assign(blankFlowRun(), run);
      }),
      orifice_mode: batch.orifice_mode || "free",
      orifice_mass_g: batch.orifice_mass_g === undefined ? ORIFICE_DEFAULT_MASS_G : String(batch.orifice_mass_g),
      orifice_time_s: batch.orifice_time_s === undefined ? ORIFICE_DEFAULT_TIME_S : String(batch.orifice_time_s)
    };
  }

  function isFlowBatchUntouched(batch) {
    if (!batch || !Array.isArray(batch.runs)) {
      return true;
    }
    return batch.runs.every(function (run) {
      return Object.keys(run).every(function (key) {
        return String(run[key] == null ? "" : run[key]).trim() === "";
      });
    });
  }

  // Replaces all batches, shows the first one and recalculates.
  // Replaces all batches (after CSV upload or reset), shows the first one and calculates.
  // errorKey: where an error of the calculation is shown. Ends when the results are shown.
  async function setFlowBatches(batches, errorKey, activeExample) {
    flowState.batches = (batches || []).map(normalizeImportedFlowBatch);
    if (!flowState.batches.length) {
      flowState.batches = [blankFlowBatch("Batch 1")];
    }
    flowState.selectedIndex = 0;
    flowState.result = null;
    setExampleDropdownSelection("flowability", activeExample || "");
    selectMeasuredFlowTest(currentFlowBatch());
    renderFlowBatchChips();
    renderFlowRuns();
    await recalculateFlow(errorKey);
  }

  // IN THE APP: "Load example" menu in tab 3.
  // Loads one of the built-in flowability examples (Example 1, 2 or 3) without wiping manual batches.
  async function loadFlowSample(sampleKey) {
    clearError("flowability");
    try {
      const sample = await postJson("/api/sample", { sample: sampleKey });
      const data = await postJson("/api/flowability_import", { text: sample.csv_text });
      const imported = (data.batches || []).map(normalizeImportedFlowBatch);
      if (!imported.length) {
        return;
      }
      if (flowState.batches.length === 1 && isFlowBatchUntouched(flowState.batches[0])) {
        await setFlowBatches(imported, "flowability", sampleKey);
        return;
      }
      let firstTargetIdx = -1;
      for (let i = 0; i < imported.length; i++) {
        const incoming = imported[i];
        const existingIdx = flowState.batches.findIndex(function (b) {
          return String(b.name || "").trim() === String(incoming.name || "").trim();
        });
        if (existingIdx >= 0) {
          flowState.batches[existingIdx] = incoming;
          if (firstTargetIdx < 0) {
            firstTargetIdx = existingIdx;
          }
        } else {
          if (flowState.batches.length >= MAX_FLOW_BATCHES) {
            showFlowError("flowability", "At most " + MAX_FLOW_BATCHES + " flowability batches can be loaded at once.");
            break;
          }
          flowState.batches.push(incoming);
          if (firstTargetIdx < 0) {
            firstTargetIdx = flowState.batches.length - 1;
          }
        }
      }
      if (firstTargetIdx >= 0) {
        flowState.selectedIndex = firstTargetIdx;
      }
      setExampleDropdownSelection("flowability", sampleKey);
      selectMeasuredFlowTest(currentFlowBatch());
      renderFlowBatchChips();
      renderFlowRuns();
      await recalculateFlow("flowability");
    } catch (err) {
      showFlowError("flowability", err.message || "Could not load the example.");
    }
  }

  // Reads a file chosen by the user as text.
  function readFlowFileText(file) {
    return new Promise(function (resolve, reject) {
      const reader = new FileReader();
      reader.onload = function () {
        resolve(String(reader.result || ""));
      };
      reader.onerror = function () {
        reject(new Error("Failed to read the selected CSV file."));
      };
      reader.readAsText(file);
    });
  }

  // IN THE APP: upload a CSV; Python groups the rows into batches by sample_code.
  // Runs when the user picks a flowability CSV file: reads it and lets the server check and split it.
  async function handleFlowCsvUpload(event) {
    const fileField = event.target;
    const file = fileField.files && fileField.files[0];
    fileField.value = "";
    if (!file) {
      return;
    }
    clearError("flowability");
    await runFlowAction(fileField, "fl-loading-tools", async function () {
      try {
        const data = await postJson("/api/flowability_import", { text: await readFlowFileText(file) });
        await setFlowBatches(data.batches, "flowability");
      } catch (err) {
        showFlowError("flowability", err.message || "CSV import failed.");
      }
    });
  }

  // Saves the results as CSV: one batch or the overview of all.
  // Downloads a CSV file: the summary of all batches, or the runs of the current batch.
  // An error appears next to the button that was clicked.
  async function exportFlowCsv(allBatches) {
    clearTimeout(flowState.timer);
    const calculated = await recalculateFlow(allBatches ? "flowability" : "flowability-runs");
    if (!calculated || !flowState.result || !flowState.result.batches[flowState.selectedIndex]) {
      return;
    }
    const csvType = "text/csv;charset=utf-8";
    if (allBatches) {
      downloadFile(flowState.result.csv_summary, "flowability_all_batches.csv", csvType);
    } else {
      const safeName = flowBatchName(currentFlowBatch(), flowState.selectedIndex)
        .replace(/[^A-Za-z0-9_-]+/g, "_").slice(0, 60) || "batch";
      const batchResult = flowState.result.batches[flowState.selectedIndex];
      downloadFile(batchResult.csv_runs, "flowability_" + safeName + ".csv", csvType);
    }
  }

  // Shows the experiment pictures / videos that belong to the chosen test.
  function renderFlowMedia() {
    if (!flowState.media) {
      return;
    }
    let experimentKey = "flow";
    if (flowState.test === "density") {
      experimentKey = "carr";
    } else if (flowState.test === "angle") {
      experimentKey = "angle";
    }
    renderMediaSlot("media-slot-flowability", flowState.media.exps[experimentKey] || [], flowState.media.note);
  }

  // Runs when the user types into the batch name field.
  function handleFlowNameInput(event) {
    currentFlowBatch().name = event.target.value;
    renderFlowBatchChips();
    $("fl-result-title").textContent = flowBatchName(currentFlowBatch(), flowState.selectedIndex) + " results";
    scheduleFlowRecalc();
  }

  // Stores every input at once and schedules a new calculation.
  // Runs when the user types into the runs table: stores the value and schedules a new calculation.
  function handleFlowRunInput(event) {
    const input = event.target;
    if (!input.matches("input[data-run]")) {
      return;
    }
    const runIndex = Number(input.getAttribute("data-run"));
    const key = input.getAttribute("data-key");
    currentFlowBatch().runs[runIndex][key] = input.value;
    scheduleFlowRecalc();
  }

  // Reacts to the bar of batches: select, delete, new batch.
  // Runs when the user clicks in the Batches strip: selects, removes (×), clears all, or creates a new batch.
  function handleFlowBatchClick(event) {
    const button = event.target.closest("button");
    if (!button) {
      return;
    }
    if (button.hasAttribute("data-rm-batch")) {
      const rmIdx = Number(button.getAttribute("data-rm-batch"));
      if (flowState.batches.length <= 1) {
        setFlowBatches([]);
        return;
      }
      flowState.batches.splice(rmIdx, 1);
      if (rmIdx < flowState.selectedIndex) {
        flowState.selectedIndex -= 1;
      } else if (flowState.selectedIndex >= flowState.batches.length) {
        flowState.selectedIndex = flowState.batches.length - 1;
      }
      selectMeasuredFlowTest(currentFlowBatch());
      renderFlowBatchChips();
      renderFlowRuns();
      recalculateFlow();
      return;
    }
    if (button.id === "fl-btn-clear-batches") {
      setFlowBatches([]);
      return;
    }
    if (button.id === "fl-btn-new") {
      if (flowState.batches.length >= MAX_FLOW_BATCHES) {
        showFlowError("flowability", "At most " + MAX_FLOW_BATCHES + " flowability batches can be loaded at once.");
        return;
      }
      flowState.batches.push(blankFlowBatch(nextBatchName(flowState.batches)));
      flowState.selectedIndex = flowState.batches.length - 1;
    } else if (button.hasAttribute("data-batch")) {
      flowState.selectedIndex = Number(button.getAttribute("data-batch"));
      selectMeasuredFlowTest(currentFlowBatch());
    } else {
      return;
    }
    renderFlowBatchChips();
    renderFlowRuns();
    recalculateFlow();
  }

  // ===== CONNECT THE BUTTONS OF TAB 3 =====
  // Connects the buttons and input fields of the Flowability tab and shows one empty batch.
  function initFlowabilityTab() {
    initExampleDropdown("flowability", function (sampleKey, toggleButton) {
      runFlowAction(toggleButton, "fl-loading-tools", function () {
        return loadFlowSample(sampleKey);
      });
    });
    $("fl-csv-input").addEventListener("change", handleFlowCsvUpload);
    $("fl-btn-template").addEventListener("click", function (event) {
      runFlowAction(event.currentTarget, "fl-loading-tools", function () {
        return downloadCsvTemplate("flowability", "flowability");
      });
    });
    $("fl-btn-export-all").addEventListener("click", function (event) {
      runFlowAction(event.currentTarget, "fl-loading-tools", function () {
        return exportFlowCsv(true);
      });
    });
    $("fl-btn-export-batch").addEventListener("click", function (event) {
      runFlowAction(event.currentTarget, "fl-loading-batch", function () {
        return exportFlowCsv(false);
      });
    });
    $("fl-btn-add").addEventListener("click", function () {
      currentFlowBatch().runs.push(blankFlowRun());
      renderFlowRuns();
      scheduleFlowRecalc();
    });
    $("fl-btn-clear").addEventListener("click", function () {
      currentFlowBatch().runs = [blankFlowRun(), blankFlowRun(), blankFlowRun()];
      setExampleDropdownSelection("flowability", "");
      renderFlowRuns();
      scheduleFlowRecalc();
    });
    $("fl-name").addEventListener("input", handleFlowNameInput);
    $("fl-orifice-constant").addEventListener("input", handleOrificeConstantInput);
    document.querySelectorAll("#fl-orifice-modes button").forEach(function (button) {
      button.addEventListener("click", function () {
        setOrificeMode(button.getAttribute("data-orifice-mode"));
      });
    });
    $("fl-runs-body").addEventListener("input", handleFlowRunInput);
    $("fl-batches").addEventListener("click", handleFlowBatchClick);
    document.querySelectorAll("#fl-tests button").forEach(function (button) {
      button.addEventListener("click", function () {
        flowState.test = button.getAttribute("data-test");
        renderFlowRuns();
      });
    });
    // The tab starts with one empty batch; built-in data sets come from Load example.
    setFlowBatches([]);
  }

  // ===== EXPERIMENT PICTURES AND VIDEOS =====
  /* =======================================================================
   * 5. MEDIA
   * Experiment pictures, videos and PDF files from the external media/ folder.
   * ===================================================================== */

  // Replaces a picture or video that could not be loaded by a short message.
  function showMediaError(brokenElement, figure, message) {
    brokenElement.remove();
    const messageEl = document.createElement("p");
    messageEl.className = "media-empty";
    messageEl.textContent = message;
    figure.insertBefore(messageEl, figure.firstChild);
  }

  // Builds the display of one file: picture, video or PDF link.
  // Creates the page element for one media file: a video player, a PDF link or an image.
  function createMediaFigure(item) {
    const figure = document.createElement("figure");
    figure.className = "media-figure";

    if (item.kind === "video") {
      const video = document.createElement("video");
      video.controls = true;
      video.preload = "metadata";
      video.src = item.url;
      video.addEventListener("error", function () {
        showMediaError(video, figure, "Unable to play video file: media/" + item.filename);
      });
      figure.appendChild(video);
    } else if (item.kind === "pdf") {
      const link = document.createElement("a");
      link.href = item.url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      link.className = "btn btn-secondary";
      link.textContent = "Open PDF Document: " + item.label;
      figure.appendChild(link);
    } else {
      const image = document.createElement("img");
      image.src = item.url;
      image.alt = item.label || item.filename;
      image.loading = "lazy";
      image.addEventListener("error", function () {
        showMediaError(image, figure, "Unable to load image file: media/" + item.filename);
      });
      figure.appendChild(image);
    }
    return figure;
  }

  // Fills one media area with the given files, or with a message if there are none.
  function renderMediaSlot(slotId, items, emptyMessage) {
    const slot = $(slotId);
    if (!slot) {
      return;
    }
    slot.innerHTML = "";

    if (!Array.isArray(items) || items.length === 0) {
      const messageEl = document.createElement("p");
      messageEl.className = "media-empty";
      messageEl.textContent = emptyMessage;
      slot.appendChild(messageEl);
      return;
    }

    const grid = document.createElement("div");
    grid.className = "media-grid";
    items.forEach(function (item) {
      grid.appendChild(createMediaFigure(item));
    });
    slot.appendChild(grid);
  }

  // Asks /api/media and fills the picture areas of the tabs.
  // Asks the server which media files exist and shows them in tabs 1 to 3.
  async function loadExperimentMedia() {
    const fallbackNote = "No media files found in media/ for this experiment. " +
      "Add images (.svg, .png, .jpg, .gif, .webp) or videos (.mp4, .webm) " +
      "to the media/ folder next to Group_5_tool.py.";
    try {
      const response = await fetch("/api/media");
      if (!response.ok) {
        throw new Error("HTTP " + response.status);
      }
      const data = await response.json();
      if (!data || data.ok === false) {
        throw new Error((data && data.error) ? data.error : "Unable to inspect media/ folder.");
      }
      const experiments = data.experiments || {};
      const missingDirNote = data.media_dir_exists
        ? fallbackNote
        : "The optional media/ folder was not found next to Group_5_tool.py. " +
          "Place experiment diagrams or photos in a media/ subfolder to display them here.";

      renderMediaSlot("media-slot-sieve", experiments.sieve || [], missingDirNote);
      renderMediaSlot("media-slot-compare", experiments.sieve || [], missingDirNote);
      flowState.media = { exps: experiments, note: missingDirNote };
      renderFlowMedia();
    } catch (_err) {
      ["media-slot-sieve", "media-slot-compare", "media-slot-flowability"].forEach(function (slotId) {
        renderMediaSlot(slotId, [], "External media preview is currently unavailable.");
      });
    }
  }

  // ===== START OF THE PAGE, LIGHT/DARK, TABS AND QUITTING =====
  /* =======================================================================
   * 6. START-UP & THEME TOGGLE (LIGHT / DARK MODE)
   * Tab switching, Light/Dark mode, Quit button, and initial start-up.
   * ===================================================================== */

  const THEME_STORAGE_KEY = "g5.theme";

  function readStoredTheme() {
    try {
      const stored = window.localStorage.getItem(THEME_STORAGE_KEY);
      if (stored === "dark" || stored === "light") {
        return stored;
      }
    } catch (_err) {
      // Storage unavailable: fall back to light mode
    }
    return "light";
  }

  // Switches between light and dark and remembers the choice in the browser (localStorage).
  function applyTheme(theme) {
    const isDark = theme === "dark";
    document.documentElement.setAttribute("data-theme", isDark ? "dark" : "light");
    const btn = $("btn-theme-toggle");
    const icon = $("theme-icon");
    const label = $("theme-label");
    if (btn) {
      btn.setAttribute("aria-pressed", isDark ? "true" : "false");
    }
    if (icon) {
      icon.innerHTML = isDark ? "&#9788;" : "&#9790;";
    }
    if (label) {
      label.textContent = isDark ? "Light mode" : "Dark mode";
    }
    try {
      window.localStorage.setItem(THEME_STORAGE_KEY, isDark ? "dark" : "light");
    } catch (_err) {
      // Storage unavailable
    }
    if (window.G5Graphs && typeof window.G5Graphs.setAppTheme === "function") {
      window.G5Graphs.setAppTheme(isDark);
    }
  }

  function initThemeToggle() {
    applyTheme(readStoredTheme());
    const btn = $("btn-theme-toggle");
    if (btn) {
      btn.addEventListener("click", function () {
        const currentlyDark = document.documentElement.getAttribute("data-theme") === "dark";
        applyTheme(currentlyDark ? "light" : "dark");
      });
    }
  }

  // Shows the clicked tab and hides the others.
  // Shows the panel of the clicked tab button and marks that button as active.
  function showTab(clickedButton, buttons, panels) {
    closeAllExampleDropdowns();
    const target = clickedButton.getAttribute("data-tab");
    buttons.forEach(function (button) {
      const active = button === clickedButton;
      button.classList.toggle("active", active);
      button.setAttribute("aria-selected", active ? "true" : "false");
    });
    panels.forEach(function (panel) {
      panel.classList.toggle("active", panel.id === "panel-" + target);
    });
    // Interactive graphs measured while hidden need a resize / late mount once visible
    if (interactiveGraphs()) {
      const panel = $("panel-" + target);
      if (target === "compare") {
        mountCompareSlots($("cmp-combined"));
        mountCompareSlots($("cmp-individual"));
      }
      if (panel) {
        window.G5Graphs.resizeWithin(panel);
      }
    }
  }

  // Connects the four tab buttons at the top of the page.
  function initTabs() {
    const buttons = document.querySelectorAll(".tab-btn");
    const panels = document.querySelectorAll(".tab-panel");

    buttons.forEach(function (button) {
      button.addEventListener("click", function () {
        showTab(button, buttons, panels);
      });
    });
  }

  // IN THE APP: button "Quit server". Ends the Python program through /api/quit.
  // Tells the Python server to stop and shows the "you can close this tab" overlay.
  async function quitServer() {
    const quitButton = $("btn-quit");
    quitButton.disabled = true;
    try {
      await fetch("/api/quit", { method: "POST" });
    } catch (_err) {
      // Server may close the socket immediately while shutting down.
    }
    $("quit-overlay").classList.remove("hidden");
  }

  // Updates the caption shown on the initial startup loading card.
  function updateLoadingStatus(message) {
    const statusEl = $("app-loading-status");
    if (statusEl) {
      statusEl.textContent = message;
    }
  }

  // Smoothly completes and fades out the startup loading overlay so it never blocks interaction.
  let loadingDismissed = false;
  // Fades out the start screen.
  function dismissLoadingScreen(immediate) {
    if (loadingDismissed) {
      return;
    }
    loadingDismissed = true;
    const overlay = $("app-loading-overlay");
    if (!overlay) {
      return;
    }
    const bar = $("app-loading-bar");
    if (bar) {
      bar.classList.add("is-complete");
    }
    if (immediate) {
      overlay.classList.add("is-ready", "hidden");
      return;
    }
    overlay.classList.add("is-ready");
    window.setTimeout(function () {
      overlay.classList.add("hidden");
    }, 280);
  }

  // Hard failsafe so an unexpected browser quirk can never leave the loading overlay visible.
  window.setTimeout(function () {
    dismissLoadingScreen(true);
  }, 2500);

  // ===== THE PAGE STARTS HERE =====
  // Runs once as soon as the page is loaded: tabs, graphs, then set up tabs 1 to 3.
  // Tab 4 sets itself up (init() at the end of doe.js).
  // Runs once, as soon as the browser has finished reading the page.
  document.addEventListener("DOMContentLoaded", function () {
    try {
      initThemeToggle();
      initTabs();
      initExampleDropdownGlobalListeners();

      updateLoadingStatus("Initializing interactive graphing engine\u2026");
      if (window.G5Graphs) {
        window.G5Graphs.init();
      }

      updateLoadingStatus("Preparing sieve and flowability workspaces\u2026");
      // Tab 1: Sieve Analysis + Batches + Report Options
      initSieveTab();

      // Tab 2: Multi-Batch Sieve Comparison + Batches
      initCompareTab();

      // Tab 3: Flowability Calculations (merged Carr & Hausner, angle of repose, orifice)
      initFlowabilityTab();

      // Quit button
      $("btn-quit").addEventListener("click", quitServer);
    } catch (_err) {
      dismissLoadingScreen(true);
      return;
    }

    // Load external experiment diagrams/photos from media/ subdirectory
    updateLoadingStatus("Loading experiment schematics\u2026");
    const mediaReady = Promise.race([
      loadExperimentMedia(),
      new Promise(function (resolve) {
        window.setTimeout(resolve, 600);
      })
    ]);

    const elapsedMs = (window.performance && typeof window.performance.now === "function")
      ? window.performance.now()
      : 0;
    const minVisualDwellMs = Math.max(0, 380 - elapsedMs);
    const minDwellReady = new Promise(function (resolve) {
      window.setTimeout(resolve, minVisualDwellMs);
    });

    Promise.all([mediaReady, minDwellReady]).then(function () {
      updateLoadingStatus("Workspace ready");
      const bar = $("app-loading-bar");
      if (bar) {
        bar.classList.add("is-complete");
      }
      window.setTimeout(function () {
        dismissLoadingScreen(false);
      }, 90);
    });
  });
})();

