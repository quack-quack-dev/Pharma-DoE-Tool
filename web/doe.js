// ===== TAB 4: DESIGN OF EXPERIMENTS (STATISTICAL PLANNING OF TESTS) =====
// WHAT: Guides you through the planning in four steps: factors -> plan -> results -> interpretation.
// The calculations are in Python (powder_tool/doe/). This file collects inputs and shows results.
// USED BY: index.html (script at the end of the page). Works independently of app.js.
// MAIN FUNCTIONS: validateFactors(), createPlan(), buildGrid(), analyze(), renderResults().
/* =============================================================================
 * Group 5 — DoE tab (doe.js): step-by-step assistant, plan editor, analysis view
 * and DoE graphs. All statistics are computed in Python (/api/doe_design,
 * /api/doe_analyze). Interactive graphs use the locally served Plotly.js (vendor/);
 * without Plotly the Matplotlib PNGs from the server are shown instead.
 *
 * Assistant: 4 steps (factors -> plan -> results data -> interpretation). A step opens
 * only when the previous one is complete. Missing or wrong inputs are explained in a
 * pop-up that says WHAT is wrong, WHERE it is and HOW to fix it; the fields are marked.
 * ========================================================================== */
(function () {
  "use strict";

  var RESPONSES = [
    ["d10", "D10 [µm]"], ["d50", "D50 [µm]"], ["d90", "D90 [µm]"], ["span", "Span (D90 − D10) [µm]"],
    ["relative_span", "Relative span [−]"], ["carr", "Carr index [%]"], ["hausner", "Hausner ratio [−]"],
    ["aor", "Angle of repose [°]"]
  ];
  var DEFAULT_RESPONSES = ["d10", "d50", "d90"];
  var LETTERS = "ABCDE";
  var STEP_NAMES = { 1: "Factors", 2: "Plan", 3: "Results data", 4: "Interpretation" };
  var MAX_RUNS = 100;

  var INDEPENDENCE = "Factors must be adjustable independently of each other. Example of confounded factors: binder dissolved in the granulation liquid + L/S ratio as a factor - every change of L/S also changes the binder amount, so the two effects cannot be separated. Add the binder dry instead.";

  // ===== MEMORY OF THE DOE TAB =====
  // S (state) holds everything that applies at the moment: plan, results, analysis and finished steps.
  var S = { files: [], plan: null, planZip: null, analysis: null, current: null, terms: {}, ct: {}, source: "values", grid: null, transform: {}, optimize: null, overlay: null, example: null,
            contour: null, predict: null, lastDesc: null, done: { 1: false, 2: false, 3: false, 4: false }, active: 1,
            expertOpen: false, busy: false };

  function $(id) { return document.getElementById(id); }
  function esc(v) {
    return String(v == null ? "" : v).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }
  function fin(v) { return typeof v === "number" && isFinite(v); }
  function fmt(v, sig) {
    if (!fin(v)) return "—";
    if (v === 0) return "0";
    var a = Math.abs(v);
    if (a >= 1e6 || a < 1e-4) return v.toExponential(3);
    return String(+v.toPrecision(sig || 5));
  }
  function fmtP(p) {
    if (!fin(p)) return "—";
    return p < 0.0001 ? "< 0.0001" : p.toFixed(4);
  }
  // Turns text into a number; NaN means "not a valid number", null means "empty".
  /* Same rules as parse_finite_float() in Python: one decimal sign (point or comma), no thousand separators. */
  function num(v) {
    var t = String(v == null ? "" : v).trim();
    if (!t) return null;
    if (t.indexOf(",") >= 0 && t.indexOf(".") >= 0) return NaN;
    if ((t.match(/,/g) || []).length > 1 || (t.match(/\./g) || []).length > 1) return NaN;
    t = t.replace(",", ".");
    if (!/^[+-]?(\d+\.?\d*|\.\d+)(e[+-]?\d+)?$/i.test(t)) return NaN;
    var n = Number(t);
    return isFinite(n) ? n : NaN;
  }
  function isInt(v, lo, hi) { var n = num(v); return n !== null && !isNaN(n) && Math.floor(n) === n && n >= lo && n <= hi; }
  function setStatus(msg) { var el = $("status-doe"); el.textContent = msg; el.classList.toggle("hidden", !msg); }
  function showError(msg) { if (msg) showProblems("Something is not right", "", [{ msg: msg }]); }
  // Sends inputs to Python and waits for the answer (as in app.js).
  async function postJson(url, payload) {
    var resp = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload || {}) });
    var data;
    try { data = await resp.json(); } catch (_e) { throw new Error("Server returned an unreadable response (HTTP " + resp.status + ")."); }
    if (!data || data.ok === false) throw new Error((data && data.error) || ("Request failed (HTTP " + resp.status + ")."));
    return data;
  }
  function saveBlob(blob, name) {
    var url = URL.createObjectURL(blob), a = document.createElement("a");
    a.href = url; a.download = name; document.body.appendChild(a); a.click(); a.remove();
    setTimeout(function () { URL.revokeObjectURL(url); }, 1500);
  }
  function saveB64(b64, name, type) {
    var bin = atob(b64), bytes = new Uint8Array(bin.length);
    for (var i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    saveBlob(new Blob([bytes], { type: type }), name);
  }
  function plotly() { return typeof window.Plotly === "object" && typeof window.Plotly.newPlot === "function" && !window.__G5_PLOTLY_MISSING; }

  // ===== MESSAGE WINDOW AND RED MARKS =====
  /* ----------------------------------------------------------------------- *
   * Pop-up messages and field marking
   * ----------------------------------------------------------------------- */
  var modalFocus = null;
  function buildModal() {
    var wrap = document.createElement("div");
    wrap.id = "doe-modal";
    wrap.className = "g5w-overlay hidden";
    wrap.setAttribute("role", "dialog");
    wrap.setAttribute("aria-modal", "true");
    wrap.innerHTML = '<div class="g5w-modal" id="doe-modal-box"><h2 id="doe-modal-title"></h2><div id="doe-modal-body"></div>' +
      '<div class="action-bar" id="doe-modal-actions"></div></div>';
    document.body.appendChild(wrap);
    wrap.addEventListener("click", function (e) { if (e.target === wrap) closeModal(false); });
    document.addEventListener("keydown", function (e) { if (e.key === "Escape" && !wrap.classList.contains("hidden")) closeModal(false); });
  }
  function openModal(title, bodyHtml, buttons, info) {
    $("doe-modal-title").textContent = title;
    $("doe-modal-body").innerHTML = bodyHtml;
    $("doe-modal-box").classList.toggle("is-info", !!info);
    var bar = $("doe-modal-actions");
    bar.innerHTML = "";
    buttons.forEach(function (b, i) {
      var el = document.createElement("button");
      el.type = "button";
      el.className = "btn " + (b.primary ? "btn-primary" : "btn-secondary");
      el.textContent = b.label;
      el.addEventListener("click", function () { closeModal(true); if (b.action) b.action(); });
      bar.appendChild(el);
      if (i === buttons.length - 1) setTimeout(function () { el.focus(); }, 30);
    });
    $("doe-modal").classList.remove("hidden");
  }
  function closeModal(viaButton) {
    $("doe-modal").classList.add("hidden");
    if (!viaButton && modalFocus) { var f = modalFocus; modalFocus = null; f(); }
  }
  function clearMarks(scope) {
    (scope || document).querySelectorAll("#panel-doe .g5w-bad").forEach(function (el) { el.classList.remove("g5w-bad"); });
    (scope || document).querySelectorAll("#panel-doe .g5w-fieldmsg").forEach(function (el) { el.remove(); });
  }
  function unmark(el) {
    if (!el || !el.classList || !el.classList.contains("g5w-bad")) return;
    el.classList.remove("g5w-bad");
    var n = el.nextElementSibling;
    if (n && n.classList.contains("g5w-fieldmsg")) n.remove();
  }
  function markField(el, shortMsg) {
    if (!el) return;
    var det = el.closest("details");
    if (det) det.open = true;
    el.classList.add("g5w-bad");
    var n = el.nextElementSibling;
    if (!(n && n.classList.contains("g5w-fieldmsg")) && shortMsg) {
      var m = document.createElement("span");
      m.className = "g5w-fieldmsg";
      m.textContent = shortMsg;
      el.insertAdjacentElement("afterend", m);
    }
  }
  function goToField(el) {
    if (!el) return;
    var step = el.closest(".g5w-step");
    if (step) setActive(+step.getAttribute("data-step"), true);
    el.scrollIntoView({ block: "center", behavior: "smooth" });
    if (typeof el.focus === "function") setTimeout(function () { try { el.focus({ preventScroll: true }); } catch (_e) { el.focus(); } }, 250);
  }
  // INPUT: list of problems. IN THE APP: window with what / where / how to fix; fields are marked.
  /* problems: [{msg, where, fix, el, short}] */
  function showProblems(title, intro, problems, info) {
    clearMarks();
    problems.forEach(function (p) {
      if (p.el) markField(p.el, p.short || "");
      (p.all || []).forEach(function (el) { if (el) el.classList.add("g5w-bad"); });
    });
    var first = problems.filter(function (p) { return p.el; })[0];
    var body = (intro ? "<p>" + intro + "</p>" : "") + "<ol>" + problems.map(function (p) {
      return "<li><b>" + esc(p.msg) + "</b>" + (p.where ? '<span class="g5w-where">Where: ' + esc(p.where) + "</span>" : "") +
        (p.fix ? '<span class="g5w-fix">What to do: ' + esc(p.fix) + "</span>" : "") + "</li>";
    }).join("") + "</ol>" + (first ? '<p class="field-hint">The fields are marked in red. They return to normal as soon as you change them.</p>' : "");
    modalFocus = first ? function () { goToField(first.el); } : null;
    var buttons = first ? [{ label: "Close", action: null }, { label: "Go to the field", primary: true, action: function () { goToField(first.el); } }]
                        : [{ label: "OK", primary: true }];
    openModal(title, body, buttons, info);
  }
  function showInfo(title, html) { modalFocus = null; openModal(title, html, [{ label: "OK", primary: true }], true); }
  function confirmBox(title, html, yesLabel, onYes) {
    modalFocus = null;
    openModal(title, html, [{ label: "Cancel" }, { label: yesLabel, primary: true, action: onYes }], true);
  }

  // ===== ASSISTANT: WHICH STEP IS OPEN? =====
  // OUTPUT: true when all previous steps are finished.
  /* ----------------------------------------------------------------------- *
   * Steps (wizard)
   * ----------------------------------------------------------------------- */
  function unlocked(n) { for (var i = 1; i < n; i++) { if (!S.done[i]) return false; } return true; }
  function refreshSteps() {
    for (var n = 1; n <= 4; n++) {
      var card = $("doe-step-" + n), li = document.querySelector('#doe-stepper li[data-step="' + n + '"]');
      var locked = !unlocked(n);
      card.classList.toggle("is-locked", locked);
      card.classList.toggle("is-done", !!S.done[n]);
      card.classList.toggle("is-active", S.active === n && !locked);
      card.querySelector(".g5w-lockmsg").textContent = locked
        ? "This step opens when step " + firstOpen() + " (" + STEP_NAMES[firstOpen()] + ") is complete." : "";
      li.classList.toggle("is-locked", locked);
      li.classList.toggle("is-done", !!S.done[n]);
      li.classList.toggle("is-active", S.active === n && !locked);
    }
  }
  function firstOpen() { for (var i = 1; i <= 4; i++) { if (!S.done[i]) return i; } return 4; }
  function setActive(n, noScroll) {
    if (!unlocked(n)) return;
    S.active = n;
    refreshSteps();
    if (!noScroll) $("doe-step-" + n).scrollIntoView({ block: "start", behavior: "smooth" });
  }
  // If you change something in an early step, later steps are no longer valid and are locked.
  function invalidateFrom(n, why) {
    var changed = false;
    for (var i = n; i <= 4; i++) { if (S.done[i]) changed = true; S.done[i] = false; }
    if (n <= 2 && S.plan) {
      S.plan = null; S.planZip = null; changed = true;
      $("doe-plan-block").classList.add("hidden");
    }
    if (changed && why) setStatus(why);
    if (S.active > n) S.active = n;
    refreshSteps();
  }
  function explainLocked(target) {
    var k = firstOpen();
    var problems;
    if (k === 1) problems = validateFactors();
    else if (k === 2) problems = validatePlanSettings(true);
    else problems = validateData();
    var intro = "Step " + target + " (" + STEP_NAMES[target] + ") opens after step " + k + " (" + STEP_NAMES[k] + ").";
    if (!problems.length) {
      var btn = k === 1 ? "Next: Choose the plan" : k === 2 ? "Create plan" : "Analyze results";
      problems = [{ msg: "Step " + k + " is filled in but not confirmed yet.", where: "Step " + k + " (" + STEP_NAMES[k] + ")",
                    fix: "Click the button '" + btn + "' at the end of step " + k + ".", el: k === 1 ? $("btn-doe-step1") : k === 2 ? $("btn-doe-plan") : $("btn-doe-analyze") }];
    }
    showProblems("Step " + k + " is not complete yet", intro, problems, true);
  }

  // ===== STEP 1: ENTER AND CHECK THE FACTORS =====
  /* ----------------------------------------------------------------------- *
   * Step 1: factor editor + checks
   * ----------------------------------------------------------------------- */
  function factorRowHtml(f, i) {
    var cat = f.type === "categorical";
    var lv = f.levels || [f.low, f.high];
    return '<tr data-i="' + i + '"><td><span class="stage-tag">' + LETTERS[i] + "</span></td>" +
      '<td><input type="text" data-k="name" value="' + esc(f.name) + '" placeholder="e.g. Water amount"></td>' +
      '<td><input type="text" data-k="unit" value="' + esc(f.unit) + '" placeholder="e.g. g" style="min-width:70px"></td>' +
      '<td><select data-k="type"><option value="numeric"' + (cat ? "" : " selected") + '>numeric</option><option value="categorical"' + (cat ? " selected" : "") + ">categorical</option></select></td>" +
      '<td><input type="text" data-k="low" value="' + esc(cat ? lv[0] : f.low) + '" placeholder="' + (cat ? "variant 1, e.g. PVP" : "e.g. 90") + '"></td>' +
      '<td><input type="text" data-k="mid" value="' + esc(cat ? "" : f.mid) + '"' + (cat ? " disabled" : "") + ' placeholder="' + (cat ? "none" : "optional") + '"></td>' +
      '<td><input type="text" data-k="high" value="' + esc(cat ? lv[1] : f.high) + '" placeholder="' + (cat ? "variant 2, e.g. HPMC" : "e.g. 110") + '"></td>' +
      '<td class="col-action"><button type="button" class="btn-row-remove" data-rm="' + i + '">Remove</button></td></tr>';
  }
  // OUTPUT: list of factors from the table (name, unit, type, low, middle, high).
  function readFactors() {
    var out = [];
    $("doe-factor-body").querySelectorAll("tr").forEach(function (tr) {
      var g = function (k) { var el = tr.querySelector('[data-k="' + k + '"]'); return el ? el.value.trim() : ""; };
      var f = { name: g("name"), unit: g("unit"), type: g("type") };
      if (f.type === "categorical") f.levels = [g("low"), g("high")];
      else { f.low = g("low"); f.high = g("high"); if (g("mid")) f.mid = g("mid"); }
      out.push(f);
    });
    return out;
  }
  function renderFactors(list) {
    $("doe-factor-body").innerHTML = list.map(factorRowHtml).join("");
    $("btn-doe-add-factor").disabled = list.length >= 5;
    updateRunCount();
  }
  function cell(i, k) { return document.querySelector('#doe-factor-body tr[data-i="' + i + '"] [data-k="' + k + '"]'); }

  // OUTPUT: list of the mistakes found, e.g. "low" larger than "high". Empty = everything is fine.
  // Python checks the same rules again in doe_validate_factors().
  function validateFactors() {
    var fs = readFactors(), P = [], seen = {};
    if (fs.length < 2) P.push({ msg: "A DoE needs at least 2 factors (you have " + fs.length + ").", where: "Step 1 › factor table", fix: "Click '+ Add factor' and fill in the new row.", el: $("btn-doe-add-factor") });
    if (fs.length > 5) P.push({ msg: "At most 5 factors are possible.", where: "Step 1 › factor table", fix: "Remove the factors you need least." });
    fs.forEach(function (f, i) {
      var L = LETTERS[i], row = "Step 1 › factor table › row " + L;
      var label = f.name ? "Factor " + L + " (" + f.name + ")" : "Factor " + L;
      if (!f.name) P.push({ msg: "Factor " + L + " has no name.", where: row + " › column Name", fix: "Type a short name, e.g. 'Water amount'.", el: cell(i, "name"), short: "Name missing" });
      else if (f.name.length > 40 || /[,;"\t]/.test(f.name)) P.push({ msg: label + ": the name is too long or contains , ; or \".", where: row + " › column Name", fix: "Use at most 40 characters without commas, semicolons or quotes.", el: cell(i, "name"), short: "Invalid name" });
      else if (seen[f.name.toLowerCase()]) P.push({ msg: "The name '" + f.name + "' is used twice (rows " + seen[f.name.toLowerCase()] + " and " + L + ").", where: row + " › column Name", fix: "Give every factor its own name.", el: cell(i, "name"), short: "Duplicate name" });
      if (f.name) seen[f.name.toLowerCase()] = L;
      if (f.type === "categorical") {
        var a = f.levels[0], b = f.levels[1];
        if (!a) P.push({ msg: label + ": the first variant is missing.", where: row + " › column Low", fix: "Enter the first variant, e.g. 'PVP'.", el: cell(i, "low"), short: "Variant missing" });
        if (!b) P.push({ msg: label + ": the second variant is missing.", where: row + " › column High", fix: "Enter the second variant, e.g. 'HPMC'.", el: cell(i, "high"), short: "Variant missing" });
        if (a && b && a.toLowerCase() === b.toLowerCase()) P.push({ msg: label + ": both variants are the same.", where: row, fix: "A categorical factor compares two different variants.", el: cell(i, "high"), short: "Must differ" });
        [a, b].forEach(function (v, j) { if (v && (/[,;"]/.test(v) || v.length > 40)) P.push({ msg: label + ": variant '" + v + "' is too long or contains , ; or \".", where: row, fix: "Use a short text without commas, semicolons or quotes.", el: cell(i, j ? "high" : "low"), short: "Invalid text" }); });
        return;
      }
      var lo = num(f.low), hi = num(f.high);
      if (lo === null) P.push({ msg: label + ": the low value is missing.", where: row + " › column Low (−1)", fix: "Enter the lowest value you want to test, e.g. 90.", el: cell(i, "low"), short: "Low value missing" });
      else if (isNaN(lo)) P.push({ msg: label + ": '" + f.low + "' is not a number.", where: row + " › column Low (−1)", fix: "Enter only a number (decimal point or comma, no units).", el: cell(i, "low"), short: "Not a number" });
      if (hi === null) P.push({ msg: label + ": the high value is missing.", where: row + " › column High (+1)", fix: "Enter the highest value you want to test, e.g. 110.", el: cell(i, "high"), short: "High value missing" });
      else if (isNaN(hi)) P.push({ msg: label + ": '" + f.high + "' is not a number.", where: row + " › column High (+1)", fix: "Enter only a number (decimal point or comma, no units).", el: cell(i, "high"), short: "Not a number" });
      if (fin(lo) && fin(hi) && !(lo < hi)) P.push({ msg: label + ": the low value (" + f.low + ") must be smaller than the high value (" + f.high + ").", where: row, fix: "Swap the two values or correct one of them.", el: cell(i, "high"), short: "Must be > low" });
      if (f.mid) {
        var m = num(f.mid);
        if (isNaN(m)) P.push({ msg: label + ": the middle value '" + f.mid + "' is not a number.", where: row + " › column Middle (0)", fix: "Enter a number or leave it empty (= halfway).", el: cell(i, "mid"), short: "Not a number" });
        else if (fin(lo) && fin(hi) && !(lo < m && m < hi)) P.push({ msg: label + ": the middle value must lie between low and high.", where: row + " › column Middle (0)", fix: "Enter a value between " + f.low + " and " + f.high + " or leave it empty.", el: cell(i, "mid"), short: "Between low and high" });
      }
    });
    return P;
  }
  function step1Next() {
    var P = validateFactors();
    if (P.length) { showProblems("Please check the factors", "Step 1 cannot be completed yet:", P); return; }
    clearMarks($("doe-step-1"));
    S.done[1] = true;
    setStatus("");
    setActive(2);
  }

  // ===== STEP 2: SET UP AND CREATE THE PLAN =====
  // OUTPUT: complete description of the plan that is sent to Python.
  /* ----------------------------------------------------------------------- *
   * Step 2: plan settings, run count, plan creation
   * ----------------------------------------------------------------------- */
  function readDesc() {
    return {
      factors: readFactors(),
      design_type: $("doe-type").value,
      center_points: $("doe-center").value.trim(),
      replicates: $("doe-reps").value.trim(),
      randomize: $("doe-randomize").checked,
      seed: $("doe-seed").value.trim(),
      responses: RESPONSES.map(function (r) { return r[0]; }).filter(function (k) { var el = $("doe-r-" + k); return el && el.checked; }),
      model: { main: $("doe-m-main").checked, two_way: $("doe-m-two").checked, higher: $("doe-m-higher").checked, quadratic: $("doe-m-quad").checked },
      constant_conditions: $("doe-constant").value
    };
  }
  function writeDesc(d) {
    renderFactors((d.factors || []).map(function (f) {
      var c = Object.assign({}, f);
      if (c.type === "categorical" && !c.levels) c.levels = [c.low, c.high];
      return c;
    }));
    $("doe-type").value = d.design_type === "3k" ? "3k" : "2k";
    $("doe-center").value = d.center_points != null ? d.center_points : 3;
    $("doe-reps").value = d.replicates != null ? d.replicates : 1;
    $("doe-randomize").checked = d.randomize !== false;
    $("doe-seed").value = d.seed != null ? d.seed : "";
    var resp = d.responses && d.responses.length ? d.responses : DEFAULT_RESPONSES;
    RESPONSES.forEach(function (r) { var el = $("doe-r-" + r[0]); if (el) el.checked = resp.indexOf(r[0]) >= 0; });
    var m = d.model || {};
    $("doe-m-main").checked = m.main !== false; $("doe-m-two").checked = m.two_way !== false;
    $("doe-m-higher").checked = !!m.higher; $("doe-m-quad").checked = !!m.quadratic;
    $("doe-constant").value = d.constant_conditions || "";
    syncType(true);
  }
  function syncType(keepQuad) {
    var is3 = $("doe-type").value === "3k";
    $("doe-m-quad").disabled = !is3;
    if (!is3) $("doe-m-quad").checked = false;
    else if (!keepQuad) $("doe-m-quad").checked = true;
    updateRunCount();
  }
  // FORMULA: runs = 2^k or 3^k · replicates + center points (preview before the plan is created).
  function runCount() {
    var fs = readFactors(), is3 = $("doe-type").value === "3k";
    var base = 1, nCat = 0, nNum = 0;
    fs.forEach(function (f) { if (f.type === "categorical") { base *= 2; nCat++; } else { base *= is3 ? 3 : 2; nNum++; } });
    var reps = isInt($("doe-reps").value, 1, 3) ? num($("doe-reps").value) : 1;
    var cp = isInt($("doe-center").value, 0, 5) ? num($("doe-center").value) : 0;
    var cps = nNum ? cp * Math.pow(2, nCat) : 0;
    return { n: base * reps + cps, base: base, reps: reps, cps: cps, cp: cp, nCat: nCat, nNum: nNum, is3: is3 };
  }
  function updateRunCount() {
    var r = runCount();
    $("doe-run-count").innerHTML = "This plan needs <strong>" + r.n + " runs</strong> = " + r.base + " " + (r.is3 ? "grid" : "corner") + " point(s) × " + r.reps + " replicate(s) + " + r.cps + " center point(s)" +
      (r.nCat && r.cp ? " (" + r.cp + " per category combination)" : "") + "." + (r.n > 32 && r.n <= MAX_RUNS ? " That is a lot of laboratory work." : "") + (r.n > MAX_RUNS ? " <b>Too many – the maximum is " + MAX_RUNS + ".</b>" : "");
  }
  function validatePlanSettings(withFactors) {
    var P = withFactors ? validateFactors() : [];
    var c = $("doe-center").value, r = $("doe-reps").value, s = $("doe-seed").value.trim();
    if (!isInt(c, 0, 5)) P.push({ msg: "Center points must be a whole number from 0 to 5 (you entered '" + c + "').", where: "Step 2 › Center points", fix: "Enter e.g. 3 (recommended).", el: $("doe-center"), short: "0 to 5" });
    if (!isInt(r, 1, 3)) P.push({ msg: "Replicates must be a whole number from 1 to 3 (you entered '" + r + "').", where: "Step 2 › Replicates", fix: "Enter 1 if every corner run is done once.", el: $("doe-reps"), short: "1 to 3" });
    if (s && !isInt(s, 0, 4294967295)) P.push({ msg: "The random seed must be a whole number ≥ 0 or empty.", where: "Step 2 › Advanced options › Random seed", fix: "Leave it empty – the tool then picks one and shows it.", el: $("doe-seed"), short: "Whole number or empty" });
    var fs = readFactors();
    if ($("doe-type").value === "3k" && fs.filter(function (f) { return f.type !== "categorical"; }).length < 2)
      P.push({ msg: "A 3^k plan needs at least two numeric factors.", where: "Step 2 › Design type", fix: "Choose 2^k, or make at least two factors numeric in step 1.", el: $("doe-type"), short: "Needs 2 numeric factors" });
    var rc = runCount();
    if (rc.n > MAX_RUNS) P.push({ msg: "The plan would need " + rc.n + " runs; the maximum is " + MAX_RUNS + ".", where: "Step 2", fix: "Use 2^k instead of 3^k, fewer replicates, fewer center points or fewer factors.", el: $("doe-type"), short: "Too many runs" });
    return P;
  }

  // ===== BUTTON "CREATE PLAN" =====
  // FLOW: check the inputs -> /api/doe_design -> show the plan table -> open step 3.
  async function createPlan(quiet) {
    var P = validatePlanSettings(true);
    if (P.length) { showProblems("The plan cannot be created yet", "Please correct the following:", P); return false; }
    clearMarks($("doe-step-2"));
    var btn = $("btn-doe-plan");
    btn.disabled = true;
    try {
      var desc = readDesc();
      var data = await postJson("/api/doe_design", desc);
      $("doe-seed").value = data.seed;
      desc.seed = String(data.seed);
      S.lastDesc = desc;
      S.plan = data;
      var dropped = buildGrid();
      S.planZip = { b64: data.zip, name: data.zip_name };
      $("doe-plan-head").innerHTML = "<tr>" + data.table_header.map(function (h) { return "<th>" + esc(h) + "</th>"; }).join("") + "</tr>";
      $("doe-plan-body").innerHTML = data.table_rows.map(function (r) {
        return "<tr" + (r[2] === "center" ? ' class="doe-center-row"' : "") + ">" + r.map(function (c) { return "<td>" + esc(typeof c === "number" ? fmt(c, 8) : c) + "</td>"; }).join("") + "</tr>";
      }).join("");
      $("doe-plan-notes").innerHTML = (data.notes || []).map(function (n) { return '<div class="alert alert-info">' + esc(n) + "</div>"; }).join("");
      $("doe-plan-block").classList.remove("hidden");
      S.done[1] = true; S.done[2] = true;
      S.done[3] = false; S.done[4] = false;
      refreshSteps();
      if (!quiet) setStatus("Plan created: " + data.n_runs + " runs (seed " + data.seed + "). Carry out the runs in run order, then enter the results in step 3." +
        (dropped ? " Attention: the values of " + dropped + " earlier run(s) do not fit the new plan and were removed." : ""));
      return true;
    } catch (err) {
      showProblems("The plan could not be created", "", [explainServerError(err.message || "Plan could not be created.", 2)]);
      return false;
    } finally {
      btn.disabled = false;
    }
  }
  function step2Next() {
    if (!S.plan) { explainLocked(3); return; }
    setActive(3);
  }

  function savePlanJson() {
    var d = readDesc();
    d.schema = "g5-doe-plan"; d.version = 1;
    saveBlob(new Blob([JSON.stringify(d, null, 2)], { type: "application/json" }), "doe_plan_config.json");
  }
  function loadPlanJson(e) {
    var file = e.target.files && e.target.files[0];
    e.target.value = "";
    if (!file) return;
    var reader = new FileReader();
    reader.onload = function () {
      try {
        var d = JSON.parse(String(reader.result || ""));
        if (!d || !Array.isArray(d.factors)) throw new Error("This file is not a DoE plan configuration (no 'factors').");
        resetAll(true);
        writeDesc(d);
        setActive(1);
        setStatus("Plan configuration loaded. Check step 1, click 'Next', then 'Create plan' – the same seed gives the identical plan.");
      } catch (err) {
        showProblems("The file could not be loaded", "", [{ msg: err.message, where: "Step 2 › Advanced options › Load plan configuration", fix: "Choose a doe_plan_config.json file that was saved with this tool." }]);
      }
    };
    reader.readAsText(file);
  }

  // ===== STEP 3: ENTER THE RESULTS =====
  /* ----------------------------------------------------------------------- *
   * Step 3: results data + checks
   * S.grid holds everything typed into the two tables (results / sieve weights). Every row
   * belongs to one planned run, so sorting never mixes up values and runs.
   * ----------------------------------------------------------------------- */
  var DEFAULT_MESH = ["1600", "1400", "1000", "800", "630", "400", "315", "125", "0"];
  var FLOW_COLS = ["powder_mass_g", "v0_ml", "vf_ml", "aor_height_mm", "aor_diameter_mm", "aor_base_height_mm"];
  var FLOW_NAMES = ["Powder mass [g]", "V0 [mL]", "Vf [mL]", "Total height [mm]", "Cone diameter [mm]", "Base height [mm], optional"];
  var RUN_COLS = ["run", "run order", "run_order", "doe_run_order"];
  var IGNORED_COLS = ["replicate", "std order", "std_order"];

  // Chooses the way of input: finished values, sieve weights or CSV files.
  function setSource(src) {
    S.source = src;
    ["values", "sieve", "csv"].forEach(function (k) {
      $("doe-src-" + k).classList.toggle("active", src === k);
      $("doe-" + k + "-box").classList.toggle("hidden", src !== k);
    });
    $("doe-grid-tools").classList.toggle("hidden", src === "csv");
    $("doe-sieve-opts").classList.toggle("hidden", src === "values");
    $("doe-allow-field").classList.toggle("hidden", src !== "csv");
    renderGrid();
  }
  function planFactors() { return S.plan ? S.plan.factors : []; }
  function sameSetting(f, a, b) {
    if (f.type === "categorical") return String(a).trim().toLowerCase() === String(b).trim().toLowerCase();
    var x = num(a), y = num(b);
    return fin(x) && fin(y) && Math.abs(x - y) <= 1e-4 * f.half;
  }
  function sameRow(a, b) { return planFactors().every(function (f, i) { return sameSetting(f, a[i], b[i]); }); }
  function rowHasData(r) { return r.vals.concat(r.full, r.extra).some(function (v) { return String(v || "").trim(); }); }
  function emptyList(n) { var o = []; while (o.length < n) o.push(""); return o; }

  // Builds the input table that matches the plan. Values already typed stay with their run.
  /* New table from the plan; values that were already typed stay with the run that has the same settings. */
  function buildGrid() {
    var old = S.grid, g = old || { results: ["Result 1"], mesh: DEFAULT_MESH.slice(), empty: emptyList(DEFAULT_MESH.length), sort: "run", powderOnly: false, flow: false };
    var pool = old ? old.rows.filter(rowHasData) : [];
    g.rows = S.plan.runs.map(function (r) {
      return { run: r.run_order, std: r.std_order, coded: r.coded, center: r.point_type === "center", rep: r.replicate, real: r.real.map(String),
               vals: emptyList(g.results.length), full: emptyList(g.mesh.length), extra: emptyList(FLOW_COLS.length) };
    });
    function take(row, needRun) {
      for (var i = 0; i < pool.length; i++) {
        if (pool[i].real.length === row.real.length && (!needRun || pool[i].run === row.run) && sameRow(pool[i].real, row.real)) {
          var p = pool.splice(i, 1)[0];
          row.vals = p.vals; row.full = p.full; row.extra = p.extra; row.taken = true;
          return;
        }
      }
    }
    if (!g.sortChosen) g.sort = S.plan.runs.some(function (r) { return r.replicate > 1; }) ? "wide" : "run";
    g.rows.forEach(function (r) { take(r, true); });
    g.rows.forEach(function (r) { if (!r.taken) take(r, false); delete r.taken; });
    S.grid = g;
    renderGrid();
    return pool.length;
  }
  /* Extra literature rows (no planned run) exist only in the results table. */
  function inTable(i) { return S.source !== "sieve" || S.grid.rows[i].run != null; }
  function orderedRows() {
    var idx = S.grid.rows.map(function (_r, i) { return i; }).filter(inTable);
    if (S.grid.sort === "run") return idx;
    return idx.sort(function (a, b) {
      var x = S.grid.rows[a], y = S.grid.rows[b];
      if (x.center !== y.center) return x.center ? 1 : -1;
      for (var k = x.real.length - 1; k >= 0; k--) { if (x.coded[k] !== y.coded[k]) return x.coded[k] - y.coded[k]; }
      return x.std - y.std;
    });
  }
  /* "Replicates side by side": one table row per setting, one cell per repetition (only for finished results). */
  function isWide() { return S.grid.sort === "wide" && S.source === "values"; }
  function settingGroups() {
    var out = [], by = {};
    orderedRows().forEach(function (i) {
      var r = S.grid.rows[i], key = r.real.join("|");
      if (!by[key]) { by[key] = { real: r.real, center: r.center, idx: [] }; out.push(by[key]); }
      by[key].idx.push(i);
    });
    return out;
  }
  function groupWidth(groups) { return Math.max.apply(null, groups.map(function (x) { return x.idx.length; })); }
  function gridInput(kind, row, col, val, label) {
    return '<input type="text" inputmode="decimal" autocomplete="off" data-g="' + kind + '" data-r="' + row + '" data-c="' + col + '" value="' + esc(val) + '" aria-label="' + esc(label) + '">';
  }
  function repName(r) { return r.center ? "center" : r.rep == null ? "–" : String(r.rep); }
  function sieveName(m) { return num(m) === 0 ? "Pan" : m + " µm"; }

  // Draws the input table.
  function renderGrid() {
    var ready = S.grid && S.plan && S.grid.rows.length;
    $("doe-grid-values").innerHTML = ""; $("doe-grid-sieve").innerHTML = "";
    if (!ready || S.source === "csv") return;
    var g = S.grid, fs = planFactors(), sieve = S.source === "sieve", html = "", prev = null;
    $("doe-sort-wide").disabled = $("doe-sort-wide").hidden = sieve;
    $("doe-grid-sort").value = sieve && g.sort === "wide" ? "group" : g.sort;
    $("doe-powder-only").checked = g.powderOnly;
    $("doe-flow-cols").checked = g.flow;
    $("doe-mesh-list").value = g.mesh.join("; ");
    if (isWide()) { renderWide(); return; }
    html += '<thead><tr><th class="doe-g-run">Run</th><th title="Which repetition of the same settings this run is">Replicate</th>' + fs.map(function (f) { return "<th>" + esc(f.name + (f.unit ? " [" + f.unit + "]" : "")) + "</th>"; }).join("");
    if (sieve) {
      html += g.mesh.map(function (m) { return '<th class="doe-g-in">' + esc(sieveName(m)) + "</th>"; }).join("") +
        '<th title="Sum of the powder on all sieves – should be close to the mass you started with">Powder total [g]</th>' +
        (g.flow ? FLOW_NAMES.map(function (n) { return '<th class="doe-g-in">' + esc(n) + "</th>"; }).join("") : "");
    } else {
      html += g.results.map(function (_n, c) { return resultHead(c, ""); }).join("");
    }
    html += "</tr></thead><tbody>";
    if (sieve && !g.powderOnly) {
      html += '<tr class="doe-g-empty"><td class="doe-g-run" colspan="' + (2 + fs.length) + '">Empty sieve [g] <span class="field-hint">(enter once, used for all runs)</span></td>' +
        g.mesh.map(function (m, c) { return "<td>" + gridInput("empty", 0, c, g.empty[c], "Empty sieve " + sieveName(m)) + "</td>"; }).join("") + "<td></td>" +
        (g.flow ? '<td colspan="' + FLOW_COLS.length + '"></td>' : "") + "</tr>";
    }
    orderedRows().forEach(function (i) {
      var r = g.rows[i], key = r.real.join("|"), name = "Run " + r.run, cls = [];
      if (r.center) cls.push("doe-center-row");
      if (g.sort !== "run" && prev !== null && key !== prev) cls.push("doe-g-sep");
      prev = key;
      html += '<tr class="' + cls.join(" ") + '"><td class="doe-g-run">' + (r.run == null ? "–" : r.run) + '</td><td class="doe-g-set">' + esc(repName(r)) + "</td>" + r.real.map(function (v) { return '<td class="doe-g-set">' + esc(v) + "</td>"; }).join("");
      if (sieve) {
        html += g.mesh.map(function (m, c) { return "<td>" + gridInput("full", i, c, r.full[c], name + ", " + sieveName(m)) + "</td>"; }).join("") +
          '<td class="doe-g-sum" data-sum="' + i + '"></td>' +
          (g.flow ? FLOW_NAMES.map(function (n, c) { return "<td>" + gridInput("extra", i, c, r.extra[c], name + ", " + n) + "</td>"; }).join("") : "");
      } else {
        html += g.results.map(function (n, c) { return "<td>" + gridInput("vals", i, c, r.vals[c], name + ", " + n) + "</td>"; }).join("");
      }
      html += "</tr>";
    });
    $(sieve ? "doe-grid-sieve" : "doe-grid-values").innerHTML = '<div class="table-scroll doe-g-scroll"><table class="data-table editable-table doe-grid">' + html + "</tbody></table></div>";
    updateGridInfo();
  }
  function resultHead(c, attr) {
    var g = S.grid, n = g.results[c];
    return '<th class="doe-g-in"' + attr + '><input type="text" class="doe-g-name" list="doe-result-names" data-name="' + c + '" value="' + esc(n) + '" aria-label="Name of result column ' + (c + 1) + '" title="Click to rename">' +
      (g.results.length > 1 ? '<button type="button" class="doe-g-del" data-delcol="' + c + '" title="Remove this result" aria-label="Remove result ' + esc(n) + '">&times;</button>' : "") + "</th>";
  }
  function renderWide() {
    var g = S.grid, groups = settingGroups(), w = groupWidth(groups), k, html = "<thead><tr>";
    html += planFactors().map(function (f) { return '<th rowspan="2">' + esc(f.name + (f.unit ? " [" + f.unit + "]" : "")) + "</th>"; }).join("") +
      g.results.map(function (_n, c) { return resultHead(c, ' colspan="' + w + '"'); }).join("") + "</tr><tr>";
    g.results.forEach(function () { for (k = 1; k <= w; k++) html += '<th class="' + (k === 1 ? "doe-g-first" : "") + '">Replicate ' + k + "</th>"; });
    html += "</tr></thead><tbody>";
    groups.forEach(function (gr, p) {
      html += "<tr" + (gr.center ? ' class="doe-center-row" title="Center point"' : "") + ">" + gr.real.map(function (v) { return '<td class="doe-g-set">' + esc(v) + "</td>"; }).join("");
      g.results.forEach(function (n, c) {
        for (k = 0; k < w; k++) {
          var i = gr.idx[k], r = g.rows[i];
          html += '<td class="' + (k ? "" : "doe-g-first") + '">' + (r ? gridInput("vals", i, c, r.vals[c], n + ", " + gr.real.join(" / ") + ", replicate " + (k + 1)).replace("<input ", '<input data-wr="' + p + '" data-wc="' + (c * w + k) + '" ') +
            (r.run == null ? "" : '<span class="doe-g-runno">Run ' + r.run + "</span>") : "") + "</td>";
        }
      });
      html += "</tr>";
    });
    $("doe-grid-values").innerHTML = '<div class="table-scroll doe-g-scroll"><table class="data-table editable-table doe-grid doe-g-wide">' + html + "</tbody></table></div>";
    updateGridInfo();
  }
  function emptyMass(c) { return S.grid.powderOnly ? 0 : num(S.grid.empty[c]); }
  function updateGridInfo() {
    var g = S.grid, sieve = S.source === "sieve";
    if (!g) return;
    var shown = g.rows.filter(function (_r, i) { return inTable(i); });
    var full = shown.filter(function (r) { return (sieve ? r.full : r.vals).every(function (v) { return String(v).trim(); }); }).length;
    $("doe-grid-count").textContent = full + " of " + shown.length + " runs filled in";
    if (sieve) document.querySelectorAll("#doe-grid-sieve [data-sum]").forEach(function (td) {
      var r = g.rows[+td.getAttribute("data-sum")], sum = 0, ok = true;
      r.full.forEach(function (v, c) { var a = num(v), e = emptyMass(c); if (fin(a) && fin(e)) sum += a - e; else ok = false; });
      td.textContent = ok ? sum.toFixed(2) : "–";
    });
  }
  function gridSet(kind, r, c, v) {
    var g = S.grid;
    if (kind === "empty") { if (c < g.mesh.length) g.empty[c] = v; return; }
    if (g.rows[r]) g.rows[r][kind][c] = v;
  }
  function onGridInput(e) {
    var t = e.target;
    if (t.hasAttribute("data-name")) S.grid.results[+t.getAttribute("data-name")] = t.value;
    else if (t.hasAttribute("data-g")) gridSet(t.getAttribute("data-g"), +t.getAttribute("data-r"), +t.getAttribute("data-c"), t.value);
    else return;
    unmark(t);
    updateGridInfo();
    dataChanged();
  }
  function onGridKey(e) {
    var t = e.target, d = (e.key === "Enter" || e.key === "ArrowDown") ? 1 : e.key === "ArrowUp" ? -1 : 0;
    if (!d || !t.hasAttribute("data-g")) return;
    e.preventDefault();
    var kind = t.getAttribute("data-g"), c = t.getAttribute("data-c"), wc = t.getAttribute("data-wc");
    var col = wc !== null ? Array.prototype.slice.call(t.closest("table").querySelectorAll('[data-wc="' + wc + '"]')) : Array.prototype.slice.call(t.closest("table").querySelectorAll('input[data-c="' + c + '"]')).filter(function (x) {
      var k = x.getAttribute("data-g"); return k === kind || (kind !== "extra" && k !== "extra");
    });
    var next = col[col.indexOf(t) + d];
    if (next) { next.focus(); next.select(); }
  }
  // Allows whole areas to be pasted from Excel.
  /* Paste a block copied from Excel: starts at the clicked cell. A complete table (with the factor names) is assigned by its settings. */
  function onGridPaste(e) {
    var t = e.target;
    if (!t.hasAttribute || !t.hasAttribute("data-g")) return;
    var text = (e.clipboardData || window.clipboardData).getData("text").replace(/\r\n?/g, "\n").replace(/\n+$/, "");
    if (!/[\t\n]/.test(text)) return;
    e.preventDefault();
    if (looksLikeTable(text)) { importTable(text, "the pasted table"); return; }
    if (t.hasAttribute("data-wc")) { pasteWide(t, text); return; }
    var g = S.grid, kind = t.getAttribute("data-g"), c0 = +t.getAttribute("data-c"), order = orderedRows(), lost = 0, n = 0;
    var pos = kind === "empty" ? -1 : order.indexOf(+t.getAttribute("data-r"));
    text.split("\n").forEach(function (line, i) {
      var p = pos + i;
      line.split("\t").forEach(function (v, j) {
        v = v.trim();
        var c = c0 + j, k = kind === "empty" && p >= 0 ? "full" : kind;
        if (p >= order.length) { if (v) lost++; return; }
        if (k === "vals" && c >= g.results.length) { if (!v || g.results.length >= 8) { if (v) lost++; return; } addResultColumn(); }
        if (k !== "vals" && c >= (k === "extra" ? FLOW_COLS.length : g.mesh.length)) { if (v) lost++; return; }
        gridSet(k, p < 0 ? 0 : order[p], c, v); n++;
      });
    });
    renderGrid();
    dataChanged();
    setStatus(n + " cells pasted." + (lost ? " " + lost + " value(s) did not fit into the table and were left out – check that you clicked the correct first cell." : ""));
  }
  function pasteWide(t, text) {
    var g = S.grid, groups = settingGroups(), w = groupWidth(groups), lines = text.split("\n").map(function (l) { return l.split("\t"); });
    var p0 = +t.getAttribute("data-wr"), c0 = +t.getAttribute("data-wc"), n = 0, lost = 0, how = "";
    var total = groups.reduce(function (s, x) { return s + x.idx.length; }, 0);
    if (w > 1 && p0 === 0 && c0 % w === 0 && lines.length === total && lines.every(function (l) { return l.length === 1; })) {
      groups.forEach(function (gr) { gr.idx.forEach(function (i) { g.rows[i].vals[c0 / w] = lines[n++][0].trim(); }); });
      how = " Your list was read setting by setting: first all replicates of the first row, then the second row, and so on.";
    } else {
      lines.forEach(function (l, i) {
        l.forEach(function (v, j) {
          var gr = groups[p0 + i], c = Math.floor((c0 + j) / w), row = gr && gr.idx[(c0 + j) % w];
          v = v.trim();
          if (row == null || c >= g.results.length) { if (v && !/^[-–]$/.test(v)) lost++; return; }
          g.rows[row].vals[c] = v; n++;
        });
      });
    }
    renderGrid();
    dataChanged();
    setStatus(n + " cells pasted." + how + (lost ? " " + lost + " value(s) did not fit into the table and were left out – check that you clicked the correct first cell." : ""));
  }
  function addResultColumn(name) {
    var g = S.grid;
    g.results.push(name || "Result " + (g.results.length + 1));
    g.rows.forEach(function (r) { r.vals.push(""); });
  }
  function setMesh(list) {
    var g = S.grid, old = g.mesh.map(num);
    var pick = function (arr) { return list.map(function (m) { var i = old.indexOf(num(m)); return i < 0 ? "" : arr[i]; }); };
    g.empty = pick(g.empty);
    g.rows.forEach(function (r) { r.full = pick(r.full); });
    g.mesh = list;
  }
  function applyMeshList() {
    var el = $("doe-mesh-list"), list = el.value.split(/[;\s]+/).filter(Boolean), v = list.map(num), P = [];
    var ok = list.length >= 2 && v.every(fin) && v.every(function (x, i) { return i === 0 || x < v[i - 1]; }) && v[v.length - 1] === 0;
    if (!ok) P.push({ msg: "The list of sieves is not valid.", where: "Step 3 › Sieves used", fix: "Enter the apertures from coarse to fine, separated by semicolons, and end with 0 for the pan, e.g. 1000; 500; 250; 0.", el: el, short: "Coarse to fine, last = 0" });
    if (P.length) { showProblems("Please check the sieves", "", P); return; }
    unmark(el);
    setMesh(list);
    renderGrid();
    dataChanged();
  }

  /* ---- Reading and writing the table as a file (Excel) ---- */
  function parseTable(text) {
    var lines = text.replace(/^\ufeff/, "").split(/\r\n|\n|\r/).filter(function (l) { return l.replace(/[;,\t\s"]/g, ""); });
    var h = lines[0] || "";
    var delim = h.indexOf("\t") >= 0 ? "\t" : (h.split(";").length >= h.split(",").length ? ";" : ",");
    return lines.map(function (l) { return splitRow(l, delim); });
  }
  function factorPos(head) {
    var low = head.map(function (h) { return h.toLowerCase(); });
    return planFactors().map(function (f) {
      var n = f.name.toLowerCase(), names = [n, "factor_" + n, n + " [" + String(f.unit || "").toLowerCase() + "]"];
      for (var i = 0; i < names.length; i++) { if (low.indexOf(names[i]) >= 0) return low.indexOf(names[i]); }
      return -1;
    });
  }
  function looksLikeTable(text) { var t = parseTable(text); return t.length > 1 && factorPos(t[0]).every(function (i) { return i >= 0; }); }
  function sieveOfHeader(h) {
    if (/^pan\b/i.test(h)) return "0";
    var m = /^(\d+(?:[.,]\d+)?)\s*(?:µm|μm|um)$/i.exec(h);
    return m ? m[1].replace(",", ".") : null;
  }
  /* "D50 (replicate 1); D50 (replicate 2)" -> one line per run with a column Replicate */
  function wideToLong(t) {
    var re = /^(.*\S)\s*\(replicate (\d+)\)$/i, fpos = factorPos(t[0]), cols = [], names = [], reps = [];
    t[0].forEach(function (h, i) {
      var m = fpos.indexOf(i) < 0 && re.exec(h);
      if (!m) return;
      cols.push({ i: i, n: m[1], k: +m[2] });
      if (names.indexOf(m[1]) < 0) names.push(m[1]);
      if (reps.indexOf(+m[2]) < 0) reps.push(+m[2]);
    });
    if (!cols.length || fpos.some(function (i) { return i < 0; }) || t.some(function (r) { return r.length !== t[0].length; })) return t;
    var out = [["Replicate"].concat(fpos.map(function (i) { return t[0][i]; }), names)];
    t.slice(1).forEach(function (r) {
      reps.forEach(function (k) {
        var vals = names.map(function (n) { var c = cols.filter(function (x) { return x.n === n && x.k === k; })[0], v = c ? r[c.i] : ""; return /^[-–]$/.test(v) ? "" : v; });
        if (vals.some(Boolean)) out.push([String(k)].concat(fpos.map(function (i) { return r[i]; }), vals));
      });
    });
    return out;
  }
  // Reads a filled-in table and assigns every row to the matching run.
  function importTable(text, what) {
    var t = wideToLong(parseTable(text)), fs = planFactors(), where = "Step 3 › " + what;
    var fail = function (msg, fix) { showProblems("The table could not be loaded", "", [{ msg: msg, where: where, fix: fix }]); return false; };
    if (t.length < 2) return fail("The table has no data rows.", "It needs one row with column names and one row per run. 'Download table for Excel' gives you the right layout and you only fill in the values.");
    var head = t[0], low = head.map(function (h) { return h.toLowerCase(); }), fpos = factorPos(head);
    var runPos = low.findIndex(function (h) { return RUN_COLS.indexOf(h) >= 0; });
    var miss = fs.filter(function (_f, i) { return fpos[i] < 0; });
    if (miss.length) return fail("There is no column for " + miss.map(function (f) { return "'" + f.name + "'"; }).join(", ") + ".", "The first row must contain the factor names exactly as in step 1 (found: " + head.join(" | ") + ").");
    var bad = t.findIndex(function (r) { return r.length !== head.length; });
    if (bad > 0) return fail("Row " + (bad + 1) + " has " + t[bad].length + " cells, but the first row has " + head.length + ".", "Every row needs the same number of columns.");
    var rest = head.map(function (_h, i) { return i; }).filter(function (i) { return i !== runPos && fpos.indexOf(i) < 0 && IGNORED_COLS.indexOf(low[i]) < 0; });
    var meshPos = rest.filter(function (i) { return sieveOfHeader(head[i]) !== null; });
    var sieve = meshPos.length >= 2;
    var emptyRow = null, data = [];
    t.slice(1).forEach(function (r, k) {
      if (sieve && r.some(function (c) { return /^empty/i.test(c); })) emptyRow = r; else data.push({ r: r, line: k + 2 });
    });
    if (!sieve) {
      rest = rest.filter(function (i) { return head[i] || data.some(function (d) { return d.r[i]; }); });
      if (!rest.length) return fail("The table has no result column.", "Add a column with the measured values, e.g. 'D50 [µm]'.");
      if (rest.length > 20) return fail("The table has " + rest.length + " result columns; at most 20 are possible.", "Remove the columns you do not need.");
    }
    // Assign the rows to the planned runs: by run number + settings, else by settings
    var g = S.grid, planRows = S.plan.runs, used = {}, hits = [], lost = [];
    var settings = function (d) { return fpos.map(function (i) { return d.r[i]; }); };
    data.forEach(function (d) {
      if (runPos < 0) return;
      var n = num(d.r[runPos]), p = planRows.findIndex(function (r) { return r.run_order === n; });
      if (p >= 0 && !used[p] && sameRow(planRows[p].real, settings(d))) { used[p] = true; d.p = p; }
    });
    var repPos = low.indexOf("replicate");
    var candidates = function (d) {
      return planRows.map(function (_r, i) { return i; }).filter(function (i) { return sameRow(planRows[i].real, settings(d)); })
        .sort(function (a, b) { return planRows[a].std_order - planRows[b].std_order; });
    };
    data.forEach(function (d) {   // same settings: replicate number as written in the table
      var p = d.p == null && repPos >= 0 && fpos.indexOf(repPos) < 0 ? candidates(d)[num(d.r[repPos]) - 1] : null;
      if (p != null && !used[p]) { used[p] = true; d.p = p; }
    });
    data.forEach(function (d) {
      if (d.p == null) {
        var p = candidates(d).filter(function (i) { return !used[i]; })[0];
        if (p != null) { used[p] = true; d.p = p; }
      }
      (d.p == null ? lost : hits).push(d);
    });
    var bads = lost.filter(function (d) { return settings(d).some(function (v, i) { return fs[i].type === "categorical" ? fs[i].levels.map(function (x) { return x.toLowerCase(); }).indexOf(v.toLowerCase()) < 0 : !fin(num(v)); }); });
    if (bads.length || (lost.length && sieve)) {
      var l = (bads.length ? bads : lost).slice(0, 4).map(function (d) { return "row " + d.line + " (" + settings(d).join(", ") + ")"; }).join("; ");
      return fail("Some rows do not belong to the plan: " + l + ".", "Compare the factor values with the plan of step 2 and the number of replicates. Did you change the plan after filling in the table?");
    }
    var apply = function () {
      if (lost.length || g.rows.length !== planRows.length) {
        buildGrid();   // back to the planned runs; typed sieve weights are kept
      }
      g = S.grid;
      if (sieve) {
        setMesh(meshPos.map(function (i) { return sieveOfHeader(head[i]); }));
        g.powderOnly = !emptyRow;
        if (emptyRow) g.empty = meshPos.map(function (i) { return emptyRow[i]; });
        var fl = FLOW_COLS.map(function (n) { return low.indexOf(n); });
        g.flow = g.flow || fl.some(function (i) { return i >= 0 && data.some(function (d) { return d.r[i]; }); });
        g.rows.forEach(function (r) { r.full = emptyList(g.mesh.length); });
        hits.forEach(function (d) {
          g.rows[d.p].full = meshPos.map(function (i) { return d.r[i]; });
          g.rows[d.p].extra = fl.map(function (i) { return i >= 0 ? d.r[i] : ""; });
        });
      } else {
        g.results = rest.map(function (i) { return head[i]; });
        g.rows.forEach(function (r) { r.vals = emptyList(rest.length); });
        hits.forEach(function (d) { g.rows[d.p].vals = rest.map(function (i) { return d.r[i]; }); });
        if (lost.length) {   // literature data with other settings: use exactly the rows of the table
          g.rows = data.map(function (d) {
            var base = d.p == null ? null : g.rows[d.p];
            return base || { run: null, std: 1000 + d.line, coded: fs.map(function (f, i) { return f.type === "categorical" ? (sameSetting(f, d.r[fpos[i]], f.levels[0]) ? -1 : 1) : (num(d.r[fpos[i]]) - f.center) / f.half; }),
              center: false, real: settings(d), vals: rest.map(function (i) { return d.r[i]; }), full: emptyList(g.mesh.length), extra: emptyList(FLOW_COLS.length) };
          });
        }
      }
      setSource(sieve ? "sieve" : "values");
      dataChanged();
      var free = g.rows.filter(function (r) { return !(sieve ? r.full : r.vals).some(Boolean); }).length;
      setStatus("Table loaded: " + data.length + " runs." + (lost.length ? " " + lost.length + " of them have settings that are not in the plan; they are used as they are." : "") +
        (free ? " " + free + " planned run(s) have no values yet." : "") + (sieve && !emptyRow ? " No row 'Empty sieve' was found, so the numbers are read as powder only." : ""));
    };
    var has = g.rows.some(function (r) { return (sieve ? r.full : r.vals).some(Boolean); });
    if (has) confirmBox("Replace the values?", "<p>The table already contains values. Do you want to replace them with the loaded table?</p>", "Replace", apply);
    else apply();
    return true;
  }
  function csvCell(v) { v = String(v == null ? "" : v); return /[;"\n]/.test(v) ? '"' + v.replace(/"/g, '""') + '"' : v; }
  function deNum(v) { return fin(num(v)) ? String(v).trim().replace(".", ",") : v; }
  // OUTPUT: the table as CSV for Excel.
  function tableCsv() {
    var g = S.grid, fs = planFactors(), sieve = S.source === "sieve";
    var rows = [["Run", "Replicate"].concat(fs.map(function (f) { return f.name; }), sieve ? g.mesh.map(function (m) { return num(m) === 0 ? "Pan (0 µm)" : deNum(m) + " µm"; }).concat(g.flow ? FLOW_COLS : []) : g.results)];
    if (sieve && !g.powderOnly) rows.push(["Empty sieve [g]", ""].concat(emptyList(fs.length), g.empty.map(deNum), g.flow ? emptyList(FLOW_COLS.length) : []));
    if (isWide()) {
      var groups = settingGroups(), w = groupWidth(groups), reps = emptyList(w).map(function (_v, k) { return k; });
      rows = [fs.map(function (f) { return f.name; }).concat([].concat.apply([], g.results.map(function (n) { return reps.map(function (k) { return n + " (replicate " + (k + 1) + ")"; }); })))];
      groups.forEach(function (gr) {
        rows.push(gr.real.map(deNum).concat([].concat.apply([], g.results.map(function (_n, c) { return reps.map(function (k) { return gr.idx[k] == null ? "-" : deNum(g.rows[gr.idx[k]].vals[c]); }); }))));
      });
    } else orderedRows().forEach(function (i) {
      var r = g.rows[i];
      rows.push([r.run == null ? "" : r.run, repName(r) === "–" ? "" : repName(r)].concat(r.real.map(deNum), (sieve ? r.full.concat(g.flow ? r.extra : []) : r.vals).map(deNum)));
    });
    return "\ufeff" + rows.map(function (r) { return r.map(csvCell).join(";"); }).join("\r\n") + "\r\n";
  }
  function downloadTable() {
    saveBlob(new Blob([tableCsv()], { type: "text/csv;charset=utf-8" }), S.source === "sieve" ? "sieve_table.csv" : "results_table.csv");
  }
  /* German Excel saves "CSV" in Windows-1252, "CSV UTF-8" in UTF-8: accept both. */
  function decodeText(buf) {
    try { return new TextDecoder("utf-8", { fatal: true }).decode(buf); } catch (_e) { return new TextDecoder("windows-1252").decode(buf); }
  }
  function loadTableFile(e) {
    var file = e.target.files && e.target.files[0];
    e.target.value = "";
    if (!file) return;
    if (/\.xls[xmb]?$/i.test(file.name)) {
      showProblems("Please save the table as CSV first", "", [{ msg: "Excel workbooks (.xlsx) cannot be read directly.", where: "Step 3 › Load filled table", fix: "In Excel choose File › Save As › 'CSV (semicolon delimited)' and load that file, or copy all cells and paste them into the table." }]);
      return;
    }
    var r = new FileReader();
    r.onload = function () { importTable(decodeText(r.result), file.name); };
    r.onerror = function () { showProblems("The file could not be read", "", [{ msg: "Could not read " + file.name + "." }]); };
    r.readAsArrayBuffer(file);
  }

  function renderFileList() {
    $("doe-file-list").innerHTML = S.files.map(function (f, i) {
      return "<li>" + esc(f.name) + '<button type="button" data-rm="' + i + '" title="Remove">&times;</button></li>';
    }).join("");
    var planned = S.plan ? S.plan.n_runs : null;
    $("doe-file-count").textContent = S.files.length ? S.files.length + " file(s) uploaded" + (planned ? " – the plan has " + planned + " runs." : ".") : "";
  }
  function readFiles(list) {
    return Promise.all(Array.prototype.slice.call(list).map(function (f) {
      return new Promise(function (resolve, reject) {
        var r = new FileReader();
        r.onload = function (ev) { resolve({ name: f.name, text: String(ev.target.result || "") }); };
        r.onerror = function () { reject(new Error("Could not read " + f.name)); };
        r.readAsText(f);
      });
    }));
  }
  function splitRow(line, delim) {
    var out = [], cur = "", q = false;
    for (var i = 0; i < line.length; i++) {
      var ch = line[i];
      if (ch === '"') { if (q && line[i + 1] === '"') { cur += '"'; i++; } else q = !q; }
      else if (ch === delim && !q) { out.push(cur); cur = ""; }
      else cur += ch;
    }
    out.push(cur);
    return out.map(function (c) { return c.trim(); });
  }
  function gridCell(kind, r, c) { return document.querySelector('.doe-grid [data-g="' + kind + '"][data-r="' + r + '"][data-c="' + c + '"]'); }
  /* Runs that take part in the analysis (completely empty ones only if they may be left out) */
  function activeRows() {
    var sieve = S.source === "sieve", skip = $("doe-skip-empty").checked;
    return S.grid.rows.map(function (_r, i) { return i; }).filter(inTable).filter(function (i) {
      var r = S.grid.rows[i];
      return !skip || (sieve ? r.full.concat(r.extra) : r.vals).some(function (v) { return String(v).trim(); });
    }).sort(function (a, b) { return S.grid.rows[a].std - S.grid.rows[b].std; });
  }
  // Checks the table: missing values, text instead of a number, full sieve lighter than empty.
  function validateGrid() {
    var g = S.grid, sieve = S.source === "sieve", P = [], where = sieve ? "Step 3 › Sieve weights table" : "Step 3 › Results table";
    var missing = [], bad = [], light = [];
    var check = function (kind, r, c, v, label) {
      var n = num(v);
      if (n === null) missing.push({ el: gridCell(kind, r, c), t: label });
      else if (isNaN(n)) bad.push({ el: gridCell(kind, r, c), t: label + " ('" + v + "')" });
      return n;
    };
    var name = function (r) { return r.run == null ? "Row " + r.real.join(" / ") : "Run " + r.run; };
    if (sieve) {
      if (!g.powderOnly) g.mesh.forEach(function (m, c) { check("empty", 0, c, g.empty[c], "Empty sieve " + sieveName(m)); });
    } else {
      var seen = {}, taken = planFactors().map(function (f) { return f.name.toLowerCase(); }).concat(RUN_COLS, IGNORED_COLS);
      g.results.forEach(function (n, c) {
        var el = document.querySelector('.doe-grid [data-name="' + c + '"]'), k = n.trim().toLowerCase();
        if (!k) P.push({ msg: "Result column " + (c + 1) + " has no name.", where: where + " › first row", fix: "Type what you measured, e.g. 'D50 [µm]'.", el: el, short: "Name missing" });
        else if (seen[k] || taken.indexOf(k) >= 0) P.push({ msg: "The column name '" + n + "' is used twice.", where: where + " › first row", fix: "Give every result its own name.", el: el, short: "Duplicate name" });
        seen[k] = true;
      });
    }
    var rows = activeRows();
    if (!rows.length) return [{ msg: "The table is empty.", where: where, fix: sieve ? "Type the weights of every run." : "Type the measured value of every run.", el: document.querySelector(".doe-grid input[data-g]"), short: "" }];
    rows.forEach(function (i) {
      var r = g.rows[i];
      if (!sieve) { g.results.forEach(function (n, c) { check("vals", i, c, r.vals[c], name(r) + " – " + n); }); return; }
      g.mesh.forEach(function (m, c) {
        var v = check("full", i, c, r.full[c], name(r) + " – " + sieveName(m)), e = emptyMass(c);
        if (fin(v) && fin(e) && v < e) light.push({ el: gridCell("full", i, c), t: name(r) + " – " + sieveName(m) + " (" + r.full[c] + " g, empty sieve " + (g.powderOnly ? "0" : g.empty[c]) + " g)" });
      });
      if (g.flow) r.extra.forEach(function (v, c) { if (String(v).trim()) check("extra", i, c, v, name(r) + " – " + FLOW_NAMES[c]); });
    });
    var add = function (list, msg, fix, short) {
      if (list.length) P.push({ msg: msg + list.slice(0, 5).map(function (x) { return x.t; }).join("; ") + (list.length > 5 ? " …" : "") + ".", where: where, fix: fix, el: list[0].el, short: short, all: list.map(function (x) { return x.el; }) });
    };
    add(missing, missing.length + " value(s) are missing: ", "Fill in the red cells. If a run could not be carried out, leave its fields empty and tick 'Leave out runs without values'.", "");
    add(bad, "Not a number: ", "Type plain numbers without units (decimal comma or point).", "");
    add(light, "The sieve with powder weighs less than the empty sieve: ", "Check for a typing error. If you typed only the powder mass, tick 'I weighed only the powder'.", "");
    return P;
  }
  // Checks all inputs of step 3 before Python is asked.
  function validateData() {
    var P = [];
    if (!S.plan) return validatePlanSettings(true).concat([{ msg: "The plan has not been created yet.", where: "Step 2", fix: "Click 'Create plan' in step 2.", el: $("btn-doe-plan") }]);
    if (S.source === "csv") {
      var planned = S.plan.n_runs;
      if (!S.files.length) P.push({ msg: "No run files have been uploaded.", where: "Step 3 › Upload run CSV files", fix: "Click 'Upload run CSV files' and select the sieve files of all " + planned + " runs (you can select several files at once).", el: $("doe-upload-label"), short: "" });
      else if (S.files.length < planned && !$("doe-allow-incomplete").checked) P.push({ msg: "Only " + S.files.length + " of " + planned + " planned runs have a file.", where: "Step 3 › file list", fix: "Upload the missing files. If runs really failed, tick 'Allow missing runs' under Advanced options (the analysis is then less reliable).", el: $("doe-allow-incomplete"), short: "" });
      else if (S.files.length > planned) P.push({ msg: S.files.length + " files were uploaded, but the plan has only " + planned + " runs.", where: "Step 3 › file list", fix: "Remove files that do not belong to this plan (× next to the file name).", el: $("doe-file-list"), short: "" });
    } else {
      P = P.concat(validateGrid());
    }
    if (S.source !== "values") {
      if (!readDesc().responses.length) P.push({ msg: "No result is selected for the analysis.", where: "Step 3 › Which results should be analysed?", fix: "Tick at least one result, e.g. D50.", el: $("doe-responses"), short: "Select at least one" });
      var xm = num($("doe-xmax").value);
      if (!(fin(xm) && xm > 0)) P.push({ msg: "The upper size limit x_max must be a positive number.", where: "Step 3 › Advanced options › x_max", fix: "Enter e.g. 2000.", el: $("doe-xmax"), short: "Positive number" });
    }
    var a = num($("doe-alpha").value);
    if (!(fin(a) && a > 0 && a < 0.5)) P.push({ msg: "The significance level α must be a number between 0 and 0.5.", where: "Step 3 › Analysis settings › α", fix: "Enter 0.05 (usual value).", el: $("doe-alpha"), short: "Between 0 and 0.5" });
    var m = readDesc().model;
    if (!m.main && !m.two_way && !m.higher && !m.quadratic) P.push({ msg: "No model terms are selected.", where: "Step 3 › Analysis settings › Model terms", fix: "Tick at least 'Main effects'.", el: $("doe-m-main"), short: "Tick at least one" });
    return P;
  }

  // ===== EXPLAIN ERROR MESSAGES FROM PYTHON =====
  // Adds the place on the page and a suggested solution to a message.
  /* ----------------------------------------------------------------------- *
   * Server messages -> pop-up with location and advice
   * ----------------------------------------------------------------------- */
  function explainServerError(msg, step) {
    var m;
    var p = { msg: msg, where: "Step " + step + " (" + STEP_NAMES[step] + ")" };
    if ((m = /^Factor ([A-E])/.exec(msg))) {
      var i = LETTERS.indexOf(m[1]);
      var k = /middle/i.test(msg) ? "mid" : /low/i.test(msg) ? "low" : /high/i.test(msg) ? "high" : "name";
      p.where = "Step 1 › factor table › row " + m[1]; p.el = cell(i, k); p.fix = "Correct the entry in this row."; p.short = "Check this value";
    } else if (/Center points/i.test(msg)) { p.where = "Step 2 › Center points"; p.el = $("doe-center"); p.fix = "Enter a whole number from 0 to 5."; }
    else if (/Replicates/i.test(msg)) { p.where = "Step 2 › Replicates"; p.el = $("doe-reps"); p.fix = "Enter 1, 2 or 3."; }
    else if (/Random seed/i.test(msg)) { p.where = "Step 2 › Advanced options › Random seed"; p.el = $("doe-seed"); p.fix = "Leave it empty or enter a whole number."; }
    else if (/3\^k plan needs/i.test(msg) || /would need \d+ runs/i.test(msg)) { p.where = "Step 2 › Design type"; p.el = $("doe-type"); p.fix = "Use 2^k, fewer factors, fewer replicates or fewer center points."; }
    else if (/missing factor column/i.test(msg)) { p.where = "Step 3 › uploaded files"; p.el = $("doe-file-list"); p.fix = "The factor names in step 1 and the factor_ columns in the file do not match (compare the two lists in the message). Either rename the factors in step 1 so that they match the file (then create the plan again)."; }
    else if (/do not match any run of the plan/i.test(msg)) { p.where = "Step 3 › uploaded files"; p.el = $("doe-file-list"); p.fix = "The factor values in the file differ from the plan. Did you change the levels in step 1 after filling in the files? Correct the factor_ columns or the levels."; }
    else if (/more files with the setting/i.test(msg)) { p.where = "Step 3 › file list"; p.el = $("doe-file-list"); p.fix = "A file was uploaded twice – remove the duplicate (× next to the file name)."; }
    else if (/planned run\(s\) have no file/i.test(msg)) { p.where = "Step 3 › file list"; p.el = $("doe-allow-incomplete"); p.fix = "Upload the missing files, or tick 'Allow missing runs' under Advanced options."; }
    else if ((m = /^Run (\d+): /.exec(msg))) { p.where = "Step 3 › table › run " + m[1]; p.fix = "Check the values of this run and the empty sieve masses."; p.el = document.querySelector('.doe-grid [data-r="' + (S.grid ? S.grid.rows.findIndex(function (r) { return r.run === +m[1]; }) : -1) + '"]:not([data-g="empty"])'); }
    else if (/transformation/i.test(msg)) { p.where = "Step 4 › Transformation of the result"; p.fix = "The transformation was switched off again. Click 'Analyze results' in step 3 if the results are not up to date."; }
    else if (/^Best setting/.test(msg)) { p.where = "Step 4 › Best setting"; p.el = $("doe-opt-target"); p.fix = "Enter a number, e.g. a value between the smallest and the largest measured result."; }
    else if (/Values table|Values row|Sieve table|response values/i.test(msg)) { p.where = "Step 3 › table"; p.el = document.querySelector(".doe-grid input[data-g]"); p.fix = "Every run needs one number per column."; }
    else if (/: no value for /i.test(msg)) {
      p.where = S.source === "csv" ? "Step 3 › run files" : "Step 3 › table";
      p.el = S.source === "values" ? document.querySelector(".doe-grid input[data-g]") : $("doe-responses");
      p.fix = /Carr|Hausner/.test(msg) ? "Enter powder mass, V0 and Vf for every run (tick 'Also enter density and angle of repose data'), or untick Carr / Hausner."
        : /Angle of repose/.test(msg) ? "Enter total height and cone diameter for every run, plus the base height if the cone stands on a base (tick 'Also enter density and angle of repose data'), or untick angle of repose."
        : "Every run needs a value for every analysed result.";
    }
    else if (/cannot be estimated|not enough for/i.test(msg)) { p.where = "Step 3 › Analysis settings › Model terms"; p.el = $("doe-m-higher"); p.fix = "The model has more terms than the data can support. Untick 'Higher interactions' (or 2-factor interactions), or add runs (replicates, center points)."; }
    else if (/Significance level/i.test(msg)) { p.where = "Step 3 › Analysis settings › α"; p.el = $("doe-alpha"); p.fix = "Enter 0.05."; }
    else if (/Select at least one response|Unknown response/i.test(msg)) { p.where = "Step 3 › Which results should be analysed?"; p.el = $("doe-responses"); p.fix = "Tick at least one result."; }
    else if (/^Prediction|is not one of the levels/i.test(msg)) { p.where = "Step 4 › Prediction"; p.fix = "Enter one valid setting per factor (numbers for numeric factors)."; }
    else if (/^[^:]+\.csv: /i.test(msg)) { p.where = "Step 3 › uploaded file " + msg.split(":")[0]; p.el = $("doe-file-list"); p.fix = "Open this file and check the sieve table: mesh_um, empty_g and full_g must be numbers, full_g ≥ empty_g, no empty cells."; }
    else if (/Failed to fetch|NetworkError|unreadable response/i.test(msg)) { p.where = "Connection to the local server"; p.fix = "The tool window (Python) may have been closed. Start Group_5_tool.py again and reload this page."; }
    return p;
  }

  // ===== RUN THE ANALYSIS =====
  // OUTPUT: data package for Python: plan, results, model terms, transformation, limits.
  /* ----------------------------------------------------------------------- *
   * Analysis
   * ----------------------------------------------------------------------- */
  function analysisPayload() {
    var cur = readDesc();
    var d = S.lastDesc ? Object.assign({}, S.lastDesc, { model: cur.model, responses: cur.responses, constant_conditions: cur.constant_conditions }) : cur;
    var p = {
      design: d, source: S.source === "sieve" ? "sieve_table" : S.source, alpha: $("doe-alpha").value.trim(), constant_conditions: d.constant_conditions,
      model: d.model, terms: S.terms, include_curvature: S.ct
    };
    var g = S.grid;
    if (S.source !== "values") {
      p.responses = d.responses;
      p.x_max_um = $("doe-xmax").value.trim(); p.interp_mode = $("doe-interp").value;
    }
    if (S.source === "csv") {
      p.files = S.files;
      p.allow_incomplete = $("doe-allow-incomplete").checked;
    } else if (S.source === "sieve") {
      p.sieve_table = {
        mesh: g.mesh, empty: g.mesh.map(function (_m, c) { return g.powderOnly ? "0" : g.empty[c]; }),
        rows: activeRows().map(function (i) {
          var r = g.rows[i], extra = {};
          if (g.flow) FLOW_COLS.forEach(function (n, c) { if (String(r.extra[c]).trim()) extra[n] = r.extra[c]; });
          return { run_order: r.run, full: r.full, extra: extra };
        })
      };
    } else {
      p.responses = g.results.map(function (n) { return n.trim(); });
      p.values = activeRows().map(function (i) {
        var r = g.rows[i], resp = {};
        g.results.forEach(function (n, c) { resp[n.trim()] = r.vals[c]; });
        return { run_order: r.run, factors: r.real, responses: resp, label: r.run == null ? "extra " + (i + 1) : "Run " + r.run };
      });
    }
    p.transform = S.transform;
    if (S.optimize) p.optimize = S.optimize;
    if (S.overlay && S.overlay.on) p.overlay = S.overlay;
    if (S.predict) p.predict = S.predict;
    if (S.contour) p.contour = { x: S.contour.x, y: S.contour.y, hold: S.predict || null };
    return p;
  }

  // ===== BUTTON "ANALYZE RESULTS" =====
  // FLOW: check -> /api/doe_analyze -> remember the answer -> renderResults() -> show step 4.
  async function analyze(keepModel) {
    if (S.busy) return;
    if (S.analysis && S.overlay !== null) keepOverlay();
    if (!keepModel) {
      var P = validateData();
      if (P.length) { showProblems("The results cannot be analysed yet", "Please complete step 3:", P); return; }
      clearMarks($("doe-step-3"));
      S.terms = {}; S.ct = {}; S.predict = null; S.contour = null; S.optimize = null;
    }
    var btn = $("btn-doe-analyze");
    btn.disabled = true; S.busy = true;
    setStatus("Analyzing ...");
    try {
      var data = await postJson("/api/doe_analyze", analysisPayload());
      S.analysis = data;
      data.results.forEach(function (r) { S.terms[r.key] = r.terms.slice(); S.ct[r.key] = r.fit.curvature_term || (S.ct[r.key] === true); });
      if (!S.current || !data.results.some(function (r) { return r.key === S.current; })) S.current = data.results[0].key;
      S.done[3] = true; S.done[4] = true;
      refreshSteps();
      renderResults();
      setStatus("");
      if (!keepModel) setActive(4);
    } catch (err) {
      setStatus("");
      if (/transformation/i.test(err.message || "")) S.transform = {};
      if (/^Best setting/.test(err.message || "")) S.optimize = null;
      showProblems("The analysis did not work", "", [explainServerError(err.message || "Analysis failed.", keepModel ? 4 : 3)]);
    } finally {
      btn.disabled = false; S.busy = false;
    }
  }

  // ===== SAVE THE PROJECT, AUTOMATIC BACKUP, TEXTBOOK EXAMPLES =====
  /* ----------------------------------------------------------------------- *
   * Project file, automatic backup and textbook examples
   * ----------------------------------------------------------------------- */
  var AUTO_KEY = "g5-doe-autosave", autoTimer = null;
  // OUTPUT: everything needed to continue working, as an object that can be saved.
  function projectData() {
    if (S.analysis) keepOverlay();
    return {
      schema: "g5-doe-project", version: 1, saved: new Date().toISOString(), desc: readDesc(), has_plan: !!S.plan, grid: S.plan ? S.grid : null,
      source: S.source, files: S.files, transform: S.transform, overlay: S.overlay, example: S.example,
      alpha: $("doe-alpha").value, xmax: $("doe-xmax").value, interp: $("doe-interp").value,
      skip_empty: $("doe-skip-empty").checked, allow_incomplete: $("doe-allow-incomplete").checked
    };
  }
  function saveProject() {
    var d = new Date(), z = function (n) { return (n < 10 ? "0" : "") + n; };
    saveBlob(new Blob([JSON.stringify(projectData(), null, 1)], { type: "application/json" }),
      "doe_project_" + d.getFullYear() + z(d.getMonth() + 1) + z(d.getDate()) + "_" + z(d.getHours()) + z(d.getMinutes()) + ".json");
  }
  /* Only known fields are taken over, everything as text: a damaged file cannot break the page. */
  function restoreGrid(saved) {
    var g = S.grid, txt = function (v) { return typeof v === "string" || typeof v === "number" ? String(v) : ""; };
    if (!saved || !Array.isArray(saved.rows)) return;
    var pick = function (arr, n) { arr = Array.isArray(arr) ? arr : []; return emptyList(n).map(function (_e, i) { return txt(arr[i]); }); };
    if (Array.isArray(saved.results) && saved.results.length && saved.results.length <= 20) g.results = saved.results.map(txt);
    if (Array.isArray(saved.mesh) && saved.mesh.length > 1 && saved.mesh.every(function (m) { return fin(num(m)); })) g.mesh = saved.mesh.map(txt);
    g.empty = pick(saved.empty, g.mesh.length);
    g.powderOnly = !!saved.powderOnly; g.flow = !!saved.flow;
    if (["wide", "group", "run"].indexOf(saved.sort) >= 0) { g.sort = saved.sort; g.sortChosen = !!saved.sortChosen; }
    var fill = function (row, r) { row.vals = pick(r.vals, g.results.length); row.full = pick(r.full, g.mesh.length); row.extra = pick(r.extra, FLOW_COLS.length); return row; };
    g.rows.forEach(function (row) { fill(row, {}); });
    var extra = [], used = {};
    saved.rows.slice(0, MAX_RUNS).forEach(function (r) {
      if (!r || !Array.isArray(r.real) || r.real.length !== planFactors().length) return;
      var real = r.real.map(txt);
      if (r.run == null) {
        extra.push(fill({ run: null, std: 1000 + extra.length, center: false, real: real,
          coded: planFactors().map(function (f, i) { return f.type === "categorical" ? (sameSetting(f, real[i], f.levels[0]) ? -1 : 1) : (num(real[i]) - f.center) / f.half; }) }, r));
        return;
      }
      var i = g.rows.findIndex(function (x, k) { return !used[k] && x.run === r.run && sameRow(x.real, real); });
      if (i < 0) i = g.rows.findIndex(function (x, k) { return !used[k] && sameRow(x.real, real); });
      if (i >= 0) { used[i] = true; fill(g.rows[i], r); }
    });
    if (extra.length) g.rows = g.rows.filter(rowHasData).concat(extra);
  }
  async function openProject(d) {
    if (!d || d.schema !== "g5-doe-project" || !d.desc || !Array.isArray(d.desc.factors)) throw new Error("This file is not a DoE project of this tool.");
    resetAll(true);
    writeDesc(d.desc);
    if (d.alpha != null) $("doe-alpha").value = String(d.alpha);
    if (d.xmax != null) $("doe-xmax").value = String(d.xmax);
    $("doe-interp").value = d.interp === "log" ? "log" : "linear";
    $("doe-skip-empty").checked = !!d.skip_empty;
    $("doe-allow-incomplete").checked = !!d.allow_incomplete;
    S.transform = d.transform && typeof d.transform === "object" ? d.transform : {};
    S.overlay = d.overlay && typeof d.overlay === "object" && !Array.isArray(d.overlay) ? d.overlay : null;
    S.example = EXAMPLES[d.example] ? d.example : null;
    if (!d.has_plan) { setActive(1); setStatus("Project opened. The plan had not been created yet: continue with step 1."); return; }
    if (!(await createPlan(true))) return;
    restoreGrid(d.grid);
    if (Array.isArray(d.files)) S.files = d.files.filter(function (f) { return f && typeof f.text === "string"; }).map(function (f) { return { name: String(f.name), text: f.text }; }).slice(0, MAX_RUNS);
    renderFileList();
    setSource(["values", "sieve", "csv"].indexOf(d.source) >= 0 ? d.source : "values");
    setActive(3);
    setStatus("Project opened: plan and measured values are back. Click 'Analyze results' to see the results again.");
  }
  function projectError(err) {
    showProblems("The project could not be opened", "", [{ msg: err.message || "Unknown error.", where: "Open project", fix: "Choose a doe_project_….json file that was saved with 'Save project'." }]);
  }
  function loadProjectFile(e) {
    var file = e.target.files && e.target.files[0];
    e.target.value = "";
    if (!file) return;
    var r = new FileReader();
    r.onload = function () {
      var d;
      try { d = JSON.parse(String(r.result || "").replace(/^\ufeff/, "")); } catch (_e) { projectError(new Error("The file is not a readable project file.")); return; }
      openProject(d).then(hideRestore).catch(projectError);
    };
    r.readAsText(file);
  }
  function hideRestore() { $("doe-restore").classList.add("hidden"); }
  // Backs up inputs in the browser shortly after you stop typing.
  function autosave() {
    clearTimeout(autoTimer);
    autoTimer = setTimeout(function () {
      if (!S.plan && !readFactors().some(function (f) { return f.name; })) return;
      try { localStorage.setItem(AUTO_KEY, JSON.stringify(projectData())); hideRestore(); } catch (_e) { /* storage blocked or full: the project file still works */ }
    }, 700);
  }
  function forgetAutosave() { clearTimeout(autoTimer); try { localStorage.removeItem(AUTO_KEY); } catch (_e) { /* */ } }
  function offerRestore() {
    var d = null;
    try { d = JSON.parse(localStorage.getItem(AUTO_KEY) || "null"); } catch (_e) { return; }
    if (!d || !d.desc || d.schema !== "g5-doe-project") return;
    var when = new Date(d.saved);
    $("doe-restore-text").textContent = "Your last entries were saved automatically" + (isNaN(when) ? "" : " (" + when.toLocaleString() + ")") + ".";
    $("doe-restore").classList.remove("hidden");
    $("btn-doe-restore").onclick = function () { openProject(d).then(hideRestore).catch(projectError); };
    $("btn-doe-restore-no").onclick = function () { forgetAutosave(); hideRestore(); };
  }

  // Examples from the textbook (Montgomery) with known results for checking the tool.
  /* Reference values: Montgomery, Design and Analysis of Experiments, Ch. 6 (rounded as printed). y in standard order. */
  var EXAMPLES = {
    ex22: {
      title: "2² design – chemical process", result: "Yield", reps: 3, center: 0,
      factors: [["Concentration", "%", "15", "25"], ["Catalyst", "lb", "1", "2"]],
      y: [28, 36, 18, 31, 25, 32, 19, 30, 27, 32, 23, 29],
      ref: [["A", 8.33, 208.33, 53.15, 0.0001], ["B", -5.00, 75.00, 19.13, 0.0024], ["AB", 1.67, 8.33, 2.13, 0.1826]], sse: 31.34, sst: 323.00
    },
    ex23: {
      title: "2³ design – plasma etching", result: "Etch rate", reps: 2, center: 0,
      factors: [["Gap", "cm", "0.8", "1.2"], ["C2F6 flow", "SCCM", "125", "200"], ["Power", "W", "275", "325"]],
      y: [550, 669, 633, 642, 1037, 749, 1075, 729, 604, 650, 601, 635, 1052, 868, 1063, 860],
      ref: [["A", -101.625, 41310.56, 18.34, 0.0027], ["B", 7.375, 217.56, 0.10, 0.7639], ["C", 306.125, 374850.06, 166.41, null], ["AB", -24.875, 2475.06, 1.10, 0.3252],
            ["AC", -153.625, 94402.56, 41.91, 0.0002], ["BC", -2.125, 18.06, 0.01, 0.9308], ["ABC", 5.625, 126.56, 0.06, 0.8186]], sse: 18020.50, sst: 531420.94
    },
    ex22c: {
      title: "2² design with 5 center points", result: "Yield", reps: 1, center: 5,
      factors: [["Time", "min", "30", "40"], ["Temperature", "°F", "150", "160"]],
      y: [39.3, 40.9, 40.0, 41.5, 40.3, 40.5, 40.7, 40.2, 40.6],
      ref: [["A", 1.55, 2.4025, 55.87, 0.0017], ["B", 0.65, 0.4225, 9.83, 0.0350], ["AB", -0.05, 0.0025, 0.06, 0.8213], ["CtPt", null, 0.0027, 0.063, 0.8137]], sse: 0.1720, sst: 3.0022
    }
  };
  function chooseExample() {
    modalFocus = null;
    openModal("Load a textbook example", "<p>The tool fills in factors, plan and measured values, analyses them and compares the result with the values in the textbook " +
      "(Montgomery, <i>Design and Analysis of Experiments</i>). Your current entries in this tab are replaced.</p>",
      Object.keys(EXAMPLES).map(function (k) { return { label: EXAMPLES[k].title, action: function () { loadExample(k); } }; }).concat([{ label: "Cancel" }]), true);
  }
  // Loads a textbook example and analyses it at once.
  async function loadExample(k) {
    var x = EXAMPLES[k];
    resetAll(true);
    writeDesc({ factors: x.factors.map(function (f) { return { name: f[0], unit: f[1], type: "numeric", low: f[2], high: f[3] }; }), design_type: "2k", center_points: x.center,
      replicates: x.reps, randomize: true, seed: "1", responses: DEFAULT_RESPONSES, model: { main: true, two_way: true, higher: true, quadratic: false }, constant_conditions: "" });
    if (!(await createPlan(true))) return;
    S.example = k;
    S.grid.results = [x.result]; S.grid.sort = "wide";
    S.grid.rows.forEach(function (r) { r.vals = [String(x.y[r.std - 1])]; });
    setSource("values");
    hideRestore();
    autosave();
    await analyze(false);
  }
  function exampleHtml(res) {
    var x = EXAMPLES[S.example];
    if (!x || S.source !== "values" || !S.grid) return "";
    var same = S.grid.results.length === 1 && S.grid.rows.length === x.y.length && S.grid.rows.every(function (r) { return r.std <= x.y.length && num(r.vals[0]) === x.y[r.std - 1]; });
    if (!same) return "";
    var head = '<div class="card"><h3>Comparison with the textbook – ' + esc(x.title) + "</h3>";
    if (res.transform.key !== "none" || res.terms.length !== res.available_terms.length || (x.center && !res.fit.curvature_term))
      return head + '<p class="field-hint">The textbook uses all terms and no transformation. Click "Analyze results" in step 3 without a transformation to compare.</p></div>';
    var ok = true, cmp = function (tool, ref, dig) {
      if (ref === null) return "–";
      var good = fin(tool) && Math.abs(tool - ref) <= Math.max(1.01 * Math.pow(10, -dig), 0.0015 * Math.abs(ref));
      if (!good) ok = false;
      return (fin(tool) ? tool.toFixed(dig) : "—") + ' <span class="field-hint">/ ' + ref.toFixed(dig) + "</span> " + (good ? '<b class="doe-dg-good">✓</b>' : '<b class="doe-dg-warn">✗</b>');
    };
    var dig = function (v) { return Math.abs(v) < 10 && x.center ? 4 : 2; };
    var rows = x.ref.map(function (r) {
      var a = res.fit.anova.terms.filter(function (t) { return t.source === r[0]; })[0] || {}, c = res.fit.coefficients.filter(function (t) { return t.term === r[0]; })[0] || {};
      return [r[0] === "CtPt" ? "Curvature" : r[0], cmp(c.effect, r[1], 2), cmp(a.ss, r[2], dig(r[2])), cmp(a.F, r[3], 2), cmp(a.p, r[4], 4)];
    });
    rows.push(["Error", "–", cmp(res.fit.anova.error.ss, x.sse, dig(x.sse)), "–", "–"], ["Total", "–", cmp(res.fit.anova.total.ss, x.sst, dig(x.sst)), "–", "–"]);
    var t = table(["Term", "Effect", "SS", "F", "p"], rows, "doe-dg");
    return head + '<div class="alert ' + (ok ? "alert-info" : "alert-error") + '">' + (ok ? "All values agree with the textbook (apart from rounding)." : "Some values differ from the textbook.") + "</div>" +
      '<p class="field-hint">Each cell: tool / textbook.</p>' + t + "</div>";
  }

  // ===== STEP 4: SINGLE CARDS OF THE ANALYSIS =====
  // Card for the transformation (recommendation by Box-Cox).
  /* ---- Transformation and best setting (cards of step 4) ---- */
  function transformHtml(res) {
    var t = res.transform, bc = t.box_cox || {}, names = { none: "none (original values)", sqrt: "square root √y", ln: "natural logarithm ln(y)", inverse: "reciprocal 1/y" };
    return '<div class="card"><h3>Transformation of the result</h3><p class="field-hint" style="margin-top:0">Useful if the scatter grows with the result or the residuals are not normally distributed. The whole analysis is then repeated with the transformed values.</p>' +
      '<div class="toolbar"><label class="doe-g-sort">Use <select id="doe-transform">' + Object.keys(names).map(function (k) { return '<option value="' + k + '"' + (k === t.key ? " selected" : "") + ">" + names[k] + "</option>"; }).join("") + "</select></label></div>" +
      "<p><b>Box-Cox check:</b> " + esc(bc.text || "") + "</p></div>";
  }
  function rangeText(p) { return p ? fmt(p[0], 5) + " … " + fmt(p[1], 5) : ""; }
  // Card "Best setting": best setting for a maximum, minimum or target value.
  function optimumHtml(res) {
    var o = res.optimum, w = S.optimize || { goal: "max", target: "" }, raw = res.lhs_original;
    var h = '<div class="card" id="doe-opt-card"><h3>Best setting: which levels should I choose?</h3><div class="toolbar"><label class="doe-g-sort">Goal <select id="doe-opt-goal">' +
      [["max", "largest"], ["min", "smallest"], ["target", "exactly this"]].map(function (g) { return '<option value="' + g[0] + '"' + (w.goal === g[0] ? " selected" : "") + ">" + g[1] + " " + esc(raw) + "</option>"; }).join("") +
      '</select></label><input type="text" inputmode="decimal" id="doe-opt-target" class="' + (w.goal === "target" ? "" : "hidden") + '" value="' + esc(w.target) + '" placeholder="target value" aria-label="Target value" style="width:130px">' +
      '<button type="button" class="btn btn-primary" id="btn-doe-optimum">Find best setting</button></div>';
    if (o) {
      var p = o.original || o.prediction;
      h += table(["Factor", "Recommended level", ""], o.settings.map(function (s) {
        return [esc(s.letter + ": " + s.name), s.free ? "free to choose" : "<b>" + esc(typeof s.value === "number" ? fmt(s.value, 5) : s.value) + (s.unit ? " " + esc(s.unit) : "") + "</b>", s.edge ? "edge of the studied range" : ""];
      }), "doe-dg") +
        '<p class="doe-pred" style="margin-top:10px"><b>Expected ' + esc(raw) + " = " + fmt(p.fit, 5) + "</b>" + (p.pi ? " &nbsp;(a single new run is expected between " + rangeText(p.pi) + ")" : "") + "</p>" +
        '<p class="field-hint">Predictions in the studied range go from ' + rangeText(o.range) + ". " + (o.goal === "max" ? "Largest" : o.goal === "min" ? "Smallest" : "Closest") + " measured value: " + fmt(o.best_run.value, 5) + " (" + esc(o.best_run.label) + ").</p>" +
        o.notes.map(function (n) { return '<div class="alert ' + (n.level === "warn" ? "alert-error" : "alert-info") + '">' + esc(n.text) + "</div>"; }).join("");
    }
    return h + "</div>";
  }

  // Card for the design space: limits for several results at the same time.
  /* Overlay plot: the area where the limits of all results are fulfilled at the same time. */
  function overlayHtml() {
    var A = S.analysis, facs = A.factors, nums = facs.filter(function (f) { return f.type === "numeric"; });
    if (nums.length < 2) return "";
    var w = S.overlay || {}, lim = w.limits || {}, hold = w.hold || [], d = A.overlay;
    var ok = function (i) { return nums.some(function (f) { return f.index === i; }); };
    var x = ok(w.x) ? w.x : nums[0].index, y = ok(w.y) && w.y !== x ? w.y : nums.filter(function (f) { return f.index !== x; })[0].index;
    var pick = function (id, label, sel) {
      return '<label class="doe-g-sort">' + label + ' <select id="' + id + '">' + nums.map(function (f) { return '<option value="' + f.index + '"' + (f.index === sel ? " selected" : "") + ">" + esc(f.letter + ": " + f.name) + "</option>"; }).join("") + "</select></label>";
    };
    var h = '<div class="card" id="doe-ov-card"><h3>Overlay plot: where are all limits fulfilled at the same time?</h3>' +
      '<p class="field-hint">Enter the limits that your product must meet. Leave a field empty if there is no limit. The green area then shows the settings that fulfil all of them (the "design space").</p>';
    var open = A.results.filter(function (r) { var q = r.reduction || {}; return q.available && q.removed.length; });
    if (open.length) {
      h += '<div class="alert alert-info">These models still contain terms without a real effect: ' + esc(open.map(function (r) { return r.lhs_original; }).join(", ")) +
        '. Simplify them first, then the boundaries are more reliable. <button type="button" class="btn btn-secondary" id="btn-doe-ov-simplify">Simplify all models</button></div>';
    }
    h += table(["Result", "Measured", "At least (min.)", "At most (max.)"], A.results.map(function (r) {
      var l = lim[r.key] || {}, box = function (side, label) {
        return '<input type="text" inputmode="decimal" data-ov="' + side + '" data-key="' + esc(r.key) + '" value="' + esc(l[side] || "") + '" placeholder="no limit" aria-label="' + esc(label + " " + r.lhs_original) + '" style="width:110px">';
      };
      return ["<b>" + esc(r.lhs_original) + "</b>", rangeText(r.measured_range), box("min", "Minimum"), box("max", "Maximum")];
    }), "doe-dg") + '<div class="toolbar" style="margin-top:12px">' + pick("doe-ov-x", "x-axis", x) + pick("doe-ov-y", "y-axis", y) +
      facs.map(function (f, i) {
        var v = hold[i] != null && hold[i] !== "" ? hold[i] : f.type === "numeric" ? String(+f.center.toPrecision(10)) : f.levels[0];
        return '<label class="doe-g-sort' + (f.index === x || f.index === y ? " hidden" : "") + '" data-ovhold="' + i + '">' + esc(f.name + (f.unit ? " [" + f.unit + "]" : "")) + " fixed at " + (f.type === "numeric"
          ? '<input type="text" inputmode="decimal" data-ovh="' + i + '" value="' + esc(v) + '" style="width:90px">'
          : '<select data-ovh="' + i + '">' + f.levels.map(function (l) { return "<option" + (l === v ? " selected" : "") + ">" + esc(l) + "</option>"; }).join("") + "</select>") + "</label>";
      }).join("") + "</div>" +
      '<label class="checkbox-label" style="display:block;margin:10px 0"><input type="checkbox" id="doe-ov-safe"' + (w.safe ? " checked" : "") + '> With safety margin: also a single new run should meet the limits, not only the average</label>' +
      '<div class="action-bar" style="margin:0 0 14px"><button type="button" class="btn btn-primary" id="btn-doe-overlay">Show overlay plot</button></div>';
    if (d && d.error) h += '<div class="alert alert-error">' + esc(d.error) + "</div>";
    if (d && !d.error) {
      var pct = d.share <= 0 ? "0" : d.share >= 1 ? "100" : d.share < 0.01 ? "less than 1" : d.share > 0.99 ? "more than 99" : String(Math.round(d.share * 100));
      h += '<div class="alert ' + (d.share > 0 ? "alert-info" : "alert-error") + '">' + (d.share > 0 ? "<b>" + pct + " % of this map fulfils all limits.</b>" : "<b>No setting in this map fulfils all limits.</b> " +
        (d.possible ? "It is possible with other fixed values: see the setting below." : "It is not possible anywhere in the studied range: relax a limit" + (d.safe ? ", switch off the safety margin" : "") + " or study other levels.")) +
        (d.held.length ? " Fixed: " + esc(d.held.join(", ")) + "." : "") + "</div>" +
        '<div class="doe-plot" data-plot="overlay"></div><div class="chart-actions"><button type="button" class="btn btn-secondary btn-doe-png" data-png="overlay">&#11015; PNG (report)</button>' +
        (plotly() ? ' <button type="button" class="btn btn-secondary btn-doe-svg" data-svg="overlay">&#11015; SVG</button>' : "") + "</div>";
      h += "<h4>" + (d.possible ? "Setting with the largest distance to the limits" : "Setting that comes closest to the limits") + " (whole studied range)</h4><p>" + d.best.settings.map(function (s) {
        return esc(s.name) + ": " + (s.free ? "free to choose" : "<b>" + esc(typeof s.value === "number" ? fmt(s.value, 4) : s.value) + (s.unit ? " " + esc(s.unit) : "") + "</b>");
      }).join(" &nbsp;·&nbsp; ") + "</p>" + table(["Result", "Limit", "Expected average", "A single new run"], d.best.predictions.map(function (p) {
        return [esc(p.label), esc(p.limits.join(" and ") || "–"), "<b>" + fmt(p.fit, 4) + "</b>", rangeText(p.pi) || "–"];
      }), "doe-dg");
      d.notes.forEach(function (n) { h += '<div class="alert alert-error">' + esc(n) + "</div>"; });
      h += '<p class="field-hint">' + (d.safe ? "With safety margin: the whole range expected for a single new run lies inside the limits." : "Without safety margin the green area refers to the average. Directly on a boundary line about half of the single runs would miss that limit, so stay away from the lines or tick the safety margin.") +
        " The area is calculated from the models: confirm the chosen setting with a new experiment.</p>";
    }
    return h + "</div>";
  }
  function readOverlay() {
    var o = { on: true, x: +$("doe-ov-x").value, y: +$("doe-ov-y").value, hold: [], limits: {}, safe: $("doe-ov-safe").checked };
    document.querySelectorAll("#doe-ov-card [data-ovh]").forEach(function (el) { o.hold[+el.getAttribute("data-ovh")] = el.value.trim(); });
    document.querySelectorAll("#doe-ov-card [data-ov]").forEach(function (el) {
      var k = el.getAttribute("data-key");
      if (el.value.trim()) (o.limits[k] = o.limits[k] || {})[el.getAttribute("data-ov")] = el.value.trim();
    });
    return o;
  }
  /* The entries are kept when the page is drawn again (other result, other model). */
  function keepOverlay() { if ($("doe-ov-card")) { var on = S.overlay && S.overlay.on; S.overlay = readOverlay(); S.overlay.on = !!on; } }
  function showOverlay() {
    var probs = [];
    var bad = function (el, msg, fix) { probs.push({ msg: msg, where: "Step 4 › Overlay plot", el: el, fix: fix, short: "Check this value" }); };
    document.querySelectorAll("#doe-ov-card input[type=text]").forEach(function (el) {
      if (el.closest(".hidden")) return;
      var v = el.value.trim();
      if (v ? !fin(num(v)) : el.hasAttribute("data-ovh")) bad(el, v ? "'" + v + "' is not a number." : "A fixed value is missing.", "Enter a number, e.g. 80 or 6,5.");
    });
    var o = readOverlay();
    if (o.x === o.y) bad($("doe-ov-y"), "Both axes show the same factor.", "Select a different factor for one of the axes.");
    if (!probs.length && !Object.keys(o.limits).length) bad(document.querySelector("#doe-ov-card [data-ov]"), "No limit was entered.", "Enter at least one limit, e.g. a minimum for the first result.");
    if (probs.length) { showProblems("The overlay plot cannot be drawn yet", "", probs); return; }
    S.overlay = o;
    analyze(true);
  }
  // Draws the map with the allowed area.
  function overlayPlot(el, d) {
    var L = baseLayout("Overlay plot – all limits together<br><span style='font-size:11px;color:#53645f'>Green = all limits fulfilled, grey = at least one is not" + (d.held.length ? " · fixed: " + esc(d.held.join(", ")) : "") + (d.safe ? " · with safety margin" : "") + "</span>");
    var colors = ["#2a78d6", "#eb6834", "#6250d6", "#008300", "#e34948", "#eda100", "#e87ba4", "#52514e"], dash = ["solid", "dash", "dashdot", "dot"];
    var GREEN = "#9fd8a8", GREY = "#d5d9d7", span = function (a) { return [a[0], a[a.length - 1]]; };
    L.margin.t = 80; L.margin.b = 120; L.height = 500; L.plot_bgcolor = d.share >= 1 ? GREEN : GREY;
    L.xaxis = axis(d.xname); L.yaxis = axis(d.yname);
    L.xaxis.range = span(d.x); L.yaxis.range = span(d.y); L.xaxis.showgrid = L.yaxis.showgrid = false;
    L.showlegend = true; L.legend = { orientation: "h", x: 0, y: -0.22, yanchor: "top" };
    var T = [];
    if (d.share > 0 && d.share < 1) {
      T.push({ type: "contour", x: d.x, y: d.y, z: d.total, showscale: false, hoverinfo: "skip", showlegend: false, line: { width: 0 }, autocontour: false,
        zauto: false, zmin: -1, zmax: 1, colorscale: [[0, GREY], [0.499, GREY], [0.501, GREEN], [1, GREEN]], contours: { start: 0, end: 0, size: 1, coloring: "fill" } });
    }
    d.rules.forEach(function (r, i) {
      var c = colors[i % colors.length], s = dash[i % dash.length];
      if (r.crosses) {
        T.push({ type: "contour", x: d.x, y: d.y, z: r.margin, showscale: false, hoverinfo: "skip", showlegend: false, autocontour: false, colorscale: [[0, c], [1, c]],
          contours: { start: 0, end: 0, size: 1, coloring: "none" }, line: { color: c, width: 2.5, dash: s } });
      }
      T.push({ type: "scatter", mode: "lines", x: [null], y: [null], name: r.label + (r.crosses ? "" : r.always ? " (fulfilled everywhere)" : " (fulfilled nowhere)"), line: { color: c, width: 2.5, dash: s } });
    });
    T.push({ type: "heatmap", x: d.x, y: d.y, z: d.total, opacity: 0, showscale: false, customdata: d.x.length ? d.y.map(function (_y, j) { return d.x.map(function (_x, i) { return d.values.map(function (v) { return v.z[j][i]; }).concat(d.total[j][i] >= 0 ? "all limits fulfilled" : "not all limits fulfilled"); }); }) : [],
      hovertemplate: esc(d.xname) + " = %{x:.4g}<br>" + esc(d.yname) + " = %{y:.4g}<br>" + d.values.map(function (v, i) { return esc(v.label) + ": %{customdata[" + i + "]:.4g}"; }).join("<br>") + "<br><b>%{customdata[" + d.values.length + "]}</b><extra></extra>" });
    el.style.minHeight = "500px";
    drawPlot(el, T, L, CONFIG);
  }

  function factorOfLetter(ch) { var i = LETTERS.indexOf(ch); return S.analysis.factors[i]; }
  function termName(label) {
    if (label === "CtPt") return "Center point indicator (curvature)";
    var out = [], i = 0;
    while (i < label.length) {
      var f = factorOfLetter(label[i]);
      if (label[i + 1] === "²") { out.push((f ? f.name : label[i]) + "²"); i += 2; } else { out.push(f ? f.name : label[i]); i += 1; }
    }
    return out.join(" × ");
  }

  function table(head, rows, cls) {
    return '<div class="table-scroll"><table class="data-table ' + (cls || "") + '"><thead><tr>' + head.map(function (h) { return "<th>" + h + "</th>"; }).join("") +
      "</tr></thead><tbody>" + rows.map(function (r) { return "<tr>" + r.map(function (c) { return "<td>" + c + "</td>"; }).join("") + "</tr>"; }).join("") + "</tbody></table></div>";
  }

  // ===== STEP 4: SHOW ALL RESULTS =====
  // Puts explanation, graphs, ANOVA, coefficients, equation and prediction on the page.
  function renderResults() {
    var A = S.analysis, res = A.results.filter(function (r) { return r.key === S.current; })[0];
    var fit = res.fit, alpha = fit.alpha, html = "";
    var oldExpert = document.getElementById("doe-expert");
    if (oldExpert) S.expertOpen = oldExpert.open;
    if (window.Plotly && plotly()) document.querySelectorAll("#results-doe .doe-plot").forEach(function (el) { try { window.Plotly.purge(el); } catch (_e) { /* */ } });

    if (A.results.length > 1) {
      html += '<p class="field-hint" style="margin:0 0 6px">Choose the result you want to look at:</p><div class="seg-toggle doe-resp-tabs" role="tablist">' + A.results.map(function (r) {
        return '<button type="button" data-resp="' + esc(r.key) + '" class="' + (r.key === S.current ? "active" : "") + '">' + esc(r.lhs) + "</button>";
      }).join("") + "</div>";
    }
    (A.notes || []).forEach(function (n) { html += '<div class="alert alert-info">' + esc(n) + "</div>"; });

    // Plain-language interpretation
    var it = res.interpretation || { points: [] }, red = res.reduction || {};
    html += '<div class="g5w-interp"><h3>In plain words &ndash; ' + esc(res.lhs) + "</h3>" +
      (it.headline ? '<p class="g5w-headline">Most important finding: ' + esc(it.headline) + "</p>" : "") +
      "<ul>" + it.points.filter(function (p) { return p.text !== it.headline; }).map(function (p) { return '<li class="lv-' + esc(p.level) + '">' + esc(p.text) + "</li>"; }).join("") + "</ul>" +
      '<div class="action-bar">' +
      (red.available && red.removed.length ? '<button type="button" class="btn btn-primary" id="btn-doe-apply-red">Simplify model (recommended)</button>' : "") +
      '<button type="button" class="btn btn-download" id="btn-doe-zip">&#11015; Download results (ZIP)</button></div>' +
      '<p class="field-hint">"Significant" means: the effect is larger than what the normal scatter of the measurements would produce by chance (p &lt; ' + alpha + '). Simplifying removes terms without a real effect, which makes the remaining conclusions more reliable.</p></div>';

    html += exampleHtml(res);
    html += '<div class="kpi-grid kpi-grid-6">' + [
      ["Runs n", String(fit.n)], ["R²", fmt(fit.r2, 4)], ["R² adjusted", fmt(fit.r2_adj, 4)], ["R² predicted", fmt(fit.r2_pred, 4)],
      ["S (root MSE)", fmt(fit.s, 4)], ["Error df", String(fit.anova.error.df)]
    ].map(function (k, i) { return '<div class="kpi-card' + (i === 2 ? " kpi-highlight" : "") + '"><span class="kpi-label">' + k[0] + '</span><span class="kpi-value">' + k[1] + "</span></div>"; }).join("") + "</div>";

    // Plots
    var facs = A.factors, P = res.plots, numIdx = facs.filter(function (f) { return f.type === "numeric"; }).map(function (f) { return f.index; });
    html += '<div class="doe-plots">';
    var cards = [["pareto", "Which terms matter most? (Pareto chart of effects)", "Bars that cross the red line are significant."],
                 ["main_effects", "Main effects", "A steep line = strong effect of this factor; a flat line = little effect."],
                 ["interactions", "Interactions", "Parallel lines = no interaction; crossing or diverging lines = the factors influence each other."],
                 ["contour", "Contour plot (predicted response)", "Shows the predicted result for every combination of two factors."],
                 ["residuals", "Residuals vs. fitted values", "Points should scatter randomly around zero without a pattern."],
                 ["normal_plot", "Normal probability plot of the residuals", "Checks the normal distribution: the points should lie roughly on the dashed line."],
                 ["residuals_run_order", "Residuals vs. run order", "Checks whether something changed during the experiment. Only meaningful if the runs were carried out in this order (not for textbook data)."]];
    var dg = res.diagnostics || { points: [] };
    cards.forEach(function (c) {
      if (c[0] === "interactions" && !(P.interaction && P.interaction.panels.length)) return;
      if (c[0] === "contour" && !P.contour) return;
      if ((c[0] === "normal_plot" || c[0] === "residuals_run_order") && !dg.points.length) return;
      if (c[0] === "residuals_run_order" && !dg.run_order_known) return;
      if (c[0] === "residuals") html += diagnosticsHtml(res.diagnostics);
      html += '<div class="card chart-card"><h3>' + c[1] + '</h3><p class="field-hint" style="margin-top:0">' + c[2] + "</p>";
      if (c[0] === "contour") {
        var sel = function (id, v) { return '<select id="' + id + '">' + numIdx.map(function (i) { return '<option value="' + i + '"' + (i === v ? " selected" : "") + ">" + esc(facs[i].name) + "</option>"; }).join("") + "</select>"; };
        html += '<div class="toolbar" style="margin-bottom:8px"><label class="g5g-inl">x-axis ' + sel("doe-cx", P.contour.x_index) + '</label><label class="g5g-inl">y-axis ' + sel("doe-cy", P.contour.y_index) + "</label>" +
          '<span class="field-hint">Other factors held at the prediction settings.</span></div>';
      }
      html += '<div class="doe-plot" data-plot="' + c[0] + '"></div>' +
        '<div class="chart-actions"><button type="button" class="btn btn-secondary btn-doe-png" data-png="' + c[0] + '">&#11015; PNG (report)</button>' +
        (plotly() ? ' <button type="button" class="btn btn-secondary btn-doe-svg" data-svg="' + c[0] + '">&#11015; SVG</button>' : "") + "</div></div>";
    });
    html += "</div>" + transformHtml(res) + optimumHtml(res) + overlayHtml();

    // Prediction
    var pv = S.predict || facs.map(function (f) { return f.type === "numeric" ? String(+f.center.toPrecision(10)) : f.levels[0]; });
    html += '<div class="card"><h3>Prediction: what result do I expect for a setting?</h3><div class="form-grid form-grid-4">' + facs.map(function (f, i) {
      var ctl = f.type === "numeric"
        ? '<input type="text" inputmode="decimal" data-pred="' + i + '" value="' + esc(pv[i]) + '">'
        : '<select data-pred="' + i + '">' + f.levels.map(function (l) { return "<option" + (l === pv[i] ? " selected" : "") + ">" + esc(l) + "</option>"; }).join("") + "</select>";
      return '<div class="form-field"><label>' + esc(f.letter + ": " + f.name + (f.unit ? " [" + f.unit + "]" : "")) + "</label>" + ctl +
        (f.type === "numeric" ? '<span class="field-hint">studied: ' + esc(fmt(f.low, 6)) + " – " + esc(fmt(f.high, 6)) + "</span>" : "") + "</div>";
    }).join("") + '</div><div class="action-bar" style="margin-top:0"><button type="button" class="btn btn-primary" id="btn-doe-predict">Predict</button>';
    if (res.prediction) {
      var pr = res.prediction;
      html += '<span class="doe-pred"><b>' + esc(pr.original ? res.lhs_original : res.lhs) + " = " + fmt((pr.original || pr).fit, 6) + "</b>" +
        ((pr.original || pr).ci && (pr.original || pr).pi ? " &nbsp;" + (100 - 100 * alpha) + " % CI " + rangeText((pr.original || pr).ci) + " &nbsp;" + (100 - 100 * alpha) + " % PI " + rangeText((pr.original || pr).pi) : "") +
        (pr.original ? ' <span class="field-hint">(converted back from ' + esc(res.lhs) + " = " + fmt(pr.fit, 5) + ")</span>" : "") +
        (pr.note ? ' <span class="badge badge-warn">' + esc(pr.note) + "</span>" : "") + "</span>";
    }
    html += '</div><p class="field-hint">CI = range of the mean, PI = range in which a single new run is expected. Settings outside the studied range are extrapolations and unreliable.</p></div>';

    // Expert section (collapsed by default)
    html += '<details class="g5w-expert" id="doe-expert"' + (S.expertOpen ? " open" : "") + "><summary>Detailed statistics for experts: model terms, coefficients, ANOVA, equations, runs</summary>";
    var msgs = fit.warnings || [];
    html += msgs.map(function (m) { return '<div class="alert ' + (/No degrees|not hierarchical/.test(m) ? "alert-error" : "alert-info") + '">' + esc(m) + "</div>"; }).join("");
    var avail = res.available_terms, cur = S.terms[res.key] || res.terms;
    html += '<div class="card"><h3>Model terms &ndash; ' + esc(res.lhs) + '</h3><div class="doe-checks doe-terms">' + avail.map(function (t) {
      return '<label class="g5d-chk"><input type="checkbox" data-term="' + esc(t) + '"' + (cur.indexOf(t) >= 0 ? " checked" : "") + "> <b>" + esc(t) + "</b> " + esc(termName(t)) + "</label>";
    }).join("") + "</div>";
    var hasCenters = A.design_type === "2k" && fit.curvature;
    if (hasCenters) html += '<label class="g5d-chk"><input type="checkbox" id="doe-ct"' + (fit.curvature_term ? " checked" : "") + "> CtPt: separate curvature from the error (center point indicator in the model)</label>";
    html += '<p class="field-hint">Unticked terms are pooled into the residual error. Hierarchy: keep the main effects of every interaction (and A for A²).</p>';
    if (red.available) {
      html += '<p class="doe-suggest">' + (red.removed.length
        ? "Suggestion (α = " + alpha + "): remove " + red.removed.map(function (r) { return "<b>" + esc(r.term) + "</b> (p = " + fmtP(r.p) + ")"; }).join(", ") + ". Remaining: " + esc(red.labels.join(", ") || "–") + (red.keep_curvature ? " + CtPt" : "") + "."
        : "Suggestion: all removable terms are significant at α = " + alpha + " – keep the model.") + "</p>";
    } else if (red.note) {
      html += '<p class="field-hint">' + esc(red.note) + "</p>";
    }
    html += '<div class="action-bar"><button type="button" class="btn btn-primary" id="btn-doe-refit">Update model</button>' +
      '<button type="button" class="btn btn-accent-outline" id="btn-doe-reset-model">Back to start model</button></div></div>';

    var crit = fit.pvalues_available;
    html += '<div class="card"><h3>Effects and coefficients (coded units)</h3>' + table(
      ["Term", "Factor(s)", "Effect", "Coefficient", "SE coef.", "t", "p"],
      fit.coefficients.map(function (c) {
        var sig = crit && fin(c.p) && c.p < alpha && c.term !== "Intercept";
        return [esc(c.term), esc(c.name), fmt(c.effect, 5), fmt(c.coef, 6), fmt(c.se_coef, 4), fmt(c.t, 4), (sig ? "<b>" : "") + fmtP(c.p) + (sig ? "</b>" : "")];
      })) + '<p class="field-hint">Effect = change of the response when the term goes from −1 to +1 = 2 × coefficient (two-level terms). Coded: x<sub>coded</sub> = (x − (low + high)/2) / ((high − low)/2). Bold p &lt; α.</p></div>';

    var an = fit.anova, rows = [];
    var row = function (r, indent, name) { return [(indent ? "&nbsp;&nbsp;&nbsp;" : "") + esc(r.source), esc(name || ""), fmt(r.ss, 6), String(r.df), fmt(r.ms, 6), fmt(r.F, 5), fmtP(r.p)]; };
    rows.push(row(an.model));
    an.terms.forEach(function (r) { rows.push(row(r, true, r.name)); });
    rows.push(row(an.error));
    if (an.lack_of_fit) rows.push(row(an.lack_of_fit, true));
    if (an.pure_error) rows.push(row(an.pure_error, true));
    rows.push(row(an.total));
    html += '<div class="card"><h3>ANOVA (adjusted sums of squares)</h3>' + table(["Source", "Factor(s)", "SS", "df", "MS", "F", "p"], rows) +
      (fit.curvature ? '<p class="doe-suggest">Curvature test (center points vs. factorial points): ȳ<sub>factorial</sub> = ' + fmt(fit.curvature.mean_factorial, 6) + ", ȳ<sub>center</sub> = " + fmt(fit.curvature.mean_center, 6) +
        ", SS = " + fmt(fit.curvature.ss, 5) + ", F = " + fmt(fit.curvature.F, 4) + " (vs. " + esc(fit.curvature.tested_against) + ", df = " + fit.curvature.df_test + "), p = " + fmtP(fit.curvature.p) +
        (fit.curvature.significant ? " → <b>curvature significant – extend the plan to 3 levels.</b>" : (fin(fit.curvature.p) ? " → no significant curvature." : "")) + "</p>" : "") +
      (fit.lenth ? '<p class="field-hint">No error df: Lenth PSE = ' + fmt(fit.lenth.pse, 4) + (fin(fit.lenth.me) ? ", margin of error ME = " + fmt(fit.lenth.me, 4) + ", SME = " + fmt(fit.lenth.sme, 4) : "") + " (orientation only).</p>" : "") + "</div>";

    html += '<div class="card"><h3>Model equation</h3><p><b>Coded units:</b></p><pre class="meta-pre">' + esc(res.equations.coded) + "\n" + esc(res.equations.coded_legend) +
      '</pre><p style="margin-top:10px"><b>Real units:</b></p><pre class="meta-pre">' + res.equations.real.map(function (e) { return esc(e.text); }).join("\n") +
      '</pre><p class="field-hint">Real-unit coefficients depend on the units and the centre of the coding: use the coded coefficients to compare the importance of factors.</p></div>';

    var keyCols = Object.keys(A.assignment.reduce(function (o, a) { Object.keys(a.responses).forEach(function (k) { o[k] = 1; }); return o; }, {}));
    html += '<div class="card"><h3>Runs used in the analysis</h3>' + table(
      ["File / row", "Run order", "Std order", "Point type"].concat(keyCols.map(esc)).concat(["Fitted (" + esc(res.key) + ")", "Residual"]),
      A.assignment.map(function (a, i) {
        var rr = res.runs[i] || {};
        return [esc(a.file), a.run_order == null ? "–" : a.run_order, a.std_order == null ? "–" : a.std_order, esc(a.point_type || "–")]
          .concat(keyCols.map(function (k) { return fmt(a.responses[k], 6); })).concat([fmt(rr.fitted, 6), fmt(rr.residual, 4)]);
      })) + "</div>";
    html += '<div class="card"><h3>Metadata</h3><pre class="meta-pre">' + esc((A.meta_lines || []).join("\n")) + "</pre></div>";
    html += "</details>";

    var box = $("results-doe");
    box.innerHTML = html;
    box.classList.remove("hidden");
    drawPlots(res);
  }

  // ===== DOE GRAPHS WITH PLOTLY =====
  /* ----------------------------------------------------------------------- *
   * DoE graphs (Plotly direct; PNG fallback)
   * ----------------------------------------------------------------------- */
  var FONT = "-apple-system, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif";
  var COLORS = ["#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#56B4E9", "#000000"];
  function baseLayout(title, h) {
    return { title: { text: title, x: 0.01, xanchor: "left", y: 1, yref: "container", yanchor: "top", pad: { t: 12 }, font: { size: 15 } }, font: { family: FONT, size: 12, color: "#1c2825" },
      paper_bgcolor: "#ffffff", plot_bgcolor: "#ffffff", height: h || 420, margin: { l: 70, r: 24, t: 60, b: 60 }, hovermode: "closest" };
  }
  function axis(title, extra) { return Object.assign({ title: { text: title }, showline: true, linecolor: "#444", gridcolor: "rgba(154,165,161,0.35)", zeroline: false, automargin: true }, extra || {}); }
  var CONFIG = { responsive: true, displaylogo: false, modeBarButtonsToRemove: ["lasso2d", "select2d", "sendDataToCloud"], toImageButtonOptions: { format: "png", scale: 3 } };

  /* Dark mode of the page: the DoE graphs get the same surface and text colours as the graphs in web/graphs/. */
  var DARK = { "#ffffff": "#161b22", "#fff": "#161b22", "#1c2825": "#e6edf3", "#53645f": "#8b949e", "#444": "#8b949e", "#7b8784": "#8b949e", "#2c6e5d": "#3fb950", "#0072b2": "#58a6ff", "#c0392b": "#f85149" };
  function drawPlot(el, traces, layout, config) {
    if (document.documentElement.getAttribute("data-theme") === "dark") {
      layout = JSON.parse(JSON.stringify(layout).replace(/#[0-9a-f]{6}|#(?:fff|444)\b/gi, function (c) { return DARK[c.toLowerCase()] || c; }));
      traces = JSON.parse(JSON.stringify(traces).replace(/#(?:2c6e5d|0072b2|c0392b)/gi, function (c) { return DARK[c.toLowerCase()]; }));
    }
    window.Plotly.newPlot(el, traces, layout, config);
  }
  // Draws all graphs of the chosen result; without Plotly pictures are shown.
  function drawPlots(res) {
    var P = res.plots, useP = plotly();
    document.querySelectorAll("#results-doe .doe-plot").forEach(function (el) {
      var kind = el.getAttribute("data-plot");
      if (!useP) {
        var b64 = kind === "overlay" ? S.analysis.overlay.png : res.png[kind];
        el.innerHTML = b64 ? '<img class="chart-img" alt="' + esc(kind) + '" src="data:image/png;base64,' + b64 + '">' : '<p class="field-hint">No graph.</p>';
        return;
      }
      try {
        if (kind === "pareto") pareto(el, P.pareto, res.lhs);
        else if (kind === "main_effects") mainEffects(el, P.main);
        else if (kind === "interactions") interactions(el, P.interaction);
        else if (kind === "residuals") residuals(el, P.residuals);
        else if (kind === "normal_plot") diagPlot(el, res.diagnostics, true);
        else if (kind === "residuals_run_order") diagPlot(el, res.diagnostics, false);
        else if (kind === "contour") contour(el, P.contour);
        else if (kind === "overlay") overlayPlot(el, S.analysis.overlay);
      } catch (err) {
        el.innerHTML = '<p class="g5g-err">Graph could not be drawn: ' + esc(err.message) + "</p>";
      }
    });
  }

  var SIG_COLOR = "#2c6e5d", NS_COLOR = "#c4ccc9", LIMIT_COLOR = "#c0392b", LEVEL_COLORS = ["#0072B2", "#D55E00", "#7a7a7a"];
  function sigText(sig, p) {
    if (sig === null || sig === undefined) return "";
    if (!sig) return "not significant";
    return "significant" + (fin(p) ? (p < 0.001 ? " (p < 0.001)" : " (p = " + p.toFixed(3) + ")") : "");
  }
  function signed(v) { return (v > 0 ? "+" : "") + fmt(v, 3); }

  // Pareto chart: length of the bar = strength of the influence, red line = significance limit.
  function pareto(el, d, lhs) {
    var n = d.values.length, rev = function (a) { return (a || []).slice().reverse(); };
    var vals = rev(d.values), names = rev(d.names || d.labels), eff = rev(d.effects), sig = rev(d.sig), pv = rev(d.pvals), terms = rev(d.terms);
    var vmax = Math.max.apply(null, vals.concat(fin(d.line) ? [d.line] : [0])) || 1;
    var L = baseLayout("Which terms matter most? – " + lhs + "<br><span style='font-size:11px;color:#53645f'>Longer bar = stronger effect · ▲ raises, ▼ lowers the response when the term goes from low to high" +
      (d.note ? " · " + esc(d.note) : "") + "</span>", Math.max(300, 40 * n + 170));
    L.xaxis = axis(d.xlabel, { range: [0, vmax * 1.08] });
    L.yaxis = axis("", { automargin: true, showline: false, tickfont: { size: 13 }, categoryorder: "array", categoryarray: names });
    L.margin.l = 20; L.margin.t = 90;
    L.barmode = "overlay"; L.bargap = 0.35;
    L.showlegend = true;
    L.legend = { orientation: "h", x: 0, xanchor: "left", y: 0, yanchor: "bottom", yref: "container" }; L.margin.b = 100;
    L.shapes = []; L.annotations = [];
    var group = function (want, label, color) {
      var idx = vals.map(function (_v, i) { return i; }).filter(function (i) { return !!sig[i] === want; });
      return { type: "bar", orientation: "h", name: label, x: idx.map(function (i) { return vals[i]; }), y: idx.map(function (i) { return names[i]; }),
        marker: { color: color },
        customdata: idx.map(function (i) { return [terms[i], signed(eff[i]), fin(pv[i]) ? fmtP(pv[i]) : "–"]; }),
        hovertemplate: "<b>%{y}</b> (%{customdata[0]})<br>effect %{customdata[1]}<br>bar %{x:.3g}<br>p = %{customdata[2]}<extra></extra>" };
    };
    var traces = [group(true, "significant", SIG_COLOR), group(false, "not significant", NS_COLOR)];
    L.margin.r = 150;
    names.forEach(function (nm, i) {
      L.annotations.push({ xref: "paper", yref: "y", x: 1.01, y: nm, xanchor: "left", showarrow: false,
        text: (eff[i] > 0 ? "▲ " : "▼ ") + "effect " + signed(eff[i]), font: { size: 12, color: sig[i] ? SIG_COLOR : "#7b8784" } });
    });
    L.annotations.push({ xref: "paper", yref: "paper", x: 1.01, y: 1, xanchor: "left", yanchor: "bottom", showarrow: false, text: "<b>effect (low → high)</b>", font: { size: 11, color: "#53645f" } });
    if (fin(d.line)) {
      L.shapes.push({ type: "line", xref: "x", yref: "paper", x0: d.line, x1: d.line, y0: 0, y1: 1, line: { color: LIMIT_COLOR, width: 2, dash: "dash" } });
      L.annotations.push({ xref: "x", yref: "paper", x: d.line, y: 1, yanchor: "bottom", xanchor: d.line > vmax * 0.7 ? "right" : "left", xshift: d.line > vmax * 0.7 ? -4 : 4, showarrow: false,
        text: "significance limit", font: { size: 11, color: LIMIT_COLOR }, bgcolor: "#fff" });
      traces.push({ type: "scatter", mode: "lines", x: [null], y: [null], name: "significance limit (" + esc(d.line_label) + ")", line: { color: LIMIT_COLOR, dash: "dash", width: 2 }, hoverinfo: "skip" });
    }
    if (fin(d.line2)) L.shapes.push({ type: "line", xref: "x", yref: "paper", x0: d.line2, x1: d.line2, y0: 0, y1: 1, line: { color: LIMIT_COLOR, width: 1.2, dash: "dot" } });
    drawPlot(el, traces, L, CONFIG);
  }

  function gridAxes(L, n, cols, ytitle, shareY) {
    var rows = Math.ceil(n / cols), gap = 0.08, w = (1 - gap * (cols - 1)) / cols, hgap = rows > 1 ? 0.24 : 0, h = (1 - hgap * (rows - 1)) / rows;
    for (var i = 0; i < n; i++) {
      var r = Math.floor(i / cols), c = i % cols, sx = i === 0 ? "" : String(i + 1);
      L["xaxis" + sx] = axis("", { domain: [c * (w + gap), c * (w + gap) + w], anchor: "y" + sx, range: [-1.4, 1.4] });
      L["yaxis" + sx] = axis(c === 0 ? ytitle : "", { domain: [1 - r * (h + hgap) - h, 1 - r * (h + hgap)], anchor: "x" + sx });
      if (shareY && i > 0) L["yaxis" + sx].matches = "y";
    }
  }
  function paddedRange(values) {
    var v = values.filter(fin), lo = Math.min.apply(null, v), hi = Math.max.apply(null, v), pad = (hi - lo) * 0.18 || Math.abs(hi) * 0.05 || 1;
    return [lo - pad, hi + pad];
  }

  // Main effects: mean per level of a factor.
  function mainEffects(el, d) {
    var n = d.panels.length, L = baseLayout("Main effects – " + d.ylabel + "<br><span style='font-size:11px;color:#53645f'>Steep line = strong effect · flat line = little effect · green = significant</span>", 420), traces = [];
    gridAxes(L, n, n, "Mean " + d.ylabel, true);
    L.margin.t = 135; L.height = 450;
    L.shapes = []; L.annotations = []; L.showlegend = d.center_mean != null;
    L.legend = { orientation: "h", x: 1, xanchor: "right", y: 1, yanchor: "bottom", yref: "container" };
    var all = [d.grand_mean];
    d.panels.forEach(function (p) { all = all.concat(p.means); });
    if (d.center_mean != null) all.push(d.center_mean);
    L.yaxis.range = paddedRange(all);
    d.panels.forEach(function (p, i) {
      var sx = i === 0 ? "" : String(i + 1), col = p.sig ? SIG_COLOR : (p.sig === false ? "#8a9692" : COLORS[0]);
      L["xaxis" + sx].title = { text: p.name };
      L["xaxis" + sx].tickvals = p.x; L["xaxis" + sx].ticktext = p.labels;
      traces.push({ type: "scatter", mode: "lines+markers+text", x: p.x, y: p.means, xaxis: "x" + sx, yaxis: "y" + sx, line: { color: col, width: p.sig ? 3.4 : 2.2 }, marker: { size: 9, color: col },
        text: p.means.map(function (m) { return fmt(m, 4); }),
        textposition: p.means.map(function (m) { return m >= Math.max.apply(null, p.means) ? "top center" : "bottom center"; }), textfont: { size: 11, color: col },
        showlegend: false, customdata: p.labels, hovertemplate: p.name + " = %{customdata}<br>mean = %{y:.5g}<extra></extra>" });
      L.shapes.push({ type: "line", xref: "x" + sx + " domain", yref: "y" + sx, x0: 0, x1: 1, y0: d.grand_mean, y1: d.grand_mean, line: { color: "#8c8b85", width: 1, dash: "dot" } });
      L.annotations.push({ xref: "x" + sx + " domain", yref: "y" + sx + " domain", x: 0, y: 1.03, xanchor: "left", yanchor: "bottom", showarrow: false,
        text: "<b>change " + signed(p.change) + "</b>" + (p.sig != null ? "<br>" + sigText(p.sig, p.p) : ""), align: "left", font: { size: 11, color: col } });
      if (d.center_mean != null && p.x.indexOf(0) < 0) {
        traces.push({ type: "scatter", mode: "markers", x: [0], y: [d.center_mean], xaxis: "x" + sx, yaxis: "y" + sx, marker: { symbol: "diamond", size: 11, color: COLORS[1] },
          name: "mean of center points", showlegend: i === 0, hovertemplate: "center points<br>mean = %{y:.5g}<extra></extra>" });
      }
    });
    L.annotations.push({ xref: "x domain", yref: "y", x: 1, y: d.grand_mean, xanchor: "right", yanchor: "top", showarrow: false, text: "overall mean", font: { size: 10, color: "#8c8b85" } });
    drawPlot(el, traces, L, CONFIG);
  }

  // Interactions: lines that are not parallel show that two factors influence each other.
  function interactions(el, d) {
    var n = d.panels.length, cols = Math.min(3, n), rows = Math.ceil(n / cols);
    var L = baseLayout("Interactions – " + d.ylabel + "<br><span style='font-size:11px;color:#53645f'>Parallel lines = no interaction · crossing or diverging lines = the factors influence each other</span>", 380 * rows + 140), traces = [];
    gridAxes(L, n, cols, "Mean " + d.ylabel, false);
    L.margin.t = 150; L.margin.r = 40;
    L.showlegend = false; L.annotations = [];
    d.panels.forEach(function (p, i) {
      var sx = i === 0 ? "" : String(i + 1), all = [];
      L["xaxis" + sx].title = { text: p.xname };
      L["xaxis" + sx].tickvals = p.x; L["xaxis" + sx].ticktext = p.labels;
      L["xaxis" + sx].range = [-1.3, 2.6];
      p.lines.forEach(function (ln, j) {
        var col = LEVEL_COLORS[j % LEVEL_COLORS.length];
        all = all.concat(ln.y);
        traces.push({ type: "scatter", mode: "lines+markers", x: ln.x, y: ln.y, xaxis: "x" + sx, yaxis: "y" + sx, name: ln.label,
          line: { color: col, width: 2.6 }, marker: { size: 8, color: col }, hovertemplate: ln.label + "<br>mean = %{y:.5g}<extra></extra>" });
        L.annotations.push({ xref: "x" + sx, yref: "y" + sx, x: ln.x[ln.x.length - 1], y: ln.y[ln.y.length - 1], xanchor: "left", xshift: 8, showarrow: false,
          text: esc(ln.label), font: { size: 11, color: col } });
      });
      L["yaxis" + sx].range = paddedRange(all);
      var tag = p.in_model ? sigText(p.sig, p.p) : "not in model", col2 = p.sig ? SIG_COLOR : "#53645f";
      L.annotations.push({ xref: "x" + sx + " domain", yref: "y" + sx + " domain", x: 0, y: 1.04, xanchor: "left", yanchor: "bottom", showarrow: false, align: "left",
        text: "<b>" + esc(p.title) + "</b>" + (tag ? "<br><span style='color:" + col2 + "'>" + esc(tag) + "</span>" : ""),
        font: { size: 11, color: p.sig ? SIG_COLOR : "#1c2825" } });
    });
    drawPlot(el, traces, L, CONFIG);
  }

  // Residuals: deviation between measured and calculated value.
  function residuals(el, d) {
    var L = baseLayout("Residuals versus fitted values<br><span style='font-size:11px;color:#53645f'>Points should scatter randomly around 0 · orange points (outside ±2 S) are worth checking</span>", 420);
    L.margin.t = 80;
    L.xaxis = axis(d.xlabel); L.yaxis = axis("Residual (observed − fitted)");
    L.shapes = [{ type: "line", xref: "paper", yref: "y", x0: 0, x1: 1, y0: 0, y1: 0, line: { color: LIMIT_COLOR, width: 1.2, dash: "dash" } }];
    L.annotations = [];
    var s2 = fin(d.s) ? 2 * d.s : null, inn = { x: [], y: [], t: [] }, out = { x: [], y: [], t: [] };
    d.fitted.forEach(function (f, i) { var tgt = (s2 && Math.abs(d.residuals[i]) > s2) ? out : inn; tgt.x.push(f); tgt.y.push(d.residuals[i]); tgt.t.push(d.labels[i]); });
    if (s2) {
      [-1, 1].forEach(function (sg) {
        L.shapes.push({ type: "line", xref: "paper", yref: "y", x0: 0, x1: 1, y0: sg * s2, y1: sg * s2, line: { color: "#8c8b85", width: 1, dash: "dot" } });
        L.annotations.push({ xref: "paper", yref: "y", x: 1, y: sg * s2, xanchor: "right", yanchor: "bottom", showarrow: false, text: (sg > 0 ? "+" : "−") + "2 S", font: { size: 10, color: "#8c8b85" } });
      });
      var m = Math.max.apply(null, d.residuals.map(Math.abs).concat([s2]));
      L.yaxis.range = [-m * 1.25, m * 1.25];
    }
    var traces = [{ type: "scatter", mode: "markers", x: inn.x, y: inn.y, text: inn.t, marker: { size: 10, color: "#0072B2", line: { color: "#fff", width: 1 } },
      hovertemplate: "run %{text}<br>fitted %{x:.5g}<br>residual %{y:.4g}<extra></extra>", showlegend: false }];
    if (out.x.length) traces.push({ type: "scatter", mode: "markers+text", x: out.x, y: out.y, text: out.t.map(function (t) { return "run " + t; }), textposition: "top right",
      textfont: { size: 11, color: "#D55E00" }, marker: { size: 12, color: "#D55E00", line: { color: "#fff", width: 1 } },
      hovertemplate: "%{text}<br>fitted %{x:.5g}<br>residual %{y:.4g}<extra></extra>", showlegend: false });
    drawPlot(el, traces, L, CONFIG);
  }

  function diagPlot(el, d, normal) {
    var pts = d.points.slice().sort(function (a, b) { return normal ? a.z - b.z : a.run_order - b.run_order; });
    var x = pts.map(function (p) { return normal ? p.z : p.run_order; }), y = pts.map(function (p) { return p.r; });
    var L = baseLayout((normal ? "Normal probability plot of the residuals" : "Residuals versus run order") + "<br><span style='font-size:11px;color:#53645f'>" +
      (normal ? "The points should lie roughly on the dashed line" : "There should be no trend over time") + "</span>", 420);
    L.margin.t = 80;
    L.xaxis = axis(normal ? "Expected value for a normal distribution" : "Run order"); L.yaxis = axis("Studentized residual");
    var lim = Math.max.apply(null, x.map(Math.abs)) * 1.15, line = { color: LIMIT_COLOR, width: 1.2, dash: "dash" };
    L.shapes = [normal ? { type: "line", x0: -lim, x1: lim, y0: -lim, y1: lim, line: line } : { type: "line", xref: "paper", x0: 0, x1: 1, y0: 0, y1: 0, line: line }];
    var m = Math.max.apply(null, y.map(Math.abs).concat([2])) * 1.2;
    L.yaxis.range = [-m, m];
    drawPlot(el, [{ type: "scatter", mode: normal ? "markers" : "lines+markers", x: x, y: y, text: pts.map(function (p) { return esc(p.label); }),
      line: { color: "#9aa5a1", width: 1 }, marker: { size: 10, color: "#0072B2", line: { color: "#fff", width: 1 } },
      hovertemplate: "%{text}<br>studentized residual %{y:.2f}<extra></extra>", showlegend: false }], L, CONFIG);
  }
  // Card "Are the assumptions fulfilled?" with the checks from doe_diagnostics().
  function diagnosticsHtml(d) {
    if (!d) return "";
    var sign = { good: "&#10003; OK", warn: "! please check", na: "– not possible" };
    return '<div class="card"><h3>Are the assumptions fulfilled? (diagnostic checking)</h3><div class="alert ' + (d.status === "warn" ? "alert-error" : "alert-info") + '">' + esc(d.summary) + "</div>" +
      (d.checks.length ? table(["Check", "Result", "Meaning"], d.checks.map(function (c) { return [esc(c.name), '<b class="doe-dg-' + c.status + '">' + sign[c.status] + "</b>", esc(c.text)]; }), "doe-dg") : "") +
      (d.excluded ? '<p class="field-hint">' + d.excluded + " run(s) are not used here: the model reproduces them exactly, so their residual is always 0.</p>" : "") +
      '<p class="field-hint">The F-test is only reliable if the residuals (measured − fitted) are random, normally distributed and equally large everywhere.</p></div>';
  }

  // Contour map: predicted result for two factors at the same time.
  function contour(el, d) {
    var L = baseLayout("Contour plot – " + d.zlabel + "<br><span style='font-size:11px;color:#53645f'>Colour = predicted result (yellow = high, purple = low)" + (d.held.length ? " · held: " + esc(d.held.join(", ")) : "") + "</span>", 500);
    L.margin.t = 80;
    L.xaxis = axis(d.xname); L.yaxis = axis(d.yname);
    drawPlot(el, [
      { type: "contour", x: d.x, y: d.y, z: d.z, colorscale: "Viridis", ncontours: 12, line: { width: 1, color: "rgba(255,255,255,0.7)" },
        contours: { showlabels: true, labelfont: { color: "#fff", size: 12 } },
        colorbar: { title: { text: d.zlabel, side: "right" } }, hovertemplate: d.xname + " = %{x:.4g}<br>" + d.yname + " = %{y:.4g}<br>predicted = %{z:.5g}<extra></extra>" },
      { type: "scatter", mode: "markers", x: d.points_x, y: d.points_y, marker: { color: "#fff", size: 9, line: { color: "#000", width: 1.2 } }, name: "design points", cliponaxis: false,
        hovertemplate: "run of the plan<extra></extra>", showlegend: false }
    ], L, CONFIG);
  }

  // ===== CLICKS AND CHANGES IN THE DOE TAB =====
  // Passes clicks in step 4 on to the matching action (simplify, prediction, download ...).
  /* ----------------------------------------------------------------------- *
   * Events
   * ----------------------------------------------------------------------- */
  function onResultsClick(e) {
    var t = e.target.closest("button");
    if (!t || !S.analysis) return;
    var res = S.analysis.results.filter(function (r) { return r.key === S.current; })[0];
    if (t.hasAttribute("data-resp")) { keepOverlay(); S.current = t.getAttribute("data-resp"); renderResults(); return; }
    if (t.id === "btn-doe-zip") { saveB64(S.analysis.zip, S.analysis.zip_name, "application/zip"); return; }
    if (t.id === "btn-doe-refit") {
      var sel = [];
      document.querySelectorAll("#results-doe [data-term]").forEach(function (cb) { if (cb.checked) sel.push(cb.getAttribute("data-term")); });
      if (!sel.length) {
        showProblems("No model term selected", "", [{ msg: "The model needs at least one term.", where: "Step 4 › Detailed statistics › Model terms", fix: "Tick at least one term (e.g. the main effects), then click 'Update model'.", el: document.querySelector("#results-doe .doe-terms") }]);
        return;
      }
      S.terms[res.key] = sel;
      var ct = $("doe-ct");
      if (ct) S.ct[res.key] = ct.checked;
      analyze(true);
      return;
    }
    if (t.id === "btn-doe-apply-red") {
      S.terms[res.key] = res.reduction.labels.slice();
      S.ct[res.key] = !!res.reduction.keep_curvature;
      analyze(true);
      return;
    }
    if (t.id === "btn-doe-reset-model") { delete S.terms[res.key]; delete S.ct[res.key]; analyze(true); return; }
    if (t.id === "btn-doe-overlay") { showOverlay(); return; }
    if (t.id === "btn-doe-ov-simplify") {
      S.analysis.results.forEach(function (q) {
        if (!q.reduction || !q.reduction.available || !q.reduction.removed.length) return;
        S.terms[q.key] = q.reduction.labels.slice(); S.ct[q.key] = !!q.reduction.keep_curvature;
      });
      analyze(true);
      return;
    }
    if (t.id === "btn-doe-optimum") {
      var goal = $("doe-opt-goal").value, tg = $("doe-opt-target");
      if (goal === "target" && !fin(num(tg.value))) {
        showProblems("The target value is missing", "", [{ msg: "Enter the result you want to reach.", where: "Step 4 › Best setting", fix: "Type a number without unit.", el: tg, short: "Number needed" }]);
        return;
      }
      S.optimize = { key: res.key, goal: goal, target: tg.value.trim() };
      analyze(true);
      return;
    }
    if (t.id === "btn-doe-predict") {
      var els = document.querySelectorAll("#results-doe [data-pred]"), probs = [];
      Array.prototype.forEach.call(els, function (el, i) {
        var f = S.analysis.factors[i];
        if (f.type !== "numeric") return;
        var n = num(el.value);
        if (n === null || isNaN(n)) probs.push({ msg: "Enter a number for " + f.name + ".", where: "Step 4 › Prediction › " + f.letter + ": " + f.name,
          fix: "Enter a value, e.g. " + fmt(f.center, 6) + " (middle of the studied range " + fmt(f.low, 6) + " – " + fmt(f.high, 6) + ").", el: el, short: "Number needed" });
      });
      if (probs.length) { showProblems("The prediction needs a value for every factor", "", probs); return; }
      S.predict = Array.prototype.map.call(els, function (el) { return el.value.trim(); });
      analyze(true);
      return;
    }
    if (t.hasAttribute("data-png")) {
      var kind = t.getAttribute("data-png"), b64 = kind === "overlay" ? S.analysis.overlay.png : res.png[kind];
      if (b64) saveB64(b64, (kind === "overlay" ? "" : res.key + "_") + kind + ".png", "image/png");
      return;
    }
    if (t.hasAttribute("data-svg")) {
      var el = document.querySelector('#results-doe .doe-plot[data-plot="' + t.getAttribute("data-svg") + '"]');
      if (el && plotly()) window.Plotly.downloadImage(el, { format: "svg", filename: res.key + "_" + t.getAttribute("data-svg"), width: el.clientWidth || 900, height: el.clientHeight || 450 });
    }
  }
  function onResultsChange(e) {
    unmark(e.target);
    if (e.target.id === "doe-ov-x" || e.target.id === "doe-ov-y") {
      document.querySelectorAll("#doe-ov-card [data-ovhold]").forEach(function (el) { var i = el.getAttribute("data-ovhold"); el.classList.toggle("hidden", i === $("doe-ov-x").value || i === $("doe-ov-y").value); });
      return;
    }
    if (e.target.id === "doe-opt-goal") { $("doe-opt-target").classList.toggle("hidden", e.target.value !== "target"); return; }
    if (e.target.id === "doe-transform") { S.transform[S.current] = e.target.value; S.predict = S.predict || null; analyze(true); return; }
    if (e.target.id === "doe-cx" || e.target.id === "doe-cy") {
      var x = +$("doe-cx").value, y = +$("doe-cy").value;
      if (x === y) {
        showProblems("Choose two different factors", "", [{ msg: "The x-axis and the y-axis of the contour plot show the same factor.", where: "Step 4 › Contour plot", fix: "Select a different factor for one of the two axes.", el: e.target }]);
        return;
      }
      S.contour = { x: x, y: y };
      if (!S.predict) S.predict = Array.prototype.map.call(document.querySelectorAll("#results-doe [data-pred]"), function (el) { return el.value.trim(); });
      analyze(true);
    }
  }
  function dataChanged() {
    if (S.done[4]) setStatus("You changed the data or the settings of step 3 – click 'Analyze results' again to update step 4.");
  }

  // ===== RESET EVERYTHING AND START =====
  /* ----------------------------------------------------------------------- *
   * Reset
   * ----------------------------------------------------------------------- */
  var EMPTY_DESC = {
    factors: [{ name: "", unit: "", type: "numeric", low: "", mid: "", high: "" }, { name: "", unit: "", type: "numeric", low: "", mid: "", high: "" }],
    design_type: "2k", center_points: 3, replicates: 1, randomize: true, seed: "", responses: DEFAULT_RESPONSES,
    model: { main: true, two_way: true, higher: false, quadratic: false }, constant_conditions: ""
  };
  function resetAll(silent) {
    S.files = []; S.plan = null; S.planZip = null; S.analysis = null; S.current = null; S.terms = {}; S.ct = {};
    S.grid = null; S.transform = {}; S.optimize = null; S.overlay = null; S.example = null; $("doe-skip-empty").checked = false;
    S.contour = null; S.predict = null; S.lastDesc = null; S.done = { 1: false, 2: false, 3: false, 4: false }; S.active = 1;
    writeDesc(EMPTY_DESC);
    renderFileList();
    $("doe-values").value = "";
    $("doe-allow-incomplete").checked = false;
    $("doe-alpha").value = "0.05";
    $("doe-plan-block").classList.add("hidden");
    var box = $("results-doe");
    if (window.Plotly && plotly()) box.querySelectorAll(".doe-plot").forEach(function (el) { try { window.Plotly.purge(el); } catch (_e) { /* */ } });
    box.innerHTML = ""; box.classList.add("hidden");
    setSource("values");
    clearMarks();
    if (!silent) setStatus("");
    refreshSteps();
  }
  // Connects all buttons of the DoE tab with their functions when the page loads.
  function init() {
    if (!$("panel-doe")) return;
    buildModal();
    $("doe-independence").textContent = INDEPENDENCE;
    $("doe-responses").innerHTML = RESPONSES.map(function (r) {
      return '<label class="g5d-chk"><input type="checkbox" id="doe-r-' + r[0] + '"> ' + esc(r[1]) + "</label>";
    }).join("");
    resetAll(true);

    $("doe-stepper").addEventListener("click", function (e) {
      var b = e.target.closest("[data-goto]");
      if (!b) return;
      var n = +b.getAttribute("data-goto");
      if (unlocked(n)) setActive(n); else explainLocked(n);
    });
    document.querySelectorAll("#panel-doe .g5w-step").forEach(function (card) {
      card.addEventListener("click", function (e) {
        var n = +card.getAttribute("data-step");
        if (card.classList.contains("is-locked")) { explainLocked(n); return; }
        if (S.active !== n && !e.target.closest("button")) setActive(n, true);
      });
    });

    // Step 1
    $("doe-factor-body").addEventListener("input", function (e) {
      unmark(e.target);
      updateRunCount();
      if (S.plan || S.done[2]) invalidateFrom(2, "You changed the factors – click 'Create plan' in step 2 again so that the plan matches.");
    });
    $("doe-factor-body").addEventListener("change", function (e) {
      if (e.target.getAttribute("data-k") === "type") {
        var list = readFactors();
        var i = +e.target.closest("tr").getAttribute("data-i");
        if (list[i].type === "categorical") list[i].levels = ["", ""];
        renderFactors(list);
        if (S.plan || S.done[2]) invalidateFrom(2, "You changed the factors – click 'Create plan' in step 2 again so that the plan matches.");
      }
    });
    $("doe-factor-body").addEventListener("click", function (e) {
      var rm = e.target.getAttribute && e.target.getAttribute("data-rm");
      if (rm === null || rm === undefined) return;
      var list = readFactors();
      if (list.length <= 2) {
        showProblems("This factor cannot be removed", "", [{ msg: "A DoE needs at least 2 factors.", where: "Step 1 › factor table", fix: "Change this row instead of removing it, or add another factor first." }]);
        return;
      }
      list.splice(+rm, 1);
      renderFactors(list);
      if (S.plan || S.done[2]) invalidateFrom(2, "You changed the factors – click 'Create plan' in step 2 again so that the plan matches.");
    });
    $("btn-doe-add-factor").addEventListener("click", function () {
      var list = readFactors();
      if (list.length >= 5) return;
      list.push({ name: "", unit: "", type: "numeric", low: "", mid: "", high: "" });
      renderFactors(list);
      unmark($("btn-doe-add-factor"));
      if (S.plan || S.done[2]) invalidateFrom(2, "You changed the factors – click 'Create plan' in step 2 again so that the plan matches.");
      var rows = $("doe-factor-body").querySelectorAll('[data-k="name"]');
      rows[rows.length - 1].focus();
    });
    $("btn-doe-step1").addEventListener("click", step1Next);

    // Step 2
    var planChanged = function (e) {
      if (e && e.target) unmark(e.target);
      updateRunCount();
      if (S.plan) invalidateFrom(2, "You changed the plan settings – click 'Create plan' again.");
    };
    $("doe-type").addEventListener("change", function (e) { syncType(false); planChanged(e); });
    ["doe-center", "doe-reps", "doe-seed"].forEach(function (id) { $(id).addEventListener("input", planChanged); });
    $("doe-randomize").addEventListener("change", planChanged);
    $("btn-doe-save").addEventListener("click", savePlanJson);
    $("doe-json-input").addEventListener("change", loadPlanJson);
    $("btn-doe-plan").addEventListener("click", function () { unmark($("btn-doe-plan")); createPlan(false); });
    $("btn-doe-plan-zip").addEventListener("click", function () { if (S.planZip) saveB64(S.planZip.b64, S.planZip.name, "application/zip"); });
    $("btn-doe-step2").addEventListener("click", step2Next);

    // Step 3
    ["values", "sieve", "csv"].forEach(function (k) { $("doe-src-" + k).addEventListener("click", function () { setSource(k); dataChanged(); }); });
    ["doe-grid-values", "doe-grid-sieve"].forEach(function (id) {
      $(id).addEventListener("input", onGridInput);
      $(id).addEventListener("keydown", onGridKey);
      $(id).addEventListener("paste", onGridPaste);
    });
    $("doe-grid-values").addEventListener("focusin", function (e) { if (e.target.hasAttribute("data-name")) e.target.select(); });
    $("doe-grid-values").addEventListener("click", function (e) {
      var c = e.target.getAttribute("data-delcol");
      if (c === null) return;
      var del = function () {
        S.grid.results.splice(+c, 1);
        S.grid.rows.forEach(function (r) { r.vals.splice(+c, 1); });
        renderGrid(); dataChanged();
      };
      if (S.grid.rows.some(function (r) { return r.vals[+c]; })) confirmBox("Remove this column?", "<p>All values of the column '" + esc(S.grid.results[+c]) + "' are removed.</p>", "Remove", del);
      else del();
    });
    $("btn-doe-add-result").addEventListener("click", function () {
      if (!S.grid) return;
      addResultColumn(); renderGrid(); dataChanged();
      document.querySelector('.doe-grid [data-name="' + (S.grid.results.length - 1) + '"]').focus();
    });
    $("doe-grid-sort").addEventListener("change", function (e) { if (S.grid) { S.grid.sort = e.target.value; S.grid.sortChosen = true; renderGrid(); } });
    $("doe-powder-only").addEventListener("change", function (e) { if (S.grid) { S.grid.powderOnly = e.target.checked; renderGrid(); } });
    $("doe-flow-cols").addEventListener("change", function (e) { if (S.grid) { S.grid.flow = e.target.checked; renderGrid(); } });
    $("doe-mesh-list").addEventListener("change", function () { if (S.grid) applyMeshList(); });
    $("doe-mesh-list").addEventListener("input", function (e) { unmark(e.target); });
    $("btn-doe-table-save").addEventListener("click", downloadTable);
    $("doe-table-input").addEventListener("change", loadTableFile);
    $("btn-doe-values-load").addEventListener("click", function () {
      if ($("doe-values").value.trim()) importTable($("doe-values").value, "text field");
      else showProblems("There is no text yet", "", [{ msg: "The text field is empty.", where: "Step 3 › Paste a complete table as text", fix: "Paste the table first.", el: $("doe-values") }]);
    });
    $("doe-file-input").addEventListener("change", async function (e) {
      try {
        var added = await readFiles(e.target.files || []);
        var names = S.files.map(function (f) { return f.name; }), skipped = [];
        added.forEach(function (f) { if (names.indexOf(f.name) < 0) S.files.push(f); else skipped.push(f.name); });
        if (S.files.length > MAX_RUNS) S.files = S.files.slice(0, MAX_RUNS);
        renderFileList();
        unmark($("doe-upload-label")); unmark($("doe-file-list"));
        dataChanged();
        if (skipped.length) showProblems("Some files were already in the list", "", [{ msg: "Already uploaded: " + skipped.join(", ") + ".", where: "Step 3 › file list", fix: "Nothing to do – each file is used once." }], true);
      } catch (err) {
        showProblems("A file could not be read", "", [{ msg: err.message, where: "Step 3 › Upload run CSV files", fix: "Check that the file is a CSV text file and not open in Excel." }]);
      }
      e.target.value = "";
    });
    $("doe-file-list").addEventListener("click", function (e) {
      var i = e.target.getAttribute("data-rm");
      if (i !== null) { S.files.splice(+i, 1); renderFileList(); dataChanged(); }
    });
    $("btn-doe-clear-files").addEventListener("click", function () { S.files = []; renderFileList(); dataChanged(); });
    ["doe-alpha", "doe-xmax"].forEach(function (id) { $(id).addEventListener("input", function (e) { unmark(e.target); dataChanged(); }); });
    $("doe-step-3").addEventListener("change", function (e) {
      if (e.target.type === "checkbox" || (e.target.tagName === "SELECT" && e.target.id !== "doe-grid-sort")) {
        unmark(e.target);
        var grp = e.target.closest("#doe-responses, .doe-checks");
        if (grp) unmark(grp);
        if (e.target.id === "doe-allow-incomplete") unmark(e.target);
        dataChanged();
      }
    });
    $("btn-doe-analyze").addEventListener("click", function () { analyze(false); });

    // Step 4
    $("results-doe").addEventListener("click", onResultsClick);
    $("results-doe").addEventListener("change", onResultsChange);
    $("results-doe").addEventListener("input", function (e) { unmark(e.target); });

    // Top bar
    $("btn-doe-example").addEventListener("click", chooseExample);
    $("btn-doe-project-save").addEventListener("click", saveProject);
    $("doe-project-input").addEventListener("change", loadProjectFile);
    ["input", "change", "click"].forEach(function (ev) { $("panel-doe").addEventListener(ev, function (e) { if (!e.target.closest("#doe-restore, .g5w-topbar")) autosave(); }); });
    offerRestore();
    new MutationObserver(function () {
      if (S.analysis && plotly()) drawPlots(S.analysis.results.filter(function (r) { return r.key === S.current; })[0]);
    }).observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    $("btn-doe-reset").addEventListener("click", function () {
      confirmBox("Start over?", "<p>All factors, the plan, uploaded files and results in this tab are removed.</p>", "Start over", function () { resetAll(false); forgetAutosave(); hideRestore(); setActive(1); });
    });
    refreshSteps();
  }

  document.addEventListener("DOMContentLoaded", init);
})();
