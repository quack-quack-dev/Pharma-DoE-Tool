(function () {
  "use strict";

  function $(id) {
    return document.getElementById(id);
  }

  function escapeHtml(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function showError(tabKey, message) {
    const el = $("error-" + tabKey);
    if (!el) return;
    el.textContent = message;
    el.classList.remove("hidden");
  }

  function clearError(tabKey) {
    const el = $("error-" + tabKey);
    if (!el) return;
    el.textContent = "";
    el.classList.add("hidden");
  }

  function ratingBadgeClass(ratingText) {
    const s = String(ratingText || "").toLowerCase();
    if (!s || s === "n/a" || s === "-") return "badge-neutral";
    if (s.includes("poor")) return "badge-poor";
    if (s.includes("excellent") || s.includes("good")) return "badge-good";
    if (s.includes("fair") || s.includes("passable")) return "badge-warn";
    return "badge-neutral";
  }

  function renderBadgeHtml(text) {
    const cls = ratingBadgeClass(text);
    return '<span class="badge ' + cls + '">' + escapeHtml(text) + "</span>";
  }

  function isRatingHeader(header) {
    const h = String(header || "").toLowerCase();
    return h.includes("rating") || h.includes("flowability") || h.includes("property") || h.includes("class");
  }

  function renderDataTable(headId, bodyId, headers, rows, badgeRatingCols) {
    const thead = $(headId);
    const tbody = $(bodyId);
    if (!thead || !tbody) return;

    const headCells = headers.map(function (h) {
      return "<th>" + escapeHtml(h) + "</th>";
    }).join("");
    thead.innerHTML = "<tr>" + headCells + "</tr>";

    const bodyRows = rows.map(function (row) {
      const cells = row.map(function (cell, idx) {
        const text = cell == null ? "" : String(cell);
        if (badgeRatingCols && isRatingHeader(headers[idx]) && text && text !== "N/A") {
          return "<td>" + renderBadgeHtml(text) + "</td>";
        }
        return "<td>" + escapeHtml(text) + "</td>";
      }).join("");
      return "<tr>" + cells + "</tr>";
    }).join("");
    tbody.innerHTML = bodyRows;
  }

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

  /* -----------------------------------------------------------------------
   * TAB SWITCHING
   * --------------------------------------------------------------------- */
  function initTabs() {
    const buttons = document.querySelectorAll(".tab-btn");
    const panels = document.querySelectorAll(".tab-panel");

    buttons.forEach(function (btn) {
      btn.addEventListener("click", function () {
        const target = btn.getAttribute("data-tab");
        buttons.forEach(function (b) {
          const active = b === btn;
          b.classList.toggle("active", active);
          b.setAttribute("aria-selected", active ? "true" : "false");
        });
        panels.forEach(function (p) {
          p.classList.toggle("active", p.id === "panel-" + target);
        });
        // Interactive graphs measured while hidden need a resize / late mount once visible
        if (interactiveGraphs()) {
          const panel = $("panel-" + target);
          if (target === "compare") {
            mountCompareSlots($("cmp-combined"));
            mountCompareSlots($("cmp-individual"));
          }
          if (panel) window.G5Graphs.resizeWithin(panel);
        }
      });
    });
  }

  /* -----------------------------------------------------------------------
   * TAB 1: SIEVE ANALYSIS
   * --------------------------------------------------------------------- */
  function updateSieveStageLabels() {
    const tbody = $("sieve-tbody");
    const rows = tbody.querySelectorAll("tr");
    rows.forEach(function (tr, idx) {
      const meshInput = tr.querySelector('input[data-col="mesh"]');
      const stageEl = tr.querySelector(".stage-tag");
      const meshVal = meshInput ? meshInput.value.trim().replace(",", ".") : "";
      const isPan = (idx === rows.length - 1 && meshVal !== "" && (meshVal === "0" || Number(meshVal) === 0));
      if (stageEl) {
        stageEl.textContent = isPan ? "Pan" : ("Sieve " + (idx + 1));
      }
    });
  }

  function createSieveRow(mesh, emptyW, fullW) {
    const tr = document.createElement("tr");
    tr.innerHTML =
      '<td><span class="stage-tag"></span></td>' +
      '<td><input type="text" inputmode="decimal" data-col="mesh" value="' + escapeHtml(mesh) + '" placeholder="e.g. 500"></td>' +
      '<td><input type="text" inputmode="decimal" data-col="empty" value="' + escapeHtml(emptyW) + '" placeholder="e.g. 320.0"></td>' +
      '<td><input type="text" inputmode="decimal" data-col="full" value="' + escapeHtml(fullW) + '" placeholder="e.g. 325.0"></td>' +
      '<td class="col-action"><button type="button" class="btn-row-remove" title="Remove row">Remove</button></td>';

    const meshInput = tr.querySelector('input[data-col="mesh"]');
    meshInput.addEventListener("input", updateSieveStageLabels);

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
    });

    return tr;
  }

  function setSieveTableRows(rows) {
    const tbody = $("sieve-tbody");
    tbody.innerHTML = "";
    rows.forEach(function (row) {
      tbody.appendChild(createSieveRow(row[0], row[1], row[2]));
    });
    updateSieveStageLabels();
  }

  function addSieveRow() {
    clearError("sieve");
    const tbody = $("sieve-tbody");
    const newRow = createSieveRow("", "", "");
    const existing = tbody.querySelectorAll("tr");
    if (existing.length > 0) {
      const last = existing[existing.length - 1];
      const lastMesh = last.querySelector('input[data-col="mesh"]');
      if (lastMesh && lastMesh.value.trim().replace(",", ".") === "0") {
        tbody.insertBefore(newRow, last);
        updateSieveStageLabels();
        return;
      }
    }
    tbody.appendChild(newRow);
    updateSieveStageLabels();
  }

  function collectSieveRows() {
    const tbody = $("sieve-tbody");
    const rows = [];
    tbody.querySelectorAll("tr").forEach(function (tr) {
      const mesh = tr.querySelector('input[data-col="mesh"]').value.trim();
      const emptyW = tr.querySelector('input[data-col="empty"]').value.trim();
      const fullW = tr.querySelector('input[data-col="full"]').value.trim();
      rows.push([mesh, emptyW, fullW]);
    });
    return rows;
  }

  async function loadSieveSample(sampleKey) {
    clearError("sieve");
    try {
      const data = await postJson("/api/sample", { sample: sampleKey });
      if (!Array.isArray(data.rows) || data.rows.length === 0) {
        throw new Error("Sample returned no sieve rows.");
      }
      setSieveTableRows(data.rows);
    } catch (err) {
      showError("sieve", err.message || "Could not load sample data.");
    }
  }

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

  function handleSieveCsvUpload(event) {
    const file = event.target.files && event.target.files[0];
    event.target.value = "";
    if (!file) return;
    clearError("sieve");

    const reader = new FileReader();
    reader.onload = async function (e) {
      try {
        const text = String(e.target.result || "");
        const data = await postJson("/api/read_sieve_csv", { text: text });
        setSieveTableRows(data.rows);
        fitUpperSizeLimit(data.rows[0][0], data.x_max_um);

        const initEl = $("sieve-initial");
        if (initEl) {
          initEl.value = (data.initial_mass != null && String(data.initial_mass).trim() !== "")
            ? String(data.initial_mass)
            : "";
        }
        const formMeta = data.formulation || {};
        const setField = function (id, val) {
          const el = $(id);
          if (el && val != null && String(val).trim() !== "") {
            el.value = String(val).trim();
          }
        };
        setField("sieve-f-name", formMeta.formulation || formMeta.Formulation);
        setField("sieve-f-batch", formMeta.batch || formMeta.batch_id || formMeta["Batch ID"]);
        setField("sieve-f-binder", formMeta.binder || formMeta["Binder / excipients"]);
        setField("sieve-f-ls", formMeta.ls_ratio || formMeta["L/S ratio"]);
        setField("sieve-f-notes", formMeta.notes || formMeta.Notes);

        // Auto-calculate immediately after valid CSV upload
        await calculateSieve();
      } catch (err) {
        showError("sieve", err.message || "Could not parse sieve CSV file.");
      }
    };
    reader.onerror = function () {
      showError("sieve", "Failed to read the selected CSV file.");
    };
    reader.readAsText(file);
  }

  async function calculateSieve() {
    clearError("sieve");
    const btn = $("btn-calc-sieve");
    btn.disabled = true;
    try {
      const payload = {
        rows: collectSieveRows(),
        x_max_um: $("sieve-xmax").value.trim(),
        interp_mode: $("sieve-interp").value
      };
      const data = await postJson("/api/sieve", payload);
      const ans = data.answers || {};

      $("sieve-ans-d10").textContent = ans.d10 != null ? ans.d10 : "—";
      $("sieve-ans-d50").textContent = ans.d50 != null ? ans.d50 : "—";
      $("sieve-ans-d90").textContent = ans.d90 != null ? ans.d90 : "—";
      $("sieve-ans-span").textContent = ans.span != null ? ans.span : "—";
      $("sieve-ans-relspan").textContent = ans.relative_span != null ? ans.relative_span : "—";
      $("sieve-ans-mass").textContent = ans.mass != null ? ans.mass : "—";

      const noteEl = $("sieve-interp-note");
      if (data.interpolation_note) {
        noteEl.textContent = data.interpolation_note;
        noteEl.classList.remove("hidden");
      } else {
        noteEl.textContent = "";
        noteEl.classList.add("hidden");
      }

      renderSieveCharts(data);

      $("sieve-summary-title").textContent = data.table_title || "Sieve Analysis Summary Table";
      renderDataTable(
        "sieve-summary-head",
        "sieve-summary-body",
        data.table_header || [],
        data.table_rows || [],
        false
      );

      $("results-sieve").classList.remove("hidden");
      await loadSieveReport();
    } catch (err) {
      const extrasEl = $("sieve-extras");
      if (extrasEl) {
        extrasEl.classList.add("hidden");
      }
      showError("sieve", err.message || "Sieve calculation failed.");
    } finally {
      btn.disabled = false;
    }
  }

  /* -----------------------------------------------------------------------
   * INTERACTIVE GRAPHS (Plotly.js via graphs.js) WITH MATPLOTLIB PNG FALLBACK
   * --------------------------------------------------------------------- */
  let sieveGraphData = null;
  let sieveStaticCharts = [];

  function interactiveGraphs() {
    return !!(window.G5Graphs && window.G5Graphs.available());
  }

  function sieveGraphSpecs() {
    if (!sieveGraphData) return [];
    const ds = sieveGraphData.datasets;
    return [
      { id: "sieve.q3", kind: "q3", datasets: ds, sync: "sieve", freshStyle: true, file: "cumulative_Q3_customized",
        staticPng: sieveStaticCharts[0] ? { b64: sieveStaticCharts[0], filename: "cumulative_Q3_static.png" } : null },
      { id: "sieve.q3d", kind: "q3d", datasets: ds, sync: "sieve", freshStyle: true, file: "density_q3_customized",
        staticPng: sieveStaticCharts[1] ? { b64: sieveStaticCharts[1], filename: "density_q3_static.png" } : null }
    ];
  }

  function renderSieveCharts(data) {
    const charts = Array.isArray(data.charts) ? data.charts : [];
    sieveStaticCharts = charts;
    if (charts.length >= 2) {
      $("sieve-chart-q3").src = "data:image/png;base64," + charts[0];
      $("sieve-chart-density").src = "data:image/png;base64," + charts[1];
    }
    const useInteractive = interactiveGraphs() && data.graph && Array.isArray(data.graph.datasets) && data.graph.datasets.length > 0;
    $("sieve-charts").classList.toggle("g5-interactive", !!useInteractive);
    ["q3", "density"].forEach(function (k) {
      $("sieve-chart-" + k).classList.toggle("hidden", !!useInteractive);
      $("sieve-graph-" + k).classList.toggle("hidden", !useInteractive);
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

  async function downloadZipWithCustomGraphs(baseB64, zipName, specs, btn) {
    const label = btn.innerHTML;
    btn.disabled = true;
    btn.textContent = "Rendering customized graphs ...";
    try {
      const files = await window.G5Graphs.renderCustomFiles(specs, "customized/");
      const stem = String(zipName || "graphs.zip").toLowerCase().endsWith(".zip") ? String(zipName).slice(0, -4) : String(zipName || "graphs");
      const res = await postJson("/api/zip_bundle", { base_zip: baseB64, files: files, zip_name: stem + "_customized" });
      saveBase64File(res.zip, res.zip_name, "application/zip");
    } catch (err) {
      window.G5Graphs.toast("ZIP export failed: " + (err.message || err), true);
    } finally {
      btn.disabled = false;
      btn.innerHTML = label;
    }
  }

  /* -----------------------------------------------------------------------
   * TAB 3: FLOWABILITY CALCULATIONS (Carr & Hausner, angle of repose, orifice)
   * All maths runs on the server (/api/flowability); this code only keeps the
   * entered runs, draws the Ph. Eur. 2.9.36 relative-ranking scale and exports.
   * --------------------------------------------------------------------- */
  const FL_TESTS = {
    density: {
      keys: ["m", "v0", "vf"],
      heads: [["m", "", "in g"], ["V", "0", "in mL"], ["V", "f", "in mL"]],
      source: "Source: Ph. Eur. 2.9.34 (Bulk and tapped density); Ph. Eur. 2.9.36, Table 2.9.36.-2 (Carr index, Hausner ratio)."
    },
    angle: {
      keys: ["ht", "hb", "d"],
      heads: [["h", "total", "in mm"], ["h", "base", "in mm"], ["d", "", "in mm"]],
      source: "Source: Ph. Eur. 2.9.36, Table 2.9.36.-1 (Angle of repose)."
    },
    orifice: {
      keys: ["fm", "ft"],
      heads: [["m", "", "in g"], ["t", "", "in s"], ["t", "100", "in s / 100 g"]],
      source: "Source: Ph. Eur. 2.9.16 (Flowability, flow time per 100 g); Ph. Eur. 2.9.36 (Flow through an orifice, no flow classes)."
    }
  };
  const FL_METRICS = [["ci", "Carr index", " %"], ["hr", "Hausner ratio", ""], ["aor", "Angle of repose", "°"]];
  const fl = { batches: [], sel: 0, test: "density", result: null, timer: null, seq: 0, media: null };

  function flBlankRun() {
    return { m: "", v0: "", vf: "", ht: "", hb: "", d: "", fm: "", ft: "" };
  }

  function flCur() {
    return fl.batches[fl.sel];
  }

  function flName(b, i) {
    return (b && b.name && b.name.trim()) ? b.name.trim() : "Batch " + (i + 1);
  }

  // Display position (0-100 %) on 7 equal-width class bands; the edges come from the server.
  function flPos(v, e) {
    if (v <= e[0]) return 0;
    if (v >= e[7]) return 100;
    for (let i = 0; i < 7; i++) {
      if (v <= e[i + 1]) return (i + (v - e[i]) / (e[i + 1] - e[i])) * 100 / 7;
    }
    return 100;
  }

  function flFmt(v, dp) {
    return (v === null || v === undefined) ? "—" : Number(v).toFixed(dp);
  }

  function flHeadHtml(h) {
    return escapeHtml(h[0]) + (h[1] ? "<sub>" + escapeHtml(h[1]) + "</sub>" : "") + " " + escapeHtml(h[2]);
  }

  function flRenderChips() {
    const res = fl.result ? fl.result.batches : [];
    $("fl-batches").innerHTML = fl.batches.map(function (b, i) {
      const n = res[i] ? res[i].n_valid : 0;
      const on = i === fl.sel;
      return '<button type="button" class="fl-chip' + (on ? " active" : "") + '" data-batch="' + i +
        '" aria-pressed="' + (on ? "true" : "false") + '">' + escapeHtml(flName(b, i)) +
        ' <span class="fl-n">n=' + n + "</span></button>";
    }).join("") + '<button type="button" class="fl-chip fl-chip-new" id="fl-btn-new">+ New batch</button>';
  }

  function flRenderRuns() {
    const T = FL_TESTS[fl.test];
    const b = flCur();
    $("fl-name").value = b.name;
    $("fl-runs-head").innerHTML = "<tr><th>No.</th>" + T.heads.map(function (h) {
      return "<th>" + flHeadHtml(h) + "</th>";
    }).join("") + "</tr>";
    const res = fl.result && fl.result.batches[fl.sel];
    $("fl-runs-body").innerHTML = b.runs.map(function (r, i) {
      let cells = T.keys.map(function (k, j) {
        const h = T.heads[j];
        return '<td><input type="text" inputmode="decimal" data-run="' + i + '" data-key="' + k +
          '" aria-label="Run ' + (i + 1) + " " + escapeHtml(h[0] + h[1] + " " + h[2]) +
          '" value="' + escapeHtml(r[k]) + '"></td>';
      }).join("");
      if (T.keys.length === 2) {
        const t = res && res.t100_per_run ? res.t100_per_run[i] : null;
        cells += '<td class="fl-calc" data-t100="' + i + '">' + flFmt(t, 1) + "</td>";
      }
      return '<tr><th scope="row">' + (i + 1) + "</th>" + cells + "</tr>";
    }).join("");
    $("fl-source-meas").textContent = T.source;
    $("fl-source-result").textContent = T.source;
    document.querySelectorAll("#panel-flowability .fl-seg button").forEach(function (btn) {
      const on = btn.getAttribute("data-test") === fl.test;
      btn.classList.toggle("active", on);
      btn.setAttribute("aria-pressed", on ? "true" : "false");
    });
    flRenderMedia();
  }

  function flMarkHtml(cls, p, tip) {
    return '<button type="button" class="fl-mark ' + cls + '" style="left:' + p.toFixed(2) + '%" aria-label="' +
      escapeHtml(tip) + '"><i aria-hidden="true"></i><span class="fl-tip" aria-hidden="true" style="transform:translateX(-' +
      p.toFixed(2) + '%)">' + escapeHtml(tip) + "</span></button>";
  }

  function flStripHtml(label, unit, met, edges, names) {
    let track = '<div class="fl-bands" aria-hidden="true">' + [0, 1, 2, 3, 4, 5, 6].map(function (i) {
      return '<span class="fl-c' + i + '"></span>';
    }).join("") + "</div>";
    let value = "—";
    let cls = "not measured";
    let nosd = "";
    if (met) {
      const dp = met.decimals;
      value = flFmt(met.mean, dp) + (met.sd !== null ? " ± " + flFmt(met.sd, dp) : "") + unit;
      cls = names[met.class_index];
      if (met.n === 2) nosd = '<span class="fl-nosd">n = 2, no SD</span>';
      if (met.sd !== null && met.sd > 0) {
        const lo = flPos(met.mean - met.sd, edges);
        const hi = flPos(met.mean + met.sd, edges);
        track += '<span class="fl-sd" style="left:' + lo.toFixed(2) + "%;width:" + (hi - lo).toFixed(2) + '%"></span>' +
          '<span class="fl-cap" style="left:' + lo.toFixed(2) + '%"></span>' +
          '<span class="fl-cap" style="left:' + hi.toFixed(2) + '%"></span>';
      }
      track += flMarkHtml("fl-mean", flPos(met.mean, edges), flName(flCur(), fl.sel) + ": " + flFmt(met.mean, dp) + unit);
      const groups = [];
      met.runs.forEach(function (r) {
        const t = flFmt(r.value, dp);
        const g = groups.find(function (q) { return q.t === t; });
        if (g) { g.nos.push(r.run); } else { groups.push({ t: t, v: r.value, nos: [r.run] }); }
      });
      groups.forEach(function (g) {
        track += flMarkHtml("fl-dot", flPos(g.v, edges), (g.nos.length > 1 ? "Runs " : "Run ") + g.nos.join(", ") + ": " + g.t + unit);
      });
    }
    return '<div class="fl-row"><span class="fl-lab">' + escapeHtml(label) + '</span><div class="fl-trk">' + track +
      '</div><span class="fl-val"><span class="fl-num">' + escapeHtml(value) + '</span><span class="fl-cls">' +
      escapeHtml(cls) + "</span>" + nosd + "</span></div>";
  }

  function flRenderResult() {
    const r = fl.result;
    if (!r || !r.batches[fl.sel]) return;
    const b = r.batches[fl.sel];
    $("fl-result-title").textContent = flName(flCur(), fl.sel) + " results";
    $("fl-strips").innerHTML = FL_METRICS.map(function (m) {
      return flStripHtml(m[1], m[2], b.metrics[m[0]], r.scale_edges[m[0]], r.class_names);
    }).join("");
    const flag = $("fl-flag");
    if (b.flags.length) {
      flag.innerHTML = "<strong>" + escapeHtml(b.flags.join(" ")) + "</strong> " + escapeHtml(b.flag_message);
      flag.classList.remove("hidden");
    } else {
      flag.classList.add("hidden");
    }
    const errs = $("fl-run-errors");
    if (b.errors.length) {
      errs.innerHTML = b.errors.map(function (e) { return "<div>" + escapeHtml(e) + "</div>"; }).join("");
      errs.classList.remove("hidden");
    } else {
      errs.classList.add("hidden");
    }
    const s = b.stats;
    $("fl-stats").innerHTML = [
      ["Bulk density", flFmt(s.bulk, 3), "g/mL"],
      ["Tapped density", flFmt(s.tapped, 3), "g/mL"],
      ["Cone height", flFmt(s.hcone, 1), "mm"],
      ["Orifice flow time", flFmt(s.t100, 1), s.t100_n ? "s per 100 g / n = " + s.t100_n : "not measured"]
    ].map(function (x) {
      return '<div class="fl-stat"><span class="fl-k2">' + x[0] + '</span><span class="fl-sv">' + x[1] +
        '</span><span class="field-hint">' + escapeHtml(x[2]) + "</span></div>";
    }).join("");
    $("fl-all-body").innerHTML = r.batches.map(function (bb, i) {
      const cell = function (key, unit) {
        const m = bb.metrics[key];
        if (!m) return "<td>—</td>";
        return '<td><span class="fl-sw fl-c' + m.class_index + '" aria-hidden="true"></span>' +
          flFmt(m.mean, key === "hr" ? 2 : 1) + unit + " " + escapeHtml(r.class_names[m.class_index]) + "</td>";
      };
      return "<tr" + (i === fl.sel ? ' class="fl-sel"' : "") + '><th scope="row">' + escapeHtml(bb.name) +
        "</th><td>" + bb.n_valid + "</td>" + cell("ci", " %") + cell("hr", "") + cell("aor", "°") + "</tr>";
    }).join("");
    document.querySelectorAll("#fl-runs-body [data-t100]").forEach(function (td) {
      td.textContent = flFmt(b.t100_per_run[Number(td.getAttribute("data-t100"))], 1);
    });
    flRenderChips();
  }

  async function flRecalc() {
    const seq = ++fl.seq;
    try {
      const data = await postJson("/api/flowability", { batches: fl.batches });
      if (seq !== fl.seq) return;
      fl.result = data;
      clearError("flowability");
      flRenderResult();
    } catch (err) {
      if (seq === fl.seq) showError("flowability", err.message || "Flowability calculation failed.");
    }
  }

  function flSchedule() {
    clearTimeout(fl.timer);
    fl.timer = setTimeout(flRecalc, 250);
  }

  function flSetBatches(batches) {
    fl.batches = (batches || []).map(function (b) {
      return { name: String(b.name || ""), runs: (b.runs || []).map(function (r) { return Object.assign(flBlankRun(), r); }) };
    });
    if (!fl.batches.length) {
      fl.batches = [{ name: "Batch 1", runs: [flBlankRun(), flBlankRun(), flBlankRun()] }];
    }
    fl.sel = 0;
    fl.result = null;
    flRenderChips();
    flRenderRuns();
    flRecalc();
  }

  async function flLoadExample() {
    clearError("flowability");
    try {
      const sample = await postJson("/api/sample", { sample: "flowability_batch" });
      const data = await postJson("/api/flowability_import", { text: sample.csv_text });
      flSetBatches(data.batches);
    } catch (err) {
      showError("flowability", err.message || "Could not load the example.");
    }
  }

  function flImportCsv(event) {
    const file = event.target.files && event.target.files[0];
    event.target.value = "";
    if (!file) return;
    clearError("flowability");
    const reader = new FileReader();
    reader.onload = async function (e) {
      try {
        const data = await postJson("/api/flowability_import", { text: String(e.target.result || "") });
        flSetBatches(data.batches);
      } catch (err) {
        showError("flowability", err.message || "CSV import failed.");
      }
    };
    reader.onerror = function () {
      showError("flowability", "Failed to read the selected CSV file.");
    };
    reader.readAsText(file);
  }

  function flDownload(text, filename) {
    const url = URL.createObjectURL(new Blob([text], { type: "text/csv;charset=utf-8" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(function () { URL.revokeObjectURL(url); }, 1500);
  }

  async function flExport(all) {
    clearTimeout(fl.timer);
    await flRecalc();
    if (!fl.result || !fl.result.batches[fl.sel]) return;
    if (all) {
      flDownload(fl.result.csv_summary, "flowability_all_batches.csv");
    } else {
      const safe = flName(flCur(), fl.sel).replace(/[^A-Za-z0-9_-]+/g, "_").slice(0, 60) || "batch";
      flDownload(fl.result.batches[fl.sel].csv_runs, "flowability_" + safe + ".csv");
    }
  }

  function flRenderMedia() {
    if (!fl.media) return;
    const key = fl.test === "density" ? "carr" : (fl.test === "angle" ? "angle" : "flow");
    renderMediaSlot("media-slot-flowability", fl.media.exps[key] || [], fl.media.note);
  }

  function initFlowabilityTab() {
    $("fl-btn-example").addEventListener("click", flLoadExample);
    $("fl-csv-input").addEventListener("change", flImportCsv);
    $("fl-btn-export-all").addEventListener("click", function () { flExport(true); });
    $("fl-btn-export-batch").addEventListener("click", function () { flExport(false); });
    $("fl-btn-add").addEventListener("click", function () {
      flCur().runs.push(flBlankRun());
      flRenderRuns();
      flSchedule();
    });
    $("fl-btn-clear").addEventListener("click", function () {
      flCur().runs = [flBlankRun(), flBlankRun(), flBlankRun()];
      flRenderRuns();
      flSchedule();
    });
    $("fl-name").addEventListener("input", function (e) {
      flCur().name = e.target.value;
      flRenderChips();
      $("fl-result-title").textContent = flName(flCur(), fl.sel) + " results";
      flSchedule();
    });
    $("fl-runs-body").addEventListener("input", function (e) {
      const t = e.target;
      if (!t.matches("input[data-run]")) return;
      flCur().runs[Number(t.getAttribute("data-run"))][t.getAttribute("data-key")] = t.value;
      flSchedule();
    });
    $("fl-batches").addEventListener("click", function (e) {
      const btn = e.target.closest("button");
      if (!btn) return;
      if (btn.id === "fl-btn-new") {
        fl.batches.push({ name: "New batch", runs: [flBlankRun(), flBlankRun(), flBlankRun()] });
        fl.sel = fl.batches.length - 1;
      } else {
        fl.sel = Number(btn.getAttribute("data-batch"));
      }
      flRenderChips();
      flRenderRuns();
      flRecalc();
    });
    document.querySelectorAll("#panel-flowability .fl-seg button").forEach(function (btn) {
      btn.addEventListener("click", function () {
        fl.test = btn.getAttribute("data-test");
        flRenderRuns();
      });
    });
    flLoadExample();
  }

  /* -----------------------------------------------------------------------
   * QUIT SERVER
   * --------------------------------------------------------------------- */
  async function quitServer() {
    const btn = $("btn-quit");
    btn.disabled = true;
    try {
      await fetch("/api/quit", { method: "POST" });
    } catch (_err) {
      // Server may close the socket immediately while shutting down.
    }
    $("quit-overlay").classList.remove("hidden");
  }

  /* -----------------------------------------------------------------------
   * EXPERIMENT MEDIA LOADER (EXTERNAL media/ SUBDIRECTORY)
   * --------------------------------------------------------------------- */
  function renderMediaSlot(slotId, items, emptyMessage) {
    const slot = $(slotId);
    if (!slot) return;
    slot.innerHTML = "";

    if (!Array.isArray(items) || items.length === 0) {
      const p = document.createElement("p");
      p.className = "media-empty";
      p.textContent = emptyMessage;
      slot.appendChild(p);
      return;
    }

    const grid = document.createElement("div");
    grid.className = "media-grid";

    items.forEach(function (item) {
      const fig = document.createElement("figure");
      fig.className = "media-figure";

      if (item.kind === "video") {
        const video = document.createElement("video");
        video.controls = true;
        video.preload = "metadata";
        video.src = item.url;
        video.addEventListener("error", function () {
          video.remove();
          const msg = document.createElement("p");
          msg.className = "media-empty";
          msg.textContent = "Unable to play video file: media/" + item.filename;
          fig.insertBefore(msg, fig.firstChild);
        });
        fig.appendChild(video);
      } else if (item.kind === "pdf") {
        const link = document.createElement("a");
        link.href = item.url;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        link.className = "btn btn-secondary";
        link.textContent = "Open PDF Document: " + item.label;
        fig.appendChild(link);
      } else {
        const img = document.createElement("img");
        img.src = item.url;
        img.alt = item.label || item.filename;
        img.loading = "lazy";
        img.addEventListener("error", function () {
          img.remove();
          const msg = document.createElement("p");
          msg.className = "media-empty";
          msg.textContent = "Unable to load image file: media/" + item.filename;
          fig.insertBefore(msg, fig.firstChild);
        });
        fig.appendChild(img);
      }

      grid.appendChild(fig);
    });

    slot.appendChild(grid);
  }

  async function loadExperimentMedia() {
    const fallbackNote = "No media files found in media/ for this experiment. Add images (.svg, .png, .jpg, .gif, .webp) or videos (.mp4, .webm) to the media/ folder next to Group_5_tool.py.";
    try {
      const response = await fetch("/api/media");
      if (!response.ok) {
        throw new Error("HTTP " + response.status);
      }
      const data = await response.json();
      if (!data || data.ok === false) {
        throw new Error((data && data.error) ? data.error : "Unable to inspect media/ folder.");
      }
      const exps = data.experiments || {};
      const missingDirNote = data.media_dir_exists
        ? fallbackNote
        : "The optional media/ folder was not found next to Group_5_tool.py. Place experiment diagrams or photos in a media/ subfolder to display them here.";

      renderMediaSlot("media-slot-sieve", exps.sieve || [], missingDirNote);
      fl.media = { exps: exps, note: missingDirNote };
      flRenderMedia();
    } catch (_err) {
      ["media-slot-sieve", "media-slot-flowability"].forEach(function (id) {
        renderMediaSlot(id, [], "External media preview is currently unavailable.");
      });
    }
  }

  /* -----------------------------------------------------------------------
   * SIEVE REPORT EXTRAS (POWDER BALANCE, LIMITS, METADATA & ZIP EXPORT)
   * AND TAB 2: MULTI-BATCH SIEVE COMPARISON
   * --------------------------------------------------------------------- */
  const LIMIT_DEFS_SIEVE = [
    ["d10", "D10 [µm]"],
    ["d50", "D50 [µm]"],
    ["d90", "D90 [µm]"],
    ["relative_span", "Relative span [-]"],
    ["recovery_pct", "Recovery [%]"]
  ];
  const LIMIT_DEFS_COMPARE = LIMIT_DEFS_SIEVE.concat([
    ["carr", "Carr index [%]"],
    ["hausner", "Hausner ratio [-]"],
    ["aor", "Angle of repose [°]"]
  ]);
  const FORMULATION_FIELDS = [
    ["sieve-f-name", "Formulation"],
    ["sieve-f-batch", "Batch ID"],
    ["sieve-f-binder", "Binder / excipients"],
    ["sieve-f-ls", "L/S ratio"],
    ["sieve-f-notes", "Notes"]
  ];

  function saveBase64File(b64, filename, mimeType) {
    const bin = atob(b64);
    const bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) {
      bytes[i] = bin.charCodeAt(i);
    }
    const url = URL.createObjectURL(new Blob([bytes], { type: mimeType }));
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(function () { URL.revokeObjectURL(url); }, 1500);
  }

  function buildLimitsHtml(prefix, defs) {
    const rows = defs.map(function (f) {
      return (
        '<div class="lim-row"><span>' + escapeHtml(f[1]) + "</span>" +
        '<input type="text" inputmode="decimal" id="' + prefix + "-lim-" + f[0] + '-min" placeholder="min">' +
        '<input type="text" inputmode="decimal" id="' + prefix + "-lim-" + f[0] + '-max" placeholder="max"></div>'
      );
    }).join("");
    return (
      '<details class="opt-details"><summary>Acceptance limits (optional)</summary><div class="lim-grid">' +
      rows +
      '</div><span class="field-hint">Leave a field empty to skip that limit. Results are marked &ldquo;Within limits&rdquo; or &ldquo;Outside limits&rdquo;.</span></details>'
    );
  }

  function collectLimitInputs(prefix, defs) {
    const out = {};
    defs.forEach(function (f) {
      const minEl = $(prefix + "-lim-" + f[0] + "-min");
      const maxEl = $(prefix + "-lim-" + f[0] + "-max");
      out[f[0]] = {
        min: minEl ? minEl.value.trim() : "",
        max: maxEl ? maxEl.value.trim() : ""
      };
    });
    return out;
  }

  function renderLimitStatusTable(headEl, bodyEl, header, rows) {
    if (!headEl || !bodyEl) return;
    headEl.innerHTML = "<tr>" + header.map(function (h) {
      return "<th>" + escapeHtml(h) + "</th>";
    }).join("") + "</tr>";
    bodyEl.innerHTML = rows.map(function (r) {
      return "<tr>" + r.map(function (c) {
        const s = String(c == null ? "" : c);
        if (s === "Within limits") {
          return '<td><span class="badge badge-good">' + escapeHtml(s) + "</span></td>";
        }
        if (s.indexOf("Outside limits") === 0) {
          return '<td><span class="badge badge-poor">' + escapeHtml(s) + "</span></td>";
        }
        return "<td>" + escapeHtml(s) + "</td>";
      }).join("") + "</tr>";
    }).join("");
  }

  function initSieveReportOptions() {
    const slot = $("sieve-limits-slot");
    if (slot) {
      slot.innerHTML = buildLimitsHtml("sieve", LIMIT_DEFS_SIEVE);
    }
  }

  async function loadSieveReport() {
    const extras = $("sieve-extras");
    if (!extras) return;
    try {
      const form = {};
      FORMULATION_FIELDS.forEach(function (f) {
        const el = $(f[0]);
        form[f[1]] = el ? el.value.trim() : "";
      });
      const initEl = $("sieve-initial");
      const data = await postJson("/api/sieve_report", {
        rows: collectSieveRows(),
        x_max_um: $("sieve-xmax").value.trim(),
        interp_mode: $("sieve-interp").value,
        initial_mass: initEl ? initEl.value.trim() : "",
        limits: collectLimitInputs("sieve", LIMIT_DEFS_SIEVE),
        formulation: form
      });
      renderSieveExtras(data);
    } catch (err) {
      extras.innerHTML = '<div class="alert alert-error">' + escapeHtml(err.message || "Report could not be created.") + "</div>";
      extras.classList.remove("hidden");
    }
  }

  function renderSieveExtras(data) {
    const b = data.balance || {};
    let html = "";
    html +=
      '<div class="download-bar">' +
      '<button type="button" class="btn btn-download" id="btn-sieve-zip">&#11015; Download Plots + Metadata (ZIP)</button>' +
      (interactiveGraphs() && sieveGraphData
        ? '<button type="button" class="btn btn-secondary" id="btn-sieve-zip-custom" title="Adds the customized interactive graphs (PNG + SVG) to the report ZIP">&#11015; ZIP incl. customized graphs</button>'
        : "") +
      '<span class="field-hint">Both plots as PNG with a metadata footer, plus metadata.txt.</span></div>';

    html += '<div class="card"><h3>Powder Retained vs. Lost</h3>';
    if (b.initial != null) {
      const rec = Math.max(0, Math.min(100, b.recovery_pct));
      const lostPct = 100 - rec;
      html +=
        '<div class="bal-bar">' +
        '<span class="bal-ok" style="width:' + rec + '%">Retained ' + b.recovery_pct.toFixed(1) + " %</span>" +
        (lostPct > 0 ? '<span class="bal-lost" style="width:' + lostPct + '%">Lost ' + lostPct.toFixed(1) + " %</span>" : "") +
        "</div>" +
        '<div class="table-scroll"><table class="data-table"><thead><tr>' +
        "<th>Initial mass [g]</th><th>Retained [g]</th><th>Lost [g]</th><th>Recovery [%]</th><th>Ph. Eur. 2.9.38 Loss Check (&le; 5%)</th>" +
        "</tr></thead><tbody><tr>" +
        "<td>" + b.initial.toFixed(2) + "</td>" +
        "<td>" + b.retained.toFixed(2) + "</td>" +
        "<td>" + b.lost.toFixed(2) + "</td>" +
        "<td>" + b.recovery_pct.toFixed(1) + "</td>" +
        "<td>" + (b.exceeds_loss_limit
          ? '<span class="badge badge-poor">Exceeds 5% loss limit</span>'
          : (b.retained_exceeds_initial
            ? '<span class="badge badge-warn">Check weights (retained &gt; initial)</span>'
            : '<span class="badge badge-good">Within 5% limit</span>')) +
        "</td></tr></tbody></table></div>";
      if (b.retained_exceeds_initial) {
        html += '<p class="field-hint">Retained mass exceeds the initial mass &mdash; please check the weights.</p>';
      } else if (b.exceeds_loss_limit) {
        html += '<p class="field-hint">Warning: Powder loss (' + b.loss_pct.toFixed(1) + '%) exceeds the 5% analytical sieving limit specified in Ph. Eur. 2.9.38.</p>';
      }
    } else {
      html += '<p class="card-desc">Retained powder: <strong>' + Number(b.retained || 0).toFixed(2) + ' g</strong>. Enter the initial sample mass under &ldquo;Report Options&rdquo; and calculate again to see how much powder was lost.</p>';
    }
    html += "</div>";

    if (data.limit_rows && data.limit_rows.length) {
      const badgeCls = data.overall === "Within limits"
        ? "badge-good"
        : (data.overall === "Outside limits" ? "badge-poor" : "badge-neutral");
      html +=
        '<div class="card"><h3>Limit Check <span class="badge ' + badgeCls + '">' + escapeHtml(data.overall) + "</span></h3>" +
        '<div class="table-scroll"><table class="data-table"><thead id="sieve-lim-head"></thead><tbody id="sieve-lim-body"></tbody></table></div></div>';
    }

    html += '<div class="card"><h3>Plot Metadata</h3><pre class="meta-pre">' + escapeHtml((data.meta_lines || []).join("\n")) + "</pre></div>";

    const extras = $("sieve-extras");
    extras.innerHTML = html;
    extras.classList.remove("hidden");

    if (data.limit_rows && data.limit_rows.length) {
      renderLimitStatusTable($("sieve-lim-head"), $("sieve-lim-body"), data.limit_header || [], data.limit_rows);
    }
    const zipBtn = $("btn-sieve-zip");
    if (zipBtn) {
      zipBtn.addEventListener("click", function () {
        saveBase64File(data.zip, data.zip_name, "application/zip");
      });
    }
    const zipCustomBtn = $("btn-sieve-zip-custom");
    if (zipCustomBtn) {
      zipCustomBtn.addEventListener("click", function () {
        downloadZipWithCustomGraphs(data.zip, data.zip_name, sieveGraphSpecs(), zipCustomBtn);
      });
    }
  }

  const MAX_COMPARE_FILES = 10;   // same limit as MAX_BATCH_FILES on the server
  let cmpFiles = [];
  let cmpGraph = null;
  const cmpStore = { combined: [], individual: [], detail: [] };
  let cmpZipData = null;
  let cmpHistMode = "grouped";
  let cmpRefKey = "";      // key of the selected reference batch ("" = none)
  let cmpRef = null;       // { key, results } from /api/graph_reference

  function setCompareStatus(msg) {
    const el = $("status-compare");
    if (!el) return;
    el.textContent = msg;
    el.classList.toggle("hidden", !msg);
  }

  function renderCompareFileList() {
    const listEl = $("cmp-file-list");
    if (!listEl) return;
    listEl.innerHTML = cmpFiles.map(function (f, i) {
      return "<li>" + escapeHtml(f.name) + '<button type="button" data-rm="' + i + '" title="Remove">&times;</button></li>';
    }).join("");
  }

  function readUploadedCsvFiles(fileList) {
    return Promise.all(Array.prototype.slice.call(fileList).map(function (f) {
      return new Promise(function (resolve, reject) {
        const reader = new FileReader();
        reader.onload = function (ev) {
          resolve({ name: f.name, text: String(ev.target.result || "") });
        };
        reader.onerror = function () {
          reject(new Error("Could not read " + f.name));
        };
        reader.readAsText(f);
      });
    }));
  }

  function cmpDatasetsFor(keys) {
    if (!cmpGraph) return [];
    return keys.map(function (k) {
      return cmpGraph.datasets.filter(function (d) { return d.key === k; })[0];
    }).filter(Boolean);
  }

  function cmpGraphSpec(groupKey, idx) {
    if (!cmpGraph) return null;
    if (groupKey === "extra" && idx === "quantcmp") {
      return { id: "cmp.quantcmp", kind: "quantcmp", datasets: cmpGraph.datasets, sync: "cmp", file: "compare_quantiles_customized",
        extra: cmpRef ? { reference: cmpRef } : null, stateKey: cmpRef ? "ref:" + cmpRef.key : "" };
    }
    if (groupKey === "extra" && idx === "q3diff") {
      if (!cmpRef) return null;
      return { id: "cmp.q3diff", kind: "q3diff", datasets: cmpGraph.datasets, sync: "cmp", file: "compare_difference_to_reference_customized",
        extra: { reference: cmpRef }, stateKey: "ref:" + cmpRef.key };
    }
    const chart = (cmpStore[groupKey] || [])[Number(idx)];
    if (!chart || !chart.graph) return null;
    const g = chart.graph;
    return {
      id: g.id,
      kind: g.kind,
      datasets: cmpDatasetsFor(g.keys),
      sync: g.sync,
      extra: g.kind === "flow" ? { flow: cmpGraph.flow, flow_specs: cmpGraph.flow_specs } : null,
      staticPng: { b64: chart.png, filename: chart.filename },
      file: String(chart.filename || g.id).replace(".png", "") + "_customized"
    };
  }

  /* ----- reference batch (Delta D-values, Delta Q3 difference graph) ----- */
  function fmtRefNum(v, d) {
    return typeof v === "number" && isFinite(v) ? v.toFixed(d) : "—";
  }
  function fmtRefSigned(v, d) {
    if (!(typeof v === "number" && isFinite(v))) return "—";
    const t = Math.abs(v) < 0.5 * Math.pow(10, -d) ? 0 : v;
    return (t > 0 ? "+" : t < 0 ? "−" : "±") + Math.abs(t).toFixed(d);
  }

  function populateRefSelect() {
    const card = $("cmp-ref-card");
    const sel = $("cmp-ref");
    if (!card || !sel) return;
    const ds = cmpGraph && Array.isArray(cmpGraph.datasets) ? cmpGraph.datasets : [];
    if (!ds.some(function (d) { return d.key === cmpRefKey; })) cmpRefKey = "";
    sel.innerHTML = '<option value="">No reference batch</option>' + ds.map(function (d) {
      return '<option value="' + escapeHtml(d.key) + '"' + (d.key === cmpRefKey ? " selected" : "") + ">" + escapeHtml(d.name) + "</option>";
    }).join("");
    card.classList.toggle("hidden", ds.length < 2);
  }

  function renderRefTable() {
    const box = $("cmp-ref-result");
    const err = $("error-cmp-ref");
    if (!box) return;
    if (!cmpRef) {
      box.classList.add("hidden");
      return;
    }
    if (err) err.classList.add("hidden");
    const names = {};
    (cmpGraph ? cmpGraph.datasets : []).forEach(function (d) { names[d.key] = d.name; });
    $("cmp-ref-head").innerHTML = "<tr><th>Batch</th><th>D10 [&micro;m]</th><th>&Delta;D10 [&micro;m]</th><th>D50 [&micro;m]</th>" +
      "<th>&Delta;D50 [&micro;m]</th><th>&Delta;D50 [%]</th><th>D90 [&micro;m]</th><th>&Delta;D90 [&micro;m]</th><th>&Delta;Span [&micro;m]</th>" +
      "<th>Largest |&Delta;Q<sub>3</sub>| (measured range)</th><th>Interpretation</th></tr>";
    $("cmp-ref-body").innerHTML = cmpRef.results.map(function (r) {
      const nm = escapeHtml(names[r.key] || r.key);
      if (!r.ok) return "<tr><td>" + nm + '</td><td colspan="10">' + escapeHtml(r.error) + "</td></tr>";
      const q = {};
      r.quantiles.forEach(function (z) { q[z.name] = z; });
      if (r.is_reference) {
        return "<tr><td><strong>" + nm + "</strong> (reference)</td><td>" + fmtRefNum(q.D10.value, 1) + "</td><td>&mdash;</td><td>" + fmtRefNum(q.D50.value, 1) +
          "</td><td>&mdash;</td><td>&mdash;</td><td>" + fmtRefNum(q.D90.value, 1) + "</td><td>&mdash;</td><td>&mdash;</td><td>&mdash;</td><td>Reference</td></tr>";
      }
      const d50 = q.D50.delta_um;
      const tol = 0.005 * Math.abs(q.D50.ref_value || 0);
      const interp = Math.abs(d50) <= tol ? "D50 practically equal" : (d50 > 0 ? "coarser than reference" : "finer than reference");
      const mx = r.max_abs ? fmtRefSigned(r.max_abs.dq3, 1) + " pp at " + fmtRefNum(r.max_abs.x, 0) + " &micro;m" : "&mdash;";
      return "<tr><td>" + nm + "</td><td>" + fmtRefNum(q.D10.value, 1) + "</td><td>" + fmtRefSigned(q.D10.delta_um, 1) + "</td><td>" + fmtRefNum(q.D50.value, 1) +
        "</td><td><strong>" + fmtRefSigned(d50, 1) + "</strong></td><td>" + fmtRefSigned(q.D50.delta_rel_pct, 1) + "</td><td>" + fmtRefNum(q.D90.value, 1) +
        "</td><td>" + fmtRefSigned(q.D90.delta_um, 1) + "</td><td>" + fmtRefSigned(r.delta_span_um, 1) + "</td><td>" + mx + "</td><td>" + interp + "</td></tr>";
    }).join("");
    box.classList.remove("hidden");
  }

  // Asks the Python backend for the differences to the selected reference (no rendering)
  async function loadReference() {
    const err = $("error-cmp-ref");
    if (err) err.classList.add("hidden");
    if (!cmpRefKey || !cmpGraph || !Array.isArray(cmpGraph.datasets) || cmpGraph.datasets.length < 2) {
      cmpRef = null;
      renderRefTable();
      return;
    }
    try {
      const data = await postJson("/api/graph_reference", {
        reference: cmpRefKey,
        items: cmpGraph.datasets.map(function (d) {
          return { key: d.key, x: d.grid.x, q3: d.grid.q3, mode: d.interpolation_mode };
        })
      });
      cmpRef = { key: data.reference, results: data.results };
    } catch (e) {
      cmpRef = null;
      if (err) {
        err.textContent = e.message || "Reference comparison failed.";
        err.classList.remove("hidden");
      }
    }
    renderRefTable();
  }

  function diffCardHtml() {
    return '<div class="card chart-card" id="cmp-diff-card"><h3>Difference to reference batch &Delta;Q<sub>3</sub>(x)</h3>' +
      '<div class="g5g-slot" data-grp="extra" data-idx="q3diff"></div></div>';
  }

  // Adds / removes the difference graph and updates the quantile graph in place
  // (the other graphs keep their zoom, pins and read-outs).
  function refreshReferenceGraphs() {
    if (!interactiveGraphs() || !cmpGraph) return;
    const container = $("cmp-combined");
    let card = $("cmp-diff-card");
    if (cmpRef && !card) {
      const qSlot = container.querySelector('.g5g-slot[data-grp="extra"][data-idx="quantcmp"]');
      const anchor = qSlot ? qSlot.closest(".chart-card") : null;
      const tmp = document.createElement("div");
      tmp.innerHTML = diffCardHtml();
      card = tmp.firstChild;
      if (anchor) anchor.insertAdjacentElement("afterend", card);
      else container.appendChild(card);
    } else if (!cmpRef && card) {
      window.G5Graphs.unmountWithin(card);
      card.remove();
    }
    container.querySelectorAll('.g5g-slot[data-grp="extra"][data-mounted]').forEach(function (slot) {
      const spec = cmpGraphSpec("extra", slot.getAttribute("data-idx"));
      if (spec) window.G5Graphs.mount(slot, spec);
    });
    mountCompareSlots(container);
  }

  async function setReference(key) {
    cmpRefKey = key || "";
    await loadReference();
    refreshReferenceGraphs();
  }

  function mountCompareSlots(container) {
    if (!interactiveGraphs() || !container || container.offsetParent === null) return;
    container.querySelectorAll(".g5g-slot:not([data-mounted])").forEach(function (slot) {
      const spec = cmpGraphSpec(slot.getAttribute("data-grp"), slot.getAttribute("data-idx"));
      if (spec) window.G5Graphs.mount(slot, spec);
    });
    window.G5Graphs.resizeWithin(container);
  }

  function allCompareGraphSpecs() {
    const specs = [];
    cmpStore.combined.forEach(function (_c, i) {
      const s = cmpGraphSpec("combined", i);
      if (s) specs.push(s);
    });
    const q = cmpGraphSpec("extra", "quantcmp");
    if (q) specs.push(q);
    const qd = cmpGraphSpec("extra", "q3diff");
    if (qd) specs.push(qd);
    cmpStore.individual.forEach(function (_c, i) {
      const s = cmpGraphSpec("individual", i);
      if (s) specs.push(s);
    });
    return specs;
  }

  function renderCompareChartCard(chart, groupKey, idx) {
    if (interactiveGraphs() && cmpGraph && chart.graph) {
      return (
        '<div class="card chart-card"><h3>' + escapeHtml(chart.title) + "</h3>" +
        '<div class="g5g-slot" data-grp="' + groupKey + '" data-idx="' + idx + '"></div></div>'
      );
    }
    return (
      '<div class="card chart-card"><h3>' + escapeHtml(chart.title) + "</h3>" +
      '<img class="chart-img" alt="' + escapeHtml(chart.title) + '" src="data:image/png;base64,' + chart.png + '">' +
      '<div class="chart-actions"><button type="button" class="btn btn-secondary btn-dl" data-grp="' + groupKey + '" data-idx="' + idx + '">&#11015; Download PNG</button></div></div>'
    );
  }

  function renderCompareCombined() {
    const container = $("cmp-combined");
    const interactive = interactiveGraphs() && !!cmpGraph;
    if (interactive) {
      window.G5Graphs.unmountWithin(container);
    }
    let html = "";
    cmpStore.combined.forEach(function (chart, idx) {
      if (chart.variant && chart.variant !== cmpHistMode) {
        return;
      }
      html += renderCompareChartCard(chart, "combined", idx);
      if (interactive && idx === 0) {
        html +=
          '<div class="card chart-card"><h3>Quantile comparison D10 / D50 / D90</h3>' +
          '<div class="g5g-slot" data-grp="extra" data-idx="quantcmp"></div></div>';
        if (cmpRef) html += diffCardHtml();
      }
    });
    container.innerHTML = html;
    container.classList.toggle("g5-interactive", interactive);
    mountCompareSlots(container);
  }

  function setCompareHistMode(mode) {
    cmpHistMode = mode;
    $("cmp-hist-grouped").classList.toggle("active", mode === "grouped");
    $("cmp-hist-panels").classList.toggle("active", mode === "panels");
    renderCompareCombined();
  }

  function renderCompareIndividual() {
    const interactive = interactiveGraphs() && !!cmpGraph;
    if (interactive) {
      window.G5Graphs.unmountWithin($("cmp-individual"));
    }
    $("cmp-individual").innerHTML = cmpStore.detail.map(function (d) {
      const kpis = d.kpis.map(function (k) {
        return '<div class="kpi-card' + (k[2] ? " kpi-highlight" : "") + '"><span class="kpi-label">' + escapeHtml(k[0]) + '</span><span class="kpi-value">' + escapeHtml(k[1]) + "</span></div>";
      }).join("");
      const charts = d.charts.map(function (ci) {
        return renderCompareChartCard(cmpStore.individual[ci], "individual", ci);
      }).join("");
      const head = "<tr>" + d.table_header.map(function (h) { return "<th>" + escapeHtml(h) + "</th>"; }).join("") + "</tr>";
      const body = d.table_rows.map(function (r) {
        return "<tr>" + r.map(function (c) { return "<td>" + escapeHtml(c) + "</td>"; }).join("") + "</tr>";
      }).join("");
      return (
        '<div class="batch-head"><span class="batch-swatch" style="background:' + escapeHtml(d.color) + '"></span>' + escapeHtml(d.name) + "</div>" +
        (d.extra.length ? '<div class="batch-extra">' + escapeHtml(d.extra.join("  |  ")) + "</div>" : "") +
        (d.note ? '<div class="alert alert-info">' + escapeHtml(d.note) + "</div>" : "") +
        '<div class="kpi-grid kpi-grid-6">' + kpis + "</div>" +
        '<div class="charts-grid' + (interactive ? " g5-interactive" : "") + '">' + charts + "</div>" +
        '<div class="card"><h3>Sieve Analysis Summary Table</h3><div class="table-scroll"><table class="data-table"><thead>' + head + "</thead><tbody>" + body + "</tbody></table></div></div>"
      );
    }).join("");
  }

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

  async function runCompareBatches() {
    clearError("compare");
    if (cmpFiles.length < 1) {
      showError("compare", "Add at least 1 sieve CSV file.");
      return;
    }
    const btn = $("btn-cmp-run");
    btn.disabled = true;
    try {
      const data = await postJson("/api/compare", {
        files: cmpFiles,
        x_max_um: $("cmp-xmax").value.trim(),
        interp_mode: $("cmp-interp").value,
        limits: collectLimitInputs("cmp", LIMIT_DEFS_COMPARE)
      });
      cmpStore.combined = data.combined || [];
      cmpStore.individual = data.individual || [];
      cmpStore.detail = data.detail || [];
      cmpGraph = data.graph || null;
      cmpZipData = { b64: data.zip, name: data.zip_name };
      // Keep the chosen reference batch when the same batch is still present
      populateRefSelect();
      await loadReference();
      const customZipBtn = $("btn-cmp-zip-custom");
      if (customZipBtn) {
        customZipBtn.classList.toggle("hidden", !(interactiveGraphs() && cmpGraph));
      }

      const hasGrouped = cmpStore.combined.some(function (c) { return c.variant === "grouped"; });
      $("cmp-hist-grouped").classList.toggle("hidden", !hasGrouped);
      if (!hasGrouped) {
        cmpHistMode = "panels";
      } else if (cmpHistMode !== "panels") {
        cmpHistMode = "grouped";
      }
      setCompareHistMode(cmpHistMode);
      renderCompareIndividual();
      renderLimitStatusTable($("cmp-table-head"), $("cmp-table-body"), data.table_header || [], data.table_rows || []);
      $("results-compare").classList.remove("hidden");
      setCompareDisplayMode("combined");
    } catch (err) {
      showError("compare", err.message || "Comparison failed.");
    } finally {
      btn.disabled = false;
    }
  }

  function initCompareTab() {
    if (!$("panel-compare")) return;
    const limSlot = $("cmp-limits-slot");
    if (limSlot) {
      limSlot.innerHTML = buildLimitsHtml("cmp", LIMIT_DEFS_COMPARE);
    }

    $("cmp-file-input").addEventListener("change", async function (e) {
      const selected = e.target.files;
      if (!selected || selected.length === 0) return;
      clearError("compare");
      try {
        const added = await readUploadedCsvFiles(selected);
        e.target.value = "";
        if (cmpFiles.length + added.length > MAX_COMPARE_FILES) {
          showError("compare", "At most " + MAX_COMPARE_FILES + " files can be compared at once. " +
            cmpFiles.length + " file(s) are already loaded, so the " + added.length +
            " selected file(s) were not added.");
          return;
        }
        cmpFiles = cmpFiles.concat(added);
        renderCompareFileList();
        e.target.value = "";
        setCompareStatus(added.length + " file(s) loaded - comparing ...");
        await runCompareBatches();
        setCompareStatus("");
      } catch (err) {
        setCompareStatus("");
        showError("compare", err.message || "Could not read selected CSV files.");
      }
      e.target.value = "";
    });

    $("cmp-file-list").addEventListener("click", function (e) {
      const idx = e.target.getAttribute("data-rm");
      if (idx !== null) {
        cmpFiles.splice(Number(idx), 1);
        renderCompareFileList();
      }
    });

    $("btn-cmp-clear").addEventListener("click", function () {
      if (interactiveGraphs()) {
        window.G5Graphs.unmountWithin($("results-compare"));
      }
      cmpFiles = [];
      cmpRefKey = "";
      cmpRef = null;
      renderRefTable();
      $("cmp-ref-card").classList.add("hidden");
      renderCompareFileList();
      clearError("compare");
      setCompareStatus("");
      $("results-compare").classList.add("hidden");
    });

    $("btn-cmp-demo").addEventListener("click", async function () {
      clearError("compare");
      try {
        const a = await postJson("/api/sample", { sample: "sieve_pd01" });
        const b = await postJson("/api/sample", { sample: "sieve_reference" });
        cmpFiles = [
          { name: "PD01_sample.csv", text: a.csv_text },
          { name: "Reference_sample.csv", text: b.csv_text }
        ];
        renderCompareFileList();
        await runCompareBatches();
      } catch (err) {
        showError("compare", err.message || "Could not load sample files.");
      }
    });

    $("btn-cmp-run").addEventListener("click", runCompareBatches);
    $("cmp-ref").addEventListener("change", function (e) { setReference(e.target.value); });
    $("cmp-hist-grouped").addEventListener("click", function () { setCompareHistMode("grouped"); });
    $("cmp-hist-panels").addEventListener("click", function () { setCompareHistMode("panels"); });
    $("cmp-mode-combined").addEventListener("click", function () { setCompareDisplayMode("combined"); });
    $("cmp-mode-individual").addEventListener("click", function () { setCompareDisplayMode("individual"); });
    $("btn-cmp-zip").addEventListener("click", function () {
      if (cmpZipData) {
        saveBase64File(cmpZipData.b64, cmpZipData.name, "application/zip");
      }
    });
    $("btn-cmp-zip-custom").addEventListener("click", function () {
      if (cmpZipData && interactiveGraphs()) {
        downloadZipWithCustomGraphs(cmpZipData.b64, cmpZipData.name, allCompareGraphSpecs(), $("btn-cmp-zip-custom"));
      }
    });
    $("results-compare").addEventListener("click", function (e) {
      const btn = e.target.closest(".btn-dl");
      if (!btn) return;
      const group = cmpStore[btn.getAttribute("data-grp")];
      const chart = group ? group[Number(btn.getAttribute("data-idx"))] : null;
      if (chart) {
        saveBase64File(chart.png, chart.filename, "image/png");
      }
    });
  }

  /* -----------------------------------------------------------------------
   * BOOTSTRAP
   * --------------------------------------------------------------------- */
  document.addEventListener("DOMContentLoaded", function () {
    initTabs();
    if (window.G5Graphs) {
      window.G5Graphs.init();
    }

    // Tab 1: Sieve Analysis + Report Options
    initSieveReportOptions();
    $("sieve-csv-input").addEventListener("change", handleSieveCsvUpload);
    $("btn-load-pd01").addEventListener("click", function () { loadSieveSample("sieve_pd01"); });
    $("btn-load-ref").addEventListener("click", function () { loadSieveSample("sieve_reference"); });
    $("btn-add-sieve-row").addEventListener("click", addSieveRow);
    $("btn-calc-sieve").addEventListener("click", calculateSieve);

    // Tab 2: Multi-Batch Sieve Comparison
    initCompareTab();

    // Tab 3: Flowability Calculations (merged Carr & Hausner, angle of repose, orifice)
    initFlowabilityTab();

    // Quit button
    $("btn-quit").addEventListener("click", quitServer);

    // Load external experiment diagrams/photos from media/ subdirectory
    loadExperimentMedia();

    // Auto-load PD01 sieve sample for immediate one-click evaluation
    loadSieveSample("sieve_pd01");
  });
})();
