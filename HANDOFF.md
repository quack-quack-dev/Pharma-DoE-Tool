# HANDOFF.md — Group 5 Powder Characterization Tool

State of the work on 2026-12-19. How to run and use the tool is in `README.md`; the permanent rules are in `AGENTS.md`.


## Corrections on 2026-12-31

Tests: `tests/test_corrections.py`. One snapshot changed (`read_sieve_csv.json`: new field `flow_columns`).

- New batches get the lowest free number, and batches with the same name all reach the Sieve Comparison tab.
- After an error the old results are hidden (Sieve Analysis and Sieve Comparison).
- Flowability columns of a file uploaded in Sieve Analysis are passed on to Sieve Comparison.
- Pareto chart: the effect of a squared term is its coefficient, not twice the coefficient.
- The page allows 50 flowability batches, like the calculation.
- `1.600` as a mesh size or x_max is refused, because 1600 is meant.
- `values_csv` of the DoE analysis accepts every line ending.
- "All batches" shows the Hausner ratio with 3 decimals.
- The sieve weights table of the DoE tab has a column for the base height.
- Changed report options mark the report as outdated; a late answer is stored in the batch it belongs to.

## Design of Experiments tab (added 2026-12-23)

The DoE part of the old single-file version was added as a fourth tab. Not committed or pushed by the person who added it: check with `git status`.

- New: `powder_tool/doe/`, `web/doe.js`, `web/doe.css`, `tests/test_doe.py`. Routes: `/api/doe_design`, `/api/doe_analyze`.
- Changed only to connect it: `powder_tool/api.py` (import, two routes), `powder_tool/server.py` (two page files), `web/index.html` (tab button, panel, style sheet, script), the workflow (syntax check, smoke test), `README.md` and the text at the top of `Group_5_tool.py`. No existing calculation, test or snapshot was changed.
- `powder_tool/doe/` uses the shared functions of this package (`parse_finite_float`, `read_sieve_csv`, `analyze_sieve_data`, `carr_hausner`, `angle_of_repose`, `png_with_metadata`, ...). `powder_tool/doe/plots.py` builds its figures with `matplotlib.figure.Figure`, so `powder_tool/plots.py` stays the only file that imports pyplot.
- A run with V_f > V_0 in an uploaded DoE file stops the analysis with a message that names the file.

## Start here

The user stopped work on 2026-12-19. **There is no started task.** Ask the user what comes next; do not start one of the open points by yourself.

Read in this order: `AGENTS.md` (the rules), this section, then "Test session of 2026-12-18". `SUMMARY_2026-12-19.md` is a short summary of everything done on 18 and 19 December for readers who do not need the details.

**Waiting for the user's yes or no**

| Point | What is ready | Where |
|---|---|---|
| Slow start of the executable (about 23 s, every start) | A fix was tried outside the repository: 6 s from the second start. Not built in the repository. | "Test session", finding 1 |
| The smoke test of the workflow covers little | A list of additions. The workflow is unchanged. The user got the explanation on 2026-12-19 and has not answered yet. | "Test session", finding 3 |
| Starting the tool twice on Windows | Nothing to build yet: it must first be tried on a Windows computer. | "Test session", finding 7 and the Windows list |
| How the page reports the `warnings` of the Sieve Comparison tab | Nothing built; a warning box was built and removed again on 2026-12-18. | "Decisions of 2026-12-18" |
| New look (blue instead of green) | Not started. The user said it is not the next thing to do. | "Next steps", point 2 |

**How to work with this user**

- Ask before every commit and every push. A push starts the build on Windows and macOS (about 10 minutes); the user gets an email from GitHub when a build fails.
- Do not change `main`. Merging needs explicit approval.
- The user is responsible for the Flowability Calculations tab. The Sieve Analysis and Sieve Comparison tabs belong to other group members: ask before changing anything a user sees there.
- Do not change a calculation, a number, a source text or a snapshot to make a test pass. Show the difference and let the user decide.

Where things stand:

- `KIIA-refactor-cleanup` is on GitHub (last pushed commit `518058d`, 2026-12-18: the snapshot fix below). The user approved that push. Ask before every further push and every commit.
- The documents written on 2026-12-19 (this file, `README.md`, `SUMMARY_2026-12-19.md`) change no code. Check with `git status` and `git log origin/KIIA-refactor-cleanup..HEAD` whether they are already committed and pushed; if not, ask the user.
- Build run 50403097089 for `518058d`: **both jobs passed** (tests, build, smoke test on Windows and macOS). The two artifacts exist on GitHub for 90 days.
- **The failed build of 2026-12-18 (run 50401156900), found and fixed on the same day.** Both jobs failed in "Run the test suite" with the same 5 snapshot tests (`test_sieve` three times, `test_compare_three_batches`, `test_compare_two_batches_log`). Repeated outside the repository with Python 3.13, numpy 2.5.5, pandas 3.1.2 and matplotlib 3.11.2 (no Python 3.12 is installed on the Mac).
  - **What differed:** only the field `signature` (8 lines in 5 snapshot files). No calculated result differed at the 10 significant digits of the snapshots.
  - **Cause:** since Python 3.12 the built-in `sum()` adds floats more accurately. The cumulative Q3 is calculated with `sum()` in `powder_tool/sieve.py`, so the last digit of some unrounded Q3 values differs between Python 3.9 and 3.12 (at most 3e-14 percentage points). The signature (`grid_signature` in `powder_tool/graph_data.py`) is a hash of these unrounded values, so it differs completely. numpy, pandas and matplotlib are not involved: with a one-by-one addition the new Python gives the old signatures.
  - **Fix, decided by the user:** the snapshot comparison leaves the signature out (`simplify()` in `tests/helpers.py` writes `"<signature>"`, like `"<png>"`); the 8 lines in the snapshots hold this placeholder. New test `test_curve_signature_is_a_fingerprint_of_the_curve` in `tests/test_sieve.py`. No tool code and no calculated value changed. `pytest`: 280 passed with Python 3.9 and with Python 3.13 and the newest packages.
  - Not chosen: a signature from rounded values, or `math.fsum` for the Q3 sum.
