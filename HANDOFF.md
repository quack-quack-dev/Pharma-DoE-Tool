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
- `tests/` holds 226 tests: snapshots of every calculation, hand-calculated formulas, the `AGENTS.md` rules, bad input, and the web server.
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

1. Read this file and `REFACTOR_PLAN.md`. All work of the refactor is committed on `KIIA-refactor-cleanup`; the working tree is clean.
2. Set up Python once. The system Pythons on the development Mac have none of the packages:

   ```bash
   python3 -m venv .venv
   .venv/bin/pip install numpy pandas matplotlib -r requirements-dev.txt
   .venv/bin/python -m pytest            # expected: 226 passed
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
