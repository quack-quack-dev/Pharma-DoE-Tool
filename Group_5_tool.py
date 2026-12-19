#!/usr/bin/env python3
"""
Group 5 Powder Characterization Tool (HHU Düsseldorf)

Start file. Run it with:    python Group_5_tool.py

It opens a web page on this computer only (127.0.0.1) with three tabs:
Sieve Analysis, Sieve Comparison and Flowability Calculations.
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
import multiprocessing
import sys

REQUIRED_PACKAGES = ("numpy", "pandas", "matplotlib")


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


if __name__ == "__main__":
    multiprocessing.freeze_support()  # needed by the packaged executable (PyInstaller)
    check_dependencies()
    from powder_tool.server import main
    main()