- The repository moved to `quack-quack-dev/Pharma-DoE-Tool`. The local remote still says `quack-quack-pimper`; pushing works through GitHub's redirect. The remote address was not changed.
- `pytest`: 280 passed (macOS, Python 3.9). `README.md` was updated on 2026-12-19 (orifice modes, executables, optional CSV columns).

Ready on the development Mac:

| What | Where |
|---|---|
| Python with all packages | `.venv/` in the repository (`.venv/bin/python -m pytest`) |
| Start the tool without opening a browser | `.venv/bin/python Group_5_tool.py --no-browser` (address `http://127.0.0.1:8765/`) |
| Blind QA suite | `../blind_qa/`, commands under "Repeating the blind QA" |
| Headless Chrome | `~/Library/Caches/ms-playwright/chromium_headless_shell-1223/chrome-headless-shell-mac-arm64/chrome-headless-shell` |
| Driver for it | not kept: `npm i playwright-core` in a temporary folder outside the repository, then `chromium.launch({ executablePath: ... })` |
| GitHub | `gh` is logged in |

Things that cost time in the last sessions:

- A Sieve Analysis result shows the line "created <date and time>". Two screenshots of it are never identical; compare everything else.
- A test script that delays or replaces an answer of the server (`page.route`) must wait for the answer before it removes the route, or it stops with "Route is already handled".
- The tool answers on port 8765; if a tool is still running there, a second one takes another port and prints it. Stop a server with "Quit Server" or by its process number.
- The ids the Flowability tab offers to a test script: buttons `fl-btn-example`, `fl-btn-export-all`, `fl-btn-export-batch`, `fl-btn-add`, `fl-btn-clear`, `fl-btn-new`; file field `fl-csv-input`; tests `#fl-tests [data-test="density|angle|orifice"]`; modes `#fl-orifice-modes [data-orifice-mode="mass|time|free"]`; errors `error-flowability`, `error-flowability-runs`, `fl-run-errors`; loading messages `fl-loading-tools`, `fl-loading-batch`.

## Test session of 2026-12-18

Done with the prompt further below, in its order. Nothing but the snapshot fix (see "Start here") was changed.

**Passed**

| What | Result |
|---|---|
| `pytest`, Python 3.9 (development Mac) | 280 passed |
| `pytest`, Python 3.13 with numpy 2.5.5, pandas 3.1.2, matplotlib 3.11.2 (outside the repository) | 280 passed |
| `pytest` in the workflow, Python 3.12, Windows and macOS | passed (run 50403097089) |
| `node --check` on `web/app.js` and the 9 files in `web/graphs/` | no error |
| Browser click-through with Plotly.js (headless Chrome) | 107 checks passed |
| Browser click-through without `vendor/plotly.min.js` (static images) | 92 checks passed (the graph tools do not exist there) |
| The same click-through against an executable built on the Mac with the workflow's PyInstaller command (Python 3.13), started from an empty folder | 107 checks passed |
| The same click-through against the macOS artifact of run 50403097089, started from an empty folder | 107 checks passed |
| Smoke test of the workflow, run by hand against the locally built executable | passed |
| Files served by the executable (page, style sheets, 10 scripts, Plotly.js, 4 media files) | all 18 identical to the repository |
| Rule checks: no SD and no SD bar for 2 or fewer valid runs (scales, tables, both CSV exports), V_f > V_0 named by run, no absolute path, no network call in the code, no request to an outside address in any run | fine |

In every browser run: no JavaScript error, no failed request, no request to an outside address. The click-through covered everything in the list "Browser click-through" plus the three orifice modes, export and re-import of each mode (second export identical), "N/A", both error places and "Loading ..." with a delayed answer. The scripts were temporary and are not kept.

**Blind QA: 22 failed, 163 passed, 4 xfailed** (expected 21 / 164 / 4). The one new failure is `test_06_consistency.py::test_flow_display_values_agree_with_unrounded`: it counts the run lines of the per-batch CSV by their 11 columns, and the file has 12 since the column `orifice mode` (orifice modes, 2026-12-18). No run is missing. The other 21 are the ones explained under "Blind QA".

**Found, not changed. Decisions of the user on 2026-12-19**

