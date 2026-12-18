#!/usr/bin/env python3
"""
===============================================================================
Group 5 — Offline Pharmaceutical Powder Characterization Tool (Group_5_tool.py)
===============================================================================
Completely offline laboratory web application (127.0.0.1) for Statistics &
Design of Experiments (HHU Düsseldorf), supporting portable ZIP distribution
with external experiment media loaded dynamically from the relative media/
subdirectory. Implements:
  1. Analytical Sieve Analysis (Q3 cumulative & q3 density distributions,
     linear / logarithmic D10, D50, D90 quantile interpolation, span, relative
     span, and embedded Matplotlib plots).
  2. Bulk & Tapped Density, Carr's Compressibility Index, and Hausner Ratio.
  3. Angle of Repose (fixed-base cone method with optional pedestal subtraction
     and cm/mm SI unit conversion).
  4. Flow Rate Through an Orifice (fixed-mass 100 g, fixed-time 10 s, custom).
  5. Batch Flowability CSV Analyzer (per-run metrics & grouped Mean +/- SD).
  6. Multi-batch sieve comparison with combined and individual plots.
  7. Interactive, fully customizable graphs (v1.3): Plotly.js is served from the
     local vendor/ folder (never from a CDN). The unrounded numerical plotting
     data is transferred as JSON; zoom/pan, data inspection, Q3 interpolation
     queries, styling, annotations, presets and PNG/SVG/PDF/HTML/CSV/JSON
     export run entirely offline. Matplotlib remains in use for report/ZIP
     PNGs and as an automatic fallback when vendor/plotly.min.js is missing.

Academic & Pharmacopeial Standards:
  - Ph. Eur. 2.9.16: Flowability
  - Ph. Eur. 2.9.34: Bulk Density and Tapped Density of Powders
  - Ph. Eur. 2.9.36: Powder Flow (Tables 2.9.36.-1 & 2.9.36.-2)
  - Ph. Eur. 2.9.38: Particle-Size Distribution Estimation by Analytical Sieving
  - Ph. Eur. 5.3: Statistical Analysis of Results of Biological Assays and Tests
  - USP <429>: Light Diffraction / Particle Size Quantiles & Relative Span
  - ISO 9276-1: Representation of Results of Particle Size Analysis — Part 1
  - ISO 3310-1: Test Sieves — Technical Requirements and Testing
  - ISO 3534-1: Statistics — Vocabulary and Symbols (Mean & Unbiased SD, ddof=1)
  - ISO 80000-1 & IEC 80000-13: Quantities, Units & Information Science Prefixes
  - SI Brochure, 9th ed. (BIPM): Metric Prefixes and Exact Length Conversions
  - IEEE 754-2019: Floating-Point Arithmetic (Finite Real Numbers)
  - IETF RFC 6335 & RFC 4180: Local User Port Range & CSV Parsing
===============================================================================
"""

from __future__ import annotations

# =============================================================================
# DEPENDENCY CHECK & IMPORTS (ZERO-CRASH STARTUP PROTOCOL)
# =============================================================================
# Standard library modules are imported first so check_dependencies() can report
# missing scientific packages cleanly before any third-party import occurs.

import base64
import csv
from datetime import datetime
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer, ThreadingHTTPServer
import importlib
import importlib.util
import io
import json
import math
import multiprocessing
from pathlib import Path
import re
import subprocess
import sys
import textwrap
import threading
from urllib.parse import quote, unquote
import webbrowser
import zipfile

REQUIRED_PACKAGES = ("numpy", "pandas", "matplotlib")  # Source: Group 5 Offline Runtime Specification

# Optional packages: never required for start-up. Missing ones only disable the named feature.
#   cairosvg / svglib  -> vector PDF export of customized interactive graphs (else raster PDF via Pillow)
OPTIONAL_PACKAGES = (
    ("cairosvg", "vector PDF export of interactive graphs (preferred)"),
    ("svglib", "vector PDF export of interactive graphs (alternative, needs reportlab)"),
)

# "plotly" provides the offline copy of plotly.min.js (<package>/package_data/plotly.min.js) for the
# interactive graphs; only that file is read, the plotly Python API is never imported. When it is
# missing, ensure_plotly() installs it automatically once at start-up (needs internet that one time).
PLOTLY_PACKAGE = "plotly"


def _safe_print(message: str) -> None:
    """
    Writes a status line to stdout when a console stream is attached, silently
    ignoring detached streams (e.g., Windows pythonw / GUI subsystem launches)
    and degrading non-ASCII glyphs safely on legacy Windows codepages (cp437/cp850).
    """
    # Source: Zero-Crash Protocol (Rule #3) / PyInstaller Windows Console & Subsystem Guard
    stream = getattr(sys, "stdout", None)
    if stream is None:
        return
    try:
        stream.write(f"{message}\n")
        stream.flush()
    except UnicodeEncodeError:
        try:
            enc = getattr(stream, "encoding", None) or "ascii"
            safe_msg = message.encode(enc, errors="replace").decode(enc, errors="replace")
            stream.write(f"{safe_msg}\n")
            stream.flush()
        except (OSError, ValueError, AttributeError):
            return
    except (OSError, ValueError, AttributeError):
        return


def check_dependencies() -> None:
    """
    Verifies required third-party scientific packages are installed offline.
    Prints an actionable pip installation command and exits cleanly if missing.
    """
    missing = []
    for pkg in REQUIRED_PACKAGES:
        try:
            importlib.import_module(pkg)
        except ImportError:
            missing.append(pkg)

    if missing:
        _safe_print("Error: Missing required Python package(s): " + ", ".join(missing))
        _safe_print("Install them once using:")
        _safe_print("    pip install " + " ".join(REQUIRED_PACKAGES))
        sys.exit(1)


def optional_package_available(name: str) -> bool:
    """
    Returns True when an optional package can be located AND imported. Any import-time
    failure (e.g. cairosvg installed but the native cairo library missing) counts as
    unavailable; it never propagates, so optional features cannot block start-up.
    """
    try:
        if importlib.util.find_spec(name) is None:
            return False
        importlib.import_module(name)
        return True
    except Exception:  # noqa: BLE001 - optional dependency probing must never crash the app
        return False


# Run dependency check BEFORE importing third-party packages (Zero-Crash Protocol)
check_dependencies()

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")  # Offline non-interactive raster backend for PNG rendering
import matplotlib.pyplot as plt


# =============================================================================
# PHYSICAL, VALIDATION, MEDIA, COMPARISON & SERVER CONSTANTS
# =============================================================================

# Source: Group 5 Software Versioning Metadata (embedded in exported PNG/ZIP reports)
TOOL_VERSION = "Group 5 Powder Characterization Tool v1.3"


def _get_executable_base_dir() -> Path:
    """
    Resolves the external directory containing the running script or frozen binary.
    If executed from inside a macOS .app bundle (.../Name.app/Contents/MacOS/binary),
    resolves to the parent folder beside Name.app so optional external media/ folders
    placed next to the application are discovered automatically.
    """
    # Source: Python Standard Library (pathlib, sys) & PyInstaller Runtime Information (sys.frozen)
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        if (
            exe_dir.name == "MacOS"
            and exe_dir.parent.name == "Contents"
            and exe_dir.parent.parent.suffix.lower() == ".app"
        ):
            return exe_dir.parent.parent.parent
        return exe_dir
    return Path(__file__).resolve().parent


def _get_bundled_media_dir() -> Path | None:
    """
    Returns the bundled media/ directory extracted by PyInstaller (sys._MEIPASS / 'media')
    when running as a frozen executable, or None in standard Python script mode.
    """
    # Source: PyInstaller Bootloader Specification (sys._MEIPASS temporary bundle root)
    if not getattr(sys, "frozen", False):
        return None
    meipass = getattr(sys, "_MEIPASS", None)
    if not meipass:
        return None
    return Path(meipass).resolve() / "media"


def _resolve_default_media_dir() -> Path:
    """
    Resolves the default media/ directory dynamically relative to the script or
    PyInstaller executable: prefers an external media/ folder beside the binary
    when present, falling back to bundled sys._MEIPASS/media in frozen mode.
    """
    # Source: Group 5 Dynamic Relative Path & Offline Bundle Specification (Rule #2)
    external_media = _get_executable_base_dir() / "media"
    try:
        if external_media.is_dir():
            return external_media
    except OSError:
        pass

    bundled_media = _get_bundled_media_dir()
    if bundled_media is not None:
        try:
            if bundled_media.is_dir():
                return bundled_media
        except OSError:
            pass

    return external_media


# Source: Python Standard Library (pathlib) & PyInstaller Runtime Specification — dynamic relative paths
# Always resolves media/ relative to the script or executable (never hardcoded absolute paths).
SCRIPT_DIR: Path = _get_executable_base_dir()
MEDIA_DIR: Path = _resolve_default_media_dir()
_INITIAL_MEDIA_DIR: Path = MEDIA_DIR

# Source: IANA Media Types (RFC 6838) — offline MIME mapping for external media/ assets
ALLOWED_MEDIA_TYPES: dict[str, str] = {
    ".svg": "image/svg+xml; charset=utf-8",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".mp4": "video/mp4",
    ".webm": "video/webm",
    ".pdf": "application/pdf",
}

# Source: Group 5 Experiment Module Mapping (Ph. Eur. 2.9.16, 2.9.34, 2.9.36, 2.9.38)
EXPERIMENT_MEDIA_PREFIXES: dict[str, tuple[str, ...]] = {
    "sieve": ("sieve_analysis", "sieve"),
    "carr": ("carr_hausner", "carr", "density", "hausner"),
    "angle": ("angle_of_repose", "angle", "repose"),
    "flow": ("orifice_flow", "flow_rate", "orifice", "flow"),
    "batch": ("batch_flowability", "batch"),
}

# Source: Group 5 Multi-Batch UI Performance Bound (limits concurrent plot generation to <= 10 batches)
MAX_BATCH_FILES = 10

# Source: Ph. Eur. 2.9.38 (Analytical Sieving) — maximum acceptable gravimetric mass loss = 5% (recovery >= 95%)
PH_EUR_MAX_SIEVING_LOSS_PCT = 5.0

# Source: Color-blind-safe categorical palette + distinct marker encoding for multi-batch plots
COMPARE_COLORS = (
    "#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4",
    "#008300", "#6250d6", "#e34948", "#52514e", "#8c8b85",
)
COMPARE_MARKERS = ("o", "s", "^", "D", "v", "P", "X", "h", "<", ">")
COMPARE_INK = "#0b0b0b"
COMPARE_INK_SOFT = "#52514e"
COMPARE_GRID = "#e4e3de"
COMPARE_HIST_STYLES = ("grouped", "panels")

# Source: Ph. Eur. 2.9.38 / ISO 9276-1 / Ph. Eur. 2.9.36 — optional acceptance limit parameter registry
LIMIT_FIELDS = (
    ("d10", "D10", "µm"),
    ("d50", "D50", "µm"),
    ("d90", "D90", "µm"),
    ("relative_span", "Relative span", "-"),
    ("recovery_pct", "Recovery", "%"),
    ("carr", "Carr index", "%"),
    ("hausner", "Hausner ratio", "-"),
    ("aor", "Angle of repose", "deg"),
)

# Source: Ph. Eur. 2.9.34 & 2.9.36 — optional per-CSV flowability columns read from first data row
COMPARE_FLOW_COLUMNS = (
    "powder_mass_g",
    "v0_ml",
    "vf_ml",
    "aor_height_mm",
    "aor_diameter_mm",
    "aor_base_height_mm",
)

# Source: Ph. Eur. 2.9.36, Tables 2.9.36.-1 & 2.9.36.-2 — "Good" flowability upper limits for shaded plot zone
COMPARE_FLOW_SPECS = (
    ("carr", "Carr index", "%", 15.0),
    ("hausner", "Hausner ratio", "", 1.18),
    ("aor", "Angle of repose", "°", 35.0),
)

# Source: IETF RFC 6335 (local unregistered user port on 127.0.0.1 loopback)
PORT = 8765

# Source: IEC 80000-13 (10 MiB = 10 * 1024^2 bytes payload cap)
MAX_REQUEST_BYTES = 10 * 1024 * 1024

# Larger caps only for endpoints that receive client-rendered graph images (PNG/SVG) for
# PDF conversion or for bundling customized graphs into the existing ZIP downloads.
LARGE_REQUEST_LIMITS: dict[str, int] = {
    "/api/export_pdf": 96 * 1024 * 1024,
    "/api/zip_bundle": 256 * 1024 * 1024,
}

# Source: Group 5 offline asset layout — Plotly.js is bundled locally (never loaded from a CDN)
VENDOR_DIR_NAME = "vendor"
PLOTLY_ASSET_NAME = "plotly.min.js"

# Source: Ph. Eur. 2.9.16 (Flowability): fixed test mass = 100 g
ORIFICE_FIXED_MASS_G = 100.0

# Source: Ph. Eur. 2.9.36 (Flow through an orifice): fixed-time method = 10 s
ORIFICE_FIXED_TIME_S = 10.0

# Source: SI Brochure, 9th ed. (BIPM), Table 7 (centi = 10^-2, milli = 10^-3): 1 cm = 10 mm
MM_PER_CM = 10.0

# Source: Ph. Eur. 2.9.38 / ISO 9276-1: Default assumed upper particle-size boundary
# above the coarsest sieve (1600 µm) in the HHU Düsseldorf PD01 sieve stack
DEFAULT_X_MAX_UM = 2000.0

# Source: IEEE 754-2019 / ISO 9276-1 — finite upper particle-size bound (1e12 µm = 10^6 m)
# well above physical granular materials and safely inside Matplotlib LogLocator range
MAX_SIEVE_SIZE_UM = 1e12

# Source: Ph. Eur. 2.9.38 / ISO 3310-1: A valid analytical sieve stack requires at
# least one wire-mesh sieve plus the collecting pan (minimum 2 stages)
MIN_SIEVE_STAGES = 2

# Source: Ph. Eur. 2.9.38 / ISO 9276-1: Collecting pan represents aperture x = 0.0 µm
PAN_MESH_UM = 0.0

# Source: HHU Düsseldorf Lab Protocol (PD01) / Analytical balance readability precision
# (rounding to 6 decimal places eliminates IEEE 754 binary subtraction artifacts)
RETAINED_MASS_DECIMALS = 6

# Source: SI Brochure, 9th ed. (BIPM): Supported length units for angle of repose measurements
SUPPORTED_LENGTH_UNITS = ("cm", "mm")

# Source: Ph. Eur. 2.9.38 / HHU Düsseldorf PD01 CSV schema for sieve gravimetric data
REQUIRED_SIEVE_COLUMNS = ("mesh_um", "empty_g", "full_g")

# Source: Ph. Eur. 2.9.34 & 2.9.36 / HHU Düsseldorf PD01 CSV schema for flowability batch data
REQUIRED_FLOWABILITY_COLUMNS = (
    "sample_code",
    "group_run",
    "mass_g",
    "v0_ml",
    "vt_ml",
    "total_height_mm",
    "h_base_mm",
    "diameter_mm",
)


# =============================================================================
# MODULE A: DATA VALIDATION, UNIT HELPERS, EMBEDDED SAMPLE DATA & CSV PARSING
# =============================================================================

# =============================================================================
# EMBEDDED OFFLINE SAMPLE DATASETS (RULE #1: ZERO EXTERNAL FILE DEPENDENCIES)
# =============================================================================

# Source: HHU Düsseldorf Pharmaceutical Technology Lab Dataset — sieve_PD01.csv
SAMPLE_SIEVE_PD01_CSV = (
    "mesh_um,empty_g,full_g\n"
    "1600,390.0,391.8\n"
    "1400,365.3,368.0\n"
    "1000,357.6,375.4\n"
    "800,323.9,329.3\n"
    "630,320.4,324.5\n"
    "400,336.6,351.3\n"
    "315,285.5,286.8\n"
    "125,388.7,393.2\n"
    "0,721.1,726.9\n"
)

# Source: HHU Düsseldorf Pharmaceutical Technology Lab Dataset — sieve_reference.csv
SAMPLE_SIEVE_REFERENCE_CSV = (
    "mesh_um,empty_g,full_g\n"
    "1600,389.9,391.7\n"
    "1400,365.4,370.8\n"
    "1000,357.5,373.0\n"
    "800,323.9,330.5\n"
    "630,320.6,325.3\n"
    "400,336.3,343.4\n"
    "315,285.5,287.2\n"
    "125,388.7,392.6\n"
    "0,721.1,724.1\n"
)

# Source: HHU Düsseldorf Pharmaceutical Technology Lab Dataset — flowability_complete_dataset.csv
SAMPLE_FLOWABILITY_CSV = (
    "sample_code,group_run,mass_g,v0_ml,vt_ml,total_height_mm,h_base_mm,diameter_mm\n"
    "PD01-EFF (Effervescent),G3 (n=1),100.4,143.0,121.0,54.0,28.0,100.0\n"
    "PD01-EFF (Effervescent),G3 (n=2),102.5,142.0,116.0,55.0,28.0,100.0\n"
    "PD01-EFF (Effervescent),G4 (n=1),100.0,138.0,126.0,54.0,28.0,100.0\n"
    "PD01-EFF (Effervescent),G4 (n=2),100.0,132.0,124.0,55.0,28.0,100.0\n"
    "PD01-CON-S1 (L/S=0.1),G3 (n=1),75.6,240.0,149.0,90.0,28.0,100.0\n"
    "PD01-CON-S1 (L/S=0.1),G4 (n=1),78.0,240.0,157.0,90.0,28.0,100.0\n"
    "PD01-CON-S1 (L/S=0.1),G4 (n=2),78.0,240.0,154.0,87.0,28.0,100.0\n"
    "PD01-CON-S2 (L/S=0.3),G3 (n=1),72.9,200.0,160.0,85.0,28.0,100.0\n"
    "PD01-CON-S2 (L/S=0.3),G4 (n=1),60.0,150.0,140.0,86.0,28.0,100.0\n"
    "Product 3: High-Shear F1 (PVP K30),G3 (n=1),100.5,188.0,152.0,54.0,28.0,100.0\n"
    "Product 3: High-Shear F1 (PVP K30),G4 (n=1),100.0,176.0,148.0,54.0,28.0,100.0\n"
    "Product 3: High-Shear F1 (PVP K30),G4 (n=2),100.0,182.0,155.0,54.0,28.0,100.0\n"
    "Product 3: High-Shear F2 (PVP K90),G4 (n=1),100.0,190.0,153.0,54.0,28.0,100.0\n"
)


# =============================================================================
# INTERNAL HELPERS
# =============================================================================

def _coerce_numeric_sequence(seq, field_name: str) -> list:
    """
    Validates that an input is an ordered iterable sequence (not a scalar, string,
    bytes, dict, or unordered set) and converts it to a Python list.
    """
    # Source: Defensive Input Validation (Rule #2) — reject strings, bytes, mappings, and unordered sets
    if seq is None or isinstance(seq, (str, bytes, bytearray, dict, set, frozenset)):
        raise ValueError(
            f"'{field_name}' must be an ordered sequence of numbers (e.g., list or tuple), "
            f"received {type(seq).__name__}."
        )
    try:
        return list(seq)
    except TypeError as exc:
        raise ValueError(
            f"'{field_name}' must be an ordered sequence of numbers, "
            f"received non-iterable {type(seq).__name__}."
        ) from exc


def _read_csv_table(csv_text: str, required_columns: tuple[str, ...]) -> pd.DataFrame:
    """
    Validates raw CSV text, strips UTF-8 BOM, normalizes line endings, parses all
    cells as strings without silent NA coercion, and verifies required columns.
    """
    if not isinstance(csv_text, str):
        raise ValueError(
            f"CSV input must be a text string, received {type(csv_text).__name__}."
        )

    # Source: RFC 4180 / Unicode Standard — strip optional UTF-8 BOM and normalize CRLF/CR to LF
    cleaned = csv_text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    if not cleaned.strip():
        raise ValueError("CSV input is empty or contains only whitespace.")

    try:
        # Source: RFC 4180 / Zero-Assumption Protocol (Rule #2) — validate exact column counts
        # and duplicate required headers via stdlib csv.reader before pandas can mangle duplicates
        parsed_rows = [
            row
            for row in csv.reader(io.StringIO(cleaned))
            if row and not (len(row) == 1 and not row[0].strip())
        ]
    except csv.Error as exc:
        raise ValueError(f"Failed to parse CSV text: {exc}") from exc

    if not parsed_rows:
        raise ValueError("CSV input is empty or contains only whitespace.")

    # Strip leading/trailing whitespace and any stray BOM on header names
    raw_columns = [str(col).lstrip("\ufeff").strip() for col in parsed_rows[0]]
    expected_cols = len(raw_columns)

    # Detect duplicate required headers BEFORE pd.read_csv so pandas cannot rename them to '.1'
    for col in required_columns:
        if raw_columns.count(col) > 1:
            raise ValueError(f"CSV contains duplicate required column '{col}'.")

    missing = [col for col in required_columns if col not in set(raw_columns)]
    if missing:
        raise ValueError(
            f"CSV is missing required column(s): {', '.join(missing)}. "
            f"Found columns: {raw_columns}."
        )

    if len(parsed_rows) < 2:
        raise ValueError("CSV contains headers but no data rows.")

    for row_num, row_cells in enumerate(parsed_rows[1:], start=2):
        if len(row_cells) != expected_cols:
            raise ValueError(
                f"CSV line {row_num} has {len(row_cells)} column(s), expected {expected_cols}."
            )

    try:
        # Source: Zero-Assumption Protocol (Rule #2) — dtype=str, keep_default_na=False & index_col=False prevent silent coercion
        df = pd.read_csv(io.StringIO(cleaned), dtype=str, keep_default_na=False, index_col=False)
    except (pd.errors.EmptyDataError, pd.errors.ParserError, UnicodeError, ValueError) as exc:
        raise ValueError(f"Failed to parse CSV text: {exc}") from exc

    df.columns = raw_columns

    if df.empty:
        raise ValueError("CSV contains headers but no data rows.")

    return df


# =============================================================================
# PUBLIC VALIDATION & PARSING FUNCTIONS
# =============================================================================

def parse_finite_float(value, field_name: str) -> float:
    """
    Strictly parses a scalar value into a finite Python float.

    Rejects None, booleans, empty strings, ambiguous mixed decimal/thousand
    separators, multiple decimal separators, non-numeric values, NaN, and +/-Inf.
    Safely accepts a single European decimal comma (e.g., '12,5' -> 12.5).
    """
    # Source: Zero-Assumption Protocol (Rule #2) — reject missing values, booleans, and raw byte buffers
    # (in Python bool is a subclass of int, so float(True) would silently yield 1.0)
    if value is None or isinstance(value, (bool, bytes, bytearray)) or type(value).__name__ == "bool_":
        raise ValueError(
            f"Invalid value for '{field_name}': expected a finite number, received {value!r}."
        )

    if isinstance(value, str):
        text = value.strip()
        if text == "":
            raise ValueError(f"Invalid value for '{field_name}': input cannot be empty.")

        # Source: ISO 80000-1, Section 7.3.2 — decimal sign is either a point or a comma,
        # never both simultaneously and never repeated within a single number
        has_comma = "," in text
        has_dot = "." in text
        if has_comma and has_dot:
            raise ValueError(
                f"Invalid value for '{field_name}' ({value!r}): ambiguous number format containing "
                "both ',' and '.'. Remove thousand separators and use a single decimal separator."
            )
        if text.count(",") > 1 or text.count(".") > 1:
            raise ValueError(
                f"Invalid value for '{field_name}' ({value!r}): multiple decimal separators are not allowed."
            )
        if "_" in text:
            raise ValueError(
                f"Invalid value for '{field_name}' ({value!r}): underscores are not valid in numeric inputs."
            )

        # Source: ISO 80000-1, Section 7.3.2 — convert unambiguous European decimal comma to decimal point
        if has_comma:
            text = text.replace(",", ".")

        try:
            num = float(text)
        except (ValueError, TypeError, OverflowError) as exc:
            raise ValueError(
                f"Invalid value for '{field_name}': could not parse {value!r} as a number."
            ) from exc
    else:
        try:
            num = float(value)
        except (ValueError, TypeError, OverflowError) as exc:
            raise ValueError(
                f"Invalid value for '{field_name}': could not parse {value!r} as a number."
            ) from exc

    # Source: IEEE 754-2019 — physical pharmaceutical measurements must be finite real numbers (not NaN/Inf)
    if not math.isfinite(num):
        raise ValueError(
            f"Invalid value for '{field_name}': value must be finite (received {value!r})."
        )

    # Normalize negative zero (-0.0) to canonical 0.0
    return 0.0 if num == 0.0 else num


def validate_sieve_data(
    mesh_sizes,
    empty_weights,
    full_weights,
    x_max_um=DEFAULT_X_MAX_UM,
) -> dict:
    """
    Validates gravimetric sieve analysis inputs and computes retained masses.

    Returns a dictionary containing cleaned lists of mesh sizes [µm], empty sieve
    weights [g], full sieve weights [g], retained masses [g], and upper class
    boundary x_max_um [µm].
    """
    mesh_raw = _coerce_numeric_sequence(mesh_sizes, "mesh_sizes")
    empty_raw = _coerce_numeric_sequence(empty_weights, "empty_weights")
    full_raw = _coerce_numeric_sequence(full_weights, "full_weights")

    if not (len(mesh_raw) == len(empty_raw) == len(full_raw)):
        raise ValueError(
            "Input sequences 'mesh_sizes', 'empty_weights', and 'full_weights' must have equal lengths "
            f"(received {len(mesh_raw)}, {len(empty_raw)}, {len(full_raw)})."
        )

    # Source: Ph. Eur. 2.9.38 / ISO 3310-1 — minimum 2 stages (at least 1 test sieve + collecting pan)
    if len(mesh_raw) < MIN_SIEVE_STAGES:
        raise ValueError(
            f"At least {MIN_SIEVE_STAGES} sieve stages (at least one mesh sieve and the 0 µm pan) "
            f"are required (received {len(mesh_raw)})."
        )

    x_max_clean = parse_finite_float(x_max_um, "x_max_um")
    # Source: IEEE 754-2019 / ISO 9276-1 — enforce safe finite upper aperture bound
    if x_max_clean > MAX_SIEVE_SIZE_UM:
        raise ValueError(
            f"Upper size bound x_max_um ({x_max_clean:g} µm) exceeds maximum supported "
            f"particle size limit ({MAX_SIEVE_SIZE_UM:g} µm)."
        )

    mesh_clean: list[float] = []
    empty_clean: list[float] = []
    full_clean: list[float] = []

    for idx, (m_raw, e_raw, f_raw) in enumerate(zip(mesh_raw, empty_raw, full_raw)):
        stage = idx + 1
        m_val = parse_finite_float(m_raw, f"Stage {stage} mesh_um")
        e_val = parse_finite_float(e_raw, f"Stage {stage} empty_g")
        f_val = parse_finite_float(f_raw, f"Stage {stage} full_g")

        # Source: Ph. Eur. 2.9.38 / SI physical non-negativity — apertures and masses cannot be negative
        if m_val < 0.0:
            raise ValueError(f"Stage {stage}: mesh size cannot be negative ({m_val} µm).")
        if e_val < 0.0:
            raise ValueError(f"Stage {stage}: empty sieve weight cannot be negative ({e_val} g).")
        if f_val < 0.0:
            raise ValueError(f"Stage {stage}: full sieve weight cannot be negative ({f_val} g).")

        # Source: Ph. Eur. 2.9.38 — retained mass m_i = m_full,i - m_empty,i must satisfy m_i >= 0
        if f_val < e_val:
            raise ValueError(
                f"Stage {stage} ({m_val} µm): full weight ({f_val} g) is less than empty weight "
                f"({e_val} g). Retained mass cannot be negative."
            )

        mesh_clean.append(m_val)
        empty_clean.append(e_val)
        full_clean.append(f_val)

    # Source: Ph. Eur. 2.9.38 / ISO 9276-1 — sieves must be ordered strictly decreasing from top sieve to pan
    for idx in range(len(mesh_clean) - 1):
        if mesh_clean[idx] <= mesh_clean[idx + 1]:
            raise ValueError(
                f"Mesh sizes must be strictly decreasing from coarsest top sieve to pan. "
                f"Stage {idx + 1} ({mesh_clean[idx]} µm) is not greater than "
                f"Stage {idx + 2} ({mesh_clean[idx + 1]} µm)."
            )

    # Source: Ph. Eur. 2.9.38 / ISO 9276-1 — final row must be the collecting pan (aperture = 0 µm)
    if mesh_clean[-1] != PAN_MESH_UM:
        raise ValueError(
            f"Final row must be the collecting pan with mesh size {PAN_MESH_UM} µm "
            f"(received {mesh_clean[-1]} µm)."
        )

    # Source: ISO 9276-1 — upper boundary x_max must strictly exceed top sieve aperture so dx_0 = x_max - x_0 > 0
    if x_max_clean <= mesh_clean[0]:
        raise ValueError(
            f"Upper size bound x_max_um ({x_max_clean} µm) must be strictly greater than "
            f"the largest sieve mesh size ({mesh_clean[0]} µm)."
        )

    # Source: Ph. Eur. 2.9.38 — gravimetric retained mass m_i = m_full,i - m_empty,i
    raw_retained = [f - e for f, e in zip(full_clean, empty_clean)]
    retained_masses = [round(m, RETAINED_MASS_DECIMALS) for m in raw_retained]

    # Source: Ph. Eur. 2.9.38 / ISO 9276-1 — total retained mass m_total = sum(m_i) must be > 0
    if sum(raw_retained) <= 0.0 or sum(retained_masses) <= 0.0:
        raise ValueError(
            "Total retained powder mass across all sieves is 0 g. "
            "At least one sieve or pan must retain powder (> 0 g)."
        )

    return {
        "mesh_sizes": mesh_clean,
        "empty_weights": empty_clean,
        "full_weights": full_clean,
        "retained_masses": retained_masses,
        "x_max_um": x_max_clean,
    }


def validate_carr_hausner_data(mass_g, v0_ml, vf_ml) -> tuple[float, float, float]:
    """
    Validates inputs for Bulk Density, Tapped Density, Carr's Compressibility Index,
    and Hausner Ratio.

    Returns (mass_g, v0_ml, vf_ml) as finite floats.
    """
    mass_clean = parse_finite_float(mass_g, "mass_g")
    v0_clean = parse_finite_float(v0_ml, "v0_ml")
    vf_clean = parse_finite_float(vf_ml, "vf_ml")

    # Source: Ph. Eur. 2.9.34 (Bulk Density and Tapped Density of Powders) — m > 0, V_0 > 0, V_f > 0
    if mass_clean <= 0.0:
        raise ValueError(f"Powder mass 'mass_g' must be > 0 g (received {mass_clean} g).")
    if v0_clean <= 0.0:
        raise ValueError(f"Unsettled bulk volume 'v0_ml' must be > 0 mL (received {v0_clean} mL).")
    if vf_clean <= 0.0:
        raise ValueError(f"Tapped volume 'vf_ml' must be > 0 mL (received {vf_clean} mL).")

    # Source: Ph. Eur. 2.9.34 & 2.9.36 — tapping consolidates the powder bed, requiring V_0 >= V_f
    if v0_clean < vf_clean:
        raise ValueError(
            f"Unsettled volume v0_ml ({v0_clean} mL) cannot be smaller than tapped volume "
            f"vf_ml ({vf_clean} mL). Ensure V_0 >= V_f."
        )

    return (mass_clean, v0_clean, vf_clean)


def validate_angle_of_repose_data(
    total_height,
    diameter,
    base_height=0.0,
    unit="cm",
) -> dict:
    """
    Validates inputs for the Angle of Repose (fixed-base cone method) with optional
    pedestal base-height subtraction and SI unit conversion between cm and mm.

    Returns a dictionary containing validated dimensions in both the input unit
    and normalized cm/mm values.
    """
    if not isinstance(unit, str):
        raise ValueError(
            f"Length 'unit' must be a string ('cm' or 'mm'), received {type(unit).__name__}."
        )
    unit_clean = unit.strip().lower()
    if unit_clean not in SUPPORTED_LENGTH_UNITS:
        raise ValueError(
            f"Unsupported length unit {unit!r}. Allowed units are 'cm' or 'mm'."
        )

    h_total = parse_finite_float(total_height, "total_height")
    d_val = parse_finite_float(diameter, "diameter")
    h_base = parse_finite_float(base_height, "base_height")

    # Source: Ph. Eur. 2.9.36 (Powder Flow, Angle of Repose) — physical dimensions h_total > 0, d > 0, h_base >= 0
    if h_total <= 0.0:
        raise ValueError(
            f"Total height must be > 0 {unit_clean} (received {h_total} {unit_clean})."
        )
    if d_val <= 0.0:
        raise ValueError(
            f"Cone base diameter must be > 0 {unit_clean} (received {d_val} {unit_clean})."
        )
    if h_base < 0.0:
        raise ValueError(
            f"Base/pedestal height cannot be negative (received {h_base} {unit_clean})."
        )

    # Source: HHU Düsseldorf Pharmaceutical Technology Lab Protocol (PD01) / Ph. Eur. 2.9.36 —
    # Net powder cone height h_cone = h_total - h_base must be strictly positive
    cone_height = h_total - h_base
    if cone_height <= 0.0:
        raise ValueError(
            f"Net cone height (total_height - base_height = {h_total} - {h_base} = {cone_height} "
            f"{unit_clean}) must be > 0 {unit_clean}."
        )

    # Source: SI Brochure, 9th ed. (BIPM): 1 cm = 10 mm
    if unit_clean == "cm":
        cone_height_cm = cone_height
        cone_height_mm = cone_height * MM_PER_CM  # Source: SI Brochure, 9th ed. (BIPM): 1 cm = 10 mm
        diameter_cm = d_val
        diameter_mm = d_val * MM_PER_CM  # Source: SI Brochure, 9th ed. (BIPM): 1 cm = 10 mm
    else:
        cone_height_mm = cone_height
        cone_height_cm = cone_height / MM_PER_CM  # Source: SI Brochure, 9th ed. (BIPM): 1 cm = 10 mm
        diameter_mm = d_val
        diameter_cm = d_val / MM_PER_CM  # Source: SI Brochure, 9th ed. (BIPM): 1 cm = 10 mm

    # Source: IEEE 754-2019 — verify unit-converted dimensions remain finite (guard against * 10 overflow)
    if not all(math.isfinite(v) for v in (cone_height_cm, cone_height_mm, diameter_cm, diameter_mm)):
        raise ValueError(
            "Angle of repose dimensions overflow finite floating-point limits during unit conversion."
        )

    return {
        "unit": unit_clean,
        "total_height": h_total,
        "base_height": h_base,
        "cone_height": cone_height,
        "diameter": d_val,
        "cone_height_cm": cone_height_cm,
        "cone_height_mm": cone_height_mm,
        "diameter_cm": diameter_cm,
        "diameter_mm": diameter_mm,
    }


def validate_flow_rate_data(mass_g, flow_time_s) -> tuple[float, float]:
    """
    Validates inputs for mass flow rate through an orifice (Q = m / t).

    Returns (mass_g, flow_time_s) as finite floats.
    """
    mass_clean = parse_finite_float(mass_g, "mass_g")
    time_clean = parse_finite_float(flow_time_s, "flow_time_s")

    # Source: Ph. Eur. 2.9.16 (Flowability) — sample mass m > 0 g and efflux time t > 0 s
    if mass_clean <= 0.0:
        raise ValueError(f"Powder mass 'mass_g' must be > 0 g (received {mass_clean} g).")
    if time_clean <= 0.0:
        raise ValueError(f"Flow time 'flow_time_s' must be > 0 s (received {time_clean} s).")

    return (mass_clean, time_clean)


def load_sieve_csv(csv_text: str) -> tuple[list[float], list[float], list[float]]:
    """
    Parses and validates a sieve analysis CSV string containing columns
    'mesh_um', 'empty_g', and 'full_g'.

    Returns (mesh_list, empty_list, full_list).
    """
    df = _read_csv_table(csv_text, REQUIRED_SIEVE_COLUMNS)

    mesh_list: list[float] = []
    empty_list: list[float] = []
    full_list: list[float] = []

    for line_no, (_, row) in enumerate(df.iterrows(), start=2):
        mesh_list.append(parse_finite_float(row["mesh_um"], f"CSV line {line_no} 'mesh_um'"))
        empty_list.append(parse_finite_float(row["empty_g"], f"CSV line {line_no} 'empty_g'"))
        full_list.append(parse_finite_float(row["full_g"], f"CSV line {line_no} 'full_g'"))

    # Source: Ph. Eur. 2.9.38 / ISO 9276-1 — ensure upper boundary strictly exceeds coarsest sieve aperture without ULP collapse
    x_max_auto = max(DEFAULT_X_MAX_UM, mesh_list[0] * 1.25)
    if not math.isfinite(x_max_auto):
        raise ValueError(
            f"Coarsest mesh size ({mesh_list[0]} µm) is too large to compute a finite upper boundary x_max_um."
        )
    validated = validate_sieve_data(mesh_list, empty_list, full_list, x_max_um=x_max_auto)

    return (
        validated["mesh_sizes"],
        validated["empty_weights"],
        validated["full_weights"],
    )


def load_flowability_batch_csv(csv_text: str) -> list[dict]:
    """
    Parses and validates a batch flowability CSV string containing columns
    'sample_code', 'group_run', 'mass_g', 'v0_ml', 'vt_ml', 'total_height_mm',
    'h_base_mm', and 'diameter_mm'.

    Returns a list of validated record dictionaries.
    """
    df = _read_csv_table(csv_text, REQUIRED_FLOWABILITY_COLUMNS)

    records: list[dict] = []
    for line_no, (_, row) in enumerate(df.iterrows(), start=2):
        sample_code = str(row["sample_code"]).strip()
        group_run = str(row["group_run"]).strip()

        if not sample_code:
            raise ValueError(f"CSV line {line_no}: 'sample_code' cannot be empty.")
        if not group_run:
            raise ValueError(f"CSV line {line_no}: 'group_run' cannot be empty.")

        try:
            mass_g, v0_ml, vt_ml = validate_carr_hausner_data(
                row["mass_g"],
                row["v0_ml"],
                row["vt_ml"],
            )
            # Source: HHU Düsseldorf PD01 flowability dataset records cone geometry in mm
            aor = validate_angle_of_repose_data(
                row["total_height_mm"],
                row["diameter_mm"],
                base_height=row["h_base_mm"],
                unit="mm",
            )
        except ValueError as exc:
            raise ValueError(
                f"CSV line {line_no} ({sample_code} / {group_run}): {exc}"
            ) from exc

        records.append({
            "sample_code": sample_code,
            "group_run": group_run,
            "mass_g": mass_g,
            "v0_ml": v0_ml,
            "vt_ml": vt_ml,
            "total_height_mm": aor["total_height"],
            "h_base_mm": aor["base_height"],
            "cone_height_mm": aor["cone_height_mm"],
            "diameter_mm": aor["diameter_mm"],
        })

    return records


# =============================================================================
# MODULE B: SIEVE ANALYSIS MATH, INTERPOLATION & MATPLOTLIB PLOTTING
# Sources: Ph. Eur. 2.9.38 (Particle-size distribution estimation by analytical
#          sieving); ISO 9276-1 (Representation of results of particle size
#          analysis - Part 1: Graphical representation); USP <429>
# =============================================================================

# Visualization color constants (Group 5 UI palette specification)
PLOT_COLOR = "#3b8a75"  # Primary teal color for Q3 curves and q3 histogram bars
D_COLOR = "#4b3f63"     # Muted dark purple for D10, D50, and D90 quantile markers


def _require_finite_float(value, name: str) -> float:
    """
    Validates that a scalar input is a finite real number (excluding booleans)
    and returns it as a Python float.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float, np.number)):
        raise ValueError(f"{name} must be a numeric value (received {type(value).__name__}).")
    result = float(value)
    if not math.isfinite(result):
        raise ValueError(f"{name} must be finite (received {value}).")
    return result


def _to_finite_float_list(values, name: str) -> list[float]:
    """
    Validates that a sequence contains only finite numeric values (no booleans,
    NaN, Inf, or non-numeric entries) and converts it to a list of floats.
    """
    if isinstance(values, (str, bytes)) or not hasattr(values, "__iter__"):
        raise ValueError(f"{name} must be a sequence of finite numeric values.")
    cleaned = []
    for idx, val in enumerate(values):
        cleaned.append(_require_finite_float(val, f"{name}[{idx}]"))
    return cleaned


def _unpack_validated_sieve(validated, fallback_x_max: float) -> tuple[list[float], list[float], list[float], list[float], float]:
    """
    Extracts cleaned sieve arrays and x_max_um from the return value of
    validate_sieve_data (supports dict or 5-tuple conventions from Module A).
    """
    if isinstance(validated, dict):
        mesh_raw = validated.get("mesh_sizes", validated.get("mesh_um", validated.get("mesh_clean")))
        empty_raw = validated.get("empty_weights", validated.get("empty_g", validated.get("empty_clean")))
        full_raw = validated.get("full_weights", validated.get("full_g", validated.get("full_clean")))
        retained_raw = validated.get("retained_masses", validated.get("retained_g", validated.get("retained_mass_g")))
        x_max_raw = validated.get("x_max_um", validated.get("x_max_clean", fallback_x_max))
        if any(item is None for item in (mesh_raw, empty_raw, full_raw, retained_raw, x_max_raw)):
            raise ValueError("Validated sieve payload is missing one or more required fields.")
    elif isinstance(validated, tuple) and len(validated) == 5:
        mesh_raw, empty_raw, full_raw, retained_raw, x_max_raw = validated
    else:
        raise TypeError(
            "validate_sieve_data must return a dict or a 5-tuple "
            "(mesh_clean, empty_clean, full_clean, retained_g, x_max_clean)."
        )

    mesh_clean = _to_finite_float_list(mesh_raw, "mesh_clean")
    empty_clean = _to_finite_float_list(empty_raw, "empty_clean")
    full_clean = _to_finite_float_list(full_raw, "full_clean")
    retained_g = _to_finite_float_list(retained_raw, "retained_g")
    x_max_clean = _require_finite_float(x_max_raw, "x_max_um")

    if not (len(mesh_clean) == len(empty_clean) == len(full_clean) == len(retained_g) >= 2):
        raise ValueError("Validated sieve arrays must have equal length and at least 2 entries.")

    return mesh_clean, empty_clean, full_clean, retained_g, x_max_clean


def interpolate_quantile(
    q_target: float,
    q3_asc: list[float],
    x_asc: list[float],
    mode: str = "linear",
) -> tuple[float, bool]:
    """
    Interpolates a particle size quantile x(q_target) from an ascending
    cumulative undersize distribution (q3_asc [%], x_asc [µm]).

    Returns:
        (interpolated_size_um, fell_back_to_linear)
    """
    if not isinstance(mode, str) or mode not in {"linear", "log"}:
        raise ValueError(f"Interpolation mode must be 'linear' or 'log' (received {mode!r}).")

    q_val = _require_finite_float(q_target, "q_target")
    # Source: ISO 9276-1; Ph. Eur. 2.9.38 (interior cumulative undersize quantile range 0% < Q3 < 100%)
    if not (0.0 < q_val < 100.0):
        raise ValueError(f"Target quantile q_target must satisfy 0 < q_target < 100 (received {q_val}).")

    q_vals = _to_finite_float_list(q3_asc, "q3_asc")
    x_vals = _to_finite_float_list(x_asc, "x_asc")

    if len(q_vals) != len(x_vals) or len(q_vals) < 2:
        raise ValueError("q3_asc and x_asc must have equal length and contain at least 2 points.")

    for i in range(len(q_vals) - 1):
        # Source: ISO 9276-1 (cumulative undersize Q3 is monotonically non-decreasing with particle size)
        if q_vals[i] > q_vals[i + 1]:
            raise ValueError(
                f"q3_asc must be monotonically non-decreasing (found {q_vals[i]} followed by {q_vals[i + 1]})."
            )
        # Source: ISO 9276-1 (sieve aperture grid x_asc must be strictly increasing)
        if x_vals[i] >= x_vals[i + 1]:
            raise ValueError(
                f"x_asc must be strictly increasing (found {x_vals[i]} followed by {x_vals[i + 1]})."
            )

    if not (q_vals[0] <= q_val <= q_vals[-1]):
        raise ValueError(
            f"Target quantile {q_val}% lies outside cumulative distribution range "
            f"[{q_vals[0]}%, {q_vals[-1]}%]."
        )

    # Locate bracketing interval with q_l <= q_target <= q_u and strictly positive step q_u > q_l
    # (skips flat zero-mass plateaus safely to prevent division by zero).
    for i in range(len(q_vals) - 1):
        q_l, q_u = q_vals[i], q_vals[i + 1]
        x_l, x_u = x_vals[i], x_vals[i + 1]

        if q_l <= q_val <= q_u and q_u > q_l:
            # Exact match at a distribution knot or interior plateau boundary returns the knot directly.
            if q_val == q_l:
                return float(x_l), False
            if q_val == q_u:
                return float(x_u), False

            # Normalized interpolation fraction within the bracketing cumulative interval
            # Source: ISO 9276-1; Ph. Eur. 2.9.38
            fraction = (q_val - q_l) / (q_u - q_l)

            if mode == "log":
                if x_l > 0.0 and x_u > 0.0:
                    # Source: ISO 9276-1; Ph. Eur. 2.9.38 (logarithmic interpolation on Q3 vs log10(x))
                    log_x = math.log10(x_l) + fraction * (math.log10(x_u) - math.log10(x_l))
                    return float(10.0 ** log_x), False
                # Explicit fallback to linear interpolation when lower aperture <= 0 µm (e.g. pan)
                # Source: ISO 9276-1; Ph. Eur. 2.9.38 (linear interpolation formula)
                linear_val = x_l + fraction * (x_u - x_l)
                return float(linear_val), True

            # Source: ISO 9276-1; Ph. Eur. 2.9.38 (linear interpolation formula)
            linear_val = x_l + fraction * (x_u - x_l)
            return float(linear_val), False

    raise ValueError(
        f"Cannot interpolate q_target={q_val}%: no strictly increasing Q3 interval brackets the target."
    )


def analyze_sieve_data(
    mesh_sizes,
    empty_weights,
    full_weights,
    x_max_um: float = 2000.0,
    interpolation_mode: str = "linear",
) -> tuple[pd.DataFrame, dict]:
    """
    Performs analytical sieve distribution calculations, quantile interpolation
    (D10, D50, D90), and span computation in accordance with Ph. Eur. 2.9.38
    and ISO 9276-1.
    """
    if not isinstance(interpolation_mode, str) or interpolation_mode not in {"linear", "log"}:
        raise ValueError(
            f"interpolation_mode must be 'linear' or 'log' (received {interpolation_mode!r})."
        )

    validated = validate_sieve_data(
        mesh_sizes, empty_weights, full_weights, x_max_um=x_max_um
    )
    mesh_clean, empty_clean, full_clean, retained_g, x_max_clean = _unpack_validated_sieve(
        validated, fallback_x_max=x_max_um
    )

    # Source: Ph. Eur. 2.9.38; ISO 9276-1 (total recovered powder mass across all sieves and pan)
    total_mass = float(sum(retained_g))
    if not math.isfinite(total_mass) or total_mass <= 0.0:
        raise ValueError("Total retained powder mass must be strictly positive (> 0 g).")

    # Source: ISO 9276-1; Ph. Eur. 2.9.38 (mass fraction Delta Q3_i [%] = (m_i / m_total) * 100)
    delta_q3_pct = [(m / total_mass) * 100.0 for m in retained_g]

    # Source: ISO 9276-1; Ph. Eur. 2.9.38 (cumulative undersize Q3(x_i) [%] = sum of finer fractions)
    # Clamped to [0.0, 100.0] to prevent IEEE-754 floating-point overshoot beyond 100.0%.
    q3_undersize_pct = [
        min(100.0, max(0.0, float(sum(delta_q3_pct[i + 1:]))))
        for i in range(len(mesh_clean))
    ]

    # Source: ISO 9276-1 (upper aperture limit of size class i is adjacent coarser sieve or assumed x_max)
    upper_bounds = [x_max_clean] + mesh_clean[:-1]
    # Source: ISO 9276-1 (particle size class width Delta x_i = x_upper,i - x_lower,i [µm])
    class_widths = [hi - lo for lo, hi in zip(mesh_clean, upper_bounds)]
    # Source: ISO 9276-1 (arithmetic class midpoint x_m,i = x_lower,i + (x_upper,i - x_lower,i) / 2 [µm]; overflow-safe)
    class_midpoints = [lo + (hi - lo) / 2.0 for lo, hi in zip(mesh_clean, upper_bounds)]
    # Source: ISO 9276-1 (mass density distribution q3(x_i) = Delta Q3_i / Delta x_i [%/µm])
    q3_density = [
        (dq / dx) if dx > 0.0 else 0.0
        for dq, dx in zip(delta_q3_pct, class_widths)
    ]

    n_stages = len(mesh_clean)
    sieve_labels = [f"Sieve {i + 1}" for i in range(n_stages - 1)] + ["Pan"]

    # Store unrounded finite floats in df_sieve so downstream plotting preserves exact small-mesh apertures
    df_sieve = pd.DataFrame({
        "Sieve": sieve_labels,
        "Mesh size [µm]": mesh_clean,
        "Empty sieve [g]": empty_clean,
        "Sieve + residue [g]": full_clean,
        "Retained mass [g]": retained_g,
        "dQ3 [%]": delta_q3_pct,
        "Q3 (undersize) [%]": q3_undersize_pct,
        "Class width dx [µm]": class_widths,
        "Midpoint [µm]": class_midpoints,
        "q3 [%/µm]": q3_density,
    })

    # Ascending (x, Q3) grid from pan (0 µm, 0%) to assumed maximum particle size (x_max_um, 100%)
    # Source: ISO 9276-1; Ph. Eur. 2.9.38
    x_asc = list(reversed(mesh_clean)) + [x_max_clean]
    q3_asc = list(reversed(q3_undersize_pct)) + [100.0]

    # Source: ISO 9276-1; Ph. Eur. 2.9.38; USP <429> (characteristic quantiles at Q3 = 10%, 50%, 90%)
    d10, fb_d10 = interpolate_quantile(10.0, q3_asc, x_asc, mode=interpolation_mode)
    d50, fb_d50 = interpolate_quantile(50.0, q3_asc, x_asc, mode=interpolation_mode)
    d90, fb_d90 = interpolate_quantile(90.0, q3_asc, x_asc, mode=interpolation_mode)

    fallback_quantiles = [
        label
        for label, fell_back in (("D10", fb_d10), ("D50", fb_d50), ("D90", fb_d90))
        if fell_back
    ]
    if fallback_quantiles:
        interpolation_note = (
            "Logarithmic interpolation fell back to linear interpolation for "
            f"{', '.join(fallback_quantiles)} because the lower bracketing aperture is <= 0 µm."
        )
    else:
        interpolation_note = None

    # Source: ISO 9276-1 (interdecile distribution width = D90 - D10 [µm])
    span_um = d90 - d10
    if not math.isfinite(d50) or d50 <= 0.0:
        raise ValueError(
            f"Median particle size D50 must be strictly positive (> 0 µm) to compute relative span (got {d50})."
        )
    # Source: ISO 9276-1; USP <429> (dimensionless relative span = (D90 - D10) / D50)
    relative_span = span_um / d50

    metrics = {
        "total_mass_g": round(total_mass, 4),
        "x_max_um": round(x_max_clean, 4),
        "interpolation_mode": interpolation_mode,
        "interpolation_note": interpolation_note,
        "D10_um": round(d10, 4),
        "D50_um": round(d50, 4),
        "D90_um": round(d90, 4),
        "span_um": round(span_um, 4),
        "relative_span": round(relative_span, 4),
    }

    return df_sieve, metrics


def new_plot(title: str, x_label: str, y_label: str, x_limits: tuple[float, float], y_top: float):
    """
    Creates a formatted Matplotlib figure and axes configured with a logarithmic
    particle size abscissa in accordance with ISO 9276-1 graphical conventions.
    """
    if not hasattr(x_limits, "__len__") or len(x_limits) != 2:
        raise ValueError("x_limits must be a 2-element sequence (x_min, x_max).")

    x_min = _require_finite_float(x_limits[0], "x_limits[0]")
    x_max = _require_finite_float(x_limits[1], "x_limits[1]")
    y_upper = _require_finite_float(y_top, "y_top")

    if not (math.isfinite(x_min) and math.isfinite(x_max)) or x_min <= 0.0 or x_max <= x_min:
        raise ValueError(
            f"Log-scale x_limits must satisfy 0 < x_min < x_max (received ({x_min}, {x_max}))."
        )
    if x_max > 1e100 or x_min < 1e-100:
        raise ValueError(
            f"Log-scale x_limits ({x_min}, {x_max}) exceed safe Matplotlib LogLocator range [1e-100, 1e100]."
        )
    if y_upper <= 0.0:
        raise ValueError(f"y_top must be strictly positive (received {y_upper}).")

    # Visualization layout parameter: 8.6 x 4.6 inch aspect ratio for embedded browser panels
    fig, ax = plt.subplots(figsize=(8.6, 4.6))
    # Source: ISO 9276-1; Ph. Eur. 2.9.38 (logarithmic particle size abscissa)
    ax.set_xscale("log")
    ax.set_xlim(x_min, x_max)
    ax.set_ylim(0.0, y_upper)
    ax.set_xlabel(x_label, fontsize=11, fontweight="bold")
    ax.set_ylabel(y_label, fontsize=11, fontweight="bold")
    ax.grid(True, which="both", linestyle="--", alpha=0.4)
    ax.set_axisbelow(True)
    ax.set_title(title, fontsize=13, fontweight="bold")
    fig.tight_layout()
    return fig, ax


def overlap_area(box_a, box_b) -> float:
    """
    Computes the pixel overlap area between two Matplotlib Bbox objects.
    Returns 0.0 when the boxes do not intersect.
    """
    # Standard 2D axis-aligned rectangle intersection area
    width = min(float(box_a.x1), float(box_b.x1)) - max(float(box_a.x0), float(box_b.x0))
    height = min(float(box_a.y1), float(box_b.y1)) - max(float(box_a.y0), float(box_b.y0))
    return float(max(width, 0.0) * max(height, 0.0))


def mark_quantiles(ax, metrics: dict, quantile_lines: bool = False) -> None:
    """
    Overlays D10, D50, and D90 vertical dashed markers (and optional horizontal
    dotted lines at 10%, 50%, 90%) onto an axes object, placing text callouts
    at candidate positions that minimize overlap with plot lines, bars, other
    labels, and axes boundaries.
    """
    if not isinstance(metrics, dict):
        raise ValueError("metrics must be a dictionary containing D10_um, D50_um, and D90_um.")

    # Source: ISO 9276-1; Ph. Eur. 2.9.38; USP <429> (characteristic quantiles at 10%, 50%, 90%)
    raw_quantiles = [
        (10.0, "D10", metrics.get("D10_um")),
        (50.0, "D50", metrics.get("D50_um")),
        (90.0, "D90", metrics.get("D90_um")),
    ]

    valid_quantiles = []
    for q_pct, name, raw_val in raw_quantiles:
        if quantile_lines:
            ax.axhline(q_pct, color="gray", linestyle=":", alpha=0.6)
        if raw_val is None or isinstance(raw_val, bool):
            continue
        try:
            val = float(raw_val)
        except (TypeError, ValueError):
            continue
        if not math.isfinite(val) or val <= 0.0:
            # Skip non-positive or non-finite values safely on logarithmic abscissa
            continue
        ax.axvline(val, color=D_COLOR, linestyle="--", linewidth=1.6)
        valid_quantiles.append((q_pct, name, val))

    if not valid_quantiles:
        return

    # Force a canvas draw before querying renderer and pixel bounding boxes
    ax.figure.canvas.draw()
    renderer = ax.figure.canvas.get_renderer()
    axes_box = ax.get_window_extent(renderer)

    # Sample plotted line segments in display pixel coordinates for collision scoring
    sampled_segments = []
    for line in ax.lines:
        xydata = np.asarray(line.get_xydata(), dtype=float)
        if xydata.ndim != 2 or xydata.shape[0] < 2:
            continue
        pixels = line.get_transform().transform(xydata)
        for start, end in zip(pixels[:-1], pixels[1:]):
            if np.all(np.isfinite(start)) and np.all(np.isfinite(end)):
                # Visualization collision sampling: 60 points per line segment
                sampled_segments.append(np.linspace(start, end, 60))

    if sampled_segments:
        line_points = np.vstack(sampled_segments)
    else:
        line_points = np.empty((0, 2), dtype=float)

    bar_boxes = [bar.get_window_extent(renderer) for bar in ax.patches]
    label_boxes = []

    y_bottom, y_top = ax.get_ylim()
    y_span = y_top - y_bottom
    if not math.isfinite(y_span) or y_span <= 0.0:
        return

    for q_pct, name, val in valid_quantiles:
        # Visualization layout fractions along vertical quantile guide from top to bottom
        heights = [
            y_bottom + y_span * frac
            for frac in (0.90, 0.75, 0.60, 0.45, 0.30, 0.15)
        ]
        if quantile_lines and y_bottom < q_pct < y_top:
            heights.insert(0, q_pct)

        label = ax.annotate(
            f"{name} = {val:.1f} µm",
            xy=(val, heights[0]),
            xytext=(0, 0),
            textcoords="offset points",
            fontsize=9,
            fontweight="bold",
            color=D_COLOR,
            bbox=dict(facecolor="white", edgecolor="none", alpha=0.82, pad=1.5),
        )

        def move_label(y_pos: float, dx_pt: float, ha: str, dy_pt: float, va: str):
            label.xy = (val, y_pos)
            label.set(position=(dx_pt, dy_pt), ha=ha, va=va)
            # Visualization padding: 3 px safety margin around text bounding box
            return label.get_window_extent(renderer).padded(3.0)

        def penalty(spot) -> float:
            box = move_label(*spot)
            score = 0.0
            if line_points.size > 0:
                score += float(box.count_contains(line_points))
            box_area = float(box.width * box.height)
            if box_area > 0.0 and bar_boxes:
                # Visualization overlap weight: 50x fractional overlap with histogram bars
                score += 50.0 * sum(overlap_area(box, bar_box) for bar_box in bar_boxes) / box_area
            if label_boxes and box.count_overlaps(label_boxes) > 0:
                # Visualization overlap weight: strong penalty (1000) for overlapping another label
                score += 1000.0
            if not (axes_box.contains(box.x0, box.y0) and axes_box.contains(box.x1, box.y1)):
                # Visualization boundary weight: strong penalty (1000) for clipping outside axes
                score += 1000.0
            return score

        # Candidate anchor offsets in points (right/left and above/below each height)
        spots = [
            (y_pos, dx_pt, ha, dy_pt, va)
            for y_pos in heights
            for dx_pt, ha in ((6.0, "left"), (-6.0, "right"))
            for dy_pt, va in ((6.0, "bottom"), (-6.0, "top"))
        ]
        best_spot = min(spots, key=penalty)
        label_boxes.append(move_label(*best_spot))


def plot_q3_cumulative(df_sieve: pd.DataFrame, metrics: dict, plot_color: str = PLOT_COLOR):
    """
    Plots the cumulative undersize particle size distribution Q3 [%] against
    logarithmic sieve aperture x [µm] according to Ph. Eur. 2.9.38 and ISO 9276-1.
    """
    required_cols = {"Mesh size [µm]", "Q3 (undersize) [%]"}
    if not isinstance(df_sieve, pd.DataFrame) or not required_cols.issubset(df_sieve.columns):
        raise ValueError(f"df_sieve must be a DataFrame containing columns {sorted(required_cols)}.")

    # Exclude pan (0 µm) on logarithmic abscissa and sort ascending by aperture
    # Source: ISO 9276-1 (log10(0) is undefined; plot measured positive sieve apertures ascending)
    df_valid = df_sieve[df_sieve["Mesh size [µm]"] > 0.0].sort_values("Mesh size [µm]")
    if df_valid.empty:
        raise ValueError("No positive sieve mesh sizes available to plot cumulative distribution Q3.")

    x_sizes = df_valid["Mesh size [µm]"].to_numpy(dtype=float)
    q3_cum_vals = df_valid["Q3 (undersize) [%]"].to_numpy(dtype=float)

    x_min = float(x_sizes.min())
    x_max = float(x_sizes.max())
    x_max_um = _require_finite_float(metrics.get("x_max_um", x_max), "metrics['x_max_um']")

    # Visualization axis margins: default 50–2500 µm window expanded with 0.6x / 1.25x padding
    x_limits = (min(50.0, x_min * 0.6), max(2500.0, max(x_max, x_max_um) * 1.25))
    # Visualization y-axis ceiling: 105% provides headroom above the 100% cumulative plateau
    y_top = 105.0

    fig, ax = new_plot(
        title=r"Cumulative Size Distribution $Q_3$ (Ph. Eur. 2.9.38)",
        x_label=r"Particle Size Aperture ($x$) [µm] (log scale)",
        y_label=r"Cumulative Distribution ($Q_3$) [%]",
        x_limits=x_limits,
        y_top=y_top,
    )

    ax.plot(
        x_sizes,
        q3_cum_vals,
        color=plot_color,
        marker="o",
        linewidth=2.4,
        markersize=6.5,
    )

    # Dashed extension to assumed upper particle size boundary (x_max_um, 100%)
    # Source: ISO 9276-1 (closure of cumulative undersize curve at Q3(x_max) = 100%)
    if x_max_um > x_max:
        ax.plot(
            [x_max, x_max_um],
            [float(q3_cum_vals[-1]), 100.0],
            color=plot_color,
            linestyle="--",
            linewidth=1.8,
            marker="o",
            markersize=5.0,
            alpha=0.75,
        )

    mark_quantiles(ax, metrics, quantile_lines=True)
    return fig


def plot_q3_density(df_sieve: pd.DataFrame, metrics: dict, plot_color: str = PLOT_COLOR):
    """
    Plots the mass density particle size distribution q3 [%/µm] as a
    class-width histogram against logarithmic particle size x [µm] according
    to ISO 9276-1.
    """
    required_cols = {"Mesh size [µm]", "Class width dx [µm]", "q3 [%/µm]"}
    if not isinstance(df_sieve, pd.DataFrame) or not required_cols.issubset(df_sieve.columns):
        raise ValueError(f"df_sieve must be a DataFrame containing columns {sorted(required_cols)}.")
    if df_sieve.empty:
        raise ValueError("df_sieve is empty; cannot plot density distribution q3.")

    lower = df_sieve["Mesh size [µm]"].to_numpy(dtype=float)
    # Source: ISO 9276-1 (upper interval boundary = lower aperture + class width dx)
    upper = lower + df_sieve["Class width dx [µm]"].to_numpy(dtype=float)
    q3_vals = df_sieve["q3 [%/µm]"].to_numpy(dtype=float)

    positive_lower = lower[lower > 0.0]
    if positive_lower.size == 0:
        raise ValueError("At least one positive mesh size is required for logarithmic density plotting.")

    # Visualization axis margins: pan class lower edge clipped at x_left on log abscissa
    x_left = min(50.0, float(positive_lower.min()) * 0.6)
    lower_plot = np.maximum(lower, x_left)
    x_right = max(2500.0, float(upper.max()) * 1.25)

    q3_max = float(q3_vals.max()) if q3_vals.size > 0 else 0.0
    # Visualization y-axis headroom: 1.25x peak density (fallback to 1.0 if all densities are 0)
    y_top = q3_max * 1.25 if (math.isfinite(q3_max) and q3_max > 0.0) else 1.0

    fig, ax = new_plot(
        title=r"Density Size Distribution $q_3$ (ISO 9276-1)",
        x_label=r"Particle Size ($x$) [µm] (log scale)",
        y_label=r"Density Distribution ($q_3$) [%/µm]",
        x_limits=(x_left, x_right),
        y_top=y_top,
    )

    ax.bar(
        lower_plot,
        q3_vals,
        width=np.maximum(upper - lower_plot, 0.0),
        align="edge",
        color=plot_color,
        edgecolor="#1f2933",
        alpha=0.88,
    )

    mark_quantiles(ax, metrics, quantile_lines=False)
    return fig


def figure_to_base64_png(fig, dpi: int = 150) -> str:
    """
    Encodes a Matplotlib figure as a base64 ASCII PNG string in memory and
    always closes the figure to release resources.
    """
    dpi_val = _require_finite_float(dpi, "dpi")
    if dpi_val <= 0.0:
        plt.close(fig)
        raise ValueError(f"dpi must be strictly positive (received {dpi}).")

    buffer = io.BytesIO()
    try:
        # Visualization export resolution: default 150 dpi raster PNG
        fig.savefig(buffer, format="png", dpi=int(round(dpi_val)))
        return base64.b64encode(buffer.getvalue()).decode("ascii")
    finally:
        plt.close(fig)


# =============================================================================
# MODULE C: POWDER DENSITY & FLOWABILITY MATH
# Sources: Ph. Eur. 2.9.34, Ph. Eur. 2.9.36 (Tables 2.9.36.-1 & 2.9.36.-2),
#          Ph. Eur. 2.9.16, ISO 3534-1 / Ph. Eur. 5.3, SI Brochure (BIPM)
# =============================================================================

# =============================================================================
# CLASSIFICATION FUNCTIONS
# =============================================================================

def classify_carr_index(carr_index: float) -> str:
    """
    Maps Carr's Compressibility Index (%) to the Ph. Eur. 2.9.36 Table 2.9.36.-2
    flowability classification scale.
    """
    ci = parse_finite_float(carr_index, "Carr's Index [%]")
    # Compressibility Index CI = 100 * (V_0 - V_f) / V_0 is bounded to [0, 100) for V_0 >= V_f > 0
    # Source: Ph. Eur. 2.9.36 (Powder flow)
    if ci < 0.0 or ci >= 100.0:
        raise ValueError(
            f"Carr's Index [%] must be in [0, 100) (received {ci})."
        )

    if ci <= 10.0:    # Source: Ph. Eur. 2.9.36, Table 2.9.36.-2 (<= 10%: Excellent)
        return "Excellent"
    elif ci <= 15.0:  # Source: Ph. Eur. 2.9.36, Table 2.9.36.-2 (11-15%: Good)
        return "Good"
    elif ci <= 20.0:  # Source: Ph. Eur. 2.9.36, Table 2.9.36.-2 (16-20%: Fair)
        return "Fair"
    elif ci <= 25.0:  # Source: Ph. Eur. 2.9.36, Table 2.9.36.-2 (21-25%: Passable)
        return "Passable"
    elif ci <= 31.0:  # Source: Ph. Eur. 2.9.36, Table 2.9.36.-2 (26-31%: Poor)
        return "Poor"
    elif ci <= 37.0:  # Source: Ph. Eur. 2.9.36, Table 2.9.36.-2 (32-37%: Very poor)
        return "Very poor"
    else:             # Source: Ph. Eur. 2.9.36, Table 2.9.36.-2 (> 37%: Very, very poor)
        return "Very, very poor"


def classify_hausner_ratio(hausner_ratio: float) -> str:
    """
    Maps the Hausner Ratio (-) to the Ph. Eur. 2.9.36 Table 2.9.36.-2
    flowability classification scale.
    """
    hr = parse_finite_float(hausner_ratio, "Hausner Ratio [-]")
    # Hausner Ratio HR = V_0 / V_f >= 1.0 for V_0 >= V_f > 0
    # Source: Ph. Eur. 2.9.36 (Powder flow)
    if hr < 1.0:
        raise ValueError(
            f"Hausner Ratio [-] must be >= 1.0 (received {hr})."
        )

    if hr <= 1.11:    # Source: Ph. Eur. 2.9.36, Table 2.9.36.-2 (1.00-1.11: Excellent)
        return "Excellent"
    elif hr <= 1.18:  # Source: Ph. Eur. 2.9.36, Table 2.9.36.-2 (1.12-1.18: Good)
        return "Good"
    elif hr <= 1.25:  # Source: Ph. Eur. 2.9.36, Table 2.9.36.-2 (1.19-1.25: Fair)
        return "Fair"
    elif hr <= 1.34:  # Source: Ph. Eur. 2.9.36, Table 2.9.36.-2 (1.26-1.34: Passable)
        return "Passable"
    elif hr <= 1.45:  # Source: Ph. Eur. 2.9.36, Table 2.9.36.-2 (1.35-1.45: Poor)
        return "Poor"
    elif hr <= 1.59:  # Source: Ph. Eur. 2.9.36, Table 2.9.36.-2 (1.46-1.59: Very poor)
        return "Very poor"
    else:             # Source: Ph. Eur. 2.9.36, Table 2.9.36.-2 (> 1.60: Very, very poor)
        return "Very, very poor"


def classify_angle_of_repose(alpha_deg: float) -> str:
    """
    Maps the Angle of Repose (degrees) to the Ph. Eur. 2.9.36 Table 2.9.36.-1
    flowability classification scale.
    """
    alpha = parse_finite_float(alpha_deg, "Angle of Repose [deg]")
    # Angle of repose alpha = arctan(2*h / d) is strictly within (0, 90) degrees for h > 0, d > 0
    # Source: Ph. Eur. 2.9.36 (Powder flow)
    if alpha <= 0.0 or alpha >= 90.0:
        raise ValueError(
            f"Angle of Repose [deg] must be strictly between 0 and 90 degrees (received {alpha})."
        )

    if alpha < 25.0:    # Source: Ph. Eur. 2.9.36, Table 2.9.36.-1 (lower bound is 25 deg; < 25 deg is below table range)
        return "Excellent (< 25°; below Table 2.9.36.-1 range)"
    elif alpha <= 30.0:  # Source: Ph. Eur. 2.9.36, Table 2.9.36.-1 (25-30 deg: Excellent)
        return "Excellent"
    elif alpha <= 35.0:  # Source: Ph. Eur. 2.9.36, Table 2.9.36.-1 (31-35 deg: Good)
        return "Good"
    elif alpha <= 40.0:  # Source: Ph. Eur. 2.9.36, Table 2.9.36.-1 (36-40 deg: Fair - aid not needed)
        return "Fair (aid not needed)"
    elif alpha <= 45.0:  # Source: Ph. Eur. 2.9.36, Table 2.9.36.-1 (41-45 deg: Passable - may hang up)
        return "Passable (may hang up)"
    elif alpha <= 55.0:  # Source: Ph. Eur. 2.9.36, Table 2.9.36.-1 (46-55 deg: Poor - must agitate, vibrate)
        return "Poor (must agitate, vibrate)"
    elif alpha <= 65.0:  # Source: Ph. Eur. 2.9.36, Table 2.9.36.-1 (56-65 deg: Very poor)
        return "Very poor"
    else:                # Source: Ph. Eur. 2.9.36, Table 2.9.36.-1 (> 66 deg: Very, very poor)
        return "Very, very poor"


# =============================================================================
# SINGLE-RUN ANALYSIS FUNCTIONS
# =============================================================================

def analyze_carr_hausner(mass_g, v0_ml, vf_ml) -> dict:
    """
    Calculates Bulk Density, Tapped Density, Carr's Compressibility Index,
    Hausner Ratio, and Ph. Eur. 2.9.36 classifications.
    """
    validated = validate_carr_hausner_data(mass_g, v0_ml, vf_ml)
    if isinstance(validated, dict):
        m = validated["mass_g"]
        v0 = validated["v0_ml"]
        vf = validated["vf_ml"]
    elif isinstance(validated, (tuple, list)) and len(validated) == 3:
        m, v0, vf = validated
    else:
        m = parse_finite_float(mass_g, "Powder mass [g]")
        v0 = parse_finite_float(v0_ml, "Poured volume V0 [mL]")
        vf = parse_finite_float(vf_ml, "Tapped volume Vf [mL]")

    # Bulk (poured) density: rho_bulk = m / V_0 [g/mL]
    # Source: Ph. Eur. 2.9.34 (Bulk density and tapped density of powders)
    rho_bulk = m / v0

    # Tapped density: rho_tapped = m / V_f [g/mL]
    # Source: Ph. Eur. 2.9.34 (Bulk density and tapped density of powders)
    rho_tapped = m / vf

    # Compressibility Index (Carr's Index): CI = 100 * (V_0 - V_f) / V_0 [%]
    # Source: Ph. Eur. 2.9.36 (Powder flow)
    carr_index = ((v0 - vf) / v0) * 100.0

    # Hausner Ratio: HR = V_0 / V_f [-]
    # Source: Ph. Eur. 2.9.36 (Powder flow)
    hausner_ratio = v0 / vf

    for label, val in (
        ("Bulk Density [g/mL]", rho_bulk),
        ("Tapped Density [g/mL]", rho_tapped),
        ("Carr's Index [%]", carr_index),
        ("Hausner Ratio [-]", hausner_ratio),
    ):
        if not math.isfinite(val):
            raise ValueError(f"Numerical overflow while computing {label}.")

    ci_rating = classify_carr_index(carr_index)
    hr_rating = classify_hausner_ratio(hausner_ratio)

    return {
        "bulk_density_g_ml": round(rho_bulk, 4),
        "tapped_density_g_ml": round(rho_tapped, 4),
        "carr_index_pct": round(carr_index, 4),
        "hausner_ratio": round(hausner_ratio, 4),
        "ci_rating": ci_rating,
        "hr_rating": hr_rating,
    }


def analyze_angle_of_repose(total_height, diameter, base_height=0.0, unit="cm") -> dict:
    """
    Calculates the Angle of Repose from cone total height, optional base height,
    and cone base diameter, and classifies flowability per Ph. Eur. 2.9.36.
    """
    valid = validate_angle_of_repose_data(
        total_height,
        diameter,
        base_height=base_height,
        unit=unit,
    )

    cone_height = valid["cone_height"]
    diam = valid["diameter"]
    unit_norm = valid["unit"]

    # Angle of repose: tan(alpha) = h / r = (2 * h) / d  =>  alpha = atan2(h, d / 2) [deg] (overflow-safe)
    # Source: Ph. Eur. 2.9.36 (Powder flow: Angle of repose)
    alpha_deg = math.degrees(math.atan2(cone_height, diam / 2.0))
    aor_rating = classify_angle_of_repose(alpha_deg)

    if "cone_height_cm" in valid and "cone_height_mm" in valid:
        cone_height_cm = valid["cone_height_cm"]
        cone_height_mm = valid["cone_height_mm"]
    elif unit_norm == "cm":
        cone_height_cm = cone_height
        cone_height_mm = cone_height * MM_PER_CM  # Source: SI Brochure (BIPM): 1 cm = 10 mm
    elif unit_norm == "mm":
        cone_height_mm = cone_height
        cone_height_cm = cone_height / MM_PER_CM  # Source: SI Brochure (BIPM): 1 mm = 0.1 cm
    else:
        raise ValueError(f"Unsupported length unit '{unit_norm}'. Expected 'cm' or 'mm'.")

    return {
        "unit": unit_norm,
        "total_height": round(valid["total_height"], 4),
        "base_height": round(valid["base_height"], 4),
        "cone_height": round(cone_height, 4),
        "cone_height_cm": round(cone_height_cm, 4),
        "cone_height_mm": round(cone_height_mm, 4),
        "diameter": round(diam, 4),
        "angle_of_repose_deg": round(alpha_deg, 4),
        "aor_rating": aor_rating,
    }


def analyze_flow_rate(method: str, measured_value=None, mass_g=None, flow_time_s=None) -> dict:
    """
    Calculates orifice mass flow rate [g/s] and normalized flow time per 100 g [s/100 g]
    without premature input rounding.
    """
    if not isinstance(method, str):
        raise ValueError(
            "Flow rate method must be a string ('fixed_mass', 'fixed_time', or 'custom')."
        )

    method_norm = method.strip().lower()

    if method_norm == "fixed_mass":
        if measured_value is None:
            raise ValueError(
                "Method 'fixed_mass' requires 'measured_value' (measured flow time in seconds)."
            )
        m = ORIFICE_FIXED_MASS_G  # Source: Ph. Eur. 2.9.16 (Flowability): fixed test mass = 100 g
        t = measured_value
    elif method_norm == "fixed_time":
        if measured_value is None:
            raise ValueError(
                "Method 'fixed_time' requires 'measured_value' (measured powder mass in grams)."
            )
        m = measured_value
        t = ORIFICE_FIXED_TIME_S  # Source: Ph. Eur. 2.9.36 (Flow through an orifice): fixed-time method = 10 s
    elif method_norm == "custom":
        if mass_g is None or flow_time_s is None:
            raise ValueError(
                "Method 'custom' requires both 'mass_g' and 'flow_time_s'."
            )
        m = mass_g
        t = flow_time_s
    else:
        raise ValueError(
            f"Unknown flow rate method '{method}'. Allowed methods: 'fixed_mass', 'fixed_time', 'custom'."
        )

    validated = validate_flow_rate_data(m, t)
    if isinstance(validated, dict):
        m_val = validated["mass_g"]
        t_val = validated["flow_time_s"]
    elif isinstance(validated, (tuple, list)) and len(validated) == 2:
        m_val, t_val = validated
    else:
        m_val = parse_finite_float(m, "Powder mass [g]")
        t_val = parse_finite_float(t, "Flow time [s]")

    # Mass flow rate through an orifice: Q = m / t [g/s]
    # Source: Ph. Eur. 2.9.36 (Flow through an orifice)
    flow_rate_g_s = m_val / t_val

    # Normalized flow time per 100 g of powder: t_100g = (100 * t) / m [s / 100 g]
    # Source: Ph. Eur. 2.9.16 (Flowability: time required for 100 g sample to flow through funnel)
    time_per_100g_s = (ORIFICE_FIXED_MASS_G * t_val) / m_val

    if not (math.isfinite(flow_rate_g_s) and math.isfinite(time_per_100g_s)):
        raise ValueError("Numerical overflow while computing flow rate metrics.")

    return {
        "method": method_norm,
        "mass_g": round(m_val, 4),
        "flow_time_s": round(t_val, 4),
        "flow_rate_g_s": round(flow_rate_g_s, 4),
        "time_per_100g_s": round(time_per_100g_s, 4),
    }


# =============================================================================
# BATCH FLOWABILITY ANALYSIS
# =============================================================================

def _compute_mean_sd(values):
    """
    Computes arithmetic mean and unbiased sample standard deviation (ddof=1)
    using scale-safe normalization to prevent IEEE 754 overflow on extreme values.
    Returns (raw_mean, rounded_mean, rounded_sd_or_none) so n < 2 never yields NaN.
    """
    arr = np.asarray(values, dtype=float)
    if arr.size == 0 or not np.all(np.isfinite(arr)):
        raise ValueError("Cannot compute summary statistics on empty or non-finite values.")

    # Scale-safe normalization prevents overflow in sum(x_i) and sum((x_i - x_bar)^2) near float64 limits
    # Source: IEEE 754-2019 / ISO 3534-1
    scale = float(np.max(np.abs(arr)))
    if scale == 0.0:
        raw_mean = 0.0
        raw_sd = 0.0 if arr.size >= 2 else None
    else:
        scaled = arr / scale
        # Arithmetic sample mean: x_bar = (1 / n) * sum(x_i)
        # Source: ISO 3534-1 (Statistics - Vocabulary and symbols)
        raw_mean = float(np.mean(scaled)) * scale
        # Unbiased sample standard deviation (Bessel's correction, ddof=1):
        # s = sqrt(sum((x_i - x_bar)^2) / (n - 1)) for n >= 2; undefined (None) for n < 2
        # Source: ISO 3534-1 / Ph. Eur. 5.3 (Statistical analysis of results of biological assays and tests)
        if arr.size >= 2:
            raw_sd = float(np.std(scaled, ddof=1)) * scale
        else:
            raw_sd = None

    if not math.isfinite(raw_mean) or (raw_sd is not None and not math.isfinite(raw_sd)):
        raise ValueError("Numerical overflow while computing batch summary statistics.")

    rounded_mean = round(raw_mean, 4)
    rounded_sd = round(raw_sd, 4) if raw_sd is not None else None
    return raw_mean, rounded_mean, rounded_sd


def analyze_flowability_batch(csv_text: str) -> dict:
    """
    Runs batch Carr/Hausner and Angle of Repose calculations on a validated
    flowability CSV dataset and produces per-sample_code summary statistics
    (mean and unbiased sample SD with ddof=1 computed from unrounded row metrics,
    preserving insertion order).
    """
    raw_rows = load_flowability_batch_csv(csv_text)
    if hasattr(raw_rows, "to_dict"):
        raw_rows = raw_rows.to_dict(orient="records")

    if not raw_rows:
        raise ValueError("Flowability batch CSV contains no data rows.")

    processed_rows = []
    grouped_raw = {}

    for idx, row in enumerate(raw_rows, start=1):
        sample_code = str(row["sample_code"]).strip()
        group_run = str(row.get("group_run", "")).strip()
        vf_raw = row["vt_ml"] if "vt_ml" in row else row["vf_ml"]

        try:
            ch = analyze_carr_hausner(
                mass_g=row["mass_g"],
                v0_ml=row["v0_ml"],
                vf_ml=vf_raw,
            )
            aor = analyze_angle_of_repose(
                total_height=row["total_height_mm"],
                diameter=row["diameter_mm"],
                base_height=row["h_base_mm"],
                unit="mm",
            )
            m_val = parse_finite_float(row["mass_g"], "mass_g")
            v0_val = parse_finite_float(row["v0_ml"], "v0_ml")
            vt_val = parse_finite_float(vf_raw, "vt_ml")
            h_total_val = parse_finite_float(row["total_height_mm"], "total_height_mm")
            h_base_val = parse_finite_float(row["h_base_mm"], "h_base_mm")
            diam_val = parse_finite_float(row["diameter_mm"], "diameter_mm")

            # Unrounded per-row metrics for unbiased group Mean & SD aggregation
            # Source: Ph. Eur. 2.9.34 (rho_bulk = m / V_0, rho_tapped = m / V_f)
            raw_bd = m_val / v0_val
            raw_td = m_val / vt_val
            # Source: Ph. Eur. 2.9.36 (CI = 100 * (V_0 - V_f) / V_0, HR = V_0 / V_f)
            raw_ci = ((v0_val - vt_val) / v0_val) * 100.0
            raw_hr = v0_val / vt_val
            # Source: Ph. Eur. 2.9.36 (alpha = arctan(2 * h_cone / d) = atan2(h_cone, d / 2))
            raw_aor = math.degrees(math.atan2(h_total_val - h_base_val, diam_val / 2.0))
        except ValueError as exc:
            raise ValueError(
                f"Batch row {idx} (sample '{sample_code}'): {exc}"
            ) from exc

        row_record = {
            "sample_code": sample_code,
            "group_run": group_run,
            "mass_g": round(m_val, 4),
            "v0_ml": round(v0_val, 4),
            "vt_ml": round(vt_val, 4),
            "total_height_mm": aor["total_height"],
            "h_base_mm": aor["base_height"],
            "cone_height_mm": aor["cone_height_mm"],
            "diameter_mm": aor["diameter"],
            "bulk_density_g_ml": ch["bulk_density_g_ml"],
            "tapped_density_g_ml": ch["tapped_density_g_ml"],
            "carr_index_pct": ch["carr_index_pct"],
            "hausner_ratio": ch["hausner_ratio"],
            "ci_rating": ch["ci_rating"],
            "hr_rating": ch["hr_rating"],
            "angle_of_repose_deg": aor["angle_of_repose_deg"],
            "aor_rating": aor["aor_rating"],
        }
        processed_rows.append(row_record)

        if sample_code not in grouped_raw:
            grouped_raw[sample_code] = []
        grouped_raw[sample_code].append({
            "bd": raw_bd,
            "td": raw_td,
            "ci": raw_ci,
            "hr": raw_hr,
            "aor": raw_aor,
        })

    summary_rows = []
    for sample_code, items in grouped_raw.items():
        n = len(items)
        _, bd_mean, bd_sd = _compute_mean_sd([r["bd"] for r in items])
        _, td_mean, td_sd = _compute_mean_sd([r["td"] for r in items])
        ci_raw_mean, ci_mean, ci_sd = _compute_mean_sd([r["ci"] for r in items])
        hr_raw_mean, hr_mean, hr_sd = _compute_mean_sd([r["hr"] for r in items])
        aor_raw_mean, aor_mean, aor_sd = _compute_mean_sd([r["aor"] for r in items])

        summary_rows.append({
            "sample_code": sample_code,
            "n": n,
            "bulk_density_mean_g_ml": bd_mean,
            "bulk_density_sd_g_ml": bd_sd,
            "tapped_density_mean_g_ml": td_mean,
            "tapped_density_sd_g_ml": td_sd,
            "carr_index_mean_pct": ci_mean,
            "carr_index_sd_pct": ci_sd,
            "hausner_ratio_mean": hr_mean,
            "hausner_ratio_sd": hr_sd,
            "angle_of_repose_mean_deg": aor_mean,
            "angle_of_repose_sd_deg": aor_sd,
            "ci_rating": classify_carr_index(ci_raw_mean),
            "hr_rating": classify_hausner_ratio(hr_raw_mean),
            "aor_rating": classify_angle_of_repose(aor_raw_mean),
        })

    return {
        "row_count": len(processed_rows),
        "group_count": len(summary_rows),
        "rows": processed_rows,
        "summary": summary_rows,
    }


# =============================================================================
# MODULE C2: MULTI-BATCH SIEVE COMPARISON, POWDER BALANCE, LIMITS & EXPORTS
# Sources:
#   - Ph. Eur. 2.9.38 (Analytical sieving: mass recovery & <= 5% mass loss limit)
#   - Ph. Eur. 2.9.34 & 2.9.36 (Density, Carr's Index, Hausner Ratio, Angle of Repose)
#   - ISO 9276-1 & USP <429> (Cumulative Q3, density q3, D10/D50/D90, Relative Span)
# =============================================================================

def _opt_float(value, label: str) -> float | None:
    """Returns None for empty/blank input, otherwise parses a strict finite float."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    return parse_finite_float(value, label)


def _rows_to_lists(rows) -> tuple[list[float], list[float], list[float]]:
    """Validates and converts UI/API sieve table rows into numeric (mesh, empty, full) lists."""
    if not isinstance(rows, list) or len(rows) < MIN_SIEVE_STAGES:
        raise ValueError(f"At least {MIN_SIEVE_STAGES} sieve rows (including the pan) are required.")
    mesh: list[float] = []
    empty: list[float] = []
    full: list[float] = []
    for i, row in enumerate(rows, 1):
        if not isinstance(row, (list, tuple)) or len(row) != 3:
            raise ValueError(f"Row {i}: expected [mesh_um, empty_g, full_g].")
        mesh.append(parse_finite_float(row[0], f"Row {i}, Mesh size [µm]"))
        empty.append(parse_finite_float(row[1], f"Row {i}, Empty sieve [g]"))
        full.append(parse_finite_float(row[2], f"Row {i}, Sieve + residue [g]"))
    return mesh, empty, full


def _xmax_and_mode(inputs: dict) -> tuple[float, str]:
    """Parses and validates optional upper particle size bound x_max_um and interpolation mode."""
    raw_xmax = inputs.get("x_max_um", inputs.get("x_max"))
    x_max = _opt_float(raw_xmax, "Upper size limit x_max [µm]")
    x_max = DEFAULT_X_MAX_UM if x_max is None else x_max
    if x_max <= 0.0:
        raise ValueError("Upper size limit x_max must be > 0 µm.")
    if x_max > MAX_SIEVE_SIZE_UM:
        raise ValueError(
            f"Upper size limit x_max ({x_max:g} µm) exceeds maximum supported limit ({MAX_SIEVE_SIZE_UM:g} µm)."
        )
    raw_mode = inputs.get("interp_mode", inputs.get("interpolation_mode", inputs.get("mode", "linear")))
    if not isinstance(raw_mode, str):
        raise ValueError("Interpolation mode must be 'linear' or 'log'.")
    mode = raw_mode.strip().lower()
    if mode not in ("linear", "log"):
        raise ValueError("Interpolation mode must be 'linear' or 'log'.")
    return x_max, mode


def _clean_details(raw) -> dict[str, str]:
    """Keeps only non-empty formulation metadata entries with bounded string lengths."""
    if not isinstance(raw, dict):
        return {}
    return {
        str(k).strip()[:60]: str(v).strip()[:200]
        for k, v in raw.items()
        if str(k).strip() and str(v).strip()
    }


def _read_first_csv_data_row(csv_text: str) -> tuple[list[str], list[str]] | None:
    """Safely extracts stripped header names and first non-empty data row from CSV text."""
    if not isinstance(csv_text, str) or not csv_text.strip():
        return None
    try:
        rows = [
            r for r in csv.reader(io.StringIO(csv_text.lstrip("\ufeff")))
            if r and any(c.strip() for c in r)
        ]
    except csv.Error as exc:
        raise ValueError(f"Failed to parse optional CSV columns: {exc}") from exc
    if len(rows) < 2:
        return None
    headers = [h.lstrip("\ufeff").strip() for h in rows[0]]
    return headers, rows[1]


def _optional_columns(csv_text: str) -> tuple[dict[str, str], float | None]:
    """Reads optional first-row metadata columns: initial_mass_g and formulation details."""
    parsed = _read_first_csv_data_row(csv_text)
    details: dict[str, str] = {}
    initial: float | None = None
    if parsed is None:
        return details, initial

    headers, first_row = parsed
    for head, raw_val in zip(headers, first_row):
        val = raw_val.strip()
        if not head or not val or head in REQUIRED_SIEVE_COLUMNS:
            continue
        key = head.lower()
        if key == "initial_mass_g":
            initial = parse_finite_float(val, "initial_mass_g")
        elif key in COMPARE_FLOW_COLUMNS:
            continue
        else:
            details[head[:60]] = val[:200]
    return details, initial


def _flow_columns(csv_text: str) -> dict[str, float]:
    """Reads optional flowability columns from the first data row of a sieve CSV."""
    parsed = _read_first_csv_data_row(csv_text)
    raw: dict[str, float] = {}
    if parsed is None:
        return raw

    headers, first_row = parsed
    for head, raw_val in zip(headers, first_row):
        key = head.lower()
        if key in COMPARE_FLOW_COLUMNS and raw_val.strip():
            raw[key] = parse_finite_float(raw_val, head)
    return raw


def _flow_metrics(raw: dict[str, float]) -> dict:
    """Computes Carr/Hausner and Angle of Repose metrics from complete optional CSV column groups."""
    out: dict = {}
    if all(k in raw for k in ("powder_mass_g", "v0_ml", "vf_ml")):
        # Source: Ph. Eur. 2.9.34 & 2.9.36 — bulk/tapped density, Carr's Index, Hausner Ratio
        res = analyze_carr_hausner(raw["powder_mass_g"], raw["v0_ml"], raw["vf_ml"])
        out.update(
            bulk=res["bulk_density_g_ml"],
            tapped=res["tapped_density_g_ml"],
            carr=res["carr_index_pct"],
            carr_rating=res["ci_rating"],
            hausner=res["hausner_ratio"],
            hausner_rating=res["hr_rating"],
        )
    if all(k in raw for k in ("aor_height_mm", "aor_diameter_mm")):
        # Source: Ph. Eur. 2.9.36 — fixed-base cone Angle of Repose in millimeters
        res = analyze_angle_of_repose(
            raw["aor_height_mm"],
            raw["aor_diameter_mm"],
            base_height=raw.get("aor_base_height_mm", 0.0),
            unit="mm",
        )
        out.update(aor=res["angle_of_repose_deg"], aor_rating=res["aor_rating"])
    return out


def _safe_filename(name: str) -> str:
    """Sanitizes a batch display name into a portable ASCII ZIP/PNG filename stem."""
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", str(name)).strip("_") or "batch"


def _escape_mpl(text: str) -> str:
    """Escapes literal dollar signs so Matplotlib does not trigger mathtext parsing."""
    return str(text).replace("$", r"\$")


def _hash_sieve_rows(mesh: list[float], empty: list[float], full: list[float]) -> str:
    """Computes a deterministic 12-hex-character SHA-256 fingerprint of raw sieve measurements."""
    # Source: FIPS 180-4 (SHA-256 cryptographic hash for data traceability in exported reports)
    return hashlib.sha256(json.dumps([mesh, empty, full]).encode("utf-8")).hexdigest()[:12]


def _details_text(details: dict[str, str]) -> str:
    """Formats cleaned formulation metadata dictionary as a single semicolon-separated line."""
    return "; ".join(f"{k}: {v}" for k, v in details.items())


def _compute_powder_balance(retained_g: float, initial_g: float | None) -> dict | None:
    """
    Computes retained vs. lost powder gravimetric mass balance and Ph. Eur. 2.9.38
    5% mass-loss compliance check. Returns None when initial_g is not provided.
    """
    if initial_g is None:
        return None
    initial_val = parse_finite_float(initial_g, "Initial sample mass [g]")
    retained_val = parse_finite_float(retained_g, "Total retained mass [g]")
    # Source: Ph. Eur. 2.9.38 — initial test sample mass must be strictly positive (> 0 g)
    if initial_val <= 0.0:
        raise ValueError("Initial sample mass must be > 0 g.")

    # Source: Ph. Eur. 2.9.38 — gravimetric mass loss m_lost = m_initial - m_retained
    lost_g = initial_val - retained_val
    # Source: Ph. Eur. 2.9.38 — gravimetric recovery [%] = (m_retained / m_initial) * 100
    recovery_pct = (retained_val / initial_val) * 100.0
    # Source: Ph. Eur. 2.9.38 — percentage mass loss [%] = (m_lost / m_initial) * 100
    loss_pct = (lost_g / initial_val) * 100.0
    if not (math.isfinite(lost_g) and math.isfinite(recovery_pct) and math.isfinite(loss_pct)):
        raise ValueError("Numerical overflow while computing powder mass balance.")

    return {
        "initial": initial_val,
        "retained": retained_val,
        "lost": lost_g,
        "recovery_pct": recovery_pct,
        "loss_pct": loss_pct,
        # Source: Ph. Eur. 2.9.38 — sieving mass loss should not exceed 5% of initial mass
        "exceeds_loss_limit": loss_pct > PH_EUR_MAX_SIEVING_LOSS_PCT,
    }


def _collect_limit_values(metrics: dict, bal: dict | None, flow: dict | None = None) -> dict:
    """Assembles numeric parameter values checked against optional user acceptance limits."""
    flow = flow or {}
    return {
        "d10": metrics["D10_um"],
        "d50": metrics["D50_um"],
        "d90": metrics["D90_um"],
        "relative_span": metrics["relative_span"],
        "recovery_pct": None if bal is None else bal["recovery_pct"],
        "carr": flow.get("carr"),
        "hausner": flow.get("hausner"),
        "aor": flow.get("aor"),
    }


def _parse_limits(raw) -> dict[str, tuple[float | None, float | None]]:
    """Validates optional min/max acceptance limit intervals for each supported parameter."""
    limits: dict[str, tuple[float | None, float | None]] = {}
    if not isinstance(raw, dict):
        return limits
    for key, label, _unit in LIMIT_FIELDS:
        entry = raw.get(key)
        if not isinstance(entry, dict):
            continue
        lo = _opt_float(entry.get("min"), f"{label} limit (min)")
        hi = _opt_float(entry.get("max"), f"{label} limit (max)")
        if lo is None and hi is None:
            continue
        if lo is not None and hi is not None and lo > hi:
            raise ValueError(f"{label}: minimum limit ({lo:g}) is larger than maximum limit ({hi:g}).")
        limits[key] = (lo, hi)
    return limits


def _range_text(lo: float | None, hi: float | None) -> str:
    """Formats a one-sided or two-sided acceptance limit range for display."""
    if lo is not None and hi is not None:
        return f"{lo:g} - {hi:g}"
    return f">= {lo:g}" if lo is not None else f"<= {hi:g}"


def _check_limits(
    values: dict,
    limits: dict[str, tuple[float | None, float | None]],
) -> tuple[list[list[str]], str | None, list[str]]:
    """Evaluates measured values against optional min/max acceptance criteria."""
    rows: list[list[str]] = []
    failed: list[str] = []
    for key, label, unit in LIMIT_FIELDS:
        if key not in limits:
            continue
        lo, hi = limits[key]
        val = values.get(key)
        if val is None or not math.isfinite(float(val)):
            status = "No value"
            val_str = "N/A"
        else:
            fval = float(val)
            if (lo is None or fval >= lo) and (hi is None or fval <= hi):
                status = "Within limits"
            else:
                status = "Outside limits"
                failed.append(label)
            val_str = f"{fval:.2f}"
        rows.append([f"{label} [{unit}]", val_str, _range_text(lo, hi), status])

    if not rows:
        return rows, None, failed
    if failed:
        return rows, "Outside limits", failed
    overall = "Within limits" if all(r[3] == "Within limits" for r in rows) else "Incomplete"
    return rows, overall, failed


def _meta_lines(
    name: str,
    mesh: list[float],
    empty: list[float],
    full: list[float],
    metrics: dict,
    bal: dict | None,
    details: dict[str, str],
    flow: dict | None = None,
) -> list[str]:
    """Builds traceable metadata footer lines for exported plots and metadata.txt."""
    lines = [
        f"{TOOL_VERSION} | created {datetime.now():%Y-%m-%d %H:%M}",
        f"Sample: {name} | interpolation: {metrics['interpolation_mode']} | x_max: {metrics['x_max_um']:g} um"
        f" | data hash: {_hash_sieve_rows(mesh, empty, full)}",
        f"D10/D50/D90: {metrics['D10_um']:.1f} / {metrics['D50_um']:.1f} / {metrics['D90_um']:.1f} um"
        f" | relative span: {metrics['relative_span']:.3f} | retained mass: {metrics['total_mass_g']:.2f} g",
    ]
    if bal is not None:
        loss_flag = " [>5% Ph. Eur. 2.9.38 loss warning]" if bal["exceeds_loss_limit"] else ""
        lines.append(
            f"Initial mass: {bal['initial']:.2f} g | lost: {bal['lost']:.2f} g"
            f" | recovery: {bal['recovery_pct']:.1f} %{loss_flag}"
        )
    if flow:
        parts = []
        if "carr" in flow:
            parts.append(
                f"Carr {flow['carr']:.1f} % ({flow['carr_rating']}) | "
                f"Hausner {flow['hausner']:.3f} ({flow['hausner_rating']})"
            )
        if "aor" in flow:
            parts.append(f"angle of repose {flow['aor']:.1f} deg ({flow['aor_rating']})")
        if parts:
            lines.append("Flow: " + " | ".join(parts))
    if details:
        lines.append("Details: " + _details_text(details))
    return lines


def _png_with_metadata(fig, lines: list[str], title: str) -> bytes:
    """Appends a monospace metadata footer to a Matplotlib figure, embeds PNG tEXt tags, and closes fig."""
    safe_lines = [str(ln) for ln in (lines or [])]
    wrapped = [w for ln in safe_lines for w in (textwrap.wrap(ln, 150) or [""])]
    width, height = fig.get_size_inches()
    extra = 0.14 * max(len(wrapped), 1) + 0.12
    try:
        fig.set_size_inches(width, height + extra)
        fig.tight_layout(rect=(0.0, extra / (height + extra), 1.0, 1.0))
        if wrapped:
            fig.text(
                0.01,
                0.006,
                "\n".join(wrapped),
                fontsize=6.3,
                color="#444444",
                va="bottom",
                ha="left",
                family="monospace",
            )
        desc = " | ".join(safe_lines).encode("ascii", "replace").decode("ascii")
        buf = io.BytesIO()
        fig.savefig(
            buf,
            format="png",
            dpi=130,
            metadata={"Title": str(title), "Software": TOOL_VERSION, "Description": desc},
        )
        return buf.getvalue()
    finally:
        plt.close(fig)


def _chart_payload(
    title: str,
    filename: str,
    fig,
    lines: list[str],
    batch: str | None = None,
) -> tuple[dict, bytes]:
    """Serializes a Matplotlib figure with metadata footer to base64 JSON payload + raw PNG bytes."""
    raw = _png_with_metadata(fig, lines, title)
    return (
        {
            "title": title,
            "filename": filename,
            "batch": batch,
            "png": base64.b64encode(raw).decode("ascii"),
        },
        raw,
    )


def _zip_b64(files: dict[str, bytes]) -> str:
    """Bundles in-memory byte files into a compressed ZIP archive encoded as base64 ASCII."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in files.items():
            zf.writestr(name, data)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _style_compare_axes(ax) -> None:
    """Applies clean editorial styling (open top/right spines, subtle grid) to comparison plots."""
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color("#b9b8b2")
    ax.tick_params(colors=COMPARE_INK_SOFT, labelsize=9, length=3)
    ax.grid(True, which="major", color=COMPARE_GRID, linewidth=0.9)
    ax.grid(True, which="minor", color=COMPARE_GRID, linewidth=0.4, alpha=0.6)
    ax.set_axisbelow(True)
    ax.set_facecolor("#ffffff")


def _compare_fig_axes(
    title: str,
    subtitle: str,
    xlabel: str,
    ylabel: str,
    x_lo: float,
    x_hi: float,
    y_top: float,
    logx: bool = True,
):
    """Creates a formatted comparison Matplotlib figure and axes with safe log/linear bounds."""
    if not math.isfinite(y_top) or y_top <= 0.0:
        y_top = 1.0
    fig, ax = plt.subplots(figsize=(9.2, 5.0))
    fig.patch.set_facecolor("#ffffff")
    if logx:
        if not (math.isfinite(x_lo) and math.isfinite(x_hi)) or x_lo <= 0.0 or x_hi <= x_lo:
            plt.close(fig)
            raise ValueError(f"Invalid logarithmic x-axis bounds ({x_lo}, {x_hi}).")
        if x_lo < 1e-100 or x_hi > 1e100:
            plt.close(fig)
            raise ValueError("Logarithmic x-axis bounds exceed safe Matplotlib LogLocator range [1e-100, 1e100].")
        # Source: ISO 9276-1; Ph. Eur. 2.9.38 (logarithmic particle size abscissa)
        ax.set_xscale("log")
        ax.set_xlim(x_lo, x_hi)
    ax.set_ylim(0.0, y_top)
    ax.set_xlabel(xlabel, fontsize=10.5, color=COMPARE_INK_SOFT, labelpad=6)
    ax.set_ylabel(ylabel, fontsize=10.5, color=COMPARE_INK_SOFT, labelpad=6)
    fig.suptitle(title, x=0.012, y=0.985, ha="left", fontsize=14, fontweight="bold", color=COMPARE_INK)
    if subtitle:
        ax.set_title(subtitle, loc="left", fontsize=9, color=COMPARE_INK_SOFT, pad=8)
    _style_compare_axes(ax)
    return fig, ax


def _compare_x_range(batches: list[dict]) -> tuple[float, float]:
    """Computes safe common logarithmic x-axis limits spanning all compared batches."""
    positive = [x for b in batches for x in b["mesh"] if x > 0.0]
    if not positive:
        raise ValueError("No positive sieve mesh sizes available for comparison plot.")
    x_lo = min(50.0, min(positive) * 0.6)
    x_hi = max(2500.0, max(float(b["m"]["x_max_um"]) for b in batches) * 1.25)
    if not (math.isfinite(x_lo) and math.isfinite(x_hi)) or x_lo < 1e-100 or x_hi > 1e100:
        raise ValueError("Batch particle sizes exceed safe Matplotlib logarithmic plotting range.")
    return x_lo, x_hi


def _legend_label(b: dict) -> str:
    return _escape_mpl(f"{b['name']}  (D50 {b['m']['D50_um']:.0f} µm)")


def _corner_box(ax, lines: list[str], loc: str = "lower right") -> None:
    """Places a compact white callout box with key batch summary figures in an axes corner."""
    pos_map = {
        "lower right": (0.985, 0.03, "right", "bottom"),
        "upper right": (0.985, 0.97, "right", "top"),
        "mid right": (0.985, 0.84, "right", "top"),
        "upper left": (0.015, 0.97, "left", "top"),
        "lower left": (0.015, 0.03, "left", "bottom"),
    }
    x_pos, y_pos, ha, va = pos_map.get(loc, pos_map["lower right"])
    ax.text(
        x_pos,
        y_pos,
        _escape_mpl("\n".join(lines)),
        transform=ax.transAxes,
        ha=ha,
        va=va,
        multialignment="left",
        fontsize=8.2,
        color=COMPARE_INK,
        linespacing=1.45,
        zorder=10,
        family="DejaVu Sans",
        bbox=dict(
            boxstyle="round,pad=0.55,rounding_size=0.5",
            facecolor="#ffffff",
            edgecolor="#cfcec8",
            linewidth=0.9,
            alpha=0.95,
        ),
    )


def _key_lines(metrics: dict, bal: dict | None = None, flow: dict | None = None) -> list[str]:
    """Formats concise corner-box summary metrics (D10/D50/D90, Relative Span, Recovery, Flow)."""
    lines = [
        f"D10  {metrics['D10_um']:.0f} µm",
        f"D50  {metrics['D50_um']:.0f} µm",
        f"D90  {metrics['D90_um']:.0f} µm",
        f"Rel. span  {metrics['relative_span']:.2f}",
    ]
    if bal is not None:
        lines.append(f"Recovery  {bal['recovery_pct']:.1f} %")
    if flow:
        if "carr" in flow:
            lines.append(f"Carr  {flow['carr']:.1f} %  |  HR  {flow['hausner']:.2f}")
        if "aor" in flow:
            lines.append(f"AoR  {flow['aor']:.0f}°")
    return lines


def _single_with_box(plot_func, b: dict, loc: str):
    """Renders an individual batch sieve plot using its assigned color and key-metrics corner box."""
    fig = plot_func(b["df"], b["m"], plot_color=b["color"])
    _corner_box(fig.axes[0], _key_lines(b["m"], b["bal"], b["flow"]), loc)
    return fig


def _combined_q3(batches: list[dict]):
    """Plots cumulative undersize curves Q3 [%] for multiple batches with D50 median highlights."""
    x_lo, x_hi = _compare_x_range(batches)
    fig, ax = _compare_fig_axes(
        "Cumulative size distribution Q₃ - batch comparison",
        "Dots on the 50 % line mark each batch's D50",
        "Sieve aperture x [µm] (log scale)",
        "Cumulative undersize Q₃ [%]",
        x_lo,
        x_hi,
        105.0,
    )
    # Source: Ph. Eur. 2.9.38 / ISO 9276-1 — 50% cumulative undersize median line (D50)
    ax.axhline(50.0, color="#b9b8b2", linestyle=":", linewidth=1.0, zorder=1)
    for i, b in enumerate(batches):
        color = COMPARE_COLORS[i % len(COMPARE_COLORS)]
        mk = COMPARE_MARKERS[i % len(COMPARE_MARKERS)]
        d = b["df"][b["df"]["Mesh size [µm]"] > 0.0].sort_values("Mesh size [µm]")
        x = list(d["Mesh size [µm]"]) + [b["m"]["x_max_um"]]
        y = list(d["Q3 (undersize) [%]"]) + [100.0]
        ax.plot(
            x,
            y,
            color=color,
            marker=mk,
            markersize=5.5,
            markeredgecolor="#ffffff",
            markeredgewidth=1.0,
            linewidth=2.2,
            solid_capstyle="round",
            zorder=3 + i,
            label=_legend_label(b),
        )
        d50_val = float(b["m"]["D50_um"])
        if math.isfinite(d50_val) and d50_val > 0.0:
            ax.plot(
                [d50_val],
                [50.0],
                marker="o",
                markersize=9,
                markerfacecolor=color,
                markeredgecolor="#ffffff",
                markeredgewidth=2.0,
                zorder=20,
                linestyle="none",
            )
    leg = ax.legend(
        fontsize=8.5,
        loc="upper left",
        frameon=True,
        facecolor="#ffffff",
        edgecolor="#cfcec8",
        framealpha=0.95,
        borderpad=0.8,
        labelspacing=0.55,
        title="Batch",
        title_fontsize=8.5,
    )
    leg._legend_box.align = "left"
    if len(batches) == 1:
        _corner_box(ax, _key_lines(batches[0]["m"], batches[0]["bal"], batches[0]["flow"]), "lower right")
    return fig


def _class_labels(b: dict) -> list[str]:
    """Builds human-readable sieve class interval labels (ascending by lower aperture)."""
    d = b["df"].sort_values("Mesh size [µm]")
    lows = d["Mesh size [µm]"].to_numpy(dtype=float)
    ups = lows + d["Class width dx [µm]"].to_numpy(dtype=float)
    return [f"{lo:g}-{up:g}" if lo > 0.0 else f"<{up:g}" for lo, up in zip(lows, ups)]


def _combined_density(batches: list[dict], style: str = "grouped"):
    """
    Plots multi-batch particle-size distribution comparison in two switchable styles:
      - 'grouped': side-by-side bars of differential mass share dQ3 [%] per size class
                   (requires identical sieve stacks across batches; falls back to 'panels').
      - 'panels':  one shared-axis density histogram q3 [%/µm] panel per batch.
    """
    style = style if style in COMPARE_HIST_STYLES else "grouped"
    same_classes = len({tuple(b["mesh"]) for b in batches}) == 1
    if style == "grouped" and not same_classes:
        style = "panels"

    x_lo, x_hi = _compare_x_range(batches)
    q3_max = max(float(b["df"]["q3 [%/µm]"].max()) for b in batches)
    q3_top = q3_max * 1.25 if (math.isfinite(q3_max) and q3_max > 0.0) else 1.0

    def _edges(b: dict):
        d = b["df"].sort_values("Mesh size [µm]")
        lows = d["Mesh size [µm]"].to_numpy(dtype=float)
        ups = lows + d["Class width dx [µm]"].to_numpy(dtype=float)
        return np.maximum(lows, x_lo), ups, d["q3 [%/µm]"].to_numpy(dtype=float)

    if style == "grouped":
        labels = _class_labels(batches[0])
        n_classes = len(labels)
        n_batches = len(batches)
        width = 0.82 / max(n_batches, 1)
        raw_top = max(float(b["df"]["dQ3 [%]"].max()) for b in batches) if "dQ3 [%]" in batches[0]["df"] else 0.0
        top = raw_top * 1.2 if (math.isfinite(raw_top) and raw_top > 0.0) else 1.0
        # Source: ISO 9276-1, Section 4.1 — differential mass fraction dQ3 [%] per size class
        fig, ax = _compare_fig_axes(
            "Mass share per size class - batch comparison",
            "Bars side by side per sieve class (no overlap); share of the sample mass in each class",
            "Size class [µm]",
            "Mass share per class [%]",
            0.0,
            1.0,
            top,
            logx=False,
        )
        ax.grid(False, axis="x")
        for i, b in enumerate(batches):
            d = b["df"].sort_values("Mesh size [µm]")
            pos = np.arange(n_classes) - 0.41 + width * (i + 0.5)
            ax.bar(
                pos,
                d["dQ3 [%]"].to_numpy(dtype=float),
                width=width * 0.92,
                color=COMPARE_COLORS[i % len(COMPARE_COLORS)],
                edgecolor="#ffffff",
                linewidth=1.0,
                label=_legend_label(b),
                zorder=3,
            )
        ax.set_xticks(np.arange(n_classes))
        ax.set_xticklabels(labels, rotation=30 if n_classes > 6 else 0, ha="right" if n_classes > 6 else "center")
        ax.set_xlim(-0.6, n_classes - 0.4)
        ax.legend(
            fontsize=8.5,
            loc="upper right",
            frameon=True,
            facecolor="#ffffff",
            edgecolor="#cfcec8",
            framealpha=0.95,
            title="Batch",
            title_fontsize=8.5,
        )
        return fig

    # Source: ISO 9276-1, Eq. 5 — density distribution q3(x) = dQ3 / dx [%/µm] on shared log abscissa
    n_batches = len(batches)
    fig, axes = plt.subplots(n_batches, 1, figsize=(9.2, max(3.2, 1.9 * n_batches + 0.9)), sharex=True)
    axes = np.atleast_1d(axes)
    fig.patch.set_facecolor("#ffffff")
    fig.suptitle(
        "Density distribution q₃ - one panel per batch (same axes)",
        x=0.012,
        y=0.995,
        ha="left",
        fontsize=14,
        fontweight="bold",
        color=COMPARE_INK,
    )
    for i, (b, ax) in enumerate(zip(batches, axes)):
        lows, ups, vals = _edges(b)
        ax.set_xscale("log")
        ax.set_xlim(x_lo, x_hi)
        ax.set_ylim(0.0, q3_top)
        ax.bar(
            lows,
            vals,
            width=np.maximum(ups - lows, 0.0),
            align="edge",
            color=COMPARE_COLORS[i % len(COMPARE_COLORS)],
            edgecolor="#ffffff",
            linewidth=0.8,
            zorder=3,
        )
        d50_val = float(b["m"]["D50_um"])
        if math.isfinite(d50_val) and d50_val > 0.0:
            ax.axvline(d50_val, color=COMPARE_INK_SOFT, linestyle="--", linewidth=1.0, zorder=4)
        ax.text(
            0.01,
            0.9,
            _escape_mpl(f"{b['name']}  |  D50 {b['m']['D50_um']:.0f} µm"),
            transform=ax.transAxes,
            fontsize=9,
            fontweight="bold",
            color=COMPARE_INK,
            va="top",
        )
        _style_compare_axes(ax)
    axes[-1].set_xlabel("Particle size x [µm] (log scale)", fontsize=10.5, color=COMPARE_INK_SOFT)
    fig.supylabel("Density q₃ [%/µm]", fontsize=10.5, color=COMPARE_INK_SOFT)
    fig.tight_layout(rect=(0.0, 0.0, 1.0, 0.965))
    return fig


def _flow_chart(batches: list[dict]):
    """
    Plots multi-batch Carr's Index, Hausner Ratio, and Angle of Repose comparison bars
    with shaded Ph. Eur. 2.9.36 'Good or better' reference zones.
    """
    specs = [sp for sp in COMPARE_FLOW_SPECS if any(sp[0] in b["flow"] for b in batches)]
    if not specs:
        raise ValueError("No flowability metrics available to plot.")

    fig, axes = plt.subplots(1, len(specs), figsize=(4.2 * len(specs) + 1.0, 0.55 * len(batches) + 2.6))
    axes = np.atleast_1d(axes)
    fig.patch.set_facecolor("#ffffff")
    fig.suptitle(
        "Flowability comparison (Ph. Eur. 2.9.36)",
        x=0.012,
        y=0.985,
        ha="left",
        fontsize=14,
        fontweight="bold",
        color=COMPARE_INK,
    )
    names = [_escape_mpl(b["name"]) for b in batches]
    ypos = np.arange(len(batches))[::-1]
    for ax, (key, title, unit, good_limit) in zip(axes, specs):
        vals = [b["flow"].get(key) for b in batches]
        finite_vals = [float(v) for v in vals if v is not None and math.isfinite(float(v))]
        # Source: Ph. Eur. 2.9.36 — Hausner Ratio physical lower bound is 1.0; CI and AoR start at 0.0
        lo = 1.0 if key == "hausner" else 0.0
        raw_top = max(finite_vals + [good_limit]) * 1.25
        top = raw_top if (math.isfinite(raw_top) and raw_top > lo) else (lo + 1.0)
        ax.set_xlim(lo, top)
        # Source: Ph. Eur. 2.9.36 Tables 2.9.36.-1 & 2.9.36.-2 — Good-or-better shaded zone
        ax.axvspan(lo, good_limit, color="#1baf7a", alpha=0.10, zorder=1, linewidth=0)
        ax.set_ylim(-0.6, len(batches) - 0.4)
        ax.text(
            lo + (top - lo) * 0.01,
            0.985,
            "shaded = good flow or better",
            transform=ax.get_xaxis_transform(),
            fontsize=7.2,
            color=COMPARE_INK_SOFT,
            ha="left",
            va="top",
            zorder=5,
        )
        for i, (y_pos, val) in enumerate(zip(ypos, vals)):
            if val is None or not math.isfinite(float(val)):
                ax.text(lo + (top - lo) * 0.02, y_pos, "n/a", va="center", fontsize=8.5, color=COMPARE_INK_SOFT)
                continue
            fval = float(val)
            ax.barh(
                y_pos,
                max(fval - lo, 0.0),
                left=lo,
                height=0.62,
                color=COMPARE_COLORS[i % len(COMPARE_COLORS)],
                edgecolor="#ffffff",
                zorder=3,
            )
            ax.text(fval + (top - lo) * 0.015, y_pos, f"{fval:.2f}{unit}", va="center", fontsize=8.5, color=COMPARE_INK)
        ax.set_yticks(ypos)
        ax.set_yticklabels(names if ax is axes[0] else [], fontsize=9, color=COMPARE_INK)
        ax.set_title(f"{title} [{unit}]" if unit else title, loc="left", fontsize=10, color=COMPARE_INK_SOFT, pad=8)
        _style_compare_axes(ax)
        ax.grid(False, axis="y")
    fig.tight_layout(rect=(0.0, 0.0, 1.0, 0.94))
    return fig


# =============================================================================
# MODULE C3: INTERACTIVE GRAPH DATA PREPARATION, Q3 QUERIES & GRAPH EXPORT HELPERS
# Separation of concerns:
#   (1) scientific calculations stay in Modules B/C/C2 (unchanged),
#   (2) this module only *re-packages* their unrounded results as JSON graph data,
#   (3) rendering, styling, inspection and export happen in the browser (graphs.js).
# Visual settings never travel back into the calculations: the browser sends nothing
# but the ascending (x, Q3) grid it received when it asks for an interpolation query.
# =============================================================================

GRAPH_SCHEMA_VERSION = 1

# Matplotlib marker code -> Plotly.js marker symbol (same visual encoding as COMPARE_MARKERS)
PLOTLY_MARKER_SYMBOLS: dict[str, str] = {
    "o": "circle", "s": "square", "^": "triangle-up", "D": "diamond", "v": "triangle-down",
    "P": "cross", "X": "x", "h": "hexagon", "<": "triangle-left", ">": "triangle-right",
}

# Upper bound for grid points accepted by /api/graph_query (sieve stacks have << 100 stages)
MAX_QUERY_GRID_POINTS = 500

# Export resolution bounds for the PDF converter (DPI) and physical size (inch)
EXPORT_MIN_DPI = 36.0
EXPORT_MAX_DPI = 1200.0
EXPORT_MAX_INCH = 60.0

# Safe relative ZIP member names for customized graph bundles (no traversal, no absolute paths)
_ZIP_MEMBER_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_. ()+\-]{0,120}(/[A-Za-z0-9_][A-Za-z0-9_. ()+\-]{0,120}){0,3}$")


def _bracket_index_for_quantile(q_val: float, q_vals: list[float]) -> int | None:
    """
    Returns the index i of the bracketing interval [q_i, q_i+1] that interpolate_quantile()
    uses for q_val (identical search rule: first interval with q_l <= q <= q_u and q_u > q_l).
    Used only to *report* which two grid points were used; it does not compute the value.
    """
    for i in range(len(q_vals) - 1):
        q_l, q_u = q_vals[i], q_vals[i + 1]
        if q_l <= q_val <= q_u and q_u > q_l:
            return i
    return None


def interpolate_cumulative_at_size(
    x_target: float,
    q3_asc: list[float],
    x_asc: list[float],
    mode: str = "linear",
) -> tuple[float, bool, int]:
    """
    Forward counterpart of interpolate_quantile(): returns the cumulative undersize
    Q3(x_target) [%] on the ascending (x, Q3) grid, using the SAME interpolation
    convention as the selected quantile method:
      - 'linear': Q3 linear in x                      (Ph. Eur. 2.9.38 / ISO 9276-1)
      - 'log'   : Q3 linear in log10(x); falls back to linear in the pan interval
                  where the lower boundary is 0 µm (reported as fell_back=True),
                  exactly like interpolate_quantile().
    Never extrapolates: x_target must lie within [x_asc[0], x_asc[-1]] (pan .. x_max).

    Returns (q3_percent, fell_back_to_linear, bracket_index).
    """
    if not isinstance(mode, str) or mode not in {"linear", "log"}:
        raise ValueError(f"Interpolation mode must be 'linear' or 'log' (received {mode!r}).")
    x_val = _require_finite_float(x_target, "x_target")
    q_vals = _to_finite_float_list(q3_asc, "q3_asc")
    x_vals = _to_finite_float_list(x_asc, "x_asc")
    if len(q_vals) != len(x_vals) or len(q_vals) < 2:
        raise ValueError("q3_asc and x_asc must have equal length and contain at least 2 points.")
    for i in range(len(q_vals) - 1):
        # Source: ISO 9276-1 (Q3 non-decreasing; aperture grid strictly increasing)
        if q_vals[i] > q_vals[i + 1]:
            raise ValueError(
                f"q3_asc must be monotonically non-decreasing (found {q_vals[i]} followed by {q_vals[i + 1]})."
            )
        if x_vals[i] >= x_vals[i + 1]:
            raise ValueError(
                f"x_asc must be strictly increasing (found {x_vals[i]} followed by {x_vals[i + 1]})."
            )
    if not (x_vals[0] <= x_val <= x_vals[-1]):
        raise ValueError(
            f"Particle size {x_val:g} µm lies outside the supported range "
            f"[{x_vals[0]:g} µm, {x_vals[-1]:g} µm] (pan .. assumed x_max); no extrapolation is performed."
        )
    for i in range(len(x_vals) - 1):
        x_l, x_u = x_vals[i], x_vals[i + 1]
        if x_l <= x_val <= x_u:
            q_l, q_u = q_vals[i], q_vals[i + 1]
            if x_val == x_l:
                return float(q_l), False, i
            if x_val == x_u:
                return float(q_u), False, i
            if mode == "log":
                if x_l > 0.0:
                    # Source: ISO 9276-1 (logarithmic interpolation: Q3 linear in log10(x))
                    frac = (math.log10(x_val) - math.log10(x_l)) / (math.log10(x_u) - math.log10(x_l))
                    return float(q_l + frac * (q_u - q_l)), False, i
                # Same explicit fallback as interpolate_quantile(): lower boundary <= 0 µm (pan)
                frac = (x_val - x_l) / (x_u - x_l)
                return float(q_l + frac * (q_u - q_l)), True, i
            # Source: ISO 9276-1; Ph. Eur. 2.9.38 (linear interpolation formula)
            frac = (x_val - x_l) / (x_u - x_l)
            return float(q_l + frac * (q_u - q_l)), False, i
    raise ValueError(f"Cannot interpolate Q3 at x = {x_val:g} µm.")


def _ascending_q3_grid(df_sieve: pd.DataFrame, x_max_um: float) -> tuple[list[float], list[float]]:
    """
    Rebuilds the ascending (x, Q3) grid exactly as analyze_sieve_data() builds it:
    pan (0 µm, 0 %) ... coarsest sieve ... assumed x_max (100 %). Unrounded values.
    """
    mesh = [float(v) for v in df_sieve["Mesh size [µm]"]]
    q3 = [float(v) for v in df_sieve["Q3 (undersize) [%]"]]
    return list(reversed(mesh)) + [float(x_max_um)], list(reversed(q3)) + [100.0]


def build_sieve_graph_dataset(
    df_sieve: pd.DataFrame,
    metrics: dict,
    x_max_um: float,
    *,
    key: str,
    name: str,
    color: str,
    symbol: str = "circle",
) -> dict:
    """
    Serializes one analysed sieve dataset for the interactive graphs. All numbers are the
    unrounded floats produced by analyze_sieve_data() (df_sieve keeps unrounded values);
    D10/D50/D90 are re-evaluated with the unchanged interpolate_quantile() so the graph
    shows full precision (metrics[...] keeps its existing 4-decimal rounding for tables).
    """
    mode = str(metrics["interpolation_mode"])
    x_max_val = _require_finite_float(x_max_um, "x_max_um")
    x_asc, q3_asc = _ascending_q3_grid(df_sieve, x_max_val)
    labels_desc = [str(v) for v in df_sieve["Sieve"]]
    labels_asc = list(reversed(labels_desc))

    points: list[dict] = []
    last = len(x_asc) - 1
    for i, (x_val, q_val) in enumerate(zip(x_asc, q3_asc)):
        if i == last:
            kind, label = "upper", "Assumed upper boundary x_max (not a measured aperture)"
        elif i == 0 and x_val == PAN_MESH_UM:
            kind, label = "pan", "Collecting pan (0 µm): Q3 = 0 % by definition"
        else:
            kind, label = "measured", f"{labels_asc[i]} aperture (measured)"
        points.append({"x": x_val, "q3": q_val, "kind": kind, "label": label})

    classes: list[dict] = []
    n_rows = len(df_sieve)
    for pos in range(n_rows - 1, -1, -1):  # ascending by lower aperture (pan first)
        row = df_sieve.iloc[pos]
        lower = float(row["Mesh size [µm]"])
        width = float(row["Class width dx [µm]"])
        # Source: ISO 9276-1 (upper interval boundary = lower aperture + class width) — as plot_q3_density()
        upper = lower + width
        classes.append({
            "sieve": str(row["Sieve"]),
            "label": (f"{lower:g}–{upper:g} µm" if lower > 0.0 else f"0–{upper:g} µm (pan)"),
            "lower": lower,
            "upper": upper,
            "width": width,
            "midpoint": float(row["Midpoint [µm]"]),
            "retained_g": float(row["Retained mass [g]"]),
            "dq3_pct": float(row["dQ3 [%]"]),
            "q3_density": float(row["q3 [%/µm]"]),
            "is_pan": lower == PAN_MESH_UM,
            "upper_is_xmax": pos == 0,
        })

    quantiles: list[dict] = []
    for q_pct, q_name in ((10.0, "D10"), (50.0, "D50"), (90.0, "D90")):
        value, fell_back = interpolate_quantile(q_pct, q3_asc, x_asc, mode=mode)
        idx = _bracket_index_for_quantile(q_pct, q3_asc)
        bracket = None if idx is None else {
            "i": idx, "x_l": x_asc[idx], "q_l": q3_asc[idx], "x_u": x_asc[idx + 1], "q_u": q3_asc[idx + 1],
        }
        quantiles.append({
            "name": q_name, "q": q_pct, "value": value, "fallback": bool(fell_back),
            "mode": mode, "bracket": bracket,
        })

    signature = hashlib.sha256(
        json.dumps([x_asc, q3_asc, mode, x_max_val]).encode("utf-8")
    ).hexdigest()[:16]

    return {
        "key": str(key),
        "name": str(name),
        "color": str(color),
        "symbol": str(symbol),
        "interpolation_mode": mode,
        "interpolation_note": str(metrics.get("interpolation_note") or ""),
        "x_max_um": x_max_val,
        "total_mass_g": float(sum(float(v) for v in df_sieve["Retained mass [g]"])),
        "signature": signature,
        "points": points,
        "classes": classes,
        "quantiles": quantiles,
        "grid": {"x": x_asc, "q3": q3_asc},
        "summary": {
            "D10_um": metrics["D10_um"], "D50_um": metrics["D50_um"], "D90_um": metrics["D90_um"],
            "span_um": metrics["span_um"], "relative_span": metrics["relative_span"],
        },
    }


def _flow_metrics_unrounded(raw: dict[str, float]) -> dict:
    """
    Unrounded flowability values for the interactive flow chart, computed with the same
    validated inputs and the same formulas as analyze_carr_hausner() /
    analyze_angle_of_repose(); ratings come from the unchanged classify_* functions.
    """
    out: dict = {}
    if all(k in raw for k in ("powder_mass_g", "v0_ml", "vf_ml")):
        m_val, v0_val, vf_val = validate_carr_hausner_data(raw["powder_mass_g"], raw["v0_ml"], raw["vf_ml"])
        carr = ((v0_val - vf_val) / v0_val) * 100.0   # Source: Ph. Eur. 2.9.36 (CI = 100 (V0 - Vf) / V0)
        hausner = v0_val / vf_val                      # Source: Ph. Eur. 2.9.36 (HR = V0 / Vf)
        out["carr"] = {"value": carr, "rating": classify_carr_index(carr)}
        out["hausner"] = {"value": hausner, "rating": classify_hausner_ratio(hausner)}
        out["bulk"] = m_val / v0_val                   # Source: Ph. Eur. 2.9.34 (rho_bulk = m / V0)
        out["tapped"] = m_val / vf_val                 # Source: Ph. Eur. 2.9.34 (rho_tapped = m / Vf)
    if all(k in raw for k in ("aor_height_mm", "aor_diameter_mm")):
        valid = validate_angle_of_repose_data(
            raw["aor_height_mm"], raw["aor_diameter_mm"], base_height=raw.get("aor_base_height_mm", 0.0), unit="mm",
        )
        # Source: Ph. Eur. 2.9.36 (alpha = arctan(2 h / d) = atan2(h, d / 2))
        alpha = math.degrees(math.atan2(valid["cone_height"], valid["diameter"] / 2.0))
        out["aor"] = {"value": alpha, "rating": classify_angle_of_repose(alpha)}
    return out


def _graph_flow_specs() -> list[dict]:
    """Flow chart axis specs including the Ph. Eur. 2.9.36 'good or better' upper limits."""
    return [
        {"key": key, "title": title, "unit": unit, "good_limit": good, "lo": 1.0 if key == "hausner" else 0.0}
        for key, title, unit, good in COMPARE_FLOW_SPECS
    ]


def run_graph_query(inputs: dict) -> dict:
    """
    API adapter for `/api/graph_query` (interactive Q3 data querying & custom percentiles).
    Input: {"query": {"type": "size"|"percent", "value": number},
            "items": [{"key", "x": [...], "q3": [...], "mode": "linear"|"log"}]}
    'percent' -> particle size via the unchanged interpolate_quantile();
    'size'    -> Q3 via interpolate_cumulative_at_size() (same convention, no extrapolation).
    Errors are reported per item so one out-of-range batch does not hide the others.
    """
    query = inputs.get("query")
    if not isinstance(query, dict):
        raise ValueError("Missing 'query' object.")
    q_type = str(query.get("type", "")).strip().lower()
    if q_type not in ("size", "percent"):
        raise ValueError("Query type must be 'size' (x -> Q3) or 'percent' (Q3 -> x).")
    value = parse_finite_float(query.get("value"), "Query value")
    items = inputs.get("items")
    if not isinstance(items, list) or not items:
        raise ValueError("Missing 'items' (datasets to query).")
    if len(items) > 2 * MAX_BATCH_FILES:
        raise ValueError(f"At most {2 * MAX_BATCH_FILES} datasets can be queried at once.")

    results: list[dict] = []
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("Each query item must be an object.")
        key = str(item.get("key", ""))[:200]
        try:
            mode = str(item.get("mode", inputs.get("mode", "linear"))).strip().lower()
            x_list = _coerce_numeric_sequence(item.get("x"), "x")
            q_list = _coerce_numeric_sequence(item.get("q3"), "q3")
            if len(x_list) > MAX_QUERY_GRID_POINTS or len(q_list) > MAX_QUERY_GRID_POINTS:
                raise ValueError("Query grid is too large.")
            x_asc = _to_finite_float_list(x_list, "x")
            q_asc = _to_finite_float_list(q_list, "q3")
            if q_type == "percent":
                result, fell_back = interpolate_quantile(value, q_asc, x_asc, mode=mode)
                idx = _bracket_index_for_quantile(value, q_asc)
            else:
                result, fell_back, idx = interpolate_cumulative_at_size(value, q_asc, x_asc, mode=mode)
            if idx is None:
                raise ValueError("No bracketing interval found.")
            x_l, x_u, q_l, q_u = x_asc[idx], x_asc[idx + 1], q_asc[idx], q_asc[idx + 1]
            exact = (value in (q_l, q_u)) if q_type == "percent" else (value in (x_l, x_u))
            segment = "assumed_upper" if idx == len(x_asc) - 2 else ("pan" if x_l <= 0.0 else "measured")
            results.append({
                "key": key, "ok": True, "type": q_type, "input": value, "result": result,
                "x": result if q_type == "percent" else value,
                "q3": value if q_type == "percent" else result,
                "mode": mode, "fallback": bool(fell_back), "exact_knot": bool(exact), "segment": segment,
                "bracket": {"i": idx, "x_l": x_l, "q_l": q_l, "x_u": x_u, "q_u": q_u},
            })
        except (ValueError, TypeError, OverflowError) as exc:
            results.append({"key": key, "ok": False, "type": q_type, "input": value, "error": str(exc)})
    return {"ok": True, "results": results}


def _measured_apertures(x_asc: list[float]) -> list[float]:
    """Measured sieve apertures of an ascending (x, Q3) grid: without the pan (0 µm) and x_max."""
    return [v for v in x_asc[:-1] if v > PAN_MESH_UM]


def _parse_reference_item(item) -> dict:
    """Validates one {key, x, q3, mode} dataset of /api/graph_reference (same checks as /api/graph_query)."""
    if not isinstance(item, dict):
        raise ValueError("Each item must be an object.")
    key = str(item.get("key", ""))[:200]
    try:
        mode = str(item.get("mode", "linear")).strip().lower()
        if mode not in ("linear", "log"):
            raise ValueError(f"Interpolation mode must be 'linear' or 'log' (received {mode!r}).")
        x_list = _coerce_numeric_sequence(item.get("x"), "x")
        q_list = _coerce_numeric_sequence(item.get("q3"), "q3")
        if len(x_list) > MAX_QUERY_GRID_POINTS or len(q_list) > MAX_QUERY_GRID_POINTS:
            raise ValueError("Query grid is too large.")
        x_asc = _to_finite_float_list(x_list, "x")
        q_asc = _to_finite_float_list(q_list, "q3")
        if len(x_asc) != len(q_asc) or len(x_asc) < 3:
            raise ValueError("x and q3 must have equal length (at least pan, one sieve and x_max).")
        return {"key": key, "x": x_asc, "q3": q_asc, "mode": mode, "error": None}
    except (ValueError, TypeError, OverflowError) as exc:
        return {"key": key, "error": str(exc)}


def _reference_quantiles(ds: dict) -> dict[str, float]:
    """D10 / D50 / D90 [µm] of one dataset via the unchanged interpolate_quantile()."""
    out: dict[str, float] = {}
    for q_pct, q_name in ((10.0, "D10"), (50.0, "D50"), (90.0, "D90")):
        out[q_name], _fell_back = interpolate_quantile(q_pct, ds["q3"], ds["x"], mode=ds["mode"])
    return out


def run_graph_reference(inputs: dict) -> dict:
    """
    API adapter for `/api/graph_reference` (reference-batch comparison, Compare tab).
    Input: {"reference": key, "items": [{"key", "x": [...], "q3": [...], "mode": "linear"|"log"}]}
    (x, q3 = the ascending grids received with the graph data: pan 0 µm ... x_max).

    For every batch it returns, relative to the reference batch:
      - D10 / D50 / D90 via the unchanged interpolate_quantile() (each dataset's own mode),
        ΔDxx = Dxx(batch) − Dxx(reference) [µm] and the relative difference [% of the reference],
        plus Δspan (span = D90 − D10);
      - ΔQ3(x) = Q3_batch(x) − Q3_reference(x) [percentage points] at the union of the measured
        apertures of both batches, each Q3 from interpolate_cumulative_at_size() in that dataset's
        own mode. Only sizes inside both data ranges (≤ the smaller x_max) are used — no
        extrapolation. Points beyond a coarsest measured sieve (towards the assumed x_max) are
        flagged 'assumed'.
    Positive ΔQ3 = more mass below x = batch finer at that size; positive ΔD50 = batch coarser.
    Errors are reported per batch so one invalid dataset does not hide the others.
    """
    ref_key = str(inputs.get("reference", "")).strip()[:200]
    if not ref_key:
        raise ValueError("Missing 'reference' (key of the reference batch).")
    items = inputs.get("items")
    if not isinstance(items, list) or len(items) < 2:
        raise ValueError("A reference comparison needs at least two batches.")
    if len(items) > 2 * MAX_BATCH_FILES:
        raise ValueError(f"At most {2 * MAX_BATCH_FILES} datasets can be compared at once.")

    parsed = [_parse_reference_item(item) for item in items]
    ref = next((d for d in parsed if d["key"] == ref_key), None)
    if ref is None:
        raise ValueError(f"Reference batch {ref_key!r} is not among the datasets.")
    if ref["error"]:
        raise ValueError(f"Reference batch {ref_key!r}: {ref['error']}")
    try:
        ref_q = _reference_quantiles(ref)
    except (ValueError, TypeError, OverflowError) as exc:
        raise ValueError(f"Reference batch {ref_key!r}: {exc}") from exc
    ref_meas = set(_measured_apertures(ref["x"]))
    ref_coarsest = ref["x"][-2]

    results: list[dict] = []
    for ds in parsed:
        key = ds["key"]
        if ds["error"]:
            results.append({"key": key, "ok": False, "error": ds["error"]})
            continue
        is_ref = key == ref_key
        try:
            q_vals = ref_q if is_ref else _reference_quantiles(ds)
            quantiles: list[dict] = []
            for name in ("D10", "D50", "D90"):
                delta = q_vals[name] - ref_q[name]
                quantiles.append({
                    "name": name, "value": q_vals[name], "ref_value": ref_q[name], "delta_um": delta,
                    "delta_rel_pct": (delta / ref_q[name] * 100.0) if ref_q[name] > 0.0 else None,
                })
            span = q_vals["D90"] - q_vals["D10"]          # Source: USP <429> / ISO 9276-1 (span = D90 − D10)
            ref_span = ref_q["D90"] - ref_q["D10"]

            diff: list[dict] = []
            max_abs = None
            if not is_ref:
                meas = set(_measured_apertures(ds["x"]))
                upper = min(ds["x"][-1], ref["x"][-1])
                grid = sorted({v for v in meas | ref_meas if PAN_MESH_UM < v <= upper} | {upper})
                for x_val in grid:
                    q_b, fb_b, _ib = interpolate_cumulative_at_size(x_val, ds["q3"], ds["x"], mode=ds["mode"])
                    q_r, fb_r, _ir = interpolate_cumulative_at_size(x_val, ref["q3"], ref["x"], mode=ref["mode"])
                    in_b, in_r = x_val in meas, x_val in ref_meas
                    basis = "both" if (in_b and in_r) else ("batch" if in_b else ("reference" if in_r else "assumed"))
                    # Beyond a batch's coarsest measured sieve its Q3 comes from the assumed x_max closure
                    assumed = x_val > ds["x"][-2] or x_val > ref_coarsest
                    point = {
                        "x": x_val, "dq3": q_b - q_r, "q3": q_b, "q3_ref": q_r,
                        "basis": basis, "assumed": bool(assumed), "fallback": bool(fb_b or fb_r),
                    }
                    diff.append(point)
                    if not assumed and (max_abs is None or abs(point["dq3"]) > abs(max_abs["dq3"])):
                        max_abs = {"x": x_val, "dq3": point["dq3"]}
            results.append({
                "key": key, "ok": True, "is_reference": is_ref, "mode": ds["mode"],
                "quantiles": quantiles, "span_um": span, "delta_span_um": span - ref_span,
                "diff": diff, "max_abs": max_abs,
            })
        except (ValueError, TypeError, OverflowError) as exc:
            results.append({"key": key, "ok": False, "error": str(exc)})
    return {"ok": True, "reference": ref_key, "results": results}


def _pdf_from_png(png_bytes: bytes, dpi: float) -> bytes:
    """Raster PDF fallback via Pillow (bundled with Matplotlib); page size = pixels / dpi."""
    from PIL import Image  # Matplotlib hard dependency (always present when Matplotlib is)
    with Image.open(io.BytesIO(png_bytes)) as img:
        img.load()
        if img.mode in ("RGBA", "LA", "P"):
            rgba = img.convert("RGBA")
            background = Image.new("RGB", rgba.size, (255, 255, 255))
            background.paste(rgba, mask=rgba.split()[-1])
            rgb = background
        else:
            rgb = img.convert("RGB")
        out = io.BytesIO()
        rgb.save(out, format="PDF", resolution=float(dpi))
        return out.getvalue()


def run_export_pdf(inputs: dict) -> dict:
    """
    API adapter for `/api/export_pdf`. Converts a customized interactive graph to PDF:
      1. vector PDF from the client-generated SVG via cairosvg (optional dependency), else
      2. vector PDF via svglib + reportlab (optional dependency), else
      3. raster PDF from the client-generated high-resolution PNG via Pillow.
    The method actually used is reported back to the user. Never modifies data.
    """
    dpi = parse_finite_float(inputs.get("dpi", 300), "Export resolution [dpi]")
    if not (EXPORT_MIN_DPI <= dpi <= EXPORT_MAX_DPI):
        raise ValueError(f"Export resolution must be between {EXPORT_MIN_DPI:g} and {EXPORT_MAX_DPI:g} dpi.")
    svg = inputs.get("svg")
    png_b64 = inputs.get("png")
    want_vector = inputs.get("vector", True) is not False
    notes: list[str] = []

    if want_vector and isinstance(svg, str) and svg.strip():
        svg_bytes = svg.encode("utf-8")
        try:
            import cairosvg  # type: ignore[import-not-found]
            pdf = cairosvg.svg2pdf(bytestring=svg_bytes)
            return {"ok": True, "pdf": base64.b64encode(pdf).decode("ascii"), "vector": True, "method": "cairosvg (vector)"}
        except ImportError:
            notes.append("cairosvg not installed")
        except Exception as exc:  # noqa: BLE001 - optional converter failure falls through to next method
            notes.append(f"cairosvg failed ({exc})")
        try:
            from svglib.svglib import svg2rlg  # type: ignore[import-not-found]
            from reportlab.graphics import renderPDF  # type: ignore[import-not-found]
            drawing = svg2rlg(io.BytesIO(svg_bytes))
            if drawing is None:
                raise ValueError("svglib could not parse the SVG")
            pdf = renderPDF.drawToString(drawing)
            return {"ok": True, "pdf": base64.b64encode(pdf).decode("ascii"), "vector": True, "method": "svglib/reportlab (vector)"}
        except ImportError:
            notes.append("svglib/reportlab not installed")
        except Exception as exc:  # noqa: BLE001
            notes.append(f"svglib failed ({exc})")

    if not isinstance(png_b64, str) or not png_b64.strip():
        raise ValueError("No vector converter available and no PNG fallback image supplied.")
    try:
        png_bytes = base64.b64decode(png_b64, validate=True)
    except (ValueError, TypeError) as exc:
        raise ValueError("PNG fallback image is not valid base64.") from exc
    pdf = _pdf_from_png(png_bytes, dpi)
    method = f"Pillow (raster, {dpi:g} dpi)"
    if notes:
        method += " — vector converter unavailable: " + "; ".join(notes)
    return {"ok": True, "pdf": base64.b64encode(pdf).decode("ascii"), "vector": False, "method": method}


def run_zip_bundle(inputs: dict) -> dict:
    """
    API adapter for `/api/zip_bundle`. Merges an existing report ZIP (as produced by
    /api/sieve_report or /api/compare, base64) with client-rendered customized graph files
    (PNG/SVG/JSON) under safe relative member names. Existing members are kept unchanged.
    """
    files: dict[str, bytes] = {}
    base = inputs.get("base_zip")
    if isinstance(base, str) and base.strip():
        try:
            raw = base64.b64decode(base, validate=True)
            with zipfile.ZipFile(io.BytesIO(raw)) as zf:
                for info in zf.infolist():
                    if info.is_dir():
                        continue
                    files[info.filename] = zf.read(info)
        except (ValueError, zipfile.BadZipFile) as exc:
            raise ValueError(f"Base ZIP archive is invalid: {exc}") from exc

    extra = inputs.get("files")
    if not isinstance(extra, list):
        raise ValueError("'files' must be a list of {name, b64 | text} objects.")
    for item in extra:
        if not isinstance(item, dict):
            raise ValueError("Each file entry must be an object.")
        name = str(item.get("name", ""))
        if not _ZIP_MEMBER_RE.match(name) or ".." in name:
            raise ValueError(f"Unsafe or invalid file name in bundle: {name!r}.")
        if isinstance(item.get("b64"), str):
            try:
                data = base64.b64decode(item["b64"], validate=True)
            except (ValueError, TypeError) as exc:
                raise ValueError(f"{name}: invalid base64 content.") from exc
        elif isinstance(item.get("text"), str):
            data = item["text"].encode("utf-8")
        else:
            raise ValueError(f"{name}: missing content.")
        files[name] = data

    zip_name = _safe_filename(str(inputs.get("zip_name") or f"graphs_{datetime.now():%Y%m%d_%H%M}"))
    if not zip_name.lower().endswith(".zip"):
        zip_name += ".zip"
    return {"ok": True, "zip": _zip_b64(files), "zip_name": zip_name}


# =============================================================================
# MODULE D: SELF-CONTAINED EMBEDDED WEB UI & LOCAL OFFLINE HTTP SERVER
# Serves an offline laboratory web dashboard over 127.0.0.1 with dynamic
# relative media/ experiment guides and strict anti-crash input validation.
# =============================================================================

# =============================================================================
# EMBEDDED WEB ASSETS (100% OFFLINE — ZERO EXTERNAL URLs OR CDNs)
# =============================================================================

HTML_INDEX: str = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Group 5 — Powder Characterization Tool</title>
  <link rel="stylesheet" href="/style.css">
  <link rel="stylesheet" href="/graphs.css">
</head>
<body>
  <header class="app-header">
    <div class="header-inner">
      <div class="header-brand">
        <h1>Group 5 &mdash; Powder Characterization Tool</h1>
        <p class="subtitle">Statistics &amp; DoE &middot; HHU D&uuml;sseldorf &middot; Ph. Eur. 2.9.16 / 2.9.34 / 2.9.36 / 2.9.38 &amp; ISO 9276-1</p>
      </div>
      <div class="header-actions">
        <span class="status-pill" aria-label="Application status">
          <span class="status-dot" aria-hidden="true"></span>
          Offline Local Mode
        </span>
        <button type="button" id="btn-quit" class="btn btn-danger-outline">Quit Server</button>
      </div>
    </div>
  </header>

  <main class="container">
    <nav class="tab-bar" role="tablist" aria-label="Powder characterization modules">
      <button type="button" class="tab-btn active" role="tab" id="tab-btn-sieve" aria-selected="true" aria-controls="panel-sieve" data-tab="sieve">
        Sieve Analysis
      </button>
      <button type="button" class="tab-btn" role="tab" id="tab-btn-carr" aria-selected="false" aria-controls="panel-carr" data-tab="carr">
        Carr &amp; Hausner
      </button>
      <button type="button" class="tab-btn" role="tab" id="tab-btn-angle" aria-selected="false" aria-controls="panel-angle" data-tab="angle">
        Angle of Repose
      </button>
      <button type="button" class="tab-btn" role="tab" id="tab-btn-flow" aria-selected="false" aria-controls="panel-flow" data-tab="flow">
        Orifice Flow Rate
      </button>
      <button type="button" class="tab-btn" role="tab" id="tab-btn-batch" aria-selected="false" aria-controls="panel-batch" data-tab="batch">
        Batch Flowability CSV
      </button>
      <button type="button" class="tab-btn" role="tab" id="tab-btn-compare" aria-selected="false" aria-controls="panel-compare" data-tab="compare">
        Sieve Comparison
      </button>
    </nav>

    <!-- =================================================================== -->
    <!-- TAB 1: SIEVE ANALYSIS (Ph. Eur. 2.9.38 / ISO 9276-1)                -->
    <!-- =================================================================== -->
    <section id="panel-sieve" class="tab-panel active" role="tabpanel" aria-labelledby="tab-btn-sieve">
      <div class="card">
        <div class="card-header">
          <div>
            <h2>Particle Size Distribution by Sieving</h2>
            <p class="card-desc">Enter sieve weights from largest mesh aperture (top sieve) down to the pan (0 &micro;m), or import a CSV file.</p>
          </div>
        </div>

        <div id="error-sieve" class="alert alert-error hidden" role="alert"></div>

        <div class="toolbar">
          <label class="btn btn-secondary file-label">
            Upload Sieve CSV
            <input type="file" id="sieve-csv-input" accept=".csv,text/csv" hidden>
          </label>
          <button type="button" id="btn-load-pd01" class="btn btn-secondary">Load PD01 Sample</button>
          <button type="button" id="btn-load-ref" class="btn btn-secondary">Load Reference Sample</button>
          <button type="button" id="btn-add-sieve-row" class="btn btn-accent-outline">+ Add Sieve Row</button>
        </div>

        <div class="form-grid form-grid-2">
          <div class="form-field">
            <label for="sieve-xmax">Upper Size Limit x<sub>max</sub> [&micro;m]</label>
            <input type="text" id="sieve-xmax" inputmode="decimal" value="2000" placeholder="e.g. 2000">
            <span class="field-hint">Assumed upper bound above top sieve (must exceed largest mesh size).</span>
          </div>
          <div class="form-field">
            <label for="sieve-interp">Quantile Interpolation Mode</label>
            <select id="sieve-interp">
              <option value="linear" selected>Linear (Ph. Eur. 2.9.38)</option>
              <option value="log">Logarithmic (ISO 9276-1)</option>
            </select>
            <span class="field-hint">Interpolation applied on cumulative undersize curve Q<sub>3</sub>(x).</span>
          </div>
        </div>

        <div class="table-scroll">
          <table class="data-table editable-table" id="sieve-input-table">
            <thead>
              <tr>
                <th>Stage</th>
                <th>Mesh Size [&micro;m]</th>
                <th>Empty Sieve [g]</th>
                <th>Sieve + Residue [g]</th>
                <th class="col-action">Action</th>
              </tr>
            </thead>
            <tbody id="sieve-tbody"></tbody>
          </table>
        </div>

        <div class="action-bar">
          <button type="button" id="btn-calc-sieve" class="btn btn-primary">Calculate Sieve Analysis</button>
        </div>
      </div>

      <div class="card">
        <h3>Report Options <span class="opt-tag">optional</span></h3>
        <div class="form-grid form-grid-2">
          <div class="form-field">
            <label for="sieve-initial">Initial Sample Mass [g]</label>
            <input type="text" id="sieve-initial" inputmode="decimal" placeholder="e.g. 100.0">
            <span class="field-hint">Enables powder retained vs. lost balance and Ph. Eur. 2.9.38 (&le; 5% loss) check.</span>
          </div>
        </div>
        <details class="opt-details">
          <summary>Formulation details (only added to exports if filled in)</summary>
          <div class="form-grid form-grid-3" style="margin-top:10px">
            <div class="form-field">
              <label for="sieve-f-name">Formulation</label>
              <input type="text" id="sieve-f-name">
            </div>
            <div class="form-field">
              <label for="sieve-f-batch">Batch ID</label>
              <input type="text" id="sieve-f-batch">
            </div>
            <div class="form-field">
              <label for="sieve-f-binder">Binder / excipients</label>
              <input type="text" id="sieve-f-binder">
            </div>
            <div class="form-field">
              <label for="sieve-f-ls">L/S ratio</label>
              <input type="text" id="sieve-f-ls">
            </div>
            <div class="form-field">
              <label for="sieve-f-notes">Notes</label>
              <input type="text" id="sieve-f-notes">
            </div>
          </div>
        </details>
        <div id="sieve-limits-slot"></div>
      </div>

      <div id="results-sieve" class="results-block hidden">
        <div id="sieve-interp-note" class="alert alert-info hidden" role="status"></div>

        <div class="kpi-grid kpi-grid-6">
          <div class="kpi-card">
            <span class="kpi-label">D10 [&micro;m]</span>
            <span class="kpi-value" id="sieve-ans-d10">&mdash;</span>
          </div>
          <div class="kpi-card kpi-highlight">
            <span class="kpi-label">D50 (Median) [&micro;m]</span>
            <span class="kpi-value" id="sieve-ans-d50">&mdash;</span>
          </div>
          <div class="kpi-card">
            <span class="kpi-label">D90 [&micro;m]</span>
            <span class="kpi-value" id="sieve-ans-d90">&mdash;</span>
          </div>
          <div class="kpi-card">
            <span class="kpi-label">Span (D90 &minus; D10) [&micro;m]</span>
            <span class="kpi-value" id="sieve-ans-span">&mdash;</span>
          </div>
          <div class="kpi-card">
            <span class="kpi-label">Relative Span [&minus;]</span>
            <span class="kpi-value" id="sieve-ans-relspan">&mdash;</span>
          </div>
          <div class="kpi-card">
            <span class="kpi-label">Total Retained Mass [g]</span>
            <span class="kpi-value" id="sieve-ans-mass">&mdash;</span>
          </div>
        </div>

        <div class="charts-grid" id="sieve-charts">
          <div class="card chart-card">
            <h3>Cumulative Undersize Distribution Q<sub>3</sub></h3>
            <img id="sieve-chart-q3" class="chart-img" alt="Cumulative undersize particle size distribution Q3 plot">
            <div id="sieve-graph-q3" class="g5g-slot hidden"></div>
          </div>
          <div class="card chart-card">
            <h3>Density Size Distribution q<sub>3</sub></h3>
            <img id="sieve-chart-density" class="chart-img" alt="Density particle size distribution q3 histogram">
            <div id="sieve-graph-density" class="g5g-slot hidden"></div>
          </div>
        </div>

        <div id="sieve-extras" class="hidden"></div>

        <div class="card">
          <h3 id="sieve-summary-title">Sieve Analysis Summary Table</h3>
          <div class="table-scroll">
            <table class="data-table" id="sieve-summary-table">
              <thead id="sieve-summary-head"></thead>
              <tbody id="sieve-summary-body"></tbody>
            </table>
          </div>
        </div>
      </div>

      <details class="card media-card" open>
        <summary class="media-summary">Experiment Guide &mdash; Analytical Sieving</summary>
        <div class="media-body" id="media-slot-sieve">
          <p class="media-empty">Loading experiment media&hellip;</p>
        </div>
      </details>
    </section>

    <!-- =================================================================== -->
    <!-- TAB 2: CARR'S INDEX & HAUSNER RATIO (Ph. Eur. 2.9.34 / 2.9.36)      -->
    <!-- =================================================================== -->
    <section id="panel-carr" class="tab-panel" role="tabpanel" aria-labelledby="tab-btn-carr">
      <div class="card">
        <div class="card-header">
          <div>
            <h2>Bulk / Tapped Density, Carr&rsquo;s Index &amp; Hausner Ratio</h2>
            <p class="card-desc">Evaluates powder compressibility and flowability according to Ph. Eur. 2.9.34 and Ph. Eur. 2.9.36 Table 2.9.36.-2.</p>
          </div>
        </div>

        <div id="error-carr" class="alert alert-error hidden" role="alert"></div>

        <div class="form-grid form-grid-3">
          <div class="form-field">
            <label for="carr-mass">Powder Mass m [g]</label>
            <input type="text" id="carr-mass" inputmode="decimal" placeholder="e.g. 100.4">
          </div>
          <div class="form-field">
            <label for="carr-v0">Poured Volume V<sub>0</sub> [mL]</label>
            <input type="text" id="carr-v0" inputmode="decimal" placeholder="e.g. 143.0">
          </div>
          <div class="form-field">
            <label for="carr-vf">Tapped Volume V<sub>f</sub> [mL]</label>
            <input type="text" id="carr-vf" inputmode="decimal" placeholder="e.g. 121.0">
          </div>
        </div>

        <div class="action-bar">
          <button type="button" id="btn-calc-carr" class="btn btn-primary">Calculate</button>
          <button type="button" id="btn-example-carr" class="btn btn-secondary">Load Example</button>
        </div>
      </div>

      <div id="results-carr" class="results-block hidden">
        <div class="kpi-grid kpi-grid-3">
          <div class="kpi-card">
            <span class="kpi-label">Bulk Density &rho;<sub>bulk</sub> [g/mL]</span>
            <span class="kpi-value" id="carr-ans-bulk">&mdash;</span>
          </div>
          <div class="kpi-card">
            <span class="kpi-label">Tapped Density &rho;<sub>tapped</sub> [g/mL]</span>
            <span class="kpi-value" id="carr-ans-tapped">&mdash;</span>
          </div>
          <div class="kpi-card kpi-highlight">
            <span class="kpi-label">Carr&rsquo;s Index CI [%]</span>
            <span class="kpi-value" id="carr-ans-ci">&mdash;</span>
          </div>
          <div class="kpi-card kpi-highlight">
            <span class="kpi-label">Hausner Ratio HR [&minus;]</span>
            <span class="kpi-value" id="carr-ans-hr">&mdash;</span>
          </div>
          <div class="kpi-card">
            <span class="kpi-label">CI Rating (Ph. Eur. 2.9.36)</span>
            <span class="kpi-badge-wrap" id="carr-ans-ci-rating">&mdash;</span>
          </div>
          <div class="kpi-card">
            <span class="kpi-label">HR Rating (Ph. Eur. 2.9.36)</span>
            <span class="kpi-badge-wrap" id="carr-ans-hr-rating">&mdash;</span>
          </div>
        </div>
      </div>

      <div class="card ref-card">
        <h3>Reference: Ph. Eur. 2.9.36 &mdash; Table 2.9.36.-2 (Scale of Flowability)</h3>
        <div class="table-scroll">
          <table class="data-table ref-table">
            <thead>
              <tr>
                <th>Flow Character</th>
                <th>Compressibility Index (CI) [%]</th>
                <th>Hausner Ratio (HR) [&minus;]</th>
              </tr>
            </thead>
            <tbody>
              <tr><td><span class="badge badge-good">Excellent</span></td><td>&le; 10 (1&ndash;10)</td><td>1.00&ndash;1.11</td></tr>
              <tr><td><span class="badge badge-good">Good</span></td><td>11&ndash;15</td><td>1.12&ndash;1.18</td></tr>
              <tr><td><span class="badge badge-warn">Fair</span></td><td>16&ndash;20</td><td>1.19&ndash;1.25</td></tr>
              <tr><td><span class="badge badge-warn">Passable</span></td><td>21&ndash;25</td><td>1.26&ndash;1.34</td></tr>
              <tr><td><span class="badge badge-poor">Poor</span></td><td>26&ndash;31</td><td>1.35&ndash;1.45</td></tr>
              <tr><td><span class="badge badge-poor">Very poor</span></td><td>32&ndash;37</td><td>1.46&ndash;1.59</td></tr>
              <tr><td><span class="badge badge-poor">Very, very poor</span></td><td>&gt; 38 (&gt; 37)</td><td>&gt; 1.60 (&gt; 1.59)</td></tr>
            </tbody>
          </table>
        </div>
      </div>

      <details class="card media-card" open>
        <summary class="media-summary">Experiment Guide &mdash; Bulk &amp; Tapped Density</summary>
        <div class="media-body" id="media-slot-carr">
          <p class="media-empty">Loading experiment media&hellip;</p>
        </div>
      </details>
    </section>

    <!-- =================================================================== -->
    <!-- TAB 3: ANGLE OF REPOSE (Ph. Eur. 2.9.36 Table 2.9.36.-1)            -->
    <!-- =================================================================== -->
    <section id="panel-angle" class="tab-panel" role="tabpanel" aria-labelledby="tab-btn-angle">
      <div class="card">
        <div class="card-header">
          <div>
            <h2>Angle of Repose</h2>
            <p class="card-desc">Computes effective cone height h<sub>cone</sub> = h<sub>total</sub> &minus; h<sub>base</sub> and &alpha; = arctan(2 &middot; h<sub>cone</sub> / d) per Ph. Eur. 2.9.36.</p>
          </div>
        </div>

        <div id="error-angle" class="alert alert-error hidden" role="alert"></div>

        <div class="form-grid form-grid-4">
          <div class="form-field">
            <label for="angle-unit">Length Unit</label>
            <select id="angle-unit">
              <option value="cm" selected>Centimeters (cm)</option>
              <option value="mm">Millimeters (mm)</option>
            </select>
          </div>
          <div class="form-field">
            <label for="angle-htotal">Total Height h<sub>total</sub> [<span class="angle-unit-lbl">cm</span>]</label>
            <input type="text" id="angle-htotal" inputmode="decimal" placeholder="e.g. 5.4">
          </div>
          <div class="form-field">
            <label for="angle-hbase">Pedestal Base Height h<sub>base</sub> [<span class="angle-unit-lbl">cm</span>]</label>
            <input type="text" id="angle-hbase" inputmode="decimal" value="0" placeholder="0">
          </div>
          <div class="form-field">
            <label for="angle-diameter">Base Diameter d [<span class="angle-unit-lbl">cm</span>]</label>
            <input type="text" id="angle-diameter" inputmode="decimal" placeholder="e.g. 10.0">
          </div>
        </div>

        <div class="action-bar">
          <button type="button" id="btn-calc-angle" class="btn btn-primary">Calculate</button>
          <button type="button" id="btn-example-angle" class="btn btn-secondary">Load Example</button>
        </div>
      </div>

      <div id="results-angle" class="results-block hidden">
        <div class="kpi-grid kpi-grid-3">
          <div class="kpi-card">
            <span class="kpi-label">Effective Cone Height h<sub>cone</sub></span>
            <span class="kpi-value" id="angle-ans-hcone">&mdash;</span>
          </div>
          <div class="kpi-card kpi-highlight">
            <span class="kpi-label">Angle of Repose &alpha; [&deg;]</span>
            <span class="kpi-value" id="angle-ans-deg">&mdash;</span>
          </div>
          <div class="kpi-card">
            <span class="kpi-label">Flow Property (Table 2.9.36.-1)</span>
            <span class="kpi-badge-wrap" id="angle-ans-rating">&mdash;</span>
          </div>
        </div>
      </div>

      <div class="card ref-card">
        <h3>Reference: Ph. Eur. 2.9.36 &mdash; Table 2.9.36.-1 (Flow Properties &amp; Angle of Repose)</h3>
        <div class="table-scroll">
          <table class="data-table ref-table">
            <thead>
              <tr>
                <th>Flow Property</th>
                <th>Angle of Repose &alpha; [&deg;]</th>
              </tr>
            </thead>
            <tbody>
              <tr><td><span class="badge badge-good">Excellent</span></td><td>25&ndash;30 (&le; 30)</td></tr>
              <tr><td><span class="badge badge-good">Good</span></td><td>31&ndash;35</td></tr>
              <tr><td><span class="badge badge-warn">Fair (aid not needed)</span></td><td>36&ndash;40</td></tr>
              <tr><td><span class="badge badge-warn">Passable (may hang up)</span></td><td>41&ndash;45</td></tr>
              <tr><td><span class="badge badge-poor">Poor (must agitate, vibrate)</span></td><td>46&ndash;55</td></tr>
              <tr><td><span class="badge badge-poor">Very poor</span></td><td>56&ndash;65</td></tr>
              <tr><td><span class="badge badge-poor">Very, very poor</span></td><td>&gt; 66 (&gt; 65)</td></tr>
            </tbody>
          </table>
        </div>
      </div>

      <details class="card media-card" open>
        <summary class="media-summary">Experiment Guide &mdash; Angle of Repose</summary>
        <div class="media-body" id="media-slot-angle">
          <p class="media-empty">Loading experiment media&hellip;</p>
        </div>
      </details>
    </section>

    <!-- =================================================================== -->
    <!-- TAB 4: ORIFICE FLOW RATE (Ph. Eur. 2.9.16 / 2.9.36)                 -->
    <!-- =================================================================== -->
    <section id="panel-flow" class="tab-panel" role="tabpanel" aria-labelledby="tab-btn-flow">
      <div class="card">
        <div class="card-header">
          <div>
            <h2>Flow Rate Through an Orifice</h2>
            <p class="card-desc">Computes mass flow rate (g/s) and standardized flow time per 100 g (s/100g) according to Ph. Eur. 2.9.16 and 2.9.36.</p>
          </div>
        </div>

        <div id="error-flow" class="alert alert-error hidden" role="alert"></div>

        <div class="form-grid form-grid-3">
          <div class="form-field">
            <label for="flow-method">Measurement Method</label>
            <select id="flow-method">
              <option value="fixed_mass" selected>Fixed Mass (100 g) &mdash; measure time t</option>
              <option value="fixed_time">Fixed Time (10 s) &mdash; measure mass m</option>
              <option value="custom">Custom (enter both m &amp; t)</option>
            </select>
          </div>
          <div class="form-field hidden" id="flow-mass-group">
            <label for="flow-mass">Powder Mass m [g]</label>
            <input type="text" id="flow-mass" inputmode="decimal" placeholder="e.g. 85.0">
            <span class="field-hint" id="flow-mass-hint">Mass flowing through the orifice.</span>
          </div>
          <div class="form-field" id="flow-time-group">
            <label for="flow-time">Flow Time t [s]</label>
            <input type="text" id="flow-time" inputmode="decimal" placeholder="e.g. 12.4">
            <span class="field-hint" id="flow-time-hint">Fixed test mass = 100.0 g (Ph. Eur. 2.9.16).</span>
          </div>
        </div>

        <div class="action-bar">
          <button type="button" id="btn-calc-flow" class="btn btn-primary">Calculate</button>
          <button type="button" id="btn-example-flow" class="btn btn-secondary">Load Example</button>
        </div>
      </div>

      <div id="results-flow" class="results-block hidden">
        <div class="kpi-grid kpi-grid-4">
          <div class="kpi-card kpi-highlight">
            <span class="kpi-label">Flow Rate [g/s]</span>
            <span class="kpi-value" id="flow-ans-rate">&mdash;</span>
          </div>
          <div class="kpi-card kpi-highlight">
            <span class="kpi-label">Flow Time per 100 g [s/100g]</span>
            <span class="kpi-value" id="flow-ans-t100">&mdash;</span>
          </div>
          <div class="kpi-card">
            <span class="kpi-label">Mass Used [g]</span>
            <span class="kpi-value" id="flow-ans-mass">&mdash;</span>
          </div>
          <div class="kpi-card">
            <span class="kpi-label">Time Used [s]</span>
            <span class="kpi-value" id="flow-ans-time">&mdash;</span>
          </div>
        </div>
      </div>

      <details class="card media-card" open>
        <summary class="media-summary">Experiment Guide &mdash; Flow Through an Orifice</summary>
        <div class="media-body" id="media-slot-flow">
          <p class="media-empty">Loading experiment media&hellip;</p>
        </div>
      </details>
    </section>

    <!-- =================================================================== -->
    <!-- TAB 5: BATCH FLOWABILITY CSV                                        -->
    <!-- =================================================================== -->
    <section id="panel-batch" class="tab-panel" role="tabpanel" aria-labelledby="tab-btn-batch">
      <div class="card">
        <div class="card-header">
          <div>
            <h2>Batch Flowability CSV Analyzer</h2>
            <p class="card-desc">Upload a multi-run flowability CSV or load the embedded HHU course dataset for automated per-run and grouped Mean &plusmn; SD analysis.</p>
          </div>
        </div>

        <div id="error-batch" class="alert alert-error hidden" role="alert"></div>

        <div class="toolbar">
          <label class="btn btn-secondary file-label">
            Upload Batch CSV
            <input type="file" id="batch-csv-input" accept=".csv,text/csv" hidden>
          </label>
          <button type="button" id="btn-load-course-csv" class="btn btn-secondary">Load Course Dataset</button>
          <button type="button" id="btn-analyze-batch" class="btn btn-primary">Analyze Batch CSV</button>
        </div>

        <div class="form-field">
          <label for="batch-csv-text">CSV Content Preview / Input</label>
          <textarea id="batch-csv-text" rows="7" spellcheck="false" placeholder="sample_code,group_run,mass_g,v0_ml,vt_ml,total_height_mm,h_base_mm,diameter_mm"></textarea>
          <span class="field-hint">Upload a .csv file, click &ldquo;Load Course Dataset&rdquo;, or paste CSV rows directly.</span>
        </div>
      </div>

      <div id="results-batch" class="results-block hidden">
        <div class="kpi-grid kpi-grid-2">
          <div class="kpi-card kpi-highlight">
            <span class="kpi-label">Total Runs Analyzed</span>
            <span class="kpi-value" id="batch-ans-runs">&mdash;</span>
          </div>
          <div class="kpi-card kpi-highlight">
            <span class="kpi-label">Unique Formulations</span>
            <span class="kpi-value" id="batch-ans-formulations">&mdash;</span>
          </div>
        </div>

        <div class="card">
          <h3>Grouped Formulation Summary (Mean &plusmn; SD)</h3>
          <div class="table-scroll">
            <table class="data-table" id="batch-summary-table">
              <thead id="batch-summary-head"></thead>
              <tbody id="batch-summary-body"></tbody>
            </table>
          </div>
        </div>

        <div class="card">
          <h3>Individual Run Results</h3>
          <div class="table-scroll">
            <table class="data-table" id="batch-runs-table">
              <thead id="batch-runs-head"></thead>
              <tbody id="batch-runs-body"></tbody>
            </table>
          </div>
        </div>
      </div>

      <details class="card media-card">
        <summary class="media-summary">Lab Media Gallery</summary>
        <div class="media-body" id="media-slot-batch">
          <p class="media-empty">Loading media gallery&hellip;</p>
        </div>
      </details>
    </section>

    <!-- =================================================================== -->
    <!-- TAB 6: MULTI-BATCH SIEVE COMPARISON                                 -->
    <!-- =================================================================== -->
    <section id="panel-compare" class="tab-panel" role="tabpanel" aria-labelledby="tab-btn-compare">
      <div class="card">
        <div class="card-header">
          <div>
            <h2>Multi-Batch Sieve Comparison</h2>
            <p class="card-desc">Upload several sieve CSV files (columns <code>mesh_um, empty_g, full_g</code>; optional: <code>initial_mass_g</code>; flowability <code>powder_mass_g, v0_ml, vf_ml</code> (Carr/Hausner) and <code>aor_height_mm, aor_diameter_mm</code> (angle of repose); formulation columns such as <code>formulation</code>, <code>binder</code>) to compare batches in one graph or individually.</p>
          </div>
        </div>
        <div id="error-compare" class="alert alert-error hidden" role="alert"></div>
        <div id="status-compare" class="alert alert-info hidden" role="status"></div>
        <div class="toolbar">
          <label class="btn btn-secondary file-label">
            Upload Sieve CSV Files
            <input type="file" id="cmp-file-input" accept=".csv,text/csv" multiple hidden>
          </label>
          <button type="button" id="btn-cmp-demo" class="btn btn-secondary">Load PD01 + Reference Samples</button>
          <button type="button" id="btn-cmp-clear" class="btn btn-accent-outline">Clear List</button>
        </div>
        <ul id="cmp-file-list" class="cmp-list"></ul>
        <div class="form-grid form-grid-2">
          <div class="form-field">
            <label for="cmp-xmax">Upper Size Limit x<sub>max</sub> [&micro;m]</label>
            <input type="text" id="cmp-xmax" inputmode="decimal" value="2000">
          </div>
          <div class="form-field">
            <label for="cmp-interp">Quantile Interpolation Mode</label>
            <select id="cmp-interp">
              <option value="linear" selected>Linear (Ph. Eur. 2.9.38)</option>
              <option value="log">Logarithmic (ISO 9276-1)</option>
            </select>
          </div>
        </div>
        <div id="cmp-limits-slot"></div>
        <div class="action-bar">
          <button type="button" id="btn-cmp-run" class="btn btn-primary">Compare / Plot Batches</button>
        </div>
      </div>

      <div id="results-compare" class="results-block hidden">
        <div class="download-bar">
          <div class="seg-toggle" role="group" aria-label="Plot display mode">
            <button type="button" id="cmp-mode-combined" class="active">All batches in one graph</button>
            <button type="button" id="cmp-mode-individual">Show individually</button>
          </div>
          <div class="seg-toggle" id="cmp-hist-toggle" role="group" aria-label="Histogram type">
            <button type="button" id="cmp-hist-grouped" class="active">Histogram: grouped bars</button>
            <button type="button" id="cmp-hist-panels">Histogram: one panel per batch</button>
          </div>
          <button type="button" id="btn-cmp-zip" class="btn btn-download">&#11015; Download All Graphs (ZIP)</button>
          <button type="button" id="btn-cmp-zip-custom" class="btn btn-secondary hidden" title="Adds your customized interactive graphs (PNG + SVG) to the report ZIP">&#11015; ZIP incl. customized graphs</button>
          <span class="field-hint">Every graph is also downloadable on its own below. Files are compared automatically after upload. Interactive graphs: use &ldquo;Edit Graph&rdquo; to customize and &ldquo;Export&rdquo; for PNG/SVG/PDF/HTML/CSV/JSON.</span>
        </div>
        <div class="card hidden" id="cmp-ref-card">
          <h3>Reference batch</h3>
          <div class="form-grid form-grid-2">
            <div class="form-field">
              <label for="cmp-ref">Compare all batches against</label>
              <select id="cmp-ref"><option value="">No reference batch</option></select>
            </div>
            <div class="form-field">
              <p class="field-hint">Differences are calculated in Python with the same interpolation as D10 / D50 / D90 (no extrapolation). &Delta;D<sub>xx</sub> = D<sub>xx</sub>(batch) &minus; D<sub>xx</sub>(reference): positive = coarser. &Delta;Q<sub>3</sub>(x) in percentage points: positive = more mass below x = finer. With a reference, a &Delta;Q<sub>3</sub>(x) difference graph and &Delta;D50 labels in the quantile graph are shown.</p>
            </div>
          </div>
          <div id="error-cmp-ref" class="alert alert-error hidden" role="alert"></div>
          <div id="cmp-ref-result" class="table-scroll hidden">
            <table class="data-table">
              <thead id="cmp-ref-head"></thead>
              <tbody id="cmp-ref-body"></tbody>
            </table>
          </div>
        </div>
        <div id="cmp-combined" class="charts-grid"></div>
        <div id="cmp-individual" class="hidden"></div>
        <div class="card">
          <h3>Batch Comparison Table</h3>
          <div class="table-scroll">
            <table class="data-table">
              <thead id="cmp-table-head"></thead>
              <tbody id="cmp-table-body"></tbody>
            </table>
          </div>
        </div>
      </div>
    </section>
  </main>

  <footer class="app-footer">
    <p>Group 5 &mdash; Powder Characterization Tool &middot; Offline Local Execution (127.0.0.1) &middot; Ph. Eur. 2.9.16, 2.9.34, 2.9.36, 2.9.38 &amp; ISO 9276-1</p>
  </footer>

  <div id="quit-overlay" class="quit-overlay hidden" role="dialog" aria-modal="true" aria-labelledby="quit-title">
    <div class="quit-modal">
      <div class="quit-icon" aria-hidden="true">&#10003;</div>
      <h2 id="quit-title">Local Server Stopped</h2>
      <p>The offline Powder Characterization Tool server has shut down cleanly.</p>
      <p class="quit-sub">You may now close this browser tab safely.</p>
    </div>
  </div>

  <!-- Interactive graphs: Plotly.js is served locally from vendor/ (no CDN, works offline) -->
  <script src="/vendor/plotly.min.js"></script>
  <script src="/graphs.js"></script>
  <script src="/app.js"></script>
</body>
</html>
"""

CSS_STYLES: str = """/* Group 5 Powder Characterization Tool — Embedded Offline Stylesheet */
:root {
  --bg: #f4f7f6;
  --surface: #ffffff;
  --surface-alt: #f9fbfa;
  --border: #d8e2df;
  --border-strong: #bccbc6;
  --text: #1c2825;
  --text-muted: #53645f;
  --primary: #2c6e5d;
  --primary-hover: #215548;
  --primary-soft: #e7f2ef;
  --accent: #4b3f63;
  --accent-hover: #3a304d;
  --accent-soft: #efecf5;
  --danger: #a62626;
  --danger-bg: #fdecec;
  --danger-border: #f3bcbc;
  --info-bg: #eef4fa;
  --info-text: #1d4e7a;
  --info-border: #bdd6ee;
  --good-bg: #e3f5ec;
  --good-text: #15623e;
  --good-border: #9fd9bc;
  --warn-bg: #fef4dc;
  --warn-text: #8a5600;
  --warn-border: #f0cf80;
  --poor-bg: #fde8e8;
  --poor-text: #9b1c1c;
  --poor-border: #f2b4b4;
  --neutral-bg: #edf1f0;
  --neutral-text: #475853;
  --neutral-border: #cfd9d6;
  --radius: 10px;
  --shadow: 0 2px 10px rgba(28, 40, 37, 0.06);
}

*, *::before, *::after {
  box-sizing: border-box;
}

body {
  margin: 0;
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
  background-color: var(--bg);
  color: var(--text);
  line-height: 1.5;
  -webkit-font-smoothing: antialiased;
}

.hidden {
  display: none !important;
}

/* Header */
.app-header {
  background: var(--surface);
  border-bottom: 1px solid var(--border);
  box-shadow: 0 1px 4px rgba(28, 40, 37, 0.04);
  position: sticky;
  top: 0;
  z-index: 20;
}

.header-inner {
  max-width: 1200px;
  margin: 0 auto;
  padding: 16px 24px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
}

.header-brand h1 {
  margin: 0;
  font-size: 1.35rem;
  font-weight: 700;
  color: var(--primary);
  letter-spacing: -0.01em;
}

.subtitle {
  margin: 3px 0 0;
  font-size: 0.85rem;
  color: var(--text-muted);
}

.header-actions {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}

.status-pill {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  padding: 5px 12px;
  border-radius: 999px;
  background: var(--good-bg);
  color: var(--good-text);
  border: 1px solid var(--good-border);
  font-size: 0.8rem;
  font-weight: 600;
}

.status-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #1d8f59;
  display: inline-block;
}

/* Main Container */
.container {
  max-width: 1200px;
  margin: 22px auto 40px;
  padding: 0 24px;
}

/* Tabs */
.tab-bar {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
  margin-bottom: 20px;
  border-bottom: 2px solid var(--border);
  padding-bottom: 0;
}

.tab-btn {
  appearance: none;
  background: transparent;
  border: none;
  border-bottom: 3px solid transparent;
  margin-bottom: -2px;
  padding: 11px 18px;
  font-size: 0.94rem;
  font-weight: 600;
  color: var(--text-muted);
  cursor: pointer;
  border-radius: 8px 8px 0 0;
  transition: background-color 0.15s ease, color 0.15s ease, border-color 0.15s ease;
}

.tab-btn:hover {
  background: var(--primary-soft);
  color: var(--primary);
}

.tab-btn:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: -2px;
}

.tab-btn.active {
  color: var(--primary);
  border-bottom-color: var(--primary);
  background: var(--surface);
}

.tab-panel {
  display: none;
}

.tab-panel.active {
  display: block;
}

/* Cards */
.card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  padding: 22px 24px;
  margin-bottom: 20px;
  box-shadow: var(--shadow);
}

.card-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  margin-bottom: 16px;
}

.card h2 {
  margin: 0;
  font-size: 1.15rem;
  font-weight: 700;
  color: var(--text);
}

.card h3 {
  margin: 0 0 12px;
  font-size: 1rem;
  font-weight: 700;
  color: var(--accent);
}

.card-desc {
  margin: 4px 0 0;
  font-size: 0.88rem;
  color: var(--text-muted);
}

/* Alerts */
.alert {
  padding: 12px 15px;
  border-radius: 8px;
  margin-bottom: 16px;
  font-size: 0.9rem;
  font-weight: 500;
  border: 1px solid transparent;
}

.alert-error {
  background: var(--danger-bg);
  color: var(--danger);
  border-color: var(--danger-border);
}

.alert-info {
  background: var(--info-bg);
  color: var(--info-text);
  border-color: var(--info-border);
}

/* Buttons & Toolbars */
.toolbar,
.action-bar {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
}

.toolbar {
  margin-bottom: 18px;
}

.action-bar {
  margin-top: 18px;
}

.btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 9px 16px;
  border-radius: 8px;
  font-size: 0.9rem;
  font-weight: 600;
  cursor: pointer;
  border: 1px solid transparent;
  transition: background-color 0.15s ease, border-color 0.15s ease, color 0.15s ease;
  font-family: inherit;
  text-decoration: none;
}

.btn:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.btn-primary {
  background: var(--primary);
  color: #ffffff;
}

.btn-primary:hover:not(:disabled) {
  background: var(--primary-hover);
}

.btn-secondary {
  background: var(--surface-alt);
  color: var(--text);
  border-color: var(--border-strong);
}

.btn-secondary:hover:not(:disabled) {
  background: var(--primary-soft);
  border-color: var(--primary);
  color: var(--primary);
}

.btn-accent-outline {
  background: var(--accent-soft);
  color: var(--accent);
  border-color: #c9c0db;
}

.btn-accent-outline:hover:not(:disabled) {
  background: var(--accent);
  color: #ffffff;
}

.btn-danger-outline {
  background: #ffffff;
  color: var(--danger);
  border-color: var(--danger-border);
  padding: 7px 14px;
  font-size: 0.85rem;
}

.btn-danger-outline:hover:not(:disabled) {
  background: var(--danger);
  color: #ffffff;
  border-color: var(--danger);
}

.btn-row-remove {
  background: transparent;
  color: var(--danger);
  border: 1px solid var(--danger-border);
  border-radius: 6px;
  padding: 4px 10px;
  font-size: 0.8rem;
  font-weight: 600;
  cursor: pointer;
}

.btn-row-remove:hover {
  background: var(--danger-bg);
}

/* Forms */
.form-grid {
  display: grid;
  gap: 16px;
  margin-bottom: 16px;
}

.form-grid-2 {
  grid-template-columns: repeat(2, minmax(0, 1fr));
}

.form-grid-3 {
  grid-template-columns: repeat(3, minmax(0, 1fr));
}

.form-grid-4 {
  grid-template-columns: repeat(4, minmax(0, 1fr));
}

.form-field {
  display: flex;
  flex-direction: column;
  gap: 5px;
}

.form-field label {
  font-size: 0.86rem;
  font-weight: 600;
  color: var(--text);
}

.form-field input,
.form-field select,
.form-field textarea {
  width: 100%;
  padding: 9px 11px;
  border: 1px solid var(--border-strong);
  border-radius: 7px;
  font-size: 0.92rem;
  font-family: inherit;
  color: var(--text);
  background: #ffffff;
}

.form-field textarea {
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-size: 0.83rem;
  resize: vertical;
}

.form-field input:focus,
.form-field select:focus,
.form-field textarea:focus {
  outline: none;
  border-color: var(--primary);
  box-shadow: 0 0 0 3px rgba(44, 110, 93, 0.14);
}

.field-hint {
  font-size: 0.78rem;
  color: var(--text-muted);
}

/* Tables */
.table-scroll {
  width: 100%;
  overflow-x: auto;
  border: 1px solid var(--border);
  border-radius: 8px;
}

.data-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 0.87rem;
  background: var(--surface);
}

.data-table th,
.data-table td {
  padding: 9px 12px;
  border-bottom: 1px solid var(--border);
  text-align: left;
  white-space: nowrap;
}

.data-table th {
  background: var(--surface-alt);
  color: var(--text);
  font-weight: 700;
  font-size: 0.82rem;
  text-transform: none;
}

.data-table tbody tr:last-child td {
  border-bottom: none;
}

.data-table tbody tr:hover {
  background: #f5faf8;
}

.editable-table input {
  width: 100%;
  min-width: 95px;
  padding: 6px 8px;
  border: 1px solid var(--border-strong);
  border-radius: 6px;
  font-size: 0.88rem;
  font-family: inherit;
}

.editable-table input:focus {
  outline: none;
  border-color: var(--primary);
  box-shadow: 0 0 0 2px rgba(44, 110, 93, 0.15);
}

.col-action {
  width: 90px;
  text-align: center;
}

.stage-tag {
  font-weight: 600;
  color: var(--accent);
}

/* KPI Grid */
.results-block {
  margin-top: 8px;
}

.kpi-grid {
  display: grid;
  gap: 14px;
  margin-bottom: 20px;
}

.kpi-grid-2 {
  grid-template-columns: repeat(2, minmax(0, 1fr));
}

.kpi-grid-3 {
  grid-template-columns: repeat(3, minmax(0, 1fr));
}

.kpi-grid-4 {
  grid-template-columns: repeat(4, minmax(0, 1fr));
}

.kpi-grid-6 {
  grid-template-columns: repeat(6, minmax(0, 1fr));
}

.kpi-card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  padding: 15px 16px;
  box-shadow: var(--shadow);
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.kpi-card.kpi-highlight {
  border-top: 3px solid var(--primary);
}

.kpi-label {
  font-size: 0.78rem;
  font-weight: 600;
  color: var(--text-muted);
}

.kpi-value {
  font-size: 1.35rem;
  font-weight: 700;
  color: var(--text);
  letter-spacing: -0.01em;
}

.kpi-badge-wrap {
  margin-top: 2px;
}

/* Flowability Rating Badges */
.badge {
  display: inline-block;
  padding: 4px 10px;
  border-radius: 999px;
  font-size: 0.8rem;
  font-weight: 700;
  border: 1px solid transparent;
  line-height: 1.3;
}

.badge-good {
  background: var(--good-bg);
  color: var(--good-text);
  border-color: var(--good-border);
}

.badge-warn {
  background: var(--warn-bg);
  color: var(--warn-text);
  border-color: var(--warn-border);
}

.badge-poor {
  background: var(--poor-bg);
  color: var(--poor-text);
  border-color: var(--poor-border);
}

.badge-neutral {
  background: var(--neutral-bg);
  color: var(--neutral-text);
  border-color: var(--neutral-border);
}

/* Charts */
.charts-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 20px;
  margin-bottom: 20px;
}

.chart-card {
  margin-bottom: 0;
}

.chart-img {
  width: 100%;
  height: auto;
  display: block;
  border-radius: 6px;
  border: 1px solid var(--border);
  background: #ffffff;
}

/* Footer */
.app-footer {
  max-width: 1200px;
  margin: 0 auto 30px;
  padding: 0 24px;
  text-align: center;
  font-size: 0.8rem;
  color: var(--text-muted);
}

/* Quit Overlay */
.quit-overlay {
  position: fixed;
  inset: 0;
  background: rgba(28, 40, 37, 0.72);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 20px;
  z-index: 100;
}

.quit-modal {
  background: var(--surface);
  border-radius: 14px;
  padding: 32px 36px;
  max-width: 440px;
  width: 100%;
  text-align: center;
  box-shadow: 0 18px 40px rgba(0, 0, 0, 0.22);
  border: 1px solid var(--border);
}

.quit-icon {
  width: 52px;
  height: 52px;
  margin: 0 auto 14px;
  border-radius: 50%;
  background: var(--primary-soft);
  color: var(--primary);
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 1.5rem;
  font-weight: 700;
}

.quit-modal h2 {
  margin: 0 0 8px;
  color: var(--primary);
}

.quit-modal p {
  margin: 6px 0;
  color: var(--text);
}

.quit-sub {
  font-size: 0.88rem;
  color: var(--text-muted) !important;
}

/* Responsive Breakpoints */
@media (max-width: 1024px) {
  .kpi-grid-6 {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
  .charts-grid {
    grid-template-columns: 1fr;
  }
}

@media (max-width: 768px) {
  .container,
  .header-inner {
    padding-left: 14px;
    padding-right: 14px;
  }
  .form-grid-2,
  .form-grid-3,
  .form-grid-4,
  .kpi-grid-2,
  .kpi-grid-3,
  .kpi-grid-4,
  .kpi-grid-6 {
    grid-template-columns: 1fr;
  }
  .tab-btn {
    padding: 9px 12px;
    font-size: 0.86rem;
  }
}

.media-card {
  margin-top: 16px;
}

.media-summary {
  cursor: pointer;
  font-weight: 700;
  font-size: 0.98rem;
  color: var(--primary-dark, #1f5346);
  list-style: none;
  display: flex;
  align-items: center;
  gap: 8px;
}

.media-summary::-webkit-details-marker {
  display: none;
}

.media-summary::before {
  content: "\\25B8";
  font-size: 0.85rem;
  color: var(--primary, #2c6e5d);
  transition: transform 0.15s ease;
}

.media-card[open] > .media-summary::before {
  transform: rotate(90deg);
}

.media-body {
  margin-top: 14px;
}

.media-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
  gap: 16px;
}

.media-figure {
  margin: 0;
  padding: 12px;
  border: 1px solid var(--border, #d9e2df);
  border-radius: 10px;
  background: var(--surface-alt, #f9fbfa);
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.media-figure img,
.media-figure video {
  width: 100%;
  height: auto;
  max-height: 360px;
  object-fit: contain;
  border-radius: 6px;
  background: #ffffff;
}

.media-empty {
  margin: 0;
  font-size: 0.88rem;
  color: var(--text-muted, #526066);
}

/* ---- Multi-batch comparison, downloads, powder balance, acceptance limits ---- */
.btn-download {
  background: linear-gradient(180deg, #27a867, #168a4d);
  color: #ffffff;
  border: 1px solid #0f6e3c;
  border-radius: 9px;
  padding: 12px 24px;
  font-size: 1rem;
  font-weight: 700;
  font-family: inherit;
  cursor: pointer;
  box-shadow: 0 4px 14px rgba(22, 138, 77, 0.4), inset 0 1px 0 rgba(255, 255, 255, 0.25);
  animation: dlPulse 1.8s ease-out 3;
}
.btn-download:hover {
  filter: brightness(1.08);
  transform: translateY(-1px);
}
@keyframes dlPulse {
  0% { box-shadow: 0 0 0 0 rgba(39, 168, 103, 0.65); }
  100% { box-shadow: 0 0 0 16px rgba(39, 168, 103, 0); }
}
.download-bar {
  display: flex;
  align-items: center;
  gap: 14px;
  flex-wrap: wrap;
  margin: 0 0 20px;
  padding: 14px 18px;
  background: #e8f6ee;
  border: 2px solid #27a867;
  border-radius: 10px;
}
.bal-bar {
  display: flex;
  height: 30px;
  border-radius: 7px;
  overflow: hidden;
  border: 1px solid var(--border-strong);
  margin-bottom: 12px;
  font-size: 0.8rem;
  font-weight: 700;
}
.bal-ok,
.bal-lost {
  display: flex;
  align-items: center;
  justify-content: center;
  color: #ffffff;
  white-space: nowrap;
  overflow: hidden;
}
.bal-ok { background: #2c6e5d; }
.bal-lost { background: #c0392b; }
.cmp-list {
  list-style: none;
  margin: 0 0 14px;
  padding: 0;
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.cmp-list li {
  background: var(--primary-soft);
  border: 1px solid var(--border-strong);
  border-radius: 999px;
  padding: 4px 6px 4px 12px;
  font-size: 0.84rem;
  font-weight: 600;
}
.cmp-list button {
  border: none;
  background: transparent;
  color: var(--danger);
  font-weight: 700;
  cursor: pointer;
  padding: 0 6px;
}
.seg-toggle {
  display: inline-flex;
  border: 1px solid var(--border-strong);
  border-radius: 8px;
  overflow: hidden;
  background: #ffffff;
}
.seg-toggle button {
  border: none;
  background: var(--surface-alt);
  padding: 10px 16px;
  font-weight: 600;
  font-family: inherit;
  cursor: pointer;
  color: var(--text);
}
.seg-toggle button.active {
  background: var(--primary);
  color: #ffffff;
}
.opt-details { margin: 10px 0 0; }
.opt-details summary {
  cursor: pointer;
  font-weight: 600;
  color: var(--accent);
}
.opt-tag {
  font-size: 0.7rem;
  font-weight: 600;
  color: var(--text-muted);
  background: var(--neutral-bg);
  border-radius: 999px;
  padding: 2px 8px;
  margin-left: 6px;
}
.lim-grid {
  display: grid;
  gap: 8px;
  margin: 10px 0;
  max-width: 520px;
}
.lim-row {
  display: grid;
  grid-template-columns: 1.4fr 1fr 1fr;
  gap: 8px;
  align-items: center;
  font-size: 0.86rem;
}
.lim-row input {
  padding: 6px 8px;
  border: 1px solid var(--border-strong);
  border-radius: 6px;
  font-family: inherit;
}
.meta-pre {
  margin: 0;
  padding: 12px;
  background: var(--surface-alt);
  border: 1px solid var(--border);
  border-radius: 8px;
  font-size: 0.78rem;
  white-space: pre-wrap;
  overflow-x: auto;
}
.chart-actions { margin-top: 10px; }
.batch-head {
  display: flex;
  align-items: center;
  gap: 10px;
  margin: 26px 0 12px;
  font-size: 1.15rem;
  font-weight: 700;
}
.batch-swatch {
  width: 16px;
  height: 16px;
  border-radius: 4px;
  display: inline-block;
}
.batch-extra {
  margin: -4px 0 12px;
  font-size: 0.85rem;
  color: var(--text-muted);
}
"""

JS_APP: str = """(function () {
  "use strict";

  function $(id) {
    return document.getElementById(id);
  }

  function escapeHtml(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function showError(tabKey, message) {
    const el = $("error-" + tabKey);
    if (!el) return;
    el.textContent = message;
    el.classList.remove("hidden");
  }

  function clearError(tabKey) {
    const el = $("error-" + tabKey);
    if (!el) return;
    el.textContent = "";
    el.classList.add("hidden");
  }

  function ratingBadgeClass(ratingText) {
    const s = String(ratingText || "").toLowerCase();
    if (!s || s === "n/a" || s === "-") return "badge-neutral";
    if (s.includes("poor")) return "badge-poor";
    if (s.includes("excellent") || s.includes("good")) return "badge-good";
    if (s.includes("fair") || s.includes("passable")) return "badge-warn";
    return "badge-neutral";
  }

  function renderBadgeHtml(text) {
    const cls = ratingBadgeClass(text);
    return '<span class="badge ' + cls + '">' + escapeHtml(text) + "</span>";
  }

  function isRatingHeader(header) {
    const h = String(header || "").toLowerCase();
    return h.includes("rating") || h.includes("flowability") || h.includes("property") || h.includes("class");
  }

  function renderDataTable(headId, bodyId, headers, rows, badgeRatingCols) {
    const thead = $(headId);
    const tbody = $(bodyId);
    if (!thead || !tbody) return;

    const headCells = headers.map(function (h) {
      return "<th>" + escapeHtml(h) + "</th>";
    }).join("");
    thead.innerHTML = "<tr>" + headCells + "</tr>";

    const bodyRows = rows.map(function (row) {
      const cells = row.map(function (cell, idx) {
        const text = cell == null ? "" : String(cell);
        if (badgeRatingCols && isRatingHeader(headers[idx]) && text && text !== "N/A") {
          return "<td>" + renderBadgeHtml(text) + "</td>";
        }
        return "<td>" + escapeHtml(text) + "</td>";
      }).join("");
      return "<tr>" + cells + "</tr>";
    }).join("");
    tbody.innerHTML = bodyRows;
  }

  async function postJson(endpoint, payload) {
    const response = await fetch(endpoint, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload || {})
    });

    let data;
    try {
      data = await response.json();
    } catch (_err) {
      throw new Error("Server returned an unreadable response (HTTP " + response.status + ").");
    }

    if (!response.ok && (!data || !data.error)) {
      throw new Error("Request failed with HTTP " + response.status + ".");
    }
    if (!data || data.ok === false) {
      throw new Error((data && data.error) ? data.error : "Calculation failed.");
    }
    return data;
  }

  /* -----------------------------------------------------------------------
   * TAB SWITCHING
   * --------------------------------------------------------------------- */
  function initTabs() {
    const buttons = document.querySelectorAll(".tab-btn");
    const panels = document.querySelectorAll(".tab-panel");

    buttons.forEach(function (btn) {
      btn.addEventListener("click", function () {
        const target = btn.getAttribute("data-tab");
        buttons.forEach(function (b) {
          const active = b === btn;
          b.classList.toggle("active", active);
          b.setAttribute("aria-selected", active ? "true" : "false");
        });
        panels.forEach(function (p) {
          p.classList.toggle("active", p.id === "panel-" + target);
        });
        // Interactive graphs measured while hidden need a resize / late mount once visible
        if (interactiveGraphs()) {
          const panel = $("panel-" + target);
          if (target === "compare") {
            mountCompareSlots($("cmp-combined"));
            mountCompareSlots($("cmp-individual"));
          }
          if (panel) window.G5Graphs.resizeWithin(panel);
        }
      });
    });
  }

  /* -----------------------------------------------------------------------
   * TAB 1: SIEVE ANALYSIS
   * --------------------------------------------------------------------- */
  function updateSieveStageLabels() {
    const tbody = $("sieve-tbody");
    const rows = tbody.querySelectorAll("tr");
    rows.forEach(function (tr, idx) {
      const meshInput = tr.querySelector('input[data-col="mesh"]');
      const stageEl = tr.querySelector(".stage-tag");
      const meshVal = meshInput ? meshInput.value.trim().replace(",", ".") : "";
      const isPan = (idx === rows.length - 1 && meshVal !== "" && (meshVal === "0" || Number(meshVal) === 0));
      if (stageEl) {
        stageEl.textContent = isPan ? "Pan" : ("Sieve " + (idx + 1));
      }
    });
  }

  function createSieveRow(mesh, emptyW, fullW) {
    const tr = document.createElement("tr");
    tr.innerHTML =
      '<td><span class="stage-tag"></span></td>' +
      '<td><input type="text" inputmode="decimal" data-col="mesh" value="' + escapeHtml(mesh) + '" placeholder="e.g. 500"></td>' +
      '<td><input type="text" inputmode="decimal" data-col="empty" value="' + escapeHtml(emptyW) + '" placeholder="e.g. 320.0"></td>' +
      '<td><input type="text" inputmode="decimal" data-col="full" value="' + escapeHtml(fullW) + '" placeholder="e.g. 325.0"></td>' +
      '<td class="col-action"><button type="button" class="btn-row-remove" title="Remove row">Remove</button></td>';

    const meshInput = tr.querySelector('input[data-col="mesh"]');
    meshInput.addEventListener("input", updateSieveStageLabels);

    const removeBtn = tr.querySelector(".btn-row-remove");
    removeBtn.addEventListener("click", function () {
      const tbody = $("sieve-tbody");
      if (tbody.querySelectorAll("tr").length <= 2) {
        showError("sieve", "At least 2 rows (sieve + pan) are required.");
        return;
      }
      clearError("sieve");
      tr.remove();
      updateSieveStageLabels();
    });

    return tr;
  }

  function setSieveTableRows(rows) {
    const tbody = $("sieve-tbody");
    tbody.innerHTML = "";
    rows.forEach(function (row) {
      tbody.appendChild(createSieveRow(row[0], row[1], row[2]));
    });
    updateSieveStageLabels();
  }

  function addSieveRow() {
    clearError("sieve");
    const tbody = $("sieve-tbody");
    const newRow = createSieveRow("", "", "");
    const existing = tbody.querySelectorAll("tr");
    if (existing.length > 0) {
      const last = existing[existing.length - 1];
      const lastMesh = last.querySelector('input[data-col="mesh"]');
      if (lastMesh && lastMesh.value.trim().replace(",", ".") === "0") {
        tbody.insertBefore(newRow, last);
        updateSieveStageLabels();
        return;
      }
    }
    tbody.appendChild(newRow);
    updateSieveStageLabels();
  }

  function collectSieveRows() {
    const tbody = $("sieve-tbody");
    const rows = [];
    tbody.querySelectorAll("tr").forEach(function (tr) {
      const mesh = tr.querySelector('input[data-col="mesh"]').value.trim();
      const emptyW = tr.querySelector('input[data-col="empty"]').value.trim();
      const fullW = tr.querySelector('input[data-col="full"]').value.trim();
      rows.push([mesh, emptyW, fullW]);
    });
    return rows;
  }

  async function loadSieveSample(sampleKey) {
    clearError("sieve");
    try {
      const data = await postJson("/api/sample", { sample: sampleKey });
      if (!Array.isArray(data.rows) || data.rows.length === 0) {
        throw new Error("Sample returned no sieve rows.");
      }
      setSieveTableRows(data.rows);
    } catch (err) {
      showError("sieve", err.message || "Could not load sample data.");
    }
  }

  function handleSieveCsvUpload(event) {
    const file = event.target.files && event.target.files[0];
    event.target.value = "";
    if (!file) return;
    clearError("sieve");

    const reader = new FileReader();
    reader.onload = async function (e) {
      try {
        const text = String(e.target.result || "");
        const data = await postJson("/api/read_sieve_csv", { text: text });
        setSieveTableRows(data.rows);

        const initEl = $("sieve-initial");
        if (initEl) {
          initEl.value = (data.initial_mass != null && String(data.initial_mass).trim() !== "")
            ? String(data.initial_mass)
            : "";
        }
        const formMeta = data.formulation || {};
        const setField = function (id, val) {
          const el = $(id);
          if (el && val != null && String(val).trim() !== "") {
            el.value = String(val).trim();
          }
        };
        setField("sieve-f-name", formMeta.formulation || formMeta.Formulation);
        setField("sieve-f-batch", formMeta.batch || formMeta.batch_id || formMeta["Batch ID"]);
        setField("sieve-f-binder", formMeta.binder || formMeta["Binder / excipients"]);
        setField("sieve-f-ls", formMeta.ls_ratio || formMeta["L/S ratio"]);
        setField("sieve-f-notes", formMeta.notes || formMeta.Notes);

        // Auto-calculate immediately after valid CSV upload
        await calculateSieve();
      } catch (err) {
        showError("sieve", err.message || "Could not parse sieve CSV file.");
      }
    };
    reader.onerror = function () {
      showError("sieve", "Failed to read the selected CSV file.");
    };
    reader.readAsText(file);
  }

  async function calculateSieve() {
    clearError("sieve");
    const btn = $("btn-calc-sieve");
    btn.disabled = true;
    try {
      const payload = {
        rows: collectSieveRows(),
        x_max_um: $("sieve-xmax").value.trim(),
        interp_mode: $("sieve-interp").value
      };
      const data = await postJson("/api/sieve", payload);
      const ans = data.answers || {};

      $("sieve-ans-d10").textContent = ans.d10 != null ? ans.d10 : "—";
      $("sieve-ans-d50").textContent = ans.d50 != null ? ans.d50 : "—";
      $("sieve-ans-d90").textContent = ans.d90 != null ? ans.d90 : "—";
      $("sieve-ans-span").textContent = ans.span != null ? ans.span : "—";
      $("sieve-ans-relspan").textContent = ans.relative_span != null ? ans.relative_span : "—";
      $("sieve-ans-mass").textContent = ans.mass != null ? ans.mass : "—";

      const noteEl = $("sieve-interp-note");
      if (data.interpolation_note) {
        noteEl.textContent = data.interpolation_note;
        noteEl.classList.remove("hidden");
      } else {
        noteEl.textContent = "";
        noteEl.classList.add("hidden");
      }

      renderSieveCharts(data);

      $("sieve-summary-title").textContent = data.table_title || "Sieve Analysis Summary Table";
      renderDataTable(
        "sieve-summary-head",
        "sieve-summary-body",
        data.table_header || [],
        data.table_rows || [],
        false
      );

      $("results-sieve").classList.remove("hidden");
      await loadSieveReport();
    } catch (err) {
      const extrasEl = $("sieve-extras");
      if (extrasEl) {
        extrasEl.classList.add("hidden");
      }
      showError("sieve", err.message || "Sieve calculation failed.");
    } finally {
      btn.disabled = false;
    }
  }

  /* -----------------------------------------------------------------------
   * INTERACTIVE GRAPHS (Plotly.js via graphs.js) WITH MATPLOTLIB PNG FALLBACK
   * --------------------------------------------------------------------- */
  let sieveGraphData = null;
  let sieveStaticCharts = [];

  function interactiveGraphs() {
    return !!(window.G5Graphs && window.G5Graphs.available());
  }

  function sieveGraphSpecs() {
    if (!sieveGraphData) return [];
    const ds = sieveGraphData.datasets;
    return [
      { id: "sieve.q3", kind: "q3", datasets: ds, sync: "sieve", freshStyle: true, file: "cumulative_Q3_customized",
        staticPng: sieveStaticCharts[0] ? { b64: sieveStaticCharts[0], filename: "cumulative_Q3_static.png" } : null },
      { id: "sieve.q3d", kind: "q3d", datasets: ds, sync: "sieve", freshStyle: true, file: "density_q3_customized",
        staticPng: sieveStaticCharts[1] ? { b64: sieveStaticCharts[1], filename: "density_q3_static.png" } : null }
    ];
  }

  function renderSieveCharts(data) {
    const charts = Array.isArray(data.charts) ? data.charts : [];
    sieveStaticCharts = charts;
    if (charts.length >= 2) {
      $("sieve-chart-q3").src = "data:image/png;base64," + charts[0];
      $("sieve-chart-density").src = "data:image/png;base64," + charts[1];
    }
    const useInteractive = interactiveGraphs() && data.graph && Array.isArray(data.graph.datasets) && data.graph.datasets.length > 0;
    $("sieve-charts").classList.toggle("g5-interactive", !!useInteractive);
    ["q3", "density"].forEach(function (k) {
      $("sieve-chart-" + k).classList.toggle("hidden", !!useInteractive);
      $("sieve-graph-" + k).classList.toggle("hidden", !useInteractive);
    });
    if (!useInteractive) {
      sieveGraphData = null;
      return;
    }
    sieveGraphData = data.graph;
    // The results block must be visible before Plotly measures the container width.
    $("results-sieve").classList.remove("hidden");
    const specs = sieveGraphSpecs();
    window.G5Graphs.mount($("sieve-graph-q3"), specs[0]);
    window.G5Graphs.mount($("sieve-graph-density"), specs[1]);
  }

  async function downloadZipWithCustomGraphs(baseB64, zipName, specs, btn) {
    const label = btn.innerHTML;
    btn.disabled = true;
    btn.textContent = "Rendering customized graphs ...";
    try {
      const files = await window.G5Graphs.renderCustomFiles(specs, "customized/");
      const stem = String(zipName || "graphs.zip").toLowerCase().endsWith(".zip") ? String(zipName).slice(0, -4) : String(zipName || "graphs");
      const res = await postJson("/api/zip_bundle", { base_zip: baseB64, files: files, zip_name: stem + "_customized" });
      saveBase64File(res.zip, res.zip_name, "application/zip");
    } catch (err) {
      window.G5Graphs.toast("ZIP export failed: " + (err.message || err), true);
    } finally {
      btn.disabled = false;
      btn.innerHTML = label;
    }
  }

  /* -----------------------------------------------------------------------
   * TAB 2: CARR'S INDEX & HAUSNER RATIO
   * --------------------------------------------------------------------- */
  function loadCarrExample() {
    clearError("carr");
    $("carr-mass").value = "100.4";
    $("carr-v0").value = "143.0";
    $("carr-vf").value = "121.0";
  }

  async function calculateCarr() {
    clearError("carr");
    const btn = $("btn-calc-carr");
    btn.disabled = true;
    try {
      const data = await postJson("/api/carr_hausner", {
        mass: $("carr-mass").value.trim(),
        v0: $("carr-v0").value.trim(),
        vf: $("carr-vf").value.trim()
      });
      const ans = data.answers || {};
      $("carr-ans-bulk").textContent = ans.bulk != null ? ans.bulk : "—";
      $("carr-ans-tapped").textContent = ans.tapped != null ? ans.tapped : "—";
      $("carr-ans-ci").textContent = ans.carr != null ? ans.carr : "—";
      $("carr-ans-hr").textContent = ans.hausner != null ? ans.hausner : "—";
      $("carr-ans-ci-rating").innerHTML = renderBadgeHtml(ans.ci_rating || ans.property || "N/A");
      $("carr-ans-hr-rating").innerHTML = renderBadgeHtml(ans.hr_rating || ans.property || "N/A");
      $("results-carr").classList.remove("hidden");
    } catch (err) {
      showError("carr", err.message || "Carr & Hausner calculation failed.");
    } finally {
      btn.disabled = false;
    }
  }

  /* -----------------------------------------------------------------------
   * TAB 3: ANGLE OF REPOSE
   * --------------------------------------------------------------------- */
  function updateAngleUnitLabels() {
    const unit = $("angle-unit").value;
    document.querySelectorAll(".angle-unit-lbl").forEach(function (span) {
      span.textContent = unit;
    });
  }

  function loadAngleExample() {
    clearError("angle");
    $("angle-unit").value = "mm";
    updateAngleUnitLabels();
    $("angle-htotal").value = "54.0";
    $("angle-hbase").value = "28.0";
    $("angle-diameter").value = "100.0";
  }

  async function calculateAngle() {
    clearError("angle");
    const btn = $("btn-calc-angle");
    btn.disabled = true;
    try {
      const unit = $("angle-unit").value;
      const data = await postJson("/api/angle", {
        unit: unit,
        h_total: $("angle-htotal").value.trim(),
        h_base: $("angle-hbase").value.trim(),
        diameter: $("angle-diameter").value.trim()
      });
      const ans = data.answers || {};
      const outUnit = ans.unit || unit;
      $("angle-ans-hcone").textContent = (ans.h_cone != null ? ans.h_cone : "—") + " " + outUnit;
      $("angle-ans-deg").textContent = ans.angle != null ? ans.angle : "—";
      $("angle-ans-rating").innerHTML = renderBadgeHtml(ans.property || "N/A");
      $("results-angle").classList.remove("hidden");
    } catch (err) {
      showError("angle", err.message || "Angle of Repose calculation failed.");
    } finally {
      btn.disabled = false;
    }
  }

  /* -----------------------------------------------------------------------
   * TAB 4: ORIFICE FLOW RATE
   * --------------------------------------------------------------------- */
  function syncFlowMethodInputs() {
    clearError("flow");
    const method = $("flow-method").value;
    const massGroup = $("flow-mass-group");
    const timeGroup = $("flow-time-group");
    const massHint = $("flow-mass-hint");
    const timeHint = $("flow-time-hint");

    if (method === "fixed_mass") {
      massGroup.classList.add("hidden");
      timeGroup.classList.remove("hidden");
      timeHint.textContent = "Fixed test mass = 100.0 g (Ph. Eur. 2.9.16).";
    } else if (method === "fixed_time") {
      massGroup.classList.remove("hidden");
      timeGroup.classList.add("hidden");
      massHint.textContent = "Fixed test time = 10.0 s (Ph. Eur. 2.9.36).";
    } else {
      massGroup.classList.remove("hidden");
      timeGroup.classList.remove("hidden");
      massHint.textContent = "Measured powder mass m [g].";
      timeHint.textContent = "Measured discharge time t [s].";
    }
  }

  function loadFlowExample() {
    clearError("flow");
    const method = $("flow-method").value;
    if (method === "fixed_mass") {
      $("flow-time").value = "12.5";
    } else if (method === "fixed_time") {
      $("flow-mass").value = "80.0";
    } else {
      $("flow-mass").value = "75.0";
      $("flow-time").value = "9.4";
    }
  }

  async function calculateFlowRate() {
    clearError("flow");
    const btn = $("btn-calc-flow");
    btn.disabled = true;
    try {
      const method = $("flow-method").value;
      const payload = { method: method };
      if (method === "fixed_mass") {
        payload.time = $("flow-time").value.trim();
      } else if (method === "fixed_time") {
        payload.mass = $("flow-mass").value.trim();
      } else {
        payload.mass = $("flow-mass").value.trim();
        payload.time = $("flow-time").value.trim();
      }

      const data = await postJson("/api/flow_rate", payload);
      const ans = data.answers || {};
      $("flow-ans-rate").textContent = ans.rate != null ? ans.rate : "—";
      $("flow-ans-t100").textContent = ans.time_per_100g != null ? ans.time_per_100g : "—";
      $("flow-ans-mass").textContent = ans.mass_used != null ? ans.mass_used : "—";
      $("flow-ans-time").textContent = ans.time_used != null ? ans.time_used : "—";
      $("results-flow").classList.remove("hidden");
    } catch (err) {
      showError("flow", err.message || "Orifice flow rate calculation failed.");
    } finally {
      btn.disabled = false;
    }
  }

  /* -----------------------------------------------------------------------
   * TAB 5: BATCH FLOWABILITY CSV
   * --------------------------------------------------------------------- */
  function handleBatchCsvUpload(event) {
    const file = event.target.files && event.target.files[0];
    event.target.value = "";
    if (!file) return;
    clearError("batch");

    const reader = new FileReader();
    reader.onload = function (e) {
      $("batch-csv-text").value = String(e.target.result || "");
    };
    reader.onerror = function () {
      showError("batch", "Failed to read the selected CSV file.");
    };
    reader.readAsText(file);
  }

  async function loadCourseBatchDataset() {
    clearError("batch");
    try {
      const data = await postJson("/api/sample", { sample: "flowability_batch" });
      $("batch-csv-text").value = data.csv_text || "";
    } catch (err) {
      showError("batch", err.message || "Could not load course flowability dataset.");
    }
  }

  async function analyzeBatchCsv() {
    clearError("batch");
    const btn = $("btn-analyze-batch");
    btn.disabled = true;
    try {
      const text = $("batch-csv-text").value;
      const data = await postJson("/api/flowability_batch", { text: text });
      const kpis = data.kpis || {};
      $("batch-ans-runs").textContent = kpis.total_runs != null ? String(kpis.total_runs) : "—";
      $("batch-ans-formulations").textContent = kpis.formulations != null ? String(kpis.formulations) : "—";

      renderDataTable(
        "batch-summary-head",
        "batch-summary-body",
        data.summary_header || [],
        data.summary_rows || [],
        true
      );
      renderDataTable(
        "batch-runs-head",
        "batch-runs-body",
        data.runs_header || [],
        data.runs_rows || [],
        true
      );
      $("results-batch").classList.remove("hidden");
    } catch (err) {
      showError("batch", err.message || "Batch CSV analysis failed.");
    } finally {
      btn.disabled = false;
    }
  }

  /* -----------------------------------------------------------------------
   * QUIT SERVER
   * --------------------------------------------------------------------- */
  async function quitServer() {
    const btn = $("btn-quit");
    btn.disabled = true;
    try {
      await fetch("/api/quit", { method: "POST" });
    } catch (_err) {
      // Server may close the socket immediately while shutting down.
    }
    $("quit-overlay").classList.remove("hidden");
  }

  /* -----------------------------------------------------------------------
   * EXPERIMENT MEDIA LOADER (EXTERNAL media/ SUBDIRECTORY)
   * --------------------------------------------------------------------- */
  function renderMediaSlot(slotId, items, emptyMessage) {
    const slot = $(slotId);
    if (!slot) return;
    slot.innerHTML = "";

    if (!Array.isArray(items) || items.length === 0) {
      const p = document.createElement("p");
      p.className = "media-empty";
      p.textContent = emptyMessage;
      slot.appendChild(p);
      return;
    }

    const grid = document.createElement("div");
    grid.className = "media-grid";

    items.forEach(function (item) {
      const fig = document.createElement("figure");
      fig.className = "media-figure";

      if (item.kind === "video") {
        const video = document.createElement("video");
        video.controls = true;
        video.preload = "metadata";
        video.src = item.url;
        video.addEventListener("error", function () {
          video.remove();
          const msg = document.createElement("p");
          msg.className = "media-empty";
          msg.textContent = "Unable to play video file: media/" + item.filename;
          fig.insertBefore(msg, fig.firstChild);
        });
        fig.appendChild(video);
      } else if (item.kind === "pdf") {
        const link = document.createElement("a");
        link.href = item.url;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        link.className = "btn btn-secondary";
        link.textContent = "Open PDF Document: " + item.label;
        fig.appendChild(link);
      } else {
        const img = document.createElement("img");
        img.src = item.url;
        img.alt = item.label || item.filename;
        img.loading = "lazy";
        img.addEventListener("error", function () {
          img.remove();
          const msg = document.createElement("p");
          msg.className = "media-empty";
          msg.textContent = "Unable to load image file: media/" + item.filename;
          fig.insertBefore(msg, fig.firstChild);
        });
        fig.appendChild(img);
      }

      grid.appendChild(fig);
    });

    slot.appendChild(grid);
  }

  async function loadExperimentMedia() {
    const fallbackNote = "No media files found in media/ for this experiment. Add images (.svg, .png, .jpg, .gif, .webp) or videos (.mp4, .webm) to the media/ folder next to Group_5_tool.py.";
    try {
      const response = await fetch("/api/media");
      if (!response.ok) {
        throw new Error("HTTP " + response.status);
      }
      const data = await response.json();
      if (!data || data.ok === false) {
        throw new Error((data && data.error) ? data.error : "Unable to inspect media/ folder.");
      }
      const exps = data.experiments || {};
      const missingDirNote = data.media_dir_exists
        ? fallbackNote
        : "The optional media/ folder was not found next to Group_5_tool.py. Place experiment diagrams or photos in a media/ subfolder to display them here.";

      renderMediaSlot("media-slot-sieve", exps.sieve || [], missingDirNote);
      renderMediaSlot("media-slot-carr", exps.carr || [], missingDirNote);
      renderMediaSlot("media-slot-angle", exps.angle || [], missingDirNote);
      renderMediaSlot("media-slot-flow", exps.flow || [], missingDirNote);
      renderMediaSlot("media-slot-batch", data.all_files || [], missingDirNote);
    } catch (_err) {
      ["media-slot-sieve", "media-slot-carr", "media-slot-angle", "media-slot-flow", "media-slot-batch"].forEach(function (id) {
        renderMediaSlot(id, [], "External media preview is currently unavailable.");
      });
    }
  }

  /* -----------------------------------------------------------------------
   * SIEVE REPORT EXTRAS (POWDER BALANCE, LIMITS, METADATA & ZIP EXPORT)
   * AND TAB 6: MULTI-BATCH SIEVE COMPARISON
   * --------------------------------------------------------------------- */
  const LIMIT_DEFS_SIEVE = [
    ["d10", "D10 [µm]"],
    ["d50", "D50 [µm]"],
    ["d90", "D90 [µm]"],
    ["relative_span", "Relative span [-]"],
    ["recovery_pct", "Recovery [%]"]
  ];
  const LIMIT_DEFS_COMPARE = LIMIT_DEFS_SIEVE.concat([
    ["carr", "Carr index [%]"],
    ["hausner", "Hausner ratio [-]"],
    ["aor", "Angle of repose [°]"]
  ]);
  const FORMULATION_FIELDS = [
    ["sieve-f-name", "Formulation"],
    ["sieve-f-batch", "Batch ID"],
    ["sieve-f-binder", "Binder / excipients"],
    ["sieve-f-ls", "L/S ratio"],
    ["sieve-f-notes", "Notes"]
  ];

  function saveBase64File(b64, filename, mimeType) {
    const bin = atob(b64);
    const bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) {
      bytes[i] = bin.charCodeAt(i);
    }
    const url = URL.createObjectURL(new Blob([bytes], { type: mimeType }));
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(function () { URL.revokeObjectURL(url); }, 1500);
  }

  function buildLimitsHtml(prefix, defs) {
    const rows = defs.map(function (f) {
      return (
        '<div class="lim-row"><span>' + escapeHtml(f[1]) + "</span>" +
        '<input type="text" inputmode="decimal" id="' + prefix + "-lim-" + f[0] + '-min" placeholder="min">' +
        '<input type="text" inputmode="decimal" id="' + prefix + "-lim-" + f[0] + '-max" placeholder="max"></div>'
      );
    }).join("");
    return (
      '<details class="opt-details"><summary>Acceptance limits (optional)</summary><div class="lim-grid">' +
      rows +
      '</div><span class="field-hint">Leave a field empty to skip that limit. Results are marked &ldquo;Within limits&rdquo; or &ldquo;Outside limits&rdquo;.</span></details>'
    );
  }

  function collectLimitInputs(prefix, defs) {
    const out = {};
    defs.forEach(function (f) {
      const minEl = $(prefix + "-lim-" + f[0] + "-min");
      const maxEl = $(prefix + "-lim-" + f[0] + "-max");
      out[f[0]] = {
        min: minEl ? minEl.value.trim() : "",
        max: maxEl ? maxEl.value.trim() : ""
      };
    });
    return out;
  }

  function renderLimitStatusTable(headEl, bodyEl, header, rows) {
    if (!headEl || !bodyEl) return;
    headEl.innerHTML = "<tr>" + header.map(function (h) {
      return "<th>" + escapeHtml(h) + "</th>";
    }).join("") + "</tr>";
    bodyEl.innerHTML = rows.map(function (r) {
      return "<tr>" + r.map(function (c) {
        const s = String(c == null ? "" : c);
        if (s === "Within limits") {
          return '<td><span class="badge badge-good">' + escapeHtml(s) + "</span></td>";
        }
        if (s.indexOf("Outside limits") === 0) {
          return '<td><span class="badge badge-poor">' + escapeHtml(s) + "</span></td>";
        }
        return "<td>" + escapeHtml(s) + "</td>";
      }).join("") + "</tr>";
    }).join("");
  }

  function initSieveReportOptions() {
    const slot = $("sieve-limits-slot");
    if (slot) {
      slot.innerHTML = buildLimitsHtml("sieve", LIMIT_DEFS_SIEVE);
    }
  }

  async function loadSieveReport() {
    const extras = $("sieve-extras");
    if (!extras) return;
    try {
      const form = {};
      FORMULATION_FIELDS.forEach(function (f) {
        const el = $(f[0]);
        form[f[1]] = el ? el.value.trim() : "";
      });
      const initEl = $("sieve-initial");
      const data = await postJson("/api/sieve_report", {
        rows: collectSieveRows(),
        x_max_um: $("sieve-xmax").value.trim(),
        interp_mode: $("sieve-interp").value,
        initial_mass: initEl ? initEl.value.trim() : "",
        limits: collectLimitInputs("sieve", LIMIT_DEFS_SIEVE),
        formulation: form
      });
      renderSieveExtras(data);
    } catch (err) {
      extras.innerHTML = '<div class="alert alert-error">' + escapeHtml(err.message || "Report could not be created.") + "</div>";
      extras.classList.remove("hidden");
    }
  }

  function renderSieveExtras(data) {
    const b = data.balance || {};
    let html = "";
    html +=
      '<div class="download-bar">' +
      '<button type="button" class="btn btn-download" id="btn-sieve-zip">&#11015; Download Plots + Metadata (ZIP)</button>' +
      (interactiveGraphs() && sieveGraphData
        ? '<button type="button" class="btn btn-secondary" id="btn-sieve-zip-custom" title="Adds the customized interactive graphs (PNG + SVG) to the report ZIP">&#11015; ZIP incl. customized graphs</button>'
        : "") +
      '<span class="field-hint">Both plots as PNG with a metadata footer, plus metadata.txt.</span></div>';

    html += '<div class="card"><h3>Powder Retained vs. Lost</h3>';
    if (b.initial != null) {
      const rec = Math.max(0, Math.min(100, b.recovery_pct));
      const lostPct = 100 - rec;
      html +=
        '<div class="bal-bar">' +
        '<span class="bal-ok" style="width:' + rec + '%">Retained ' + b.recovery_pct.toFixed(1) + " %</span>" +
        (lostPct > 0 ? '<span class="bal-lost" style="width:' + lostPct + '%">Lost ' + lostPct.toFixed(1) + " %</span>" : "") +
        "</div>" +
        '<div class="table-scroll"><table class="data-table"><thead><tr>' +
        "<th>Initial mass [g]</th><th>Retained [g]</th><th>Lost [g]</th><th>Recovery [%]</th><th>Ph. Eur. 2.9.38 Loss Check (&le; 5%)</th>" +
        "</tr></thead><tbody><tr>" +
        "<td>" + b.initial.toFixed(2) + "</td>" +
        "<td>" + b.retained.toFixed(2) + "</td>" +
        "<td>" + b.lost.toFixed(2) + "</td>" +
        "<td>" + b.recovery_pct.toFixed(1) + "</td>" +
        "<td>" + (b.exceeds_loss_limit
          ? '<span class="badge badge-poor">Exceeds 5% loss limit</span>'
          : (b.lost < 0
            ? '<span class="badge badge-warn">Check weights (retained &gt; initial)</span>'
            : '<span class="badge badge-good">Within 5% limit</span>')) +
        "</td></tr></tbody></table></div>";
      if (b.lost < 0) {
        html += '<p class="field-hint">Retained mass exceeds the initial mass &mdash; please check the weights.</p>';
      } else if (b.exceeds_loss_limit) {
        html += '<p class="field-hint">Warning: Powder loss (' + b.loss_pct.toFixed(1) + '%) exceeds the 5% analytical sieving limit specified in Ph. Eur. 2.9.38.</p>';
      }
    } else {
      html += '<p class="card-desc">Retained powder: <strong>' + Number(b.retained || 0).toFixed(2) + ' g</strong>. Enter the initial sample mass under &ldquo;Report Options&rdquo; and calculate again to see how much powder was lost.</p>';
    }
    html += "</div>";

    if (data.limit_rows && data.limit_rows.length) {
      const badgeCls = data.overall === "Within limits"
        ? "badge-good"
        : (data.overall === "Outside limits" ? "badge-poor" : "badge-neutral");
      html +=
        '<div class="card"><h3>Limit Check <span class="badge ' + badgeCls + '">' + escapeHtml(data.overall) + "</span></h3>" +
        '<div class="table-scroll"><table class="data-table"><thead id="sieve-lim-head"></thead><tbody id="sieve-lim-body"></tbody></table></div></div>';
    }

    html += '<div class="card"><h3>Plot Metadata</h3><pre class="meta-pre">' + escapeHtml((data.meta_lines || []).join("\\n")) + "</pre></div>";

    const extras = $("sieve-extras");
    extras.innerHTML = html;
    extras.classList.remove("hidden");

    if (data.limit_rows && data.limit_rows.length) {
      renderLimitStatusTable($("sieve-lim-head"), $("sieve-lim-body"), data.limit_header || [], data.limit_rows);
    }
    const zipBtn = $("btn-sieve-zip");
    if (zipBtn) {
      zipBtn.addEventListener("click", function () {
        saveBase64File(data.zip, data.zip_name, "application/zip");
      });
    }
    const zipCustomBtn = $("btn-sieve-zip-custom");
    if (zipCustomBtn) {
      zipCustomBtn.addEventListener("click", function () {
        downloadZipWithCustomGraphs(data.zip, data.zip_name, sieveGraphSpecs(), zipCustomBtn);
      });
    }
  }

  let cmpFiles = [];
  let cmpGraph = null;
  const cmpStore = { combined: [], individual: [], detail: [] };
  let cmpZipData = null;
  let cmpHistMode = "grouped";
  let cmpRefKey = "";      // key of the selected reference batch ("" = none)
  let cmpRef = null;       // { key, results } from /api/graph_reference

  function setCompareStatus(msg) {
    const el = $("status-compare");
    if (!el) return;
    el.textContent = msg;
    el.classList.toggle("hidden", !msg);
  }

  function renderCompareFileList() {
    const listEl = $("cmp-file-list");
    if (!listEl) return;
    listEl.innerHTML = cmpFiles.map(function (f, i) {
      return "<li>" + escapeHtml(f.name) + '<button type="button" data-rm="' + i + '" title="Remove">&times;</button></li>';
    }).join("");
  }

  function readUploadedCsvFiles(fileList) {
    return Promise.all(Array.prototype.slice.call(fileList).map(function (f) {
      return new Promise(function (resolve, reject) {
        const reader = new FileReader();
        reader.onload = function (ev) {
          resolve({ name: f.name, text: String(ev.target.result || "") });
        };
        reader.onerror = function () {
          reject(new Error("Could not read " + f.name));
        };
        reader.readAsText(f);
      });
    }));
  }

  function cmpDatasetsFor(keys) {
    if (!cmpGraph) return [];
    return keys.map(function (k) {
      return cmpGraph.datasets.filter(function (d) { return d.key === k; })[0];
    }).filter(Boolean);
  }

  function cmpGraphSpec(groupKey, idx) {
    if (!cmpGraph) return null;
    if (groupKey === "extra" && idx === "quantcmp") {
      return { id: "cmp.quantcmp", kind: "quantcmp", datasets: cmpGraph.datasets, sync: "cmp", file: "compare_quantiles_customized",
        extra: cmpRef ? { reference: cmpRef } : null, stateKey: cmpRef ? "ref:" + cmpRef.key : "" };
    }
    if (groupKey === "extra" && idx === "q3diff") {
      if (!cmpRef) return null;
      return { id: "cmp.q3diff", kind: "q3diff", datasets: cmpGraph.datasets, sync: "cmp", file: "compare_difference_to_reference_customized",
        extra: { reference: cmpRef }, stateKey: "ref:" + cmpRef.key };
    }
    const chart = (cmpStore[groupKey] || [])[Number(idx)];
    if (!chart || !chart.graph) return null;
    const g = chart.graph;
    return {
      id: g.id,
      kind: g.kind,
      datasets: cmpDatasetsFor(g.keys),
      sync: g.sync,
      extra: g.kind === "flow" ? { flow: cmpGraph.flow, flow_specs: cmpGraph.flow_specs } : null,
      staticPng: { b64: chart.png, filename: chart.filename },
      file: String(chart.filename || g.id).replace(".png", "") + "_customized"
    };
  }

  /* ----- reference batch (Delta D-values, Delta Q3 difference graph) ----- */
  function fmtRefNum(v, d) {
    return typeof v === "number" && isFinite(v) ? v.toFixed(d) : "\u2014";
  }
  function fmtRefSigned(v, d) {
    if (!(typeof v === "number" && isFinite(v))) return "\u2014";
    const t = Math.abs(v) < 0.5 * Math.pow(10, -d) ? 0 : v;
    return (t > 0 ? "+" : t < 0 ? "\u2212" : "\u00b1") + Math.abs(t).toFixed(d);
  }

  function populateRefSelect() {
    const card = $("cmp-ref-card");
    const sel = $("cmp-ref");
    if (!card || !sel) return;
    const ds = cmpGraph && Array.isArray(cmpGraph.datasets) ? cmpGraph.datasets : [];
    if (!ds.some(function (d) { return d.key === cmpRefKey; })) cmpRefKey = "";
    sel.innerHTML = '<option value="">No reference batch</option>' + ds.map(function (d) {
      return '<option value="' + escapeHtml(d.key) + '"' + (d.key === cmpRefKey ? " selected" : "") + ">" + escapeHtml(d.name) + "</option>";
    }).join("");
    card.classList.toggle("hidden", ds.length < 2);
  }

  function renderRefTable() {
    const box = $("cmp-ref-result");
    const err = $("error-cmp-ref");
    if (!box) return;
    if (!cmpRef) {
      box.classList.add("hidden");
      return;
    }
    if (err) err.classList.add("hidden");
    const names = {};
    (cmpGraph ? cmpGraph.datasets : []).forEach(function (d) { names[d.key] = d.name; });
    $("cmp-ref-head").innerHTML = "<tr><th>Batch</th><th>D10 [&micro;m]</th><th>&Delta;D10 [&micro;m]</th><th>D50 [&micro;m]</th>" +
      "<th>&Delta;D50 [&micro;m]</th><th>&Delta;D50 [%]</th><th>D90 [&micro;m]</th><th>&Delta;D90 [&micro;m]</th><th>&Delta;Span [&micro;m]</th>" +
      "<th>Largest |&Delta;Q<sub>3</sub>| (measured range)</th><th>Interpretation</th></tr>";
    $("cmp-ref-body").innerHTML = cmpRef.results.map(function (r) {
      const nm = escapeHtml(names[r.key] || r.key);
      if (!r.ok) return "<tr><td>" + nm + '</td><td colspan="10">' + escapeHtml(r.error) + "</td></tr>";
      const q = {};
      r.quantiles.forEach(function (z) { q[z.name] = z; });
      if (r.is_reference) {
        return "<tr><td><strong>" + nm + "</strong> (reference)</td><td>" + fmtRefNum(q.D10.value, 1) + "</td><td>&mdash;</td><td>" + fmtRefNum(q.D50.value, 1) +
          "</td><td>&mdash;</td><td>&mdash;</td><td>" + fmtRefNum(q.D90.value, 1) + "</td><td>&mdash;</td><td>&mdash;</td><td>&mdash;</td><td>Reference</td></tr>";
      }
      const d50 = q.D50.delta_um;
      const tol = 0.005 * Math.abs(q.D50.ref_value || 0);
      const interp = Math.abs(d50) <= tol ? "D50 practically equal" : (d50 > 0 ? "coarser than reference" : "finer than reference");
      const mx = r.max_abs ? fmtRefSigned(r.max_abs.dq3, 1) + " pp at " + fmtRefNum(r.max_abs.x, 0) + " &micro;m" : "&mdash;";
      return "<tr><td>" + nm + "</td><td>" + fmtRefNum(q.D10.value, 1) + "</td><td>" + fmtRefSigned(q.D10.delta_um, 1) + "</td><td>" + fmtRefNum(q.D50.value, 1) +
        "</td><td><strong>" + fmtRefSigned(d50, 1) + "</strong></td><td>" + fmtRefSigned(q.D50.delta_rel_pct, 1) + "</td><td>" + fmtRefNum(q.D90.value, 1) +
        "</td><td>" + fmtRefSigned(q.D90.delta_um, 1) + "</td><td>" + fmtRefSigned(r.delta_span_um, 1) + "</td><td>" + mx + "</td><td>" + interp + "</td></tr>";
    }).join("");
    box.classList.remove("hidden");
  }

  // Asks the Python backend for the differences to the selected reference (no rendering)
  async function loadReference() {
    const err = $("error-cmp-ref");
    if (err) err.classList.add("hidden");
    if (!cmpRefKey || !cmpGraph || !Array.isArray(cmpGraph.datasets) || cmpGraph.datasets.length < 2) {
      cmpRef = null;
      renderRefTable();
      return;
    }
    try {
      const data = await postJson("/api/graph_reference", {
        reference: cmpRefKey,
        items: cmpGraph.datasets.map(function (d) {
          return { key: d.key, x: d.grid.x, q3: d.grid.q3, mode: d.interpolation_mode };
        })
      });
      cmpRef = { key: data.reference, results: data.results };
    } catch (e) {
      cmpRef = null;
      if (err) {
        err.textContent = e.message || "Reference comparison failed.";
        err.classList.remove("hidden");
      }
    }
    renderRefTable();
  }

  function diffCardHtml() {
    return '<div class="card chart-card" id="cmp-diff-card"><h3>Difference to reference batch &Delta;Q<sub>3</sub>(x)</h3>' +
      '<div class="g5g-slot" data-grp="extra" data-idx="q3diff"></div></div>';
  }

  // Adds / removes the difference graph and updates the quantile graph in place
  // (the other graphs keep their zoom, pins and read-outs).
  function refreshReferenceGraphs() {
    if (!interactiveGraphs() || !cmpGraph) return;
    const container = $("cmp-combined");
    let card = $("cmp-diff-card");
    if (cmpRef && !card) {
      const qSlot = container.querySelector('.g5g-slot[data-grp="extra"][data-idx="quantcmp"]');
      const anchor = qSlot ? qSlot.closest(".chart-card") : null;
      const tmp = document.createElement("div");
      tmp.innerHTML = diffCardHtml();
      card = tmp.firstChild;
      if (anchor) anchor.insertAdjacentElement("afterend", card);
      else container.appendChild(card);
    } else if (!cmpRef && card) {
      window.G5Graphs.unmountWithin(card);
      card.remove();
    }
    container.querySelectorAll('.g5g-slot[data-grp="extra"][data-mounted]').forEach(function (slot) {
      const spec = cmpGraphSpec("extra", slot.getAttribute("data-idx"));
      if (spec) window.G5Graphs.mount(slot, spec);
    });
    mountCompareSlots(container);
  }

  async function setReference(key) {
    cmpRefKey = key || "";
    await loadReference();
    refreshReferenceGraphs();
  }

  function mountCompareSlots(container) {
    if (!interactiveGraphs() || !container || container.offsetParent === null) return;
    container.querySelectorAll(".g5g-slot:not([data-mounted])").forEach(function (slot) {
      const spec = cmpGraphSpec(slot.getAttribute("data-grp"), slot.getAttribute("data-idx"));
      if (spec) window.G5Graphs.mount(slot, spec);
    });
    window.G5Graphs.resizeWithin(container);
  }

  function allCompareGraphSpecs() {
    const specs = [];
    cmpStore.combined.forEach(function (_c, i) {
      const s = cmpGraphSpec("combined", i);
      if (s) specs.push(s);
    });
    const q = cmpGraphSpec("extra", "quantcmp");
    if (q) specs.push(q);
    const qd = cmpGraphSpec("extra", "q3diff");
    if (qd) specs.push(qd);
    cmpStore.individual.forEach(function (_c, i) {
      const s = cmpGraphSpec("individual", i);
      if (s) specs.push(s);
    });
    return specs;
  }

  function renderCompareChartCard(chart, groupKey, idx) {
    if (interactiveGraphs() && cmpGraph && chart.graph) {
      return (
        '<div class="card chart-card"><h3>' + escapeHtml(chart.title) + "</h3>" +
        '<div class="g5g-slot" data-grp="' + groupKey + '" data-idx="' + idx + '"></div></div>'
      );
    }
    return (
      '<div class="card chart-card"><h3>' + escapeHtml(chart.title) + "</h3>" +
      '<img class="chart-img" alt="' + escapeHtml(chart.title) + '" src="data:image/png;base64,' + chart.png + '">' +
      '<div class="chart-actions"><button type="button" class="btn btn-secondary btn-dl" data-grp="' + groupKey + '" data-idx="' + idx + '">&#11015; Download PNG</button></div></div>'
    );
  }

  function renderCompareCombined() {
    const container = $("cmp-combined");
    const interactive = interactiveGraphs() && !!cmpGraph;
    if (interactive) {
      window.G5Graphs.unmountWithin(container);
    }
    let html = "";
    cmpStore.combined.forEach(function (chart, idx) {
      if (chart.variant && chart.variant !== cmpHistMode) {
        return;
      }
      html += renderCompareChartCard(chart, "combined", idx);
      if (interactive && idx === 0) {
        html +=
          '<div class="card chart-card"><h3>Quantile comparison D10 / D50 / D90</h3>' +
          '<div class="g5g-slot" data-grp="extra" data-idx="quantcmp"></div></div>';
        if (cmpRef) html += diffCardHtml();
      }
    });
    container.innerHTML = html;
    container.classList.toggle("g5-interactive", interactive);
    mountCompareSlots(container);
  }

  function setCompareHistMode(mode) {
    cmpHistMode = mode;
    $("cmp-hist-grouped").classList.toggle("active", mode === "grouped");
    $("cmp-hist-panels").classList.toggle("active", mode === "panels");
    renderCompareCombined();
  }

  function renderCompareIndividual() {
    const interactive = interactiveGraphs() && !!cmpGraph;
    if (interactive) {
      window.G5Graphs.unmountWithin($("cmp-individual"));
    }
    $("cmp-individual").innerHTML = cmpStore.detail.map(function (d) {
      const kpis = d.kpis.map(function (k) {
        return '<div class="kpi-card' + (k[2] ? " kpi-highlight" : "") + '"><span class="kpi-label">' + escapeHtml(k[0]) + '</span><span class="kpi-value">' + escapeHtml(k[1]) + "</span></div>";
      }).join("");
      const charts = d.charts.map(function (ci) {
        return renderCompareChartCard(cmpStore.individual[ci], "individual", ci);
      }).join("");
      const head = "<tr>" + d.table_header.map(function (h) { return "<th>" + escapeHtml(h) + "</th>"; }).join("") + "</tr>";
      const body = d.table_rows.map(function (r) {
        return "<tr>" + r.map(function (c) { return "<td>" + escapeHtml(c) + "</td>"; }).join("") + "</tr>";
      }).join("");
      return (
        '<div class="batch-head"><span class="batch-swatch" style="background:' + escapeHtml(d.color) + '"></span>' + escapeHtml(d.name) + "</div>" +
        (d.extra.length ? '<div class="batch-extra">' + escapeHtml(d.extra.join("  |  ")) + "</div>" : "") +
        (d.note ? '<div class="alert alert-info">' + escapeHtml(d.note) + "</div>" : "") +
        '<div class="kpi-grid kpi-grid-6">' + kpis + "</div>" +
        '<div class="charts-grid' + (interactive ? " g5-interactive" : "") + '">' + charts + "</div>" +
        '<div class="card"><h3>Sieve Analysis Summary Table</h3><div class="table-scroll"><table class="data-table"><thead>' + head + "</thead><tbody>" + body + "</tbody></table></div></div>"
      );
    }).join("");
  }

  function setCompareDisplayMode(mode) {
    const isCombined = mode === "combined";
    $("cmp-combined").classList.toggle("hidden", !isCombined);
    $("cmp-individual").classList.toggle("hidden", isCombined);
    $("cmp-mode-combined").classList.toggle("active", isCombined);
    $("cmp-mode-individual").classList.toggle("active", !isCombined);
    const histToggle = $("cmp-hist-toggle");
    if (histToggle) {
      histToggle.classList.toggle("hidden", !isCombined);
    }
    mountCompareSlots(isCombined ? $("cmp-combined") : $("cmp-individual"));
  }

  async function runCompareBatches() {
    clearError("compare");
    if (cmpFiles.length < 1) {
      showError("compare", "Add at least 1 sieve CSV file.");
      return;
    }
    const btn = $("btn-cmp-run");
    btn.disabled = true;
    try {
      const data = await postJson("/api/compare", {
        files: cmpFiles,
        x_max_um: $("cmp-xmax").value.trim(),
        interp_mode: $("cmp-interp").value,
        limits: collectLimitInputs("cmp", LIMIT_DEFS_COMPARE)
      });
      cmpStore.combined = data.combined || [];
      cmpStore.individual = data.individual || [];
      cmpStore.detail = data.detail || [];
      cmpGraph = data.graph || null;
      cmpZipData = { b64: data.zip, name: data.zip_name };
      // Keep the chosen reference batch when the same batch is still present
      populateRefSelect();
      await loadReference();
      const customZipBtn = $("btn-cmp-zip-custom");
      if (customZipBtn) {
        customZipBtn.classList.toggle("hidden", !(interactiveGraphs() && cmpGraph));
      }

      const hasGrouped = cmpStore.combined.some(function (c) { return c.variant === "grouped"; });
      $("cmp-hist-grouped").classList.toggle("hidden", !hasGrouped);
      if (!hasGrouped) {
        cmpHistMode = "panels";
      } else if (cmpHistMode !== "panels") {
        cmpHistMode = "grouped";
      }
      setCompareHistMode(cmpHistMode);
      renderCompareIndividual();
      renderLimitStatusTable($("cmp-table-head"), $("cmp-table-body"), data.table_header || [], data.table_rows || []);
      $("results-compare").classList.remove("hidden");
      setCompareDisplayMode("combined");
    } catch (err) {
      showError("compare", err.message || "Comparison failed.");
    } finally {
      btn.disabled = false;
    }
  }

  function initCompareTab() {
    if (!$("panel-compare")) return;
    const limSlot = $("cmp-limits-slot");
    if (limSlot) {
      limSlot.innerHTML = buildLimitsHtml("cmp", LIMIT_DEFS_COMPARE);
    }

    $("cmp-file-input").addEventListener("change", async function (e) {
      const selected = e.target.files;
      if (!selected || selected.length === 0) return;
      clearError("compare");
      try {
        const added = await readUploadedCsvFiles(selected);
        cmpFiles = cmpFiles.concat(added).slice(0, 10);
        renderCompareFileList();
        e.target.value = "";
        setCompareStatus(added.length + " file(s) loaded - comparing ...");
        await runCompareBatches();
        setCompareStatus("");
      } catch (err) {
        setCompareStatus("");
        showError("compare", err.message || "Could not read selected CSV files.");
      }
      e.target.value = "";
    });

    $("cmp-file-list").addEventListener("click", function (e) {
      const idx = e.target.getAttribute("data-rm");
      if (idx !== null) {
        cmpFiles.splice(Number(idx), 1);
        renderCompareFileList();
      }
    });

    $("btn-cmp-clear").addEventListener("click", function () {
      if (interactiveGraphs()) {
        window.G5Graphs.unmountWithin($("results-compare"));
      }
      cmpFiles = [];
      cmpRefKey = "";
      cmpRef = null;
      renderRefTable();
      $("cmp-ref-card").classList.add("hidden");
      renderCompareFileList();
      clearError("compare");
      setCompareStatus("");
      $("results-compare").classList.add("hidden");
    });

    $("btn-cmp-demo").addEventListener("click", async function () {
      clearError("compare");
      try {
        const a = await postJson("/api/sample", { sample: "sieve_pd01" });
        const b = await postJson("/api/sample", { sample: "sieve_reference" });
        cmpFiles = [
          { name: "PD01_sample.csv", text: a.csv_text },
          { name: "Reference_sample.csv", text: b.csv_text }
        ];
        renderCompareFileList();
        await runCompareBatches();
      } catch (err) {
        showError("compare", err.message || "Could not load sample files.");
      }
    });

    $("btn-cmp-run").addEventListener("click", runCompareBatches);
    $("cmp-ref").addEventListener("change", function (e) { setReference(e.target.value); });
    $("cmp-hist-grouped").addEventListener("click", function () { setCompareHistMode("grouped"); });
    $("cmp-hist-panels").addEventListener("click", function () { setCompareHistMode("panels"); });
    $("cmp-mode-combined").addEventListener("click", function () { setCompareDisplayMode("combined"); });
    $("cmp-mode-individual").addEventListener("click", function () { setCompareDisplayMode("individual"); });
    $("btn-cmp-zip").addEventListener("click", function () {
      if (cmpZipData) {
        saveBase64File(cmpZipData.b64, cmpZipData.name, "application/zip");
      }
    });
    $("btn-cmp-zip-custom").addEventListener("click", function () {
      if (cmpZipData && interactiveGraphs()) {
        downloadZipWithCustomGraphs(cmpZipData.b64, cmpZipData.name, allCompareGraphSpecs(), $("btn-cmp-zip-custom"));
      }
    });
    $("results-compare").addEventListener("click", function (e) {
      const btn = e.target.closest(".btn-dl");
      if (!btn) return;
      const group = cmpStore[btn.getAttribute("data-grp")];
      const chart = group ? group[Number(btn.getAttribute("data-idx"))] : null;
      if (chart) {
        saveBase64File(chart.png, chart.filename, "image/png");
      }
    });
  }

  /* -----------------------------------------------------------------------
   * BOOTSTRAP
   * --------------------------------------------------------------------- */
  document.addEventListener("DOMContentLoaded", function () {
    initTabs();
    if (window.G5Graphs) {
      window.G5Graphs.init();
    }

    // Tab 1: Sieve Analysis + Report Options
    initSieveReportOptions();
    $("sieve-csv-input").addEventListener("change", handleSieveCsvUpload);
    $("btn-load-pd01").addEventListener("click", function () { loadSieveSample("sieve_pd01"); });
    $("btn-load-ref").addEventListener("click", function () { loadSieveSample("sieve_reference"); });
    $("btn-add-sieve-row").addEventListener("click", addSieveRow);
    $("btn-calc-sieve").addEventListener("click", calculateSieve);

    // Tab 2: Carr & Hausner
    $("btn-calc-carr").addEventListener("click", calculateCarr);
    $("btn-example-carr").addEventListener("click", loadCarrExample);

    // Tab 3: Angle of Repose
    $("angle-unit").addEventListener("change", updateAngleUnitLabels);
    $("btn-calc-angle").addEventListener("click", calculateAngle);
    $("btn-example-angle").addEventListener("click", loadAngleExample);

    // Tab 4: Orifice Flow Rate
    $("flow-method").addEventListener("change", syncFlowMethodInputs);
    $("btn-calc-flow").addEventListener("click", calculateFlowRate);
    $("btn-example-flow").addEventListener("click", loadFlowExample);
    syncFlowMethodInputs();

    // Tab 5: Batch Flowability CSV
    $("batch-csv-input").addEventListener("change", handleBatchCsvUpload);
    $("btn-load-course-csv").addEventListener("click", loadCourseBatchDataset);
    $("btn-analyze-batch").addEventListener("click", analyzeBatchCsv);

    // Tab 6: Multi-Batch Sieve Comparison
    initCompareTab();

    // Quit button
    $("btn-quit").addEventListener("click", quitServer);

    // Load external experiment diagrams/photos from media/ subdirectory
    loadExperimentMedia();

    // Auto-load PD01 sieve sample for immediate one-click evaluation
    loadSieveSample("sieve_pd01");
  });
})();
"""

# >>> BEGIN EMBEDDED GRAPH ASSETS
CSS_GRAPHS: str = r"""/* ---- Interactive graph system (graphs.js) ---- */
.charts-grid.g5-interactive { grid-template-columns: 1fr; }
.g5g-slot { min-height: 120px; }
.g5g { position: relative; }
.g5g-toolbar { display: flex; flex-wrap: wrap; gap: 5px; align-items: center; margin: 0 0 8px; }
.g5g-btn {
  appearance: none; border: 1px solid var(--border-strong); background: var(--surface-alt); color: var(--text);
  border-radius: 6px; padding: 5px 10px; font-size: 0.8rem; font-weight: 600; font-family: inherit; cursor: pointer; line-height: 1.25;
}
.g5g-btn:hover:not(:disabled) { border-color: var(--primary); color: var(--primary); background: var(--primary-soft); }
.g5g-btn:disabled { opacity: 0.5; cursor: not-allowed; }
.g5g-btn.is-on { background: var(--primary); border-color: var(--primary); color: #ffffff; }
.g5g-btn-main { background: var(--accent-soft); border-color: #c9c0db; color: var(--accent); }
.g5g-seg { display: inline-flex; }
.g5g-seg .g5g-btn { border-radius: 0; }
.g5g-seg .g5g-btn:first-child { border-radius: 6px 0 0 6px; }
.g5g-seg .g5g-btn:last-child { border-radius: 0 6px 6px 0; border-left: none; }
.g5g-sep { flex: 1 1 auto; }
.g5g-grp { display: inline-flex; flex-wrap: wrap; gap: 5px; align-items: center; padding-right: 8px; margin-right: 3px; border-right: 1px solid var(--border); }
.g5g-grp:last-of-type { border-right: none; }
.g5g-more { position: relative; display: inline-block; }
.g5g-menu { position: absolute; right: 0; top: calc(100% + 4px); z-index: 30; min-width: 250px; padding: 6px; background: var(--surface);
  border: 1px solid var(--border-strong); border-radius: 8px; box-shadow: 0 8px 22px rgba(28, 40, 37, 0.18); display: flex; flex-direction: column; gap: 3px; }
.g5g-menu .g5g-btn { text-align: left; width: 100%; border-color: transparent; background: transparent; }
.g5g-menu .g5g-btn.is-on { background: var(--primary-soft); color: var(--primary); border-color: transparent; }
.g5g-menu .g5g-menu-sep { border-top: 1px solid var(--border); margin: 3px 0; }
.g5g-menu .g5g-menu-hint { display: block; font-weight: 400; font-size: 0.74rem; color: var(--text-muted); }
.g5g-querying .g5g-plot .nsewdrag, .g5g-querying .g5g-plot .draglayer { cursor: crosshair !important; }
.g5g-querying .g5g-plotwrap { box-shadow: 0 0 0 3px var(--primary); }
.g5g-nosub .gtitle-subtitle { display: none; }
/* Screen-reader-only text (graph summary, live announcements) */
.g5g-sr { position: absolute !important; width: 1px; height: 1px; padding: 0; margin: -1px; overflow: hidden; clip: rect(0, 0, 0, 0); white-space: nowrap; border: 0; }
.g5g-plotwrap:focus { outline: none; }
.g5g-plotwrap:focus-visible { outline: 3px solid var(--accent); outline-offset: 2px; }
.g5g-tableview { margin-top: 6px; border: 1px solid var(--border); border-radius: 7px; font-size: 0.85rem; }
.g5g-tableview > summary { cursor: pointer; padding: 6px 10px; font-weight: 600; color: var(--accent); }
.g5g-tableview[open] > summary { border-bottom: 1px solid var(--border); }
.g5g-tableview .g5g-tablewrap { max-height: 420px; overflow: auto; margin: 8px 10px 10px; }
.g5g-tableview caption { text-align: left; padding: 6px 8px; font-weight: 600; color: var(--text); }
.g5g-tableview .g5g-table th { position: sticky; top: 0; z-index: 1; }
.g5g-table td.g5g-num { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
.g5g-navhint { font-size: 0.78rem; color: var(--text-muted); margin: 4px 0 0; }
/* Live read-out while hovering in "Read values" mode */
.g5g-livelayer { position: absolute; inset: 0; pointer-events: none; z-index: 5; }
.g5g-live-vline { position: absolute; width: 0; border-left: 1.5px dashed #c0392b; }
.g5g-live-hline { position: absolute; height: 0; border-top: 1px dotted #c0392b; }
.g5g-live-dot { position: absolute; width: 12px; height: 12px; margin: -6px 0 0 -6px; border-radius: 50%; border: 2px solid #ffffff; box-shadow: 0 0 0 1px rgba(0, 0, 0, 0.45); }
.g5g-live-tip { position: absolute; background: rgba(255, 255, 255, 0.97); border: 1px solid var(--border-strong); border-radius: 6px; padding: 6px 9px;
  font-size: 0.8rem; line-height: 1.45; box-shadow: 0 4px 14px rgba(0, 0, 0, 0.16); white-space: nowrap; color: var(--text); }
.g5g-live-tip .g5g-live-sw { display: inline-block; width: 9px; height: 9px; border-radius: 50%; margin-right: 5px; vertical-align: 0; }
.g5g-live-tip i { color: var(--text-muted); }
.g5g-key { display: flex; flex-wrap: wrap; gap: 6px 14px; align-items: center; margin-top: 6px; font-size: 0.8rem; color: var(--text-muted); }
.g5g-key-item { display: inline-flex; align-items: center; gap: 5px; }
.g5g-read { margin-top: 6px; border: 1px solid var(--border); border-radius: 7px; background: var(--surface-alt); font-size: 0.85rem; }
.g5g-read > summary { cursor: pointer; padding: 6px 10px; font-weight: 600; color: var(--accent); }
.g5g-read[open] > summary { border-bottom: 1px solid var(--border); }
.g5g-read ul { margin: 8px 12px 8px 30px; padding: 0; }
.g5g-read li { margin: 3px 0; line-height: 1.4; }
.g5g-read .g5g-read-notes { margin: 0 12px 10px; padding: 8px 10px; border-left: 3px solid var(--warn-border); background: var(--warn-bg); color: var(--warn-text); border-radius: 4px; }
.g5g-read .g5g-read-notes p { margin: 3px 0; }
.g5g-mini { border: 1px solid var(--border-strong); background: #fff; border-radius: 5px; padding: 1px 7px; font-size: 0.78rem; cursor: pointer; font-family: inherit; color: var(--text); }
.g5g-mini:hover:not(:disabled) { border-color: var(--primary); color: var(--primary); }
.g5g-plotwrap { position: relative; width: 100%; border: 1px solid var(--border); border-radius: 6px; background: #fff; overflow: hidden; }
.g5g-plotwrap.g5g-fixedwidth { overflow-x: auto; }
.g5g-plot { width: 100%; }
.g5g-editing .g5g-plotwrap { box-shadow: 0 0 0 3px rgba(75, 63, 99, 0.35); }
.g5g-notes { margin-top: 6px; }
.g5g-note { font-size: 0.78rem; color: var(--text-muted); margin: 2px 0; }
.g5g-note-err, .g5g-err { color: var(--danger); }
.g5g-close-max { position: absolute; top: 6px; right: 8px; z-index: 5; }
.g5g.g5g-max { position: fixed; inset: 0; z-index: 60; background: var(--surface); padding: 12px 16px; overflow: auto; }
body.g5g-has-max { overflow: hidden; }
body.g5g-drawer-open .g5g.g5g-max { right: 400px; }
.g5g-inspector { margin-top: 10px; padding: 12px; border: 1px solid var(--border); border-radius: 8px; background: var(--surface-alt); font-size: 0.85rem; }
.g5g-insp-head, .g5g-query-row { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-bottom: 8px; }
.g5g-inl { display: inline-flex; align-items: center; gap: 4px; font-weight: 600; }
.g5g-inl input[type="text"] { width: 90px; padding: 4px 6px; border: 1px solid var(--border-strong); border-radius: 5px; font-family: inherit; }
.g5g-inl select { padding: 3px 5px; border: 1px solid var(--border-strong); border-radius: 5px; font-family: inherit; }
.g5g-hint { font-size: 0.76rem; color: var(--text-muted); font-weight: 400; }
.g5g-query, .g5g-pins { border-top: 1px dashed var(--border-strong); padding-top: 8px; margin-top: 8px; }
.g5g-tablewrap { overflow-x: auto; border: 1px solid var(--border); border-radius: 6px; background: #fff; }
.g5g-table { width: 100%; border-collapse: collapse; font-size: 0.8rem; }
.g5g-table th, .g5g-table td { padding: 5px 8px; border-bottom: 1px solid var(--border); text-align: left; vertical-align: top; }
.g5g-table th { background: var(--surface-alt); font-weight: 700; }
.g5g-type { display: inline-block; padding: 1px 7px; border-radius: 999px; font-size: 0.72rem; font-weight: 700; border: 1px solid transparent; }
.g5g-type-measured { background: var(--good-bg); color: var(--good-text); border-color: var(--good-border); }
.g5g-type-calculated { background: var(--info-bg); color: var(--info-text); border-color: var(--info-border); }
.g5g-type-interpolated { background: var(--accent-soft); color: var(--accent); border-color: #c9c0db; }
.g5g-type-assumed { background: var(--warn-bg); color: var(--warn-text); border-color: var(--warn-border); }
.g5g-type-definition { background: var(--neutral-bg); color: var(--neutral-text); border-color: var(--neutral-border); }
/* Customization drawer */
.g5g-drawer { position: fixed; top: 0; right: 0; bottom: 0; width: 400px; max-width: 100vw; z-index: 70; background: var(--surface);
  border-left: 1px solid var(--border-strong); box-shadow: -8px 0 24px rgba(28, 40, 37, 0.14); display: flex; flex-direction: column; font-size: 0.85rem; }
.g5d-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 8px; padding: 12px 14px 8px; border-bottom: 1px solid var(--border); }
.g5d-title { font-weight: 700; color: var(--accent); font-size: 1rem; }
.g5d-sub { font-size: 0.75rem; color: var(--text-muted); }
.g5d-adv { display: flex; align-items: center; gap: 6px; padding: 6px 14px; font-size: 0.8rem; font-weight: 600; border-bottom: 1px solid var(--border); background: var(--surface); }
.g5d-adv .g5d-hint { margin: 0; font-weight: 400; }
.g5d-sec .g5d-sec { margin: 6px 10px 8px; }
.g5d-x { border: none; background: transparent; font-size: 1.5rem; line-height: 1; cursor: pointer; color: var(--text-muted); }
.g5d-tabs { display: flex; flex-wrap: wrap; gap: 3px; padding: 8px 10px; border-bottom: 1px solid var(--border); background: var(--surface-alt); }
.g5d-tabs button { border: 1px solid var(--border); background: #fff; border-radius: 5px; padding: 3px 7px; font-size: 0.74rem; font-weight: 600; cursor: pointer; font-family: inherit; color: var(--text); }
.g5d-tabs button.is-on { background: var(--accent); border-color: var(--accent); color: #fff; }
.g5d-body { flex: 1 1 auto; overflow-y: auto; padding: 10px 14px 20px; }
.g5d-sec { border: 1px solid var(--border); border-radius: 7px; margin: 0 0 10px; background: #fff; }
.g5d-sec > summary { cursor: pointer; padding: 7px 10px; font-weight: 700; color: var(--text); display: flex; align-items: center; gap: 6px; }
.g5d-sec > *:not(summary) { margin-left: 10px; margin-right: 10px; }
.g5d-sec[open] > summary { border-bottom: 1px solid var(--border); margin-bottom: 6px; }
.g5d-row { display: grid; grid-template-columns: 128px 1fr; gap: 4px 8px; align-items: center; margin: 5px 10px; }
.g5d-row > label { font-weight: 600; font-size: 0.78rem; color: var(--text-muted); }
.g5d-ctl { display: flex; flex-wrap: wrap; align-items: center; gap: 5px; min-width: 0; }
.g5d-ctl input[type="text"], .g5d-ctl input[type="number"], .g5d-ctl select, .g5d-actions input[type="text"], .g5d-actions select {
  flex: 1 1 120px; min-width: 0; padding: 4px 6px; border: 1px solid var(--border-strong); border-radius: 5px; font-family: inherit; font-size: 0.82rem; }
.g5d-ctl input.g5d-hex { flex: 0 0 78px; font-family: ui-monospace, Menlo, Consolas, monospace; }
.g5d-ctl input.g5d-half { flex: 1 1 60px; }
.g5d-ctl input[type="color"] { width: 34px; height: 26px; padding: 0; border: 1px solid var(--border-strong); border-radius: 5px; background: #fff; }
.g5d-ctl input[type="range"] { flex: 1 1 100px; accent-color: var(--primary); }
.g5d-ctl output { min-width: 34px; font-variant-numeric: tabular-nums; font-size: 0.78rem; }
.g5d-chk { display: inline-flex; align-items: center; gap: 4px; margin-right: 6px; font-size: 0.8rem; }
.g5d-hint { grid-column: 1 / -1; font-size: 0.74rem; color: var(--text-muted); margin: 0 0 2px; }
p.g5d-hint { margin: 4px 10px 8px; }
.g5d-actions { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; margin: 8px 10px; }
.g5d-foot { border-top: 1px solid var(--border); padding-top: 10px; margin-top: 6px; }
.g5d-sw { display: inline-block; width: 12px; height: 12px; border-radius: 3px; border: 1px solid rgba(0, 0, 0, 0.2); flex: 0 0 auto; }
.g5d-lgrow { display: flex; align-items: center; gap: 6px; margin: 5px 10px; flex-wrap: wrap; }
.g5d-lgrow input[type="text"] { flex: 1 1 120px; min-width: 0; padding: 3px 6px; border: 1px solid var(--border-strong); border-radius: 5px; font-family: inherit; }
.g5d-lgrow input[type="color"] { width: 30px; height: 24px; padding: 0; }
.g5d-lgrow input.g5d-hex { width: 74px; padding: 3px 5px; border: 1px solid var(--border-strong); border-radius: 5px; font-family: ui-monospace, Menlo, Consolas, monospace; }
.g5d-lgrow select { padding: 3px; border: 1px solid var(--border-strong); border-radius: 5px; }
.g5d-lgname { flex: 1 1 100px; font-weight: 600; }
.g5d-chars { margin: 0 0 10px; display: flex; flex-wrap: wrap; gap: 3px; align-items: center; font-size: 0.78rem; font-weight: 600; }
.g5d-chars .g5d-hint { flex-basis: 100%; }
.g5d-btns { display: flex; flex-wrap: wrap; gap: 6px; margin: 8px 10px; }
.g5d-subhead { font-weight: 700; margin: 12px 0 6px; display: flex; gap: 8px; align-items: center; }
.g5d-coords { display: flex; gap: 4px; flex-wrap: wrap; }
.g5d-coords input { width: 76px; flex: 1 1 60px; }
.g5d-list { margin: 6px 10px 8px 26px; padding: 0; font-size: 0.8rem; }
.g5d-list li { margin: 4px 0; }
@media (min-width: 1300px) { body.g5g-drawer-open .container { margin-right: 410px; } }
#g5g-toasts { position: fixed; bottom: 18px; left: 50%; transform: translateX(-50%); z-index: 90; display: flex; flex-direction: column; gap: 6px; align-items: center; pointer-events: none; }
.g5g-toast { background: #1c2825; color: #fff; padding: 8px 14px; border-radius: 8px; font-size: 0.85rem; box-shadow: 0 6px 18px rgba(0, 0, 0, 0.25); max-width: 80vw; transition: opacity 0.6s; display: flex; gap: 12px; align-items: center; }
.g5g-toast-act { pointer-events: auto; appearance: none; border: 1px solid rgba(255, 255, 255, 0.7); background: transparent; color: #fff; border-radius: 5px; padding: 2px 10px; font: inherit; font-weight: 700; cursor: pointer; }
.g5g-toast-act:hover { background: rgba(255, 255, 255, 0.15); }
.g5g-toast-err { background: var(--danger); }
.g5g-toast-out { opacity: 0; }
.g5g-badge { position: absolute; bottom: 6px; left: 8px; z-index: 4; font-size: 0.72rem; font-weight: 600; color: #fff; background: var(--accent);
  padding: 2px 8px; border-radius: 999px; pointer-events: none; opacity: 0; transition: opacity 0.2s; }
.g5g-active .g5g-badge { opacity: 0.92; }
.g5g-active .g5g-plotwrap { box-shadow: 0 0 0 2px var(--accent); }
.g5g-wheelhint { position: absolute; left: 50%; top: 50%; transform: translate(-50%, -50%); z-index: 4; background: rgba(28, 40, 37, 0.82); color: #fff;
  padding: 8px 14px; border-radius: 8px; font-size: 0.85rem; pointer-events: none; opacity: 0; transition: opacity 0.25s; }
.g5g-wheelhint.is-on { opacity: 1; }
.g5g-help { margin: 0 0 8px; padding: 10px 12px; border: 1px solid var(--border); border-radius: 8px; background: var(--surface-alt); font-size: 0.82rem; }
.g5g-keys { border-collapse: collapse; margin: 6px 0; }
.g5g-keys td { padding: 3px 10px 3px 0; vertical-align: top; }
.g5g-keys kbd { display: inline-block; min-width: 18px; text-align: center; padding: 1px 5px; border: 1px solid var(--border-strong); border-bottom-width: 2px;
  border-radius: 4px; background: #fff; font-family: ui-monospace, Menlo, Consolas, monospace; font-size: 0.75rem; }
"""

JS_GRAPHS: str = r"""/* =============================================================================
 * Group 5 — Interactive graph rendering & customization system (graphs.js)
 * Offline: uses the locally served /vendor/plotly.min.js only.
 * Layers: (1) numerical data from the Python backend (unrounded JSON),
 *         (2) figure building from data + style (pure functions),
 *         (3) Plotly rendering & interaction, (4) style persistence,
 *         (5) data inspection & Q3 queries, (6) export.
 * Visual settings never modify the experimental datasets.
 * ========================================================================== */
(function () {
  "use strict";

  var G = {};
  window.G5Graphs = G;

  var LS_STYLES = "g5.graphs.styles.v1";
  var LS_PRESETS = "g5.graphs.presets.v1";
  var LS_PREFS = "g5.graphs.prefs.v1";
  var LS_CLIP = "g5.graphs.clipboard.v1";
  var SCHEMA = "g5-graph-style";
  var SCHEMA_VERSION = 1;
  var FONT_DEFAULT = "-apple-system, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif";
  var ORIGINAL_Q_COLOR = "#4b3f63";
  var COMPARE_COLORS = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948", "#52514e", "#8c8b85"];
  var OKABE_ITO = ["#0072B2", "#E69F00", "#009E73", "#CC79A7", "#56B4E9", "#D55E00", "#F0E442", "#000000", "#999999", "#882255"];
  // Default for multi-batch graphs: Okabe-Ito (distinguishable with colour-vision deficiencies);
  // the low-contrast yellow is moved to the end so it only appears with 10 batches.
  var MULTI_DEFAULT = ["#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#56B4E9", "#000000", "#882255", "#999999", "#F0E442"];
  var PUBLICATION = ["#000000", "#c0392b", "#1f5fa8", "#2e8b57", "#7b3f9e", "#8c564b", "#d4a017", "#5f6b6d", "#e377c2", "#17becf"];
  var DARK = ["#58c4f6", "#ff8f6b", "#6fdc8c", "#f6c344", "#d7a6ff", "#ff6b9a", "#4dd0c4", "#ff5c5c", "#cfcfcf", "#9ecbff"];
  var BW_LINES = ["#000000", "#3a3a3a", "#000000", "#5a5a5a", "#000000", "#3a3a3a", "#000000", "#5a5a5a", "#000000", "#3a3a3a"];
  var BW_FILLS = ["#2b2b2b", "#8a8a8a", "#c8c8c8", "#565656", "#adadad", "#e0e0e0", "#404040", "#9c9c9c", "#d4d4d4", "#6b6b6b"];
  var BW_DASHES = ["solid", "dash", "dot", "dashdot", "longdash", "solid", "dash", "dot", "dashdot", "longdash"];
  var BW_SYMBOLS = ["circle", "square", "triangle-up", "diamond", "x", "circle-open", "square-open", "triangle-up-open", "diamond-open", "cross"];

  var SYMBOLS = [
    ["circle", "Circle"], ["square", "Square"], ["triangle-up", "Triangle up"], ["triangle-down", "Triangle down"],
    ["triangle-left", "Triangle left"], ["triangle-right", "Triangle right"], ["diamond", "Diamond"], ["cross", "Cross (+)"],
    ["x", "Cross (×)"], ["star", "Star"], ["hexagon", "Hexagon"], ["pentagon", "Pentagon"],
    ["circle-open", "Circle (open)"], ["square-open", "Square (open)"], ["diamond-open", "Diamond (open)"],
    ["triangle-up-open", "Triangle (open)"]
  ];
  var DASHES = [["solid", "Solid"], ["dash", "Dashed"], ["dot", "Dotted"], ["dashdot", "Dash-dotted"], ["longdash", "Long dash"]];
  var FONTS = [
    [FONT_DEFAULT, "System sans-serif (app default)"], ["Arial, Helvetica, sans-serif", "Arial"],
    ["Helvetica, Arial, sans-serif", "Helvetica"], ["Calibri, Carlito, sans-serif", "Calibri"],
    ["Verdana, sans-serif", "Verdana"], ["'DejaVu Sans', Verdana, sans-serif", "DejaVu Sans"],
    ["'Times New Roman', Times, serif", "Times New Roman"], ["Georgia, serif", "Georgia"],
    ["'Courier New', Courier, monospace", "Courier New"]
  ];
  var SPECIAL_CHARS = ["µ", "Δ", "₃", "³", "²", "₁", "₀", "₅", "₉", "⁻", "°", "±", "·", "×", "≤", "≥", "α", "ρ", "σ", "<sub></sub>", "<sup></sup>"];

  // Short reading guides shown in the "How to read this graph" box below each graph
  var READ_HELP = {
    q3: [
      "Each marker is one sieve: Q₃(x) is the mass percentage of the sample that is <b>smaller</b> than the aperture x.",
      "The curve rises from fine (left) to coarse (right). A steep section means that much of the mass lies in that size range.",
      "D10 / D50 / D90 are the particle sizes below which 10 / 50 / 90 % of the mass lie – where the curve crosses 10 / 50 / 90 %.",
      "The dashed segment closes the curve at the assumed upper boundary x<sub>max</sub> (Q₃ = 100 %); it is not a measurement.",
      "Use <b>Read values</b> in the toolbar: move the mouse over the graph to see Q₃ at any size, click to keep it, or type a size or percentage below the graph (interpolated, never extrapolated)."
    ],
    q3d: [
      "Each bar is one sieve class (between two neighbouring apertures). Its height is the density q₃ = ΔQ₃ / Δx in % per µm.",
      "The highest bar marks the most frequent size range (mode); a narrow peak means a narrow size distribution.",
      "On a linear axis the bar <b>area</b> equals the mass share ΔQ₃ of the class.",
      "Vertical lines mark D10 / D50 / D90 taken from the cumulative curve Q₃."
    ],
    q3dmulti: [
      "Each bar is one sieve class; its height is the density q₃ = ΔQ₃ / Δx in % per µm.",
      "All batches use identical axes: compare where each peak lies (coarser = further right) and how wide it is (broader = less uniform).",
      "Vertical lines mark each batch's D50 (more quantiles in Edit Graph → Quantiles)."
    ],
    dq3grouped: [
      "Bars show the mass share ΔQ₃ of each sieve class per batch; the shares of one batch add up to 100 %.",
      "Classes are drawn as equally spaced categories – their true widths differ (see the tooltip).",
      "Compare which batch has more fines (left classes) or more coarse material (right classes)."
    ],
    quantcmp: [
      "Each row is one batch: the line runs from D10 to D90, the large marker is D50.",
      "A row further to the right is a coarser batch; a longer line means a broader distribution (larger span)."
    ],
    q3diff: [
      "Each curve shows ΔQ₃(x) = Q₃(batch) − Q₃(reference) in percentage points (pp) at the sieve apertures of both batches.",
      "Above zero: the batch has <b>more</b> mass below x – it is finer at this size. Below zero: it is coarser.",
      "The zero line is the reference batch. The further a curve lies from zero, the larger the difference in that size range.",
      "Dashed parts lie between the coarsest sieve and the assumed upper boundary x<sub>max</sub> – not measured.",
      "Values between measured apertures are interpolated with each batch's own method (the same as for D10/D50/D90); nothing is extrapolated."
    ],
    flow: [
      "One panel per flow parameter. The shaded green zone up to the dotted line labelled 'good ≤ …' is good flow or better (Ph. Eur. 2.9.36).",
      "For Carr index, Hausner ratio and angle of repose, <b>lower</b> values mean better flow – bars inside the green zone flow well.",
      "Hover over a bar for the Ph. Eur. rating; click it to pin the details."
    ]
  };

  // Value types that occur in each graph kind (shown as a key below the graph, 2f)
  var VALUE_TYPES = {
    measured: ["Measured", "experimental sieve aperture"],
    calculated: ["Calculated", "derived from measured masses"],
    calcflow: ["Calculated", "derived from measured volumes / cone dimensions"],
    interpolated: ["Interpolated", "D-values and read-outs between data points"],
    assumed: ["Assumed", "upper boundary x<sub>max</sub>, not measured"],
    definition: ["Definition", "collecting pan: 0 µm, Q₃ = 0 %"],
    difference: ["Difference", "Q₃(batch) − Q₃(reference), in percentage points"]
  };

  var KIND_INFO = {
    q3: { label: "Cumulative distribution Q₃", x: "size", y: "value", quantiles: true, hLines: true, query: true, bars: false },
    q3d: { label: "Density distribution q₃", x: "size", y: "value", quantiles: true, bars: true },
    q3dmulti: { label: "Density distribution q₃ (multi-batch)", x: "size", y: "value", quantiles: true, bars: true, barModes: [["panels", "One panel per batch (shared axes)"], ["overlay", "Overlaid (same axes, transparent)"]] },
    dq3grouped: { label: "Mass share per class ΔQ₃", x: "category", y: "value", bars: true, barModes: [["group", "Grouped bars side by side"], ["overlay", "Overlaid bars (transparent)"]] },
    quantcmp: { label: "Quantile comparison", x: "size", y: "category", quantiles: false },
    q3diff: { label: "Difference to reference ΔQ₃", x: "size", y: "value", quantiles: false, bars: false },
    flow: { label: "Flowability comparison", x: "multi", y: "category", bars: true }
  };

  /* ------------------------------------------------------------------------
   * Small utilities
   * ---------------------------------------------------------------------- */
  function isObj(v) { return v !== null && typeof v === "object" && !Array.isArray(v); }
  function clone(v) { return v === undefined ? undefined : JSON.parse(JSON.stringify(v)); }
  function esc(v) {
    return String(v == null ? "" : v).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }
  // Escaped text that still allows the scientific markup Plotly understands: <sub>, <sup>, <b>, <i>, <br>
  function rich(v) {
    return esc(v).replace(/&lt;(\/?)(sub|sup|b|i|br)\s*\/?&gt;/gi, function (_m, sl, t) { return "<" + sl + t.toLowerCase() + ">"; });
  }
  // Text safe inside a Plotly hovertemplate literal
  function hv(v) { return rich(v).replace(/%\{/g, "% {"); }
  function fin(v) { return typeof v === "number" && isFinite(v); }
  function num(v, fb) { var n = typeof v === "number" ? v : parseFloat(String(v).replace(",", ".")); return isFinite(n) ? n : fb; }
  function clamp(v, a, b) { return Math.max(a, Math.min(b, v)); }
  function fmt(v, d) {
    if (!fin(v)) return v == null ? "—" : String(v);
    var a = Math.abs(v);
    if (a !== 0 && (a >= 1e9 || a < Math.pow(10, -Math.max(d, 1)) / 2)) return v.toExponential(Math.max(d, 2));
    return v.toFixed(d);
  }
  function fmtQ(q) { return String(+q.toFixed(6)); }
  function log10(v) { return Math.log(v) / Math.LN10; }
  function hexToRgba(hex, a) {
    var h = String(hex || "").trim();
    var m = /^#([0-9a-f]{3}|[0-9a-f]{6})$/i.exec(h);
    if (!m) return h || "rgba(0,0,0," + a + ")";
    var s = m[1];
    if (s.length === 3) s = s[0] + s[0] + s[1] + s[1] + s[2] + s[2];
    return "rgba(" + parseInt(s.slice(0, 2), 16) + "," + parseInt(s.slice(2, 4), 16) + "," + parseInt(s.slice(4, 6), 16) + "," + a + ")";
  }
  function isHex(c) { return /^#([0-9a-f]{3}|[0-9a-f]{6})$/i.test(String(c || "")); }
  function safeName(s) { return String(s || "graph").replace(/[^A-Za-z0-9_.-]+/g, "_").replace(/^_+|_+$/g, "") || "graph"; }
  function lsGet(k, fb) { try { var v = window.localStorage.getItem(k); return v ? JSON.parse(v) : fb; } catch (_e) { return fb; } }
  function lsSet(k, v) { try { window.localStorage.setItem(k, JSON.stringify(v)); return true; } catch (_e) { return false; } }
  function debounce(fn, ms) { var t = null; return function () { var a = arguments, s = this; clearTimeout(t); t = setTimeout(function () { fn.apply(s, a); }, ms); }; }
  function uid() { return "a" + Date.now().toString(36) + Math.floor(Math.random() * 1e6).toString(36); }
  function csvCell(v) {
    var s = v == null ? "" : (typeof v === "number" ? (isFinite(v) ? String(v) : "") : String(v));
    return /[",\n\r;]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
  }
  function toCsv(rows) { return rows.map(function (r) { return r.map(csvCell).join(","); }).join("\r\n") + "\r\n"; }
  function b64FromBytes(bytes) {
    var bin = "", chunk = 0x8000;
    for (var i = 0; i < bytes.length; i += chunk) bin += String.fromCharCode.apply(null, bytes.subarray(i, i + chunk));
    return btoa(bin);
  }
  function bytesFromB64(b64) { var bin = atob(b64), out = new Uint8Array(bin.length); for (var i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i); return out; }
  function downloadBlob(blob, filename) {
    var url = URL.createObjectURL(blob);
    var a = document.createElement("a");
    a.href = url; a.download = filename;
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(function () { URL.revokeObjectURL(url); }, 2000);
  }
  // action (optional): { label: "Undo", fn: function () {...} } adds a button to the message
  function toast(msg, isErr, action) {
    var host = document.getElementById("g5g-toasts");
    if (!host) { host = document.createElement("div"); host.id = "g5g-toasts"; document.body.appendChild(host); }
    var t = document.createElement("div");
    t.className = "g5g-toast" + (isErr ? " g5g-toast-err" : "");
    var span = document.createElement("span");
    span.textContent = msg;
    t.appendChild(span);
    if (action && typeof action.fn === "function") {
      var b = document.createElement("button");
      b.type = "button"; b.className = "g5g-toast-act"; b.textContent = action.label || "Undo";
      b.addEventListener("click", function () { t.remove(); action.fn(); });
      t.appendChild(b);
    }
    host.appendChild(t);
    var stay = action ? 8000 : (isErr ? 6500 : 3200);
    setTimeout(function () { t.classList.add("g5g-toast-out"); }, stay);
    setTimeout(function () { t.remove(); }, stay + 700);
  }
  G.toast = toast;
  async function postJson(url, payload) {
    var resp = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload || {}) });
    var data;
    try { data = await resp.json(); } catch (_e) { throw new Error("Server returned an unreadable response (HTTP " + resp.status + ")."); }
    if (!data || data.ok === false) throw new Error((data && data.error) || ("Request failed (HTTP " + resp.status + ")."));
    return data;
  }
  async function copyText(text) {
    try { await navigator.clipboard.writeText(text); return true; } catch (_e) {
      var ta = document.createElement("textarea"); ta.value = text; ta.style.position = "fixed"; ta.style.opacity = "0";
      document.body.appendChild(ta); ta.select();
      var ok = false; try { ok = document.execCommand("copy"); } catch (_e2) { ok = false; }
      ta.remove(); return ok;
    }
  }

  G.available = function () {
    return !window.__G5_PLOTLY_MISSING && typeof window.Plotly === "object" && typeof window.Plotly.react === "function";
  };
  G.caps = { pdf_vector: false, pdf_raster: true };

  /* ------------------------------------------------------------------------
   * Style model: defaults, presets, sanitising of stored / imported settings
   * ---------------------------------------------------------------------- */
  function axisDefaults(type) {
    return {
      type: type, auto: true, min: "", max: "", ticks: "outside", tickLen: 5, minorTicks: type === "log", dtick: "",
      tickSize: 11, tickColor: "#444444", decimals: "", sci: false, tickAngle: "", lineColor: "#444444", lineWidth: 1,
      show: true, grid: true, minorGrid: type === "log", box: false
    };
  }

  function isMulti(ctx) { return ctx.datasets.length > 1; }

  function seriesDefaults(ctx, d, i) {
    var multi = isMulti(ctx);
    var bar = KIND_INFO[ctx.kind].bars;
    return {
      name: null, visible: true, color: multi ? MULTI_DEFAULT[i % 10] : (d.color || COMPARE_COLORS[i % 10]), width: multi ? 2.2 : 2.4, dash: "solid",
      opacity: 1, showLines: true, showMarkers: true, markerColor: "", markerSize: multi ? 6 : 7, symbol: d.symbol || "circle",
      markerLineColor: multi ? "#ffffff" : "", markerLineWidth: multi ? 1 : 0, showExt: true,
      fillColor: "", barOpacity: bar && ctx.kind !== "flow" ? (multi && ctx.kind !== "q3dmulti" ? 0.85 : 0.88) : 0.9,
      barLineColor: multi || ctx.kind === "flow" ? "#ffffff" : "#1f2933", barLineWidth: 1
    };
  }

  function defaultTexts(ctx) {
    var d0 = ctx.datasets[0] || {};
    var multi = isMulti(ctx);
    var ind = ctx.id.indexOf("cmp.ind.") === 0;
    var pre = ind ? d0.name + " – " : "";
    switch (ctx.kind) {
      case "q3":
        return multi
          ? { title: "Cumulative size distribution Q₃ – batch comparison", subtitle: "Dots on the 50 % line mark each batch's D50", x: "Sieve aperture x [µm]", y: "Cumulative undersize Q₃ [%]" }
          : { title: ind ? pre + "Cumulative undersize Q₃" : "Cumulative Size Distribution Q₃ (Ph. Eur. 2.9.38)", subtitle: "", x: "Particle size aperture x [µm]", y: "Cumulative distribution Q₃ [%]" };
      case "q3d":
        return { title: ind ? pre + "Density distribution q₃" : "Density Size Distribution q₃ (ISO 9276-1)", subtitle: "", x: "Particle size x [µm]", y: "Density distribution q₃ [%/µm]" };
      case "q3dmulti":
        return { title: ctx.style && ctx.style.bars && ctx.style.bars.mode === "overlay" ? "Density distribution q₃ – overlay of all batches" : "Density distribution q₃ – one panel per batch (same axes)", subtitle: "", x: "Particle size x [µm]", y: "Density q₃ [%/µm]" };
      case "dq3grouped":
        return { title: "Mass share per size class – batch comparison", subtitle: "Share of the sample mass in each sieve class (ΔQ₃)", x: "Size class [µm]", y: "Mass share per class ΔQ₃ [%]" };
      case "quantcmp":
        return { title: "Characteristic quantiles D10 / D50 / D90 – batch comparison", subtitle: "Line spans D10 to D90; large marker = D50", x: "Particle size x [µm]", y: "" };
      case "q3diff": {
        var rf = refInfo(ctx), rd = rf ? ctx.datasets.filter(function (z) { return z.key === rf.key; })[0] : null;
        return { title: "Difference to reference batch ΔQ₃(x)",
          subtitle: rd ? "Reference: " + seriesName(ctx, rd) + " · above 0 = finer, below 0 = coarser than the reference" : "",
          x: "Sieve aperture x [µm]", y: "ΔQ₃ = Q₃(batch) − Q₃(ref.) [pp]" };
      }
      case "flow":
        return { title: "Flowability comparison (Ph. Eur. 2.9.36)", subtitle: "Shaded = good flow or better", x: "", y: "" };
      default:
        return { title: "Graph", subtitle: "", x: "x", y: "y" };
    }
  }

  function baseStyle(ctx) {
    var info = KIND_INFO[ctx.kind];
    var multi = isMulti(ctx);
    var xType = info.x === "size" ? "log" : (info.x === "category" ? "category" : "linear");
    var yType = info.y === "category" ? "category" : "linear";
    var height = ctx.kind === "q3dmulti" ? Math.max(380, 150 * ctx.datasets.length + 130)
      : (ctx.kind === "flow" ? Math.max(300, 46 * ctx.datasets.length + 190)
        : (ctx.kind === "quantcmp" ? Math.max(300, 44 * ctx.datasets.length + 190) : 460));
    var st = {
      v: SCHEMA_VERSION,
      preset: "original",
      text: {
        title: null, subtitle: null, showTitle: true, xLabel: null, yLabel: null, titleSize: 16, labelSize: 13,
        fontFamily: FONT_DEFAULT, titleColor: "#1c2825", labelColor: "#1c2825", titleBold: true, titleItalic: false,
        labelBold: true, labelItalic: false, titleAlign: multi ? "left" : "center"
      },
      axes: { x: axisDefaults(xType), y: axisDefaults(yType) },
      legend: {
        show: ["quantcmp", "flow"].indexOf(ctx.kind) < 0 && !(ctx.kind === "q3d" && !multi), title: multi ? "Batch" : "",
        position: ctx.kind === "dq3grouped" || ctx.kind === "q3dmulti" || ctx.kind === "q3diff" ? "top-right" : (ctx.kind === "q3" && !multi ? "bottom-right" : "top-left"),
        inside: ctx.kind !== "q3dmulti", orientation: "v", fontSize: 11, fontColor: "#1c2825", bg: "#ffffff", bgOpacity: 0.92,
        border: "#cfcec8", borderWidth: 1, order: []
      },
      appearance: {
        paperBg: "#ffffff", plotBg: "#ffffff", gridColor: "#9aa5a1", gridWidth: 1, gridOpacity: 0.45, gridDash: multi ? "solid" : "dash",
        width: 0, height: height, aspect: 0, marginL: 78, marginR: 28, marginT: 84, marginB: 64,
        fontFamily: FONT_DEFAULT, fontSize: 12, fontColor: "#1c2825"
      },
      series: {},
      highlight: { key: "", dim: 0.2 },
      bars: { mode: ctx.kind === "q3dmulti" ? "panels" : (ctx.kind === "dq3grouped" ? "group" : "overlay") },
      quantiles: {
        D10: !multi || ctx.kind === "quantcmp", D50: true, D90: !multi || ctx.kind === "quantcmp",
        style: multi && ctx.kind === "q3" ? "points" : "lines", hLines: ctx.kind === "q3", labels: !multi || ctx.kind === "q3dmulti",
        labelSize: 10.5, labelDecimals: 1, labelPos: "top", labelSide: "right", color: ORIGINAL_Q_COLOR, width: 1.6, dash: "dash",
        hLineColor: "#8a8a8a", custom: [], series: {}, labelOffsets: {}, refDelta: true
      },
      annotations: [],
      inspector: { decimals: 2, pinHighlight: true, guides: true },
      export: {
        filename: "", format: "png", unit: "cm", width: 17, height: 10, dpi: 300, transparent: false,
        title: true, legend: true, annotations: true, view: "current"
      }
    };
    if (ctx.kind === "q3" && multi) st.quantiles.hLines = true;
    if (ctx.kind === "q3" && multi) { st.quantiles.D10 = false; st.quantiles.D90 = false; }
    if (ctx.kind === "flow") { st.axes.x.minorTicks = false; st.axes.x.minorGrid = false; st.appearance.gridDash = "solid"; }
    ctx.datasets.forEach(function (d, i) { st.series[d.key] = seriesDefaults(ctx, d, i); });
    return st;
  }

  var PRESETS = {
    original: {
      label: "Original application style",
      v: { paperBg: "#ffffff", plotBg: "#ffffff", fontFamily: FONT_DEFAULT, fontSize: 12, fontColor: "#1c2825", titleSize: 16, labelSize: 13,
        titleColor: "#1c2825", labelColor: "#1c2825", titleBold: true, labelBold: true, gridColor: "#9aa5a1", gridOpacity: 0.45, gridWidth: 1,
        axisLine: "#444444", tickColor: "#444444", tickSize: 11, ticks: "outside", box: false, palette: null, lineWidth: null, markerSize: null,
        dashes: null, symbols: null, fills: null, qColor: ORIGINAL_Q_COLOR, legendBg: "#ffffff", legendBorder: "#cfcec8", legendFont: "#1c2825",
        legendSize: 11, barLine: null, qLabelSize: 10.5 }
    },
    publication: {
      label: "Scientific publication",
      v: { paperBg: "#ffffff", plotBg: "#ffffff", fontFamily: "Arial, Helvetica, sans-serif", fontSize: 12, fontColor: "#000000", titleSize: 14,
        labelSize: 13, titleColor: "#000000", labelColor: "#000000", titleBold: true, labelBold: false, gridColor: "#bdbdbd", gridOpacity: 0.5,
        gridWidth: 0.8, gridDash: "solid", axisLine: "#000000", tickColor: "#000000", tickSize: 11, ticks: "inside", box: true,
        palette: PUBLICATION, lineWidth: 1.6, markerSize: 6, dashes: null, symbols: null, fills: null, qColor: "#000000",
        legendBg: "#ffffff", legendBorder: "#000000", legendFont: "#000000", legendSize: 10.5, barLine: "#000000", qLabelSize: 10 }
    },
    bw: {
      label: "Minimal black & white",
      v: { paperBg: "#ffffff", plotBg: "#ffffff", fontFamily: "Arial, Helvetica, sans-serif", fontSize: 12, fontColor: "#000000", titleSize: 15,
        labelSize: 13, titleColor: "#000000", labelColor: "#000000", titleBold: true, labelBold: false, gridColor: "#9e9e9e", gridOpacity: 0.35,
        gridWidth: 0.8, gridDash: "dot", axisLine: "#000000", tickColor: "#000000", tickSize: 11, ticks: "outside", box: true,
        palette: BW_LINES, lineWidth: 1.8, markerSize: 7, dashes: BW_DASHES, symbols: BW_SYMBOLS, fills: BW_FILLS, qColor: "#000000",
        legendBg: "#ffffff", legendBorder: "#000000", legendFont: "#000000", legendSize: 10.5, barLine: "#000000", qLabelSize: 10 }
    },
    colorblind: {
      label: "Colour-blind friendly (Okabe–Ito)",
      v: { paperBg: "#ffffff", plotBg: "#ffffff", fontFamily: FONT_DEFAULT, fontSize: 12, fontColor: "#1c2825", titleSize: 16, labelSize: 13,
        titleColor: "#1c2825", labelColor: "#1c2825", titleBold: true, labelBold: true, gridColor: "#9aa5a1", gridOpacity: 0.4, gridWidth: 1,
        axisLine: "#444444", tickColor: "#444444", tickSize: 11, ticks: "outside", box: false, palette: OKABE_ITO, lineWidth: 2.4,
        markerSize: 7, dashes: null, symbols: ["circle", "square", "triangle-up", "diamond", "triangle-down", "cross", "x", "hexagon", "triangle-left", "triangle-right"],
        fills: null, qColor: "#000000", legendBg: "#ffffff", legendBorder: "#cfcec8", legendFont: "#1c2825", legendSize: 11, barLine: null, qLabelSize: 10.5 }
    },
    presentation: {
      label: "Presentation (large fonts)",
      v: { paperBg: "#ffffff", plotBg: "#ffffff", fontFamily: "Arial, Helvetica, sans-serif", fontSize: 16, fontColor: "#111111", titleSize: 24,
        labelSize: 19, titleColor: "#111111", labelColor: "#111111", titleBold: true, labelBold: true, gridColor: "#9aa5a1", gridOpacity: 0.4,
        gridWidth: 1.2, axisLine: "#222222", tickColor: "#222222", tickSize: 15, ticks: "outside", box: false, palette: null, lineWidth: 3.6,
        markerSize: 10, dashes: null, symbols: null, fills: null, qColor: ORIGINAL_Q_COLOR, legendBg: "#ffffff", legendBorder: "#9a9a9a",
        legendFont: "#111111", legendSize: 15, barLine: null, qLabelSize: 14 }
    },
    dark: {
      label: "Dark mode",
      v: { paperBg: "#1b1f23", plotBg: "#22272e", fontFamily: FONT_DEFAULT, fontSize: 12, fontColor: "#e6edf3", titleSize: 16, labelSize: 13,
        titleColor: "#e6edf3", labelColor: "#e6edf3", titleBold: true, labelBold: true, gridColor: "#8b949e", gridOpacity: 0.3, gridWidth: 1,
        axisLine: "#8b949e", tickColor: "#c9d1d9", tickSize: 11, ticks: "outside", box: false, palette: DARK, lineWidth: null, markerSize: null,
        dashes: null, symbols: null, fills: null, qColor: "#d7a6ff", legendBg: "#22272e", legendBorder: "#444c56", legendFont: "#e6edf3",
        legendSize: 11, barLine: "#0d1117", qLabelSize: 10.5 }
    }
  };
  G.PRESETS = PRESETS;

  function applyPreset(st, name, ctx) {
    var p = PRESETS[name];
    if (!p) return st;
    var v = p.v;
    var ap = st.appearance, tx = st.text, lg = st.legend, q = st.quantiles;
    st.preset = name;
    ap.paperBg = v.paperBg; ap.plotBg = v.plotBg; ap.fontFamily = v.fontFamily; ap.fontSize = v.fontSize; ap.fontColor = v.fontColor;
    ap.gridColor = v.gridColor; ap.gridOpacity = v.gridOpacity; ap.gridWidth = v.gridWidth;
    if (v.gridDash) ap.gridDash = v.gridDash; else ap.gridDash = isMulti(ctx) ? "solid" : "dash";
    tx.fontFamily = v.fontFamily; tx.titleSize = v.titleSize; tx.labelSize = v.labelSize; tx.titleColor = v.titleColor;
    tx.labelColor = v.labelColor; tx.titleBold = v.titleBold; tx.labelBold = v.labelBold;
    ["x", "y"].forEach(function (k) {
      var a = st.axes[k];
      a.lineColor = v.axisLine; a.tickColor = v.tickColor; a.tickSize = v.tickSize; a.ticks = v.ticks; a.box = v.box;
    });
    lg.bg = v.legendBg; lg.border = v.legendBorder; lg.fontColor = v.legendFont; lg.fontSize = v.legendSize;
    q.color = v.qColor; q.labelSize = v.qLabelSize;
    ctx.datasets.forEach(function (d, i) {
      var s = st.series[d.key] || (st.series[d.key] = seriesDefaults(ctx, d, i));
      var def = seriesDefaults(ctx, d, i);
      s.color = v.palette ? v.palette[i % v.palette.length] : def.color;
      if (!isMulti(ctx) && v.palette && name !== "bw") s.color = v.palette[i % v.palette.length];
      s.width = v.lineWidth != null ? v.lineWidth : def.width;
      s.markerSize = v.markerSize != null ? v.markerSize : def.markerSize;
      s.dash = v.dashes ? v.dashes[i % v.dashes.length] : "solid";
      s.symbol = v.symbols ? v.symbols[i % v.symbols.length] : def.symbol;
      s.fillColor = v.fills ? v.fills[i % v.fills.length] : "";
      s.markerColor = ""; s.opacity = 1;
      s.barLineColor = v.barLine || def.barLineColor;
      s.markerLineColor = name === "dark" && isMulti(ctx) ? "#1b1f23" : def.markerLineColor;
    });
    return st;
  }

  // Typed shallow merge: only keys known in `def` with a compatible type are taken from `sto`.
  function mergeTyped(def, sto) {
    var out = clone(def);
    if (!isObj(sto)) return out;
    Object.keys(def).forEach(function (k) {
      var dv = def[k], sv = sto[k];
      if (sv === undefined) return;
      if (dv === null) { if (sv === null || typeof sv === "string") out[k] = sv; return; }
      if (Array.isArray(dv)) { if (Array.isArray(sv)) out[k] = clone(sv); return; }
      if (isObj(dv)) return; // nested objects are handled explicitly by the caller
      if (typeof dv === "number") { if (typeof sv === "number" && isFinite(sv)) out[k] = sv; return; }
      if (typeof dv === typeof sv) out[k] = sv;
    });
    return out;
  }

  var ANN_TYPES = ["text", "arrow", "hline", "vline", "point", "xrange", "region"];
  function sanitizeAnnotation(a) {
    if (!isObj(a) || ANN_TYPES.indexOf(a.type) < 0) return null;
    var out = {
      id: typeof a.id === "string" ? a.id.slice(0, 40) : uid(), type: a.type,
      text: typeof a.text === "string" ? a.text.slice(0, 300) : "",
      color: isHex(a.color) ? a.color : "#c0392b", fontSize: clamp(num(a.fontSize, 12), 6, 60),
      width: clamp(num(a.width, 1.5), 0.2, 12), dash: DASHES.some(function (d) { return d[0] === a.dash; }) ? a.dash : "solid",
      opacity: clamp(num(a.opacity, a.type === "xrange" || a.type === "region" ? 0.18 : 1), 0, 1),
      x: num(a.x, null), y: num(a.y, null), x2: num(a.x2, null), y2: num(a.y2, null),
      ax: num(a.ax, -40), ay: num(a.ay, -40)
    };
    return out;
  }

  function sanitizeStyle(ctx, stored) {
    var def = applyPreset(baseStyle(ctx), "original", ctx);
    if (!isObj(stored) || stored.v !== SCHEMA_VERSION) return def;
    var st = clone(def);
    st.preset = typeof stored.preset === "string" ? stored.preset : def.preset;
    ["text", "legend", "appearance", "highlight", "bars", "inspector", "export"].forEach(function (k) { st[k] = mergeTyped(def[k], stored[k]); });
    if (isObj(stored.axes)) ["x", "y"].forEach(function (k) {
      st.axes[k] = mergeTyped(def.axes[k], stored.axes[k]);
      if (def.axes[k].type === "category") st.axes[k].type = "category";
      else if (["log", "linear"].indexOf(st.axes[k].type) < 0) st.axes[k].type = def.axes[k].type;
    });
    st.legend.order = (st.legend.order || []).filter(function (k) { return typeof k === "string"; }).slice(0, 50);
    var qd = def.quantiles, qs = isObj(stored.quantiles) ? stored.quantiles : {};
    st.quantiles = mergeTyped(qd, qs);
    st.quantiles.custom = (Array.isArray(qs.custom) ? qs.custom : []).map(Number)
      .filter(function (q) { return isFinite(q) && q > 0 && q < 100; }).slice(0, 12);
    st.quantiles.series = {};
    if (isObj(qs.series)) Object.keys(qs.series).slice(0, 60).forEach(function (k) {
      st.quantiles.series[k] = mergeTyped({ show: true, color: "", dash: "" }, qs.series[k]);
    });
    st.quantiles.labelOffsets = {};
    if (isObj(qs.labelOffsets)) Object.keys(qs.labelOffsets).slice(0, 200).forEach(function (k) {
      var o = qs.labelOffsets[k];
      if (isObj(o) && fin(o.x) && fin(o.y)) st.quantiles.labelOffsets[k] = { x: o.x, y: o.y };
    });
    // Series: current datasets get stored settings by key; orphans (renamed batches) are kept but unused.
    st.series = {};
    if (isObj(stored.series)) Object.keys(stored.series).slice(0, 80).forEach(function (k) {
      st.series[k] = mergeTyped(seriesDefaults(ctx, { color: "#2a78d6" }, 0), stored.series[k]);
    });
    ctx.datasets.forEach(function (d, i) {
      st.series[d.key] = st.series[d.key] ? mergeTyped(def.series[d.key], stored.series[d.key]) : clone(def.series[d.key]);
    });
    st.annotations = (Array.isArray(stored.annotations) ? stored.annotations : []).map(sanitizeAnnotation).filter(Boolean).slice(0, 100);
    if (st.appearance.height < 200) st.appearance.height = 200;
    return st;
  }

  // Formatting = everything except content (titles, labels, names, ranges, visibility, annotations).
  function extractFormat(st, ctx) {
    function omit(o, keys) { var c = clone(o); keys.forEach(function (k) { delete c[k]; }); return c; }
    return {
      schema: SCHEMA + "-format", v: SCHEMA_VERSION, preset: st.preset,
      appearance: omit(st.appearance, ["height", "width", "aspect"]),
      text: omit(st.text, ["title", "subtitle", "xLabel", "yLabel", "showTitle"]),
      legend: omit(st.legend, ["title", "order", "position", "inside", "show"]),
      axes: { x: omit(st.axes.x, ["type", "auto", "min", "max", "dtick"]), y: omit(st.axes.y, ["type", "auto", "min", "max", "dtick"]) },
      quantiles: { color: st.quantiles.color, width: st.quantiles.width, dash: st.quantiles.dash, labelSize: st.quantiles.labelSize, hLineColor: st.quantiles.hLineColor },
      series: ctx.datasets.map(function (d) { return omit(st.series[d.key], ["name", "visible", "showExt"]); })
    };
  }
  function applyFormat(st, f, ctx) {
    if (!isObj(f)) return st;
    if (typeof f.preset === "string") st.preset = f.preset;
    ["appearance", "text", "legend"].forEach(function (k) { if (isObj(f[k])) st[k] = mergeTyped(st[k], Object.assign({}, st[k], f[k])); });
    if (isObj(f.axes)) ["x", "y"].forEach(function (k) {
      if (isObj(f.axes[k])) { var keep = st.axes[k].type; st.axes[k] = mergeTyped(st.axes[k], Object.assign({}, st.axes[k], f.axes[k])); st.axes[k].type = keep; }
    });
    if (isObj(f.quantiles)) st.quantiles = Object.assign(st.quantiles, mergeTyped({ color: st.quantiles.color, width: st.quantiles.width, dash: st.quantiles.dash, labelSize: st.quantiles.labelSize, hLineColor: st.quantiles.hLineColor }, f.quantiles));
    if (Array.isArray(f.series) && f.series.length) ctx.datasets.forEach(function (d, i) {
      var src = f.series[i % f.series.length];
      var cur = st.series[d.key];
      st.series[d.key] = mergeTyped(cur, Object.assign({}, cur, src, { name: cur.name, visible: cur.visible, showExt: cur.showExt }));
    });
    return st;
  }

  var STYLES = lsGet(LS_STYLES, {});
  if (!isObj(STYLES)) STYLES = {};
  var PREFS = lsGet(LS_PREFS, {});
  if (!isObj(PREFS)) PREFS = {};
  if (typeof PREFS.sync !== "boolean") PREFS.sync = true;
  var persistStyles = debounce(function () {
    if (!lsSet(LS_STYLES, STYLES)) toast("Graph settings could not be saved in browser storage (storage full or disabled).", true);
  }, 300);
  function storeStyle(id, st) { STYLES[id] = st; persistStyles(); }
  function userPresets() { var p = lsGet(LS_PRESETS, {}); return isObj(p) ? p : {}; }

  /* ------------------------------------------------------------------------
   * Figure building (pure: datasets + style + session state -> Plotly figure)
   * ---------------------------------------------------------------------- */
  function defaultSeriesName(ctx, d) {
    if (isMulti(ctx)) return d.name;
    if (ctx.kind === "q3") return "Q₃ at sieve apertures (measured)";
    if (ctx.kind === "q3d") return "q₃ per size class";
    return d.name;
  }
  function seriesName(ctx, d) {
    var s = ctx.style.series[d.key];
    if (s && typeof s.name === "string" && s.name.trim()) return s.name;
    return defaultSeriesName(ctx, d);
  }
  function seriesOpacity(ctx, key, base) {
    var h = ctx.style.highlight;
    if (h && h.key && ctx.style.series[h.key] && h.key !== key) return base * clamp(num(h.dim, 0.2), 0.02, 1);
    return base;
  }
  function legendRank(ctx, key, i) {
    var idx = (ctx.style.legend.order || []).indexOf(key);
    return idx >= 0 ? 10 + idx : 100 + i;
  }
  function markerObj(s, sizeBoost) {
    var mc = s.markerColor || s.color;
    return {
      symbol: s.symbol, size: s.showMarkers ? s.markerSize + (sizeBoost || 0) : 0, color: mc,
      line: { color: s.markerLineColor || mc, width: s.markerLineWidth }
    };
  }
  function lineMode(s) {
    if (s.showLines && s.showMarkers) return "lines+markers";
    if (s.showLines) return "lines";
    if (s.showMarkers) return "markers";
    return "none";
  }
  function fontObj(family, size, color, bold, italic) {
    return { family: family, size: size, color: color, weight: bold ? 700 : 400, style: italic ? "italic" : "normal" };
  }

  // Application default ranges (identical to the original Matplotlib figures)
  function sizeLimits(datasets) {
    var pos = [], xmax = [];
    datasets.forEach(function (d) {
      d.points.forEach(function (p) { if (p.kind === "measured" && p.x > 0) pos.push(p.x); });
      d.classes.forEach(function (c) { if (c.lower > 0) pos.push(c.lower); });
      xmax.push(d.x_max_um);
    });
    // Start just below the smallest measured aperture (0.8x) and end just above x_max (1.15x),
    // so the curve fills the plot instead of leaving empty decades on either side.
    var lo = (pos.length ? Math.min.apply(null, pos) : 50) * 0.8;
    var top = xmax.filter(function (v) { return isFinite(v) && v > 0; });
    var hi = (top.length ? Math.max.apply(null, top) : 2500) * 1.15;
    if (!(hi > lo)) hi = lo * 10;
    return [lo, hi];
  }
  function axisRange(a, defLo, defHi, logAx) {
    var lo = defLo, hi = defHi;
    if (!a.auto) {
      var mn = num(a.min, NaN), mx = num(a.max, NaN);
      if (isFinite(mn) && (!logAx || mn > 0)) lo = mn;
      if (isFinite(mx) && (!logAx || mx > 0)) hi = mx;
      if (!(hi > lo)) { lo = defLo; hi = defHi; }
    }
    return logAx ? [log10(lo), log10(hi)] : [lo, hi];
  }
  function sizeAxisDefaults(ctx) {
    var lim = sizeLimits(ctx.datasets);
    var logAx = ctx.style.axes.x.type === "log";
    return logAx ? lim : [0, lim[1]];
  }
  // Left display bound (µm) used to clip the 0 µm pan class on a logarithmic axis (display only)
  function panClipBound(ctx) {
    var a = ctx.style.axes.x;
    var lim = sizeLimits(ctx.datasets);
    if (!a.auto) { var mn = num(a.min, NaN); if (isFinite(mn) && mn > 0) return Math.min(mn, lim[0]); }
    return lim[0];
  }

  function buildAxis(ctx, which, opts) {
    var st = ctx.style, a = st.axes[which], ap = st.appearance, tx = st.text;
    var type = opts.cat ? "category" : (a.type === "log" ? "log" : "linear");
    var tickMode = a.ticks === "none" ? "" : a.ticks;
    var ax = {
      type: type, visible: a.show, showline: true, linecolor: a.lineColor, linewidth: a.lineWidth,
      mirror: a.box ? "ticks" : false, ticks: tickMode, ticklen: a.tickLen, tickcolor: a.lineColor, tickwidth: Math.max(1, a.lineWidth * 0.8),
      tickfont: { family: ap.fontFamily, size: a.tickSize, color: a.tickColor },
      showgrid: a.grid, gridcolor: hexToRgba(ap.gridColor, ap.gridOpacity), gridwidth: ap.gridWidth, griddash: ap.gridDash,
      zeroline: false, automargin: true, exponentformat: "none", layer: "above traces",
      title: { text: opts.title ? rich(opts.title) : "", standoff: 8, font: fontObj(tx.fontFamily, tx.labelSize, tx.labelColor, tx.labelBold, tx.labelItalic) }
    };
    if (a.tickAngle !== "" && isFinite(num(a.tickAngle, NaN))) ax.tickangle = num(a.tickAngle, 0);
    if (!opts.cat) {
      ax.minor = {
        ticks: a.minorTicks ? (tickMode || "outside") : "", ticklen: Math.max(2, Math.round(a.tickLen * 0.6)), tickcolor: a.lineColor,
        showgrid: !!a.minorGrid, gridcolor: hexToRgba(ap.gridColor, ap.gridOpacity * 0.5), gridwidth: Math.max(0.4, ap.gridWidth * 0.6), griddash: ap.gridDash
      };
      var dec = a.decimals === "" ? NaN : num(a.decimals, NaN);
      if (a.sci) { ax.tickformat = "." + (isFinite(dec) ? clamp(Math.round(dec), 0, 8) : 1) + "e"; }
      else if (isFinite(dec)) ax.tickformat = "." + clamp(Math.round(dec), 0, 8) + "f";
      if (a.dtick !== "") {
        var dt = String(a.dtick).trim();
        if (/^D[12]$/.test(dt) && type === "log") ax.dtick = dt;
        else if (isFinite(num(dt, NaN)) && num(dt, 0) > 0) ax.dtick = num(dt, 1);
      }
    }
    if (opts.range && !opts.cat) {
      ax.range = opts.range.slice();
      // Linear axes never start below 0 (also when a negative minimum is typed in the Axes tab):
      // particle sizes, Q3, q3 densities and flow values are all non-negative quantities.
      if (type === "linear" && !opts.allowNegative && ax.range[0] < 0 && ax.range[1] > 0) ax.range[0] = 0;
      ax.autorange = false;
    }
    else if (opts.reversed) ax.autorange = "reversed";
    else ax.autorange = true;
    if (type === "linear" && !opts.allowNegative) ax.rangemode = "nonnegative";   // autoscale never goes negative either
    if (opts.allowNegative) { ax.zeroline = false; ax.rangemode = "normal"; }   // differences (ΔQ₃) can be negative
    if (ctx.state && ctx.state.spikes && !opts.noSpikes) {
      ax.showspikes = true; ax.spikemode = "across"; ax.spikesnap = "cursor"; ax.spikethickness = 1;
      ax.spikedash = "dot"; ax.spikecolor = ap.fontColor;
    }
    if (opts.domain) ax.domain = opts.domain;
    if (opts.anchor) ax.anchor = opts.anchor;
    if (opts.matches) ax.matches = opts.matches;
    if (opts.showticklabels === false) ax.showticklabels = false;
    return ax;
  }

  function autoLabel(ctx, which, def) {
    var tx = ctx.style.text;
    var userVal = which === "x" ? tx.xLabel : tx.yLabel;
    if (userVal !== null && userVal !== undefined) return userVal;
    if (which === "x" && KIND_INFO[ctx.kind].x === "size") return def + (ctx.style.axes.x.type === "log" ? " (log scale)" : "");
    return def;
  }

  function quantileList(ctx, d) {
    var Q = ctx.style.quantiles, out = [];
    d.quantiles.forEach(function (q) { if (Q[q.name]) out.push(Object.assign({ custom: false }, q)); });
    (Q.custom || []).forEach(function (qv) {
      var hit = ctx.qcache.get(d.signature + "|" + qv);
      if (hit && hit.ok) out.push({ name: "D" + fmtQ(qv), q: qv, value: hit.result, fallback: hit.fallback, mode: hit.mode, bracket: hit.bracket, custom: true });
    });
    return out;
  }
  function methodText(mode, fallback) {
    var m = mode === "log" ? "logarithmic (Q₃ linear in log x)" : "linear (Q₃ linear in x)";
    return fallback ? m + " → fell back to linear (lower boundary 0 µm, pan interval)" : m;
  }

  // Quantile markers, reference lines, labels; yidFor maps dataset key -> y axis id
  function addQuantiles(ctx, F, o) {
    var st = ctx.style, Q = st.quantiles, dec = st.inspector.decimals;
    var xlog = st.axes.x.type === "log";
    var multi = isMulti(ctx);
    var stagger = {};
    var drawLines = Q.style === "lines" || Q.style === "both";
    var drawPoints = Q.style === "points" || Q.style === "both";
    var hSet = {};
    ctx.datasets.forEach(function (d, i) {
      var s = st.series[d.key];
      if (!s || !s.visible) return;
      var qs = Q.series[d.key] || { show: true, color: "", dash: "" };
      if (qs.show === false) return;
      var color = qs.color || (multi ? s.color : Q.color);
      var dash = qs.dash || Q.dash;
      var yid = o.yidFor ? o.yidFor(d.key) : "y";
      var list = quantileList(ctx, d).filter(function (q) { return fin(q.value) && (!xlog || q.value > 0); });
      if (!list.length) return;
      var op = seriesOpacity(ctx, d.key, 1);
      list.forEach(function (q) {
        if (drawLines) {
          F.shapes.push({ type: "line", xref: "x", yref: yid + " domain", x0: q.value, x1: q.value, y0: 0, y1: 1,
            line: { color: color, width: Q.width, dash: dash }, opacity: op, layer: "above" });
          F.shapeMap.push(null);
        }
        if (o.q3 && Q.hLines) hSet[q.q] = true;
        if (Q.labels) {
          var k = stagger[yid] = (stagger[yid] || 0) + 1;
          var nameKey = "q|" + d.key + "|" + q.name;
          var off = Q.labelOffsets[nameKey];
          var yy, yanchor;
          if (Q.labelPos === "bottom") { yy = 0.03 + 0.085 * (k - 1); yanchor = "bottom"; }
          else if (Q.labelPos === "middle") { yy = 0.62 - 0.085 * (k - 1); yanchor = "middle"; }
          else { yy = 0.97 - 0.085 * (k - 1); yanchor = "top"; }
          var xv = off ? off.x : q.value;
          if (off) yy = off.y;
          F.anns.push({
            x: xlog ? log10(xv) : xv, y: yy, xref: "x", yref: yid + " domain", showarrow: false,
            xanchor: Q.labelSide === "left" ? "right" : "left", xshift: Q.labelSide === "left" ? -4 : 4, yanchor: yanchor,
            text: (multi && !o.panels ? hv(seriesName(ctx, d)) + ": " : "") + q.name + " = " + fmt(q.value, Q.labelDecimals) + " µm",
            font: { size: Q.labelSize, color: color, family: st.appearance.fontFamily, weight: 700 },
            bgcolor: hexToRgba(st.appearance.plotBg, 0.82), borderpad: 2, opacity: op, name: nameKey
          });
          F.annMap.push({ type: "q", name: nameKey });
        }
      });
      // Hover/click markers (always present so values & methods can be inspected)
      var yv = list.map(function (q) { return o.q3 ? q.q : 0; });
      F.data.push({
        type: "scatter", mode: "markers", xaxis: "x", yaxis: yid, x: list.map(function (q) { return q.value; }), y: yv,
        text: list.map(function (q) { return q.name; }),
        customdata: list.map(function (q) {
          var b = q.bracket || {};
          return [q.value, q.q, q.fallback ? 1 : 0, methodText(q.mode, q.fallback), b.x_l, b.q_l, b.x_u, b.q_u, q.custom ? " (custom percentile)" : ""];
        }),
        marker: o.q3
          ? { size: drawPoints ? 11 : 9, color: color, opacity: drawPoints ? 1 : 0, line: { color: "#ffffff", width: drawPoints ? 2 : 0 } }
          : { size: 10, symbol: "triangle-up", color: color, line: { color: "#ffffff", width: 1 } },
        cliponaxis: false, opacity: op, showlegend: false, legendgroup: d.key,
        hovertemplate: "<b>" + hv(seriesName(ctx, d)) + "</b><br>%{text} = %{x:." + dec + "f} µm (at Q₃ = %{customdata[1]} %)<br><i>Interpolated · click for details</i><extra></extra>",
        meta: { key: d.key, role: "quant" }
      });
      F.qlists[F.data.length - 1] = list;
    });
    Object.keys(hSet).forEach(function (q) {
      F.shapes.push({ type: "line", xref: "x domain", yref: "y", x0: 0, x1: 1, y0: +q, y1: +q, line: { color: Q.hLineColor, width: 1, dash: "dot" }, layer: "below" });
      F.shapeMap.push(null);
    });
  }

  function buildQ3(ctx, F) {
    var st = ctx.style, dec = st.inspector.decimals, single = !isMulti(ctx);
    var xlog = st.axes.x.type === "log";
    ctx.datasets.forEach(function (d, i) {
      var s = st.series[d.key], name = seriesName(ctx, d), op = seriesOpacity(ctx, d.key, s.opacity);
      var meas = d.points.filter(function (p) { return p.kind === "measured"; });
      var up = d.points.filter(function (p) { return p.kind === "upper"; })[0];
      var pan = d.points.filter(function (p) { return p.kind === "pan"; })[0];
      var rank = legendRank(ctx, d.key, i);
      F.data.push({
        type: "scatter", mode: lineMode(s), name: rich(name), x: meas.map(function (p) { return p.x; }), y: meas.map(function (p) { return p.q3; }),
        text: meas.map(function (p) { return p.label; }), line: { color: s.color, width: s.width, dash: s.dash }, marker: markerObj(s),
        opacity: op, visible: s.visible ? true : "legendonly", legendgroup: d.key, legendrank: rank,
        hovertemplate: "<b>" + hv(name) + "</b><br>x = %{x:." + dec + "f} µm · Q₃ = %{y:." + dec + "f} %<br><i>Measured · click to pin</i><extra></extra>",
        meta: { key: d.key, role: "measured", idx: meas.map(function (p) { return d.points.indexOf(p); }) }
      });
      var last = meas.length ? meas[meas.length - 1] : pan;
      var showExt = s.visible && s.showExt !== false;
      if (up && last) {
        F.data.push({
          type: "scatter", mode: "lines", x: [last.x, up.x], y: [last.q3, up.q3], line: { color: s.color, width: Math.max(1, s.width * 0.75), dash: "dash" },
          opacity: op * 0.75, hoverinfo: "skip", showlegend: false, legendgroup: d.key, visible: showExt, meta: { key: d.key, role: "ext" }
        });
        F.data.push({
          type: "scatter", mode: "markers", x: [up.x], y: [up.q3],
          name: single ? "Assumed upper boundary x<sub>max</sub> (not measured)" : rich(name) + " – x<sub>max</sub>",
          marker: { symbol: "diamond-open", size: s.markerSize + 3, color: s.color, line: { width: 2, color: s.color } },
          opacity: op, showlegend: single, legendgroup: single ? "xmax" : d.key, legendrank: rank + 1,
          visible: showExt ? true : (single ? "legendonly" : false),
          hovertemplate: "<b>" + hv(name) + "</b><br>x<sub>max</sub> = %{x:." + dec + "f} µm · Q₃ = 100 %<br><i>Assumed – not measured</i><extra></extra>",
          meta: { key: d.key, role: "upper" }
        });
      }
      if (!xlog && pan && meas.length) {
        F.data.push({
          type: "scatter", mode: "lines+markers", x: [pan.x, meas[0].x], y: [pan.q3, meas[0].q3],
          line: { color: s.color, width: Math.max(1, s.width * 0.6), dash: "dot" }, marker: { symbol: ["square-open", "circle"], size: [s.markerSize + 2, 0], color: s.color },
          opacity: op * 0.8, showlegend: false, legendgroup: d.key, visible: s.visible,
          hovertemplate: "<b>" + hv(name) + "</b><br>Pan: x = 0 µm · Q₃ = 0 %<br><i>Definition – not measured</i><extra></extra>",
          meta: { key: d.key, role: "pan" }
        });
      }
    });
    if (xlog) F.notes.push("The collecting pan boundary (x = 0 µm, Q₃ = 0 %) cannot be shown on a logarithmic axis; switch the x-axis to linear (Axes tab) to display it.");
    addQuantiles(ctx, F, { q3: true });
    var xr = sizeAxisDefaults(ctx);
    F.layout.xaxis = buildAxis(ctx, "x", { title: autoLabel(ctx, "x", defaultTexts(ctx).x), range: axisRange(st.axes.x, xr[0], xr[1], xlog) });
    F.layout.yaxis = buildAxis(ctx, "y", { title: autoLabel(ctx, "y", defaultTexts(ctx).y), range: axisRange(st.axes.y, 0, 105, st.axes.y.type === "log") });
    F.sizeAxes = ["xaxis"];
  }

  function densityBar(ctx, d, i, opts) {
    var st = ctx.style, s = st.series[d.key], dec = st.inspector.decimals, name = seriesName(ctx, d);
    var xlog = st.axes.x.type === "log";
    var clip = panClipBound(ctx);
    var lows = [], widths = [], mids = [], notes = [];
    d.classes.forEach(function (c) {
      var lo = c.lower;
      var note = "";
      if (xlog && lo <= 0) { lo = Math.min(clip, c.upper * 0.5); note = "<br><i>Pan class (0 µm) – drawn from the axis edge</i>"; }
      lows.push(lo); widths.push(c.upper - lo); mids.push(lo + (c.upper - lo) / 2); notes.push(note);
    });
    var fill = s.fillColor || s.color;
    var op = seriesOpacity(ctx, d.key, 1);
    return {
      type: "bar", x: mids, width: widths, base: 0, y: d.classes.map(function (c) { return c.q3_density; }), xaxis: "x", yaxis: opts.yid || "y",
      name: rich(name), text: d.classes.map(function (c) { return c.label; }), textposition: "none",
      customdata: d.classes.map(function (c, j) {
        return [c.lower, c.upper, c.width, c.midpoint, c.retained_g, c.dq3_pct, c.q3_density, notes[j], c.upper_is_xmax ? " (assumed x<sub>max</sub>)" : ""];
      }),
      marker: { color: fill, opacity: opts.overlay ? Math.min(s.barOpacity, 0.6) : s.barOpacity, line: { color: s.barLineColor, width: s.barLineWidth } },
      opacity: op, visible: s.visible ? true : "legendonly", legendgroup: d.key, legendrank: legendRank(ctx, d.key, i), showlegend: opts.showlegend !== false,
      hovertemplate: "<b>" + hv(name) + "</b><br>Class %{text}<br>q₃ = %{customdata[6]:." + (dec + 3) + "f} %/µm · ΔQ₃ = %{customdata[5]:." + dec + "f} %<br><i>Calculated · click for details</i>%{customdata[7]}<extra></extra>",
      meta: { key: d.key, role: "bar" }
    };
  }

  function buildDensity(ctx, F) {
    var st = ctx.style, xlog = st.axes.x.type === "log";
    var panels = ctx.kind === "q3dmulti" && st.bars.mode === "panels";
    var overlay = ctx.kind === "q3dmulti" && st.bars.mode === "overlay";
    var n = ctx.datasets.length;
    var qmax = 0;
    ctx.datasets.forEach(function (d) { d.classes.forEach(function (c) { if (c.q3_density > qmax) qmax = c.q3_density; }); });
    var ytop = qmax > 0 ? qmax * 1.25 : 1;
    var yRange = axisRange(st.axes.y, 0, ytop, st.axes.y.type === "log" && false);
    var xr = sizeAxisDefaults(ctx);
    var xrange = axisRange(st.axes.x, xr[0], xr[1], xlog);
    var yidFor = function () { return "y"; };
    var tx = defaultTexts(ctx);
    if (panels) {
      var gap = n > 1 ? 0.035 : 0;
      var h = (1 - gap * (n - 1)) / n;
      var ids = {};
      ctx.datasets.forEach(function (d, i) {
        var yid = i === 0 ? "y" : "y" + (i + 1);
        ids[d.key] = yid;
        var top = 1 - i * (h + gap);
        F.layout[i === 0 ? "yaxis" : "yaxis" + (i + 1)] = buildAxis(ctx, "y", { title: "", range: yRange, domain: [Math.max(0, top - h), top], anchor: "x" });
        F.data.push(densityBar(ctx, d, i, { yid: yid, showlegend: true }));
        var d50 = d.quantiles.filter(function (q) { return q.name === "D50"; })[0];
        F.anns.push({ xref: "x domain", yref: yid + " domain", x: 0.01, y: 0.97, xanchor: "left", yanchor: "top", showarrow: false,
          text: "<b>" + rich(seriesName(ctx, d)) + "</b>" + (d50 ? "  |  D50 " + fmt(d50.value, 0) + " µm" : ""),
          font: { size: st.text.labelSize - 1, color: st.text.labelColor, family: st.appearance.fontFamily }, bgcolor: hexToRgba(st.appearance.plotBg, 0.7) });
        F.annMap.push(null);
      });
      yidFor = function (k) { return ids[k] || "y"; };
      var yl = autoLabel(ctx, "y", tx.y);
      if (yl) {
        F.anns.push({ xref: "paper", yref: "paper", x: 0, y: 0.5, xshift: -58, textangle: -90, showarrow: false, xanchor: "center", yanchor: "middle",
          text: rich(yl), font: fontObj(st.text.fontFamily, st.text.labelSize, st.text.labelColor, st.text.labelBold, st.text.labelItalic) });
        F.annMap.push(null);
      }
      F.layout.xaxis = buildAxis(ctx, "x", { title: autoLabel(ctx, "x", tx.x), range: xrange, anchor: "y" + (n > 1 ? n : "") });
    } else {
      ctx.datasets.forEach(function (d, i) { F.data.push(densityBar(ctx, d, i, { overlay: overlay })); });
      F.layout.xaxis = buildAxis(ctx, "x", { title: autoLabel(ctx, "x", tx.x), range: xrange });
      F.layout.yaxis = buildAxis(ctx, "y", { title: autoLabel(ctx, "y", tx.y), range: yRange });
    }
    F.layout.barmode = "overlay";
    if (xlog) F.notes.push("Bars show the arithmetic density q₃ = ΔQ₃/Δx [%/µm] at the true class boundaries. On a logarithmic axis the bar areas are not proportional to ΔQ₃; the plotted values are not converted to a density per log interval. The 0 µm pan class is drawn from the left axis edge (hover shows its true boundaries).");
    addQuantiles(ctx, F, { q3: false, yidFor: yidFor, panels: panels });
    F.sizeAxes = ["xaxis"];
  }

  function buildGrouped(ctx, F) {
    var st = ctx.style, dec = st.inspector.decimals;
    var labels = ctx.datasets[0].classes.map(function (c) { return c.label; });
    var top = 0;
    ctx.datasets.forEach(function (d, i) {
      var s = st.series[d.key], name = seriesName(ctx, d);
      d.classes.forEach(function (c) { if (c.dq3_pct > top) top = c.dq3_pct; });
      F.data.push({
        type: "bar", x: labels, y: d.classes.map(function (c) { return c.dq3_pct; }), name: rich(name),
        customdata: d.classes.map(function (c) { return [c.lower, c.upper, c.width, c.midpoint, c.retained_g, c.dq3_pct, c.q3_density, "", c.upper_is_xmax ? " (assumed x<sub>max</sub>)" : ""]; }),
        marker: { color: s.fillColor || s.color, opacity: st.bars.mode === "overlay" ? Math.min(s.barOpacity, 0.55) : s.barOpacity, line: { color: s.barLineColor, width: s.barLineWidth } },
        opacity: seriesOpacity(ctx, d.key, 1), visible: s.visible ? true : "legendonly", legendgroup: d.key, legendrank: legendRank(ctx, d.key, i),
        hovertemplate: "<b>" + hv(name) + "</b><br>Class %{x} µm<br>ΔQ₃ = %{y:." + dec + "f} % of the mass<br><i>Calculated · click for details</i><extra></extra>",
        meta: { key: d.key, role: "bar" }
      });
    });
    F.layout.barmode = st.bars.mode === "overlay" ? "overlay" : "group";
    F.layout.bargap = 0.18; F.layout.bargroupgap = 0.06;
    var tx = defaultTexts(ctx);
    F.layout.xaxis = buildAxis(ctx, "x", { cat: true, title: autoLabel(ctx, "x", tx.x) });
    F.layout.xaxis.showgrid = false;
    F.layout.yaxis = buildAxis(ctx, "y", { title: autoLabel(ctx, "y", tx.y), range: axisRange(st.axes.y, 0, top > 0 ? top * 1.2 : 1, false) });
    F.notes.push("Size classes are shown as equally spaced categories; their true boundaries and widths differ (see hover). Bars show the mass fraction ΔQ₃ per class.");
  }

  /* ----- reference batch helpers (data from /api/graph_reference) ------------ */
  function refInfo(ctx) {
    var r = ctx && ctx.extra && ctx.extra.reference;
    return r && typeof r.key === "string" && Array.isArray(r.results) ? r : null;
  }
  function refResult(ctx, key) {
    var r = refInfo(ctx);
    return r ? r.results.filter(function (z) { return z.key === key; })[0] || null : null;
  }
  function refDataset(ctx) {
    var r = refInfo(ctx);
    return r ? ctx.datasets.filter(function (d) { return d.key === r.key; })[0] || null : null;
  }
  // Signed number with a real minus sign; "±0" when it rounds to zero
  function sgn(v, d) {
    if (!fin(v)) return "—";
    var t = Math.abs(v) < 0.5 * Math.pow(10, -d) ? 0 : v;
    return (t > 0 ? "+" : t < 0 ? "−" : "±") + Math.abs(t).toFixed(d);
  }
  var BASIS_TEXT = {
    both: "measured aperture of both batches",
    batch: "measured aperture of this batch; reference interpolated",
    reference: "measured aperture of the reference; this batch interpolated",
    assumed: "upper boundary x_max (assumed, not measured)"
  };

  function buildQuantCmp(ctx, F) {
    var st = ctx.style, dec = st.inspector.decimals, Q = st.quantiles;
    var xlog = st.axes.x.type === "log";
    var refDs = refDataset(ctx);
    var refName = refDs ? seriesName(ctx, refDs) : "";
    ctx.datasets.forEach(function (d, i) {
      var s = st.series[d.key], name = seriesName(ctx, d);
      var isRef = !!refDs && d.key === refDs.key;
      var rr = refDs && !isRef ? refResult(ctx, d.key) : null;
      var deltas = {};
      if (rr && rr.ok) rr.quantiles.forEach(function (z) { deltas[z.name] = z; });
      var label = rich(name) + (isRef ? " (ref.)" : "");
      var list = d.quantiles.filter(function (q) { return st.quantiles[q.name] && fin(q.value) && q.value > 0; }).map(function (q) {
        var o = Object.assign({ custom: false }, q), z = deltas[q.name];
        if (z && fin(z.delta_um)) { o.delta = z.delta_um; o.deltaRel = z.delta_rel_pct; o.refValue = z.ref_value; o.refName = refName; }
        return o;
      });
      F.data.push({
        type: "scatter", mode: lineMode(s), name: rich(name), x: list.map(function (q) { return q.value; }), y: list.map(function () { return label; }),
        text: list.map(function (q) { return q.name; }),
        customdata: list.map(function (q) {
          var b = q.bracket || {};
          var dtxt = fin(q.delta) ? "<br>Δ" + q.name + " vs. " + hv(refName) + " = " + sgn(q.delta, dec) + " µm" + (fin(q.deltaRel) ? " (" + sgn(q.deltaRel, 1) + " %)" : "")
            : (isRef ? "<br>Reference batch" : "");
          return [q.value, q.q, q.fallback ? 1 : 0, methodText(q.mode, q.fallback), b.x_l, b.q_l, b.x_u, b.q_u, dtxt];
        }),
        line: { color: s.color, width: s.width + 1.5, dash: s.dash },
        marker: { symbol: s.symbol, size: list.map(function (q) { return s.showMarkers ? s.markerSize + (q.name === "D50" ? 6 : 2) : 0; }), color: s.markerColor || s.color, line: { color: s.markerLineColor || "#ffffff", width: Math.max(1, s.markerLineWidth) } },
        opacity: seriesOpacity(ctx, d.key, s.opacity), visible: s.visible ? true : "legendonly", legendgroup: d.key, legendrank: legendRank(ctx, d.key, i),
        hovertemplate: "<b>" + hv(name) + "</b><br>%{text} = %{x:." + dec + "f} µm%{customdata[8]}<br><i>Interpolated · click for details</i><extra></extra>",
        meta: { key: d.key, role: "quant" }
      });
      F.qlists[F.data.length - 1] = list;
      // ΔD50 label below the D50 marker of every non-reference batch
      var d50 = list.filter(function (q) { return q.name === "D50" && fin(q.delta); })[0];
      if (refDs && Q.refDelta && s.visible && d50) {
        F.anns.push({ x: xlog ? log10(d50.value) : d50.value, y: label, xref: "x", yref: "y", showarrow: false, yanchor: "top", yshift: -11,
          text: "ΔD50 " + sgn(d50.delta, Q.labelDecimals) + " µm", font: { size: Math.max(9, Q.labelSize - 0.5), color: s.color, family: st.appearance.fontFamily, weight: 700 },
          bgcolor: hexToRgba(st.appearance.plotBg, 0.8), borderpad: 1, opacity: seriesOpacity(ctx, d.key, 1) });
        F.annMap.push(null);
      }
    });
    // Reference quantiles as dotted vertical lines
    if (refDs && st.series[refDs.key] && st.series[refDs.key].visible) {
      var rc = st.series[refDs.key].color;
      refDs.quantiles.forEach(function (q) {
        if (!st.quantiles[q.name] || !fin(q.value) || q.value <= 0) return;
        F.shapes.push({ type: "line", xref: "x", yref: "y domain", x0: q.value, x1: q.value, y0: 0, y1: 1, line: { color: rc, width: 1.2, dash: "dot" }, opacity: 0.75, layer: "below" });
        F.shapeMap.push(null);
        F.anns.push({ x: xlog ? log10(q.value) : q.value, y: 1, xref: "x", yref: "y domain", yanchor: "bottom", showarrow: false, yshift: 2,
          text: "ref. " + q.name, font: { size: Math.max(9, Q.labelSize - 1), color: rc, family: st.appearance.fontFamily } });
        F.annMap.push(null);
      });
      F.notes.push("Reference batch: " + plainText(refName) + ". Dotted lines mark its quantiles; labels ΔD50 = D50(batch) − D50(reference): positive = coarser, negative = finer.");
    }
    var xr = sizeAxisDefaults(ctx), tx = defaultTexts(ctx);
    F.layout.xaxis = buildAxis(ctx, "x", { title: autoLabel(ctx, "x", tx.x), range: axisRange(st.axes.x, xr[0], xr[1], xlog) });
    F.layout.yaxis = buildAxis(ctx, "y", { cat: true, title: autoLabel(ctx, "y", tx.y), reversed: true, noSpikes: true });
    F.layout.yaxis.showgrid = false;
    F.sizeAxes = ["xaxis"];
  }

  // ΔQ₃(x) = Q₃(batch) − Q₃(reference); values computed in Python (/api/graph_reference)
  function buildQ3Diff(ctx, F) {
    var st = ctx.style, dec = st.inspector.decimals;
    var xlog = st.axes.x.type === "log";
    var refDs = refDataset(ctx);
    var top = 0, xs = [];
    if (!refDs) F.notes.push("Choose a reference batch above the graphs to show the differences.");
    var refName = refDs ? seriesName(ctx, refDs) : "";
    ctx.datasets.forEach(function (d, i) {
      if (!refDs || d.key === refDs.key) return;
      var s = st.series[d.key], name = seriesName(ctx, d), r = refResult(ctx, d.key);
      if (!r || !r.ok) { if (r) F.notes.push(plainText(name) + ": " + r.error); return; }
      var pts = [];
      r.diff.forEach(function (p, j) { if (fin(p.x) && fin(p.dq3) && (!xlog || p.x > 0)) pts.push({ p: p, j: j }); });
      pts.forEach(function (o) { top = Math.max(top, Math.abs(o.p.dq3)); xs.push(o.p.x); });
      var main = pts.filter(function (o) { return !o.p.assumed; });
      var ext = pts.filter(function (o) { return o.p.assumed; });
      if (main.length && ext.length) ext.unshift(main[main.length - 1]);
      var cd = function (o) {
        var p = o.p;
        return [p.q3, p.q3_ref, BASIS_TEXT[p.basis] || p.basis,
          p.dq3 > 0.0005 ? "finer than the reference at this size" : (p.dq3 < -0.0005 ? "coarser than the reference at this size" : "same as the reference"),
          p.fallback ? "<br>log → linear fallback in the pan interval" : ""];
      };
      var ht = "<b>" + hv(name) + "</b> vs. " + hv(refName) + "<br>x = %{x:." + dec + "f} µm · ΔQ₃ = %{y:+." + dec + "f} pp" +
        "<br>Q₃ = %{customdata[0]:." + dec + "f} % (batch) vs. %{customdata[1]:." + dec + "f} % (reference)<br>%{customdata[3]}<br><i>%{customdata[2]}</i>%{customdata[4]}<extra></extra>";
      var op = seriesOpacity(ctx, d.key, s.opacity), rank = legendRank(ctx, d.key, i);
      F.data.push({
        type: "scatter", mode: lineMode(s), name: rich(name), x: main.map(function (o) { return o.p.x; }), y: main.map(function (o) { return o.p.dq3; }),
        customdata: main.map(cd), line: { color: s.color, width: s.width, dash: s.dash }, marker: markerObj(s),
        opacity: op, visible: s.visible ? true : "legendonly", legendgroup: d.key, legendrank: rank, hovertemplate: ht,
        meta: { key: d.key, role: "diff", idx: main.map(function (o) { return o.j; }) }
      });
      if (ext.length > 1) {
        F.data.push({
          type: "scatter", mode: "lines+markers", x: ext.map(function (o) { return o.p.x; }), y: ext.map(function (o) { return o.p.dq3; }),
          customdata: ext.map(cd), line: { color: s.color, width: Math.max(1, s.width * 0.75), dash: "dash" },
          marker: { symbol: "diamond-open", size: ext.map(function (_o, k) { return k === 0 && main.length ? 0 : s.markerSize + 2; }), color: s.color, line: { width: 1.5, color: s.color } },
          opacity: op * 0.8, visible: s.visible, showlegend: false, legendgroup: d.key, hovertemplate: ht,
          meta: { key: d.key, role: "diff", idx: ext.map(function (o) { return o.j; }) }
        });
      }
    });
    if (refDs && xs.length) {
      var rs = st.series[refDs.key];
      F.data.push({
        type: "scatter", mode: "lines", x: [Math.min.apply(null, xs), Math.max.apply(null, xs)], y: [0, 0],
        name: "Reference: " + rich(refName) + " (ΔQ₃ = 0)", line: { color: rs.color, width: Math.max(1.5, rs.width), dash: rs.dash },
        opacity: rs.opacity, visible: rs.visible ? true : "legendonly", legendgroup: refDs.key, legendrank: legendRank(ctx, refDs.key, 0),
        hoverinfo: "skip", meta: { key: refDs.key, role: "ref" }
      });
      var hint = { size: Math.max(9, st.axes.y.tickSize - 1), color: st.appearance.fontColor, family: st.appearance.fontFamily };
      F.anns.push({ xref: "x domain", yref: "y domain", x: 0.01, y: 0.99, xanchor: "left", yanchor: "top", showarrow: false, text: "↑ finer than reference", font: hint, opacity: 0.65 });
      F.annMap.push(null);
      F.anns.push({ xref: "x domain", yref: "y domain", x: 0.01, y: 0.01, xanchor: "left", yanchor: "bottom", showarrow: false, text: "↓ coarser than reference", font: hint, opacity: 0.65 });
      F.annMap.push(null);
    }
    var lim = Math.max(5, Math.ceil(top * 1.25));
    var xr = sizeAxisDefaults(ctx), tx = defaultTexts(ctx);
    F.layout.xaxis = buildAxis(ctx, "x", { title: autoLabel(ctx, "x", tx.x), range: axisRange(st.axes.x, xr[0], xr[1], xlog) });
    F.layout.yaxis = buildAxis(ctx, "y", { title: autoLabel(ctx, "y", tx.y), range: axisRange(st.axes.y, -lim, lim, false), allowNegative: true });
    F.sizeAxes = ["xaxis"];
  }

  function buildFlow(ctx, F) {
    var st = ctx.style, dec = st.inspector.decimals;
    var flows = (ctx.extra && ctx.extra.flow) || [];
    var specs = ((ctx.extra && ctx.extra.flow_specs) || []).filter(function (sp) { return flows.some(function (f) { return f[sp.key]; }); });
    var byKey = {};
    flows.forEach(function (f) { byKey[f.key] = f; });
    var n = Math.max(specs.length, 1), gap = 0.06, w = (1 - gap * (n - 1)) / n;
    var names = ctx.datasets.map(function (d) { return rich(seriesName(ctx, d)); });
    specs.forEach(function (sp, j) {
      var xid = j === 0 ? "x" : "x" + (j + 1);
      var vals = ctx.datasets.map(function (d) { var f = byKey[d.key]; return f && f[sp.key] ? f[sp.key].value : null; }).filter(fin);
      var top = Math.max.apply(null, vals.concat([sp.good_limit])) * 1.25;
      if (!(top > sp.lo)) top = sp.lo + 1;
      var ax = buildAxis(ctx, "x", { title: "", range: [sp.lo, top], domain: [j * (w + gap), j * (w + gap) + w], anchor: "y" });
      F.layout[j === 0 ? "xaxis" : "xaxis" + (j + 1)] = ax;
      F.shapes.push({ type: "rect", xref: xid, yref: "y domain", x0: sp.lo, x1: sp.good_limit, y0: 0, y1: 1, fillcolor: "#1baf7a", opacity: 0.12, line: { width: 0 }, layer: "below" });
      F.shapeMap.push(null);
      // The "good" zone is not only a colour: dotted limit line + text label (readable in black & white)
      F.shapes.push({ type: "line", xref: xid, yref: "y domain", x0: sp.good_limit, x1: sp.good_limit, y0: 0, y1: 1, line: { color: "#0b6b47", width: 1.2, dash: "dot" }, layer: "below" });
      F.shapeMap.push(null);
      F.anns.push({ xref: xid, yref: "y domain", x: sp.good_limit, y: 1, xanchor: "right", yanchor: "top", xshift: -3, yshift: -2, showarrow: false,
        text: "good ≤ " + sp.good_limit + (sp.unit === "°" ? "°" : sp.unit ? " " + esc(sp.unit) : ""),
        font: { size: Math.max(9, st.axes.x.tickSize - 1), color: "#0b6b47", family: st.appearance.fontFamily }, bgcolor: "rgba(255,255,255,0.8)", borderpad: 1 });
      F.annMap.push(null);
      F.anns.push({ xref: xid + " domain", yref: "paper", x: 0, y: 1, yanchor: "bottom", xanchor: "left", showarrow: false, yshift: 4,
        text: "<b>" + esc(sp.title) + (sp.unit ? " [" + esc(sp.unit) + "]" : "") + "</b>", font: { size: st.text.labelSize, color: st.text.labelColor, family: st.appearance.fontFamily } });
      F.annMap.push(null);
      ctx.datasets.forEach(function (d, i) {
        var s = st.series[d.key], f = byKey[d.key], m = f && f[sp.key];
        if (!m) {
          F.anns.push({ xref: xid, yref: "y", x: sp.lo + (top - sp.lo) * 0.02, y: names[i], text: "n/a", showarrow: false, xanchor: "left", font: { size: 11, color: st.appearance.fontColor } });
          F.annMap.push(null);
          return;
        }
        F.data.push({
          type: "bar", orientation: "h", xaxis: xid, yaxis: "y", x: [m.value - sp.lo], base: [sp.lo], y: [names[i]], width: 0.62,
          name: rich(seriesName(ctx, d)), showlegend: j === 0, legendgroup: d.key, legendrank: legendRank(ctx, d.key, i),
          text: [fmt(m.value, Math.max(dec, 2)) + (sp.unit === "°" ? "°" : sp.unit ? " " + sp.unit : "")], textposition: "outside", cliponaxis: false,
          textfont: { size: st.axes.x.tickSize, color: st.appearance.fontColor },
          customdata: [[m.value, m.rating, sp.good_limit, sp.title, sp.unit]],
          marker: { color: s.fillColor || s.color, opacity: s.barOpacity, line: { color: s.barLineColor, width: s.barLineWidth } },
          opacity: seriesOpacity(ctx, d.key, 1), visible: s.visible ? true : "legendonly",
          hovertemplate: "<b>" + hv(seriesName(ctx, d)) + "</b><br>" + esc(sp.title) + " = %{customdata[0]:." + Math.max(dec, 2) + "f} " + esc(sp.unit) +
            "<br>Rating: %{customdata[1]}<br><i>Calculated · click for details</i><extra></extra>",
          meta: { key: d.key, role: "flow", metric: sp.key }
        });
      });
    });
    F.layout.yaxis = buildAxis(ctx, "y", { cat: true, title: autoLabel(ctx, "y", ""), reversed: true, noSpikes: true });
    F.layout.yaxis.showgrid = false;
    // Keep every batch on the category axis (also those without flowability data -> "n/a")
    F.layout.yaxis.categoryorder = "array"; F.layout.yaxis.categoryarray = names;
    F.layout.yaxis.range = [names.length - 0.5, -0.5]; F.layout.yaxis.autorange = false;
    F.layout.barmode = "overlay";
    if (!specs.length) F.notes.push("No flowability columns were found in the uploaded CSV files.");
  }

  function addUserAnnotations(ctx, F, includeUser) {
    var st = ctx.style;
    if (!includeUser) return;
    var xlog = st.axes.x.type === "log" && KIND_INFO[ctx.kind].x === "size";
    var cat = KIND_INFO[ctx.kind].x !== "size";
    st.annotations.forEach(function (a) {
      var color = a.color;
      var lineSt = { color: color, width: a.width, dash: a.dash };
      if (a.type === "text" || a.type === "arrow") {
        if (!fin(a.x) || !fin(a.y) || (xlog && a.x <= 0)) return;
        var ann = { x: xlog ? log10(a.x) : a.x, y: a.y, xref: "x", yref: "y", text: rich(a.text || " "), font: { size: a.fontSize, color: color, family: st.appearance.fontFamily },
          opacity: a.opacity, name: "u|" + a.id, captureevents: true };
        if (a.type === "arrow") { ann.showarrow = true; ann.arrowhead = 2; ann.arrowsize = 1; ann.arrowwidth = a.width; ann.arrowcolor = color; ann.ax = a.ax; ann.ay = a.ay; ann.bgcolor = hexToRgba(st.appearance.plotBg, 0.8); }
        else { ann.showarrow = false; }
        F.userAnns.push(ann); F.userAnnMap.push({ type: "user", id: a.id });
        return;
      }
      var sh = null;
      if (a.type === "hline" && fin(a.y)) sh = { type: "line", xref: "x domain", yref: "y", x0: 0, x1: 1, y0: a.y, y1: a.y, line: lineSt };
      else if (a.type === "vline" && fin(a.x) && !(xlog && a.x <= 0) && !cat) sh = { type: "line", xref: "x", yref: "y domain", x0: a.x, x1: a.x, y0: 0, y1: 1, line: lineSt };
      else if (a.type === "point" && fin(a.x) && fin(a.y) && !(xlog && a.x <= 0) && !cat) sh = { type: "circle", xref: "x", yref: "y", xsizemode: "pixel", ysizemode: "pixel", xanchor: a.x, yanchor: a.y, x0: -9, x1: 9, y0: -9, y1: 9, line: { color: color, width: Math.max(2, a.width) } };
      else if (a.type === "xrange" && fin(a.x) && fin(a.x2) && !cat && !(xlog && (a.x <= 0 || a.x2 <= 0))) sh = { type: "rect", xref: "x", yref: "y domain", x0: a.x, x1: a.x2, y0: 0, y1: 1, fillcolor: color, line: { width: 0 }, opacity: a.opacity, layer: "below" };
      else if (a.type === "region" && fin(a.x) && fin(a.x2) && fin(a.y) && fin(a.y2) && !cat && !(xlog && (a.x <= 0 || a.x2 <= 0))) sh = { type: "rect", xref: "x", yref: "y", x0: a.x, x1: a.x2, y0: a.y, y1: a.y2, fillcolor: color, line: { color: color, width: a.width, dash: "dash" }, opacity: a.opacity, layer: "below" };
      if (!sh) return;
      sh.editable = true;
      sh.name = "u|" + a.id;
      if (a.type === "hline" || a.type === "vline") sh.opacity = a.opacity;
      if (a.text && a.type !== "point") sh.label = { text: rich(a.text), font: { size: a.fontSize, color: color }, textposition: a.type === "vline" ? "end" : (a.type === "hline" ? "end" : "top left") };
      F.userShapes.push(sh); F.userShapeMap.push({ type: "user", id: a.id });
    });
  }

  function addSessionOverlays(ctx, F, includeUser) {
    var st = ctx.style, state = ctx.state;
    if (!state || !includeUser) return;
    if (st.inspector.pinHighlight && state.pins.length) {
      var groups = {};
      state.pins.forEach(function (p) {
        if (!fin(p.px) || p.py === undefined || p.py === null) return;
        var k = (p.xaxis || "x") + "|" + (p.yaxis || "y");
        (groups[k] = groups[k] || []).push(p);
      });
      Object.keys(groups).forEach(function (k) {
        var ps = groups[k], ax = k.split("|");
        F.data.push({ type: "scatter", mode: "markers+text", xaxis: ax[0], yaxis: ax[1], x: ps.map(function (p) { return p.px; }), y: ps.map(function (p) { return p.py; }),
          text: ps.map(function (p) { return "#" + p.n; }), textposition: "top right", textfont: { size: 10, color: "#c0392b" },
          marker: { symbol: "circle-open", size: 17, color: "#c0392b", line: { width: 2.2, color: "#c0392b" } }, hoverinfo: "skip", showlegend: false, cliponaxis: false, meta: { role: "pins" } });
      });
    }
    if (ctx.kind === "q3" && st.inspector.guides && state.queries.length) {
      var gx = [], gy = [], tx = [], cd = [];
      var dec = st.inspector.decimals;
      var xlog = st.axes.x.type === "log";
      var farLeft = xlog ? 1e-6 : -1e9;
      state.queries.forEach(function (q) {
        q.results.forEach(function (r) {
          if (!r.ok) return;
          var color = (st.series[r.key] && st.series[r.key].color) || "#c0392b";
          if (xlog && !(r.x > 0)) return;
          F.shapes.push({ type: "line", xref: "x", yref: "y", x0: r.x, x1: r.x, y0: -1000, y1: r.q3, line: { color: color, width: 1.2, dash: "dot" } });
          F.shapeMap.push(null);
          F.shapes.push({ type: "line", xref: "x", yref: "y", x0: farLeft, x1: r.x, y0: r.q3, y1: r.q3, line: { color: color, width: 1.2, dash: "dot" } });
          F.shapeMap.push(null);
          gx.push(r.x); gy.push(r.q3); tx.push(r.name || r.key);
          cd.push([methodText(r.mode, r.fallback), r.type === "size" ? "x = " + fmt(r.input, dec) + " µm (input)" : "Q₃ = " + fmt(r.input, dec) + " % (input)"]);
        });
      });
      if (gx.length) F.data.push({ type: "scatter", mode: "markers", x: gx, y: gy, text: tx, customdata: cd,
        marker: { symbol: "x", size: 11, color: "#c0392b", line: { width: 1, color: "#ffffff" } }, showlegend: false, cliponaxis: false,
        hovertemplate: "<b>%{text}</b><br>x = %{x:." + dec + "f} µm · Q₃ = %{y:." + dec + "f} %<br><i>Read-out (interpolated) · details below the graph</i><extra></extra>",
        meta: { role: "query" } });
    }
  }

  function legendLayout(st) {
    var lg = st.legend;
    var P = { "top-left": [0, 1], "top-center": [0.5, 1], "top-right": [1, 1], "middle-left": [0, 0.5], "middle-right": [1, 0.5], "bottom-left": [0, 0], "bottom-center": [0.5, 0], "bottom-right": [1, 0] };
    var p = P[lg.position] || P["top-left"];
    var out = {
      orientation: lg.orientation === "h" ? "h" : "v", font: { size: lg.fontSize, color: lg.fontColor, family: st.appearance.fontFamily },
      bgcolor: hexToRgba(lg.bg, lg.bgOpacity), bordercolor: lg.border, borderwidth: lg.borderWidth,
      title: { text: lg.title ? rich(lg.title) : "", font: { size: lg.fontSize, color: lg.fontColor, weight: 700 } },
      traceorder: "normal", groupclick: "togglegroup", itemsizing: "constant"
    };
    if (lg.inside) {
      out.x = p[0] === 0 ? 0.01 : (p[0] === 1 ? 0.99 : 0.5); out.y = p[1] === 1 ? 0.99 : (p[1] === 0 ? 0.01 : 0.5);
      out.xanchor = p[0] === 0 ? "left" : (p[0] === 1 ? "right" : "center"); out.yanchor = p[1] === 1 ? "top" : (p[1] === 0 ? "bottom" : "middle");
    } else if (p[0] === 1) { out.x = 1.02; out.xanchor = "left"; out.y = p[1] === 1 ? 1 : (p[1] === 0 ? 0 : 0.5); out.yanchor = p[1] === 1 ? "top" : (p[1] === 0 ? "bottom" : "middle"); }
    else if (p[0] === 0) { out.x = -0.1; out.xanchor = "right"; out.y = p[1] === 1 ? 1 : (p[1] === 0 ? 0 : 0.5); out.yanchor = p[1] === 1 ? "top" : (p[1] === 0 ? "bottom" : "middle"); }
    else if (p[1] === 1) { out.x = 0.5; out.xanchor = "center"; out.y = 1.02; out.yanchor = "bottom"; }
    else { out.x = 0.5; out.xanchor = "center"; out.y = -0.18; out.yanchor = "top"; }
    return out;
  }

  /*
   * buildFigure(ctx, opt) — opt.export: export settings (title/legend/annotations/transparent),
   * opt.size: {width, height} in layout px, opt.view: axis ranges to freeze (current zoom).
   */
  /* Full-number tick labels for logarithmic particle-size axes (50, 100, 200, 500 ... µm)
   * instead of Plotly's abbreviated "2 3 4 ... 9" digits between the decades. The tick set
   * adapts to the visible range: 1-2-5 per decade for wide views, 1...9 per decade for about
   * one decade, and evenly spaced round values when zoomed in further. */
  function niceStep(raw) {
    var p = Math.pow(10, Math.floor(log10(raw))), m = raw / p;
    return (m <= 1 ? 1 : m <= 2 ? 2 : m <= 2.5 ? 2.5 : m <= 5 ? 5 : 10) * p;
  }
  function tickLabel(v) {
    var d = v >= 10 ? 0 : (v >= 1 ? 1 : Math.min(6, Math.ceil(-log10(v)) + 1));
    return String(+v.toFixed(d));
  }
  function logSizeTicks(r) {
    var a = Math.min(r[0], r[1]), b = Math.max(r[0], r[1]), span = b - a;
    var lo = Math.pow(10, a), hi = Math.pow(10, b), vals = [];
    if (!isFinite(span) || span <= 0) return null;
    var minor = [];
    var inside = function (v) { return v >= lo * 0.9999 && v <= hi * 1.0001; };
    if (span >= 0.75) {
      var wide = span > 1.6;
      var mant = wide ? [1, 2, 5] : [1, 2, 3, 4, 5, 6, 7, 8, 9];
      var mmin = wide ? [3, 4, 6, 7, 8, 9] : [1.5, 2.5, 3.5, 4.5, 5.5, 6.5, 7.5, 8.5, 9.5];
      for (var e = Math.floor(a) - 1; e <= Math.ceil(b); e++) {
        var p10 = Math.pow(10, e);
        mant.forEach(function (m) { var v = +(m * p10).toPrecision(12); if (inside(v)) vals.push(v); });
        if (span <= 2.5 || wide) mmin.forEach(function (m) { var v = +(m * p10).toPrecision(12); if (inside(v)) minor.push(v); });
      }
    } else {
      var step = niceStep((hi - lo) / 6);
      for (var v = Math.ceil(lo / step) * step; v <= hi * 1.0001; v += step) vals.push(+v.toPrecision(12));
      for (var w = Math.ceil(lo / (step / 2)) * (step / 2); w <= hi * 1.0001; w += step / 2) {
        w = +w.toPrecision(12); if (vals.indexOf(w) < 0) minor.push(w);
      }
    }
    return { vals: vals, text: vals.map(tickLabel), minor: minor };
  }
  // Layout keys of the x-axes that get the full-number labels (log particle-size axes whose
  // tick spacing / number format has not been set by hand in the Axes tab)
  function logTickAxes(ctx, L) {
    var a = ctx.style.axes.x;
    if (KIND_INFO[ctx.kind].x !== "size" || a.type !== "log" || a.dtick !== "" || a.sci || a.decimals !== "") return [];
    return Object.keys(L).filter(function (k) { return /^xaxis\d*$/.test(k) && L[k] && L[k].type === "log"; });
  }
  function applyLogTicks(ax, range) {
    var t = Array.isArray(range) ? logSizeTicks(range) : null;
    if (!t || !t.vals.length) return;
    ax.tickmode = "array"; ax.tickvals = t.vals; ax.ticktext = t.text;
    if (ax.minor) { ax.minor.tickmode = "array"; ax.minor.tickvals = t.minor; }
  }

  function buildFigure(ctx, opt) {
    opt = opt || {};
    var st = ctx.style, ap = st.appearance, tx = st.text;
    var ex = opt.export || null;
    var F = { data: [], layout: {}, shapes: [], shapeMap: [], anns: [], annMap: [], userAnns: [], userAnnMap: [], userShapes: [], userShapeMap: [], notes: [], qlists: {}, sizeAxes: [] };
    var includeUser = !ex || ex.annotations;
    switch (ctx.kind) {
      case "q3": buildQ3(ctx, F); break;
      case "q3d": case "q3dmulti": buildDensity(ctx, F); break;
      case "dq3grouped": buildGrouped(ctx, F); break;
      case "quantcmp": buildQuantCmp(ctx, F); break;
      case "q3diff": buildQ3Diff(ctx, F); break;
      case "flow": buildFlow(ctx, F); break;
      default: throw new Error("Unknown graph kind " + ctx.kind);
    }
    addUserAnnotations(ctx, F, includeUser);
    addSessionOverlays(ctx, F, includeUser && !ex);
    var L = F.layout;
    var deft = defaultTexts(ctx);
    var title = tx.title !== null && tx.title !== undefined ? tx.title : deft.title;
    var subtitle = tx.subtitle !== null && tx.subtitle !== undefined ? tx.subtitle : deft.subtitle;
    var showTitle = tx.showTitle && (!ex || ex.title) && (title || subtitle);
    L.font = { family: ap.fontFamily, size: ap.fontSize, color: ap.fontColor };
    L.paper_bgcolor = ex && ex.transparent ? "rgba(0,0,0,0)" : ap.paperBg;
    L.plot_bgcolor = ex && ex.transparent ? "rgba(0,0,0,0)" : ap.plotBg;
    L.margin = { l: ap.marginL, r: ap.marginR, t: showTitle ? ap.marginT : Math.min(ap.marginT, 36), b: ap.marginB, pad: 0, autoexpand: true };
    if (showTitle) {
      var align = tx.titleAlign;
      L.title = {
        text: rich(title || ""), xref: "container", x: align === "left" ? 0.02 : (align === "right" ? 0.98 : 0.5),
        xanchor: align === "left" ? "left" : (align === "right" ? "right" : "center"), yref: "container", y: 0.985, yanchor: "top",
        font: fontObj(tx.fontFamily, tx.titleSize, tx.titleColor, tx.titleBold, tx.titleItalic), pad: { t: 4, b: 4 }
      };
      if (subtitle) L.title.subtitle = { text: rich(subtitle), font: { family: tx.fontFamily, size: Math.max(9, Math.round(tx.titleSize * 0.66)), color: tx.titleColor } };
    } else {
      L.title = { text: "" };
    }
    L.showlegend = st.legend.show && (!ex || ex.legend);
    L.legend = legendLayout(st);
    L.hovermode = ctx.state && ctx.state.queryClick ? false : "closest";
    L.hoverlabel = { font: { family: ap.fontFamily, size: Math.max(11, ap.fontSize - 1) }, align: "left" };
    if (ctx.state && ctx.state.spikes && !ex) L.spikedistance = -1;
    L.dragmode = ctx.state ? (ctx.state.queryClick ? false : ctx.state.dragmode) : "zoom";
    L.uirevision = ctx.id + "|" + (ctx.state ? ctx.state.uirev : 0);
    L.shapes = F.userShapes.concat(F.shapes);
    L.annotations = F.userAnns.concat(F.anns);
    F.annIndex = F.userAnnMap.concat(F.annMap);
    F.shapeIndex = F.userShapeMap.concat(F.shapeMap);
    if (opt.size) { L.width = opt.size.width; L.height = opt.size.height; L.autosize = false; }
    if (opt.view) Object.keys(opt.view).forEach(function (k) {
      if (L[k]) { L[k].range = opt.view[k].slice(); L[k].autorange = false; }
    });
    F.logTickAxes = logTickAxes(ctx, L);
    F.logTickAxes.forEach(function (k) { applyLogTicks(L[k], L[k].range); });
    return F;
  }
  G._buildFigure = buildFigure;

  // textEdit: { title, axes, legend } - which texts can be edited by clicking them in the graph.
  // The app's own toolbar replaces Plotly's mode bar, so only one toolbar is shown.
  function plotConfig(staticMode, textEdit) {
    var te = textEdit || {};
    return {
      responsive: true, scrollZoom: !staticMode, displaylogo: false, displayModeBar: false,
      modeBarButtonsToRemove: ["toImage", "sendDataToCloud", "lasso2d", "select2d"],
      edits: { annotationPosition: true, annotationTail: true, annotationText: false, axisTitleText: !!te.axes, titleText: !!te.title,
        legendText: !!te.legend, legendPosition: false, shapePosition: false },
      doubleClick: "reset+autosize", showTips: false
    };
  }
  // Direct text editing only where every editable text exists: Plotly shows a grey
  // "Click to enter ..." placeholder for empty editable titles, which would clutter the graph.
  function textEditFor(F) {
    var L = F.layout, axes = true;
    Object.keys(L).forEach(function (k) {
      if (/^[xy]axis\d*$/.test(k) && !(L[k].title && L[k].title.text)) axes = false;
    });
    return { title: !!(L.title && L.title.text), axes: axes && !!L.xaxis && !!L.yaxis && !L.xaxis2 && !L.yaxis2, legend: !!L.showlegend };
  }

  /* ------------------------------------------------------------------------
   * Graph instances: DOM, rendering, interaction, inspector, queries
   * ---------------------------------------------------------------------- */
  var registry = new Map();   // graph id -> Graph
  var syncing = false;
  var activeGraph = null;      // graph that receives scroll-zoom and keyboard shortcuts
  var HISTORY_MAX = 100;

  /*
   * Zoom limits: the view may extend at most 1 decade (log axes) or half the default span
   * (linear axes) beyond the application's default range on each side; zooming in stops at
   * 0.02 decades or 1/1000 of the default span. `def` and `r` are in Plotly axis units.
   */
  // Outer zoom/pan bounds of an axis in Plotly axis units. On a linear axis whose default
  // range starts at or above 0 the lower bound never goes below 0 (no negative particle
  // sizes, Q3 percentages, q3 densities or flow values are ever shown, on x or y).
  function axisBounds(def, isLog, floorZero) {
    var span0 = def[1] - def[0];
    var margin = isLog ? 0.25 : span0 * 0.5;
    var lo = def[0] - margin, hi = def[1] + margin;
    if (floorZero && !isLog && def[0] >= 0) lo = Math.max(0, lo);
    return [lo, hi];
  }
  function clampRange(r, def, isLog, floorZero) {
    if (!Array.isArray(r) || !Array.isArray(def) || !(def[1] > def[0])) return r;
    var span0 = def[1] - def[0];
    var bd = axisBounds(def, isLog, floorZero);
    var lo = bd[0], hi = bd[1];
    var maxSpan = hi - lo, minSpan = isLog ? 0.02 : span0 / 1000;
    var a = Math.min(r[0], r[1]), b = Math.max(r[0], r[1]);
    if (!isFinite(a) || !isFinite(b)) return [def[0], def[1]];
    var span = b - a;
    if (span > maxSpan) { a = lo; b = hi; }
    else if (span < minSpan) { var c = (a + b) / 2; a = c - minSpan / 2; b = c + minSpan / 2; }
    if (a < lo) { b += lo - a; a = lo; }
    if (b > hi) { a -= b - hi; b = hi; }
    return [a, b];
  }

  function setActiveGraph(g) {
    if (activeGraph === g) return;
    if (activeGraph && activeGraph.root) activeGraph.root.classList.remove("g5g-active");
    activeGraph = g;
    if (g && g.root) g.root.classList.add("g5g-active");
  }
  // A click inside a graph activates it (scroll-zoom + shortcuts); a click elsewhere deactivates.
  document.addEventListener("mousedown", function (e) {
    var t = e.target;
    if (!t || !t.closest) return;
    if (t.closest("#g5g-drawer") || t.closest("#g5g-toasts")) return;
    var root = t.closest(".g5g");
    var g = null;
    if (root) registry.forEach(function (x) { if (x.root === root) g = x; });
    var inMenu = t.closest(".g5g-more");
    registry.forEach(function (x) { if (!inMenu || !x.root.contains(inMenu)) x.toggleMenu(false); });
    setActiveGraph(g);
  }, true);

  function Graph(slot, spec) {
    this.slot = slot;
    this.id = spec.id;
    this.state = { pins: [], queries: [], dragmode: "zoom", spikes: false, queryClick: false, max: false, uirev: 1, inspector: false, pinSeq: 0 };
    this.qcache = new Map();
    this._pending = false;
    this._destroyed = false;
    this.buildDom();
    this.setData(spec);
  }

  Graph.prototype.ctx = function () {
    return { id: this.id, kind: this.kind, datasets: this.datasets, extra: this.extra, style: this.style, state: this.state, qcache: this.qcache };
  };

  Graph.prototype.setData = function (spec) {
    // stateKey (optional): changes when derived content changes without new data (e.g. another reference batch)
    var oldSig = (this.datasets || []).map(function (d) { return d.signature; }).join(",") + ((this.spec && this.spec.stateKey) ? "|" + this.spec.stateKey : "");
    this.spec = spec;
    this.kind = spec.kind;
    this.datasets = spec.datasets || [];
    this.extra = spec.extra || null;
    this.syncGroup = spec.sync || null;
    this.staticPng = spec.staticPng || null;
    var newSig = this.datasets.map(function (d) { return d.signature; }).join(",") + (spec.stateKey ? "|" + spec.stateKey : "");
    if (spec.freshStyle && this._styleSig !== newSig) {
      // Each new calculation starts from the default ("original") look, exactly like the
      // sieve-comparison graphs; customizations only apply to the data they were made for.
      delete STYLES[this.id]; persistStyles();
    }
    this._styleSig = newSig;
    this.style = sanitizeStyle(this.ctx(), STYLES[this.id]);
    if (oldSig !== newSig) {
      // New experimental data: forget the old zoom window (Plotly would otherwise keep it via
      // uirevision and show an empty part of the new graph), pins, queries and undo history.
      this.state.uirev += 1;
      this._prevRanges = null;
    }
    if (oldSig && oldSig !== newSig) {
      // New experimental data: pinned values and query results referred to the old dataset
      this.state.pins = []; this.state.queries = []; this.nav = null; this.navRec = null;
      this.hist = { past: [], future: [] }; this._last = null;
      if (this.updateUndoButtons) this.updateUndoButtons();
    }
    this.root.setAttribute("data-kind", this.kind);
    this.updateToolbar();
    this.render();
    this.ensureCustomQuantiles();
  };

  Graph.prototype.buildDom = function () {
    var self = this;
    var root = document.createElement("div");
    root.className = "g5g";
    root.setAttribute("data-gid", this.id);
    root.innerHTML =
      '<div class="g5g-toolbar" role="toolbar" aria-label="Graph tools">' +
      '<span class="g5g-grp" role="group" aria-label="Main actions">' +
      '<button type="button" class="g5g-btn g5g-btn-main" data-a="edit" title="Change colours, titles, axes, legend … (E)">&#9998; Edit Graph</button>' +
      '<button type="button" class="g5g-btn g5g-read-btn hidden" data-a="read" aria-pressed="false" title="Move the mouse over the graph to see Q₃ at any particle size; click to keep the value">&#128205; Read values</button>' +
      '<button type="button" class="g5g-btn" data-a="inspect" aria-pressed="false" title="Show pinned points and read-outs below the graph">Inspect Data</button>' +
      '<button type="button" class="g5g-btn" data-a="export" title="Save as PNG, SVG, PDF, HTML, CSV or JSON">Export</button>' +
      "</span>" +
      '<span class="g5g-grp" role="group" aria-label="View">' +
      '<button type="button" class="g5g-btn" data-a="undo" title="Undo (Ctrl+Z)" disabled>&#8630; Undo</button>' +
      '<button type="button" class="g5g-btn" data-a="redo" title="Redo (Ctrl+Y or Ctrl+Shift+Z)" disabled>&#8631; Redo</button>' +
      '<span class="g5g-seg"><button type="button" class="g5g-btn" data-a="mode-zoom" aria-pressed="false" title="Drag a rectangle to zoom in">Zoom</button><button type="button" class="g5g-btn" data-a="mode-pan" aria-pressed="false" title="Drag to move the view">Pan</button></span>' +
      '<button type="button" class="g5g-btn" data-a="reset-zoom" title="Back to the default view (0, R or Home; double-click in the graph)">Reset Zoom</button>' +
      '<button type="button" class="g5g-btn" data-a="max" title="Enlarge to full window (F; Esc to close)">Full Screen</button>' +
      "</span>" +
      '<span class="g5g-sep"></span>' +
      '<span class="g5g-more"><button type="button" class="g5g-btn" data-a="more" aria-haspopup="true" aria-expanded="false" title="More view and style options">&#8943; More</button>' +
      '<div class="g5g-menu hidden" role="menu" aria-label="More graph options">' +
      '<button type="button" class="g5g-btn" role="menuitem" data-a="spikes">Crosshair: off<span class="g5g-menu-hint">Guide lines that follow the cursor</span></button>' +
      '<button type="button" class="g5g-btn" role="menuitem" data-a="autoscale">Fit all data<span class="g5g-menu-hint">Zoom so every plotted point is visible (can differ from Reset Zoom)</span></button>' +
      '<button type="button" class="g5g-btn g5g-sync hidden" role="menuitem" data-a="sync">Sync zoom<span class="g5g-menu-hint">Zoom the particle-size axis of related graphs together</span></button>' +
      '<div class="g5g-menu-sep"></div>' +
      '<button type="button" class="g5g-btn" role="menuitem" data-a="load-style">Apply a style preset …<span class="g5g-menu-hint">Publication, black &amp; white, colour-blind friendly …</span></button>' +
      '<button type="button" class="g5g-btn" role="menuitem" data-a="save-style">Save current style …</button>' +
      '<button type="button" class="g5g-btn" role="menuitem" data-a="reset-style">Reset style to default<span class="g5g-menu-hint">Can be undone</span></button>' +
      '<div class="g5g-menu-sep"></div>' +
      '<button type="button" class="g5g-btn g5g-static hidden" role="menuitem" data-a="static">&#11015; Original report image (PNG)</button>' +
      '<button type="button" class="g5g-btn" role="menuitem" data-a="help">&#9000; Keyboard shortcuts &amp; tips</button>' +
      "</div></span>" +
      "</div>" +
      '<div class="g5g-help hidden"></div>' +
      '<div class="g5g-plotwrap" tabindex="0" role="group" aria-roledescription="interactive graph"><button type="button" class="g5g-close-max hidden" data-a="max">&times; Close full screen</button>' +
      '<div class="g5g-badge" title="Scroll = zoom, + / − = zoom, Ctrl+Z = undo, ? = all shortcuts">&#9679; Active &middot; Esc to leave</div>' +
      '<div class="g5g-wheelhint">Click the graph first to zoom with the mouse wheel</div>' +
      '<div class="g5g-plot" aria-hidden="true"></div><div class="g5g-livelayer hidden" aria-hidden="true"></div></div>' +
      '<p class="g5g-sr g5g-summary"></p>' +
      '<p class="g5g-sr g5g-navinfo">Open Inspect Data to step through the data points with the arrow keys: left and right move along a series, up and down switch series, Enter pins the point.</p>' +
      '<div class="g5g-sr g5g-live" role="status" aria-live="polite"></div>' +
      '<div class="g5g-key" aria-label="Value types in this graph"></div>' +
      '<div class="g5g-notes"></div>' +
      '<details class="g5g-tableview"><summary>&#9638; Show data as table</summary><div class="g5g-tv-body"></div></details>' +
      '<div class="g5g-inspector hidden"></div>';
    this.root = root;
    this.plot = root.querySelector(".g5g-plot");
    this.wrap = root.querySelector(".g5g-plotwrap");
    this.notesEl = root.querySelector(".g5g-notes");
    this.inspEl = root.querySelector(".g5g-inspector");
    this.keyEl = root.querySelector(".g5g-key");
    this.menuEl = root.querySelector(".g5g-menu");
    this.sumEl = root.querySelector(".g5g-summary");
    this.liveEl = root.querySelector(".g5g-live");
    this.liveLayer = root.querySelector(".g5g-livelayer");
    this.tvEl = root.querySelector(".g5g-tableview");
    var sid = "g5g-s-" + uid();
    this.sumEl.id = sid;
    root.querySelector(".g5g-navinfo").id = sid + "n";
    this.wrap.setAttribute("aria-describedby", sid + " " + sid + "n");
    // Keyboard access: focusing the graph activates it (zoom/pan/undo shortcuts, point navigation)
    this.wrap.addEventListener("focus", function () { setActiveGraph(self); });
    this.wrap.addEventListener("blur", function () { try { window.Plotly.Fx.unhover(self.plot); } catch (_e) { /* not ready */ } });
    this.tvEl.addEventListener("toggle", function () { if (self.tvEl.open) self.renderTable(true); });
    this._readOpen = false;
    // Remember whether the "How to read this graph" box is open across re-renders
    this.notesEl.addEventListener("toggle", function (e) {
      if (e.target && e.target.classList && e.target.classList.contains("g5g-read")) self._readOpen = e.target.open;
    }, true);
    this.slot.innerHTML = "";
    this.slot.appendChild(root);
    this.slot.setAttribute("data-mounted", "1");
    root.addEventListener("click", function (e) {
      var b = e.target.closest("[data-a]");
      if (!b || !root.contains(b)) return;
      var a = b.getAttribute("data-a");
      if (a !== "more") self.toggleMenu(false);
      self.action(a, b);
    });
    this.inspEl.addEventListener("click", function (e) { self.inspectorClick(e); });
    this.inspEl.addEventListener("change", function (e) { self.inspectorChange(e); });
    this.inspEl.addEventListener("keydown", function (e) {
      if (e.key === "Enter" && e.target.matches("input[data-q]")) { e.preventDefault(); self.runQuery(e.target.getAttribute("data-q")); }
    });
    this.hist = { past: [], future: [] };
    this._last = null;
    this._commitTimer = null;
    this.helpEl = root.querySelector(".g5g-help");
    this.hintEl = root.querySelector(".g5g-wheelhint");
    // Mouse-wheel zoom only after the graph was clicked: block the wheel before Plotly sees it.
    this.wrap.addEventListener("wheel", function (e) {
      if (activeGraph === self) return;
      e.stopPropagation();
      self.hintEl.classList.add("is-on");
      clearTimeout(self._hintTimer);
      self._hintTimer = setTimeout(function () { self.hintEl.classList.remove("is-on"); }, 1400);
    }, { capture: true, passive: true });
    if (window.ResizeObserver) {
      this._ro = new ResizeObserver(debounce(function () { if (!self._destroyed) self.onResize(); }, 120));
      this._ro.observe(this.wrap);
    }
  };

  Graph.prototype.updateToolbar = function () {
    var r = this.root, st = this.state;
    var set = function (a, on) {
      var b = r.querySelector('[data-a="' + a + '"]');
      if (!b) return;
      b.classList.toggle("is-on", !!on);
      if (b.hasAttribute("aria-pressed")) b.setAttribute("aria-pressed", on ? "true" : "false");
    };
    var label = function (a, text) { var b = r.querySelector('[data-a="' + a + '"]'); if (b && b.firstChild) b.firstChild.nodeValue = text; };
    set("mode-zoom", st.dragmode === "zoom" && !st.queryClick);
    set("mode-pan", st.dragmode === "pan" && !st.queryClick);
    set("spikes", st.spikes);
    label("spikes", "Crosshair: " + (st.spikes ? "on" : "off"));
    set("inspect", st.inspector);
    set("read", st.queryClick);
    r.querySelector('[data-a="read"]').classList.toggle("hidden", this.kind !== "q3");
    r.classList.toggle("g5g-querying", !!st.queryClick);
    r.querySelector('[data-a="sync"]').classList.toggle("hidden", !this.syncGroup);
    set("sync", PREFS.sync);
    label("sync", "Sync zoom: " + (PREFS.sync ? "on" : "off"));
    r.querySelector('[data-a="static"]').classList.toggle("hidden", !this.staticPng);
    r.querySelector(".g5g-close-max").classList.toggle("hidden", !st.max);
    var noZoom = this.kind === "flow";
    r.querySelector('[data-a="spikes"]').disabled = noZoom;
  };

  Graph.prototype.plotSize = function () {
    var ap = this.style.appearance;
    if (this.state.max) {
      var tb = this.root.querySelector(".g5g-toolbar");
      return { width: null, height: Math.max(300, window.innerHeight - (tb ? tb.offsetHeight : 40) - 70) };
    }
    var w = ap.width > 0 ? ap.width : (this.wrap.clientWidth || 800);
    var h = ap.aspect > 0 ? Math.round(w / ap.aspect) : ap.height;
    return { width: ap.width > 0 ? ap.width : null, height: clamp(h, 200, 4000) };
  };

  Graph.prototype.render = function () {
    if (this._destroyed || !G.available()) return;
    var self = this;
    var F;
    try {
      F = buildFigure(this.ctx());
    } catch (err) {
      this.notesEl.innerHTML = '<div class="g5g-note g5g-note-err">Graph could not be rendered: ' + esc(err.message) + "</div>";
      this._readHtml = null;
      return;
    }
    this.fig = F;
    // Copy of the default axis ranges (Plotly mutates the layout object while zooming)
    this._defRanges = {};
    var defs = this._defRanges;
    Object.keys(F.layout).forEach(function (k) {
      if (/^[xy]axis\d*$/.test(k) && Array.isArray(F.layout[k].range)) defs[k] = F.layout[k].range.slice();
    });
    // Hard zoom-out / pan limits: Plotly itself stops wheel zoom, drag zoom and panning at
    // these bounds (minallowed/maxallowed), so the view is physically locked instead of
    // overshooting and snapping back. enforceLimits() remains as a fallback.
    Object.keys(defs).forEach(function (k) {
      var ax = F.layout[k];
      if (!ax || ax.type === "category" || !(defs[k][1] > defs[k][0])) return;
      var bd = axisBounds(defs[k], ax.type === "log", true);
      ax.minallowed = bd[0];
      ax.maxallowed = bd[1];
    });
    var size = this.plotSize();
    this.plot.style.height = size.height + "px";
    this.plot.style.width = size.width ? size.width + "px" : "100%";
    this.wrap.classList.toggle("g5g-fixedwidth", !!size.width);
    F.layout.height = size.height;
    if (size.width) F.layout.width = size.width;
    F.layout.autosize = !size.width;
    var notes = F.notes.slice();
    this.datasets.forEach(function (d) { if (d.interpolation_note && (self.kind === "q3" || self.kind === "q3d")) notes.push(d.name + ": " + d.interpolation_note); });
    var keyHtml = valueTypeKey(this.ctx());
    if (keyHtml !== this._keyHtml) { this.keyEl.innerHTML = keyHtml; this._keyHtml = keyHtml; }
    var summary = graphSummary(this.ctx());
    this.sumEl.textContent = summary;
    this.wrap.setAttribute("aria-label", graphTitle(this.ctx()) + " – " + KIND_INFO[this.kind].label);
    if (this.tvEl.open) this.renderTable(false);
    var readHtml = readGuide(this.kind, notes, this._readOpen);
    if (readHtml !== this._readHtml || !this.notesEl.querySelector(".g5g-read")) { this.notesEl.innerHTML = readHtml; this._readHtml = readHtml; }
    this._internal = true;
    this._textEdit = textEditFor(F);
    // Plotly shows a grey "Click to enter Plot subtitle" placeholder when the title is editable
    // and no subtitle is set; hide it (subtitles can still be added in Edit Graph → Title & Labels).
    this.root.classList.toggle("g5g-nosub", !(F.layout.title && F.layout.title.subtitle && F.layout.title.subtitle.text));
    var p = window.Plotly.react(this.plot, F.data, F.layout, plotConfig(false, this._textEdit));
    p.then(function () {
      self._internal = false;
      if (!self._bound) self.bindPlotEvents();
      if (!self._last && !self._applying) self._last = self.snapshot();
      self.rememberRanges();
    }, function (err) {
      self._internal = false;
      self.notesEl.innerHTML += '<div class="g5g-note g5g-note-err">Rendering error: ' + esc(err && err.message ? err.message : err) + "</div>";
      self._readHtml = null;
    });
    if (this.state.inspector) this.renderInspector();
    if (Drawer.inst === this && Drawer.needsRefresh) { Drawer.needsRefresh = false; Drawer.render(); }
    return p;
  };

  // Value-type key below the graph: which kinds of numbers the graph shows
  function valueTypeKey(ctx) {
    var st = ctx.style, kind = ctx.kind, list = [];
    var anyQ = st.quantiles.D10 || st.quantiles.D50 || st.quantiles.D90 || (st.quantiles.custom || []).length;
    if (kind === "q3") {
      list = ["measured"];
      if (anyQ) list.push("interpolated");
      list.push("assumed");
      if (st.axes.x.type !== "log") list.push("definition");
    } else if (kind === "q3d" || kind === "q3dmulti") {
      list = ["calculated"];
      if (anyQ) list.push("interpolated");
      list.push("assumed");
    } else if (kind === "dq3grouped") list = ["calculated"];
    else if (kind === "quantcmp") list = ["interpolated"];
    else if (kind === "q3diff") list = ["difference", "interpolated", "assumed"];
    else if (kind === "flow") list = ["calcflow"];
    if (!list.length) return "";
    return list.map(function (t) {
      var v = VALUE_TYPES[t], code = t === "calcflow" || t === "difference" ? "calculated" : t;
      return '<span class="g5g-key-item"><span class="g5g-type g5g-type-' + code + '">' + v[0] + "</span><span>" + v[1] + "</span></span>";
    }).join("") + '<span class="g5g-key-item">Click any point or bar to pin its exact values.</span>';
  }
  // "How to read this graph" box; the technical notes of the figure are shown inside it
  function readGuide(kind, notes, open) {
    var items = READ_HELP[kind] || [];
    if (!items.length && !notes.length) return "";
    var label = "How to read this graph" + (notes.length ? " · " + notes.length + " note" + (notes.length > 1 ? "s" : "") : "");
    return '<details class="g5g-read"' + (open ? " open" : "") + "><summary>&#9432; " + label + "</summary>" +
      (items.length ? "<ul>" + items.map(function (t) { return "<li>" + t + "</li>"; }).join("") + "</ul>" : "") +
      (notes.length ? '<div class="g5g-read-notes">' + notes.map(function (n) { return "<p>" + esc(n) + "</p>"; }).join("") + "</div>" : "") +
      "</details>";
  }

  function plainText(s) { return String(s == null ? "" : s).replace(/<[^>]+>/g, "").replace(/&amp;/g, "&").replace(/&lt;/g, "<").replace(/&gt;/g, ">"); }

  // Text alternative of the graph for screen readers (read when the graph gets focus)
  function graphSummary(ctx) {
    var kind = ctx.kind, st = ctx.style;
    var shown = ctx.datasets.filter(function (d) { return !st.series[d.key] || st.series[d.key].visible; });
    var n = shown.length;
    var parts = [graphTitle(ctx) + ". " + KIND_INFO[kind].label + ", " + n + (n === 1 ? " batch" : " batches") + "."];
    shown.forEach(function (d) {
      var name = plainText(seriesName(ctx, d));
      if (kind === "flow") {
        var f = ((ctx.extra && ctx.extra.flow) || []).filter(function (z) { return z.key === d.key; })[0];
        var specs = (ctx.extra && ctx.extra.flow_specs) || [];
        var vals = specs.filter(function (sp) { return f && f[sp.key]; }).map(function (sp) {
          return sp.title + " " + fmt(f[sp.key].value, 2) + (sp.unit ? " " + sp.unit : "") + " (" + f[sp.key].rating + "; good is at most " + sp.good_limit + (sp.unit ? " " + sp.unit : "") + ")";
        });
        parts.push(name + ": " + (vals.length ? vals.join(", ") : "no flowability data") + ".");
        return;
      }
      if (kind === "dq3grouped") {
        var top = d.classes.slice().sort(function (a, b) { return b.dq3_pct - a.dq3_pct; })[0];
        if (top) parts.push(name + ": largest mass share in class " + top.label + " (" + fmt(top.dq3_pct, 1) + " %).");
        return;
      }
      if (kind === "q3diff") {
        var rf = refInfo(ctx);
        if (!rf) return;
        if (d.key === rf.key) { parts.push(name + " is the reference batch."); return; }
        var rr = refResult(ctx, d.key);
        if (rr && rr.ok && rr.max_abs) parts.push(name + ": largest difference " + sgn(rr.max_abs.dq3, 1) + " percentage points at " + fmt(rr.max_abs.x, 0) + " µm.");
        return;
      }
      var q = d.quantiles.map(function (z) { return z.name + " = " + fmt(z.value, 1) + " µm"; }).join(", ");
      var s = d.summary || {};
      parts.push(name + ": " + q + (fin(s.span_um) ? ", span " + fmt(s.span_um, 1) + " µm" : "") + ".");
      if (kind === "q3") parts.push("Upper boundary x max assumed at " + fmt(d.x_max_um, 0) + " µm.");
    });
    parts.push("All values: use Show data as table below the graph.");
    return parts.join(" ");
  }

  // Readable column names for the table view (CSV export keeps the machine-readable names)
  var TABLE_HEAD = {
    series: "Series", record_type: "Record", value_type: "Value type", label: "Label", x_um: "x [µm]", Q3_pct: "Q₃ [%]",
    class_lower_um: "Class lower [µm]", class_upper_um: "Class upper [µm]", class_width_um: "Class width Δx [µm]",
    class_midpoint_um: "Class midpoint [µm]", retained_mass_g: "Retained mass [g]", dQ3_pct: "ΔQ₃ [%]", q3_pct_per_um: "q₃ [%/µm]",
    interpolation: "Interpolation", fallback_to_linear: "Fallback to linear", bracket_x_lower_um: "Lower grid x [µm]",
    bracket_Q3_lower_pct: "Lower grid Q₃ [%]", bracket_x_upper_um: "Upper grid x [µm]", bracket_Q3_upper_pct: "Upper grid Q₃ [%]",
    batch: "Batch", parameter: "Parameter", value: "Value", unit: "Unit", rating_ph_eur_2_9_36: "Rating (Ph. Eur. 2.9.36)",
    good_or_better_upper_limit: "'Good' upper limit", reference: "Reference", dQ3_pp: "ΔQ₃ [pp]", Q3_batch_pct: "Q₃ batch [%]",
    Q3_reference_pct: "Q₃ reference [%]", basis: "Basis", assumed_xmax: "Assumed x_max segment"
  };
  function tableHtml(ctx) {
    var rows = dataRows(ctx), head = rows[0], body = rows.slice(1), dec = ctx.style.inspector.decimals;
    var cols = head.map(function (_h, j) { return j; }).filter(function (j) { return body.some(function (r) { return r[j] !== "" && r[j] != null; }); });
    var cell = function (v, j) {
      if (typeof v === "number") return '<td class="g5g-num">' + esc(fmt(v, head[j] === "q3_pct_per_um" ? dec + 3 : dec)) + "</td>";
      return "<td>" + esc(v == null ? "" : v) + "</td>";
    };
    return '<div class="g5g-tablewrap"><table class="g5g-table"><caption>Plotted data – ' + esc(graphTitle(ctx)) + " (rounded to " + dec + " decimals; CSV export keeps full precision)</caption>" +
      "<thead><tr>" + cols.map(function (j) { return '<th scope="col">' + esc(TABLE_HEAD[head[j]] || head[j]) + "</th>"; }).join("") + "</tr></thead><tbody>" +
      body.map(function (r) { return "<tr>" + cols.map(function (j) { return cell(r[j], j); }).join("") + "</tr>"; }).join("") + "</tbody></table></div>";
  }
  Graph.prototype.renderTable = function (force) {
    var html = tableHtml(this.ctx());
    if (!force && html === this._tableHtml) return;
    this._tableHtml = html;
    this.tvEl.querySelector(".g5g-tv-body").innerHTML = html;
  };

  // Screen-reader announcement (re-set so the same text is announced again)
  Graph.prototype.announce = function (text) {
    var el = this.liveEl;
    el.textContent = "";
    setTimeout(function () { el.textContent = text; }, 30);
  };

  /* ----- keyboard point navigation (Inspect Data open) ---------------------- */
  var NAV_ROLES = ["measured", "upper", "pan", "bar", "quant", "flow", "diff"];
  Graph.prototype.navTargets = function () {
    var out = [];
    (this.plot.data || []).forEach(function (tr, t) {
      var m = tr.meta || {};
      if (NAV_ROLES.indexOf(m.role) < 0 || tr.visible === false || tr.visible === "legendonly") return;
      var n = m.role === "pan" ? 1 : (Array.isArray(tr.x) ? tr.x.length : 0);
      if (n) out.push({ t: t, n: n });
    });
    return out;
  };
  Graph.prototype.navStep = function (key) {
    var T = this.navTargets();
    if (!T.length) { this.announce("No data points to step through."); return; }
    var nav = this.nav, ti = -1;
    if (nav) for (var i = 0; i < T.length; i++) if (T[i].t === nav.t) ti = i;
    if (ti < 0) { ti = 0; nav = { t: T[0].t, p: 0 }; }
    else if (key === "ArrowRight") nav.p = Math.min(nav.p + 1, T[ti].n - 1);
    else if (key === "ArrowLeft") nav.p = Math.max(nav.p - 1, 0);
    else {
      ti = (ti + (key === "ArrowDown" ? 1 : -1) + T.length) % T.length;
      nav = { t: T[ti].t, p: Math.min(nav.p, T[ti].n - 1) };
    }
    nav.n = T[ti].n;
    this.nav = nav;
    this.showNav();
  };
  Graph.prototype.navPoint = function () {
    var nav = this.nav, tr = nav && this.plot.data[nav.t];
    if (!tr) return null;
    var p = nav.p, pick = function (v) { return Array.isArray(v) ? v[p] : v; };
    return { data: tr, curveNumber: nav.t, pointNumber: p, pointIndex: p, x: tr.x[p], y: tr.y[p], customdata: pick(tr.customdata),
      base: pick(tr.base), text: pick(tr.text), xaxis: { _id: tr.xaxis || "x" }, yaxis: { _id: tr.yaxis || "y" } };
  };
  Graph.prototype.showNav = function () {
    var pt = this.navPoint();
    var rec = pt ? this.recordFromPoint(pt) : null;
    this.navRec = rec;
    if (!rec) { this.announce("This point has no details."); return; }
    var tr = pt.data;
    try { window.Plotly.Fx.hover(this.plot, [{ curveNumber: pt.curveNumber, pointNumber: pt.pointNumber }], (tr.xaxis || "x") + (tr.yaxis || "y")); } catch (_e) { /* hover not available */ }
    var dec = this.style.inspector.decimals;
    var vals = rec.fields.map(function (f) { return f[0] + " " + (fin(f[1]) ? fmt(f[1], f[2] === "%/µm" ? dec + 3 : dec) : f[1]) + (f[2] ? " " + f[2] : ""); }).join(", ");
    this.announce(plainText(rec.series) + ". " + rec.type + ". " + vals + ". Point " + (this.nav.p + 1) + " of " + this.nav.n + ". Enter pins it.");
  };
  Graph.prototype.navPin = function () {
    var self = this;
    if (!this.navRec) return;
    var rec = JSON.parse(JSON.stringify(this.navRec));
    var before = this.state.pins.length;
    this.addPin(rec);
    if (this.state.pins.length > before) this.announce("Pinned as number " + rec.n + ".");
    setTimeout(function () { if (self.nav) self.showNav(); }, 250);
  };

  Graph.prototype.toggleMenu = function (force) {
    if (!this.menuEl) return;
    var show = force !== undefined ? !!force : this.menuEl.classList.contains("hidden");
    this.menuEl.classList.toggle("hidden", !show);
    var b = this.root.querySelector('[data-a="more"]');
    if (b) { b.setAttribute("aria-expanded", show ? "true" : "false"); b.classList.toggle("is-on", show); }
    if (show) { var first = this.menuEl.querySelector("button:not(.hidden)"); if (first) first.focus(); }
  };

  // "Read values" mode on the Q3 graph: a click in the plot area reads Q3 at that size
  Graph.prototype.toggleQueryClick = function (force) {
    if (this.kind !== "q3") return;
    var on = force !== undefined ? !!force : !this.state.queryClick;
    this.state.queryClick = on;
    if (!on) this.hideLiveRead();
    if (on) {
      this.state.inspector = true;
      this.inspEl.classList.remove("hidden");
      toast("Read values: move the mouse over the graph to see Q₃ at that particle size; click to keep the value below the graph. Esc ends the mode.");
    } else if (this.state.queries.length) {
      toast("Read values off. Results stay below the graph – remove them there (×, Clear all) or with Undo.");
    }
    this.updateToolbar();
    this.render();
  };

  /* ----- live read-out while hovering ("Read values" mode) ------------------
   * The value is computed by the Python backend (/api/graph_query, same interpolation as
   * D10/D50/D90 and the click read-outs). Requests are serialized: while one is running only
   * the latest cursor position is remembered, so fast mouse moves never queue up requests. */
  Graph.prototype.hideLiveRead = function () {
    this._liveWant = null;
    if (this.liveLayer) { this.liveLayer.classList.add("hidden"); this.liveLayer.innerHTML = ""; }
  };
  Graph.prototype.onPlotMove = function (ev) {
    if (!this.state.queryClick || this.kind !== "q3") return;
    var fl = this.plot._fullLayout;
    if (!fl || !fl.xaxis || !fl.yaxis) return;
    var rect = this.plot.getBoundingClientRect();
    var px = ev.clientX - rect.left - fl.xaxis._offset, py = ev.clientY - rect.top - fl.yaxis._offset;
    if (px < 0 || px > fl.xaxis._length || py < 0 || py > fl.yaxis._length) { this._liveLast = null; this.hideLiveRead(); return; }
    var x = fl.xaxis.p2d(px);
    if (!fin(x) || (fl.xaxis.type === "log" && !(x > 0))) { this._liveLast = null; this.hideLiveRead(); return; }
    // Near a measured sieve aperture (≤ 6 px) the read-out snaps exactly onto it
    var st = this.style, best = 7;
    this.datasets.forEach(function (d) {
      if (st.series[d.key] && !st.series[d.key].visible) return;
      d.points.forEach(function (p) {
        if (p.kind !== "measured" || (fl.xaxis.type === "log" && !(p.x > 0))) return;
        var dist = Math.abs(fl.xaxis.d2p(p.x) - px);
        if (dist < best) { best = dist; x = p.x; }
      });
    });
    this._liveWant = { x: x, cx: ev.clientX - rect.left, cy: ev.clientY - rect.top };
    this._liveLast = this._liveWant;
    this.requestLiveRead();
  };
  Graph.prototype.requestLiveRead = async function () {
    if (this._liveBusy) return;
    var want = this._liveWant;
    if (!want) return;
    var items = this.queryItems();
    if (!items.length) { this.hideLiveRead(); return; }
    this._liveBusy = true;
    try {
      var data = await postJson("/api/graph_query", { query: { type: "size", value: want.x }, items: items });
      if (this._liveWant && this.state.queryClick && !this._destroyed) this.drawLiveRead(want, data.results);
    } catch (_e) { /* a failed hover read-out is simply not shown */ }
    this._liveBusy = false;
    if (this._liveWant && this._liveWant !== want) this.requestLiveRead();
  };
  Graph.prototype.drawLiveRead = function (want, results) {
    var fl = this.plot._fullLayout, st = this.style, dec = st.inspector.decimals, self = this;
    if (!fl || !fl.xaxis || !fl.yaxis) return;
    var ox = this.plot.offsetLeft, oy = this.plot.offsetTop;
    var left = ox + fl.xaxis._offset, top = oy + fl.yaxis._offset, w = fl.xaxis._length, h = fl.yaxis._length;
    var xPix = left + fl.xaxis.d2p(want.x);
    var html = '<div class="g5g-live-vline" style="left:' + xPix + "px;top:" + top + "px;height:" + h + 'px"></div>';
    var rows = [], modes = {}, allExact = results.length > 0;
    results.forEach(function (r) {
      var d = self.datasets.filter(function (z) { return z.key === r.key; })[0];
      var s = st.series[r.key] || {};
      var color = esc(s.color || "#c0392b");
      var name = esc(plainText(d ? seriesName(self.ctx(), d) : r.key));
      var sw = '<span class="g5g-live-sw" style="background:' + color + '"></span>';
      if (!r.ok) { allExact = false; rows.push(sw + name + ": <i>outside the data range</i>"); return; }
      if (!r.exact_knot) allExact = false;
      modes[r.mode === "log" ? "logarithmic" : "linear"] = true;
      var yPix = top + fl.yaxis.d2p(r.result);
      if (yPix >= top - 1 && yPix <= top + h + 1) {
        html += '<div class="g5g-live-hline" style="left:' + left + "px;width:" + Math.max(0, xPix - left) + "px;top:" + yPix + 'px"></div>' +
          '<div class="g5g-live-dot" style="left:' + xPix + "px;top:" + yPix + "px;background:" + color + '"></div>';
      }
      var note = r.exact_knot ? " <i>(measured)</i>" : (r.segment === "assumed_upper" ? " <i>(towards assumed x<sub>max</sub>)</i>" : (r.segment === "pan" ? " <i>(pan interval)</i>" : ""));
      rows.push(sw + name + ": Q₃ = <b>" + esc(fmt(r.result, dec)) + " %</b>" + note);
    });
    var modeTxt = Object.keys(modes).join(" / ") || "linear";
    html += '<div class="g5g-live-tip"><b>x = ' + esc(fmt(want.x, dec)) + " µm</b><br>" + rows.join("<br>") +
      "<br><i>" + (allExact ? "Measured sieve aperture" : "Interpolated (" + modeTxt + ")") + " · click to keep</i></div>";
    var layer = this.liveLayer;
    layer.innerHTML = html;
    layer.classList.remove("hidden");
    // Tooltip next to the cursor, flipped to the other side near the right / bottom edge
    var tip = layer.querySelector(".g5g-live-tip");
    var tx = ox + want.cx + 16, ty = oy + want.cy + 16;
    if (tx + tip.offsetWidth > this.wrap.clientWidth - 4) tx = ox + want.cx - 16 - tip.offsetWidth;
    if (ty + tip.offsetHeight > this.wrap.clientHeight - 4) ty = oy + want.cy - 16 - tip.offsetHeight;
    tip.style.left = Math.max(2, tx) + "px";
    tip.style.top = Math.max(2, ty) + "px";
  };

  Graph.prototype.scheduleRender = function () {
    var self = this;
    if (this._pending) return;
    this._pending = true;
    window.requestAnimationFrame(function () { self._pending = false; self.render(); });
  };

  /* ----- undo / redo history (appearance settings + zoom/pan view) ------- */
  // A history step holds the appearance, the zoom/pan view and the read-outs / pinned points
  Graph.prototype.snapshot = function () {
    return { style: JSON.stringify(this.style), view: JSON.stringify(currentView(this) || {}),
      marks: JSON.stringify({ q: this.state.queries, p: this.state.pins }) };
  };
  Graph.prototype.commit = function () {
    clearTimeout(this._commitTimer); this._commitTimer = null;
    if (this._applying || this._destroyed || !this.fig) return;
    var s = this.snapshot();
    if (this._last && this._last.style === s.style && this._last.view === s.view && this._last.marks === s.marks) return;
    if (this._last) { this.hist.past.push(this._last); if (this.hist.past.length > HISTORY_MAX) this.hist.past.shift(); }
    this.hist.future = [];
    this._last = s;
    this.updateUndoButtons();
  };
  Graph.prototype.commitSoon = function () {
    var self = this;
    clearTimeout(this._commitTimer);
    this._commitTimer = setTimeout(function () { self.commit(); }, 450);   // coalesces slider drags
  };
  Graph.prototype.flushCommit = function () { if (this._commitTimer) this.commit(); };
  Graph.prototype.updateUndoButtons = function () {
    var u = this.root.querySelector('[data-a="undo"]'), r = this.root.querySelector('[data-a="redo"]');
    if (u) u.disabled = !this.hist.past.length;
    if (r) r.disabled = !this.hist.future.length;
  };
  Graph.prototype.applySnapshot = function (snap) {
    var self = this;
    this._applying = true;
    this._last = snap;
    this.style = sanitizeStyle(this.ctx(), JSON.parse(snap.style));
    storeStyle(this.id, this.style);
    if (snap.marks) {
      var mk = JSON.parse(snap.marks);
      this.state.queries = Array.isArray(mk.q) ? mk.q : [];
      this.state.pins = Array.isArray(mk.p) ? mk.p : [];
    }
    var view = JSON.parse(snap.view || "{}");
    Promise.resolve(this.render()).then(function () {
      var upd = {};
      Object.keys(view).forEach(function (k) { upd[k + ".range"] = view[k]; upd[k + ".autorange"] = false; });
      if (!Object.keys(upd).length) return null;
      self._internal = true;
      return window.Plotly.relayout(self.plot, upd);
    }).then(function () {
      self._internal = false; self._applying = false;
      self.refreshTicks();
      if (Drawer.inst === self) Drawer.render();
      self.updateUndoButtons();
      self.ensureCustomQuantiles();
    }, function () { self._internal = false; self._applying = false; });
  };
  Graph.prototype.undo = function () {
    this.flushCommit();
    if (!this.hist.past.length) { toast("Nothing to undo."); return; }
    this.hist.future.push(this._last || this.snapshot());
    this.applySnapshot(this.hist.past.pop());
  };
  Graph.prototype.redo = function () {
    this.flushCommit();
    if (!this.hist.future.length) { toast("Nothing to redo."); return; }
    this.hist.past.push(this._last || this.snapshot());
    this.applySnapshot(this.hist.future.pop());
  };

  /* ----- keyboard zoom / pan within the limits ----------------------------- */
  Graph.prototype.limitedAxes = function () {
    var fl = this.plot._fullLayout, D = this._defRanges, out = [];
    if (!fl || !D) return out;
    Object.keys(D).forEach(function (k) {
      if (!fl[k] || fl[k].type === "category") return;
      out.push({ key: k, def: D[k], cur: fl[k].range.slice(), log: fl[k].type === "log", floor: true });
    });
    return out;
  };
  Graph.prototype.zoomBy = function (factor) {
    var upd = {};
    this.limitedAxes().forEach(function (a) {
      var c = (a.cur[0] + a.cur[1]) / 2, h = (a.cur[1] - a.cur[0]) / 2 * factor;
      upd[a.key + ".range"] = clampRange([c - h, c + h], a.def, a.log, a.floor);
    });
    if (Object.keys(upd).length) window.Plotly.relayout(this.plot, upd);
  };
  Graph.prototype.panBy = function (letter, frac) {
    var upd = {};
    this.limitedAxes().forEach(function (a) {
      if (a.key.charAt(0) !== letter) return;
      var d = (a.cur[1] - a.cur[0]) * frac;
      upd[a.key + ".range"] = clampRange([a.cur[0] + d, a.cur[1] + d], a.def, a.log, a.floor);
    });
    if (Object.keys(upd).length) window.Plotly.relayout(this.plot, upd);
  };
  Graph.prototype.enforceLimits = function () {
    var upd = null;
    this.limitedAxes().forEach(function (a) {
      var c = clampRange(a.cur, a.def, a.log, a.floor);
      if (Math.abs(c[0] - a.cur[0]) > 1e-9 || Math.abs(c[1] - a.cur[1]) > 1e-9) { upd = upd || {}; upd[a.key + ".range"] = c; }
    });
    return upd;
  };
  Graph.prototype.resetAll = function () {
    this.resetUndoable(null, "Graph reset to defaults.");
  };
  Graph.prototype.toggleHelp = function (force) {
    var show = force !== undefined ? force : this.helpEl.classList.contains("hidden");
    this.helpEl.classList.toggle("hidden", !show);
    this.root.querySelector('[data-a="help"]').classList.toggle("is-on", show);
    if (show) this.helpEl.innerHTML = '<strong>Keyboard shortcuts</strong> (click the graph first; it is then outlined):' +
      '<table class="g5g-keys"><tr><td><kbd>+</kbd></td><td>Zoom in</td><td><kbd>&minus;</kbd></td><td>Zoom out (limited to a sensible range)</td></tr>' +
      '<tr><td><kbd>&larr;</kbd> <kbd>&rarr;</kbd> <kbd>&uarr;</kbd> <kbd>&darr;</kbd></td><td>Pan</td><td><kbd>0</kbd> / <kbd>R</kbd> / <kbd>Home</kbd></td><td>Reset zoom</td></tr>' +
      '<tr><td><kbd>Ctrl</kbd>+<kbd>Z</kbd></td><td>Undo (zoom, pan, style changes)</td><td><kbd>Ctrl</kbd>+<kbd>Y</kbd> / <kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>Z</kbd></td><td>Redo</td></tr>' +
      '<tr><td><kbd>Shift</kbd>+<kbd>R</kbd></td><td>Reset everything to default (undoable)</td><td><kbd>F</kbd></td><td>Full screen on/off</td></tr>' +
      '<tr><td><kbd>E</kbd></td><td>Edit Graph panel</td><td><kbd>Esc</kbd></td><td>Leave full screen / close panel / deactivate graph</td></tr>' +
      '<tr><td>Mouse wheel</td><td>Zoom (only while the graph is active)</td><td>Drag</td><td>Zoom into a rectangle (or pan in Pan mode)</td></tr>' +
      '<tr><td><kbd>Tab</kbd></td><td>Move the keyboard focus onto the graph (activates it)</td><td>With Inspect Data open: <kbd>&larr;</kbd> <kbd>&rarr;</kbd> / <kbd>&uarr;</kbd> <kbd>&darr;</kbd></td><td>Step through points / switch series; <kbd>Enter</kbd> pins the point</td></tr></table>' +
      '<strong>Tips</strong><ul class="g5d-list" style="margin-left:18px">' +
      "<li>Click the title, an axis title or a legend name directly in the graph to rename it (where the text is shown).</li>" +
      "<li>Click a legend symbol to hide/show a series; double-click to show only that series.</li>" +
      "<li>Click any point or bar to pin its exact values below the graph.</li>" +
      (this.kind === "q3" ? "<li><b>Read values</b>: click into the graph to read Q₃ at that particle size (Esc ends the mode).</li>" : "") +
      "</ul>" +
      '<span class="g5g-hint">On a Mac use &#8984; instead of Ctrl.</span>';
  };

  Graph.prototype.styleChanged = function (opts) {
    this.commitSoon();
    storeStyle(this.id, this.style);
    if (opts && opts.drawer) Drawer.needsRefresh = true;
    this.scheduleRender();
  };

  Graph.prototype.onResize = function () {
    if (!this.plot || !this.plot.isConnected) return;
    var ap = this.style.appearance;
    if (ap.aspect > 0 || this.state.max) { this.scheduleRender(); return; }
    try { window.Plotly.Plots.resize(this.plot); } catch (_e) { /* plot not ready */ }
  };

  Graph.prototype.bindPlotEvents = function () {
    var self = this, gd = this.plot;
    this._bound = true;
    gd.on("plotly_click", function (ev) { self.onPointClick(ev); });
    gd.on("plotly_legendclick", function (ev) { return self.onLegendClick(ev, false); });
    gd.on("plotly_legenddoubleclick", function (ev) { return self.onLegendClick(ev, true); });
    gd.on("plotly_relayout", function (ev) { self.onRelayout(ev); });
    gd.on("plotly_restyle", function (ev) { self.onRestyle(ev); });
    gd.addEventListener("click", function (ev) { self.onCanvasClick(ev); });
    gd.addEventListener("mousemove", function (ev) { self.onPlotMove(ev); });
    gd.addEventListener("mouseleave", function (ev) {
      // Plotly re-renders can fire a spurious mouseleave while the pointer is still over the plot
      var r = gd.getBoundingClientRect();
      if (ev.clientX > r.left && ev.clientX < r.right && ev.clientY > r.top && ev.clientY < r.bottom) return;
      self._liveLast = null; self.hideLiveRead();
    });
  };

  // Legend entry renamed by clicking its text in the graph
  Graph.prototype.onRestyle = function (ev) {
    if (this._internal || !Array.isArray(ev) || !ev[0] || !("name" in ev[0])) return;
    var names = [].concat(ev[0].name), idx = [].concat(ev[1] || []), st = this.style, self = this;
    idx.forEach(function (ti, j) {
      var tr = self.plot.data[ti], meta = (tr && tr.meta) || {};
      if (!meta.key || !st.series[meta.key] || ["measured", "bar", "flow", "quant", "diff"].indexOf(meta.role) < 0) return;
      var nm = String(names[j % names.length] == null ? "" : names[j % names.length]).trim();
      st.series[meta.key].name = nm ? nm : null;
    });
    this.styleChanged({ drawer: true });
  };

  Graph.prototype.seriesKeys = function () { return this.datasets.map(function (d) { return d.key; }); };

  Graph.prototype.onLegendClick = function (ev, dbl) {
    var tr = ev && ev.data ? ev.data[ev.curveNumber] : null;
    var meta = (tr && tr.meta) || {};
    var st = this.style;
    if (!meta.key || !st.series[meta.key]) return false;
    if (dbl) {
      var keys = this.seriesKeys();
      var others = keys.filter(function (k) { return k !== meta.key; });
      var isolated = st.series[meta.key].visible && others.every(function (k) { return !st.series[k].visible; });
      keys.forEach(function (k) { st.series[k].visible = isolated ? true : k === meta.key; });
    } else if (meta.role === "upper" && !isMulti(this.ctx())) {
      st.series[meta.key].showExt = st.series[meta.key].showExt === false;
    } else {
      st.series[meta.key].visible = !st.series[meta.key].visible;
    }
    this.styleChanged({ drawer: true });
    return false;
  };

  function xFromAnnotation(ctx, v) { return ctx.style.axes.x.type === "log" && KIND_INFO[ctx.kind].x === "size" ? Math.pow(10, v) : v; }

  Graph.prototype.onRelayout = function (ev) {
    if (this._internal || !ev) return;
    var self = this, st = this.style, changed = false;
    var F = this.fig;
    // Title / axis titles edited by clicking them in the graph
    var textKeys = { "title.text": "title", "title.subtitle.text": "subtitle", "xaxis.title.text": "xLabel", "yaxis.title.text": "yLabel" };
    var textEdited = false;
    Object.keys(textKeys).forEach(function (k) {
      if (k in ev) { st.text[textKeys[k]] = String(ev[k] == null ? "" : ev[k]); textEdited = true; }
    });
    if (textEdited) { this.styleChanged({ drawer: true }); return; }
    Object.keys(ev).forEach(function (k) {
      var m = /^annotations\[(\d+)\]\.(x|y|ax|ay)$/.exec(k);
      if (m && F) {
        var info = F.annIndex[+m[1]];
        if (!info) return;
        if (info.type === "user") {
          var a = st.annotations.filter(function (z) { return z.id === info.id; })[0];
          if (!a) return;
          if (m[2] === "x") a.x = xFromAnnotation(self.ctx(), ev[k]);
          else a[m[2]] = ev[k];
          changed = true;
        } else if (info.type === "q") {
          var cur = self.plot.layout.annotations[+m[1]];
          if (cur) { st.quantiles.labelOffsets[info.name] = { x: xFromAnnotation(self.ctx(), cur.x), y: cur.y }; changed = true; }
        }
        return;
      }
      var s = /^shapes\[(\d+)\]\.(x0|x1|y0|y1|xanchor|yanchor)$/.exec(k);
      if (s && F) {
        var sinfo = F.shapeIndex[+s[1]];
        if (!sinfo || sinfo.type !== "user") return;
        var an = st.annotations.filter(function (z) { return z.id === sinfo.id; })[0];
        var sh = self.plot.layout.shapes[+s[1]];
        if (!an || !sh) return;
        if (an.type === "point") { an.x = +sh.xanchor; an.y = +sh.yanchor; }
        else if (an.type === "vline") { an.x = +sh.x0; }
        else if (an.type === "hline") { an.y = +sh.y0; }
        else if (an.type === "xrange") { an.x = +sh.x0; an.x2 = +sh.x1; }
        else if (an.type === "region") { an.x = +sh.x0; an.x2 = +sh.x1; an.y = +sh.y0; an.y2 = +sh.y1; }
        changed = true;
      }
    });
    if (changed) { storeStyle(this.id, st); Drawer.needsRefresh = Drawer.inst === this; if (Drawer.inst === this) { Drawer.needsRefresh = false; Drawer.render(); } }
    var rangeEvent = Object.keys(ev).some(function (k) { return /^[xy]axis\d*\.(range|autorange)/.test(k); });
    if (rangeEvent) this.hideLiveRead();
    if (!rangeEvent || this._applying) return;
    var xEvent = ("xaxis.range[0]" in ev) || ("xaxis.range" in ev) || ("xaxis.autorange" in ev);
    var after = function () {
      self.commitSoon();   // a burst of wheel/keyboard zoom steps becomes one undo step
      // Zoom synchronisation of the particle-size axis between related graphs
      if (xEvent && !syncing && PREFS.sync && self.syncGroup && F && F.sizeAxes && F.sizeAxes.length) self.broadcastZoom();
    };
    var lim = this.enforceLimits();
    var fix = this.panSpanFix();
    if (fix) { lim = lim || {}; Object.keys(fix).forEach(function (k) { lim[k] = fix[k]; }); }
    var tk = this.tickUpdate(lim);
    if (tk) { lim = lim || {}; Object.keys(tk).forEach(function (k) { lim[k] = tk[k]; }); }
    var done = function () { self.rememberRanges(); after(); };
    if (lim) {
      this._internal = true;
      window.Plotly.relayout(this.plot, lim).then(function () { self._internal = false; done(); }, function () { self._internal = false; });
    } else done();
  };

  // Ranges after the last completed zoom/pan step (used to keep the zoom level when panning
  // against a limit: Plotly stops the edge at minallowed/maxallowed but would otherwise keep
  // moving the opposite edge and squeeze the view).
  // Tick values/labels for the visible range of the log particle-size axes (`pending` holds
  // range corrections that are about to be applied in the same relayout call).
  function sameNums(a, b) {
    if (!Array.isArray(a) || !Array.isArray(b) || a.length !== b.length) return false;
    for (var i = 0; i < a.length; i++) if (Math.abs(+a[i] - +b[i]) > 1e-9 * Math.max(1, Math.abs(+b[i]))) return false;
    return true;
  }
  Graph.prototype.tickUpdate = function (pending) {
    var fl = this.plot._fullLayout, F = this.fig, upd = null;
    if (!fl || !F || !F.logTickAxes || !F.logTickAxes.length) return null;
    F.logTickAxes.forEach(function (k) {
      if (!fl[k]) return;
      var r = (pending && pending[k + ".range"]) || fl[k].range;
      var t = logSizeTicks(r);
      if (!t || !t.vals.length) return;
      // Only relayout when the ticks really change: Plotly.js v4 reports a tick-only relayout
      // as a new relayout event, so an unconditional update would loop forever.
      var curV = fl[k].tickvals, curM = fl[k].minor && fl[k].minor.tickvals;
      if (fl[k].tickmode === "array" && sameNums(curV, t.vals) && sameNums(curM, t.minor)) return;
      upd = upd || {};
      upd[k + ".tickmode"] = "array"; upd[k + ".tickvals"] = t.vals; upd[k + ".ticktext"] = t.text;
      upd[k + ".minor.tickmode"] = "array"; upd[k + ".minor.tickvals"] = t.minor;
    });
    return upd;
  };
  Graph.prototype.refreshTicks = function () {
    var self = this, upd = this.tickUpdate(null);
    if (!upd) return Promise.resolve();
    this._internal = true;
    return window.Plotly.relayout(this.plot, upd).then(function () { self._internal = false; }, function () { self._internal = false; });
  };
  Graph.prototype.rememberRanges = function () {
    var prev = this._prevRanges = {};
    this.limitedAxes().forEach(function (a) { prev[a.key] = a.cur; });
  };
  Graph.prototype.panSpanFix = function () {
    if (this.state.dragmode !== "pan" || this.state.queryClick || !this._prevRanges) return null;
    var prev = this._prevRanges, upd = null;
    this.limitedAxes().forEach(function (a) {
      var p = prev[a.key];
      if (!p || !(a.def[1] > a.def[0])) return;
      var ps = p[1] - p[0], cs = a.cur[1] - a.cur[0];
      if (!(cs < ps * (1 - 1e-6))) return;            // span unchanged: an ordinary pan
      var bd = axisBounds(a.def, a.log, a.floor), eps = (bd[1] - bd[0]) * 1e-6;
      if (a.cur[0] <= bd[0] + eps) { upd = upd || {}; upd[a.key + ".range"] = [bd[0], Math.min(bd[0] + ps, bd[1])]; }
      else if (a.cur[1] >= bd[1] - eps) { upd = upd || {}; upd[a.key + ".range"] = [Math.max(bd[1] - ps, bd[0]), bd[1]]; }
    });
    return upd;
  };

  Graph.prototype.currentSizeRange = function () {
    var fl = this.plot._fullLayout;
    if (!fl || !fl.xaxis) return null;
    var r = fl.xaxis.range.slice();
    return fl.xaxis.type === "log" ? [Math.pow(10, r[0]), Math.pow(10, r[1])] : r;
  };

  Graph.prototype.broadcastZoom = function () {
    var self = this, r = this.currentSizeRange();
    if (!r) return;
    syncing = true;
    var jobs = [];
    registry.forEach(function (g) {
      if (g === self || g.syncGroup !== self.syncGroup || !g.fig || !g.fig.sizeAxes.length || !g.plot.isConnected) return;
      var fl = g.plot._fullLayout;
      if (!fl || !fl.xaxis) return;
      var lo = r[0], hi = r[1];
      if (fl.xaxis.type === "log") { if (!(lo > 0)) lo = Math.max(hi / 1e4, 1e-3); jobs.push(window.Plotly.relayout(g.plot, { "xaxis.range": [log10(lo), log10(hi)] })); }
      else jobs.push(window.Plotly.relayout(g.plot, { "xaxis.range": [lo, hi] }));
    });
    Promise.all(jobs).then(function () { syncing = false; }, function () { syncing = false; });
  };

  Graph.prototype.resetZoom = function () {
    var self = this;
    if (!this.fig) return;
    this.state.uirev += 1;
    Promise.resolve(this.render()).then(function () {
      self.commit();
      if (PREFS.sync && self.syncGroup) self.broadcastZoom();
    });
  };

  Graph.prototype.autoscale = function () {
    var upd = {}, L = this.fig ? this.fig.layout : {};
    Object.keys(L).forEach(function (k) { if (/^[xy]axis\d*$/.test(k)) upd[k + ".autorange"] = L[k].autorange === "reversed" ? "reversed" : true; });
    window.Plotly.relayout(this.plot, upd);
  };

  /* ----- point inspection ------------------------------------------------ */
  Graph.prototype.recordFromPoint = function (pt) {
    var meta = (pt.data && pt.data.meta) || {};
    var d = this.datasets.filter(function (z) { return z.key === meta.key; })[0];
    var ctx = this.ctx();
    var i = pt.pointNumber != null ? pt.pointNumber : pt.pointIndex;
    var rec = { series: d ? seriesName(ctx, d) : (pt.text || ""), key: meta.key || "", xaxis: pt.xaxis ? pt.xaxis._id : "x", yaxis: pt.yaxis ? pt.yaxis._id : "y", px: pt.x, py: pt.y };
    if (meta.role === "measured" && d) {
      var p = d.points[meta.idx[i]];
      rec.type = "Measured (experimental sieve aperture)"; rec.code = "measured";
      rec.fields = [["Point", p.label, ""], ["Particle size x", p.x, "µm"], ["Cumulative undersize Q₃", p.q3, "%"]];
    } else if (meta.role === "upper" && d) {
      var u = d.points.filter(function (z) { return z.kind === "upper"; })[0];
      rec.type = "Assumed boundary x_max (not measured)"; rec.code = "assumed";
      rec.fields = [["Assumed upper boundary x_max", u.x, "µm"], ["Q₃ (closure)", u.q3, "%"]];
    } else if (meta.role === "pan" && d) {
      rec.type = "Definition (collecting pan)"; rec.code = "definition";
      rec.fields = [["Pan boundary x", 0, "µm"], ["Q₃", 0, "%"]];
    } else if (meta.role === "bar" && d) {
      var c = d.classes[i];
      rec.type = "Calculated class value (from measured masses)"; rec.code = "calculated";
      rec.fields = [["Size class", c.label, ""], ["Lower boundary", c.lower, "µm"], ["Upper boundary" + (c.upper_is_xmax ? " (assumed x_max)" : ""), c.upper, "µm"],
        ["Class width Δx", c.width, "µm"], ["Class midpoint", c.midpoint, "µm"], ["Retained mass", c.retained_g, "g"],
        ["Mass fraction ΔQ₃", c.dq3_pct, "%"], ["Density q₃", c.q3_density, "%/µm"]];
    } else if (meta.role === "quant" && d) {
      var q = (this.fig.qlists[pt.curveNumber] || [])[i];
      if (!q) return null;
      rec.type = "Interpolated quantile (" + (q.mode === "log" ? "logarithmic" : "linear") + (q.fallback ? ", fallback to linear" : "") + ")"; rec.code = "interpolated";
      var b = q.bracket || {};
      rec.fields = [["Quantile", q.name, ""], [q.name, q.value, "µm"], ["at Q₃", q.q, "%"], ["Method", methodText(q.mode, q.fallback), ""],
        ["Lower grid point x", b.x_l, "µm"], ["Lower grid point Q₃", b.q_l, "%"], ["Upper grid point x", b.x_u, "µm"], ["Upper grid point Q₃", b.q_u, "%"]];
      if (fin(q.delta)) {
        rec.fields.push(["Reference batch", plainText(q.refName), ""], [q.name + " of the reference", q.refValue, "µm"], ["Δ" + q.name + " (batch − reference)", q.delta, "µm"]);
        if (fin(q.deltaRel)) rec.fields.push(["Δ" + q.name + " relative to the reference", q.deltaRel, "%"]);
      }
      rec.px = q.value;
    } else if (meta.role === "diff" && d) {
      var dr = refResult(ctx, d.key), dp = dr && dr.diff ? dr.diff[meta.idx[i]] : null, rds = refDataset(ctx);
      if (!dp) return null;
      rec.type = "Difference to reference (" + (BASIS_TEXT[dp.basis] || dp.basis) + ")";
      rec.code = dp.assumed ? "assumed" : (dp.basis === "both" ? "measured" : "interpolated");
      rec.fields = [["Reference batch", rds ? plainText(seriesName(ctx, rds)) : "", ""], ["Particle size x", dp.x, "µm"], ["ΔQ₃ (batch − reference)", dp.dq3, "pp"],
        ["Q₃ batch", dp.q3, "%"], ["Q₃ reference", dp.q3_ref, "%"]];
      if (dp.fallback) rec.fields.push(["Note", "log → linear fallback in the pan interval", ""]);
    } else if (meta.role === "flow") {
      var cd = pt.customdata || [];
      rec.type = "Calculated flowability value"; rec.code = "calculated";
      rec.fields = [["Parameter", cd[3], ""], [cd[3], cd[0], cd[4]], ["Rating (Ph. Eur. 2.9.36)", cd[1], ""], ["Good-or-better upper limit", cd[2], cd[4]]];
      rec.px = pt.base != null ? pt.x + pt.base : pt.x;
      if (pt.data && pt.data.base) rec.px = pt.data.base[0] + pt.data.x[0];
    } else {
      return null;
    }
    return rec;
  };

  Graph.prototype.onPointClick = function (ev) {
    if (this.state.queryClick || !ev || !ev.points || !ev.points.length) return;
    var rec = this.recordFromPoint(ev.points[0]);
    if (!rec) return;
    this.addPin(rec);
  };

  Graph.prototype.addPin = function (rec) {
    var dup = this.state.pins.some(function (p) { return p.series === rec.series && p.type === rec.type && JSON.stringify(p.fields) === JSON.stringify(rec.fields); });
    if (dup) { toast("This point is already pinned."); return; }
    rec.n = ++this.state.pinSeq;
    rec.id = uid();
    this.state.pins.push(rec);
    this.state.inspector = true;
    this.inspEl.classList.remove("hidden");
    this.updateToolbar();
    this.render();
    this.commit();
  };

  // Click on empty plot area in query mode: the cursor x is the *input*; Q3 is computed from the data.
  Graph.prototype.onCanvasClick = function (ev) {
    if (!this.state.queryClick || this.kind !== "q3") return;
    var fl = this.plot._fullLayout;
    if (!fl || !fl.xaxis || !fl.yaxis) return;
    var rect = this.plot.getBoundingClientRect();
    var px = ev.clientX - rect.left - fl.xaxis._offset, py = ev.clientY - rect.top - fl.yaxis._offset;
    if (px < 0 || px > fl.xaxis._length || py < 0 || py > fl.yaxis._length) return;
    var x = fl.xaxis.p2d(px);
    if (fl.xaxis.type === "log" && typeof x === "number" && x < 1e-300) return;
    if (!fin(x)) return;
    this.runQuery("size", x, "cursor");
  };

  Graph.prototype.queryItems = function () {
    var st = this.style;
    return this.datasets.filter(function (d) { return st.series[d.key] && st.series[d.key].visible; })
      .map(function (d) { return { key: d.key, x: d.grid.x, q3: d.grid.q3, mode: d.interpolation_mode }; });
  };

  Graph.prototype.runQuery = async function (type, value, origin) {
    var self = this;
    if (value === undefined) {
      var inp = this.inspEl.querySelector('input[data-q="' + type + '"]');
      value = inp ? num(inp.value, NaN) : NaN;
    }
    if (!fin(value)) { toast("Enter a numeric value first.", true); return; }
    var items = this.queryItems();
    if (!items.length) { toast("No visible dataset to query.", true); return; }
    try {
      var data = await postJson("/api/graph_query", { query: { type: type, value: value }, items: items });
      var results = data.results.map(function (r) {
        var d = self.datasets.filter(function (z) { return z.key === r.key; })[0];
        r.name = d ? seriesName(self.ctx(), d) : r.key;
        return r;
      });
      this.state.queries.push({ id: uid(), type: type, value: value, origin: origin || "typed", results: results });
      this.commit();
      this.announce(results.map(function (r) {
        if (!r.ok) return r.name + ": " + r.error;
        return r.name + ": " + (type === "size" ? "Q₃ = " + fmt(r.result, 2) + " % at x = " + fmt(value, 2) + " µm" : "x = " + fmt(r.result, 2) + " µm at Q₃ = " + fmt(value, 2) + " %");
      }).join(". "));
      this.state.inspector = true;
      this.inspEl.classList.remove("hidden");
      this.updateToolbar();
      var rp = this.render();
      // Keep the live read-out visible after a click (the re-render briefly resets the axes)
      if (origin === "cursor" && this._liveLast) {
        Promise.resolve(rp).then(function () {
          setTimeout(function () { if (self._liveLast && self.state.queryClick) { self._liveWant = self._liveLast; self.requestLiveRead(); } }, 60);
        });
      }
    } catch (err) {
      toast(err.message || "Query failed.", true);
    }
  };

  Graph.prototype.ensureCustomQuantiles = async function () {
    var self = this, Q = this.style.quantiles;
    if (!KIND_INFO[this.kind].quantiles || !(Q.custom || []).length) return;
    var missing = false;
    for (var qi = 0; qi < Q.custom.length; qi++) {
      var qv = Q.custom[qi];
      var need = this.datasets.filter(function (d) { return !self.qcache.has(d.signature + "|" + qv); });
      if (!need.length) continue;
      missing = true;
      try {
        var data = await postJson("/api/graph_query", { query: { type: "percent", value: qv }, items: need.map(function (d) { return { key: d.key, x: d.grid.x, q3: d.grid.q3, mode: d.interpolation_mode }; }) });
        data.results.forEach(function (r) {
          var d = need.filter(function (z) { return z.key === r.key; })[0];
          if (d) self.qcache.set(d.signature + "|" + qv, r);
          if (!r.ok) toast((d ? d.name + ": " : "") + "D" + fmtQ(qv) + " – " + r.error, true);
        });
      } catch (err) { toast("Custom percentile D" + fmtQ(qv) + ": " + err.message, true); }
    }
    if (missing && !this._destroyed) this.render();
  };

  /* ----- inspector panel -------------------------------------------------- */
  Graph.prototype.renderInspector = function () {
    var st = this.style, dec = st.inspector.decimals, self = this;
    var h = '<div class="g5g-insp-head"><strong>Data Inspector</strong>' +
      '<label class="g5g-inl">Decimals <select data-i="decimals">' + [0, 1, 2, 3, 4, 5, 6, 8].map(function (n) { return '<option value="' + n + '"' + (n === dec ? " selected" : "") + ">" + n + "</option>"; }).join("") + "</select></label>" +
      '<label class="g5g-inl"><input type="checkbox" data-i="pinHighlight"' + (st.inspector.pinHighlight ? " checked" : "") + "> Highlight pinned points</label>" +
      '<span class="g5g-hint">Click any marker, bar or quantile marker to pin its original values – or focus the graph and use the arrow keys, Enter pins. Values are rounded for display only; CSV export keeps full precision.</span></div>';
    if (this.kind === "q3") {
      var modes = Array.from(new Set(this.datasets.map(function (d) { return d.interpolation_mode; })));
      h += '<div class="g5g-query"><div class="g5g-query-row"><strong>Q₃ data query</strong> <span class="g5g-hint">interpolation: ' + esc(modes.map(function (m) { return m === "log" ? "logarithmic" : "linear"; }).join(", ")) + " (same method as D10/D50/D90, no extrapolation)</span></div>" +
        '<div class="g5g-query-row">' +
        '<label class="g5g-inl">x = <input type="text" inputmode="decimal" data-q="size" placeholder="e.g. 500"> µm</label><button type="button" class="g5g-btn" data-qa="size">→ Q₃</button>' +
        '<label class="g5g-inl">Q₃ = <input type="text" inputmode="decimal" data-q="percent" placeholder="e.g. 25"> %</label><button type="button" class="g5g-btn" data-qa="percent">→ x</button>' +
        '<button type="button" class="g5g-btn' + (this.state.queryClick ? " is-on" : "") + '" data-qa="click" aria-pressed="' + (this.state.queryClick ? "true" : "false") + '">&#128205; Read values by clicking the graph</button>' +
        '<label class="g5g-inl"><input type="checkbox" data-i="guides"' + (st.inspector.guides ? " checked" : "") + "> Show read-outs in the graph</label>" +
        '<button type="button" class="g5g-btn" data-qa="undo-query"' + (this.state.queries.length ? "" : " disabled") + '>&#8630; Remove last read-out</button>' +
        '<button type="button" class="g5g-btn" data-qa="clear-queries"' + (this.state.queries.length ? "" : " disabled") + ">Clear all read-outs</button></div>" +
        (this.state.queries.length ? '<p class="g5g-hint">Remove single read-outs with &times;. Every read-out and removal can also be undone with Undo / Ctrl+Z.</p>' : "");
      if (this.state.queries.length) {
        h += '<div class="g5g-tablewrap"><table class="g5g-table"><thead><tr><th>Batch</th><th>Query (input)</th><th>Result</th><th>Interpolation</th><th>Experimental grid points used</th><th>Notes</th><th></th></tr></thead><tbody>';
        this.state.queries.slice().reverse().forEach(function (q) {
          q.results.forEach(function (r, ri) {
            var inTxt = q.type === "size" ? "x = " + fmt(q.value, dec) + " µm" + (q.origin === "cursor" ? " (cursor input)" : "") : "Q₃ = " + fmt(q.value, dec) + " %";
            if (!r.ok) { h += "<tr><td>" + esc(r.name) + "</td><td>" + esc(inTxt) + '</td><td colspan="4" class="g5g-err">' + esc(r.error) + '</td><td><button type="button" class="g5g-mini" data-rmq="' + q.id + ":" + ri + '" title="Remove" aria-label="Remove this row">&times;</button></td></tr>'; return; }
            var res = q.type === "size" ? "Q₃ = " + fmt(r.result, dec) + " %" : "x = " + fmt(r.result, dec) + " µm";
            var b = r.bracket;
            var notes = [];
            if (r.exact_knot) notes.push("exact grid point");
            if (r.segment === "assumed_upper") notes.push("between coarsest sieve and assumed x_max (not measured)");
            if (r.segment === "pan") notes.push("pan interval (lower boundary 0 µm)");
            if (r.fallback) notes.push("log → linear fallback");
            h += "<tr><td>" + esc(r.name) + "</td><td>" + esc(inTxt) + "</td><td><strong>" + esc(res) + "</strong></td><td>" + esc(r.mode === "log" ? "logarithmic" : "linear") + "</td>" +
              "<td>(" + fmt(b.x_l, dec) + " µm, " + fmt(b.q_l, dec) + " %) – (" + fmt(b.x_u, dec) + " µm, " + fmt(b.q_u, dec) + " %)</td><td>" + esc(notes.join("; ") || "interpolated") + "</td>" +
              '<td><button type="button" class="g5g-mini" data-pinq="' + q.id + ":" + ri + '">Pin</button> <button type="button" class="g5g-mini" data-rmq="' + q.id + ":" + ri + '" title="Remove this read-out" aria-label="Remove read-out ' + esc(r.name) + " " + esc(inTxt) + '">&times;</button></td></tr>';
          });
        });
        h += "</tbody></table></div>";
      }
      h += "</div>";
    }
    var pins = this.state.pins;
    h += '<div class="g5g-pins"><div class="g5g-query-row"><strong>Pinned points (' + pins.length + ")</strong>" +
      '<button type="button" class="g5g-btn" data-pa="copy">Copy</button><button type="button" class="g5g-btn" data-pa="csv">Export CSV</button>' +
      '<button type="button" class="g5g-btn" data-pa="annotate">Highlight as annotation</button>' +
      '<button type="button" class="g5g-btn" data-pa="remove">Remove selected</button><button type="button" class="g5g-btn" data-pa="clear">Clear all</button>' +
      '<span class="g5g-hint">Actions apply to the ticked rows, or to all rows if none is ticked.</span></div>';
    if (pins.length) {
      h += '<div class="g5g-tablewrap"><table class="g5g-table"><thead><tr><th></th><th>#</th><th>Series</th><th>Value type</th><th>Values</th><th></th></tr></thead><tbody>';
      pins.forEach(function (p) {
        var vals = p.fields.map(function (f) { return esc(f[0]) + " = <strong>" + esc(fin(f[1]) ? fmt(f[1], f[2] === "%/µm" ? dec + 3 : dec) : f[1]) + "</strong>" + (f[2] ? " " + esc(f[2]) : ""); }).join("<br>");
        h += '<tr><td><input type="checkbox" data-sel="' + p.id + '"' + (p.sel ? " checked" : "") + "></td><td>" + p.n + "</td><td>" + esc(p.series) + '</td><td><span class="g5g-type g5g-type-' + p.code + '">' + esc(p.type) + "</span></td><td>" + vals + '</td><td><button type="button" class="g5g-mini" data-rm="' + p.id + '" title="Remove" aria-label="Remove pinned point ' + p.n + '">&times;</button></td></tr>';
      });
      h += "</tbody></table></div>";
    } else {
      h += '<p class="g5g-hint">No points pinned yet.</p>';
    }
    h += "</div>";
    this.inspEl.innerHTML = h;
    void self;
  };

  Graph.prototype.selectedPins = function () {
    var sel = this.state.pins.filter(function (p) { return p.sel; });
    return sel.length ? sel : this.state.pins.slice();
  };

  Graph.prototype.pinsTable = function (pins, full) {
    var dec = this.style.inspector.decimals;
    var rows = [["#", "Graph", "Series", "Value type", "Quantity", "Value", "Unit"]];
    var gid = this.id;
    pins.forEach(function (p) {
      p.fields.forEach(function (f) {
        var v = f[1];
        rows.push([p.n, gid, p.series, p.type, f[0], fin(v) ? (full ? v : fmt(v, f[2] === "%/µm" ? dec + 3 : dec)) : v, f[2]]);
      });
    });
    return rows;
  };

  Graph.prototype.inspectorChange = function (e) {
    var t = e.target, st = this.style;
    if (t.matches("[data-sel]")) {
      var p = this.state.pins.filter(function (z) { return z.id === t.getAttribute("data-sel"); })[0];
      if (p) p.sel = t.checked;
      return;
    }
    var k = t.getAttribute("data-i");
    if (!k) return;
    if (k === "decimals") st.inspector.decimals = clamp(Math.round(num(t.value, 2)), 0, 8);
    else st.inspector[k] = t.checked;
    this.styleChanged({ drawer: true });
  };

  Graph.prototype.inspectorClick = async function (e) {
    var self = this, t = e.target.closest("button");
    if (!t) return;
    if (t.hasAttribute("data-qa")) {
      var qa = t.getAttribute("data-qa");
      if (qa === "size" || qa === "percent") this.runQuery(qa);
      else if (qa === "click") this.toggleQueryClick();
      else if (qa === "clear-queries") {
        if (!this.state.queries.length) return;
        this.flushCommit();
        this.state.queries = []; this.render(); this.commit();
        toast("All read-outs removed.", false, { label: "Undo", fn: function () { self.undo(); } });
      } else if (qa === "undo-query") {
        if (!this.state.queries.length) return;
        this.flushCommit();
        this.state.queries.pop(); this.render(); this.commit();
        this.announce("Last read-out removed.");
      }
      return;
    }
    if (t.hasAttribute("data-pinq")) {
      var parts = t.getAttribute("data-pinq").split(":");
      var q = this.state.queries.filter(function (z) { return z.id === parts[0]; })[0];
      var r = q && q.results[+parts[1]];
      if (!r || !r.ok) return;
      var b = r.bracket;
      this.addPin({ series: r.name, key: r.key, xaxis: "x", yaxis: "y", px: r.x, py: r.q3, code: "interpolated",
        type: "Interpolated query (" + (r.mode === "log" ? "logarithmic" : "linear") + (r.fallback ? ", fallback to linear" : "") + ")" + (q.origin === "cursor" ? ", cursor-selected x" : ""),
        fields: [["Input", r.type === "size" ? "x = " + r.input + " µm" : "Q₃ = " + r.input + " %", ""], ["Particle size x", r.x, "µm"], ["Cumulative undersize Q₃", r.q3, "%"],
          ["Lower grid point x", b.x_l, "µm"], ["Lower grid point Q₃", b.q_l, "%"], ["Upper grid point x", b.x_u, "µm"], ["Upper grid point Q₃", b.q_u, "%"]] });
      return;
    }
    if (t.hasAttribute("data-rmq")) {
      var rq = t.getAttribute("data-rmq").split(":");
      var qq = this.state.queries.filter(function (z) { return z.id === rq[0]; })[0];
      if (!qq) return;
      this.flushCommit();
      qq.results.splice(+rq[1], 1);
      if (!qq.results.length) this.state.queries = this.state.queries.filter(function (z) { return z !== qq; });
      this.render(); this.commit();
      this.announce("Read-out removed.");
      return;
    }
    if (t.hasAttribute("data-rm")) {
      var id = t.getAttribute("data-rm");
      this.flushCommit();
      this.state.pins = this.state.pins.filter(function (p) { return p.id !== id; });
      this.render(); this.commit();
      return;
    }
    var pa = t.getAttribute("data-pa");
    if (!pa) return;
    var pins = this.selectedPins();
    if (pa === "clear") {
      if (!this.state.pins.length) return;
      this.flushCommit();
      this.state.pins = []; this.render(); this.commit();
      toast("All pinned points removed.", false, { label: "Undo", fn: function () { self.undo(); } });
      return;
    }
    if (!pins.length) { toast("No pinned points."); return; }
    if (pa === "copy") {
      var tsv = this.pinsTable(pins, false).map(function (r) { return r.join("\t"); }).join("\n");
      toast((await copyText(tsv)) ? "Copied " + pins.length + " point(s) to the clipboard." : "Clipboard not available.", false);
    } else if (pa === "csv") {
      downloadBlob(new Blob(["﻿" + toCsv(this.pinsTable(pins, true))], { type: "text/csv;charset=utf-8" }), safeName(this.id) + "_pinned_points.csv");
    } else if (pa === "remove") {
      var ids = pins.map(function (p) { return p.id; });
      this.flushCommit();
      this.state.pins = this.state.pins.filter(function (p) { return ids.indexOf(p.id) < 0; });
      this.render(); this.commit();
    } else if (pa === "annotate") {
      var added = 0;
      pins.forEach(function (p) {
        if (!fin(p.px) || !fin(p.py) || p.xaxis !== "x" || p.yaxis !== "y" || KIND_INFO[self.kind].x !== "size") return;
        self.style.annotations.push(sanitizeAnnotation({ type: "point", x: p.px, y: p.py, color: "#c0392b", width: 2 }));
        added++;
      });
      if (added) { this.styleChanged({ drawer: true }); toast(added + " point highlight(s) added (Annotations tab)."); }
      else toast("These points cannot be highlighted on this graph type.", true);
    }
  };

  /* ----- toolbar actions ---------------------------------------------------- */
  Graph.prototype.action = function (a) {
    var self = this;
    switch (a) {
      case "edit": Drawer.open(this, Drawer.tab || "series"); break;
      case "more": this.toggleMenu(); break;
      case "read": this.toggleQueryClick(); break;
      case "reset-zoom": this.resetZoom(); break;
      case "undo": this.undo(); break;
      case "redo": this.redo(); break;
      case "help": this.toggleHelp(); break;
      case "autoscale": this.autoscale(); break;
      case "mode-zoom": this.state.dragmode = "zoom"; this.state.queryClick = false; this.updateToolbar(); this.render(); break;
      case "mode-pan": this.state.dragmode = "pan"; this.state.queryClick = false; this.updateToolbar(); this.render(); break;
      case "spikes": this.state.spikes = !this.state.spikes; this.updateToolbar(); this.render(); break;
      case "max": this.toggleMax(); break;
      case "inspect":
        this.state.inspector = !this.state.inspector;
        this.inspEl.classList.toggle("hidden", !this.state.inspector);
        if (this.state.inspector) this.renderInspector();
        this.updateToolbar();
        break;
      case "export": Drawer.open(this, "export"); break;
      case "save-style": {
        Drawer.open(this, "presets", true);
        var nameIn = Drawer.el.querySelector('[data-role="preset-name"]');
        if (nameIn) { nameIn.focus(); nameIn.scrollIntoView({ block: "center" }); }
        break;
      }
      case "load-style": Drawer.open(this, "presets", true); break;
      case "reset-style": this.resetUndoable(null, "Style reset to default."); break;
      case "sync":
        PREFS.sync = !PREFS.sync; lsSet(LS_PREFS, PREFS);
        registry.forEach(function (g) { g.updateToolbar(); });
        toast("Zoom synchronisation " + (PREFS.sync ? "enabled" : "disabled") + ".");
        break;
      case "static":
        if (this.staticPng) downloadBlob(new Blob([bytesFromB64(this.staticPng.b64)], { type: "image/png" }), this.staticPng.filename || safeName(this.id) + ".png");
        break;
      default: break;
    }
    void self;
  };

  // Reset without a confirmation dialog; the toast offers an immediate Undo instead
  Graph.prototype.resetUndoable = function (category, msg) {
    var self = this;
    this.flushCommit();
    this.resetStyle(category);
    this.flushCommit();
    toast(msg || "Settings reset.", false, { label: "Undo", fn: function () { self.undo(); } });
  };

  Graph.prototype.resetStyle = function (category) {
    var def = sanitizeStyle(this.ctx(), null);
    if (!category) this.style = def;
    else if (category === "axes") this.style.axes = def.axes;
    else if (category === "quantiles") this.style.quantiles = def.quantiles;
    else if (category === "series") { this.style.series = def.series; this.style.highlight = def.highlight; this.style.bars = def.bars; }
    else if (category === "text") this.style.text = def.text;
    else this.style[category] = def[category];
    this.state.uirev += 1;
    this.styleChanged({ drawer: true });
    this.commit();
    if (Drawer.inst === this) Drawer.render();
    this.ensureCustomQuantiles();
  };

  Graph.prototype.toggleMax = function () {
    this.state.max = !this.state.max;
    this.root.classList.toggle("g5g-max", this.state.max);
    document.body.classList.toggle("g5g-has-max", document.querySelector(".g5g.g5g-max") !== null);
    this.updateToolbar();
    this.render();
  };

  Graph.prototype.destroy = function () {
    this._destroyed = true;
    if (activeGraph === this) activeGraph = null;
    clearTimeout(this._commitTimer);
    if (this._ro) this._ro.disconnect();
    try { window.Plotly.purge(this.plot); } catch (_e) { /* already gone */ }
    if (Drawer.inst === this) Drawer.close();
    if (registry.get(this.id) === this) registry.delete(this.id);
  };

  document.addEventListener("keydown", function (e) {
    var t = e.target || {}, tag = (t.tagName || "").toUpperCase();
    var typing = tag === "TEXTAREA" || t.isContentEditable ||
      (tag === "INPUT" && /^(text|number|search|email|password|url|tel|)$/i.test(t.type || ""));
    if (e.key === "Escape") {
      if (typing) return;
      var menuOpen = null;
      registry.forEach(function (x) { if (x.menuEl && !x.menuEl.classList.contains("hidden")) menuOpen = x; });
      if (menuOpen) { menuOpen.toggleMenu(false); var mb = menuOpen.root.querySelector('[data-a="more"]'); if (mb) mb.focus(); e.preventDefault(); return; }
      var reading = activeGraph && activeGraph.state.queryClick ? activeGraph : null;
      if (!reading) registry.forEach(function (x) { if (x.state.queryClick) reading = x; });
      if (reading) { reading.toggleQueryClick(false); e.preventDefault(); return; }
      var maxed = null;
      registry.forEach(function (g) { if (g.state.max) maxed = g; });
      if (maxed) { maxed.toggleMax(); e.preventDefault(); return; }
      if (Drawer.inst) { Drawer.close(); return; }
      setActiveGraph(null);
      return;
    }
    if (typing) return;   // never steal keys from text fields (browser text undo stays intact)
    var inDrawer = !!(Drawer.el && Drawer.el.contains(t));
    var g = activeGraph && activeGraph.root.isConnected ? activeGraph : null;
    if (inDrawer) g = Drawer.inst;
    if (!g || !g.fig) return;
    var mod = e.ctrlKey || e.metaKey, k = e.key;
    if (mod && !e.altKey && (k === "z" || k === "Z")) { e.preventDefault(); if (e.shiftKey) g.redo(); else g.undo(); return; }
    if (mod && !e.altKey && (k === "y" || k === "Y")) { e.preventDefault(); g.redo(); return; }
    if (mod || e.altKey || inDrawer) return;
    // With Inspect Data open, the arrow keys step through the data points (announced for screen readers)
    var onGraph = t === g.wrap || t === document.body || (g.wrap.contains(t) && !(t.closest && t.closest("button, input, select, a")));
    if (g.state.inspector && onGraph && /^Arrow(Left|Right|Up|Down)$/.test(k)) { e.preventDefault(); g.navStep(k); return; }
    if (g.state.inspector && onGraph && k === "Enter" && g.navRec) { e.preventDefault(); g.navPin(); return; }
    if (k === "+" || k === "=" || k === "Add") g.zoomBy(0.8);
    else if (k === "-" || k === "_" || k === "Subtract") g.zoomBy(1.25);
    else if (k === "ArrowLeft") g.panBy("x", -0.1);
    else if (k === "ArrowRight") g.panBy("x", 0.1);
    else if (k === "ArrowUp") g.panBy("y", 0.1);
    else if (k === "ArrowDown") g.panBy("y", -0.1);
    else if (k === "0" || k === "Home" || k === "r") g.resetZoom();
    else if (k === "R" && e.shiftKey) g.resetAll();
    else if (k === "f" || k === "F") g.toggleMax();
    else if (k === "e" || k === "E") Drawer.open(g, Drawer.tab || "series");
    else if (k === "?") g.toggleHelp();
    else return;
    e.preventDefault();
  });

  function savePreset(name, fmtObj) {
    var p = userPresets();
    p[name.slice(0, 60)] = fmtObj;
    if (!lsSet(LS_PRESETS, p)) toast("Preset could not be stored (browser storage full or disabled).", true);
  }

  /* ------------------------------------------------------------------------
   * Custom percentile computation (shared by live graphs and ZIP rendering)
   * ---------------------------------------------------------------------- */
  async function fillCustomQuantiles(ctx) {
    var Q = ctx.style.quantiles;
    if (!KIND_INFO[ctx.kind].quantiles || !(Q.custom || []).length) return;
    for (var i = 0; i < Q.custom.length; i++) {
      var qv = Q.custom[i];
      var need = ctx.datasets.filter(function (d) { return !ctx.qcache.has(d.signature + "|" + qv); });
      if (!need.length) continue;
      try {
        var data = await postJson("/api/graph_query", { query: { type: "percent", value: qv }, items: need.map(function (d) { return { key: d.key, x: d.grid.x, q3: d.grid.q3, mode: d.interpolation_mode }; }) });
        data.results.forEach(function (r) { var d = need.filter(function (z) { return z.key === r.key; })[0]; if (d) ctx.qcache.set(d.signature + "|" + qv, r); });
      } catch (_e) { /* reported in the live graph */ }
    }
  }

  /* ------------------------------------------------------------------------
   * Export helpers
   * ---------------------------------------------------------------------- */
  var CRC_TABLE = (function () {
    var t = new Uint32Array(256);
    for (var n = 0; n < 256; n++) { var c = n; for (var k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1; t[n] = c >>> 0; }
    return t;
  })();
  function crc32(bytes) { var c = 0xffffffff; for (var i = 0; i < bytes.length; i++) c = CRC_TABLE[(c ^ bytes[i]) & 0xff] ^ (c >>> 8); return (c ^ 0xffffffff) >>> 0; }
  // Writes the physical resolution (pHYs chunk) so 300/600 dpi PNGs print at the intended size.
  function pngSetDpi(bytes, dpi) {
    var sig = [137, 80, 78, 71, 13, 10, 26, 10];
    for (var s = 0; s < 8; s++) if (bytes[s] !== sig[s]) return bytes;
    var ppm = Math.round(dpi / 0.0254);
    var chunk = new Uint8Array(21);
    var dv = new DataView(chunk.buffer);
    dv.setUint32(0, 9);
    chunk.set([112, 72, 89, 115], 4); // "pHYs"
    dv.setUint32(8, ppm); dv.setUint32(12, ppm); chunk[16] = 1;
    dv.setUint32(17, crc32(chunk.subarray(4, 17)));
    var pos = 8, out = [];
    var view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    var inserted = false;
    while (pos + 8 <= bytes.length) {
      var len = view.getUint32(pos);
      var type = String.fromCharCode(bytes[pos + 4], bytes[pos + 5], bytes[pos + 6], bytes[pos + 7]);
      var end = pos + 12 + len;
      if (type !== "pHYs") out.push(bytes.subarray(pos, end));
      if (type === "IHDR" && !inserted) { out.push(chunk); inserted = true; }
      pos = end;
      if (type === "IEND") break;
    }
    var total = 8 + out.reduce(function (a, b) { return a + b.length; }, 0);
    var res = new Uint8Array(total);
    res.set(sig, 0);
    var o = 8;
    out.forEach(function (b) { res.set(b, o); o += b.length; });
    return res;
  }

  function exportDims(ex) {
    var dpi = clamp(num(ex.dpi, 300), 36, 1200);
    var w, h, lw, lh, scale;
    if (ex.unit === "px") {
      w = clamp(Math.round(num(ex.width, 1600)), 100, 16000); h = clamp(Math.round(num(ex.height, 1000)), 100, 16000);
      lw = w; lh = h; scale = 1;
      return { layoutW: lw, layoutH: lh, scale: scale, pxW: w, pxH: h, inW: w / dpi, inH: h / dpi, dpi: dpi };
    }
    var f = ex.unit === "in" ? 1 : 1 / 2.54;
    var inW = clamp(num(ex.width, 17) * f, 1, 60), inH = clamp(num(ex.height, 10) * f, 1, 60);
    lw = Math.round(inW * 96); lh = Math.round(inH * 96);
    scale = dpi / 96;
    var maxScale = 16000 / Math.max(lw, lh);
    if (scale > maxScale) scale = maxScale;
    return { layoutW: lw, layoutH: lh, scale: scale, pxW: Math.round(lw * scale), pxH: Math.round(lh * scale), inW: inW, inH: inH, dpi: dpi };
  }

  function currentView(inst) {
    var fl = inst.plot && inst.plot._fullLayout, out = {};
    if (!fl || !inst.fig) return null;
    Object.keys(inst.fig.layout).forEach(function (k) {
      if (/^[xy]axis\d*$/.test(k) && fl[k] && Array.isArray(fl[k].range) && fl[k].type !== "category") out[k] = fl[k].range.slice();
    });
    return out;
  }

  function graphTitle(ctx) {
    var t = ctx.style.text.title;
    return (t !== null && t !== undefined && String(t).trim()) ? String(t).replace(/<[^>]+>/g, "") : defaultTexts(ctx).title;
  }

  async function renderImages(ctx, inst, wantPng, wantSvg) {
    var ex = ctx.style.export;
    var dims = exportDims(ex);
    var view = inst && ex.view === "current" ? currentView(inst) : null;
    var F = buildFigure(ctx, { export: ex, size: { width: dims.layoutW, height: dims.layoutH }, view: view });
    var fig = { data: F.data, layout: F.layout, config: { staticPlot: true } };
    var out = { dims: dims };
    if (wantPng) {
      var url = await window.Plotly.toImage(fig, { format: "png", width: dims.layoutW, height: dims.layoutH, scale: dims.scale });
      out.png = pngSetDpi(bytesFromB64(url.slice(url.indexOf(",") + 1)), dims.dpi);
    }
    if (wantSvg) {
      var surl = await window.Plotly.toImage(fig, { format: "svg", width: dims.layoutW, height: dims.layoutH, scale: 1 });
      var svg = decodeURIComponent(surl.slice(surl.indexOf(",") + 1));
      if (ex.unit !== "px") {
        svg = svg.replace(/<svg[^>]*>/, function (tag) {
          var t = tag.replace(/\swidth="[^"]*"/, ' width="' + dims.inW.toFixed(4) + 'in"').replace(/\sheight="[^"]*"/, ' height="' + dims.inH.toFixed(4) + 'in"');
          if (!/viewBox=/.test(t)) t = t.replace(/>$/, ' viewBox="0 0 ' + dims.layoutW + " " + dims.layoutH + '">');
          return t;
        });
      }
      out.svg = svg;
    }
    return out;
  }

  function dataCsv(ctx) { return toCsv(dataRows(ctx)); }
  function dataRows(ctx) {
    if (ctx.kind === "q3diff") {
      var drows = [["series", "reference", "x_um", "dQ3_pp", "Q3_batch_pct", "Q3_reference_pct", "basis", "assumed_xmax", "fallback_to_linear"]];
      var rf = refInfo(ctx), rds = refDataset(ctx);
      if (!rf) return drows;
      var refNm = rds ? plainText(seriesName(ctx, rds)) : rf.key;
      ctx.datasets.forEach(function (d) {
        if (d.key === rf.key) return;
        var r = refResult(ctx, d.key);
        if (!r || !r.ok) return;
        r.diff.forEach(function (p) {
          drows.push([plainText(seriesName(ctx, d)), refNm, p.x, p.dq3, p.q3, p.q3_ref, p.basis, p.assumed ? "yes" : "no", p.fallback ? "yes" : "no"]);
        });
      });
      return drows;
    }
    if (ctx.kind === "flow") {
      var rows = [["batch", "parameter", "value", "unit", "rating_ph_eur_2_9_36", "good_or_better_upper_limit", "value_type"]];
      var flows = (ctx.extra && ctx.extra.flow) || [];
      var specs = (ctx.extra && ctx.extra.flow_specs) || [];
      flows.forEach(function (f) {
        specs.forEach(function (sp) { if (f[sp.key]) rows.push([f.name, sp.title, f[sp.key].value, sp.unit, f[sp.key].rating, sp.good_limit, "calculated"]); });
      });
      return rows;
    }
    var head = ["series", "record_type", "value_type", "label", "x_um", "Q3_pct", "class_lower_um", "class_upper_um", "class_width_um",
      "class_midpoint_um", "retained_mass_g", "dQ3_pct", "q3_pct_per_um", "interpolation", "fallback_to_linear",
      "bracket_x_lower_um", "bracket_Q3_lower_pct", "bracket_x_upper_um", "bracket_Q3_upper_pct"];
    var out = [head];
    var blank = function () { return head.map(function () { return ""; }); };
    ctx.datasets.forEach(function (d) {
      var nm = seriesName(ctx, d);
      d.points.forEach(function (p) {
        var r = blank(); r[0] = nm; r[1] = "Q3 grid point";
        r[2] = p.kind === "measured" ? "measured" : (p.kind === "upper" ? "assumed (x_max)" : "definition (pan)");
        r[3] = p.label; r[4] = p.x; r[5] = p.q3; out.push(r);
      });
      d.classes.forEach(function (c) {
        var r = blank(); r[0] = nm; r[1] = "size class"; r[2] = "calculated"; r[3] = c.label; r[6] = c.lower; r[7] = c.upper; r[8] = c.width;
        r[9] = c.midpoint; r[10] = c.retained_g; r[11] = c.dq3_pct; r[12] = c.q3_density; out.push(r);
      });
      var qs = d.quantiles.map(function (q) { return Object.assign({ custom: false }, q); });
      (ctx.style.quantiles.custom || []).forEach(function (qv) {
        var hit = ctx.qcache && ctx.qcache.get(d.signature + "|" + qv);
        if (hit && hit.ok) qs.push({ name: "D" + fmtQ(qv), q: qv, value: hit.result, fallback: hit.fallback, mode: hit.mode, bracket: hit.bracket, custom: true });
      });
      qs.forEach(function (q) {
        var b = q.bracket || {};
        var r = blank(); r[0] = nm; r[1] = q.custom ? "custom percentile" : "characteristic quantile"; r[2] = "interpolated"; r[3] = q.name;
        r[4] = q.value; r[5] = q.q; r[13] = q.mode; r[14] = q.fallback ? "yes" : "no"; r[15] = b.x_l; r[16] = b.q_l; r[17] = b.x_u; r[18] = b.q_u; out.push(r);
      });
    });
    return out;
  }

  function settingsObject(ctx) {
    return { schema: SCHEMA, v: SCHEMA_VERSION, tool: "Group 5 Powder Characterization Tool", graph_id: ctx.id, graph_kind: ctx.kind,
      exported_at: new Date().toISOString(), note: "Appearance settings only - contains no experimental data.", style: ctx.style };
  }

  async function standaloneHtml(inst) {
    var ctx = inst.ctx();
    var resp = await fetch("/vendor/plotly.min.js");
    if (!resp.ok) throw new Error("Local Plotly library not available.");
    var lib = await resp.text();
    var ex = ctx.style.export;
    var view = ex.view === "current" ? currentView(inst) : null;
    var F = buildFigure(ctx, { export: Object.assign({}, ex, { transparent: false }), view: view });
    delete F.layout.width; delete F.layout.height; F.layout.autosize = true;
    var cfg = plotConfig(false); cfg.edits = {}; cfg.displayModeBar = true;
    var title = graphTitle(ctx);
    var fig = JSON.stringify({ data: F.data, layout: F.layout, config: cfg }).replace(/</g, "\\u003c");
    return "<!DOCTYPE html>\n<html lang=\"en\"><head><meta charset=\"utf-8\"><title>" + esc(title) + "</title>" +
      "<meta name=\"generator\" content=\"Group 5 Powder Characterization Tool (offline)\">" +
      "<style>html,body{margin:0;height:100%;font-family:Arial,sans-serif;background:" + esc(ctx.style.appearance.paperBg) + "}#g{width:100vw;height:96vh}p{margin:4px 10px;font-size:11px;color:#777}</style>" +
      "<script>" + lib.replace(/<\/script/gi, "<\\/script") + "</script></head><body><div id=\"g\"></div>" +
      "<p>Standalone interactive graph exported " + esc(new Date().toISOString().slice(0, 16).replace("T", " ")) + " – works offline (Plotly.js embedded).</p>" +
      "<script>var f=" + fig + ";Plotly.newPlot('g',f.data,f.layout,f.config);</script></body></html>\n";
  }

  async function exportGraph(inst, format) {
    var ctx = inst.ctx(), ex = ctx.style.export;
    var base = safeName(ex.filename || graphTitle(ctx));
    try {
      if (format === "png") {
        var r = await renderImages(ctx, inst, true, false);
        downloadBlob(new Blob([r.png], { type: "image/png" }), base + ".png");
        toast("PNG exported: " + r.dims.pxW + " × " + r.dims.pxH + " px at " + r.dims.dpi + " dpi.");
      } else if (format === "svg") {
        var s = await renderImages(ctx, inst, false, true);
        downloadBlob(new Blob([s.svg], { type: "image/svg+xml" }), base + ".svg");
        toast("SVG (editable vector graphic) exported.");
      } else if (format === "pdf") {
        var both = await renderImages(ctx, inst, true, true);
        var res = await postJson("/api/export_pdf", { svg: both.svg, png: b64FromBytes(both.png), dpi: both.dims.dpi, vector: true });
        downloadBlob(new Blob([bytesFromB64(res.pdf)], { type: "application/pdf" }), base + ".pdf");
        toast("PDF exported via " + res.method + ".", !res.vector);
      } else if (format === "html") {
        var html = await standaloneHtml(inst);
        downloadBlob(new Blob([html], { type: "text/html;charset=utf-8" }), base + ".html");
        toast("Standalone interactive HTML exported.");
      } else if (format === "csv") {
        downloadBlob(new Blob(["﻿" + dataCsv(ctx)], { type: "text/csv;charset=utf-8" }), base + "_data.csv");
        toast("Plotting data exported as CSV (full precision).");
      } else if (format === "json") {
        downloadBlob(new Blob([JSON.stringify(settingsObject(ctx), null, 2)], { type: "application/json" }), base + "_settings.json");
        toast("Graph settings exported as JSON.");
      }
    } catch (err) {
      toast("Export failed: " + (err && err.message ? err.message : err), true);
    }
  }

  function importSettings(inst, obj) {
    var ctx = inst.ctx();
    if (!isObj(obj)) throw new Error("Not a JSON object.");
    if (obj.schema === SCHEMA + "-format") { applyFormat(inst.style, obj, ctx); return "formatting"; }
    if (obj.schema !== SCHEMA || !isObj(obj.style)) throw new Error("This file is not a Group 5 graph settings file.");
    var src = clone(obj.style);
    if (obj.graph_kind === inst.kind) {
      var cur = inst.seriesKeys();
      var spare = Object.keys(src.series || {}).filter(function (k) { return cur.indexOf(k) < 0; });
      cur.forEach(function (k) { if (!(src.series || {})[k] && spare.length) { src.series[k] = src.series[spare.shift()]; } });
      inst.style = sanitizeStyle(ctx, src);
      return "all settings";
    }
    var srcSeries = isObj(src.series) ? Object.keys(src.series).map(function (k) { return src.series[k]; }) : [];
    applyFormat(inst.style, { preset: src.preset, appearance: src.appearance, text: src.text && Object.assign({}, src.text, { title: undefined, subtitle: undefined, xLabel: undefined, yLabel: undefined }),
      legend: src.legend && Object.assign({}, src.legend, { title: undefined, order: undefined }), axes: src.axes, quantiles: src.quantiles, series: srcSeries }, ctx);
    return "formatting (different graph type)";
  }

  /* ------------------------------------------------------------------------
   * Customization drawer (one shared, collapsible side panel)
   * ---------------------------------------------------------------------- */
  var TABS = [["series", "Data Series"], ["text", "Title & Labels"], ["axes", "Axes"], ["legend", "Legend"], ["appearance", "Appearance"],
    ["quantiles", "Quantiles"], ["annotations", "Annotations"], ["export", "Export"], ["presets", "Presets"]];
  // Tabs shown without "Advanced options"; the rest appears when the option is ticked
  var SIMPLE_TABS = ["series", "text", "legend", "export"];
  if (typeof PREFS.drawerAdvanced !== "boolean") PREFS.drawerAdvanced = false;

  function getPath(obj, path) { return path.reduce(function (o, k) { return o == null ? undefined : o[k]; }, obj); }
  function setPath(obj, path, val) { var o = obj; for (var i = 0; i < path.length - 1; i++) { if (o[path[i]] == null) o[path[i]] = {}; o = o[path[i]]; } o[path[path.length - 1]] = val; }
  function toHex6(c) { var h = String(c || ""); if (/^#[0-9a-f]{3}$/i.test(h)) return "#" + h[1] + h[1] + h[2] + h[2] + h[3] + h[3]; return isHex(h) ? h : "#000000"; }

  var Drawer = {
    el: null, inst: null, tab: "series", binds: [], lastText: null, needsRefresh: false, forcedTab: null, secState: {}, opener: null,
    ensure: function () {
      if (this.el) return;
      var el = document.createElement("aside");
      el.id = "g5g-drawer"; el.className = "g5g-drawer hidden"; el.setAttribute("aria-label", "Graph customization");
      el.innerHTML = '<div class="g5d-head"><div><div class="g5d-title">Edit Graph</div><div class="g5d-sub"></div></div><button type="button" class="g5d-x" data-act="close" title="Close (Esc)">&times;</button></div>' +
        '<label class="g5d-adv"><input type="checkbox" data-role="adv"> Advanced options <span class="g5d-hint">(axes, appearance, quantiles, annotations, presets)</span></label>' +
        '<nav class="g5d-tabs"></nav><div class="g5d-body"></div>';
      document.body.appendChild(el);
      this.el = el;
      var self = this;
      el.addEventListener("input", function (e) { self.onInput(e, false); });
      el.addEventListener("change", function (e) {
        if (e.target.matches('[data-role="adv"]')) {
          PREFS.drawerAdvanced = e.target.checked; lsSet(LS_PREFS, PREFS);
          self.forcedTab = null;
          if (!self.tabAvailable(self.tab)) self.tab = "series";
          self.render();
          return;
        }
        self.onInput(e, true);
      });
      // Remember which collapsible sections are open, so re-rendering keeps them as they are
      el.addEventListener("toggle", function (e) {
        var k = e.target && e.target.getAttribute && e.target.getAttribute("data-sec");
        if (k) self.secState[k] = e.target.open;
      }, true);
      el.addEventListener("click", function (e) { var b = e.target.closest("[data-act]"); if (b && el.contains(b)) self.act(b.getAttribute("data-act"), b.getAttribute("data-arg"), b); });
      el.addEventListener("focusin", function (e) { if (e.target.matches('input[type="text"][data-b]')) self.lastText = e.target; });
    },
    open: function (inst, tab, force) {
      this.ensure();
      this.inst = inst;
      this.tab = tab || this.tab || "series";
      if (force) this.forcedTab = this.tab;
      if (!this.tabAvailable(this.tab)) this.tab = "series";
      this.el.classList.remove("hidden");
      document.body.classList.add("g5g-drawer-open");
      registry.forEach(function (g) { g.root.classList.toggle("g5g-editing", g === inst); });
      this.render();
    },
    close: function () {
      if (!this.el) return;
      this.el.classList.add("hidden");
      document.body.classList.remove("g5g-drawer-open");
      registry.forEach(function (g) { g.root.classList.remove("g5g-editing"); });
      this.inst = null;
      this.forcedTab = null;
    },
    tabAvailable: function (t) {
      if (!this.inst) return false;
      if (t === "quantiles" && !(KIND_INFO[this.inst.kind].quantiles || this.inst.kind === "quantcmp")) return false;
      if (!TABS.some(function (x) { return x[0] === t; })) return false;
      return PREFS.drawerAdvanced || SIMPLE_TABS.indexOf(t) >= 0 || t === this.forcedTab;
    },
    bind: function (path, type, extra) { this.binds.push(Object.assign({ path: path, type: type }, extra || {})); return this.binds.length - 1; },
    render: function () {
      var inst = this.inst;
      if (!inst || !this.el) return;
      this.binds = [];
      var self = this;
      var ctx = inst.ctx();
      this.el.querySelector(".g5d-sub").textContent = graphTitle(ctx) + " · " + KIND_INFO[inst.kind].label;
      this.el.querySelector('[data-role="adv"]').checked = !!PREFS.drawerAdvanced;
      this.el.querySelector(".g5d-tabs").innerHTML = TABS.filter(function (t) { return self.tabAvailable(t[0]); }).map(function (t) {
        return '<button type="button" data-act="tab" data-arg="' + t[0] + '" class="' + (t[0] === self.tab ? "is-on" : "") + '">' + t[1] + "</button>";
      }).join("");
      this.needsRefresh = false;
      var body = this.el.querySelector(".g5d-body");
      var scroll = body.scrollTop;
      // Keep keyboard focus (and caret) in the field being edited when the panel refreshes
      var ae = document.activeElement, keepB = null, selS = null, selE = null;
      if (ae && body.contains(ae) && ae.hasAttribute("data-b")) {
        keepB = ae.getAttribute("data-b") + "|" + ae.type;
        try { selS = ae.selectionStart; selE = ae.selectionEnd; } catch (_e) { selS = null; }
      }
      var html = "";
      try { html = this["tab_" + this.tab](ctx); } catch (err) { html = '<p class="g5g-err">' + esc(err.message) + "</p>"; }
      var reset = { series: "series", text: "text", axes: "axes", legend: "legend", appearance: "appearance", quantiles: "quantiles", annotations: "annotations", export: "export" }[this.tab];
      if (reset) html += '<div class="g5d-foot"><button type="button" class="g5g-btn" data-act="reset-cat" data-arg="' + reset + '">Reset ' + esc(TABS.filter(function (t) { return t[0] === self.tab; })[0][1]) + " settings</button></div>";
      body.innerHTML = html;
      body.scrollTop = scroll;
      if (keepB) {
        var parts = keepB.split("|");
        var el2 = Array.prototype.filter.call(body.querySelectorAll('[data-b="' + parts[0] + '"]'), function (x) { return x.type === parts[1]; })[0];
        if (el2) { el2.focus({ preventScroll: true }); try { if (selS !== null) el2.setSelectionRange(selS, selE); } catch (_e) { /* not a text field */ } }
      }
    },
    /* --- control builders --- */
    row: function (label, ctl, hint) { return '<div class="g5d-row"><label>' + label + '</label><div class="g5d-ctl">' + ctl + "</div>" + (hint ? '<div class="g5d-hint">' + hint + "</div>" : "") + "</div>"; },
    text: function (path, val, ph, type) { var b = this.bind(path, type || "str"); return '<input type="text" data-b="' + b + '" value="' + esc(val == null ? "" : val) + '" placeholder="' + esc(ph || "") + '">'; },
    numIn: function (path, val, min, max, step, type) { var b = this.bind(path, type || "num", { min: min, max: max }); return '<input type="number" data-b="' + b + '" value="' + esc(val) + '" min="' + min + '" max="' + max + '" step="' + (step || 1) + '">'; },
    range: function (path, val, min, max, step) { var b = this.bind(path, "num", { min: min, max: max }); return '<input type="range" data-b="' + b + '" value="' + esc(val) + '" min="' + min + '" max="' + max + '" step="' + step + '"><output data-o="' + b + '">' + esc(val) + "</output>"; },
    color: function (path, val, extra) { var b = this.bind(path, "color", extra); var v = toHex6(val); return '<input type="color" data-b="' + b + '" value="' + v + '"><input type="text" class="g5d-hex" data-b="' + b + '" value="' + v + '" maxlength="7" spellcheck="false">'; },
    check: function (path, val, label, extra) { var b = this.bind(path, "bool", extra); return '<label class="g5d-chk"><input type="checkbox" data-b="' + b + '"' + (val ? " checked" : "") + "> " + (label || "") + "</label>"; },
    select: function (path, val, opts, type, extra) {
      var b = this.bind(path, type || "str", extra);
      return '<select data-b="' + b + '">' + opts.map(function (o) { return '<option value="' + esc(o[0]) + '"' + (String(o[0]) === String(val) ? " selected" : "") + ">" + esc(o[1]) + "</option>"; }).join("") + "</select>";
    },
    section: function (title, inner, open) {
      var key = this.tab + "|" + String(title).replace(/<[^>]+>/g, "").trim();
      var isOpen = key in this.secState ? this.secState[key] : open !== false;
      return '<details class="g5d-sec" data-sec="' + esc(key) + '"' + (isOpen ? " open" : "") + "><summary>" + title + "</summary>" + inner + "</details>";
    },

    onInput: function (e, isChange) {
      var t = e.target;
      if (!t.hasAttribute("data-b") || !this.inst) return;
      var b = this.binds[+t.getAttribute("data-b")];
      if (!b) return;
      if (b.type === "color" && t.type === "text" && !isChange && !isHex(t.value)) return;
      var v;
      switch (b.type) {
        case "bool": v = t.checked; break;
        case "num": v = num(t.value, NaN); if (!isFinite(v)) return; if (b.min !== undefined) v = clamp(v, b.min, b.max); break;
        case "color": if (!isHex(t.value)) { t.value = toHex6(getPath(this.inst.style, b.path)); return; } v = toHex6(t.value); break;
        case "strnull": v = t.value === "" ? null : t.value; break;
        case "numstr": v = t.value.trim(); if (v !== "" && !isFinite(num(v, NaN))) return; break;
        default: v = t.value;
      }
      setPath(this.inst.style, b.path, v);
      if (b.after) b.after(this.inst.style, v);
      var idx = t.getAttribute("data-b");
      this.el.querySelectorAll('[data-b="' + idx + '"]').forEach(function (o) { if (o !== t && o.type !== "checkbox") o.value = v; });
      var out = this.el.querySelector('output[data-o="' + idx + '"]');
      if (out) out.textContent = v;
      this.inst.styleChanged({ drawer: false });
      if (b.rerender && isChange) this.render();
      if (b.custom && isChange) this.inst.ensureCustomQuantiles();
    },

    /* --- tabs --- */
    tab_series: function (ctx) {
      var self = this, st = ctx.style, info = KIND_INFO[ctx.kind], h = "", multi = isMulti(ctx);
      if (info.barModes) h += this.row("Histogram display", this.select(["bars", "mode"], st.bars.mode, info.barModes, "str", { rerender: true }),
        "Cosmetic only: class boundaries, widths and values are unchanged.");
      if (multi) {
        var opts = [["", "None"]].concat(ctx.datasets.map(function (d) { return [d.key, seriesName(ctx, d)]; }));
        h += this.section("Multi-batch tools",
          this.row("Highlight batch", this.select(["highlight", "key"], st.highlight.key, opts)) +
          this.row("Opacity of other batches", this.range(["highlight", "dim"], st.highlight.dim, 0.02, 1, 0.02)) +
          this.row("Copy line & marker format of", '<select data-role="fmt-src">' + ctx.datasets.map(function (d) { return '<option value="' + esc(d.key) + '">' + esc(seriesName(ctx, d)) + "</option>"; }).join("") + '</select> <button type="button" class="g5g-btn" data-act="fmt-all">Apply to all batches</button>', "Copies widths, styles, sizes, symbols and opacity (not colours or names)."));
      }
      ctx.datasets.forEach(function (d, i) {
        var k = d.key, s = st.series[k], P = function (f) { return ["series", k, f]; };
        var inner = self.row("Name (legend)", self.text(P("name"), s.name, defaultSeriesName(ctx, d), "strnull")) +
          self.row("Visible", self.check(P("visible"), s.visible, "Show this series"));
        if (info.bars) {
          inner += self.row("Bar fill colour", self.color(P("color"), s.fillColor || s.color, { after: function (style) { style.series[k].fillColor = ""; } })) +
            self.row("Bar opacity", self.range(P("barOpacity"), s.barOpacity, 0.05, 1, 0.05)) +
            self.row("Bar border colour", self.color(P("barLineColor"), s.barLineColor)) +
            self.row("Bar border width", self.range(P("barLineWidth"), s.barLineWidth, 0, 5, 0.1));
        } else {
          inner += self.row("Line colour", self.color(P("color"), s.color)) +
            self.row("Line width", self.range(P("width"), s.width, 0.5, 10, 0.1)) +
            self.row("Line style", self.select(P("dash"), s.dash, DASHES)) +
            self.row("Opacity", self.range(P("opacity"), s.opacity, 0.05, 1, 0.05)) +
            self.row("Connecting line", self.check(P("showLines"), s.showLines, "Show")) +
            self.row("Markers", self.check(P("showMarkers"), s.showMarkers, "Show")) +
            self.row("Marker colour", self.color(P("markerColor"), s.markerColor || s.color) + ' <button type="button" class="g5g-mini" data-act="same-color" data-arg="' + esc(k) + '">= line</button>') +
            self.row("Marker size", self.range(P("markerSize"), s.markerSize, 1, 24, 0.5)) +
            self.row("Marker shape", self.select(P("symbol"), s.symbol, SYMBOLS)) +
            self.row("Marker border colour", self.color(P("markerLineColor"), s.markerLineColor || s.markerColor || s.color)) +
            self.row("Marker border width", self.range(P("markerLineWidth"), s.markerLineWidth, 0, 5, 0.1));
          if (ctx.kind === "q3") inner += self.row("x<sub>max</sub> closure", self.check(P("showExt"), s.showExt !== false, "Show dashed segment to the assumed upper boundary"));
        }
        inner += '<div class="g5d-actions"><button type="button" class="g5g-btn" data-act="reset-series" data-arg="' + esc(k) + '">Reset this series</button></div>';
        h += self.section('<span class="g5d-sw" style="background:' + esc(s.color) + '"></span>' + esc(seriesName(ctx, d)), inner, ctx.datasets.length <= 2 || i === 0);
      });
      return h;
    },
    charPalette: function () {
      return '<div class="g5d-chars">Insert: ' + SPECIAL_CHARS.map(function (c) { return '<button type="button" class="g5g-mini" data-act="ins" data-arg="' + esc(c) + '">' + esc(c.replace("<sub></sub>", "sub").replace("<sup></sup>", "sup")) + "</button>"; }).join("") +
        '<div class="g5d-hint">Click a text field first. &lt;sub&gt;…&lt;/sub&gt; and &lt;sup&gt;…&lt;/sup&gt; create sub-/superscripts, &lt;br&gt; a line break.</div></div>';
    },
    tab_text: function (ctx) {
      var st = ctx.style, tx = st.text, d = defaultTexts(ctx);
      var autoBtn = function (f) { return ' <button type="button" class="g5g-mini" data-act="auto-text" data-arg="' + f + '" title="Use automatic default">Auto</button>'; };
      var fx = d.x + (KIND_INFO[ctx.kind].x === "size" && st.axes.x.type === "log" ? " (log scale)" : "");
      return '<p class="g5d-hint">Tip: you can also click the title or an axis title directly in the graph and type.</p>' +
        this.charPalette() +
        this.section("Title",
          this.row("Show title", this.check(["text", "showTitle"], tx.showTitle, "Display title and subtitle")) +
          this.row("Title", this.text(["text", "title"], tx.title, d.title, "str") + autoBtn("title"), tx.title === null ? "Automatic default in use." : "") +
          this.row("Subtitle", this.text(["text", "subtitle"], tx.subtitle, d.subtitle || "optional", "str") + autoBtn("subtitle"))) +
        this.section("Axis labels",
          this.row("x-axis label", this.text(["text", "xLabel"], tx.xLabel, fx, "str") + autoBtn("xLabel")) +
          this.row("y-axis label", this.text(["text", "yLabel"], tx.yLabel, d.y, "str") + autoBtn("yLabel"))) +
        this.section("Text formatting (size, colour, font)",
          this.row("Title size", this.range(["text", "titleSize"], tx.titleSize, 8, 40, 0.5)) +
          this.row("Title colour", this.color(["text", "titleColor"], tx.titleColor)) +
          this.row("Title style", this.check(["text", "titleBold"], tx.titleBold, "Bold") + this.check(["text", "titleItalic"], tx.titleItalic, "Italic")) +
          this.row("Alignment", this.select(["text", "titleAlign"], tx.titleAlign, [["left", "Left"], ["center", "Centre"], ["right", "Right"]])) +
          this.row("Label size", this.range(["text", "labelSize"], tx.labelSize, 7, 32, 0.5)) +
          this.row("Label colour", this.color(["text", "labelColor"], tx.labelColor)) +
          this.row("Label style", this.check(["text", "labelBold"], tx.labelBold, "Bold") + this.check(["text", "labelItalic"], tx.labelItalic, "Italic")) +
          this.row("Font family", this.select(["text", "fontFamily"], tx.fontFamily, FONTS)), false);
    },
    tab_axes: function (ctx) {
      var self = this, st = ctx.style, info = KIND_INFO[ctx.kind], h = "";
      [["x", "x-axis"], ["y", "y-axis"]].forEach(function (w) {
        var k = w[0], a = st.axes[k], P = function (f) { return ["axes", k, f]; };
        var cat = a.type === "category";
        var isSize = k === "x" && info.x === "size";
        var unit = isSize ? " µm" : "";
        var inner = self.row("Show axis", self.check(P("show"), a.show, "Visible"));
        if (!cat && !(k === "x" && ctx.kind === "flow")) {
          inner += self.row("Scale", self.select(P("type"), a.type, [["log", "Logarithmic"], ["linear", "Linear"]], "str", { rerender: true }),
            isSize ? "Visual only: switching the scale never changes the interpolation method, the D-values or the data." + (ctx.kind !== "q3" ? " q₃ stays a density per µm." : "") : "");
          inner += self.row("Range", self.check(P("auto"), a.auto, "Automatic (application default)", { rerender: true }));
          if (!a.auto) inner += self.row("Minimum" + unit, self.text(P("min"), a.min, "", "numstr")) + self.row("Maximum" + unit, self.text(P("max"), a.max, "", "numstr"));
          inner += '<div class="g5d-actions"><button type="button" class="g5g-btn" data-act="zoom-to-range" data-arg="' + k + '">Use current zoom as manual range</button></div>';
        } else if (k === "x" && ctx.kind === "flow") {
          inner += '<p class="g5d-hint">Each flowability parameter has its own value axis; ranges are set automatically per parameter.</p>';
        }
        inner += self.row("Major gridlines", self.check(P("grid"), a.grid, "Show")) +
          (cat ? "" : self.row("Minor gridlines", self.check(P("minorGrid"), a.minorGrid, "Show")));
        var more = self.row("Tick marks", self.select(P("ticks"), a.ticks, [["outside", "Outside"], ["inside", "Inside"], ["none", "None"]]));
        if (!cat) {
          more += self.row("Tick length", self.range(P("tickLen"), a.tickLen, 0, 15, 1)) +
            self.row("Minor ticks", self.check(P("minorTicks"), a.minorTicks, "Show")) +
            self.row("Tick interval", self.text(P("dtick"), a.dtick, a.type === "log" ? "auto (e.g. 1 = per decade, D1, D2)" : "auto (e.g. 10)", "str")) +
            self.row("Decimals", self.select(P("decimals"), a.decimals, [["", "Auto"], ["0", "0"], ["1", "1"], ["2", "2"], ["3", "3"], ["4", "4"]])) +
            self.row("Scientific notation", self.check(P("sci"), a.sci, "e.g. 1.0e+3"));
        }
        more += self.row("Tick label size", self.range(P("tickSize"), a.tickSize, 6, 28, 0.5)) +
          self.row("Tick label colour", self.color(P("tickColor"), a.tickColor)) +
          self.row("Tick label rotation", self.select(P("tickAngle"), a.tickAngle, [["", "Auto"], ["0", "0°"], ["-30", "−30°"], ["-45", "−45°"], ["-60", "−60°"], ["-90", "−90°"], ["30", "30°"], ["45", "45°"], ["90", "90°"]])) +
          self.row("Axis line colour", self.color(P("lineColor"), a.lineColor)) +
          self.row("Axis line width", self.range(P("lineWidth"), a.lineWidth, 0.5, 6, 0.1)) +
          self.row("Frame", self.check(P("box"), a.box, "Mirror axis line on the opposite side (box)"));
        inner += self.section("More " + w[1] + " options (ticks, numbers, line)", more, false);
        h += self.section(w[1] + (cat ? " (categories)" : ""), inner, true);
      });
      return h;
    },
    tab_legend: function (ctx) {
      var self = this, st = ctx.style, lg = st.legend;
      var keys = ctx.datasets.map(function (d) { return d.key; });
      var order = (lg.order || []).filter(function (k) { return keys.indexOf(k) >= 0; });
      keys.forEach(function (k) { if (order.indexOf(k) < 0) order.push(k); });
      var list = order.map(function (k, i) {
        var d = ctx.datasets.filter(function (z) { return z.key === k; })[0];
        var s = st.series[k];
        return '<div class="g5d-lgrow"><span class="g5d-sw" style="background:' + esc(s.color) + '"></span>' + self.text(["series", k, "name"], s.name, defaultSeriesName(ctx, d), "strnull") +
          self.check(["series", k, "visible"], s.visible, "") +
          '<button type="button" class="g5g-mini" data-act="lg-move" data-arg="' + i + ':-1" ' + (i === 0 ? "disabled" : "") + ">&uarr;</button>" +
          '<button type="button" class="g5g-mini" data-act="lg-move" data-arg="' + i + ':1" ' + (i === order.length - 1 ? "disabled" : "") + ">&darr;</button></div>";
      }).join("");
      return this.section("Legend",
        this.row("Show legend", this.check(["legend", "show"], lg.show, "Visible")) +
        this.row("Legend title", this.text(["legend", "title"], lg.title, "optional")) +
        this.row("Position", this.select(["legend", "position"], lg.position, [["top-left", "Top left"], ["top-center", "Top centre"], ["top-right", "Top right"], ["middle-left", "Middle left"], ["middle-right", "Middle right"], ["bottom-left", "Bottom left"], ["bottom-center", "Bottom centre"], ["bottom-right", "Bottom right"]])) +
        this.row("Placement", this.check(["legend", "inside"], lg.inside, "Inside the plot area")) +
        this.row("Orientation", this.select(["legend", "orientation"], lg.orientation, [["v", "Vertical"], ["h", "Horizontal"]]))) +
        this.section("Entries (name, visibility, order)", list + '<p class="g5d-hint">In the graph: click a legend symbol to hide/show a series, double-click to show only that series. Click the name to rename it.</p>') +
        this.section("Legend styling",
        this.row("Font size", this.range(["legend", "fontSize"], lg.fontSize, 6, 28, 0.5)) +
        this.row("Font colour", this.color(["legend", "fontColor"], lg.fontColor)) +
        this.row("Background", this.color(["legend", "bg"], lg.bg)) +
        this.row("Background opacity", this.range(["legend", "bgOpacity"], lg.bgOpacity, 0, 1, 0.05)) +
        this.row("Border colour", this.color(["legend", "border"], lg.border)) +
        this.row("Border width", this.range(["legend", "borderWidth"], lg.borderWidth, 0, 5, 0.5)), false);
    },
    tab_appearance: function (ctx) {
      var ap = ctx.style.appearance;
      return this.section("Colours & grid",
        this.row("Graph background", this.color(["appearance", "paperBg"], ap.paperBg)) +
        this.row("Plot area background", this.color(["appearance", "plotBg"], ap.plotBg)) +
        this.row("Gridline colour", this.color(["appearance", "gridColor"], ap.gridColor)) +
        this.row("Gridline width", this.range(["appearance", "gridWidth"], ap.gridWidth, 0.2, 4, 0.1)) +
        this.row("Gridline opacity", this.range(["appearance", "gridOpacity"], ap.gridOpacity, 0, 1, 0.05)) +
        this.row("Gridline style", this.select(["appearance", "gridDash"], ap.gridDash, DASHES))) +
        this.section("Size & margins",
          this.row("Width [px]", this.numIn(["appearance", "width"], ap.width, 0, 4000, 10), "0 = fit to the window (responsive)") +
          this.row("Height [px]", this.numIn(["appearance", "height"], ap.height, 200, 3000, 10)) +
          this.row("Aspect ratio", this.select(["appearance", "aspect"], ap.aspect, [[0, "Free (use height)"], [1, "1 : 1"], [1.3333, "4 : 3"], [1.5, "3 : 2"], [1.7778, "16 : 9"], [2, "2 : 1"]], "num")) +
          this.row("Margin left", this.numIn(["appearance", "marginL"], ap.marginL, 0, 400, 2)) +
          this.row("Margin right", this.numIn(["appearance", "marginR"], ap.marginR, 0, 400, 2)) +
          this.row("Margin top", this.numIn(["appearance", "marginT"], ap.marginT, 0, 400, 2)) +
          this.row("Margin bottom", this.numIn(["appearance", "marginB"], ap.marginB, 0, 400, 2)), false) +
        this.section("Overall font",
          this.row("Font family", this.select(["appearance", "fontFamily"], ap.fontFamily, FONTS)) +
          this.row("Font size", this.range(["appearance", "fontSize"], ap.fontSize, 7, 28, 0.5)) +
          this.row("Font colour", this.color(["appearance", "fontColor"], ap.fontColor)) +
          '<p class="g5d-hint">The plot-area border (box) is set per axis in the Axes tab.</p>', false);
    },
    tab_quantiles: function (ctx) {
      var self = this, st = ctx.style, Q = st.quantiles, multi = isMulti(ctx);
      if (ctx.kind === "quantcmp") {
        return this.section("Shown quantiles", this.row("Quantiles", this.check(["quantiles", "D10"], Q.D10, "D10") + this.check(["quantiles", "D50"], Q.D50, "D50") + this.check(["quantiles", "D90"], Q.D90, "D90")) +
          (refInfo(ctx) ? this.row("Reference batch", this.check(["quantiles", "refDelta"], Q.refDelta, "Show ΔD50 labels")) +
            this.row("Label decimals", this.select(["quantiles", "labelDecimals"], Q.labelDecimals, [[0, "0"], [1, "1"], [2, "2"], [3, "3"]], "num")) : ""));
      }
      var h = this.section("Characteristic quantiles",
        this.row("Show", this.check(["quantiles", "D10"], Q.D10, "D10") + this.check(["quantiles", "D50"], Q.D50, "D50") + this.check(["quantiles", "D90"], Q.D90, "D90")) +
        this.row("Marker style", this.select(["quantiles", "style"], Q.style, ctx.kind === "q3" ? [["lines", "Vertical lines"], ["points", "Points on the curve"], ["both", "Lines + points"]] : [["lines", "Vertical lines"], ["points", "Markers on the axis only"], ["both", "Lines + axis markers"]])) +
        (ctx.kind === "q3" ? this.row("Reference lines", this.check(["quantiles", "hLines"], Q.hLines, "Horizontal lines at the quantile percentages")) + this.row("Reference line colour", this.color(["quantiles", "hLineColor"], Q.hLineColor)) : "") +
        (multi ? "" : this.row("Marker colour", this.color(["quantiles", "color"], Q.color))) +
        this.row("Line width", this.range(["quantiles", "width"], Q.width, 0.3, 6, 0.1)) +
        this.row("Line style", this.select(["quantiles", "dash"], Q.dash, DASHES))) +
        this.section("Value labels",
          this.row("Labels", this.check(["quantiles", "labels"], Q.labels, "Show value labels")) +
          this.row("Label size", this.range(["quantiles", "labelSize"], Q.labelSize, 6, 24, 0.5)) +
          this.row("Label decimals", this.select(["quantiles", "labelDecimals"], Q.labelDecimals, [[0, "0"], [1, "1"], [2, "2"], [3, "3"]], "num")) +
          this.row("Vertical position", this.select(["quantiles", "labelPos"], Q.labelPos, [["top", "Top"], ["middle", "Middle"], ["bottom", "Bottom"]])) +
          this.row("Side of the line", this.select(["quantiles", "labelSide"], Q.labelSide, [["right", "Right"], ["left", "Left"]])) +
          '<div class="g5d-actions"><button type="button" class="g5g-btn" data-act="reset-labels">Reset dragged label positions</button></div>' +
          '<p class="g5d-hint">Labels can be dragged directly in the graph.</p>') +
        this.section("Custom percentiles (e.g. D25, D75, D95)",
          this.row("Percentiles [%]", '<input type="text" data-role="custom-q" value="' + esc((Q.custom || []).map(fmtQ).join(", ")) + '" placeholder="e.g. 25, 75, 95"> <button type="button" class="g5g-btn" data-act="custom-q">Apply</button>',
            "Computed in Python with the existing interpolate_quantile() and each dataset's interpolation mode. Values outside the data range are rejected, not extrapolated."));
      if (multi) {
        var rows = ctx.datasets.map(function (d) {
          var qs = Q.series[d.key] || (Q.series[d.key] = { show: true, color: "", dash: "" });
          return '<div class="g5d-lgrow"><span class="g5d-sw" style="background:' + esc(st.series[d.key].color) + '"></span><span class="g5d-lgname">' + esc(seriesName(ctx, d)) + "</span>" +
            self.check(["quantiles", "series", d.key, "show"], qs.show !== false, "show") +
            self.color(["quantiles", "series", d.key, "color"], qs.color || st.series[d.key].color) +
            self.select(["quantiles", "series", d.key, "dash"], qs.dash, [["", "default"]].concat(DASHES)) + "</div>";
        }).join("");
        h += this.section("Per batch", rows + '<p class="g5d-hint">By default quantile markers use the batch colour.</p>');
      }
      return h;
    },
    tab_annotations: function (ctx) {
      var self = this, st = ctx.style, cat = KIND_INFO[ctx.kind].x !== "size";
      var types = [["text", "Text label"], ["arrow", "Arrow with text (points to x, y)"], ["hline", "Horizontal reference line (y)"]];
      if (!cat) types = types.concat([["vline", "Vertical reference line (x)"], ["point", "Highlight point (x, y)"], ["xrange", "Highlight particle-size range (x … x2)"], ["region", "Shaded target region (x … x2, y … y2)"]]);
      var h = this.section("Add annotation",
        this.row("Type", '<select data-role="an-type">' + types.map(function (t) { return '<option value="' + t[0] + '">' + t[1] + "</option>"; }).join("") + "</select>") +
        this.row("Text", '<input type="text" data-role="an-text" placeholder="optional label">') +
        this.row("x / y", '<input type="text" data-role="an-x" placeholder="x (µm)" class="g5d-half"><input type="text" data-role="an-y" placeholder="y" class="g5d-half">') +
        this.row("x2 / y2", '<input type="text" data-role="an-x2" placeholder="x2 (µm)" class="g5d-half"><input type="text" data-role="an-y2" placeholder="y2" class="g5d-half">', "Coordinates in data units (µm, %, %/µm). For range/region types x … x2 (and y … y2).") +
        this.row("Colour", '<input type="color" data-role="an-color" value="#c0392b">') +
        '<div class="g5d-actions"><button type="button" class="g5g-btn g5g-btn-main" data-act="an-add">Add</button><button type="button" class="g5g-btn" data-act="an-frompin">Fill x/y from last pinned point</button></div>' +
        '<p class="g5d-hint">Annotations are drawings on top of the graph; they never change the dataset. Text and arrows can be dragged; lines, ranges and regions can be clicked and dragged.</p>');
      if (st.annotations.length) {
        var list = st.annotations.map(function (a, i) {
          var P = function (f) { return ["annotations", i, f]; };
          var coords = "";
          if (a.type !== "hline") coords += self.text(P("x"), fin(a.x) ? a.x : "", "x", "numstr2");
          if (a.type !== "vline" && a.type !== "xrange") coords += self.text(P("y"), fin(a.y) ? a.y : "", "y", "numstr2");
          if (a.type === "xrange" || a.type === "region") coords += self.text(P("x2"), fin(a.x2) ? a.x2 : "", "x2", "numstr2");
          if (a.type === "region") coords += self.text(P("y2"), fin(a.y2) ? a.y2 : "", "y2", "numstr2");
          return self.section(esc(a.type) + (a.text ? ": " + esc(a.text.slice(0, 30)) : ""),
            self.row("Text", self.text(P("text"), a.text, "")) +
            self.row("Coordinates", '<div class="g5d-coords">' + coords + "</div>") +
            self.row("Colour", self.color(P("color"), a.color)) +
            (a.type === "text" || a.type === "arrow" || a.text ? self.row("Font size", self.range(P("fontSize"), a.fontSize, 6, 40, 0.5)) : "") +
            (a.type !== "text" ? self.row("Line width", self.range(P("width"), a.width, 0.2, 10, 0.1)) : "") +
            (a.type === "hline" || a.type === "vline" ? self.row("Line style", self.select(P("dash"), a.dash, DASHES)) : "") +
            self.row("Opacity", self.range(P("opacity"), a.opacity, 0.02, 1, 0.02)) +
            '<div class="g5d-actions"><button type="button" class="g5g-btn" data-act="an-del" data-arg="' + i + '">Delete</button></div>', false);
        }).join("");
        h += '<div class="g5d-subhead">Existing annotations (' + st.annotations.length + ') <button type="button" class="g5g-mini" data-act="an-clear">Delete all</button></div>' + list;
      }
      return h;
    },
    tab_export: function (ctx) {
      var ex = ctx.style.export, dims = exportDims(ex);
      var dpiOpts = [[72, "72 dpi (screen)"], [150, "150 dpi"], [300, "300 dpi (print)"], [600, "600 dpi (publication)"], [1200, "1200 dpi"]];
      if (!dpiOpts.some(function (o) { return o[0] === ex.dpi; })) dpiOpts.push([ex.dpi, ex.dpi + " dpi"]);
      var pdfNote = G.caps.pdf_vector ? "PDF is created as vector graphics (cairosvg/svglib available)." : "Vector PDF converter not installed – PDF falls back to a high-resolution raster at the chosen dpi (pip install cairosvg for vector PDF).";
      return this.section("File",
        this.row("File name", this.text(["export", "filename"], ex.filename, safeName(graphTitle(ctx)))) +
        this.row("Format", this.select(["export", "format"], ex.format, [["png", "PNG (raster)"], ["svg", "SVG (editable vector)"], ["pdf", "PDF"], ["html", "Standalone interactive HTML"], ["csv", "CSV – plotting data"], ["json", "JSON – graph settings"]]))) +
        this.section("Size & resolution",
          this.row("Unit", this.select(["export", "unit"], ex.unit, [["cm", "cm"], ["in", "inch"], ["px", "pixels"]], "str", { rerender: true })) +
          this.row("Width", this.numIn(["export", "width"], ex.width, 1, ex.unit === "px" ? 16000 : 60, ex.unit === "px" ? 10 : 0.1, "num"), "", "") +
          this.row("Height", this.numIn(["export", "height"], ex.height, 1, ex.unit === "px" ? 16000 : 60, ex.unit === "px" ? 10 : 0.1, "num")) +
          this.row("Resolution", this.select(["export", "dpi"], ex.dpi, dpiOpts, "num", { rerender: true })) +
          '<p class="g5d-hint" data-role="dims">PNG output: ' + dims.pxW + " × " + dims.pxH + " px" + (ex.unit !== "px" ? " (" + (dims.inW * 2.54).toFixed(1) + " × " + (dims.inH * 2.54).toFixed(1) + " cm at " + dims.dpi + " dpi)" : "") + "</p>") +
        this.section("Content",
          this.row("Background", this.check(["export", "transparent"], ex.transparent, "Transparent (PNG/SVG)")) +
          this.row("Include", this.check(["export", "title"], ex.title, "Title") + this.check(["export", "legend"], ex.legend, "Legend") + this.check(["export", "annotations"], ex.annotations, "Annotations")) +
          this.row("View", this.select(["export", "view"], ex.view, [["current", "Current zoomed view"], ["full", "Complete graph (default ranges)"]]))) +
        '<div class="g5d-actions g5d-export"><button type="button" class="g5g-btn g5g-btn-main" data-act="do-export">Export</button>' +
        ["png", "svg", "pdf", "html", "csv", "json"].map(function (f) { return '<button type="button" class="g5g-btn" data-act="do-export" data-arg="' + f + '">' + f.toUpperCase() + "</button>"; }).join("") + "</div>" +
        '<p class="g5d-hint">' + esc(pdfNote) + " Exports always reflect the current customized appearance.</p>";
    },
    tab_presets: function (ctx) {
      var up = userPresets(), names = Object.keys(up);
      var builtin = Object.keys(PRESETS).map(function (k) {
        return '<button type="button" class="g5g-btn' + (ctx.style.preset === k ? " is-on" : "") + '" data-act="preset" data-arg="' + k + '">' + esc(PRESETS[k].label) + "</button>";
      }).join("");
      var users = names.length ? names.map(function (n) {
        return '<div class="g5d-lgrow"><span class="g5d-lgname">' + esc(n) + '</span><button type="button" class="g5g-mini" data-act="upreset" data-arg="' + esc(n) + '">Apply</button><button type="button" class="g5g-mini" data-act="upreset-del" data-arg="' + esc(n) + '">Delete</button></div>';
      }).join("") : '<p class="g5d-hint">No saved styles yet.</p>';
      var clip = lsGet(LS_CLIP, null);
      return this.section("Built-in presets", '<div class="g5d-btns">' + builtin + '</div><p class="g5d-hint">A preset changes formatting only (colours, fonts, lines, grid). Titles, names, ranges and annotations are kept, and every value stays editable afterwards.</p>') +
        this.section("Saved styles (this browser)", users +
          '<div class="g5d-actions"><input type="text" data-role="preset-name" placeholder="Name of new style"><button type="button" class="g5g-btn" data-act="save-preset">Save current style</button></div>') +
        this.section("Copy & apply formatting",
          '<div class="g5d-actions"><button type="button" class="g5g-btn" data-act="fmt-copy">Copy formatting</button><button type="button" class="g5g-btn" data-act="fmt-paste"' + (clip ? "" : " disabled") + '>Paste formatting</button><button type="button" class="g5g-btn" data-act="fmt-apply-all">Apply this formatting to all open graphs</button></div>') +
        this.section("Settings files (JSON)",
          '<div class="g5d-actions"><button type="button" class="g5g-btn" data-act="do-export" data-arg="json">Export settings (JSON)</button><label class="g5g-btn">Import settings (JSON)<input type="file" accept=".json,application/json" data-role="import-json" hidden></label></div>') +
        this.section("Reset",
          '<div class="g5d-actions"><select data-role="reset-cat">' + [["series", "Data series"], ["text", "Title & labels"], ["axes", "Axes"], ["legend", "Legend"], ["appearance", "Appearance"], ["quantiles", "Quantiles"], ["annotations", "Annotations"], ["export", "Export settings"]].map(function (o) { return '<option value="' + o[0] + '">' + o[1] + "</option>"; }).join("") +
          '</select><button type="button" class="g5g-btn" data-act="reset-cat-sel">Reset category</button><button type="button" class="g5g-btn" data-act="reset-all">Reset everything</button></div>');
    },

    act: async function (a, arg, btn) {
      var inst = this.inst, self = this;
      if (a === "close") { this.close(); return; }
      if (!inst) return;
      var st = inst.style, ctx = inst.ctx();
      var q = function (role) { return self.el.querySelector('[data-role="' + role + '"]'); };
      switch (a) {
        case "tab": this.tab = arg; this.el.querySelector(".g5d-body").scrollTop = 0; this.render(); return;
        case "ins": {
          var t = this.lastText;
          if (!t || !this.el.contains(t)) { toast("Click into a text field first."); return; }
          var s0 = t.selectionStart || t.value.length, s1 = t.selectionEnd || s0;
          var ins = arg, caret = s0 + ins.length;
          if (ins === "<sub></sub>" || ins === "<sup></sup>") { var sel = t.value.slice(s0, s1); ins = ins.slice(0, 5) + sel + ins.slice(5); caret = s0 + 5 + sel.length; }
          t.value = t.value.slice(0, s0) + ins + t.value.slice(s1);
          t.focus(); t.setSelectionRange(caret, caret);
          t.dispatchEvent(new Event("input", { bubbles: true }));
          return;
        }
        case "auto-text": st.text[arg] = null; break;
        case "same-color": st.series[arg].markerColor = ""; st.series[arg].markerLineColor = st.series[arg].markerLineColor && isMulti(ctx) ? st.series[arg].markerLineColor : ""; break;
        case "reset-series": {
          var d = inst.datasets.filter(function (z) { return z.key === arg; })[0];
          var defs = sanitizeStyle(ctx, null);
          if (d) { var keepName = st.series[arg].name; st.series[arg] = clone(defs.series[arg]); st.series[arg].name = keepName; }
          break;
        }
        case "fmt-all": {
          var src = st.series[q("fmt-src").value];
          inst.seriesKeys().forEach(function (k) {
            var s = st.series[k];
            ["width", "dash", "opacity", "showLines", "showMarkers", "markerSize", "symbol", "markerLineWidth", "barOpacity", "barLineWidth"].forEach(function (f) { s[f] = src[f]; });
          });
          toast("Line and marker formatting applied to all batches.");
          break;
        }
        case "lg-move": {
          var keys = inst.seriesKeys();
          var order = (st.legend.order || []).filter(function (k) { return keys.indexOf(k) >= 0; });
          keys.forEach(function (k) { if (order.indexOf(k) < 0) order.push(k); });
          var p = arg.split(":"), i = +p[0], j = i + (+p[1]);
          if (j < 0 || j >= order.length) return;
          var tmp = order[i]; order[i] = order[j]; order[j] = tmp;
          st.legend.order = order;
          break;
        }
        case "zoom-to-range": {
          var fl = inst.plot._fullLayout, axk = arg === "x" ? "xaxis" : "yaxis";
          if (!fl || !fl[axk]) return;
          var r = fl[axk].range.slice();
          if (fl[axk].type === "log") r = [Math.pow(10, r[0]), Math.pow(10, r[1])];
          st.axes[arg].auto = false; st.axes[arg].min = String(+r[0].toPrecision(6)); st.axes[arg].max = String(+r[1].toPrecision(6));
          break;
        }
        case "reset-labels": st.quantiles.labelOffsets = {}; break;
        case "custom-q": {
          var vals = q("custom-q").value.split(/[,;\s]+/).filter(Boolean).map(function (v) { return num(v, NaN); });
          var bad = vals.filter(function (v) { return !(v > 0 && v < 100); });
          if (bad.length) { toast("Percentiles must be between 0 and 100 (exclusive).", true); return; }
          st.quantiles.custom = Array.from(new Set(vals)).slice(0, 12);
          inst.styleChanged({ drawer: true });
          await inst.ensureCustomQuantiles();
          this.render();
          return;
        }
        case "an-add": {
          var type = q("an-type").value;
          var a0 = sanitizeAnnotation({ type: type, text: q("an-text").value, x: num(q("an-x").value, null), y: num(q("an-y").value, null), x2: num(q("an-x2").value, null), y2: num(q("an-y2").value, null), color: q("an-color").value, width: type === "point" ? 2.5 : 1.5 });
          var need = { text: ["x", "y"], arrow: ["x", "y"], hline: ["y"], vline: ["x"], point: ["x", "y"], xrange: ["x", "x2"], region: ["x", "x2", "y", "y2"] }[type];
          var miss = need.filter(function (f) { return !fin(a0[f]); });
          if (miss.length) { toast("Please enter: " + miss.join(", "), true); return; }
          if ((type === "text") && !a0.text) { toast("Please enter a text.", true); return; }
          st.annotations.push(a0);
          toast("Annotation added.");
          break;
        }
        case "an-frompin": {
          var last = inst.state.pins[inst.state.pins.length - 1];
          if (!last) { toast("No pinned point yet – click a point in the graph first.", true); return; }
          q("an-x").value = last.px; q("an-y").value = last.py;
          return;
        }
        case "an-del": st.annotations.splice(+arg, 1); break;
        case "an-clear": {
          inst.flushCommit();
          st.annotations = [];
          inst.styleChanged({ drawer: true }); inst.commit(); this.render();
          toast("All annotations deleted.", false, { label: "Undo", fn: function () { inst.undo(); } });
          return;
        }
        case "open-insp": inst.state.inspector = true; inst.inspEl.classList.remove("hidden"); inst.renderInspector(); inst.updateToolbar(); inst.root.scrollIntoView({ behavior: "smooth", block: "nearest" }); return;
        case "do-export": {
          btn.disabled = true;
          try { await exportGraph(inst, arg || st.export.format); } finally { btn.disabled = false; }
          return;
        }
        case "preset": applyPreset(st, arg, ctx); toast("Preset “" + PRESETS[arg].label + "” applied – all values remain editable."); break;
        case "upreset": applyFormat(st, userPresets()[arg], ctx); toast("Style “" + arg + "” applied."); break;
        case "upreset-del": { var ups = userPresets(); delete ups[arg]; lsSet(LS_PRESETS, ups); this.render(); return; }
        case "save-preset": {
          var nm = (q("preset-name").value || "").trim();
          if (!nm) { toast("Enter a name for the style.", true); return; }
          savePreset(nm, extractFormat(st, ctx)); toast("Style “" + nm + "” saved."); this.render(); return;
        }
        case "fmt-copy": lsSet(LS_CLIP, extractFormat(st, ctx)); toast("Formatting copied – open another graph and choose “Paste formatting”."); this.render(); return;
        case "fmt-paste": { var c = lsGet(LS_CLIP, null); if (!c) return; applyFormat(st, c, ctx); toast("Formatting pasted."); break; }
        case "fmt-apply-all": {
          var f = extractFormat(st, ctx), n = 0;
          registry.forEach(function (g) { if (g === inst || !g.root.isConnected) return; applyFormat(g.style, f, g.ctx()); g.styleChanged(); n++; });
          toast("Formatting applied to " + n + " other open graph(s).");
          return;
        }
        case "reset-cat": inst.resetUndoable(arg, "Settings of this tab reset."); return;
        case "reset-cat-sel": inst.resetUndoable(q("reset-cat").value, "Category reset."); return;
        case "reset-all": inst.resetUndoable(null, "All settings of this graph reset."); return;
        default: return;
      }
      inst.styleChanged({ drawer: true });
      this.render();
    }
  };
  // Import of settings files is handled through the hidden file input in the Presets tab
  document.addEventListener("change", function (e) {
    var t = e.target;
    if (!t.matches || !t.matches('input[data-role="import-json"]') || !Drawer.inst) return;
    var file = t.files && t.files[0];
    t.value = "";
    if (!file) return;
    var reader = new FileReader();
    reader.onload = function () {
      try {
        var what = importSettings(Drawer.inst, JSON.parse(String(reader.result || "")));
        Drawer.inst.styleChanged({ drawer: true });
        Drawer.inst.ensureCustomQuantiles();
        Drawer.render();
        toast("Imported " + what + ".");
      } catch (err) { toast("Import failed: " + err.message, true); }
    };
    reader.readAsText(file);
  });
  // annotation coordinate fields accept empty input (= keep) or numbers
  var _origOnInput = Drawer.onInput;
  Drawer.onInput = function (e, isChange) {
    var t = e.target;
    if (t.hasAttribute && t.hasAttribute("data-b")) {
      var b = this.binds[+t.getAttribute("data-b")];
      if (b && b.type === "numstr2") {
        var v = num(t.value, NaN);
        if (!isFinite(v)) return;
        setPath(this.inst.style, b.path, v);
        this.inst.styleChanged({ drawer: false });
        return;
      }
    }
    return _origOnInput.call(this, e, isChange);
  };
  G.Drawer = Drawer;

  /* ------------------------------------------------------------------------
   * Public API
   * ---------------------------------------------------------------------- */
  function cleanup() { registry.forEach(function (g) { if (!g.root.isConnected) g.destroy(); }); }

  G.mount = function (slot, spec) {
    if (!G.available() || !slot || !spec) return null;
    cleanup();
    var g = registry.get(spec.id);
    if (g && g.slot === slot && g.root.isConnected) { g.setData(spec); return g; }
    if (g) g.destroy();
    g = new Graph(slot, spec);
    registry.set(spec.id, g);
    return g;
  };
  G.unmountWithin = function (el) { registry.forEach(function (g) { if (!el || el.contains(g.root) || !g.root.isConnected) g.destroy(); }); };
  G.resizeWithin = function (el) { registry.forEach(function (g) { if (el.contains(g.root)) g.onResize(); }); };
  G.get = function (id) { return registry.get(id) || null; };
  G.count = function () { return registry.size; };

  // Renders customized PNG + SVG for each spec (stored settings, export size/dpi of each graph)
  G.renderCustomFiles = async function (specs, prefix) {
    prefix = prefix || "customized/";
    var files = [], settings = {}, errors = [];
    for (var i = 0; i < specs.length; i++) {
      var spec = specs[i];
      try {
        var inst = registry.get(spec.id), ctx;
        if (inst && inst.root.isConnected) ctx = inst.ctx();
        else {
          ctx = { id: spec.id, kind: spec.kind, datasets: spec.datasets, extra: spec.extra || null, state: null, qcache: new Map() };
          ctx.style = sanitizeStyle(ctx, STYLES[spec.id]);
          await fillCustomQuantiles(ctx);
        }
        var r = await renderImages(ctx, inst && inst.root.isConnected ? inst : null, true, true);
        var stem = prefix + (spec.file || safeName(spec.id));
        files.push({ name: stem + ".png", b64: b64FromBytes(r.png) });
        files.push({ name: stem + ".svg", text: r.svg });
        settings[spec.id] = ctx.style;
      } catch (err) { errors.push(spec.id + ": " + (err && err.message ? err.message : err)); }
    }
    files.push({ name: prefix + "graph_settings.json", text: JSON.stringify({ schema: SCHEMA + "-bundle", v: SCHEMA_VERSION, exported_at: new Date().toISOString(), graphs: settings }, null, 2) });
    files.push({ name: prefix + "README.txt", text: "Customized interactive graphs exported from the Group 5 Powder Characterization Tool.\r\n" +
      "PNG files carry their print resolution (pHYs). SVG files are editable vector graphics.\r\n" +
      "Each graph uses the size/resolution configured in its Export tab. graph_settings.json holds the appearance settings (no data).\r\n" +
      "The original Matplotlib report images are kept unchanged in the archive root.\r\n" });
    if (errors.length) toast("Some graphs could not be rendered: " + errors.join("; "), true);
    return files;
  };

  G.init = async function () {
    if (!G.available()) return;
    try {
      var r = await fetch("/api/capabilities");
      var c = await r.json();
      if (c && c.ok) G.caps = c;
    } catch (_e) { /* offline server unreachable: keep defaults */ }
  };

  G._internals = { sanitizeStyle: sanitizeStyle, applyPreset: applyPreset, extractFormat: extractFormat, applyFormat: applyFormat, exportDims: exportDims, pngSetDpi: pngSetDpi, dataCsv: dataCsv, registry: registry, STYLES: function () { return STYLES; } };
})();
"""
# <<< END EMBEDDED GRAPH ASSETS

EMBEDDED_WEB_ASSETS: dict[str, tuple[bytes, str]] = {
    "/": (HTML_INDEX.encode("utf-8"), "text/html; charset=utf-8"),
    "/style.css": (CSS_STYLES.encode("utf-8"), "text/css; charset=utf-8"),
    "/app.js": (JS_APP.encode("utf-8"), "application/javascript; charset=utf-8"),
    "/graphs.css": (CSS_GRAPHS.encode("utf-8"), "text/css; charset=utf-8"),
    "/graphs.js": (JS_GRAPHS.encode("utf-8"), "application/javascript; charset=utf-8"),
}


# =============================================================================
# RESPONSE FORMATTING & INPUT EXTRACTION HELPERS
# =============================================================================

def _require_key(inputs: dict, keys: tuple[str, ...], field_label: str):
    """
    Extracts the first present key from `keys` in `inputs`, raising a clear
    ValueError if none of the keys exist.
    """
    for key in keys:
        if key in inputs:
            return inputs[key]
    raise ValueError(f"Missing required input field: {field_label}.")


def _is_missing_or_nan(val) -> bool:
    """
    Returns True if a value is None, NaN, or +/-Inf.
    """
    if val is None:
        return True
    if isinstance(val, (float, np.floating)):
        return not math.isfinite(float(val))
    if isinstance(val, str):
        return val.strip().lower() in ("nan", "inf", "-inf", "none")
    try:
        fval = float(val)
        return not math.isfinite(fval)
    except (TypeError, ValueError):
        return False


def _format_num(val, decimals: int = 2, fallback: str = "N/A") -> str:
    """
    Formats a finite numeric value with fixed decimals, or returns `fallback`.
    """
    if _is_missing_or_nan(val):
        return fallback
    fval = float(val)
    if fval == 0.0:
        fval = 0.0
    return f"{fval:.{decimals}f}"


def _format_input_float(val: float) -> str:
    """
    Formats a validated float for editable table inputs with 12 significant
    digits so CSV round-trips do not lose measurement precision.
    """
    fval = float(val)
    if fval == 0.0:
        fval = 0.0
    return f"{fval:.12g}"


def _format_cell(val, col_name: str = "") -> str:
    """
    Converts any table cell value to a safe JSON string with no NaN/Inf values.
    Replaces missing SD entries with 'N/A (n=1)'.
    """
    col_lower = str(col_name).lower()
    if _is_missing_or_nan(val):
        if "sd" in col_lower or "std" in col_lower or "±" in col_lower:
            return "N/A (n=1)"
        return "N/A"
    if isinstance(val, (float, np.floating)):
        fval = float(val)
        decimals = 6 if "q3 [%/µm]" in col_lower else 4
        formatted = f"{fval:.{decimals}f}".rstrip("0").rstrip(".")
        return "0" if formatted in ("", "-0") else formatted
    return str(val)


def _format_mean_sd_pair(mean_val, sd_val, decimals: int = 2) -> str:
    """
    Formats paired Mean and SD values as 'Mean ± SD' or 'Mean ± N/A (n=1)' when
    SD is null/NaN (n = 1 sample).
    """
    if _is_missing_or_nan(mean_val):
        return "N/A"
    mean_str = _format_num(mean_val, decimals=decimals)
    if _is_missing_or_nan(sd_val):
        return f"{mean_str} ± N/A (n=1)"
    return f"{mean_str} ± {_format_num(sd_val, decimals=decimals)}"


def _table_from_dataframe(df: pd.DataFrame) -> tuple[list[str], list[list[str]]]:
    """
    Converts a pandas DataFrame into JSON-safe (headers, rows) string arrays.
    """
    if df is None or df.empty:
        return [], []
    headers = [str(col) for col in df.columns]
    records = df.to_dict(orient="records")
    rows = [[_format_cell(rec.get(h), h) for h in headers] for rec in records]
    return headers, rows


# =============================================================================
# API ROUTE ADAPTERS
# =============================================================================

def run_sieve(inputs: dict) -> dict:
    """
    API adapter for `/api/sieve`.
    Validates sieve rows, x_max_um, and interpolation mode, runs sieve analysis,
    renders Q3/q3 PNG plots as base64, and returns KPIs + summary table.
    """
    if "rows" not in inputs or not isinstance(inputs["rows"], list):
        raise ValueError("Missing or invalid 'rows': expected a list of [mesh_um, empty_g, full_g] rows.")
    if len(inputs["rows"]) < MIN_SIEVE_STAGES:
        raise ValueError(f"At least {MIN_SIEVE_STAGES} sieve rows (including pan at 0 µm) are required.")

    mesh_sizes: list[float] = []
    empty_weights: list[float] = []
    full_weights: list[float] = []

    for idx, row in enumerate(inputs["rows"]):
        if not isinstance(row, (list, tuple)) or len(row) != 3:
            raise ValueError(f"Row {idx + 1}: expected exactly 3 values [mesh_um, empty_g, full_g].")
        mesh_sizes.append(parse_finite_float(row[0], f"Row {idx + 1}, Mesh Size [µm]"))
        empty_weights.append(parse_finite_float(row[1], f"Row {idx + 1}, Empty Sieve [g]"))
        full_weights.append(parse_finite_float(row[2], f"Row {idx + 1}, Sieve + Residue [g]"))

    raw_xmax = inputs.get("x_max_um", inputs.get("x_max", DEFAULT_X_MAX_UM))
    if raw_xmax is None or (isinstance(raw_xmax, str) and not raw_xmax.strip()):
        x_max_um = DEFAULT_X_MAX_UM
    else:
        x_max_um = parse_finite_float(raw_xmax, "Upper Size Limit x_max [µm]")
    if x_max_um <= 0.0:
        raise ValueError(f"Upper Size Limit x_max must be > 0 µm (received {x_max_um}).")

    raw_mode = inputs.get("interp_mode", inputs.get("interpolation_mode", inputs.get("mode", "linear")))
    if not isinstance(raw_mode, str):
        raise ValueError("Interpolation mode must be a string ('linear' or 'log').")
    interp_mode = raw_mode.strip().lower()
    if interp_mode not in ("linear", "log"):
        raise ValueError(f"Invalid interpolation mode '{raw_mode}'. Expected 'linear' or 'log'.")

    df_sieve, metrics = analyze_sieve_data(
        mesh_sizes,
        empty_weights,
        full_weights,
        x_max_um=x_max_um,
        interpolation_mode=interp_mode,
    )

    fig_q3 = None
    fig_density = None
    try:
        fig_q3 = plot_q3_cumulative(df_sieve, metrics)
        chart_q3 = figure_to_base64_png(fig_q3)
        fig_q3 = None
        fig_density = plot_q3_density(df_sieve, metrics)
        chart_density = figure_to_base64_png(fig_density)
        fig_density = None
    finally:
        if fig_q3 is not None:
            plt.close(fig_q3)
        if fig_density is not None:
            plt.close(fig_density)

    table_header, table_rows = _table_from_dataframe(df_sieve)
    interp_note = metrics.get("interpolation_note")
    # Unrounded JSON plotting data for the interactive Plotly.js graphs (PNG charts kept as fallback)
    graph_dataset = build_sieve_graph_dataset(
        df_sieve, metrics, x_max_um, key="sample", name="Sample", color=PLOT_COLOR, symbol="circle",
    )

    return {
        "ok": True,
        "answers": {
            "d10": _format_num(metrics["D10_um"], 1),
            "d50": _format_num(metrics["D50_um"], 1),
            "d90": _format_num(metrics["D90_um"], 1),
            "span": _format_num(metrics["span_um"], 1),
            "relative_span": _format_num(metrics["relative_span"], 3),
            "mass": _format_num(metrics["total_mass_g"], 2),
        },
        "interpolation_mode": metrics["interpolation_mode"],
        "interpolation_note": "" if interp_note is None else str(interp_note),
        "charts": [chart_q3, chart_density],
        "graph": {"schema": GRAPH_SCHEMA_VERSION, "datasets": [graph_dataset]},
        "table_title": "Sieve Analysis Summary Table (Ph. Eur. 2.9.38 / ISO 9276-1)",
        "table_header": table_header,
        "table_rows": table_rows,
    }


def run_read_sieve_csv(inputs: dict) -> dict:
    """
    API adapter for `/api/read_sieve_csv`.
    Parses uploaded sieve CSV text via `load_sieve_csv` and returns table rows
    plus any optional first-row initial_mass_g and formulation metadata.
    """
    text = _require_key(inputs, ("text", "csv_text"), "text")
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Uploaded CSV text must be a non-empty string.")

    mesh, empty, full = load_sieve_csv(text)
    details, initial_mass = _optional_columns(text)
    rows = [[_format_input_float(m), _format_input_float(e), _format_input_float(f)] for m, e, f in zip(mesh, empty, full)]
    return {
        "ok": True,
        "rows": rows,
        "initial_mass": None if initial_mass is None else _format_input_float(initial_mass),
        "formulation": details,
    }


def run_load_sample(inputs: dict) -> dict:
    """
    API adapter for `/api/sample`.
    Returns embedded offline sample datasets for Sieve Analysis or Batch Flowability.
    """
    raw_sample = _require_key(inputs, ("sample", "name"), "sample")
    if not isinstance(raw_sample, str) or not raw_sample.strip():
        raise ValueError("Sample identifier must be a non-empty string.")

    key = raw_sample.strip().lower()
    if key in ("sieve_pd01", "pd01"):
        mesh, empty, full = load_sieve_csv(SAMPLE_SIEVE_PD01_CSV)
        rows = [[_format_input_float(m), _format_input_float(e), _format_input_float(f)] for m, e, f in zip(mesh, empty, full)]
        return {
            "ok": True,
            "sample": "sieve_pd01",
            "rows": rows,
            "csv_text": SAMPLE_SIEVE_PD01_CSV,
        }

    if key in ("sieve_reference", "reference"):
        mesh, empty, full = load_sieve_csv(SAMPLE_SIEVE_REFERENCE_CSV)
        rows = [[_format_input_float(m), _format_input_float(e), _format_input_float(f)] for m, e, f in zip(mesh, empty, full)]
        return {
            "ok": True,
            "sample": "sieve_reference",
            "rows": rows,
            "csv_text": SAMPLE_SIEVE_REFERENCE_CSV,
        }

    if key in ("flowability_batch", "flowability", "course_dataset"):
        return {
            "ok": True,
            "sample": "flowability_batch",
            "csv_text": SAMPLE_FLOWABILITY_CSV,
        }

    raise ValueError(
        f"Unknown sample '{raw_sample}'. Expected 'sieve_pd01', 'sieve_reference', or 'flowability_batch'."
    )


def run_carr_hausner(inputs: dict) -> dict:
    """
    API adapter for `/api/carr_hausner`.
    Validates powder mass, poured volume V0, and tapped volume Vf, then calls
    `analyze_carr_hausner` (Ph. Eur. 2.9.34 & 2.9.36 Table 2.9.36.-2).
    """
    mass_g = parse_finite_float(_require_key(inputs, ("mass", "mass_g"), "mass"), "Powder mass m [g]")
    v0_ml = parse_finite_float(_require_key(inputs, ("v0", "v0_ml"), "v0"), "Poured volume V0 [mL]")
    vf_ml = parse_finite_float(_require_key(inputs, ("vf", "vf_ml", "vt_ml"), "vf"), "Tapped volume Vf [mL]")

    results = analyze_carr_hausner(mass_g, v0_ml, vf_ml)

    return {
        "ok": True,
        "answers": {
            "bulk": _format_num(results["bulk_density_g_ml"], 4),
            "tapped": _format_num(results["tapped_density_g_ml"], 4),
            "carr": _format_num(results["carr_index_pct"], 2),
            "hausner": _format_num(results["hausner_ratio"], 3),
            "ci_rating": str(results["ci_rating"]),
            "hr_rating": str(results["hr_rating"]),
            "property": str(results["ci_rating"]),
        },
    }


def run_angle(inputs: dict) -> dict:
    """
    API adapter for `/api/angle`.
    Validates unit ('cm' or 'mm'), h_total, h_base (default 0), and diameter,
    then calls `analyze_angle_of_repose` (Ph. Eur. 2.9.36 Table 2.9.36.-1).
    """
    raw_unit = inputs.get("unit", "cm")
    if not isinstance(raw_unit, str):
        raise ValueError("Unit must be a string ('cm' or 'mm').")
    unit = raw_unit.strip().lower()
    if unit not in SUPPORTED_LENGTH_UNITS:
        raise ValueError(f"Unsupported unit '{raw_unit}'. Expected 'cm' or 'mm'.")

    h_total = parse_finite_float(
        _require_key(inputs, ("h_total", "total_height", "height"), "h_total"),
        f"Total height h_total [{unit}]",
    )
    raw_hbase = inputs.get("h_base", inputs.get("base_height", 0.0))
    if raw_hbase is None or (isinstance(raw_hbase, str) and not raw_hbase.strip()):
        h_base = 0.0
    else:
        h_base = parse_finite_float(raw_hbase, f"Pedestal base height h_base [{unit}]")

    diameter = parse_finite_float(
        _require_key(inputs, ("diameter", "d"), "diameter"),
        f"Base diameter d [{unit}]",
    )

    results = analyze_angle_of_repose(
        total_height=h_total,
        diameter=diameter,
        base_height=h_base,
        unit=unit,
    )

    return {
        "ok": True,
        "answers": {
            "h_cone": _format_num(results["cone_height"], 2),
            "unit": results["unit"],
            "angle": _format_num(results["angle_of_repose_deg"], 2),
            "property": str(results["aor_rating"]),
        },
    }


def run_flow_rate(inputs: dict) -> dict:
    """
    API adapter for `/api/flow_rate`.
    Supports 'fixed_mass' (100 g), 'fixed_time' (10 s), and 'custom' (m & t)
    per Ph. Eur. 2.9.16 and Ph. Eur. 2.9.36.
    """
    raw_method = _require_key(inputs, ("method",), "method")
    if not isinstance(raw_method, str):
        raise ValueError("Method must be a string ('fixed_mass', 'fixed_time', or 'custom').")
    method = raw_method.strip().lower()
    if method not in ("fixed_mass", "fixed_time", "custom"):
        raise ValueError(
            f"Unsupported flow rate method '{raw_method}'. Expected 'fixed_mass', 'fixed_time', or 'custom'."
        )

    if method == "fixed_mass":
        raw_t = _require_key(inputs, ("time", "flow_time_s", "measured_value", "value"), "time")
        flow_time_s = parse_finite_float(raw_t, "Flow time t [s]")
        result = analyze_flow_rate("fixed_mass", measured_value=flow_time_s)
    elif method == "fixed_time":
        raw_m = _require_key(inputs, ("mass", "mass_g", "measured_value", "value"), "mass")
        mass_g = parse_finite_float(raw_m, "Powder mass m [g]")
        result = analyze_flow_rate("fixed_time", measured_value=mass_g)
    else:
        mass_g = parse_finite_float(_require_key(inputs, ("mass", "mass_g"), "mass"), "Powder mass m [g]")
        flow_time_s = parse_finite_float(
            _require_key(inputs, ("time", "flow_time_s"), "time"),
            "Flow time t [s]",
        )
        result = analyze_flow_rate("custom", mass_g=mass_g, flow_time_s=flow_time_s)

    return {
        "ok": True,
        "answers": {
            "rate": _format_num(result["flow_rate_g_s"], 2),
            "time_per_100g": _format_num(result["time_per_100g_s"], 2),
            "mass_used": _format_num(result["mass_g"], 2),
            "time_used": _format_num(result["flow_time_s"], 2),
        },
    }


def run_flowability_batch(inputs: dict) -> dict:
    """
    API adapter for `/api/flowability_batch`.
    Validates batch CSV string, invokes `analyze_flowability_batch`, and returns
    KPIs, grouped Mean ± SD summary table (with 'N/A (n=1)' when SD is null),
    and individual run results table.
    """
    text = _require_key(inputs, ("text", "csv_text"), "text")
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Batch CSV text must be a non-empty string.")

    raw_result = analyze_flowability_batch(text)
    summary_records = raw_result["summary"]
    run_records = raw_result["rows"]

    summary_header = [
        "Sample Code",
        "n",
        "Bulk Density [g/mL] (Mean ± SD)",
        "Tapped Density [g/mL] (Mean ± SD)",
        "Carr's Index [%] (Mean ± SD)",
        "Hausner Ratio [-] (Mean ± SD)",
        "CI Rating",
        "HR Rating",
        "Angle of Repose [°] (Mean ± SD)",
        "AoR Rating",
    ]
    summary_rows = [
        [
            str(rec["sample_code"]),
            str(rec["n"]),
            _format_mean_sd_pair(rec["bulk_density_mean_g_ml"], rec["bulk_density_sd_g_ml"], decimals=4),
            _format_mean_sd_pair(rec["tapped_density_mean_g_ml"], rec["tapped_density_sd_g_ml"], decimals=4),
            _format_mean_sd_pair(rec["carr_index_mean_pct"], rec["carr_index_sd_pct"], decimals=2),
            _format_mean_sd_pair(rec["hausner_ratio_mean"], rec["hausner_ratio_sd"], decimals=3),
            str(rec["ci_rating"]),
            str(rec["hr_rating"]),
            _format_mean_sd_pair(rec["angle_of_repose_mean_deg"], rec["angle_of_repose_sd_deg"], decimals=2),
            str(rec["aor_rating"]),
        ]
        for rec in summary_records
    ]

    runs_header = [
        "Sample Code",
        "Group / Run",
        "Mass [g]",
        "V0 [mL]",
        "Vt [mL]",
        "h_cone [mm]",
        "d [mm]",
        "Bulk Density [g/mL]",
        "Tapped Density [g/mL]",
        "Carr's Index [%]",
        "Hausner Ratio [-]",
        "CI Rating",
        "HR Rating",
        "Angle of Repose [°]",
        "AoR Rating",
    ]
    runs_rows = [
        [
            str(rec["sample_code"]),
            str(rec["group_run"]),
            _format_num(rec["mass_g"], 2),
            _format_num(rec["v0_ml"], 1),
            _format_num(rec["vt_ml"], 1),
            _format_num(rec["cone_height_mm"], 1),
            _format_num(rec["diameter_mm"], 1),
            _format_num(rec["bulk_density_g_ml"], 4),
            _format_num(rec["tapped_density_g_ml"], 4),
            _format_num(rec["carr_index_pct"], 2),
            _format_num(rec["hausner_ratio"], 3),
            str(rec["ci_rating"]),
            str(rec["hr_rating"]),
            _format_num(rec["angle_of_repose_deg"], 2),
            str(rec["aor_rating"]),
        ]
        for rec in run_records
    ]

    return {
        "ok": True,
        "kpis": {
            "total_runs": int(raw_result["row_count"]),
            "formulations": int(raw_result["group_count"]),
        },
        "summary_header": summary_header,
        "summary_rows": summary_rows,
        "runs_header": runs_header,
        "runs_rows": runs_rows,
    }


def run_sieve_report(inputs: dict) -> dict:
    """
    API adapter for `/api/sieve_report`.
    Computes retained vs. lost powder balance (with Ph. Eur. 2.9.38 <= 5% mass-loss
    check), optional acceptance limit evaluations, metadata footer lines, and an
    offline downloadable ZIP bundle containing annotated PNG plots + metadata.txt.
    """
    mesh, empty, full = _rows_to_lists(inputs.get("rows"))
    x_max, mode = _xmax_and_mode(inputs)
    df, m = analyze_sieve_data(mesh, empty, full, x_max_um=x_max, interpolation_mode=mode)

    details = _clean_details(inputs.get("formulation"))
    bal = _compute_powder_balance(m["total_mass_g"], _opt_float(inputs.get("initial_mass"), "Initial sample mass [g]"))
    limit_rows, overall, _failed = _check_limits(_collect_limit_values(m, bal), _parse_limits(inputs.get("limits")))
    name = details.get("Formulation") or "Sieve table input"
    lines = _meta_lines(name, mesh, empty, full, m, bal, details)

    files: dict[str, bytes] = {}
    try:
        for fname, plot_func, title, loc in (
            ("cumulative_Q3.png", plot_q3_cumulative, "Cumulative undersize Q3", "lower right"),
            ("density_q3.png", plot_q3_density, "Density distribution q3", "mid right"),
        ):
            fig = plot_func(df, m)
            _corner_box(fig.axes[0], _key_lines(m, bal), loc)
            files[fname] = _png_with_metadata(fig, lines, title)
    finally:
        plt.close("all")
    files["metadata.txt"] = ("\n".join(lines) + "\n").encode("utf-8")

    return {
        "ok": True,
        "balance": {
            "retained": m["total_mass_g"],
            "initial": None if bal is None else bal["initial"],
            "lost": None if bal is None else bal["lost"],
            "recovery_pct": None if bal is None else bal["recovery_pct"],
            "loss_pct": None if bal is None else bal["loss_pct"],
            "exceeds_loss_limit": False if bal is None else bool(bal["exceeds_loss_limit"]),
        },
        "limit_header": ["Parameter", "Value", "Limit", "Status"],
        "limit_rows": limit_rows,
        "overall": overall or "",
        "meta_lines": lines,
        "zip": _zip_b64(files),
        "zip_name": f"sieve_plots_{datetime.now():%Y%m%d_%H%M}.zip",
    }


def run_compare(inputs: dict) -> dict:
    """
    API adapter for `/api/compare`.
    Compares 1 to MAX_BATCH_FILES uploaded sieve CSV files, optionally incorporating
    initial mass balance, Carr/Hausner/Angle flowability metrics, acceptance limits,
    combined + switchable histogram + individual plots with metadata footers, and
    a downloadable ZIP archive with German-Excel CSV table + metadata.txt.
    """
    files_in = inputs.get("files")
    if not isinstance(files_in, list) or len(files_in) < 1:
        raise ValueError("Add at least 1 sieve CSV file.")
    if len(files_in) > MAX_BATCH_FILES:
        raise ValueError(f"At most {MAX_BATCH_FILES} files can be compared at once.")

    x_max, mode = _xmax_and_mode(inputs)
    limits = _parse_limits(inputs.get("limits"))

    batches: list[dict] = []
    used_names: dict[str, int] = {}
    for idx, item in enumerate(files_in, 1):
        if not isinstance(item, dict) or not isinstance(item.get("text"), str) or not item["text"].strip():
            raise ValueError(f"File {idx}: invalid or empty CSV upload.")
        name = re.sub(r"\.csv$", "", str(item.get("name") or ""), flags=re.I).strip() or f"batch_{idx}"
        used_names[name] = used_names.get(name, 0) + 1
        if used_names[name] > 1:
            name = f"{name} ({used_names[name]})"
        try:
            mesh, empty, full = load_sieve_csv(item["text"])
            df, m = analyze_sieve_data(mesh, empty, full, x_max_um=x_max, interpolation_mode=mode)
            details, initial = _optional_columns(item["text"])
            bal = _compute_powder_balance(m["total_mass_g"], initial)
            flow_raw = _flow_columns(item["text"])
            flow = _flow_metrics(flow_raw)
            flow_graph = _flow_metrics_unrounded(flow_raw)
            graph_ds = build_sieve_graph_dataset(
                df, m, x_max, key=name, name=name,
                color=COMPARE_COLORS[(idx - 1) % len(COMPARE_COLORS)],
                symbol=PLOTLY_MARKER_SYMBOLS.get(COMPARE_MARKERS[(idx - 1) % len(COMPARE_MARKERS)], "circle"),
            )
        except (ValueError, KeyError, TypeError, OverflowError) as exc:
            raise ValueError(f"{name}: {exc}") from exc

        _lim_rows, overall, failed = _check_limits(_collect_limit_values(m, bal, flow), limits)
        batches.append({
            "color": COMPARE_COLORS[(idx - 1) % len(COMPARE_COLORS)],
            "name": name,
            "df": df,
            "m": m,
            "mesh": mesh,
            "empty": empty,
            "full": full,
            "details": details,
            "bal": bal,
            "flow": flow,
            "overall": overall,
            "failed": failed,
            "graph": graph_ds,
            "flow_graph": flow_graph,
        })

    # Comparison table: include optional columns only if at least one batch provides them
    has_details = any(b["details"] for b in batches)
    has_bal = any(b["bal"] is not None for b in batches)
    has_ch = any("carr" in b["flow"] for b in batches)
    has_aor = any("aor" in b["flow"] for b in batches)

    header = (
        ["Batch"]
        + (["Formulation details"] if has_details else [])
        + ["D10 [µm]", "D50 [µm]", "D90 [µm]", "Span [µm]", "Relative span [-]", "Retained [g]"]
        + (["Initial [g]", "Lost [g]", "Recovery [%]"] if has_bal else [])
        + (["Bulk dens. [g/mL]", "Tapped dens. [g/mL]", "Carr index [%]", "Hausner ratio [-]"] if has_ch else [])
        + (["Angle of repose [°]"] if has_aor else [])
        + (["Limits"] if limits else [])
    )

    rows: list[list[str]] = []
    for b in batches:
        m, bal, fl = b["m"], b["bal"], b["flow"]
        row = [b["name"]]
        if has_details:
            row.append(_details_text(b["details"]) or "-")
        row += [
            f"{m['D10_um']:.1f}",
            f"{m['D50_um']:.1f}",
            f"{m['D90_um']:.1f}",
            f"{m['span_um']:.1f}",
            f"{m['relative_span']:.3f}",
            f"{m['total_mass_g']:.2f}",
        ]
        if has_bal:
            if bal is None:
                row += ["N/A", "N/A", "N/A"]
            else:
                rec_str = f"{bal['recovery_pct']:.1f}" + (" (>5% loss)" if bal["exceeds_loss_limit"] else "")
                row += [f"{bal['initial']:.2f}", f"{bal['lost']:.2f}", rec_str]
        if has_ch:
            if "carr" not in fl:
                row += ["N/A", "N/A", "N/A", "N/A"]
            else:
                row += [
                    f"{fl['bulk']:.3f}",
                    f"{fl['tapped']:.3f}",
                    f"{fl['carr']:.1f} ({fl['carr_rating']})",
                    f"{fl['hausner']:.3f} ({fl['hausner_rating']})",
                ]
        if has_aor:
            row.append("N/A" if "aor" not in fl else f"{fl['aor']:.1f} ({fl['aor_rating']})")
        if limits:
            row.append(
                f"Outside limits ({', '.join(b['failed'])})"
                if b["overall"] == "Outside limits"
                else (b["overall"] or "N/A")
            )
        rows.append(row)

    footer = [
        f"{TOOL_VERSION} | created {datetime.now():%Y-%m-%d %H:%M} | interpolation: {mode}"
        f" | x_max: {x_max:g} um | {len(batches)} batch(es)"
    ]
    for b in batches:
        line = (
            f"{b['name']}: D50 {b['m']['D50_um']:.1f} um, retained {b['m']['total_mass_g']:.2f} g,"
            f" hash {_hash_sieve_rows(b['mesh'], b['empty'], b['full'])}"
        )
        footer.append(line + (" | " + _details_text(b["details"]) if b["details"] else ""))

    zip_files: dict[str, bytes] = {}
    combined: list[dict] = []
    individual: list[dict] = []
    try:
        same_classes = len({tuple(b["mesh"]) for b in batches}) == 1
        all_keys = [b["name"] for b in batches]
        charts = [("Cumulative undersize Q3 - all batches", "compare_Q3.png", _combined_q3(batches), None)]
        if same_classes:
            charts.append((
                "Mass share per size class - all batches",
                "compare_distribution_grouped.png",
                _combined_density(batches, "grouped"),
                "grouped",
            ))
        charts.append((
            "Density distribution q3 - one panel per batch",
            "compare_distribution_panels.png",
            _combined_density(batches, "panels"),
            "panels",
        ))
        if any(b["flow"] for b in batches):
            charts.append(("Flowability comparison", "compare_flowability.png", _flow_chart(batches), None))

        # Interactive graph descriptors (stable ids so customization survives recalculation)
        graph_ids = {
            "compare_Q3.png": {"id": "cmp.q3", "kind": "q3", "sync": "cmp"},
            "compare_distribution_grouped.png": {"id": "cmp.dq3grouped", "kind": "dq3grouped", "sync": None},
            "compare_distribution_panels.png": {"id": "cmp.q3dmulti", "kind": "q3dmulti", "sync": "cmp"},
            "compare_flowability.png": {"id": "cmp.flow", "kind": "flow", "sync": None},
        }
        for title, fname, fig, variant in charts:
            chart, raw = _chart_payload(title, fname, fig, footer)
            chart["variant"] = variant
            chart["graph"] = dict(graph_ids[fname], keys=all_keys)
            combined.append(chart)
            zip_files[fname] = raw

        for idx, b in enumerate(batches, 1):
            lines = _meta_lines(
                b["name"], b["mesh"], b["empty"], b["full"], b["m"], b["bal"], b["details"], b["flow"]
            )
            for suffix, plot_func, title, loc in (
                ("Q3", plot_q3_cumulative, "Cumulative undersize Q3", "lower right"),
                ("q3", plot_q3_density, "Density distribution q3", "mid right"),
            ):
                fname = f"{idx:02d}_{_safe_filename(b['name'])}_{suffix}.png"
                chart, raw = _chart_payload(
                    f"{b['name']} - {title}",
                    fname,
                    _single_with_box(plot_func, b, loc),
                    lines,
                    b["name"],
                )
                chart["idx"] = len(individual)
                chart["graph"] = {
                    "id": f"cmp.ind.{b['name']}.{'q3' if suffix == 'Q3' else 'q3d'}",
                    "kind": "q3" if suffix == "Q3" else "q3d",
                    "sync": f"cmp.ind.{b['name']}",
                    "keys": [b["name"]],
                }
                individual.append(chart)
                zip_files["individual/" + fname] = raw
    finally:
        plt.close("all")

    detail: list[dict] = []
    for b in batches:
        m = b["m"]
        t_head, t_rows = _table_from_dataframe(b["df"])
        extra: list[str] = []
        if b["bal"] is not None:
            loss_warn = " [>5% Ph. Eur. 2.9.38 loss warning]" if b["bal"]["exceeds_loss_limit"] else ""
            extra.append(
                f"Initial {b['bal']['initial']:.2f} g | lost {b['bal']['lost']:.2f} g | "
                f"recovery {b['bal']['recovery_pct']:.1f} %{loss_warn}"
            )
        if b["flow"].get("carr") is not None:
            extra.append(
                f"Carr {b['flow']['carr']:.1f} % ({b['flow']['carr_rating']}) | "
                f"Hausner {b['flow']['hausner']:.3f} ({b['flow']['hausner_rating']})"
            )
        if b["flow"].get("aor") is not None:
            extra.append(f"Angle of repose {b['flow']['aor']:.1f}° ({b['flow']['aor_rating']})")
        if b["details"]:
            extra.append(_details_text(b["details"]))
        detail.append({
            "name": b["name"],
            "color": b["color"],
            "extra": extra,
            "kpis": [
                ["D10 [µm]", _format_num(m["D10_um"], 1), False],
                ["D50 (Median) [µm]", _format_num(m["D50_um"], 1), True],
                ["D90 [µm]", _format_num(m["D90_um"], 1), False],
                ["Span (D90 − D10) [µm]", _format_num(m["span_um"], 1), False],
                ["Relative Span [−]", _format_num(m["relative_span"], 3), False],
                ["Total Retained Mass [g]", _format_num(m["total_mass_g"], 2), False],
            ],
            "note": str(m.get("interpolation_note") or ""),
            "table_header": t_head,
            "table_rows": t_rows,
            "charts": [c["idx"] for c in individual if c["batch"] == b["name"]],
        })

    # Source: IETF RFC 4180 + German Excel locale convention (UTF-8 BOM, semicolon delimiter, decimal comma)
    sio = io.StringIO()
    writer = csv.writer(sio, delimiter=";")
    writer.writerow(header)
    writer.writerows([[re.sub(r"^(-?\d+)\.(\d+)$", r"\1,\2", cell) for cell in r] for r in rows])
    zip_files["comparison_table.csv"] = ("\ufeff" + sio.getvalue()).encode("utf-8")
    zip_files["metadata.txt"] = ("\n".join(footer) + "\n").encode("utf-8")

    return {
        "ok": True,
        "table_header": header,
        "table_rows": rows,
        "combined": combined,
        "individual": individual,
        "detail": detail,
        "graph": {
            "schema": GRAPH_SCHEMA_VERSION,
            "datasets": [b["graph"] for b in batches],
            "same_classes": len({tuple(b["mesh"]) for b in batches}) == 1,
            "flow": [
                dict({"key": b["name"], "name": b["name"]}, **b["flow_graph"])
                for b in batches
            ],
            "flow_specs": _graph_flow_specs(),
        },
        "zip": _zip_b64(zip_files),
        "zip_name": f"batch_comparison_{datetime.now():%Y%m%d_%H%M}.zip",
    }


# Route dispatch table mapping all 13 calculation, comparison, report & graph API endpoints
CALCULATIONS = {
    "/api/sieve": run_sieve,
    "/api/sieve_report": run_sieve_report,
    "/api/read_sieve_csv": run_read_sieve_csv,
    "/api/sample": run_load_sample,
    "/api/carr_hausner": run_carr_hausner,
    "/api/angle": run_angle,
    "/api/flow_rate": run_flow_rate,
    "/api/flowability_batch": run_flowability_batch,
    "/api/compare": run_compare,
    "/api/graph_query": run_graph_query,
    "/api/graph_reference": run_graph_reference,
    "/api/export_pdf": run_export_pdf,
    "/api/zip_bundle": run_zip_bundle,
}


# =============================================================================
# EXTERNAL MEDIA DIRECTORY RESOLVER (DYNAMIC RELATIVE PATHS ONLY)
# =============================================================================

def _media_kind_for_suffix(suffix: str) -> str:
    """Maps a validated lowercase file extension to a UI rendering category."""
    if suffix in (".mp4", ".webm"):
        return "video"
    if suffix == ".pdf":
        return "pdf"
    return "image"


def _humanize_media_label(rel_posix: str) -> str:
    """Creates a clean display label from a relative media path."""
    stem = Path(rel_posix).stem.replace("_", " ").replace("-", " ").strip()
    return " ".join(word.capitalize() for word in stem.split()) if stem else rel_posix


def get_media_roots() -> list[Path]:
    """
    Returns ordered candidate media/ root directories (highest priority first):
      - If MEDIA_DIR was explicitly reassigned (e.g., in tests), uses [MEDIA_DIR].
      - In frozen PyInstaller mode, checks external media/ beside the executable
        (or beside the macOS .app bundle) first so optional user-added files override
        or extend defaults, then falls back to bundled sys._MEIPASS/media so single-file
        executables work 100% standalone with zero external folders.
      - In standard Python script mode, checks [SCRIPT_DIR / 'media'].
    """
    # Source: Group 5 Dynamic Relative Path & PyInstaller Packaging Specification (Rule #2)
    if MEDIA_DIR != _INITIAL_MEDIA_DIR:
        return [MEDIA_DIR]

    if getattr(sys, "frozen", False):
        roots: list[Path] = []
        external_media = _get_executable_base_dir() / "media"
        roots.append(external_media)
        bundled_media = _get_bundled_media_dir()
        if bundled_media is not None and bundled_media != external_media:
            roots.append(bundled_media)
        return roots

    return [_get_executable_base_dir() / "media"]


def resolve_media_file(rel_path: str) -> tuple[Path, str] | None:
    """
    Resolves a requested relative path strictly inside active media/ roots
    (external media/ beside script/executable, falling back to bundled
    sys._MEIPASS/media in PyInstaller frozen mode) without hardcoded absolute
    paths. Blocks directory traversal, symlinks escaping media/, and disallowed
    file extensions.
    """
    if not isinstance(rel_path, str) or not rel_path:
        return None

    decoded = unquote(rel_path)
    if "\x00" in decoded or "\\" in decoded or decoded.startswith("/"):
        return None

    rel_candidate = Path(decoded)
    if rel_candidate.is_absolute() or ".." in rel_candidate.parts:
        return None

    # Hide dotfiles / hidden path segments consistently with list_available_media()
    if any(part.startswith(".") for part in rel_candidate.parts):
        return None

    for raw_root in get_media_roots():
        try:
            media_root = raw_root.resolve()
            if not media_root.is_dir():
                continue
            candidate = (media_root / rel_candidate).resolve()
            # Strict containment check prevents any path traversal or symlink escape
            candidate.relative_to(media_root)
        except (OSError, ValueError):
            continue

        if not candidate.is_file():
            continue

        suffix = candidate.suffix.lower()
        content_type = ALLOWED_MEDIA_TYPES.get(suffix)
        if content_type is None:
            continue

        return candidate, content_type

    return None


def list_available_media() -> dict:
    """
    Scans active media/ directory roots dynamically relative to the running script
    or PyInstaller bundle and categorizes discovered offline media files by
    experiment tab. Never crashes if media/ is absent or unreadable.
    """
    experiments: dict[str, list[dict]] = {key: [] for key in EXPERIMENT_MEDIA_PREFIXES}
    all_files: list[dict] = []
    valid_roots: list[Path] = []

    for raw_root in get_media_roots():
        try:
            resolved_root = raw_root.resolve()
            if resolved_root.is_dir() and resolved_root not in valid_roots:
                valid_roots.append(resolved_root)
        except OSError:
            continue

    if not valid_roots:
        return {
            "ok": True,
            "media_dir_exists": False,
            "experiments": experiments,
            "all_files": all_files,
        }

    seen_rel_paths: set[str] = set()
    discovered_items: list[tuple[str, Path, Path]] = []

    for media_root in valid_roots:
        try:
            entries = sorted(media_root.rglob("*"), key=lambda p: p.as_posix().lower())
        except OSError:
            entries = []

        for entry in entries:
            try:
                if not entry.is_file():
                    continue
                resolved = entry.resolve()
                rel_path = resolved.relative_to(media_root)
            except (OSError, ValueError):
                continue

            # Skip hidden files or dotfiles (e.g., .DS_Store)
            if any(part.startswith(".") for part in rel_path.parts):
                continue

            suffix = resolved.suffix.lower()
            if suffix not in ALLOWED_MEDIA_TYPES:
                continue

            rel_posix = rel_path.as_posix()
            dedup_key = rel_posix.lower()
            if dedup_key in seen_rel_paths:
                continue
            seen_rel_paths.add(dedup_key)
            discovered_items.append((rel_posix, rel_path, resolved))

    discovered_items.sort(key=lambda tup: tup[0].lower())

    for rel_posix, rel_path, resolved in discovered_items:
        suffix = resolved.suffix.lower()
        item = {
            "filename": rel_posix,
            "label": _humanize_media_label(rel_posix),
            "kind": _media_kind_for_suffix(suffix),
            "url": "/media/" + quote(rel_posix, safe="/"),
        }
        all_files.append(item)

        stem_lower = resolved.stem.lower()
        parts_lower = [p.lower() for p in rel_path.parts[:-1]]
        for exp_key, prefixes in EXPERIMENT_MEDIA_PREFIXES.items():
            if any(
                stem_lower.startswith(pref) or pref in parts_lower
                for pref in prefixes
            ):
                experiments[exp_key].append(item)

    return {
        "ok": True,
        "media_dir_exists": True,
        "experiments": experiments,
        "all_files": all_files,
    }


# =============================================================================
# OFFLINE PLOTLY.JS ASSET RESOLVER (vendor/ FOLDER, PYINSTALLER BUNDLE, PYTHON 'plotly' PACKAGE,
# AUTOMATIC ONE-TIME INSTALL)
# =============================================================================

_PLOTLY_ASSET_LOCK = threading.Lock()
_PLOTLY_ASSET_CACHE: dict[str, object] = {}


def _plotly_asset_candidates() -> list[tuple[Path, str]]:
    """
    Ordered local candidate paths for plotly.min.js (never a network location):
      a) vendor/plotly.min.js beside the script / executable / .app bundle (optional override,
         e.g. created with --copy-plotly-to-vendor)
      b) sys._MEIPASS/vendor/plotly.min.js (PyInstaller --add-data "vendor:vendor" bundle)
      c) <plotly package folder>/package_data/plotly.min.js of the installed Python 'plotly'
         package (pip install plotly). This is the normal case when running the script; if the
         package is missing, ensure_plotly() installs it automatically at start-up. The package
         is only located with importlib.util.find_spec(); its Python API is never imported.
    """
    candidates: list[tuple[Path, str]] = [
        (_get_executable_base_dir() / VENDOR_DIR_NAME / PLOTLY_ASSET_NAME, "vendor/ folder"),
    ]
    meipass = getattr(sys, "_MEIPASS", None)
    if getattr(sys, "frozen", False) and meipass:
        candidates.append((Path(meipass) / VENDOR_DIR_NAME / PLOTLY_ASSET_NAME, "bundled executable"))
    try:
        spec = importlib.util.find_spec("plotly")
        if spec is not None and spec.origin:
            candidates.append(
                (Path(spec.origin).resolve().parent / "package_data" / PLOTLY_ASSET_NAME, "Python 'plotly' package")
            )
    except (ImportError, ValueError, OSError):
        pass
    return candidates


def _plotly_version(data: bytes) -> str:
    """
    Reads the Plotly.js version from the licence header of plotly.min.js. Matches both
    "plotly.js v4.1.1" and "plotly.js (basic - minified) v4.3.1".
    """
    head = data[:600].decode("utf-8", errors="replace")
    match = re.search(r"plotly\.js[^\n]*? v(\d+\.\d+\.\d+)", head)
    return match.group(1) if match else "unknown"


def load_plotly_asset() -> dict | None:
    """
    Loads plotly.min.js once from the first readable local candidate and caches it.
    Returns {"data": bytes, "source": str, "path": str, "version": str} or None.
    A missing asset never stops the application: the UI falls back to Matplotlib PNGs.
    """
    with _PLOTLY_ASSET_LOCK:
        if "result" in _PLOTLY_ASSET_CACHE:
            return _PLOTLY_ASSET_CACHE["result"]  # type: ignore[return-value]
        result = None
        for path, source in _plotly_asset_candidates():
            try:
                if path.is_file():
                    data = path.read_bytes()
                    if len(data) < 100_000:  # a truncated / placeholder file is not usable
                        continue
                    result = {
                        "data": data,
                        "source": source,
                        "path": str(path),
                        "version": _plotly_version(data),
                    }
                    break
            except OSError:
                continue
        _PLOTLY_ASSET_CACHE["result"] = result
        return result


def get_capabilities() -> dict:
    """Reports offline graph capabilities to the browser UI (no network access involved)."""
    asset = load_plotly_asset()
    vector_pdf = optional_package_available("cairosvg") or (
        optional_package_available("svglib") and optional_package_available("reportlab")
    )
    return {
        "ok": True,
        "tool_version": TOOL_VERSION,
        "plotly": asset is not None,
        "plotly_version": None if asset is None else asset["version"],
        "plotly_source": None if asset is None else asset["source"],
        "pdf_vector": bool(vector_pdf),
        "pdf_raster": optional_package_available("PIL"),
    }


# =============================================================================
# LOCAL OFFLINE HTTP SERVER
# =============================================================================

# Source: Matplotlib Thread-Safety Guide — serialize pyplot figure creation/closing across HTTP threads
_CALC_LOCK = threading.Lock()


class LocalHTTPServer(ThreadingHTTPServer):
    """
    Threaded 127.0.0.1 HTTP server with daemon worker threads so browser TCP
    preconnect sockets never stall requests or block clean server shutdown.
    """
    daemon_threads = True


class RequestHandler(BaseHTTPRequestHandler):
    """
    HTTP request handler serving embedded offline UI assets, dynamic relative
    media/ experiment files, and JSON calculation endpoints over 127.0.0.1
    with strict anti-crash payload validation.
    """

    def send_answer(self, status: int, content_type: str, data: bytes, cache: bool = False) -> None:
        try:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            # Static third-party library may be cached by the browser; app data/UI never is.
            self.send_header("Cache-Control", "private, max-age=86400" if cache else "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            return

    def send_json(self, status: int, payload: dict) -> None:
        try:
            body = json.dumps(payload, allow_nan=False).encode("utf-8")
        except (TypeError, ValueError) as exc:
            fallback = {"ok": False, "error": f"Response serialization failed: {exc}"}
            body = json.dumps(fallback, allow_nan=False).encode("utf-8")
            status = 500
        self.send_answer(status, "application/json; charset=utf-8", body)

    def do_GET(self) -> None:
        path = self.path.split("?", 1)[0]

        if path == "/api/media":
            self.send_json(200, list_available_media())
            return

        if path == "/api/capabilities":
            self.send_json(200, get_capabilities())
            return

        if path == "/" + VENDOR_DIR_NAME + "/" + PLOTLY_ASSET_NAME:
            asset = load_plotly_asset()
            if asset is None:
                # Served as harmless JS so the page can detect absence and use PNG fallback
                self.send_answer(
                    200,
                    "application/javascript; charset=utf-8",
                    b"window.__G5_PLOTLY_MISSING = true;",
                )
                return
            self.send_answer(200, "application/javascript; charset=utf-8", asset["data"], cache=True)
            return

        if path.startswith("/media/"):
            resolved = resolve_media_file(path[len("/media/"):])
            if resolved is None:
                self.send_answer(404, "text/plain; charset=utf-8", b"Media file not found")
                return
            file_path, content_type = resolved
            try:
                data = file_path.read_bytes()
            except OSError:
                self.send_answer(404, "text/plain; charset=utf-8", b"Unable to read media file")
                return
            self.send_answer(200, content_type, data)
            return

        asset = EMBEDDED_WEB_ASSETS.get(path)
        if asset is None:
            self.send_answer(404, "text/plain; charset=utf-8", b"Page not found")
            return
        data, content_type = asset
        self.send_answer(200, content_type, data)

    def do_POST(self) -> None:
        path = self.path.split("?", 1)[0]

        if path == "/api/quit":
            self.send_json(200, {"ok": True})
            threading.Thread(target=self.server.shutdown, daemon=True).start()
            return

        if path not in CALCULATIONS:
            self.send_json(404, {"ok": False, "error": f"Unknown API endpoint: {path}"})
            return

        raw_length = self.headers.get("Content-Length", "0")
        try:
            length = int(raw_length)
        except ValueError:
            self.send_json(400, {"ok": False, "error": "Invalid Content-Length header."})
            return

        if length < 0:
            self.send_json(400, {"ok": False, "error": "Content-Length cannot be negative."})
            return
        max_bytes = LARGE_REQUEST_LIMITS.get(path, MAX_REQUEST_BYTES)
        if length > max_bytes:
            self.send_json(
                413,
                {"ok": False, "error": f"Request payload exceeds maximum limit ({max_bytes} bytes)."},
            )
            return

        raw_body = self.rfile.read(length)
        try:
            text_body = raw_body.decode("utf-8")
        except UnicodeDecodeError:
            self.send_json(400, {"ok": False, "error": "Request body must be valid UTF-8 text."})
            return

        try:
            inputs = json.loads(text_body) if text_body.strip() else {}
        except json.JSONDecodeError as exc:
            self.send_json(400, {"ok": False, "error": f"Invalid JSON request body: {exc.msg}"})
            return

        if not isinstance(inputs, dict):
            self.send_json(400, {"ok": False, "error": "JSON request body must be a JSON object."})
            return

        try:
            with _CALC_LOCK:
                answer = CALCULATIONS[path](inputs)
        except (ValueError, KeyError, TypeError, OverflowError) as exc:
            self.send_json(200, {"ok": False, "error": str(exc)})
            return
        except Exception as exc:
            self.send_json(500, {"ok": False, "error": f"Unexpected server error: {exc}"})
            return

        self.send_json(200, answer)

    def log_message(self, format: str, *args) -> None:
        """Suppresses default per-request HTTP stderr logging."""
        return


# =============================================================================
# ENTRYPOINT
# =============================================================================

def report_graph_features() -> None:
    """Prints which interactive-graph / export features are available (never exits)."""
    asset = load_plotly_asset()
    if asset is None:
        _safe_print(
            "Interactive graphs: plotly.min.js NOT found -> static Matplotlib PNG graphs are used. "
            "Fix: pip install plotly"
        )
    else:
        _safe_print(f"Interactive graphs: Plotly.js v{asset['version']} (source: {asset['source']}).")
    missing = [f"{name} ({purpose})" for name, purpose in OPTIONAL_PACKAGES[:2] if not optional_package_available(name)]
    if len(missing) == 2:
        _safe_print(
            "Optional: vector PDF export unavailable (PDF falls back to high-resolution raster). "
            "Enable with: pip install cairosvg"
        )


def _plotly_package_installed() -> bool:
    """True when the Python 'plotly' package can be located (it is never imported)."""
    importlib.invalidate_caches()
    try:
        return importlib.util.find_spec(PLOTLY_PACKAGE) is not None
    except (ImportError, ValueError):
        return False


def install_plotly(upgrade: bool = False) -> bool:
    """
    Installs (or upgrades) the 'plotly' package into exactly the Python interpreter that runs
    this script ("<python> -m pip install plotly"), which is what PyCharm's
    Settings -> Python Interpreter -> + -> plotly -> Install Package does. Needs internet.
    Returns True on success; never raises.
    """
    if getattr(sys, "frozen", False):
        # In a PyInstaller executable sys.executable is the app itself, not a Python interpreter
        return False
    cmd = [sys.executable, "-m", "pip", "install", "--disable-pip-version-check"]
    if upgrade:
        cmd.append("--upgrade")
    cmd.append(PLOTLY_PACKAGE)
    _safe_print("Running: " + " ".join(cmd))
    try:
        proc = subprocess.run(cmd, timeout=600)
    except (OSError, subprocess.SubprocessError) as exc:
        _safe_print(f"Could not run pip: {exc}")
        return False
    with _PLOTLY_ASSET_LOCK:
        _PLOTLY_ASSET_CACHE.clear()  # look for plotly.min.js again after the install
    return proc.returncode == 0 and _plotly_package_installed()


def ensure_plotly() -> None:
    """
    Start-up check for the interactive graphs: when no plotly.min.js is available (no vendor/
    folder, no PyInstaller bundle, no 'plotly' package), installs the 'plotly' package once
    automatically. If that fails (e.g. no internet), the tool still starts and uses the static
    Matplotlib PNG graphs; nothing else depends on plotly.
    """
    if getattr(sys, "frozen", False) or load_plotly_asset() is not None:
        return
    _safe_print("The Python package 'plotly' (needed for the interactive graphs) is not installed.")
    _safe_print("Installing it once automatically (needs an internet connection) ...")
    if install_plotly():
        _safe_print("plotly installed successfully.")
        return
    _safe_print("Automatic installation of plotly failed -> static Matplotlib PNG graphs are used.")
    _safe_print(f"Install it manually with:  \"{sys.executable}\" -m pip install plotly")


def copy_plotly_to_vendor() -> int:
    """
    Copies the plotly.min.js found by load_plotly_asset() to vendor/plotly.min.js next to the
    script (creating the folder if needed). Used before PyInstaller builds:
        python Group_5_tool.py --copy-plotly-to-vendor
        pyinstaller --onefile --name Group_5_tool --add-data "vendor:vendor" \
                    --exclude-module pkg_resources Group_5_tool.py
    (On Windows with PyInstaller < 6, use "vendor;vendor".) Returns a process exit code.
    """
    asset = load_plotly_asset()
    if asset is None:
        _safe_print("Error: plotly.min.js not found. Fix: pip install plotly")
        return 1
    target = _get_executable_base_dir() / VENDOR_DIR_NAME / PLOTLY_ASSET_NAME
    try:
        if Path(asset["path"]).resolve() == target.resolve():
            _safe_print(f"{target} already exists (Plotly.js v{asset['version']}); nothing to copy.")
            return 0
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(asset["data"])
    except OSError as exc:
        _safe_print(f"Error: could not write {target}: {exc}")
        return 1
    _safe_print(f"Copied Plotly.js v{asset['version']} (source: {asset['source']})")
    _safe_print(f"    from: {asset['path']}")
    _safe_print(f"    to:   {target}")
    return 0


def main(argv: list[str] | None = None) -> None:
    """
    Verifies dependencies, starts the local offline HTTP server on 127.0.0.1,
    opens the dashboard in the default browser (unless --no-browser is passed),
    and shuts down cleanly on exit.
    """
    check_dependencies()
    args = sys.argv[1:] if argv is None else list(argv)
    if "--install-plotly" in args:
        # Explicit (re)install / upgrade of plotly into this interpreter, then exit
        ok = install_plotly(upgrade=True)
        asset = load_plotly_asset()
        if ok and asset is not None:
            _safe_print(f"plotly is installed: Plotly.js v{asset['version']} (source: {asset['source']}).")
            return
        _safe_print("Installing plotly failed. Check the internet connection and the messages above.")
        sys.exit(1)
    ensure_plotly()
    if "--copy-plotly-to-vendor" in args:
        code = copy_plotly_to_vendor()
        if code:
            sys.exit(code)
        return
    open_browser = "--no-browser" not in args

    try:
        server = LocalHTTPServer(("127.0.0.1", PORT), RequestHandler)
    except OSError:
        # Fallback to OS-assigned ephemeral port if PORT is already occupied
        server = LocalHTTPServer(("127.0.0.1", 0), RequestHandler)

    address = f"http://127.0.0.1:{server.server_address[1]}/"
    _safe_print("Group 5 — Powder Characterization Tool (Offline Local Mode)")
    _safe_print(f"Open in your browser: {address}")
    report_graph_features()
    _safe_print("To stop: click 'Quit Server' on the web page or press Ctrl+C here.")

    if open_browser:
        try:
            webbrowser.open(address)
        except Exception:
            pass

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()

    _safe_print("Group 5 Powder Characterization Tool stopped cleanly.")


if __name__ == "__main__":
    # Source: Python Standard Library (multiprocessing) / PyInstaller Frozen Child-Process Guard
    multiprocessing.freeze_support()
    main()
