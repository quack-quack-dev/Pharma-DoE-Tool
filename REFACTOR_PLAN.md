# Refactor plan: Group 5 Powder Characterization Tool

Branch: `KIIA-refactor-cleanup`, created from `origin/KIIA-prototype` at `abbda64` (tool version v1.3).
Goal: a smaller, clearer codebase that first-year Python students can read, with the same features and the same numbers.

## 1. Where the code stands today

`Group_5_tool.py` is 11,149 lines in one file. About 4,550 lines are Python; 6,600 lines are web code stored inside Python strings.

| Part | Lines | Size |
|---|---|---|
| Imports, constants, sample data, validation | 1–853 | 850 |
| Sieve maths and Matplotlib plots (Module B) | 854–1422 | 570 |
| Flowability maths (Modules C, B3) | 1423–1973 | 550 |
| Comparison, balance, limits, export plots (C2) | 1974–2726 | 750 |
| Interactive graph data, queries, PDF and ZIP export (C3) | 2727–3261 | 535 |
| `HTML_INDEX` | 3272–3662 | 390 |
| `CSS_STYLES` | 3664–4610 | 945 |
| `JS_APP` (tabs, forms, tables) | 4612–6092 | 1,480 |
| `CSS_GRAPHS` | 6095–6252 | 160 |
| `JS_GRAPHS` (interactive Plotly graphs) | 6254–9881 | 3,630 |
| API functions | 9894–10562 | 670 |
| Media files, Plotly loader, HTTP server, `main` | 10564–11149 | 585 |

`JS_GRAPHS` alone is a third of the file (224 KB). It has 107 functions, 194 lines longer than 160 characters, and one function body of about 560 lines (the customization drawer).

There is no test suite in the repository. The "311/311 blind QA checks" named in `HANDOFF.md` are not checked in. CI compiles the file, syntax-checks `JS_APP` only (not `JS_GRAPHS`), and smoke-tests the executable; it does not run on this branch.

## 2. Findings

### 2.1 Confirmed bugs (each reproduced by running the code)

