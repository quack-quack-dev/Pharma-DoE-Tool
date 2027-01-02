# ===== READ NUMBERS SAFELY, READ CSV TEXT, MEAN AND STANDARD DEVIATION =====
# WHAT: Basic tools for all calculations. Every input is checked here first.
# USED BY: sieve.py, flowability.py, api.py, graph_data.py, export.py and the files in doe/.
# MAIN FUNCTIONS: parse_finite_float(), read_csv_table(), mean_and_sd().
# CSV = simple table file in which columns are separated by a comma or semicolon.
"""
Basic helpers used by all calculations: reading numbers and CSV text safely,
mean and standard deviation, and writing numbers as text.

Everything typed by a user or read from a file passes through
`parse_finite_float` first (AGENTS.md rule 3). The calculations behind it can
therefore rely on getting real, finite numbers.
"""

from __future__ import annotations

import csv
import io
import math

import numpy as np
import pandas as pd

# ===== FIXED LIMITS =====
# Standard deviation (SD) = measure of scatter. It is reported only from 3 valid measurements on.
# Minimum number of valid runs before a standard deviation is calculated or shown
# Source: AGENTS.md rule 8 (no SD for n <= 2); sample SD with Bessel's correction per ISO 3534-1
MIN_RUNS_FOR_SD = 3

# Larger numbers than this are typing mistakes, not measurements (10^12 µm = 1000 km).
# The limit also keeps every later calculation far away from the largest number a float can hold.
MAX_INPUT_VALUE = 1e12


# Decimals kept when a result is compared with a limit (far finer than any measurement).
# A computer calculates 100 * (51.0 - 45.9) / 51.0 as 10.000000000000004; rounding to
# 9 decimals removes this tiny error, so a value exactly on a limit counts as on the limit.
LIMIT_COMPARE_DECIMALS = 9


# ----- Reading numbers -----

# ===== TURN ONE INPUT INTO A NUMBER =====
# INPUT: a value, e.g. "12,5", and the name of the field. OUTPUT: the number 12.5.
# Empty fields, letters, "1.234,5", NaN ("not a number") and infinity give an error message
# (ValueError) that names the field. IN THE APP: text in the red error box.
def parse_finite_float(value, field_name: str) -> float:
    """
    Turns one input value into a float, or raises a ValueError that names the field.

    Accepted: numbers and text such as "12.5" or "12,5" (decimal comma).
    Rejected: nothing/empty text, True/False, bytes, text that is not a number,
    thousand separators ("1.234,5"), NaN, infinity and absurdly large values.
    """
    # True/False would silently count as 1/0 in Python, so they are refused explicitly
    if value is None or isinstance(value, (bool, np.bool_, bytes, bytearray)):
        raise ValueError(f"Invalid value for '{field_name}': expected a finite number, received {value!r}.")

    text = value
    if isinstance(value, str):
        text = value.strip()
        if text == "":
            raise ValueError(f"Invalid value for '{field_name}': input cannot be empty.")
        # Source: ISO 80000-1, Section 7.3.2 — decimal sign is either a point or a comma,
        # never both simultaneously and never repeated within a single number
        if "," in text and "." in text:
            raise ValueError(
                f"Invalid value for '{field_name}' ({value!r}): ambiguous number format containing "
                "both ',' and '.'. Remove thousand separators and use a single decimal separator."
            )
        if text.count(",") > 1 or text.count(".") > 1:
            raise ValueError(
                f"Invalid value for '{field_name}' ({value!r}): multiple decimal separators are not allowed."
            )
        if "_" in text:  # Python itself would read "1_000" as 1000
            raise ValueError(
                f"Invalid value for '{field_name}' ({value!r}): underscores are not valid in numeric inputs."
            )
        # Source: ISO 80000-1, Section 7.3.2 — convert unambiguous European decimal comma to decimal point
        text = text.replace(",", ".")

    try:
        number = float(text)
    except (ValueError, TypeError, OverflowError) as exc:
        raise ValueError(f"Invalid value for '{field_name}': could not parse {value!r} as a number.") from exc

    if not math.isfinite(number):
        raise ValueError(f"Invalid value for '{field_name}': value must be finite (received {value!r}).")
    if abs(number) > MAX_INPUT_VALUE:
        raise ValueError(
            f"Invalid value for '{field_name}': {value!r} is unrealistically large "
            f"(limit {MAX_INPUT_VALUE:g})."
        )
    return number + 0.0  # turns -0.0 into 0.0


