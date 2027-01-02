#!/usr/bin/env python3
# ===== START FILE OF THE PROGRAM =====
# WHAT: This is the file you start (double-click or "python Group_5_tool.py"). It calculates nothing itself.
# FLOW: secure the output channels -> check the packages -> start main() in powder_tool/server.py.
# MAIN FUNCTIONS: check_dependencies() and the start block at the very bottom (if __name__ == "__main__").
# USED BY: nothing inside the program; only tests/test_server.py imports it for testing.
"""
Group 5 Powder Characterization Tool (HHU Düsseldorf)

Start file. Run it with:    python Group_5_tool.py

It opens a web page on this computer only (127.0.0.1) with four tabs:
Sieve Analysis, Sieve Comparison, Flowability Calculations and Design of Experiments.
The tool works without an internet connection.

Where the code lives:
    powder_tool/    the Python code (calculations, plots, web server)
    web/            the page shown in the browser (HTML, CSS, JavaScript)
    vendor/         Plotly.js for the interactive graphs
    media/          explanatory pictures shown in the tabs
    sample_data/    example CSV files
    tests/          automatic tests (run with: pytest)
"""

import importlib
import io
import multiprocessing
import sys

# ===== REQUIRED EXTRA PACKAGES =====
# Package = ready-made collection of code that is not part of Python itself.
# numpy = fast calculations, pandas = tables, matplotlib = charts as pictures.
REQUIRED_PACKAGES = ("numpy", "pandas", "matplotlib")


# ===== PROTECT THE PROGRAM WHEN THERE IS NO CONSOLE WINDOW =====
# The finished Windows file (.exe) has no black text window. A print() would then have no target and
# would crash. This class is a "silent target": it accepts text and does nothing with it.
class _SilentStream(io.TextIOBase):
    """Safe no-op text stream used when a windowed executable has no console attached."""

    encoding = "utf-8"

    def write(self, text: str) -> int:
        return len(text) if isinstance(text, str) else 0

    def flush(self) -> None:
        return None


# WHAT: Installs the silent target if there is no console. INPUT/OUTPUT: none.
def ensure_standard_streams() -> None:
    """Replaces missing stdout/stderr in console-less windowed builds so writes never fail."""
    if sys.stdout is None:
        sys.stdout = _SilentStream()
    if sys.stderr is None:
        sys.stderr = _SilentStream()


# WHAT: Changes the text on the start picture (splash) of the finished .exe. INPUT: the text.
# With a normal Python start nothing happens here. Errors are ignored on purpose (appearance only).
def update_startup_splash(status: str) -> None:
    """Updates the native PyInstaller splash screen caption when available."""
    if not getattr(sys, "frozen", False) and "pyi_splash" not in sys.modules:
        return
    try:
        import pyi_splash  # type: ignore[import-not-found]
        if pyi_splash.is_alive():
            clean = status.replace("(", "").replace(")", "")
            pyi_splash.update_text(clean)
    except Exception:
        pass


# ===== CHECK WHETHER ALL PACKAGES ARE INSTALLED =====
# WHAT: Tries to load every package. If one is missing, instructions are printed and the program ends.
# WHY: You get a clear message instead of a cryptic list of errors. OUTPUT: text only.
def check_dependencies() -> None:
    """Stops with a clear message when a required package is not installed."""
    missing = []
    for package in REQUIRED_PACKAGES:
        try:
            importlib.import_module(package)
        except ImportError:
            missing.append(package)
    if missing:
        print("Error: Missing required Python package(s): " + ", ".join(missing))
        print("Install them once using:")
        print("    pip install " + " ".join(REQUIRED_PACKAGES))
        sys.exit(1)


# ===== THE PROGRAM STARTS HERE =====
# This block runs only when the file is started directly, not when a test imports it.
# The server is imported only AFTER the package check, because it needs those packages itself.
if __name__ == "__main__":
    multiprocessing.freeze_support()  # needed by the packaged executable (PyInstaller)
    ensure_standard_streams()
    update_startup_splash("Loading scientific libraries...")
    check_dependencies()
    update_startup_splash("Starting local offline server...")
    from powder_tool.server import main
    main()