1. **The executable needs about 23 s for every start on the Mac (the artifact: 33 s at its first start).** About 16 s of it is Matplotlib building its font list. PyInstaller gives Matplotlib a new temporary settings folder at every start and deletes it at the end (`pyi_rth_mplconfig.py`), so the list is never kept. Started as a script the tool needs about 3 s. During that time the window shows only "Matplotlib is building the font cache; this may take a moment." Not measured on Windows.
   **Proposed fix, tried in a copy outside the repository, not built in the repository; the user has not yet said yes:** in `Group_5_tool.py`, in the packaged executable only, remove the setting `MPLCONFIGDIR` before Matplotlib is loaded. Matplotlib then keeps its font list in its usual folder in the user's home folder (`.matplotlib`), like the tool does when it runs as a script. Measured with the rebuilt executable and an empty home folder: first start 34 s, second and third start 6 s, calculation and graphs work. The first start on a computer stays slow. The tool then writes one file outside its own folder (`fontlist-...json` in `.matplotlib`); when the home folder cannot be written, Matplotlib falls back to a temporary folder by itself. A test for it and a line in the smoke test would belong to the fix.
2. **The macOS executable is built for Apple Silicon only** (`arm64`, runner `macos-latest`). It does not start on a Mac with an Intel processor. **Decision: not a problem, leave it.**
3. **The smoke test of the workflow covers little.** It checks the page text, `/api/media`, one media file, `/api/sample`, `/api/sieve`, `/api/sieve_report` and `/api/quit`. It does not check: the files of `web/` and `vendor/` (a build without them would pass, the page would be empty), `/api/flowability`, `/api/flowability_import`, `/api/compare`, the sample files other than PD01. Proposed additions: fetch `/app.js`, `/style.css`, `/graphs.css`, every `/graphs/*.js` and `/vendor/plotly.min.js`; load the sample `flowability_batch`, import it and calculate it; compare the two sieve samples. The workflow was not changed. **Not decided: the user asked for an explanation first.**
4. **Notice: the smoke test expects exactly 4 files in `media/`** (`assert len(media_payload["all_files"]) == 4` in `.github/workflows/build-executables.yml`). A fifth picture or video in the repository makes the build fail. **Decision: leave it; the user does not plan to add media. Whoever adds a file to `media/` must change this number.**
5. GitHub warns that `actions/checkout@v4`, `actions/setup-python@v5` and `actions/upload-artifact@v4` run on a Node.js version that is being retired. The build still works.
6. **Notice: wording in the Sieve Analysis tab** (not the user's tab): the message for a too-light sieve says "Stage 1 (1600.0 µm)", the message for a missing number says "Row 1", and the table column is called "Sieve". **Decision: leave it.**
7. Starting the tool twice on Windows (see the port point below). **Not decided: the user asked for an explanation first.**

**Windows, from reading the code (not tested on a Windows computer)**

- Paths: every folder is found relative to the program with `pathlib` (`powder_tool/paths.py`); no risk seen.
- Text encoding: every file is read with `encoding="utf-8"` or as bytes; the start messages are plain ASCII. The workflow sets `PYTHONUTF8=1` for its tests, a user's computer does not; no place was found where this matters.
- Line endings: the six sample CSV files are stored with Windows line endings, everything else with Unix ones; the tests compare parsed content, and they passed on Windows.
- Port: when port 8765 is taken, the tool lets the system choose another one. `LocalHTTPServer` keeps Python's default `allow_reuse_address`; on Windows this setting can let a second tool open the same port 8765 instead of being refused. Starting the tool twice on Windows should be tried once.
- The `.exe` is not signed: Windows SmartScreen will warn at the first start ("More info", "Run anyway"). A virus scanner can slow down the start.

**Still to do by a person**

- Start `Group_5_tool.exe` once on a Windows computer: note how long it takes until the address appears; open the page; in each of the three tabs load the example and look at the result; in Sieve Analysis click "Calculate Sieve Analysis" and download the ZIP; in Flowability click "Export all batches as CSV"; start the tool a second time while the first runs and see which address it prints; click "Quit Server".
- Start the macOS file by double-click from the Downloads folder (Gatekeeper; the test here started it from a terminal).

## Branches

| Branch | State |
|---|---|
| `main` | Old stable baseline with five tabs, one file. Not touched. |
| `KIIA-prototype` | Tool version v1.3 in one 11,149-line file (`abbda64`). Starting point of the refactor. |
| `KIIA-refactor-cleanup` | **Current work.** The refactor described in `REFACTOR_PLAN.md`. On GitHub since 2026-12-18. |

Merging into `main` needs explicit approval (`AGENTS.md` rule 7).

## What the refactor did

Same features and same numbers as v1.3, in a smaller and clearer codebase:

- `Group_5_tool.py` is a 46-line start file. The Python code lives in `powder_tool/` (about 4,200 lines, one topic per file), the page in `web/`, Plotly.js in `vendor/`.
- The twelve bugs B1 to B12 from `REFACTOR_PLAN.md` are fixed.
- Dead code, self-defence code and the duplicated formulas are gone: each formula and each Ph. Eur. class limit exists once.
- `tests/` holds 280 tests (226 after the refactor, 53 for the orifice modes, 1 for the curve signature): snapshots of every calculation, hand-calculated formulas, the `AGENTS.md` rules, bad input, and the web server.
- Every scientific `# Source:` comment was kept. Comments that named no science became plain comments.

## Final checks on 2026-12-18

### Browser click-through

Done with a scripted headless Chrome, once with Plotly.js and once without `vendor/plotly.min.js` (static images). All three tabs, both modes: no JavaScript error, no failed request, no request to any outside address.

Covered: sample data, calculation, linear and log interpolation, powder balance, CSV upload (also a German-Excel file), every error message, ZIP downloads, the six graph exports (PNG, SVG, PDF, HTML, CSV, JSON), the edit drawer, read values, zoom, full screen, the reference batch, acceptance limits, 11 files refused, doubled file names, flowability with 2 and 3 runs (SD only from 3), V_f > V_0 reported by run number, CSV import and export, and Quit Server.

**Found and fixed:** on the first load the browser asks for the 14 files of the page at the same moment. Python's default waiting queue of 5 connections refused some of them, so the page sometimes started without some of its scripts. `LocalHTTPServer.request_queue_size` is now 128, with a test.

### Blind QA (`AGENTS.md` rule 5)

An independent tester got a copy of the code without comments and docstrings and wrote 189 tests with about 103,000 single checks against its own reference calculation. This suite is not part of the repository.

Passed without findings:

- Sieve maths for all sample files and 300 random sieve stacks, linear and log
- Flowability maths for 400 random batches
- No SD for n ≤ 2 in every answer, table, CSV and graph data set, also in mixed cases (4 rows of which 2 are valid)
- V_f > V_0 rejected by run number and left out, never corrected
- No network access, no absolute paths, requests from other websites refused
- The same batch gives the same D-values in all three sieve endpoints

Found and fixed (tests in `tests/test_edge_cases.py`):

| Finding | Fix |
|---|---|
| A value exactly on a class limit got the worse class: Carr index 10 % was "Good", Hausner ratio 1.18 "Fair", a sieving loss of exactly 5 % was flagged. Cause: the computer calculates 10 as 10.000000000000004. | Results are rounded to 9 decimals before they are compared with a limit. No other value changes its class. |
| `$` in a formulation or file name stopped the report or the comparison | The text is printed as typed |
| An optional CSV column that appears twice: the last one won silently | Rejected with a message |
| CSV with old Mac line endings gave a raw library message | Read correctly |
| Deeply nested JSON, a damaged report ZIP, half a character in a text, or results beyond the number range gave a server error or a raw library message | Readable message |

Rerun of the blind suite on a fresh stripped copy after the fixes: 171 passed, 14 failed, 4 marked as judgment calls (before the fixes: 162 passed, 23 failed). The 14 remaining failures are:

- 6 tests for the open points 1, 6 and 9 below, which were left unchanged on purpose.
- 7 tests that call the Python functions directly with extreme numbers (a volume of 1e-320 mL) or half a character. These cases are caught in `server.py`, where every request of the page passes, so the direct call still shows them.
- 1 test that expected an error for a `$` in a name. It now fails because the name is accepted.

The check for half a character was added after this rerun.

**Reruns on 2026-12-18** (a fresh stripped copy each time):

| Code | Result |
|---|---|
| Last commit before the decisions (`0e390c5`) | 163 passed, 22 failed, 4 judgment calls |
| With the decisions of 2026-12-18 | 164 passed, 21 failed, 4 judgment calls |

The 22 failures of `0e390c5` are the 14 from above plus 8 tests in `test_05_http.py` (`test_http_field_fuzz_light_endpoints`). These 8 fail since the check for half a character: the server now answers such a request with status 400 and the message "The request contains a damaged character in a text field.", and the tests accept only the status 200 or 500. The message is readable; the tests were written before the check existed.

What the decisions changed:

- 2 tests pass now: the standard deviation and the relative span are rounded once (former open point 1).
- 1 test fails now, on purpose: `test_vf_greater_v0_in_compare_csv` expects a comparison file with V_f > V_0 to be refused. It is now compared, with "N/A" for the density values (former open point 4).

The 21 remaining failures:

- 8 tests for the status 400 described above.
- 7 tests that call the Python functions directly with extreme numbers or half a character (caught in `server.py`).
- 4 tests for the open points 6 and 9.
- 1 test that expected an error for a `$` in a name.
- 1 test for V_f > V_0 in a comparison file (see above).

## Decisions of 2026-12-18 (former open points 1 to 4)

The user decided all four on 2026-12-18. Tests are in `tests/test_flowability.py`, `tests/test_sieve.py`, `tests/test_csv.py` and `tests/test_compare.py`.

1. **Double rounding: fixed.** The standard deviation and the relative span are no longer rounded to 4 decimals on the server; every table, export and the page round them once, from the unrounded value. This was not rare: the relative span of the PD01 sample now shows 1.674 instead of 1.673. The snapshots changed for these values only. An acceptance limit is now compared with the value rounded to 9 decimals (`LIMIT_COMPARE_DECIMALS` in `numeric.py`), the same way as the class limits.
2. **Class of a mean that rounds to a limit: kept.** The unrounded value decides the class (Carr index 10.04 % is shown as "10.0 %" with the class "Good"). A test now pins this.
3. **Optional value in a later row: reported by the server, not shown on the page.** `/api/read_sieve_csv` and `/api/compare` return a list `warnings` that names the column and the real line number when a later row holds a different value, and when a comparison file has an incomplete set of flow columns. The Sieve Analysis tab says nothing about flow columns, because it does not use them.
4. **V_f > V_0 in a comparison file no longer stops the comparison.** The batch is compared, its bulk and tapped density, Carr index and Hausner ratio are "N/A", and the reason is in `warnings` and in `metadata.txt` of the ZIP. The same holds for the other impossible flow values in a sieve file (mass of 0, cone height of 0 or less). Text in a number column still stops the comparison and names the file.

**The page does not show `warnings`.** A yellow warning box for both tabs was built and checked in a browser, and then removed again at the user's request on the same day. For points 3 and 4 the page is therefore silent at the moment: a batch with V_f > V_0 shows "N/A" without a reason on the page. The user has not yet said how this should be shown, or whether the flowability values should stay in the Sieve Comparison tab at all. Ask before building a new message.

## Orifice test with three modes (2026-12-18)

In the Flowability Calculations tab the Orifice test has a choice "Input mode" with three options, visible at the same time: **Mass constant** (mass once above the run table, default 100 g, time per run), **Time constant** (time once, default 10 s, mass per run) and **Free input** (both per run, as before). The mode belongs to the batch.

- **One formula.** In a constant mode the server writes the constant into every run that has a reading (`runs_with_orifice_constant` in `powder_tool/flowability.py`) and then evaluates the runs like free input with `flow_time_per_100g`. There is no second formula. The result in every mode is the flow time per 100 g (Ph. Eur. 2.9.16); no mass flow rate in g/s and no flow class is shown.
- **Source.** The two defaults (`web/app.js`) and the one-decimal reading (`ORIFICE_READING_DECIMALS`) carry `Source: Ph. Eur. 2.9.36 (Flow through an orifice)`, from the passage the user quoted. No table or page number.
- **Nearest tenth.** In the two constant modes a reading with more than one decimal is refused with a message that names the run; the run is left out. Nothing is rounded. Free input has no such rule. The constant itself may have any number of decimals.
- **Bad constant.** A missing, unreadable, zero or negative constant gives one message that names the field ("Orifice constant mass" / "Orifice constant time"); the orifice test of that batch is not evaluated, the other tests are. An empty constant without any reading gives no message.
- **New batch.** A new, empty batch ("+ New batch", the batch at start) starts in Mass constant with 100 g. A batch from a CSV file has the mode of its file; a file without a mode (every old file, the example) is Free input.
- **Switching the mode** deletes nothing. A value that is not a column in the new mode is kept and comes back with its mode. Switching from a constant mode to Free input writes the constant into the runs that have a reading and no value of their own there.
- **CSV.** The per-batch export ("Export as CSV") has a new column `orifice mode` (`free`, `mass`, `time`); in a constant mode the constant stands in every run that has a reading. **This file can now be imported again** (before, it could not: other column names and result blocks below the runs). The import file accepts the optional column `orifice_mode`; with `mass` or `time` the constant is read from `orifice_mass_g` / `orifice_time_s` and must be the same in every line of the batch. The summary export of all batches holds no runs and cannot be imported.
- **Snapshots.** `flowability.json` (new column in `csv_runs`) and `flowability_import.json` (`"orifice_mode": "free"` per batch) changed. No calculated number changed.
- **Tests.** `tests/test_orifice_modes.py` (53 tests): same result as the constant typed into every run, bad constants, one decimal, CSV round trip per mode, old files.
- **Browser.** Checked in a headless Chrome: all three modes, bad constants, switching, export and re-import of each mode (the second export is identical to the first), run table without horizontal scrolling at 1440, 1280 and 1024 px in all three modes, no JavaScript error, no failed request.
- The blind QA suite was not rerun after this change.

## Consistency review of the page (2026-12-18)

Fixed, page only (`web/`), no calculation, number or source text changed:

- Heading "Flowability Calculations" written like its tab.
- The source line of the Flowability tab is shown once, under the run table (before also beside the results title).
- "Import CSV" is "Upload Flowability CSV", like "Upload Sieve CSV" in the other tabs; the sieve card says "upload a CSV file".
- "Export" at the top of the Flowability tab is "Export all batches as CSV" (it was not clear how it differs from "Export as CSV" of one batch).
- Per cent with a space everywhere on the page ("5 %", as in "58.1 %").
- The first column of the sieve input table is "Sieve", like in the summary table (before "Stage").
- "n = 4" on the batch buttons, like "n = 3" elsewhere.
- The standards in the page header are separated like in the footer.
- The Sieve Comparison tab shows the same two hints under x_max and the interpolation mode as the Sieve Analysis tab.
- "Relative Span [-]" in the result box, like "[-]" in the tables.

## Judgment calls built in the Flowability tab (2026-12-18)

The ten judgment calls of the consistency review were decided by the user and built on 2026-12-18. The user approved the layout and the commit on 2026-12-18 (no push). Changed files: `web/index.html`, `web/app.js`, `web/style.css`. No Python file, no test and no snapshot changed.

**Scope: the Flowability Calculations tab only.** The user is not responsible for the Sieve Analysis and Sieve Comparison tabs (group work). The tabs now differ from each other on purpose (for example "m / g" in the Flowability tab and "[µm]" in the sieve tabs).

| # | Topic | What was built |
|---|---|---|
| 1 | Capital letters | Sentence case: "Flowability calculations" (heading), "Upload flowability CSV", "Experiment guide". The tab name in the shared tab bar stays "Flowability Calculations", so heading and tab name differ in one letter. |
| 2 | Button styles | Dark green only for "Export all batches as CSV" (chosen as the main action, because the calculation has no button). "+ New batch" is a grey button like "Add run" (before: dashed outline). The chosen test and input mode keep their green marking: that shows a choice, not an action. |
| 3 | Words | Nothing to change: the tab already said "example" and never "plots". |
| 4 | Units | Run table "m / g", "V0 / mL", "Vf / mL", "h_total / mm", "h_base / mm", "d / mm", "t / s"; orifice constant "Mass m / g, the same for every run". User's answers: the flow time is written in words, "Flow time per 100 g / s" (the symbol t100 is gone from the page); no unit is "Hausner ratio / –"; per cent and degree stand in the label and the table header ("Carr index / %", "Angle of repose / °") and the numbers stand alone ("12.1 ± 5.7", "12.1 Good"); the four result boxes keep the unit under the number ("g/mL", "mm", "s per 100 g / n = 3"). A tooltip on the scale still says "Run 1: 12.1 %". CSV columns unchanged. |
| 5 | Hausner ratio decimals | No change. |
| 6 | Missing value | "N/A" instead of "—": scale value, result boxes, "All batches" cells and the calculated flow-time column of a run without a reading. A new batch shows "N/A" with "not measured". |
| 7a | Layout | First card: heading, one-line description, the three buttons. "Batches" is a narrow strip (title left of the batch buttons, buttons 32 px instead of 40 px high, 12 px above the two cards instead of 20 px). |
| 7b | Experiment guide | Closed at start (unchanged). |
| 8 | Sources | One block below the two cards (`.fl-sources` in `web/index.html`), four lines that each start with "Source:". The wording of each source is unchanged. The line under the run table (it changed with the test) is gone; the legend of the scale lost "Ph. Eur. 2.9.36", which is now the fourth line "Source: Ph. Eur. 2.9.36 (relative ranking)." The content was not checked against the pharmacopoeia; the user got the list to check. |
| 9 | Texts from Python | No change. |
| 10 | Errors and loading | Two error places: `error-flowability` directly below the three top buttons (load example, upload, "Export all batches as CSV") and `error-flowability-runs` between the run table and its buttons (calculation while typing, "Export as CSV"). Both disappear with the next successful calculation. `runFlowAction()` in `web/app.js` disables the clicked button until its action has ended and shows "Loading ..." beside it when the action takes longer than 300 ms (`FLOW_LOADING_DELAY_MS`); nothing is shown for the calculation while typing. |

Checked on 2026-12-18: `pytest` 279 passed, `node --check web/app.js`, no snapshot changed. Headless Chrome at 1440, 1280 and 1024 px, the tab empty and with the example, all three tests and all three orifice modes: no JavaScript error, no failed request, no request to an outside address, run table without horizontal scrolling. Loading message and both error places tested with delayed and failing answers. Screenshots of the Sieve Analysis and Sieve Comparison tabs before and after, empty and with the example: identical pixel for pixel, except the clock time in the "created ..." line of the Sieve Analysis example.

Left alone because the code is shared with the sieve tabs: the texts inside the Experiment guide ("Open PDF Document: ...", "No media files found ..."), `showError()` and the button styles themselves.

Still open here: the user asked for the loading message with the Sieve Comparison tab as the example ("Compare / plot batches"). That tab is out of scope; ask before building it there. The blind QA suite was not rerun (page only, no Python change).

## Prompt for the next session: test the tool and the executables

Written on 2026-12-18 at the user's request. The branch was pushed on the same day, after this prompt was first written; the prompt below is the version for the state after the push.

```
Work in this repository on the branch KIIA-refactor-cleanup. Read AGENTS.md and
HANDOFF.md first. Your task is to test, not to build features.

RULES

Do not change main. Ask me before every push and before every commit. Do not
change a calculation, a number, a source text or a snapshot to make a test
pass: report it. Fix only what is clearly a bug, show me the fix, and add a
test for it. If you are not sure whether something is a bug, list it and ask.
I am responsible for the Flowability Calculations tab; ask before you change
anything the user sees in the two sieve tabs.

ORDER

Start with step 5a (the failed build on GitHub). Report its result to me
before you go on. Then do part 1, then the rest of part 2, then part 3.

PART 1: TEST THE TOOL ON THIS COMPUTER (after step 5a)

1. .venv/bin/python -m pytest (expected: 279 passed) and node --check on
   web/app.js and every file in web/graphs/.
2. The blind QA suite, as described in HANDOFF.md under "Repeating the blind
   QA" (expected: 21 failed, 164 passed, 4 xfailed). It was not rerun after
   the orifice modes and after the changes in the Flowability tab. Explain
   every result that differs from the expected one.
3. The full browser click-through from HANDOFF.md ("Browser click-through"),
   with a headless Chrome, once with Plotly.js and once without
   vendor/plotly.min.js. It was not repeated in full after 2026-12-18. Cover
   all three tabs, and in the Flowability tab also: the three orifice modes,
   export and re-import of a batch, "N/A" for missing values, the error
   below the top buttons and the error below the run table, and the
   "Loading ..." message with a delayed answer. Confirm: no JavaScript
   error, no failed request, no request to an outside address.
4. Rule checks from AGENTS.md: no SD for 2 or fewer valid runs anywhere
   (page, CSV, graphs), V_f > V_0 rejected by run number, no absolute path
   and no network access in the code.

PART 2: THE EXECUTABLES

The branch is on GitHub and the build workflow has run once (run
50401156900). Both jobs failed in the test step: 5 sieve and comparison
snapshot tests fail with Python 3.12 and the newest numpy, pandas and
matplotlib (see "Start here" in HANDOFF.md).

5a. THE FIRST STEP OF THE WHOLE TASK, before part 1. Find out which values differ in the 5 failed snapshot tests and by how
    much: repeat the failure in a Python 3.12 environment outside the
    repository. Show me the difference and explain the cause in plain
    words. Do not update a snapshot and do not change a calculation before
    I have decided. Then ask before you fix and push again.

After part 1, read .github/workflows/build-executables.yml and check these points.
Report each one as "fine", "fails" or "not sure":

5. The workflow uses Python 3.12 on Windows and macOS. The tests have only
   run on macOS with Python 3.9. Run pytest once with Python 3.12 if one is
   installed or can be installed without touching the repository; if not,
   say so.
6. Build the executable on this Mac with the same PyInstaller command as the
   workflow, in a temporary folder outside the repository. Start it with
   --no-browser from an empty folder and run the same checks as the step
   "Smoke-test compiled binary" of the workflow. Do not add PyInstaller to
   the requirements.
7. Does the executable hold every folder the tool reads at run time (media,
   web, vendor, sample_data; AGENTS.md rule 6)? Open the page of the built
   executable in the headless Chrome: all three tabs load, the scripts and
   the style sheet arrive, the Flowability example loads and exports.
8. The smoke test of the workflow checks the sieve endpoints only. Say what
   it does not cover (the files in web/ and vendor/, /api/flowability,
   /api/flowability_import, /api/compare) and propose additions. Ask me
   before you change the workflow.
9. Windows cannot be tested on this Mac. Read the code for what can differ
   there: file paths, line endings of the CSV files and snapshots, text
   encoding, the port, and the 4 files expected in media/. List the risks.

PART 3: THE BUILT FILES

10. When both jobs have passed: download the two artifacts into a temporary
    folder, start the macOS one on this Mac by hand (unzip, start, open the
    page, load the Flowability example, Quit Server) and report.
11. Tell me that the Windows file still has to be started once by a person
    on a Windows computer, and what they should click to check it.
12. Every further push starts the workflow again. Ask me before each push,
    then watch the run with gh until both jobs have ended.

AT THE END

Give me one list: what was tested and passed, what failed and why, what
could not be tested, and what I have to decide. Update HANDOFF.md. Do not
merge into main.
```

## Open points

These were found but not changed, because each one changes what the user sees and should be decided first. The numbers are the old ones; 1 to 4 are decided (see above).

5. **Numbers with a thousands separator.** `1.600` is read as 1.6, not 1600. **Partly fixed on 2026-12-31:** refused with a message for mesh sizes and x_max. In other fields `1.600` stays 1.6, because a weight of 1.600 g is a normal reading.
6. **An error in a CSV file with blank lines names the wrong line number**, because blank lines are removed before the lines are counted.
7. **Stale results in the Sieve Analysis tab.** After "Load Reference Sample" the old results stay visible until "Calculate" is clicked. v1.3 behaved the same.
8. **Narrow run table in the Flowability tab: fixed on 2026-12-18.** See "Next steps", point 2.
9. Very long names (over 120 characters) are cut, and two names that differ only after that point are merged.

Steps of `REFACTOR_PLAN.md` that were not done:

- Phase 3 step 6: `/api/sieve` and `/api/sieve_report` are still two endpoints, so "Calculate" analyses the data twice.
- Phase 3 step 10: the colour palettes still exist in `web/graphs/style.js` as well as in Python.
- Phase 5 step 5: the limit of 10 comparison files is still written in `web/app.js` and in Python.

Not tested:

- The Windows executable (built and smoke-tested by the workflow, never started by a person). The macOS executable was tested on 2026-12-18, see "Test session of 2026-12-18".
- Vector PDF export (`cairosvg` is not installed on the development computer; the image PDF was tested).
- Windows, and a real Chrome with a user profile (the click-through used a headless Chrome).

## Next steps

0. The test of the tool and the executables is done (see "Test session of 2026-12-18"). Its findings are decided except the slow start (fix proposed), the smoke test and the second start on Windows.
1. Decide how the page reports the `warnings` of the Sieve Comparison tab (see "Decisions of 2026-12-18").
2. Changes the user asked for on 2026-12-18. The first two and the run table are done. The new look is not started, and the user said on 2026-12-18 that it is not the next thing to do: do not start it without asking. Suggested order:
   - Every tab starts empty. **Done on 2026-12-18 (commit `7d5273d`).** The sieve table starts with the mesh sizes of `DEFAULT_SIEVE_MESH_UM` in `web/app.js` and empty weights; the Flowability tab starts with one empty batch. Checked in a headless Chrome: empty at start, every load button fills its tab, no JavaScript error, no failed request. Seen on the way and not changed: an error message of the Sieve Analysis tab appears above the table, so after a click on "Calculate" at a window height of 900 px it is outside the visible part of the page.
   - Flowability tab with one valid run: show the value of that run only, no mean marker and no "mean" wording. **Done on 2026-12-18.** Page only (`flowStripHtml()` in `web/app.js`, the legend line in `web/index.html`); the server answer, the CSV exports and the snapshots are unchanged. With one valid run of a result the scale shows the run dot, the value of that run, its class and the note "n = 1, single run"; the legend says "Diamond = mean (from 2 runs)". The count is the number of valid runs of that result (`metric.n`), not the table rows and not the "n" of the batch. Checked in a headless Chrome with 1, 2 and 3 valid runs, with 3 rows of which 1 is valid, and with 3 density runs plus 1 angle run. Seen and not changed: the four result boxes and the "All batches" table never use the word "mean", so they show a single value the same way as a mean; the CSV exports still have the column "mean" for n = 1.
   - Fresher, more professional look: blue instead of green for the interface, fewer or more angular cards. The colours that carry meaning (flow classes, badges, errors) and the graph colours stay unless the user says otherwise. Show before and after screenshots first.
   - The run table of the Flowability tab must fit without horizontal scrolling (open point 8). **Done on 2026-12-18**, before the new look, at the user's request. CSS only (`.fl-runs` in `web/style.css`): the columns share the width of the Measurements card (fixed table layout, column "No." 44 px, the others equal), the inputs have no minimum width, the cells have 8 px side padding, and a header may wrap ("t100 in s / 100 g" takes two lines). The share of the two cards is unchanged. Checked in a headless Chrome with the example for all three tests at 1440, 1280 and 1024 px: the table is as wide as its box (327 px at 1440 and 1280, before 403 to 407 px; 924 px at 1024, where the cards are stacked). Also checked with 12 orifice rows and long values at 1100, 1040, 700 and 380 px. Because the columns follow the card width, the fit holds when the new look changes paddings or fonts. Seen and not changed: the "All batches" table in the results card is 9 px wider than its box at 1440 and 1280 px (the last "Excellent" touches the edge); just above a window width of 1038 px, before the cards stack, the inputs are at their narrowest (62 px at 1040 px).
3. The workflow passes on Windows and macOS (run 50403097089).
4. Start the Windows executable by hand once (the macOS one was started on 2026-12-18).
5. Merge into `main` after approval.

## How to continue in a new session

1. Read this file and `REFACTOR_PLAN.md`. All work is committed on `KIIA-refactor-cleanup`, including the judgment calls built in the Flowability tab on 2026-12-18; the working tree is clean.
2. Set up Python once. The system Pythons on the development Mac have none of the packages:

   ```bash
   python3 -m venv .venv
   .venv/bin/pip install numpy pandas matplotlib -r requirements-dev.txt
   .venv/bin/python -m pytest            # expected: 280 passed
   .venv/bin/python Group_5_tool.py      # starts the tool
   ```

   `.venv/` is ignored by git.
3. `.venv/` exists on the development Mac since 2026-12-18.
4. **Ask before every push.** On 2026-12-18 the user first said no to a push and later approved one push of `KIIA-refactor-cleanup`. That approval does not cover later pushes.

### Repeating the blind QA

The blind test suite lies outside the repository, in the folder `blind_qa/` next to the repository folder. To run it against the current code (about 8 minutes):

```bash
.venv/bin/python ../blind_qa/make_stripped_copy.py ../blind_qa/tool_copy
cd ../blind_qa/tool_copy
BLIND_TOOL_DIR="$PWD" ../../Pharma-DoE-Tool/.venv/bin/python -m pytest .. -q -rfx -p no:cacheprovider
```

Expected today: 22 failed, 163 passed, 4 xfailed. 21 failures are explained under "Blind QA" above, the 22nd under "Test session of 2026-12-18". A different result means that the behaviour changed.

### Repeating the browser click-through

It was done with Playwright scripts driving a headless Chrome. They were temporary and are not kept. The list under "Browser click-through" above says what to cover. The Claude Chrome extension did not answer during that session, so it was not used.

The full click-through was not repeated after the changes of 2026-12-18. Two shorter checks were done in a headless Chrome, both without a JavaScript error or a failed request: the Sieve Comparison and the Sieve Analysis tab were opened once while the warning box still existed; and after "every tab starts empty" all three tabs were checked at start, with every load button, with "Calculate" on the empty sieve table and with "Clear" (with Plotly.js only, no uploads or exports). A headless Chrome of Playwright is in `~/Library/Caches/ms-playwright`; `playwright-core` must be installed outside the repository (for example in a temporary folder) to drive it.

## Notes

- The local remote is still `quack-quack-pimper/Pharma-DoE-Tool`. GitHub confirmed on 2026-12-18 that the repository moved to `quack-quack-dev/Pharma-DoE-Tool`; pushes are redirected. Use `-R quack-quack-dev/Pharma-DoE-Tool` with `gh`.