| # | Problem | Where | Effect |
|---|---|---|---|
| B1 | **The tool runs `pip install plotly` from the internet at start-up** when Plotly is not found | `ensure_plotly`, line 11046, called from `main` | Breaks `AGENTS.md` Rule 1 (no downloads at runtime). On an offline grading laptop the start is delayed while pip retries, and the tool changes the user's Python installation without asking |
| B2 | The repo has no `vendor/plotly.min.js`, and the CI build does not bundle one | repo root; `.github/workflows/build-executables.yml` | A fresh clone and the built executables have no interactive graphs unless the internet install succeeds. `README.md` and `HANDOFF.md` do not mention Plotly at all |
| B3 | A run value sent as the number `0` is exported as a blank cell | `run_flowability`, line 10165 (`run.get(k, "") or ""`) | `h_base = 0` disappears from "Export as CSV" |
| B4 | Three files named `a.csv`, `a.csv`, `a (2).csv` give two batches called `a (2)` | `run_compare`, line 10310 | Those two batches each show the other's plots in the individual view |
| B5 | The German-Excel CSV mixes decimal signs: `141,0` but `16.0 (Fair)` | `run_compare`, line 10521 (regex only matches pure numbers) | Excel reads the Carr, Hausner and angle columns as text |
| B6 | Retained mass larger than initial mass is not treated as a problem by the server | `_compute_powder_balance`, line 2166 | Tab 1 shows a warning (JavaScript only), but the comparison table, the ZIP and `metadata.txt` report "recovery 110 %" with no warning |
| B7 | D90 and span silently depend on the assumed upper limit `x_max` when D90 lies above the top sieve | `analyze_sieve_data`, line 1075 | Same data gives D90 = 1150, 1750 or 4000 µm for `x_max` = 1200, 2000, 5000. The KPI cards give no note that the value is extrapolated |
| B8 | A semicolon-separated CSV (what German Excel saves by default) fails with "missing required column(s)" | `_read_csv_table`, line 464 | Confusing error on a German laptop; the tool itself exports semicolon CSV |
| B9 | A CSV whose top sieve is ≥ 2000 µm loads fine, then "Calculate" fails because `x_max` stays at 2000 | `load_sieve_csv`, line 839, computes a good `x_max` and throws it away | The user must find and change the `x_max` field by hand |
| B10 | The compare tab silently drops every file after the 10th | `JS_APP`, line 5980 (`.slice(0, 10)`) | Breaks the "never silently drop" rule; the limit is hard-coded in Python and again in JS |
| B11 | An invalid PNG sent to `/api/export_pdf` gives "Unexpected server error" (HTTP 500) | `run_export_pdf`, line 3165 (Pillow's error is not caught) | Unclear message instead of a readable one |
| B12 | Any website open in the browser can send `POST http://127.0.0.1:8765/api/quit` | `do_POST`, line 10929 (no `Origin`/`Host` check) | Low risk, but a one-line check fixes it |

### 2.2 Two graph systems side by side

Every chart now exists twice: as a Matplotlib PNG (Modules B and C2, about 900 lines of Python) and as an interactive Plotly graph (`JS_GRAPHS`, 3,630 lines, plus Module C3). The server always renders the Matplotlib PNGs, even when Plotly is shown, so one comparison of three batches sends 2.3 MB of JSON.

The interactive system also brings a large feature set: style presets, annotations, a customization drawer, six export formats (PNG, SVG, PDF, HTML, CSV, JSON), server-side PDF conversion through three alternative libraries (cairosvg, svglib, Pillow), ZIP merging with request bodies up to 256 MiB, and a reference-batch comparison. How much of that the project needs is decision D3 below.

### 2.3 Dead code (never reached from the UI)

- `analyze_flow_rate` methods `fixed_mass` and `fixed_time`, plus `ORIFICE_FIXED_TIME_S`. Only `custom` is called.
- Centimetre support in `validate_angle_of_repose_data` / `analyze_angle_of_repose` (`SUPPORTED_LENGTH_UNITS`, `MM_PER_CM`, four converted return values). The cm/mm switch was removed; everything is mm.
- `SCRIPT_DIR`, `EXPORT_MAX_INCH`, the `HTTPServer` import, the `"batch"` entry of `EXPERIMENT_MEDIA_PREFIXES` (that tab no longer exists).
- `_INITIAL_MEDIA_DIR` and the first branch of `get_media_roots`: a test hook living in production code.
- The "N/A (n ≤ 2)" branch in `_format_cell`: the sieve table has no SD column.
- CSS classes `form-grid-4`, `kpi-badge-wrap`, `kpi-grid-2`, `kpi-grid-3`, `kpi-grid-4`.
- `sample_data/example_PD01.csv` duplicates `sieve_PD01.csv`.
- `HANDOFF.md` points to `docs/flowability_redesign_research.md`, which does not exist.

### 2.4 Code that defends against itself

Several functions check what shape *our own* functions return, as if they were written by strangers:

- `_unpack_validated_sieve` (line 891) accepts a dict with three alternative key names per field, or a 5-tuple, then re-validates every number that `validate_sieve_data` just validated.
- `analyze_carr_hausner` and `analyze_flow_rate` have `isinstance(validated, dict) / tuple / else` branches; the validators always return a tuple.
- `_require_finite_float` and `_to_finite_float_list` repeat `parse_finite_float`.
- `new_plot`, `figure_to_base64_png`, `plot_q3_*` validate arguments that only our own code passes.
- `_compute_mean_sd` rescales values to avoid overflow near 10^308. Lab values never get there.
- `check_dependencies()` runs twice (at import and in `main`).

This is about 300 lines that hide the actual science.

### 2.5 Duplicated logic

- **The Carr, Hausner and angle formulas exist four times:** `analyze_carr_hausner` / `analyze_angle_of_repose`, inline again in `analyze_flowability_runs` (which calls those functions and throws the result away with `_ = ch`), and a third and fourth time in `_flow_metrics_unrounded` (line 2934).
- **Flow class limits exist three times:** the `if/elif` chains in `classify_*` (from line 1432), `FLOW_SCALE_EDGES` (1767) and `COMPARE_FLOW_SPECS` (291).
- **The (x, Q3) grid and D10/D50/D90 are built twice:** in `analyze_sieve_data` and again in `_ascending_q3_grid` / `build_sieve_graph_dataset`. The grid checks of `interpolate_quantile` are copied into `interpolate_cumulative_at_size`, and the item checks of `run_graph_query` into `_parse_reference_item`.
- **Sieve input parsing exists twice:** `run_sieve` (line 9982) repeats `_rows_to_lists` and `_xmax_and_mode`.
- **Every "Calculate" click analyses the sieve data twice and draws four Matplotlib plots:** `/api/sieve` and then `/api/sieve_report` do the same analysis and both render Q3 and q3.
- **Sample data exists twice:** as strings in the Python file and as files in `sample_data/`.
- **Colour palettes and marker lists exist in Python and again in JavaScript.**
- `_optional_columns` and `_flow_columns` parse the same CSV row; `flDownload` and `saveBase64File` are the same download helper.

### 2.6 Hard to read

- `run_compare` is about 260 lines and does parsing, table building, plotting, graph data, CSV export and ZIP in one function. `analyze_flowability_runs` is 138 lines, `mark_quantiles` 118.
- Short internal names: batches are dicts with keys `m`, `bal`, `df`, `fl`; flowability runs use `ht`, `hb`, `fm`, `ft`; JavaScript uses `fl`, `T`, `b`, `r`, `s`, `e`, `G`, `g`.
- The two scripts use different styles: `JS_APP` uses `const`/`let` and short lines; `JS_GRAPHS` uses `var` (727 times) and packs several statements into lines of up to 414 characters.
- The `JS_APP` sections are out of order (Tab 1, Tab 3, quit, media, then Tab 1 extras and Tab 2).
- HTML, CSS and JS inside Python strings get no syntax highlighting, and backslashes must be doubled (the `\\n` / `\\25B8` trap that `AGENTS.md` warns about).
- Many `# Source:` comments cite things that are not sources: "RFC 6335" for the port number, "IEC 80000-13" for 10 MiB, "IEEE 754" for `isfinite`, "Group 5 Offline Runtime Specification". Six comments say "Rule #2" for input validation, but Rule 2 is about file paths. The noise makes the real Ph. Eur. citations harder to see.

## 3. Target structure

Recommended (needs decision D1 below):

```
Group_5_tool.py        start file, about 40 lines: check packages, start server
powder_tool/
    numbers.py         parse_finite_float, mean and SD, CSV reading
    sieve.py           validation, Q3/q3, D10/D50/D90, Q3(x), powder balance, limits
    flowability.py     class table, Carr/Hausner, angle, orifice, batch of runs
    plots.py           every Matplotlib figure
    graph_data.py      JSON data for the interactive graphs, query and reference endpoints
    export.py          metadata lines, PNG footer, ZIP, CSV, PDF
    api.py             one function per /api/... endpoint
    server.py          HTTP handler, media files, Plotly file
web/
    index.html  style.css  graphs.css
    app.js             tabs, forms, tables
    graphs/            style.js  figures.js  graph.js  export.js  drawer.js
vendor/plotly.min.js   committed to the repo, so the tool is offline from the first start
sample_data/           the only copy of the example data
media/
tests/
```

Each file answers one question ("where is the sieve maths?") and stays under about 600 lines. `JS_GRAPHS` already has six internal sections that become the files in `web/graphs/`. Expected Python total: roughly 3,000 lines instead of 4,550.

Fallback if the course demands one file: keep `Group_5_tool.py` as the single file with the same sections in the same order, separated by banners. Phases 0–3 and 5–6 are identical; only Phase 4 changes.

## 4. Phases

Every phase ends with the same check: `py_compile`, `node --check` on both scripts, the test suite, and one click-through of all three tabs in the browser (once with Plotly, once without). One commit per step, so any step can be reverted alone.

### Phase 0: Safety net (no change to the tool)

1. Add `tests/` with `pytest` (a developer tool only; the tool itself still needs just numpy, pandas, matplotlib).
2. **Snapshot tests:** call all eleven `run_*` functions with the sample data and store the JSON answers (without PNG bytes and timestamps) as reference files. Any later change in a number fails the test.
3. **Hand-calculated tests** for each formula: Carr, Hausner, angle of repose, t100, D10/D50/D90 linear and log, Q3(x), powder balance. One test per class limit in Tables 2.9.36.-1 and -2.
4. **Rule tests** from `AGENTS.md`: no SD for n ≤ 2, V_f > V_0 rejected with the run number, NaN/Inf/bool rejected, malformed CSV rejected.
5. Run the tests in CI, syntax-check `JS_GRAPHS` too, and add this branch to the workflow triggers.

### Phase 1: Fix the confirmed bugs

One commit and one new test per bug.

- **B1 and B2 together:** commit `vendor/plotly.min.js`, delete `ensure_plotly`, `install_plotly` and the `--install-plotly` flag, bundle `vendor/` in the PyInstaller build, and document it in the README.
- **B7:** add a visible note ("D90 lies above the top sieve and depends on the assumed x_max"); the maths does not change.
- **B8:** detect `;` as delimiter, or give an error that says what to do.
- **B9:** pre-fill `x_max` from the CSV.
- The rest are one- or two-line fixes.

### Phase 2: Delete (behaviour stays identical, snapshots must not change)

1. Remove the dead code listed in 2.3.
2. Remove the self-defence code listed in 2.4. Validation stays at the edges only: user input, CSV text, HTTP body.
3. Remove unused CSS and the duplicate sample file.
4. Apply the outcome of decision D3 (which graph features stay).

### Phase 3: Simplify the logic

1. One function per formula. `analyze_carr_hausner` and `analyze_angle_of_repose` return unrounded values; the flowability tab, the comparison table and the graph data all call them and round only for display. This removes three of the four copies.
2. One flow-class table (limits and names with their `# Source:`) used by classification, the scale and both flow charts.
3. `analyze_sieve_data` returns the (x, Q3) grid and the unrounded quantiles, so `build_sieve_graph_dataset` no longer rebuilds them. One shared grid check for both interpolation directions.
4. Split `analyze_flowability_runs` into three small functions, one per test.
5. One sieve-input parser for all endpoints.
6. Merge `/api/sieve` and `/api/sieve_report` into one endpoint that analyses once and draws each plot once.
7. Split `run_compare` into: read batches, build table, build plots, build graph data, build ZIP.
8. Replace the short dict keys with readable names (`metrics`, `balance`, `flow`, `total_height_mm`, …) in Python and in the JSON the browser receives.
9. Load sample data from `sample_data/` and delete the embedded copies (with a clear error if the folder is missing).
10. Send colours and marker symbols from the server only; delete the JavaScript copies.

### Phase 4: Restructure the files

1. Move the Python sections into `powder_tool/` as in section 3. Pure moves, no edits, so the diff is easy to review.
2. Move HTML, CSS and JS into `web/` and serve them from disk, resolved relative to the script or the PyInstaller bundle (Rule 2).
3. Split `JS_GRAPHS` along its existing section comments into the files under `web/graphs/`.
4. Update the PyInstaller command (`--add-data` for `web`, `vendor`, `sample_data`) and the CI syntax checks.

### Phase 5: Tidy the web code

1. Reorder `app.js`: helpers, Tab 1, Tab 2, Tab 3, media, start-up.
2. One style for both scripts: `const`/`let`, one statement per line, lines under about 120 characters.
3. Break up the 560-line drawer function and the other functions over about 80 lines.
4. Rename the short names (`fl` → `flowState`, `T` → `test`, `G` → `Graphs`, …) and merge the two download helpers.
5. Take the file limit and the limit fields from the server instead of repeating them in JavaScript.
6. Group `style.css` by tab with a short heading per block.

### Phase 6: Comments and documents

1. Keep every scientific `# Source:` comment (Ph. Eur., ISO 9276-1, USP). Remove the pseudo-sources and fix the wrong rule numbers.
2. One short docstring per function: what goes in, what comes out, in plain words.
3. Rewrite `README.md` (how to run, where each kind of code lives, how to run the tests), update `AGENTS.md` and `HANDOFF.md`.
4. Final blind QA per Rule 5 on a comment-stripped copy.

## 5. Decisions (settled on 2026-12-18)

| # | Decision | Outcome |
|---|---|---|
| D1 | One file or several? | **Several files.** `Group_5_tool.py` stays as the start file; code moves to `powder_tool/` and `web/`. `AGENTS.md` Rule 6 is rewritten to match. |
| D2 | `# Source:` comments | **Keep every scientific source word for word.** Comments that cite no science (Python manual, RFC for the port number, ...) become plain comments. Rule 4 becomes "preserve all scientific sources". |
| D3 | Interactive graph system | **Keep everything (option a).** It is only tidied and split into files; no feature is removed. Step 4 of Phase 2 is therefore dropped. |
| D4 | Acceptance limits, data fingerprint, video/PDF media, executables | **Keep all four.** |
| D5 | Bug fixes | Fix B1 to B12. Rule for every fix: never change a number silently, show a clear message. B6 and B7 become warnings (results still shown), B8 reads semicolon files, B9 raises the upper bound on load, B10 gives an error. |
| D6 | Plotly | Commit `vendor/plotly.min.js` and delete the start-up installer. |
| D7 | Tests | `pytest`, run locally only (`requirements-dev.txt`). The GitHub workflow changes only as far as the file split requires. |
| D8 | Results | Every calculated number and exported value stays identical, except where a listed bug fix changes it. Layout, message wording and internal names may change. |
| D9 | Git | Small commits on `KIIA-refactor-cleanup`, no push. `main` and `KIIA-prototype` are not touched. |

Order of work: Phase 0, then Phase 4 (the file split is a pure move and the snapshot tests prove it), then Phases 1, 2, 3, 5 and 6. Splitting first means every later change is made in a small file.
