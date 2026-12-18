# HANDOFF.md — Group 5 Powder Characterization Tool

State of the work on 2026-12-18. How to run and use the tool is in `README.md`; the permanent rules are in `AGENTS.md`.

## Branches

| Branch | State |
|---|---|
| `main` | Old stable baseline with five tabs, one file. Not touched. |
| `KIIA-prototype` | Tool version v1.3 in one 11,149-line file (`abbda64`). Starting point of the refactor. |
| `KIIA-refactor-cleanup` | **Current work.** The refactor described in `REFACTOR_PLAN.md`. Local only, not pushed yet. |

Merging into `main` needs explicit approval (`AGENTS.md` rule 7).

## What the refactor did

Same features and same numbers as v1.3, in a smaller and clearer codebase:

- `Group_5_tool.py` is a 46-line start file. The Python code lives in `powder_tool/` (about 4,200 lines, one topic per file), the page in `web/`, Plotly.js in `vendor/`.
- The twelve bugs B1 to B12 from `REFACTOR_PLAN.md` are fixed.
- Dead code, self-defence code and the duplicated formulas are gone: each formula and each Ph. Eur. class limit exists once.
- `tests/` holds 279 tests (226 after the refactor, 53 for the orifice modes): snapshots of every calculation, hand-calculated formulas, the `AGENTS.md` rules, bad input, and the web server.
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

Judgment calls: **decided by the user on 2026-12-18, not built yet.** The next task is to build them with the prompt below.

**Scope: the Flowability Calculations tab only.** The user said on 2026-12-18 that they are not responsible for the Sieve Analysis and Sieve Comparison tabs (group work). Nothing in those two tabs is to be changed in this task. The user knows that the tabs will then differ from each other (for example "m / g" in the Flowability tab and "[µm]" in the sieve tabs) and accepted this.

| # | Topic | Decision |
|---|---|---|
| 1 | Capital letters | Sentence case for buttons, headings, labels and table headers. |
| 2 | Button styles | The same kind of action has the same style; add and clear buttons grey; the dark green primary style only for the main action of the tab. |
| 3 | Words | "graphs" instead of "plots", "example" instead of "sample" for the built-in data. |
| 4 | Units | Not brackets. Write quantity / unit: "m / g", "t / s". |
| 5 | Hausner ratio decimals | No change (3 on the scale, 2 in "All batches"). |
| 6 | Missing value | "N/A" instead of "—". |
| 7a | Layout | Heading and a short description inside the first card; the "Batches" card smaller and closer to the Measurements and Results cards. |
| 7b | Experiment Guide | Closed at start. |
| 8 | Sources | One place, one wording pattern ("Source: ..."); content unchanged. The user asked to recheck the content against the original texts: the tool's developer assistant has no access to the pharmacopoeia or the ISO standard, so it can only list the sources for the user to check. |
| 9 | Texts that come from Python | No change. |
| 10 | Errors and loading | An error appears next to the button or field that caused it. New: a "Loading ..." message while an action takes long. |

More on number 9. It covers more than the three texts first named. In the Sieve Comparison tab Python writes: the graph headings ("Cumulative undersize Q3 - all batches", "Mass share per size class - all batches"), every header of the comparison table (`compare_table_header` in `powder_tool/api.py`, for example "Relative span [-]"), the cell text "(>5% loss)", and the six labels of the boxes under "Show individually" ("Relative Span [−]", not in the report as written earlier). All of them stay as they are.

Dropped by the scope: the user asked for the loading message with the Sieve Comparison tab as the example ("Compare / plot batches"). That tab is out of scope now; ask before building it there.

### Prompt for the next session

