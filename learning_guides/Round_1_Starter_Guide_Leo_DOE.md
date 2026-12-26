# Round 1 · Zero-Coding Starter Guide — Group 5 Powder Characterization Tool (`Leo-DOE`)

> **Who this guide is for:** You have **zero coding background** and want a calm, clear overview of the entire `Leo-DOE` project before your university presentation — which file does what, how the pieces talk to each other, and what every section on screen is for.
>
> **How to use it:** Go slowly. Skip memorizing code names on your first read — focus on the **story** and the **pharmacy-lab analogies**. Once Round 1 feels natural, move on to **[Round 2 → 3 · Section-by-Section Deep Dive](./Round_2_Deep_Dive_Guide_Leo_DOE.md)**.
>
> *(Want Warm Paper / Light / Black reading modes, tap-to-decode glossary, and interactive cards? Download [`Round_1_Starter_Guide_Leo_DOE.html`](./Round_1_Starter_Guide_Leo_DOE.html) and double-click it offline!)*

---

## Contents

1. [The Big Picture in 60 Seconds](#1-the-big-picture-in-60-seconds)
2. [A 7-Word Tech Decoder (Zero Jargon)](#2-a-7-word-tech-decoder-zero-jargon)
3. [The Complete `Leo-DOE` File Map (With Nicknames)](#3-the-complete-leo-doe-file-map-with-nicknames)
4. [Plain-English Tour of Every Section on Screen](#4-plain-english-tour-of-every-section-on-screen)
5. [Quick Self-Check Before Round 2](#5-quick-self-check-before-round-2)

---

## 1. The Big Picture in 60 Seconds

Think of the Group 5 tool like a **private pharmacy laboratory with two connected rooms** — both running **100% inside your own laptop**, with **no internet required**:

- **The Front Counter (your Web Browser — `web/`):** What you see and click — clean tables, sliders, Light/Dark theme, interactive charts, and buttons. It does **no scientific math** of its own; it simply takes your lab measurements, sends them to the back room, and displays the answers cleanly.
- **The Back-Room Lab Kitchen (Python — `powder_tool/`):** The scientific brain. It validates every number (rejecting impossible lab entries before they corrupt averages), runs the exact **Ph. Eur.**, **ISO 9276-1**, and **DoE statistical formulas**, builds publication-ready plots, and hands the finished results back to the browser in milliseconds.

```mermaid
flowchart LR
    U["1. Double-click<br/>Group_5_tool.py<br/>(or .exe / .app)"] --> S["2. Local Receptionist<br/>powder_tool/server.py<br/>(localhost only, 100% offline)"]
    S --> B["3. Browser Opens<br/>web/index.html<br/>(4 Pharmacy Tabs)"]
    B -- "Sends numbers / CSV<br/>(JSON request)" --> K["4. Science Kitchen<br/>powder_tool/ + doe/<br/>(Validates & computes)"]
    K -- "Returns tables, charts,<br/>plain-English verdict" --> B
```

> [!IMPORTANT]
> **Why did Group 5 build it this way?**
> 1. **100% Offline:** Even though it opens in Chrome/Edge/Safari, **nothing goes to the internet**. The browser is talking only to your own computer (`127.0.0.1` / `localhost`).
> 2. **One Trusted Science Engine:** Every calculation happens in one place (Python), tested by 13 automated test suites — so there is zero risk of Excel formula typos or JavaScript rounding mismatches.
> 3. **Zero Weird Desktop Bugs:** Web browsers look clean and identical on Windows and macOS, with built-in Light/Dark mode and zoomable Plotly charts.

---

## 2. A 7-Word Tech Decoder (Zero Jargon)

You will occasionally hear these 7 words during Q&A. Here is everything you need to know about each one in plain English:

| Word | Everyday Analogy | What It Means in Our Tool |
|---|---|---|
| **Offline** | A pocket calculator on an airplane | Zero internet calls, zero cloud servers, zero external fonts or libraries. Everything lives inside the project folder. |
| **Localhost (`127.0.0.1`)** | An internal intercom between two rooms in your house | A private network address meaning *"this exact computer."* Your browser talks to Python on the same laptop — nothing ever leaves your machine. |
| **Python** | The senior lab scientist doing the math | The programming language powering `powder_tool/`. It uses only 3 standard scientific packages: `numpy`, `pandas`, and `matplotlib`. |
| **CSV** | A plain-text spreadsheet | Comma-Separated Values (also supports German semicolon `;` Excel exports!). Stores lab tables like sieve weights or flowability runs. |
| **JSON** | A neatly labeled shipping box | A lightweight text format used to pass data between the browser and Python — and used in Tab 4 to **Save / Open** an entire DoE project file. |
| **API (`/api/...`)** | The service window between counter and kitchen | Named channels (like `/api/sieve`, `/api/flowability`, `/api/doe_analyze`) where the browser asks Python to run one specific job. |
| **Plotly** | An interactive graph paper pad | A charting library bundled **offline** inside `vendor/plotly.min.js` so students can hover over data points, zoom, edit labels, and export PNG/SVG plots. |

---

## 3. The Complete `Leo-DOE` File Map (With Nicknames)

> [!TIP]
> On stage, you never need to list every file. Knowing the **5 main folders** — and the 2 or 3 headline files inside each — makes you sound completely in command of the whole codebase.

### A. Front Door (How the App Starts)

| File | Nickname | What It Does | What Breaks If Missing | One-Sentence Pitch |
|---|---|---|---|---|
| `Group_5_tool.py` | **The Key in the Ignition** | The single start file (84 lines). Finds a free local port, starts the local server, opens your browser automatically, and suppresses console noise in packaged Windows `.exe` builds. | Nothing starts when you double-click or run the app. | *"One entry point launches the local server and opens the tool in your browser automatically."* |
| `powder_tool/paths.py` | **The GPS Navigator** | Locates `web/`, `vendor/`, `media/`, and `sample_data/` dynamically — whether running from Python source or inside a compiled PyInstaller `.exe` / `.app`. | Crash with "file not found" on another computer or grading laptop. | *"Every asset path is resolved dynamically at runtime — zero hardcoded paths."* |
| `powder_tool/server.py` | **The Local Receptionist** | Runs the private `127.0.0.1` HTTP server, serves the HTML/CSS/JS/media files, preloads runtime assets into RAM, and routes `/api/*` requests safely (with `--url-file` support for automated build smoke tests). | The browser page will not load or respond to clicks. | *"A lightweight local-only server links the browser UI to our Python engine with zero internet."* |

### B. Core Lab Engine (`powder_tool/` — Tabs 1, 2, 3 & Exports)

| File | Nickname | What It Does | What Breaks If Missing | One-Sentence Pitch |
|---|---|---|---|---|
| `powder_tool/api.py` | **The Kitchen Manager** | Receives every `/api/*` request for Sieving, Comparison, Flowability, Sample loading, Templates, and Exports; validates JSON payloads and calls the right specialist module. | All Calculate, Load Example, and Export buttons fail. | *"One clean API layer orchestrates validation, computation, and exports without ever crashing on bad inputs."* |
| `powder_tool/numeric.py` | **The Gatekeeper** | Strict number & CSV parser (`parse_finite_float`). Rejects `NaN`, `Inf`, blanks, booleans; strips German Excel UTF-8 BOMs; detects `;` vs `,` and converts decimal commas; applies 9-decimal boundary rounding (`10.0%` rule). | German Excel CSVs fail or floating-point noise misclassifies borderline powders. | *"Our validation gatekeeper enforces the Zero-Crash Protocol and handles German Excel exports seamlessly."* |
| `powder_tool/sieve.py` | **The Sieve Specialist** | Computes retained mass, `ΔQ₃`, cumulative `Q₃`, linear & log `D10 / D50 / D90` (with automatic pan-bracket linear fallback), Span, Relative Span, and Ph. Eur. 2.9.38 mass-loss checks. | Tabs 1 and 2 cannot calculate particle size distributions. | *"Implements Ph. Eur. 2.9.38 and ISO 9276-1 particle size analysis with automatic log-pan fallback."* |
| `powder_tool/flowability.py` | **The Flowability Specialist** | Computes Bulk/Tapped density, Carr Index, Hausner Ratio, Angle of Repose, and all 3 Orifice modes (Ph. Eur. 2.9.34, 2.9.36, 2.9.16), strictly enforcing **Rule 8** (`n ≤ 2` no SD; reject `V_f > V_0`). | Tab 3 cannot evaluate powder flowability or enforce Rule 8 safety checks. | *"Evaluates all four pharmacopeial flow metrics while strictly rejecting impossible `V_f > V_0` runs and hiding SD for `n ≤ 2`."* |
| `powder_tool/plots.py` | **The Static Chart Artist** | The **only** file allowed to import `matplotlib.pyplot` (after `matplotlib.use("Agg")`). Generates high-resolution PNG/SVG report figures for PDF/ZIP export. | PDF and ZIP exports lose their embedded charts. | *"Generates crisp offline publication figures via headless Matplotlib."* |
| `powder_tool/graph_data.py` | **The Chart Data Packager** | Packages interactive Plotly trace coordinates and reference curve overlays for the browser's live Graph Studio. | Interactive charts and reference curves in Tabs 1–3 stop rendering. | *"Feeds live, inspectable data traces directly to the offline Plotly studio."* |
| `powder_tool/export.py` | **The Report Printer** | Builds print-ready multi-page PDF reports, CSV summaries, and complete ZIP bundles containing data + figures. | Export PDF / CSV / ZIP buttons stop working. | *"Exports reproducible lab reports (PDF, CSV, ZIP) in one click."* |
| `powder_tool/media.py` | **The Diagram Librarian** | Safely loads the `media/` folder's explanatory schematics (`sieve_analysis.svg`, `carr_hausner.svg`, `angle_of_repose.svg`, `orifice_flow.svg`) and photos/videos — with graceful fallback if a folder is empty. | "How it works" educational schematics fail to display. | *"Serves built-in lab apparatus schematics offline with zero-crash fallback."* |

### C. New in `Leo-DOE`: The Design of Experiments Wing (`powder_tool/doe/`)

| File | Nickname | What It Does | What Breaks If Missing | One-Sentence Pitch |
|---|---|---|---|---|
| `powder_tool/doe/core.py` | **The Zero-Scipy Statistician** | Built-in exact statistical engine (898 lines): generates `2^k` and `3^k` plans with center points & replicates, plus exact F/t p-values (regularized incomplete beta), Royston Shapiro-Wilk normality, Type III ANOVA, curvature `CtPt` test, Lenth PSE/ME, and Box-Cox transforms — using **zero `scipy`**. | All DoE plan generation and statistical calculations break. | *"Computes exact ANOVA, curvature, Lenth screening, and normality tests using only `numpy` and `pandas` — no `scipy` bloat."* |
| `powder_tool/doe/analysis.py` | **The DoE Interpreter & Optimizer** | Orchestrates full analysis, writes **plain-English conclusions** (`doe_interpretation()`), runs the single-response optimizer, and calculates the multi-response **ICH Q8 Overlay Design Space**. | Step 4 interpretation, optimization, and Overlay Plot disappear. | *"Turns ANOVA tables into plain-English pharmacy guidance and shades the ICH Q8 Design Space."* |
| `powder_tool/doe/data_input.py` | **The 3-Way Data Bridge** | Accepts DoE results from 3 workflows: (1) direct table/CSV/paste, (2) combined multi-batch sieve CSV, or (3) separate `factor_` sieve CSVs (automatically computing `D10/D50/D90/Span` per run!). | Students cannot feed sieve CSVs or pasted lab tables into Tab 4. | *"Connects raw sieve CSVs directly into DoE runs without manual copy-paste."* |
| `powder_tool/doe/plots.py` | **The DoE Plotter** | Draws Pareto, Normal Effects, Main Effects, Interaction, 2D Contour, 3D Surface, Residual Diagnostics, and Overlay plots using Matplotlib's OO `Figure` class (obeying Rule 6 — never importing `pyplot`). | Step 4 DoE diagnostic and design-space plots disappear. | *"Produces all DoE diagnostic, response-surface, and overlay charts cleanly via OO Matplotlib."* |
| `powder_tool/doe/api.py` & `helpers.py` | **The DoE Receptionist** | Handles `/api/doe_design` and `/api/doe_analyze`, formats safe JSON responses (`allow_nan=False`), and validates factor/response inputs cleanly. | Tab 4 buttons cannot talk to the DoE engine. | *"Provides strict input validation and safe JSON delivery for all DoE steps."* |

### D. Browser Window, Offline Assets & Quality Control

| Folder / File | Nickname | What It Does | One-Sentence Pitch |
|---|---|---|---|
| `web/index.html` | **The Blueprint** | Page layout (987 lines) with the header, Light/Dark toggle, animated sieve loading overlay, and all 4 tab panels. | *"Clean semantic layout housing all four characterization workflows."* |
| `web/app.js` & `web/doe.js` | **The Front-Desk Clerks** | `app.js` (3,258 lines) handles Tabs 1–3, the new Sieve Batches bar, and theme sync; `doe.js` (2,038 lines) runs the locked 4-step DoE wizard, Montgomery Ch. 6 examples, and `.json` Save/Open + auto-save. | *"Interactive front-end controllers that keep the UI snappy while delegating all science to Python."* |
| `web/graphs/*.js` | **The Interactive Graph Studio** | Modular offline Plotly studio (9 files) for zooming, hovering, editing titles/axes, inspecting data points, and exporting publication images. | *"Full interactive chart studio running 100% offline with zero internet."* |
| `web/style.css`, `web/doe.css`, `web/graphs.css`, `web/logo.svg`, `web/favicon.svg` | **The Interior Designer** | Visual styling, Light/Dark color variables, responsive layout, and brand SVG icons. | *"Cohesive Light/Dark interface with custom sieve branding."* |
| `vendor/plotly.min.js` | **The Offline Art Kit** | Bundled copy of Plotly.js so interactive graphs work with Wi-Fi completely turned off. | *"Bundled locally to guarantee strict offline execution."* |
| `media/` & `sample_data/` | **The Teaching Kit & Practice Powders** | 4 SVG schematics (`sieve_analysis`, `carr_hausner`, `angle_of_repose`, `orifice_flow`) plus 11 real/template CSV datasets (`sieve_PD01.csv`, `flowability_complete_dataset.csv`, `dummy_batch_A–C.csv`, templates). | *"Includes built-in teaching schematics and real HHU lab datasets for instant demos."* |
| `tests/` & `validate_doe.py` | **The Quality-Control Inspectors** | 13 `pytest` suites (including snapshot tests, Rule 8/Rule 3 enforcement, and FDA 2012 QbD DoE tests in `tests/test_doe.py`) plus `validate_doe.py` cross-checking DoE math against `scipy`/`statsmodels`. | *"Every scientific formula is verified against pharmacopeial references, snapshots, and `scipy`."* |
| `.github/workflows/build-executables.yml` | **The Packaging Factory** | Automatically builds standalone Windows `.exe` (with splash screen & icon) and macOS `.app` bundles, then smoke-tests them inside an empty offline folder. | *"Builds and smoke-tests standalone offline apps for both Windows and macOS."* |

---

## 4. Plain-English Tour of Every Section on Screen

When you open the tool, you see **one calm top bar** and **4 main tabs** (matching the pharmacy workflow from raw powder → comparative screening → flowability → systematic process optimization):

### Top Header & Loading Overlay (`Leo-DOE` Polish)
- **Custom Sieve Logo + Title** (`web/logo.svg` & `web/favicon.svg`) and an animated sieve-and-granules loading overlay while a calculation runs.
- **Light / Dark Theme Toggle (`#btn-theme-toggle`):** Switches the entire interface AND Plotly chart palette cleanly, saved automatically in your browser.
- **Quit Server Button:** Safely shuts down the local Python server when you're done.

### Tab 1 — Single Sieve Analysis (Ph. Eur. 2.9.38 / ISO 9276-1)
- **Purpose:** Characterize the particle size distribution of **one** powder or granule batch.
- **What you do:**
  1. Type sieve weights manually, upload a CSV, or click the **3-item Load Example dropdown** (`PD01 lab batch`, `Reference batch`, or `Synthetic example`).
  2. Pick **Linear** or **Logarithmic** interpolation and optional **Report Options** (positioned right above Calculate: initial mass for Ph. Eur. 2.9.38 mass-loss check, assumed coarsest particle size `x_max`, batch name).
  3. Click **Calculate** to get `D10`, `D50`, `D90`, `Span`, `Relative Span`, interactive cumulative (`Q₃`) & density (`q₃`) Plotly charts, and one-click PDF/CSV/ZIP export.
- **New in `Leo-DOE` — Reusable Batches Bar:** Save multiple analyzed sieve batches in the top bar and send them **straight into Tab 2** with one click (no re-uploading CSVs!).

### Tab 2 — Sieve Comparison
- **Purpose:** Compare **multiple batches side-by-side** (e.g., before vs. after granulation, or three binder formulations).
- **Two Modes:**
  1. **Multi-Batch Overlay:** Plots every batch's `Q₃` and `q₃` curves together on shared axes plus a side-by-side `D10 / D50 / D90 / Span` summary table.
  2. **Reference Batch Comparison:** Pick one batch as the baseline (e.g., Powder Mix before granulation) to see exact **ΔD10, ΔD50, ΔD90, and ΔQ₃** shifts for every other batch.
- **New in `Leo-DOE`:** Matches Tab 1's Batches strip and 3-item Load Example dropdown.

### Tab 3 — Flowability & Density (Ph. Eur. 2.9.34 / 2.9.36 / 2.9.16)
- **Purpose:** Measure how easily a powder flows into tablet dies or capsule fillers across **up to 4 tests per batch**:
  1. **Bulk & Tapped Density → Carr Index & Hausner Ratio** (Ph. Eur. 2.9.34 & 2.9.36)
  2. **Angle of Repose** (fixed-base funnel cone height → `tan⁻¹(2h/d)`)
  3. **Flow through an Orifice** — supports **3 lab input modes** (*Mass constant*, *Time constant*, or *Free measurement*), all normalized to seconds per 100 g (Ph. Eur. 2.9.16) with **no** artificial flow class (matching Ph. Eur. 2.9.36).
- **Built-In Scientific Safety (Rule 8):**
  - Automatically rejects any run where tapped volume `V_f > V_0` by run number without silently swapping or clamping your data.
  - Never shows a misleading Standard Deviation (`± SD` or error bar) when a batch has **`n ≤ 2`** valid runs; shows `± SD` strictly from **`n ≥ 3`**.
- **Visual Highlights:** Color-coded 7-band Ph. Eur. ranking scale (with softer yellow *Passable* band in `Leo-DOE`), 3-item Load Example dropdown (`PD01 complete 8-batch dataset`, `Group 4 reference`, `Synthetic 3-run example`), and interactive "How it works" SVG schematics.

### Tab 4 — Design of Experiments (DoE) *(Brand-New in `Leo-DOE`!)*
- **Purpose:** Instead of testing one variable at a time (which misses interactions!), systematically design and analyze multi-factor experiments (`2^k` and `3^k`) — and find the safe **ICH Q8 Design Space**.
- **Locked 4-Step Wizard** (steps unlock cleanly in order so beginners can't skip prerequisites):
  1. **Step 1 — Factors:** Define 2–5 numeric or categorical factors (e.g., *Liquid-to-Solid ratio*, *Mixing time*, *Binder type*) and 1+ responses (e.g., *D50*, *Carr Index*, *Yield*), OR load one of **3 built-in Montgomery Ch. 6 textbook examples** (`ex22`, `ex23`, `ex22c`).
  2. **Step 2 — Plan:** Choose `2^k` (2-level screening) or `3^k` (3-level curved), replicates (`1–3`), center points (`0–5` — recommended 3 to test curvature & pure error!), and generate/export the randomized run sheet.
  3. **Step 3 — Results Data:** Enter finished responses directly (table / CSV / Excel paste) **OR** upload sieve CSVs directly (combined table or `factor_` files — the tool extracts `D10/D50/D90/Span` automatically!).
  4. **Step 4 — Interpretation:** View plain-English conclusions, Type III ANOVA table, curvature check (`CtPt`), Lenth screening (for unreplicated runs), Box-Cox transform advisor, diagnostic & 2D/3D surface plots, single-response optimizer, and the **ICH Q8 Multi-Response Overlay Plot** shading the green safe operating zone!
- **Project Save / Restore:** Save your whole DoE study as a portable `.json` file anytime, plus automatic browser `localStorage` recovery if you refresh the page.

---

## 5. Quick Self-Check Before Round 2

Test your confidence — click each question to check your answer:

<details>
<summary><strong>1. A professor asks: "Does your app need campus Wi-Fi to run?" What do you say?</strong></summary>

No — it runs **100% offline**. Even though it opens in a web browser, the browser connects only to `localhost` (`127.0.0.1`) on the same computer, Plotly.js is bundled in `vendor/`, and zero external URLs or fonts are used.
</details>

<details>
<summary><strong>2. Where does the actual pharmacy math happen — in JavaScript or Python?</strong></summary>

**All scientific math happens in Python (`powder_tool/` and `powder_tool/doe/`).** JavaScript (`web/`) only displays tables, controls, and interactive Plotly graphs — keeping one single, unit-tested source of truth.
</details>

<details>
<summary><strong>3. What is the biggest brand-new feature on the <code>Leo-DOE</code> branch?</strong></summary>

**Tab 4 — Design of Experiments (DoE):** a locked 4-step wizard (`Factors → Plan → Results → Interpretation`) with a built-in zero-`scipy` statistical engine (`powder_tool/doe/`), direct sieve-CSV import, plain-English conclusions, and an ICH Q8 multi-response **Overlay Design Space** plot.
</details>

<details>
<summary><strong>4. Why does Tab 3 hide <code>± SD</code> on batches with only 1 or 2 runs?</strong></summary>

Following `AGENTS.md` **Rule 8**, sample standard deviation (`n − 1` denominator) is statistically unreliable with `n ≤ 2` valid runs. The tool shows the single point (`n = 1`) or mean + individual points (`n = 2`), and displays `± SD` strictly from `n ≥ 3` valid runs.
</details>

<details>
<summary><strong>5. How can you send a sieve batch from Tab 1 into Tab 2 without re-uploading the CSV?</strong></summary>

Use the new **Batches bar** at the top of Tab 1 (added in `Leo-DOE`) to store analyzed batches and export/send them straight into Tab 2 for comparison.
</details>

<details>
<summary><strong>6. Which single Python file is allowed to import <code>matplotlib.pyplot</code>?</strong></summary>

Only `powder_tool/plots.py` (calling `matplotlib.use("Agg")` first). Even the new `powder_tool/doe/plots.py` uses Matplotlib's object-oriented `Figure` API so it obeys Rule 6 cleanly.
</details>

---

**Ready to step up?** Continue to **[Round 2 → 3 · Section-by-Section Deep Dive](./Round_2_Deep_Dive_Guide_Leo_DOE.md)** for the pharmacy formulas, real PD01 & Montgomery numbers, expandable code internals, and 14 Professor Q&A defense cards.
