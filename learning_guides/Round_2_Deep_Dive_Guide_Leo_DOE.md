# Round 2 → 3 · Section-by-Section Deep Dive — Group 5 Tool (`Leo-DOE`)

> **How to read this progressive guide:**
> - **Round 2 (Main Text):** Pharmacy science, pharmacopeial formulas, worked `Leo-DOE` datasets, and visual intuition — everything you need to present confidently.
> - **Round 3 (Expandable "Under the Hood" Drawers):** Click any **`Round 3 · Under the Hood`** toggle whenever you want exact file names, code architecture, edge cases, and technical depth.
>
> *(Haven't read the gentle intro yet? Start with **[Round 1 · Zero-Coding Starter Guide](./Round_1_Starter_Guide_Leo_DOE.md)**. Want Warm Paper / Light / Black modes + **3 live interactive labs**? Download [`Round_2_Deep_Dive_Guide_Leo_DOE.html`](./Round_2_Deep_Dive_Guide_Leo_DOE.html) and double-click it offline!)*

---

## Contents

1. [Startup, Offline Architecture & Light/Dark Theme](#1-startup-offline-architecture--lightdark-theme)
2. [Tab 1 — Single Sieve Analysis (Ph. Eur. 2.9.38 & ISO 9276-1)](#2-tab-1--single-sieve-analysis-ph-eur-2938--iso-9276-1)
3. [Tab 2 — Sieve Batch Comparison & Δ-Analysis](#3-tab-2--sieve-batch-comparison--δ-analysis)
4. [Tab 3 — Flowability, Density & Rule 8 Safety Rails](#4-tab-3--flowability-density--rule-8-safety-rails)
5. [Tab 4 (NEW in `Leo-DOE`) — 4-Step Design of Experiments (DoE) Wizard](#5-tab-4-new-in-leo-doe--4-step-design-of-experiments-doe-wizard)
6. [Interactive Graph Studio & Report Exports](#6-interactive-graph-studio--report-exports)
7. [Zero-Crash Protocol & German Excel CSV Handling](#7-zero-crash-protocol--german-excel-csv-handling)
8. [Automated Testing, Snapshots & Blind QA](#8-automated-testing-snapshots--blind-qa)
9. [14 Professor Q&A Defense Flashcards](#9-14-professor-qa-defense-flashcards)

---

## 1. Startup, Offline Architecture & Light/Dark Theme

### Round 2 · How the App Launches & Stays 100% Offline

When a student or grader double-clicks `Group_5_tool.py` (or the compiled Windows `.exe` / macOS `.app`):

1. **Dynamic Asset Discovery:** The app locates its own folder (`web/`, `vendor/`, `media/`, `sample_data/`) relative to the running script or bundle — never relying on hardcoded paths like `C:\Users\...`.
2. **Private Local Server:** Python opens a free port strictly on `127.0.0.1` (`localhost`), preloads the UI files into memory, and opens the default browser automatically.
3. **Header & Visual Polish (`Leo-DOE`):** Displays the custom sieve brand icon (`web/logo.svg`, `web/favicon.svg`), an animated sieve-and-granules loading overlay during calculations, a synced **Light / Dark theme toggle** (affecting both the page and Plotly charts), and a clean **Quit Server** button.
4. **Strict Offline Guarantee:** Zero external CDNs, zero Google Fonts, zero telemetry — `vendor/plotly.min.js` is shipped locally inside the submission folder.

<details>
<summary><strong>Round 3 · Under the Hood (Startup, Packaging & API Routes)</strong></summary>

- **Entry point:** `Group_5_tool.py` (84 lines) wraps `sys.stdout`/`sys.stderr` with `_SilentStream` when running in windowless PyInstaller GUI builds so `print()` calls never crash on Windows when no console is attached.
- **Path resolution:** `powder_tool/paths.py` checks `getattr(sys, "_MEIPASS", None)` first (PyInstaller bundle), then `Path(sys.executable).resolve().parent`, falling back to `Path(__file__).resolve().parent.parent`.
- **Server (`powder_tool/server.py`, 450 lines):** Uses Python's standard `ThreadingHTTPServer` bound to `127.0.0.1:0` (OS picks a free port). Supports `--url-file` so CI smoke tests (`.github/workflows/build-executables.yml`) can launch the compiled Windows `.exe` / macOS `.app` inside an empty directory, read the bound URL, verify `/api/capabilities` and offline assets, and cleanly invoke `/api/quit`.
- **Theme persistence:** `#btn-theme-toggle` saves `"light"` or `"dark"` in `localStorage["g5.theme"]`, synced live with `web/graphs/style.js` so Plotly axes, paper background, and gridlines re-theme immediately.
- **Complete `Leo-DOE` API surface (17 routes):** `/api/capabilities`, `/api/sieve`, `/api/read_sieve_csv`, `/api/sieve_report`, `/api/compare`, `/api/flowability`, `/api/flowability_import`, `/api/doe_design`, `/api/doe_analyze`, `/api/graph_query`, `/api/graph_reference`, `/api/sample`, `/api/template`, `/api/media`, `/api/export_pdf`, `/api/zip_bundle`, `/api/quit`.
</details>

---

## 2. Tab 1 — Single Sieve Analysis (Ph. Eur. 2.9.38 & ISO 9276-1)

### Round 2 · The Pharmacy Science & Worked `sieve_PD01.csv` Numbers

In analytical sieving (**Ph. Eur. 2.9.38**), a weighed powder sample is shaken through stacked meshes of decreasing aperture size down to a solid collecting **pan (`0 µm`)**. For each sieve $i$:

- **Retained mass:** $m_i = m_{\text{full},i} - m_{\text{empty},i}$ *(Source: Ph. Eur. 2.9.38)*
- **Mass fraction:** $\Delta Q_3(i) = \frac{m_i}{m_{\text{total}}} \times 100\%$ *(Source: ISO 9276-1)*
- **Cumulative undersize:** $Q_3(x_i) = \sum_{j \text{ finer than } i} \Delta Q_3(j)$ — percentage of powder **passing through** mesh $x_i$ *(Source: ISO 9276-1)*
- **Characteristic quantiles:** `D10` (fines), `D50` (median size), `D90` (coarse tail) interpolated between the two bracketing sieves:
  - **Linear interpolation:** straight line in particle size $x$
  - **Logarithmic interpolation:** straight line in $\log_{10}(x)$ — with **automatic linear fallback** whenever a quantile falls inside the pan bracket $[0, x_{\text{finest}}]$ because $\log_{10}(0)$ is mathematically undefined!
- **Width metrics:** $\text{Span} = D_{90} - D_{10}$ and $\text{Relative Span} = \frac{D_{90} - D_{10}}{D_{50}}$ *(Source: ISO 9276-1 / pharmaceutical characterization convention)*.
- **Mass-Loss Check (Ph. Eur. 2.9.38):** If you enter initial sample mass under **Report Options** (placed right above Calculate in `Leo-DOE`), loss $> 5\%$ triggers a pharmacopeial warning; retained mass $>$ initial mass triggers a weight-recheck warning.
- **New in `Leo-DOE`:**
  - **3-item Load Example dropdown:** `sieve_pd01` (`sieve_PD01.csv`), `sieve_reference` (`sieve_reference.csv`), `sieve_example` (`dummy_batch_A.csv`).
  - **Reusable Batches Bar (`#sieve-batches`):** Save analyzed batches at the top of Tab 1 and send them straight to Tab 2 with one click.

#### Snapshot-Verified Worked Example (`sample_data/sieve_PD01.csv`, Total = `58.10 g`)

| Metric | Linear Interpolation | Logarithmic Interpolation | Why They Differ Slightly |
|---|---:|---:|---|
| **Total Mass** | `58.10 g` | `58.10 g` | Sum of 8 sieves (`1600` to `125 µm`) + pan (`5.8 g`) |
| **D10** | `125.4 µm` | `125.3 µm` | Pan holds `9.98%` — just barely below `10%`, so D10 sits right above `125 µm`! |
| **D50** | `744.0 µm` | `739.5 µm` | Log interpolation curves gently lower inside `[630, 800 µm]` |
| **D90** | `1370.6 µm` | `1365.8 µm` | Bracketed inside `[1000, 1400 µm]` |
| **Span (`D90 − D10`)** | `1245.1 µm` | `1240.5 µm` | Absolute spread between 10% and 90% cumulative undersize |
| **Relative Span** | `1.674` | `1.678` | Dimensionless width relative to median `D50` |

> [!TIP]
> **Great live demo trick:** In `sieve_PD01.csv`, the pan mass is `5.8 g` (`9.98%` of `58.10 g`). Increasing the pan mass by just `+0.1 g` pushes cumulative undersize at `125 µm` past `10%`, placing `D10` inside `[0, 125 µm]` and triggering the **automatic log → linear fallback banner** right before the audience's eyes!

<details>
<summary><strong>Round 3 · Under the Hood (<code>powder_tool/sieve.py</code> & Batches Bridge)</strong></summary>

- **Top-end closure (`x_max`):** Any mass retained on the coarsest sieve (`1600 µm` in PD01) must reach `Q₃ = 100%` at an assumed upper bound `x_max_um` (default `2000 µm`, editable under Report Options, validated strictly $> x_{\text{coarsest}}$). If `D90` exceeds the coarsest sieve, the UI explicitly warns that `D90` depends on the assumed `x_max`.
- **Density distribution ($q_3$):** Computed as $q_{3,i} = \frac{\Delta Q_{3,i}}{\Delta x_i}$ (linear width) or $q_{3,\log,i} = \frac{\Delta Q_{3,i}}{\Delta \log_{10}(x_i)}$ on logarithmic plots so histogram areas remain visually proportional *(Source: ISO 9276-1)*.
- **Impossible table rejection (`test_rules.py`):** Rejects fewer than 2 rows, duplicate mesh sizes, missing pan (`0 µm`), `full_g < empty_g` (negative retained mass), or zero total powder — with exact row-level error messages.
- **Tab 1 → Tab 2 transfer (`web/app.js`):** `sieveBatchToCsvFile()` serializes any saved batch in `#sieve-batches` directly into the Tab 2 comparison queue without touching disk.
</details>

---

## 3. Tab 2 — Sieve Batch Comparison & Δ-Analysis

### Round 2 · Comparing Powder Mixes vs. Granules

Tab 2 lets you load 2 or more sieve batches (from CSV upload, the **Batches bar**, or the 3-item example dropdown) and inspect them in two modes:

1. **Multi-Batch Overlay:** Overlays every batch's `Q₃` cumulative curves and `q₃` density histograms on identical axes, alongside a unified `D10 / D50 / D90 / Span / Relative Span` table.
2. **Reference Batch Comparison:** Designates one batch as the baseline (e.g., *Powder Mix before granulation*) and computes exact shifts for every comparison batch:
   - $\Delta D_{50} = D_{50,\text{batch}} - D_{50,\text{ref}}$
   - $\Delta Q_3(x) = Q_{3,\text{batch}}(x) - Q_{3,\text{ref}}(x)$

> [!IMPORTANT]
> **Watch the sign flip (a classic professor question!):**
> When granulation makes particles **coarser**:
> - **$\Delta D_{50}$ is POSITIVE** (larger median diameter in µm).
> - **$\Delta Q_3(x)$ is NEGATIVE** (because $Q_3$ is the *percentage passing through* sieve $x$ — coarser granules pass less mass through the same mesh!).

<details>
<summary><strong>Round 3 · Under the Hood (<code>/api/compare</code> & Common Mesh Alignment)</strong></summary>

- When two batches use slightly different sieve stacks, `powder_tool/sieve.py` aligns ΔQ₃ comparisons cleanly across their shared mesh grid and validates each uploaded CSV independently so one bad file reports its exact filename without crashing the whole comparison view.
- Snapshot tests `tests/snapshots/compare_three_batches.json` and `tests/snapshots/compare_two_batches_log.json` lock both linear and log multi-batch results.
</details>

---

## 4. Tab 3 — Flowability, Density & Rule 8 Safety Rails

### Round 2 · Pharmacopeial Equations, Real PD01 Results & Non-Negotiable Rules

Tab 3 evaluates powder flow across **4 standardized Ph. Eur. measurements**:

| Metric | Formula | Source | Flowability Classes? |
|---|---|---|---|
| **Bulk Density ($\rho_{\text{bulk}}$)** | $m / V_0$ (g/mL) | Ph. Eur. 2.9.34 | Reported as mean (± SD if $n \ge 3$) |
| **Tapped Density ($\rho_{\text{tapped}}$)** | $m / V_f$ (g/mL) | Ph. Eur. 2.9.34 | Reported as mean (± SD if $n \ge 3$) |
| **Carr Compressibility Index (CI)** | $\frac{V_0 - V_f}{V_0} \times 100\%$ | Ph. Eur. 2.9.36, Table 2.9.36.-2 | **7 Ph. Eur. classes** (`≤10` Excellent → `>37` Very, very poor) |
| **Hausner Ratio (HR)** | $V_0 / V_f$ | Ph. Eur. 2.9.36, Table 2.9.36.-2 | **7 Ph. Eur. classes** (`≤1.11` Excellent → `>1.60` Very, very poor) |
| **Angle of Repose ($\alpha$)** | $\arctan\!\left(\frac{2h}{d}\right)$ (fixed base $d$) | Ph. Eur. 2.9.36, Table 2.9.36.-1 | **7 Ph. Eur. classes** (`≤30°` Excellent → `>66°` Very, very poor) |
| **Flow Through an Orifice ($t_{100}$)** | $\frac{t}{m} \times 100$ (s / 100 g) | Ph. Eur. 2.9.16 & 2.9.36 | **No universal classes** (Ph. Eur. 2.9.36 explicitly defines none because efflux depends on nozzle geometry!) |

#### The 3 Orifice Lab Modes (All Normalizing to One Shared Formula)
- **Mode 1 — Mass constant:** Fix sample mass (e.g., `100 g`), measure efflux time to `0.1 s` *(Ph. Eur. 2.9.36)*.
- **Mode 2 — Time constant:** Fix flow duration (e.g., `10 s`), weigh collected powder to `0.1 g` *(Ph. Eur. 2.9.36)*.
- **Mode 3 — Free measurement:** Record both actual mass and actual time freely.

#### Two Ironclad Scientific Rules (`AGENTS.md` Rule 8)

> [!CAUTION]
> **1. No SD for $n \le 2$ valid runs:**
> With only 1 or 2 valid runs, sample standard deviation ($s = \sqrt{\frac{\sum (x_i - \bar{x})^2}{n - 1}}$) has at most 1 degree of freedom and misrepresents true spread.
> - **$n = 1$:** Show the single run value (one dot on the scale — no mean diamond, no `± SD`).
> - **$n = 2$:** Show the mean + individual runs (`no SD` — no `± SD` text, no error bar, and `None` in CSV exports).
> - **$n \ge 3$:** Show mean `± SD` and error bar. **Only valid runs count**, not raw table rows!
>
> **2. $V_f \le V_0$ Physical Plausibility (Ph. Eur. 2.9.34):**
> Tapping can only consolidate powder, never expand it. Any run with $V_f > V_0$ is **rejected with an explicit run-numbered error** (`"Run 2: V_f (100 mL) is larger than V_0 (80 mL)..."`) and excluded from Bulk/Tapped density, Carr Index, and Hausner Ratio — **never silently swapped, clamped, or dropped**. Valid Angle of Repose or Orifice measurements on the same row are preserved!

#### Snapshot-Verified Real PD01 Lab Dataset (`sample_data/flowability_complete_dataset.csv`)

| Real PD01 Batch | Valid Runs ($n$) | Carr Index | Hausner Ratio | Rule 8 Behavior Shown Live |
|---|---:|---:|---:|---|
| **PD01-CON-S1 Granules (L/S = 0.1)** | `n = 3` | `36.1 ± 1.7%` (*Very poor*) | `1.57 ± 0.04` | Full `± SD` & error bar shown (`n ≥ 3`) |
| **PD01-CON-S2 Granules (L/S = 0.3)** | `n = 2` | `13.3%` (*Good*) | `1.16` | **No SD** shown (`n = 2`, mean + 2 run dots only) |
| **PD01-CAF-F2 Granules (PVP K90)** | `n = 1` | `19.5%` (*Fair*) | `1.24` | **Single run** (`n = 1`, single dot, no mean diamond) |

<details>
<summary><strong>Round 3 · Under the Hood (Floating-Point <code>10.0%</code> Boundary Bug & Visual Scale)</strong></summary>

- **The `51.0 / 45.9` floating-point trap:** In IEEE-754 binary floating point, `((51.0 - 45.9) / 51.0) * 100` evaluates to **`10.000000000000004`**, which naive code (`ci <= 10`) would wrongly classify as **Good (`11–15%`)** instead of **Excellent (`≤ 10%`)**!
- **Our fix (`powder_tool/numeric.py`):** `LIMIT_COMPARE_DECIMALS = 9` rounds values to 9 decimal places **solely during pharmacopeial threshold comparisons**, keeping exact unrounded math for averages/SD while guaranteeing `10.0%` classifies cleanly as *Excellent*.
- **Ranking Scale UI (`Leo-DOE` commit `871918d`):** Plots all 7 Ph. Eur. classes as equal-width piecewise-linear bands (`[0, 10, 15, 20, 25, 31, 37, 50]` for Carr Index) with a softer yellow *Passable* band without inset border, plus 3-item Load Example dropdown (`flowability_batch`, `flowability_reference`, `flowability_example`).
</details>

---

## 5. Tab 4 (NEW in `Leo-DOE`) — 4-Step Design of Experiments (DoE) Wizard

### Round 2 · Why DoE & How the 4-Step Wizard Works

In pharmaceutical formulation, changing **one factor at a time (OFAT)** wastes lab material and **misses factor interactions** (for example, higher granulation liquid might improve flow at low mixing speed, yet cause overwetting and big lumps at high mixing speed).

`Leo-DOE` adds a **locked 4-step wizard** (`Step 1 → Step 2 → Step 3 → Step 4`) so students follow sound experimental design without getting overwhelmed:

```mermaid
flowchart LR
    S1["Step 1 · Factors<br/>2–5 factors + responses<br/>(or Montgomery examples)"] --> S2["Step 2 · Plan<br/>2^k or 3^k + reps (1–3)<br/>+ center points (0–5)"]
    S2 --> S3["Step 3 · Results Data<br/>Table / CSV / Paste OR<br/>Direct Sieve CSVs"]
    S3 --> S4["Step 4 · Interpretation<br/>Plain-English verdict, ANOVA,<br/>Optimizer & ICH Q8 Overlay"]
```

1. **Step 1 — Define Factors & Responses:**
   - Add 2–5 **numeric** (e.g., *Liquid-to-Solid ratio `0.1–0.3`*) or **categorical** (e.g., *Binder `PVP K30` vs. `PVP K90`*) factors and one or more responses (*Yield*, *D50*, *Carr Index*).
   - Includes **3 built-in Montgomery Ch. 6 textbook examples** (`ex22`, `ex23`, `ex22c`) for instant classroom demos.
2. **Step 2 — Generate Experimental Plan:**
   - Choose **`2^k`** (2-level factorial: fast screening of main effects + interactions) or **`3^k`** (3-level factorial: directly models curved quadratic surfaces).
   - Add **Replicates (`1–3`)** and **Center Points (`0–5`, recommended `3`)**:
     - **Why 3 center points are pure gold:** Running identical batches at the midpoint of every numeric factor simultaneously measures **true pure experimental error** AND tests whether the response **curves** between low and high settings (the **`CtPt` curvature test**)!
   - Download the randomized run sheet CSV for the lab bench.
3. **Step 3 — Enter Results Data (3 Flexible Paths):**
   - **Path A:** Type directly into the run table, paste from Excel, or upload a finished results CSV.
   - **Path B:** Upload a **combined multi-run sieve CSV** — `powder_tool/doe/data_input.py` computes `D10, D50, D90, Span` for every run automatically!
   - **Path C:** Upload **separate `factor_` sieve CSV files** (one file per experimental run).
4. **Step 4 — Statistical Analysis, Plain-English Verdict & ICH Q8 Design Space:**
   - **Plain-English Interpretation (`doe_interpretation()`):** Summarizes in everyday lab sentences which factors actually matter, whether curvature is significant, and whether model residuals look normal.
   - **Effects & Type III Adjusted ANOVA Table:** Shows coded effect size, Sum of Squares, $F$-value, and exact $p$-value (plus $R^2$, Adjusted $R^2$, Predicted $R^2$, Lack-of-Fit, and Shapiro-Wilk normality check).
   - **Unreplicated Safety Net (Lenth's Method):** When a `2^k` plan has 1 replicate and 0 center points (zero error degrees of freedom, so ordinary $F$-tests cannot run), the engine automatically computes **Lenth's PSE, Margin of Error (ME), and Simultaneous Margin of Error (SME)** to flag active effects!
   - **Transform Advisor:** Recommends **Box-Cox** (`ln`, `sqrt`, `inverse`) transformations when variance fans out or residuals are skewed.
   - **Visual Plots:** Pareto of Effects, Half-Normal / Normal Effects, Main Effects, Interaction Plot, 2D Contour, 3D Response Surface, 4-in-1 Residual Diagnostics, and **ICH Q8 Multi-Response Overlay Plot**.
   - **ICH Q8 Overlay Plot (Quality by Design):** Define acceptance specs for multiple quality attributes at once (e.g., *D50 between 400–800 µm* **AND** *Carr Index ≤ 15%*). The tool shades the **green Design Space** where **every spec passes simultaneously** (optionally tightened by prediction-interval safety margins!).
   - **Project Save / Restore:** Save or reopen any DoE workspace as a `.json` file, backed by automatic browser `localStorage` auto-save.

#### Verified Worked Example: Built-In Montgomery Ch. 6 (`ex22`, 2² Chemical Yield, 3 Replicates)

| Factor A (Concentration) | Factor B (Catalyst) | 3 Replicate Yields | Corner Mean |
|---|---|---|---:|
| Low (`15%`, `-1`) | Low (`1 lb`, `-1`) | `28, 25, 27` | **`26.67`** |
| High (`25%`, `+1`) | Low (`1 lb`, `-1`) | `36, 32, 32` | **`33.33`** |
| Low (`15%`, `-1`) | High (`2 lb`, `+1`) | `18, 19, 23` | **`20.00`** |
| High (`25%`, `+1`) | High (`2 lb`, `+1`) | `31, 30, 29` | **`30.00`** |

- **Main Effect A (Concentration):** $\frac{33.33 + 30.00}{2} - \frac{26.67 + 20.00}{2} = \mathbf{+8.33}$ ($F = 53.15$, $p = 0.0001$ → **Highly significant!**)
- **Main Effect B (Catalyst):** $\frac{20.00 + 30.00}{2} - \frac{26.67 + 33.33}{2} = \mathbf{-5.00}$ ($F = 19.13$, $p = 0.0024$ → **Significant!**)
- **Interaction AB:** $\frac{(30.00 - 20.00) - (33.33 - 26.67)}{2} = \mathbf{+1.67}$ ($F = 2.13$, $p = 0.1826$ → **Not significant**; lines are nearly parallel!)
- **Coded Regression Model:** $\hat{y} = 27.50 + 4.17\,A - 2.50\,B + 0.83\,AB$ *(remember: coded regression coefficient $\beta = \text{Effect} / 2$ because coded levels run from `-1` to `+1`, a span of 2 units!)*.

<details>
<summary><strong>Round 3 · Under the Hood (Zero-<code>scipy</code> Math Engine & FDA 2012 QbD Verification)</strong></summary>

- **Why zero `scipy`?** `AGENTS.md` Rule 6 limits runtime dependencies strictly to `numpy`, `pandas`, and `matplotlib` so the standalone `.exe`/`.app` stays lightweight and offline-safe.
- **Pure-NumPy exact distributions (`powder_tool/doe/core.py`, 898 lines):**
  - Implements the **regularized incomplete beta function** (`betainc` via Lentz's continued fraction) to calculate exact two-tailed $t$-test and right-tailed $F$-test $p$-values (and exact $t$/$F$ critical values via bisection).
  - Implements **Royston's Algorithm AS R94** for exact **Shapiro-Wilk** normality $W$ and $p$-values.
  - Fits models using **Type III adjusted sums of squares** (so unbalanced/missing-run designs and categorical factors remain statistically valid) with automatic **model hierarchy protection** (keeping parent main effects when an interaction is kept).
- **Double-verified accuracy:**
  - `tests/test_doe.py` (77 lines) tests the DoE engine directly against **FDA (2012) *Quality by Design for ANDAs: An Example for Immediate-Release Dosage Forms*** (Tables 22 & 24, Figure 18).
  - `validate_doe.py` (284 lines) independently cross-checks ANOVA, $p$-values, Shapiro-Wilk, Box-Cox, curvature, and predictions against `scipy.stats` and `statsmodels`!
- **Rule 6 plotting compliance (`powder_tool/doe/plots.py`, 402 lines):** Uses `matplotlib.figure.Figure` and `FigureCanvasAgg` directly — **never** imports `matplotlib.pyplot`, preserving the rule that only `powder_tool/plots.py` imports `pyplot`.
</details>

---

## 6. Interactive Graph Studio & Report Exports

### Round 2 · Exploring & Publishing Your Lab Results

- **Live Offline Graph Studio (`web/graphs/`):** Hover any curve for exact particle size / cumulative mass values, zoom into fine tails, toggle reference overlays, edit axis labels and titles directly in the inspector drawer, and export high-DPI PNG or crisp vector SVG images — all 100% offline via `vendor/plotly.min.js`.
- **One-Click Exports:**
  - **PDF Report (`/api/export_pdf`):** Print-ready summary tables + embedded static figures.
  - **CSV Summary:** Machine-readable numbers (strictly omitting SD columns/values when $n \le 2$ per Rule 8).
  - **ZIP Bundle (`/api/zip_bundle`):** Packages raw CSVs, summary tables, and figures into a single archive for lab notebooks.
  - **DoE JSON Project (Tab 4):** Exports/re-imports your complete DoE factors, run matrix, results, and settings.

<details>
<summary><strong>Round 3 · Under the Hood (<code>web/graphs/*</code> & Headless Matplotlib)</strong></summary>

- `web/graphs/` splits interactive charting cleanly into 9 focused modules (`api.js`, `core.js`, `drawer.js`, `export.js`, `figures.js`, `graph.js`, `graph-inspector.js`, `graph-interaction.js`, `style.js`).
- `powder_tool/plots.py` calls `matplotlib.use("Agg")` before importing `pyplot` so headless rendering works identically on macOS, Windows, and Linux CI servers without requiring a display server.
</details>

---

## 7. Zero-Crash Protocol & German Excel CSV Handling

### Round 2 · Why Bad Lab Data Can't Crash Your Presentation

Students routinely export CSVs from German Excel (which uses **semicolons `;`** between columns, **commas `,`** as decimal separators like `12,5`, and a hidden UTF-8 **BOM** prefix) — or accidentally leave a cell blank or type `"n/a"`.

Our **Zero-Crash Protocol (`AGENTS.md` Rule 3)** guarantees:
- **German Excel works automatically:** UTF-8 BOMs are stripped, `;` vs `,` delimiters are auto-detected from headers, and decimal commas like `12,5` are parsed cleanly *(ISO 80000-1)*.
- **Invalid cells produce clear human messages, never stack traces:** Missing columns, duplicate headers, non-numeric text, `NaN`/`Inf`, negative retained masses, or impossible `V_f > V_0` runs each return a polite, specific message pointing to the exact row or run number.

<details>
<summary><strong>Round 3 · Under the Hood (<code>powder_tool/numeric.py</code> & HTTP Guards)</strong></summary>

- `parse_finite_float()` rejects `None`, `bool` (`True`/`False`, which Python normally treats as `1`/`0`!), `bytes`, `NaN`, `±Inf`, multi-comma strings (`"1,2,3"`), and Python numeric underscores (`"1_000"`).
- `powder_tool/server.py` validates `Content-Length`, catches malformed UTF-8 and broken JSON cleanly, and serializes all responses with `json.dumps(..., allow_nan=False)` so JavaScript can never silently receive `NaN` or `Infinity`.
</details>

---

## 8. Automated Testing, Snapshots & Blind QA

### Round 2 · How Group 5 Proves Every Number Is Trustworthy

Before any code is merged into `main`, our team runs three layers of quality verification:

1. **13 Automated `pytest` Suites (`tests/`):** Cover Sieving (`test_sieve.py`), Comparison (`test_compare.py`), Flowability (`test_flowability.py`), all 3 Orifice Modes (`test_orifice_modes.py`), DoE & FDA QbD benchmarks (`test_doe.py`), CSV & edge cases (`test_csv.py`, `test_edge_cases.py`), Media fallback (`test_media.py`), HTTP Server (`test_server.py`), Exports (`test_export.py`), Sample datasets (`test_samples.py`), and `AGENTS.md` Rules 3 & 8 (`test_rules.py`).
2. **Regression Snapshots (`tests/snapshots/` — 16 golden JSON files):** Any accidental shift in a single calculated digit immediately fails `test_snapshots.py`.
3. **Standalone Offline Build Smoke Tests (`.github/workflows/build-executables.yml`):** Automatically builds Windows `.exe` and macOS `.app` executables, copies them into an empty folder with no Python installed, boots the server, and checks live API responses offline.

<details>
<summary><strong>Round 3 · Under the Hood (Blind QA & External <code>scipy</code> Validation)</strong></summary>

- **Blind QA Protocol (`AGENTS.md` Rule 5):** Before merging to `main`, the logic is additionally tested on a comment- and docstring-stripped copy with adversarial inputs to verify the code itself (not just documentation) handles every edge case safely.
- **Independent DoE Cross-Check (`validate_doe.py`, 284 lines):** Runs `powder_tool/doe/core.py` side-by-side against `scipy.stats` and `statsmodels` across 2², 2³, 3², replicated, center-point, and categorical designs to prove our zero-`scipy` math matches industry-standard libraries.
</details>

---

## 9. 14 Professor Q&A Defense Flashcards

Click any question below to rehearse a calm, crisp answer before going on stage:

### Sieving & Comparison (Tabs 1 & 2)

<details>
<summary><strong>Q1. Why does logarithmic sieve interpolation sometimes switch back to linear for D10?</strong></summary>

Log interpolation computes $\log_{10}(x)$. If more than 10% of fine powder reaches the collecting pan (`0 µm`), $\log_{10}(0)$ is mathematically undefined — so `powder_tool/sieve.py` automatically falls back to linear interpolation for that pan bracket and shows a clear info banner.
</details>

<details>
<summary><strong>Q2. What does the Ph. Eur. 2.9.38 mass-loss check verify?</strong></summary>

When you enter the initial sample mass under **Report Options**, the tool compares total recovered powder across all sieves + pan against the initial mass. If more than 5% was lost, it flags a Ph. Eur. 2.9.38 mass-loss warning; if recovered exceeds initial, it warns you to recheck your weights.
</details>

<details>
<summary><strong>Q3. In Reference Batch comparison, why is a coarser batch positive for ΔD50 but negative for ΔQ3?</strong></summary>

`D50` is a particle diameter (bigger number = coarser). `Q3(x)` is the cumulative percentage of powder **finer** than mesh `x` — so a coarser granule batch has *less* mass passing through the mesh, making `ΔQ3` negative.
</details>

### Flowability & Rule 8 (Tab 3)

<details>
<summary><strong>Q4. Why do you hide Standard Deviation whenever a batch has only 1 or 2 valid runs?</strong></summary>

With $n \le 2$ valid runs, sample SD ($n - 1$ denominator) has at most 1 degree of freedom and produces a misleading spread estimate. Following `AGENTS.md` Rule 8, we show only a single dot for $n = 1$ (no mean diamond), mean + individual dots + `"no SD"` for $n = 2$, and `± SD` strictly from $n \ge 3$ across both the UI and CSV exports.
</details>

<details>
<summary><strong>Q5. What happens if someone enters a tapped volume V_f larger than bulk volume V_0?</strong></summary>

Under **Ph. Eur. 2.9.34**, tapping can only consolidate powder ($V_f \le V_0$). Rather than silently swapping or clamping lab measurements, our tool rejects that exact run by number, excludes it from density/Carr/Hausner calculations, and preserves valid angle or orifice readings on the same row.
</details>

<details>
<summary><strong>Q6. Why does the Orifice test have 3 input modes and NO flowability classes?</strong></summary>

**Ph. Eur. 2.9.36** describes measuring a fixed mass (`100 g`, read to `0.1 s`), a fixed time (`10 s`, read to `0.1 g`), or both freely — and explicitly defines **no** universal flowability classes because efflux rate depends on nozzle geometry. All 3 modes feed into one unified **Ph. Eur. 2.9.16** formula (`s per 100 g`).
</details>

### Design of Experiments — Tab 4 (`Leo-DOE`)

<details>
<summary><strong>Q7. Why build a 4-step DoE wizard instead of one-factor-at-a-time testing?</strong></summary>

Changing one factor at a time misses **interactions** between formulation and process variables (like water amount × mixing time). Our locked 4-step wizard guides pharmacy students cleanly from factors → plan → data (including direct sieve-CSV import) → plain-English conclusions.
</details>

<details>
<summary><strong>Q8. Why recommend 3 center points in a 2^k DoE plan?</strong></summary>

Center points run at the midpoint of every numeric factor accomplish two things simultaneously: they provide a pure estimate of experimental repeatability (error scatter) **and** test whether the response curves between low and high levels (`CtPt` curvature test).
</details>

<details>
<summary><strong>Q9. How does Tab 4 compute exact ANOVA p-values and normality tests without <code>scipy</code>?</strong></summary>

To keep the offline tool lightweight with only `numpy`, `pandas`, and `matplotlib` (Rule 6), `powder_tool/doe/core.py` implements the regularized incomplete beta function for exact $F$ and $t$ distributions plus Royston's Shapiro-Wilk algorithm — verified against `scipy`, `statsmodels`, Montgomery Ch. 6, and **FDA (2012) QbD** tables.
</details>

<details>
<summary><strong>Q10. What is the Overlay Plot in Step 4 of Tab 4?</strong></summary>

An **ICH Q8 Quality-by-Design** map: it layers multiple response acceptance limits together (e.g., acceptable particle size *and* good flowability) over two factors and shades the **green Design Space** where every requirement is satisfied simultaneously — optionally with prediction-interval safety margins.
</details>

<details>
<summary><strong>Q11. What happens if an unreplicated 2^k plan has zero degrees of freedom for error?</strong></summary>

Standard $F$/$t$ $p$-values cannot be computed with 0 error degrees of freedom. Our DoE engine detects this automatically and applies **Lenth's method** (`PSE`, Margin of Error `ME`, `SME`) to highlight standout effects while recommending model simplification.
</details>

### Offline Architecture & Engineering

<details>
<summary><strong>Q12. Why run a local Python server + browser instead of pure JavaScript or a Tkinter GUI?</strong></summary>

Python provides one authoritative, unit-tested scientific engine (13 `pytest` suites + Blind QA + `scipy`/FDA validation) with zero duplicated math in JS, while the browser gives clean Light/Dark UI, offline Plotly zoom/edit, and zero Windows/macOS Tkinter layout glitches.
</details>

<details>
<summary><strong>Q13. How do you guarantee 100% offline execution on a fresh grading laptop?</strong></summary>

Zero external CDNs, fonts, or APIs exist anywhere. Plotly.js is bundled in `vendor/`, all paths resolve dynamically via `paths.py` (and `sys._MEIPASS` in packaged apps), and GitHub Actions smoke-tests the compiled Windows `.exe` and macOS `.app` inside an empty offline directory.
</details>

<details>
<summary><strong>Q14. How did you handle German Excel CSVs and floating-point boundary bugs?</strong></summary>

`powder_tool/numeric.py` strips UTF-8 BOMs, auto-detects semicolon vs. comma delimiters, converts decimal commas (`ISO 80000-1`), and rounds to 9 decimals solely during pharmacopeial limit comparisons so binary floating-point artifacts like `10.000000000000004%` still classify accurately as **Excellent (`≤ 10%`)**.
</details>
