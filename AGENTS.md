# AGENTS.md — Group 5 Powder Characterization Tool (HHU Düsseldorf)

Permanent rules governing every AI agent working on `quack-quack-pimper/Pharma-DoE-Tool`.

## Core Project Rules (Master Law)

1. **Strict Offline Execution:** The tool must run 100% offline on a fresh grading laptop (Windows or macOS). Never add external API calls, internet downloads at runtime, external CDNs, or external web fonts.
2. **Dynamic Relative Paths Only (Never Hardcode Absolute Paths):** Always resolve bundled/external assets (`media/`) relative to the script or PyInstaller bundle (`sys._MEIPASS` / `Path(sys.executable).resolve().parent` / `Path(__file__).resolve().parent`). Never write absolute paths (`/home/...`, `/Users/...`, `C:\...`).
3. **Zero-Crash Protocol:** Never silently assume valid input or crash on bad data. Validate all numeric inputs (`parse_finite_float` rejecting `None`, `bool`, `bytes`, `NaN`, `±Inf`), CSV schemas (trailing commas, duplicate headers, blank cells), HTTP payloads (`Content-Length`, malformed UTF-8/JSON, `allow_nan=False`), and missing/empty `media/` folders with clear human-readable errors or fallbacks.
4. **Explicit Scientific Traceability:** Every mathematical equation, constant, unit conversion, and pharmacopeial threshold must include a brief inline `# Source:` comment (e.g., `# Source: Ph. Eur. 2.9.36, Table 2.9.36.-2`, `# Source: Ph. Eur. 2.9.38`, `# Source: ISO 9276-1`). Preserve all scientific sources. Use `# Source:` only for science (pharmacopoeia, ISO, USP, lab protocol); explain everything else (ports, file handling, Python details) in a plain comment.
5. **Tests and Blind QA:** Run `pytest` before every commit (`pip install -r requirements-dev.txt` once). The snapshot tests in `tests/snapshots/` fail when any calculated result changes; update them with `pytest --update-snapshots` only for an intended change and check the difference with `git diff`. Before merging to `main`, also verify the logic on a comment- and docstring-stripped copy with adversarial tests.
6. **Project Layout & Packaging Standards:**
   - `Group_5_tool.py` is the start file. Python code lives in `powder_tool/` (one topic per file), the page in `web/` (HTML, CSS, JS), Plotly.js in `vendor/`, example data in `sample_data/`, explanatory schematics/photos/videos in `media/`, tests in `tests/`. Do not put HTML, CSS or JS into Python strings.
   - The whole folder is the submission. The tool itself needs only `numpy`, `pandas` and `matplotlib`; never add another runtime dependency or a build step.
   - Always call `matplotlib.use("Agg")` before importing `matplotlib.pyplot`; only `powder_tool/plots.py` imports pyplot.
   - After editing, run `pytest` and `node --check` on every changed file in `web/`.
   - The executable build (`.github/workflows/build-executables.yml`) must bundle every folder the tool reads at run time (`media`, `web`, `vendor`, `sample_data`).
7. **Git Branch Discipline:** Never overwrite `main` without explicit user approval. Develop and test new work on feature branches (for example `KIIA-refactor-cleanup`).
8. **Measurement Statistics & Plausibility:**
   - **No SD for n ≤ 2:** Never calculate, display, export or plot a standard deviation (no `± SD` text, no error bar) when a result has 2 or fewer valid runs. Show the mean and the individual runs only. The sample SD (n − 1) is used from n ≥ 3 valid runs. Count only runs that passed validation, not table rows.
   - **V_f ≤ V_0:** The tapped volume V_f must be smaller than or equal to the bulk (poured) volume V_0 (`# Source: Ph. Eur. 2.9.34`, tapping can only consolidate the powder). Reject any run with V_f > V_0 with a clear human-readable error naming the run, and exclude it from bulk/tapped density, Carr index and Hausner ratio. Never clamp, swap or silently drop the values.
