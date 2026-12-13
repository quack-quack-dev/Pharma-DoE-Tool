# HANDOFF.md — Group 5 Powder Characterization Tool

## Current Repository & Branch State (`quack-quack-dev/Pharma-DoE-Tool`)
*(Note: GitHub account was renamed from `quack-quack-pimper` to `quack-quack-dev`; ensure `quack-quack-dev/Pharma-DoE-Tool` is attached in Antigravity Project Resources for push access.)*

- **`main` (`599fd50` / `6ba862f`):** Stable baseline with 5 analytical tabs (`Sieve Analysis`, `Carr & Hausner`, `Angle of Repose`, `Orifice Flow Rate`, `Batch Flowability CSV`), dynamic relative `media/` loading (`GET /api/media`, `GET /media/*`), 4 offline SVG schematics, cleaned-up media headers (no redundant `media/` labels or figcaptions), fixed CSS chevron escape (`\\25B8`), and concise `README.md`. Passed 311/311 blind QA checks.
- **`LEO-prototype-merge`:** Branched from `main` (`6ba862f`). Cleanly merges Leonardo's prototype features directly into `Group_5_tool.py` (`# Source:` citations preserved) and adds full standalone Windows (`.exe`) + macOS PyInstaller support. **Three tabs, in this order: `Sieve Analysis`, `Sieve Comparison`, `Flowability Calculations`.**
  - **Flowability Calculations (2026-12-13, design "D+V7v4.2"):** replaces the four old tabs `Carr & Hausner`, `Angle of Repose`, `Orifice Flow Rate` and `Batch Flowability CSV`.
    - Several batches, each with several runs; test switch `Carr & Hausner / Angle / Orifice`; results update live.
    - Ph. Eur. 2.9.36 class scale (Carr index, Hausner ratio, angle of repose): diamond = mean, bar = ± SD, dots = runs, with hover labels; plus an "All batches" table. The orifice flow rate gets no class (Ph. Eur. gives none).
    - Each run is validated on its own. A run with V_f > V_0, a partly filled test or an invalid number is reported by run number and left out. Runs with Carr index < 1 % or angle of repose < 25° are flagged.
    - SD only from 3 or more valid runs (AGENTS.md rule 8); with 1–2 runs the mean and the individual runs are shown.
    - Load example (embedded course dataset), Import CSV (course format, grouped by `sample_code`), "Export" (summary of all batches) and "Export as CSV" (runs of the selected batch).
    - Local endpoints `POST /api/flowability` and `POST /api/flowability_import`. The old endpoints `/api/carr_hausner`, `/api/angle`, `/api/flow_rate` and `/api/flowability_batch` were removed.
    - Removed options: orifice "fixed mass / fixed time" presets (the tab takes m and t) and the cm/mm switch for the angle (mm only).
  - **Sieve Comparison** tab (`POST /api/compare`, 1–10 CSV files, combined vs. individual views, demo loader)
  - **Switchable histogram type** (`grouped` `dQ3 [%]` bars vs. `panels` `q3 [%/µm]`, auto-fallback when sieve stacks differ)
  - **Metadata footers** on exported PNGs (monospace footer + PNG `tEXt` tags + `metadata.txt` with SHA-256 data hash)
  - **Carr / Hausner / Angle comparisons** from optional CSV columns (`powder_mass_g`, `v0_ml`, `vf_ml`, `aor_height_mm`, `aor_diameter_mm`, `aor_base_height_mm`) + Ph. Eur. 2.9.36 Good-flow shaded bar chart
  - **ZIP download buttons** (`POST /api/sieve_report` and `POST /api/compare`, including German-Excel `comparison_table.csv` with UTF-8 BOM, `;` delimiter, decimal comma)
  - **Retained vs. lost powder balance & limit checks** (progress bar, Ph. Eur. 2.9.38 `<= 5%` loss check, optional min/max acceptance limits)
  - **Auto-calculating CSV upload** (auto-fills optional `initial_mass_g` & formulation details in Tab 1 and auto-calculates)
  - **PyInstaller Standalone Executable Support (`Group_5_tool.py`):**
    - Dynamic frozen/unfrozen `media/` resolution (`_get_executable_base_dir`, `_get_bundled_media_dir`, `get_media_roots`): checks optional external `media/` beside `.exe` / macOS binary / `.app` bundle first, falling back to bundled `sys._MEIPASS / "media"` so single-file executables work standalone with zero external folders.
    - `LocalHTTPServer(ThreadingHTTPServer)` with `_CALC_LOCK` around Matplotlib rendering so idle browser preconnect sockets never stall requests or shutdown.
    - `_safe_print` guard for detached `sys.stdout` (`pythonw`) and legacy Windows console codepages (`cp437`/`cp850`), `--no-browser` CLI flag for automated smoke tests, and `multiprocessing.freeze_support()`.
  - **Cross-Platform Build Workflow (`.github/workflows/build-executables.yml`):**
    - Builds `Group_5_tool.exe` (`windows-latest`) and `Group_5_tool` (`macos-latest`, preserved with `+x` permissions via `ditto -c -k`), runs isolated offline HTTP + Matplotlib + `_MEIPASS` smoke tests against each compiled binary, and uploads downloadable Actions artifacts (`Group_5_tool-Windows-exe` and `Group_5_tool-macOS`).

## Key Files
- `Group_5_tool.py` — Main offline application (embedded UI + math + local 127.0.0.1 server + PyInstaller-aware media resolver). All `/api/...` routes are served by this local server; the tool makes no internet calls.
- `media/` — `sieve_analysis.svg`, `carr_hausner.svg`, `angle_of_repose.svg`, `orifice_flow.svg`
- `sample_data/` — `example_PD01.csv`, `sieve_PD01.csv`, `sieve_reference.csv`, `flowability_complete_dataset.csv`, `dummy_batch_{A,B,C}.csv`
- `AGENTS.md` — Permanent agent rules (Master Law)
- `HANDOFF.md` — Session state & executable build documentation
- `docs/flowability_redesign_research.md` — Research behind the Flowability Calculations redesign
- `.github/workflows/build-executables.yml` — Windows & macOS PyInstaller CI build + smoke-test workflow

## Next Steps
0. Open the Flowability Calculations tab in a browser once and check the layout and the hover labels (not yet checked visually).
1. Re-attach the renamed repository `quack-quack-dev/Pharma-DoE-Tool` in Antigravity Project Resources (replacing stale `quack-quack-pimper/Pharma-DoE-Tool`), then push `LEO-prototype-merge` (if GitHub App blocks `.github/workflows/build-executables.yml`, add that workflow file via GitHub UI or local git push).
2. Confirm both `windows-latest` (`Group_5_tool-Windows-exe`) and `macos-latest` (`Group_5_tool-macOS`) workflow artifacts pass and download cleanly from GitHub Actions.
