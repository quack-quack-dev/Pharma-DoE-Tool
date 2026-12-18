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
- `tests/` holds 212 tests: snapshots of every calculation, hand-calculated formulas, the `AGENTS.md` rules, bad input, and the web server.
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

The check for half a character was added after this rerun; the suite was not run a third time.

## Open points

These were found but not changed, because each one changes what the user sees and should be decided first.

1. **Double rounding of two displayed values.** A standard deviation and the relative span are rounded to 4 decimals and then again for display. In rare cases the last shown digit is off by one (Hausner SD 0.0715067 shows as 0.071 instead of 0.072; relative span 7.01152 as 7.011 instead of 7.012). A fix changes snapshot values.
2. **Class of a mean that rounds to a limit.** A Carr index of 10.04 % is shown as "10.0 %" with the class "Good", because the unrounded value decides the class. This is consistent everywhere, but it can look like a mistake. The alternative is to classify the value as displayed.
3. **Optional CSV columns are read from the first data row only.** A value written in a later row is ignored without a note. The same goes for an incomplete set of flow columns in a comparison file.
4. **V_f > V_0 in a comparison file stops the whole comparison.** The message names the batch, but the other files are not shown.
5. **Numbers with a thousands separator.** `1.600` is read as 1.6, not 1600.
6. **An error in a CSV file with blank lines names the wrong line number**, because blank lines are removed before the lines are counted.
7. **Stale results in the Sieve Analysis tab.** After "Load Reference Sample" the old results stay visible until "Calculate" is clicked. v1.3 behaved the same.
8. **Narrow run table in the Flowability tab.** At a window width of 1440 px the third column is partly cut off and must be scrolled.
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

1. Decide the open points 1 to 4.
2. Push `KIIA-refactor-cleanup` and check that the workflow passes on Windows and macOS.
3. Start one built executable by hand on each system.
4. Merge into `main` after approval.

## How to continue in a new session

1. Read this file and `REFACTOR_PLAN.md`. All work of the refactor is committed on `KIIA-refactor-cleanup`; the working tree is clean.
2. Set up Python once. The system Pythons on the development Mac have none of the packages:

   ```bash
   python3 -m venv .venv
   .venv/bin/pip install numpy pandas matplotlib -r requirements-dev.txt
   .venv/bin/python -m pytest            # expected: 212 passed
   .venv/bin/python Group_5_tool.py      # starts the tool
   ```

   `.venv/` is ignored by git.
3. Ask the user for the four decisions under "Open points" (points 1 to 4) before changing any of them.
4. **Do not push.** On 2026-12-18 the user was asked whether to push `KIIA-refactor-cleanup` to GitHub and said no. Ask again before any push.

### Repeating the blind QA

The blind test suite lies outside the repository, in the folder `blind_qa/` next to the repository folder. To run it against the current code (about 8 minutes):

```bash
.venv/bin/python ../blind_qa/make_stripped_copy.py ../blind_qa/tool_copy
cd ../blind_qa/tool_copy
BLIND_TOOL_DIR="$PWD" ../../Pharma-DoE-Tool/.venv/bin/python -m pytest .. -q -rfx -p no:cacheprovider
```

Expected today: 14 failed, 171 passed, 4 xfailed. The 14 failures are explained under "Blind QA" above. A different result means that the behaviour changed.

### Repeating the browser click-through

It was done with Playwright scripts driving a headless Chrome. They were temporary and are not kept. The list under "Browser click-through" above says what to cover. The Claude Chrome extension did not answer during that session, so it was not used.

## Notes

- The remote is still `quack-quack-pimper/Pharma-DoE-Tool`. The earlier handoff says the account was renamed to `quack-quack-dev`; check the remote address before pushing.
