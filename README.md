# Group 5: Powder Characterization Tool

An evaluation tool for powder characterization in the pharmaceutical technology lab (HHU Düsseldorf). It opens as a page in your browser and runs completely on your own computer (`127.0.0.1`). No internet connection is needed, and no data leaves the computer.

## What the tool does

The page has four tabs:

1. **Sieve Analysis:** particle size distribution from sieve weights (Ph. Eur. 2.9.38, ISO 9276-1). Shows D10, D50, D90, span, the cumulative curve Q3 and the density distribution q3, and the powder balance (retained vs. lost).
2. **Sieve Comparison:** compares 1 to 10 batches from CSV files, in one graph or batch by batch, with an optional reference batch and acceptance limits.
3. **Flowability Calculations:** Carr index and Hausner ratio, angle of repose and flow through an orifice for several batches with several runs each (Ph. Eur. 2.9.16, 2.9.34, 2.9.36). The orifice test has three input modes: mass constant (the time is measured per run), time constant (the mass is measured per run) and free input (both per run). The result is always the flow time per 100 g.
4. **Design of Experiments:** plans 2^k and 3^k full factorial experiments with 2 to 5 factors, center points and replicates, and evaluates them: effects, ANOVA, curvature test, model simplification, check of the assumptions, contour plot, best setting, prediction, and an overlay plot (design space) for several results. The results are typed in, or calculated from sieve weights. Checked against the published FDA example "Quality by Design for ANDAs" (`tests/test_doe.py`).

Results can be downloaded as PNG, SVG, PDF, CSV and ZIP files.

## How to run it

You need Python 3.9 or newer.

1. Install the three required packages once:

   ```bash
   pip install numpy pandas matplotlib
   ```

2. Unpack the ZIP, go into the folder that contains `Group_5_tool.py` and start the tool:

   ```bash
   python Group_5_tool.py
   ```

   On some systems the command is `python3` instead of `python`.

The browser opens by itself. If it does not, open the address that is printed in the terminal (normally `http://127.0.0.1:8765/`). To stop the tool, click **Quit Server** on the page or press `Ctrl+C` in the terminal.

Keep the folder together. The tool needs the folders `powder_tool/`, `web/`, `vendor/`, `sample_data/` and `media/` next to `Group_5_tool.py`.

### Optional package

The tool works without it. With `cairosvg` installed (or `svglib` and `reportlab`), the PDF export of a single graph contains a sharp vector drawing. Without it, the PDF contains the graph as an image.

### Executables

The GitHub Actions workflow `.github/workflows/build-executables.yml` builds a standalone Windows executable (`Group_5_tool.exe`) and a macOS application bundle (`Group_5_tool.app`) branded with the Group 5 icon. These need no Python installation. The workflow runs on every push to `main` and to the working branches named in the file. It first runs the tests, then builds the package, then starts it once in an isolated offline folder to check that it answers. Both builds can be downloaded from the finished run on GitHub (tab "Actions", section "Artifacts": `Group_5_tool-Windows-exe` and `Group_5_tool-macOS-app`).

Things to know about the executables:

- **Silent background start with loading splash.** Both `Group_5_tool.exe` (Windows) and `Group_5_tool.app` (macOS) run without opening a terminal window. On Windows, a Group 5 splash card shows unpacking and library-loading progress until the browser opens (first start may take 10 to 30 seconds while Matplotlib builds its local font cache); click **Quit server** in the top-right header of the web page when finished.
- **macOS:** `Group_5_tool.app` runs on Macs with Apple Silicon (M1 and newer). Unpack the inner `Group_5_tool-macOS-app.zip` by double-click to extract `Group_5_tool.app`. If macOS blocks the first start, right-click `Group_5_tool.app` and choose "Open", or run `xattr -cr Group_5_tool.app` (see `README_macOS.txt` next to the archive).
- **Windows:** `Group_5_tool.exe` is not code-signed, so Windows SmartScreen may warn at the first start. Click "More info" and then "Run anyway".
- Your own pictures can be placed in a `media/` folder next to `Group_5_tool.exe` or `Group_5_tool.app`.
- **Building locally with PyInstaller:** if you build on your own computer instead of downloading the GitHub Actions artifact, include all four runtime folders (`media`, `web`, `vendor`, `sample_data`) — on Windows use `;`, on macOS/Linux use `:`:

  ```bash
  # Windows (PowerShell / CMD — no terminal window, with startup splash screen)
  pyinstaller --noconfirm --clean --onefile --windowed --name Group_5_tool --icon .github/icons/Group_5_tool.ico --splash .github/icons/Group_5_splash.png --splash-center active --add-data "media;media" --add-data "web;web" --add-data "vendor;vendor" --add-data "sample_data;sample_data" --hidden-import matplotlib.backends.backend_agg Group_5_tool.py

  # macOS (.app bundle)
  pyinstaller --noconfirm --clean --onedir --windowed --name Group_5_tool --icon .github/icons/Group_5_tool.icns --osx-bundle-identifier de.hhu.group5.powder-tool --add-data "media:media" --add-data "web:web" --add-data "vendor:vendor" --add-data "sample_data:sample_data" --hidden-import matplotlib.backends.backend_agg Group_5_tool.py
  ```