# Same as above, but an empty field is allowed and gives None (= "no value").
def optional_float(value, field_name: str) -> float | None:
    """Like parse_finite_float, but an empty field is allowed and gives None."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    return parse_finite_float(value, field_name)


# Checks a whole list of numbers, e.g. the curve points that the browser sends back.
def finite_number_list(values, field_name: str) -> list[float]:
    """Checks that `values` is a list of finite numbers (not text) and returns it as floats."""
    if not isinstance(values, (list, tuple)):
        raise ValueError(f"'{field_name}' must be a list of numbers, received {type(values).__name__}.")
    numbers = []
    for index, value in enumerate(values):
        if isinstance(value, str):
            raise ValueError(f"{field_name}[{index}] must be a numeric value (received str).")
        numbers.append(parse_finite_float(value, f"{field_name}[{index}]"))
    return numbers


# ----- Reading and writing CSV text -----

# ===== READ AND WRITE CSV FILES =====
# Detects the separator: German Excel saves with ";", English Excel with ",".
# Both are counted in the header line; the more frequent one wins.
def csv_delimiter(csv_text: str) -> str:
    """
    Returns the column separator of a CSV text: ";" or ",".
    Excel with German settings writes ";" between columns, because the comma is its decimal sign.
    """
    header_line = csv_text.lstrip("﻿").strip().split("\n", 1)[0]
    return ";" if header_line.count(";") > header_line.count(",") else ","


# INPUT: text of the file and the required columns. OUTPUT: list of rows (column name -> cell text).
# Missing columns, repeated names or rows that are too short are reported, never guessed silently.
# IN THE APP: behind the CSV upload in the sieve and flowability tabs.
def read_csv_table(csv_text: str, required_columns: tuple[str, ...]) -> list[dict[str, str]]:
    """
    Reads CSV text into a list of rows; each row is a dict {column name: cell text}.

    Nothing is converted or guessed: cells stay text and are checked later, one
    by one. Raises a ValueError with a clear message when the text is empty, a
    required column is missing, a column name appears twice, or a line has the wrong number of cells.
    """
    if not isinstance(csv_text, str):
        raise ValueError(f"CSV input must be a text string, received {type(csv_text).__name__}.")

    # Remove the invisible mark Excel puts at the start of a file, and unify the line endings
    cleaned = csv_text.lstrip("﻿").replace("\r\n", "\n").replace("\r", "\n")
    if not cleaned.strip():
        raise ValueError("CSV input is empty or contains only whitespace.")

    try:
        lines = list(csv.reader(io.StringIO(cleaned), delimiter=csv_delimiter(cleaned)))
    except csv.Error as exc:
        raise ValueError(f"Failed to parse CSV text: {exc}") from exc
    lines = [cells for cells in lines if cells and not (len(cells) == 1 and not cells[0].strip())]

    columns = [name.lstrip("﻿").strip() for name in lines[0]]
    for name in columns:
        # Empty names are allowed more than once: Excel adds empty columns at the end of a line
        if name and columns.count(name) > 1:
            raise ValueError(f"CSV contains the column '{name}' twice. Every column name may appear only once.")
    missing = [name for name in required_columns if name not in columns]
    if missing:
        raise ValueError(
            f"CSV is missing required column(s): {', '.join(missing)}. Found columns: {columns}."
        )
    if len(lines) < 2:
        raise ValueError("CSV contains headers but no data rows.")

    rows = []
    for line_number, cells in enumerate(lines[1:], start=2):
        if len(cells) != len(columns):
            raise ValueError(f"CSV line {line_number} has {len(cells)} column(s), expected {len(columns)}.")
        rows.append(dict(zip(columns, cells)))
    return rows


# The opposite of reading: turns rows into CSV text (e.g. "Export as CSV" in the flowability tab).
def write_csv_text(rows: list[list]) -> str:
    """Writes rows as CSV text (comma between columns, decimal point). None becomes an empty cell."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    for row in rows:
        writer.writerow(["" if cell is None else cell for cell in row])
    return buffer.getvalue()


# ----- Statistics -----

# ===== CALCULATE MEAN AND STANDARD DEVIATION =====
# FORMULA: mean = sum of all values / n;  SD = square root( sum(value - mean)² / (n - 1) ).
# MEANING: The SD shows how well a measurement (e.g. the angle of repose) can be repeated.
# OUTPUT: (mean, SD); for n = 1 or 2 the SD is None. IN THE APP: "mean ± SD".
def mean_and_sd(values: list[float]) -> tuple[float, float | None]:
    """
    Returns (mean, standard deviation) of the valid runs.
    The standard deviation is None for 2 or fewer values (AGENTS.md rule 8).
    """
    # Arithmetic sample mean: x_bar = (1 / n) * sum(x_i)
    # Source: ISO 3534-1 (Statistics - Vocabulary and symbols)
    mean = float(np.mean(values))
    if len(values) < MIN_RUNS_FOR_SD:
        return mean, None
    # Unbiased sample standard deviation (Bessel's correction, ddof=1):
    # s = sqrt(sum((x_i - x_bar)^2) / (n - 1)); only reported from n >= 3 valid runs, None for n <= 2
    # Source: ISO 3534-1 / Ph. Eur. 5.3 (Statistical analysis of results of biological assays and tests); AGENTS.md rule 8
    return mean, float(np.std(values, ddof=1))


# ----- Writing numbers as text -----

# ===== WRITE NUMBERS AS TEXT =====
# Rounds to fixed decimals only for display. The calculations use unrounded values.
def format_number(value: float, decimals: int = 2) -> str:
    """Formats a number with a fixed number of decimals, e.g. 3.14159 -> "3.14"."""
    return f"{value + 0.0:.{decimals}f}"


# Writes a number so that it fits into an input field again (no unnecessary zeros).
def format_input_number(value: float) -> str:
    """
    Formats a number for an input field: up to 12 significant digits and no
    trailing zeros, so nothing is lost when a file is loaded and saved again.
    """
    return f"{value + 0.0:.12g}"


# Formats one cell of the sieve table: 4 decimals, 6 for q3.
def format_table_cell(value, column_name: str) -> str:
    """Formats one cell of the sieve table: 4 decimals (6 for q3), trailing zeros removed."""
    if not isinstance(value, float):
        return str(value)
    decimals = 6 if "q3 [%/µm]" in column_name else 4
    text = f"{value:.{decimals}f}".rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text


# Turns a pandas table (DataFrame) into simple lists that the browser can show.
def table_from_dataframe(table: pd.DataFrame) -> tuple[list[str], list[list[str]]]:
    """Turns a pandas table into (column names, rows of text) for the web page."""
    headers = [str(column) for column in table.columns]
    rows = [
        [format_table_cell(record[header], header) for header in headers]
        for record in table.to_dict(orient="records")
    ]
    return headers, rows
