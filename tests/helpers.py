# ===== HELPER FUNCTIONS FOR THE TESTS =====
# WHAT: Runs calculations exactly like the web page does, only without the server.
# USED BY: almost all test files. MAIN FUNCTIONS: call(), check_snapshot().
"""
Helpers shared by all tests.

`call(route, payload)` runs one calculation exactly as the web page does, but
without starting the server. `check_snapshot` compares a result with a stored
reference file, so any accidental change of a number makes a test fail.
"""

import base64
import io
import json
import re
import zipfile
from pathlib import Path

from powder_tool.api import CALCULATIONS

REPO_DIR = Path(__file__).resolve().parent.parent
SAMPLE_DIR = REPO_DIR / "sample_data"
SNAPSHOT_DIR = Path(__file__).resolve().parent / "snapshots"

PNG_START = "iVBORw0KGgo"  # every base64-encoded PNG file starts with these characters
SIGNIFICANT_DIGITS = 10    # enough to catch real changes, tolerant of tiny platform differences


# INPUT: address and data. OUTPUT: answer of the matching run_...() function in api.py.
def call(route: str, payload: dict) -> dict:
    """Runs the calculation behind one /api/... route and returns its answer."""
    return CALCULATIONS[route](payload)


def sample_text(file_name: str) -> str:
    """Returns the text of one file in sample_data/."""
    return (SAMPLE_DIR / file_name).read_text(encoding="utf-8")


def sample_rows(file_name: str) -> list:
    """Returns the sieve table rows of a sample CSV, as the web page would send them."""
    return call("/api/read_sieve_csv", {"text": sample_text(file_name)})["rows"]


def unzip(zip_base64: str) -> dict:
    """Unpacks a base64 ZIP archive into {file name: bytes}."""
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(zip_base64))) as archive:
        return {name: archive.read(name) for name in archive.namelist()}


def _hide_times(text: str) -> str:
    """Replaces dates and times, which differ on every run."""
    text = re.sub(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}", "<time>", text)
    return re.sub(r"\d{8}_\d{4}", "<time>", text)


def simplify(value, key: str = ""):
    """
    Makes a result comparable: images become "<png>", ZIP archives become a list
    of their files, times are hidden and numbers are rounded to 10 digits.

    The curve fingerprint "signature" becomes "<signature>". It is built from
    the unrounded Q3 values, and their last digit depends on the Python version
    (since Python 3.12 the built-in sum() adds floats more accurately). It is
    tested in tests/test_sieve.py instead.
    """
    if isinstance(value, dict):
        return {k: simplify(v, k) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [simplify(v, key) for v in value]
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, float):
        return float(f"{value:.{SIGNIFICANT_DIGITS}g}")
    if isinstance(value, str):
        if key == "signature":
            return "<signature>"
        if key == "zip":
            return {name: simplify_file(name, data) for name, data in sorted(unzip(value).items())}
        if key == "pdf":
            return "<pdf>"
        if value.startswith(PNG_START):
            return "<png>"
        return _hide_times(value)
    return value


def simplify_file(name: str, data: bytes):
    """Text files in a ZIP are compared by content, images only by their presence."""
    if name.endswith(".png"):
        return "<png>"
    return _hide_times(data.decode("utf-8"))


# ===== COMPARISON WITH STORED RESULTS =====
# Snapshot = earlier answer that was stored. If a number changes, the test fails.
def check_snapshot(request, name: str, result) -> None:
    """Compares `result` with tests/snapshots/<name>.json (or writes it with --update-snapshots)."""
    path = SNAPSHOT_DIR / f"{name}.json"
    text = json.dumps(simplify(result), indent=1, ensure_ascii=False, sort_keys=True) + "\n"
    if request.config.getoption("--update-snapshots"):
        path.write_text(text, encoding="utf-8")
        return
    assert path.exists(), f"No reference file {path.name}. Run: pytest --update-snapshots"
    assert json.loads(text) == json.loads(path.read_text(encoding="utf-8"))