## Where the code lives

| Path | Content |
|---|---|
| `Group_5_tool.py` | Start file. Checks the packages and starts the server. |
| `powder_tool/numeric.py` | Reading numbers and CSV text safely, mean and standard deviation |
| `powder_tool/sieve.py` | Sieve maths: Q3, q3, D10/D50/D90, span, powder balance, acceptance limits |
| `powder_tool/flowability.py` | Carr index, Hausner ratio, angle of repose, orifice flow, flow classes |
| `powder_tool/plots.py` | Every Matplotlib picture (the only file that uses `pyplot`) |
| `powder_tool/graph_data.py` | Data for the interactive graphs |
| `powder_tool/export.py` | Metadata lines, ZIP, CSV and PDF files |
| `powder_tool/doe/` | Design of Experiments: `core.py` (plan, regression, ANOVA, F and t distribution), `data_input.py`, `analysis.py`, `plots.py`, `helpers.py`, `api.py` |
| `powder_tool/api.py` | One function per `/api/...` address of the page |
| `powder_tool/server.py` | The local web server |
| `powder_tool/media.py`, `paths.py` | Finding the pictures and the tool's own folders |
| `web/` | The page: `index.html`, `style.css`, `app.js` (tabs, forms, tables), `graphs.css` and `graphs/` (interactive graphs), `doe.css` and `doe.js` (Design of Experiments tab) |
| `vendor/plotly.min.js` | Plotly.js, which draws the interactive graphs. It ships with the tool, so nothing is downloaded. |
| `sample_data/` | Example CSV files |
| `media/` | Explanatory schematics shown in the tabs |
| `tests/` | Automatic tests |

Every formula and every pharmacopoeial limit in the Python code has a `# Source:` comment that names where it comes from.

If `vendor/plotly.min.js` is missing, the tool still works and shows static images instead of the interactive graphs.

## CSV files

Files may use commas with decimal points, or semicolons with decimal commas (as German Excel saves them). Every tab has a **Download CSV template** button and a fold-out column guide right below the upload button; the template files (`template_sieve.csv`, `template_sieve_comparison.csv`, `template_flowability.csv`) and lab examples are in `sample_data/`.

**Sieve data** (Tabs 1 and 2): one row per sieve from the coarsest sieve down to the pan (`mesh_um` = 0 in the last row).

| Column | Meaning |
|---|---|
| `mesh_um`, `empty_g`, `full_g` | Required: mesh size, weight of the empty sieve, weight of sieve plus powder |
| `initial_mass_g` | Optional: sample mass before sieving, for the powder balance |
| `formulation`, `binder`, `ls_ratio`, ... | Optional: free-text details that are added to the exports |
| `powder_mass_g`, `v0_ml`, `vf_ml` | Optional: one bulk and tapped density measurement for the comparison table |
| `aor_height_mm`, `aor_diameter_mm`, `aor_base_height_mm` | Optional: one angle of repose measurement for the comparison table |

Optional values are read from the first data row.

**Flowability data** (Tab 3): one row per run with the columns `sample_code`, `group_run`, `mass_g`, `v0_ml`, `vt_ml`, `total_height_mm`, `h_base_mm`, `diameter_mm`. Rows with the same `sample_code` form one batch.

Optional columns for the orifice test:

| Column | Meaning |
|---|---|
| `orifice_mass_g`, `orifice_time_s` | Mass and flow time of the run |
| `orifice_mode` | `free`, `mass` or `time`. Without this column the batch is read as `free`. With `mass` or `time` the constant value must be the same in every row of the batch. |

A file written by "Export as CSV" of one batch can be uploaded again. The file written by "Export all batches as CSV" holds only the results, not the runs, and cannot be uploaded.

## Rules the tool follows

- A standard deviation is shown only from 3 valid runs. With 1 or 2 runs the mean and the single runs are shown.
- A run whose tapped volume V_f is larger than its bulk volume V_0 is reported by its run number and left out of the results. Values are never corrected silently.
- Invalid input (text instead of a number, an empty cell, a broken CSV file) gives a readable message next to the form. It never stops the tool.

## Your own pictures and videos

Put SVG, PNG, JPG, GIF, WEBP, MP4, WEBM or PDF files into `media/`. A file is shown in the matching tab when its name starts with `sieve`, `carr`, `angle` or `flow` (for example `sieve_photo_lab.jpg`).

## Running the tests

```bash
pip install -r requirements-dev.txt
pytest
```

The tests check every formula against hand-calculated values, the rules above, bad input, and the web server. The files in `tests/snapshots/` hold the full results for the sample data, so a test fails as soon as any calculated number changes. After an intended change, update them with `pytest --update-snapshots` and check the difference with `git diff`. The tests were run with Python 3.9, 3.12 and 3.13; numbers are compared to 10 significant digits, because the last digits can differ between Python versions.

After changing a file in `web/`, also run `node --check` on it.

Rules for contributors are in `AGENTS.md`. The current state of the work is in `HANDOFF.md`. A summary of the work of 18 and 19 December 2026 is in `SUMMARY_2026-12-19.md`.