```
Work in this repository on the branch KIIA-refactor-cleanup. Read AGENTS.md and
HANDOFF.md first (section "Consistency review of the page", the table of
decisions). Do not push and do not commit without asking me.

Build the decisions below. Where a point says "ask", ask me before you build it.

SCOPE

Only the Flowability Calculations tab. I am not responsible for the Sieve
Analysis and Sieve Comparison tabs: do not change anything the user sees in
those two tabs, also not through shared files (web/style.css, web/app.js,
the page header, the tab bar, the footer). If a decision cannot be built
without touching them, stop and ask.

DECISIONS

1. Capital letters: sentence case in the Flowability tab, for buttons,
   headings, labels and table headers ("Upload flowability CSV"). Names,
   abbreviations and symbols keep their spelling (Ph. Eur., CSV, Carr,
   Hausner). The tab bar is shared, so the tab name "Flowability
   Calculations" stays; tell me what you do with the heading of the tab,
   which was made equal to the tab name on 2026-12-18, or ask.

2. Button styles: the same kind of action has the same style. Add and clear
   buttons are grey (the secondary style). The dark green primary style is
   only for the main action of the tab. Tell me which button that is, or
   ask. Use only styles that exist.

3. Words: "graphs" instead of "plots" and "example" instead of "sample" for
   the built-in data, wherever the Flowability tab says otherwise.

4. Units: write quantity / unit, for example "m / g", "t / s", "V0 / mL".
   No brackets and no "in g". This applies to what the tab shows: the run
   table, the constant of the orifice test, the result boxes and the header
   of the "All batches" table. Do not change the column names of CSV
   exports and imports; old files must still load. Ask me how to write
   these three cases before you build them: the flow time per 100 g (today
   "t100 in s / 100 g"), values without a unit, and per cent.

5. Hausner ratio decimals: no change.

6. Missing value: show "N/A" instead of "—" where a result is missing or
   was not measured. Tell me what you do with the empty result boxes of a
   new batch, or ask.

7a. Layout: heading and a short description inside the first card, like the
    two sieve tabs have it. Make the "Batches" card smaller and put it
    closer to the Measurements and Results cards. Show me a screenshot of
    your proposal before you finish it.

7b. The Experiment Guide is closed at start (it already is; keep it so).

8. Sources: the tab shows its sources in one place, with the wording
   pattern "Source: ...". The content of a source stays as it is. You do
   not have the pharmacopoeia: do not check a source from memory. Give me a
   list of every source the tab shows and that the flowability code cites,
   say where the same source is cited differently, and mark what I should
   check against the original text. If I give you a passage, compare it and
   report differences; do not correct a source on your own.

9. Texts that come from Python: no change.

10. Errors: an error message appears next to the button or field that
    caused it, visible after the click without scrolling.
    Loading message: when an action of the tab takes long (load example,
    CSV upload, export), show "Loading ..." near the button until the
    result or an error is there. Not for actions that finish at once, and
    not for the calculation that runs while the user types. The button
    cannot be clicked a second time while it is loading.

LIMITS

This is not the new look. Do not change the colours, the fonts or the card
style, except what points 2 and 7a need. Do not change any calculation, any
number or the content of any scientific source. Do not rename CSV columns.
Do not change any text that Python writes. Follow AGENTS.md.

CHECK

Run pytest (expected: 279 passed), and node --check on every changed file in
web/. No snapshot should change in this task. If one does, stop and show me
the difference before you update it.

In a browser at 1440, 1280 and 1024 px: the Flowability tab empty and with
the example, all three tests and all three orifice modes. Confirm: no
JavaScript error, no failed request, the run table fits without horizontal
scrolling, the loading message appears and disappears. Take screenshots of
the Sieve Analysis and Sieve Comparison tabs before and after, empty and
with the example, and confirm that they are identical. Show me before and
after screenshots of every place you changed.

At the end, update HANDOFF.md, tell me what you decided yourself, and ask
me before you commit.
```

## Open points

These were found but not changed, because each one changes what the user sees and should be decided first. The numbers are the old ones; 1 to 4 are decided (see above).

5. **Numbers with a thousands separator.** `1.600` is read as 1.6, not 1600.
6. **An error in a CSV file with blank lines names the wrong line number**, because blank lines are removed before the lines are counted.
7. **Stale results in the Sieve Analysis tab.** After "Load Reference Sample" the old results stay visible until "Calculate" is clicked. v1.3 behaved the same.
8. **Narrow run table in the Flowability tab: fixed on 2026-12-18.** See "Next steps", point 2.
9. Very long names (over 120 characters) are cut, and two names that differ only after that point are merged.

Steps of `REFACTOR_PLAN.md` that were not done:

- Phase 3 step 6: `/api/sieve` and `/api/sieve_report` are still two endpoints, so "Calculate" analyses the data twice.
- Phase 3 step 10: the colour palettes still exist in `web/graphs/style.js` as well as in Python.
- Phase 5 step 5: the limit of 10 comparison files is still written in `web/app.js` and in Python.

Not tested:

- The executables. The workflow now also runs `pytest` and builds on this branch, but it has not run since these changes, because the branch is not pushed. The tests have only run on macOS with Python 3.9 so far.
- Vector PDF export (`cairosvg` is not installed on the development computer; the image PDF was tested).
- Windows, and a real Chrome with a user profile (the click-through used a headless Chrome).

## Next steps

