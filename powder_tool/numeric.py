"""Reading numbers and CSV text safely, mean and standard deviation, and number formatting."""

from __future__ import annotations

import csv
import io
import math

import numpy as np
import pandas as pd


# Minimum number of valid runs before a standard deviation is calculated or shown
# Source: AGENTS.md rule 8 (no SD for n <= 2); sample SD with Bessel's correction per ISO 3534-1
MIN_RUNS_FOR_SD = 3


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


def csv_delimiter(csv_text: str) -> str:
    """
    Returns the column separator of a CSV text: ";" or ",".
    Excel with German settings writes ";" between columns, because the comma is its decimal sign.
    """
    header_line = csv_text.lstrip("\ufeff").strip().split("\n", 1)[0]
    return ";" if header_line.count(";") > header_line.count(",") else ","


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

    delimiter = csv_delimiter(cleaned)
    try:
        # Source: RFC 4180 / Zero-Assumption Protocol (Rule #2) — validate exact column counts
        # and duplicate required headers via stdlib csv.reader before pandas can mangle duplicates
        parsed_rows = [
            row
            for row in csv.reader(io.StringIO(cleaned), delimiter=delimiter)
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
        df = pd.read_csv(io.StringIO(cleaned), sep=delimiter, dtype=str, keep_default_na=False, index_col=False)
    except (pd.errors.EmptyDataError, pd.errors.ParserError, UnicodeError, ValueError) as exc:
        raise ValueError(f"Failed to parse CSV text: {exc}") from exc

    df.columns = raw_columns

    if df.empty:
        raise ValueError("CSV contains headers but no data rows.")

    return df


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


def _compute_mean_sd(values):
    """
    Computes arithmetic mean and unbiased sample standard deviation (ddof=1)
    using scale-safe normalization to prevent IEEE 754 overflow on extreme values.
    Returns (raw_mean, rounded_mean, rounded_sd_or_none); the SD is None for n <= 2
    (AGENTS.md rule 8: no SD from fewer than 3 valid runs), so it never yields NaN.
    """
    arr = np.asarray(values, dtype=float)
    if arr.size == 0 or not np.all(np.isfinite(arr)):
        raise ValueError("Cannot compute summary statistics on empty or non-finite values.")

    # Scale-safe normalization prevents overflow in sum(x_i) and sum((x_i - x_bar)^2) near float64 limits
    # Source: IEEE 754-2019 / ISO 3534-1
    scale = float(np.max(np.abs(arr)))
    if scale == 0.0:
        raw_mean = 0.0
        raw_sd = 0.0 if arr.size >= MIN_RUNS_FOR_SD else None
    else:
        scaled = arr / scale
        # Arithmetic sample mean: x_bar = (1 / n) * sum(x_i)
        # Source: ISO 3534-1 (Statistics - Vocabulary and symbols)
        raw_mean = float(np.mean(scaled)) * scale
        # Unbiased sample standard deviation (Bessel's correction, ddof=1):
        # s = sqrt(sum((x_i - x_bar)^2) / (n - 1)); only reported from n >= 3 valid runs, None for n <= 2
        # Source: ISO 3534-1 / Ph. Eur. 5.3 (Statistical analysis of results of biological assays and tests); AGENTS.md rule 8
        if arr.size >= MIN_RUNS_FOR_SD:
            raw_sd = float(np.std(scaled, ddof=1)) * scale
        else:
            raw_sd = None

    if not math.isfinite(raw_mean) or (raw_sd is not None and not math.isfinite(raw_sd)):
        raise ValueError("Numerical overflow while computing batch summary statistics.")

    rounded_mean = round(raw_mean, 4)
    rounded_sd = round(raw_sd, 4) if raw_sd is not None else None
    return raw_mean, rounded_mean, rounded_sd


def _csv_text(rows: list[list]) -> str:
    """Writes rows as RFC 4180 CSV text (comma separated, decimal point)."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    for row in rows:
        writer.writerow(["" if c is None else c for c in row])
    return buf.getvalue()


def _opt_float(value, label: str) -> float | None:
    """Returns None for empty/blank input, otherwise parses a strict finite float."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    return parse_finite_float(value, label)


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
    Replaces missing SD entries with 'N/A (n ≤ 2)'.
    """
    col_lower = str(col_name).lower()
    if _is_missing_or_nan(val):
        if "sd" in col_lower or "std" in col_lower or "±" in col_lower:
            return "N/A (n ≤ 2)"
        return "N/A"
    if isinstance(val, (float, np.floating)):
        fval = float(val)
        decimals = 6 if "q3 [%/µm]" in col_lower else 4
        formatted = f"{fval:.{decimals}f}".rstrip("0").rstrip(".")
        return "0" if formatted in ("", "-0") else formatted
    return str(val)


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