0. **Next task:** build the decided judgment calls in the Flowability tab with the prompt in "Consistency review of the page".
1. Decide how the page reports the `warnings` of the Sieve Comparison tab (see "Decisions of 2026-12-18").
2. Changes the user asked for on 2026-12-18. The first two and the run table are done. The new look is not started, and the user said on 2026-12-18 that it is not the next thing to do: do not start it without asking. Suggested order:
   - Every tab starts empty. **Done on 2026-12-18 (commit `7d5273d`).** The sieve table starts with the mesh sizes of `DEFAULT_SIEVE_MESH_UM` in `web/app.js` and empty weights; the Flowability tab starts with one empty batch. Checked in a headless Chrome: empty at start, every load button fills its tab, no JavaScript error, no failed request. Seen on the way and not changed: an error message of the Sieve Analysis tab appears above the table, so after a click on "Calculate" at a window height of 900 px it is outside the visible part of the page.
   - Flowability tab with one valid run: show the value of that run only, no mean marker and no "mean" wording. **Done on 2026-12-18.** Page only (`flowStripHtml()` in `web/app.js`, the legend line in `web/index.html`); the server answer, the CSV exports and the snapshots are unchanged. With one valid run of a result the scale shows the run dot, the value of that run, its class and the note "n = 1, single run"; the legend says "Diamond = mean (from 2 runs)". The count is the number of valid runs of that result (`metric.n`), not the table rows and not the "n" of the batch. Checked in a headless Chrome with 1, 2 and 3 valid runs, with 3 rows of which 1 is valid, and with 3 density runs plus 1 angle run. Seen and not changed: the four result boxes and the "All batches" table never use the word "mean", so they show a single value the same way as a mean; the CSV exports still have the column "mean" for n = 1.
   - Fresher, more professional look: blue instead of green for the interface, fewer or more angular cards. The colours that carry meaning (flow classes, badges, errors) and the graph colours stay unless the user says otherwise. Show before and after screenshots first.
   - The run table of the Flowability tab must fit without horizontal scrolling (open point 8). **Done on 2026-12-18**, before the new look, at the user's request. CSS only (`.fl-runs` in `web/style.css`): the columns share the width of the Measurements card (fixed table layout, column "No." 44 px, the others equal), the inputs have no minimum width, the cells have 8 px side padding, and a header may wrap ("t100 in s / 100 g" takes two lines). The share of the two cards is unchanged. Checked in a headless Chrome with the example for all three tests at 1440, 1280 and 1024 px: the table is as wide as its box (327 px at 1440 and 1280, before 403 to 407 px; 924 px at 1024, where the cards are stacked). Also checked with 12 orifice rows and long values at 1100, 1040, 700 and 380 px. Because the columns follow the card width, the fit holds when the new look changes paddings or fonts. Seen and not changed: the "All batches" table in the results card is 9 px wider than its box at 1440 and 1280 px (the last "Excellent" touches the edge); just above a window width of 1038 px, before the cards stack, the inputs are at their narrowest (62 px at 1040 px).
3. Push `KIIA-refactor-cleanup` and check that the workflow passes on Windows and macOS.
4. Start one built executable by hand on each system.
5. Merge into `main` after approval.

## How to continue in a new session

1. Read this file and `REFACTOR_PLAN.md`. All work is committed on `KIIA-refactor-cleanup`, including the orifice modes and the consistency fixes of 2026-12-18 (two commits, see the two sections above "Open points"); the working tree is clean.
2. Set up Python once. The system Pythons on the development Mac have none of the packages:

   ```bash
   python3 -m venv .venv
   .venv/bin/pip install numpy pandas matplotlib -r requirements-dev.txt
   .venv/bin/python -m pytest            # expected: 279 passed
   .venv/bin/python Group_5_tool.py      # starts the tool
   ```

   `.venv/` is ignored by git.
3. `.venv/` exists on the development Mac since 2026-12-18.
4. **Do not push.** On 2026-12-18 the user was asked whether to push `KIIA-refactor-cleanup` to GitHub and said no. Ask again before any push.

### Repeating the blind QA

The blind test suite lies outside the repository, in the folder `blind_qa/` next to the repository folder. To run it against the current code (about 8 minutes):

```bash
.venv/bin/python ../blind_qa/make_stripped_copy.py ../blind_qa/tool_copy
cd ../blind_qa/tool_copy
BLIND_TOOL_DIR="$PWD" ../../Pharma-DoE-Tool/.venv/bin/python -m pytest .. -q -rfx -p no:cacheprovider
```

Expected today: 21 failed, 164 passed, 4 xfailed. The 21 failures are explained under "Blind QA" above. A different result means that the behaviour changed.

### Repeating the browser click-through

It was done with Playwright scripts driving a headless Chrome. They were temporary and are not kept. The list under "Browser click-through" above says what to cover. The Claude Chrome extension did not answer during that session, so it was not used.

The full click-through was not repeated after the changes of 2026-12-18. Two shorter checks were done in a headless Chrome, both without a JavaScript error or a failed request: the Sieve Comparison and the Sieve Analysis tab were opened once while the warning box still existed; and after "every tab starts empty" all three tabs were checked at start, with every load button, with "Calculate" on the empty sieve table and with "Clear" (with Plotly.js only, no uploads or exports). A headless Chrome of Playwright is in `~/Library/Caches/ms-playwright`; `playwright-core` must be installed outside the repository (for example in a temporary folder) to drive it.

## Notes

- The remote is still `quack-quack-pimper/Pharma-DoE-Tool`. The earlier handoff says the account was renamed to `quack-quack-dev`; check the remote address before pushing.
