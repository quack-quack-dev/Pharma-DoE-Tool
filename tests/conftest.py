# ===== SETTINGS FOR ALL TESTS =====
# WHAT: pytest (tool for automatic tests) loads this file by itself before all others.
# IMPORTANT: It only holds the option --update-snapshots, which rewrites the reference files.
"""Shared pytest settings for the test suite."""


def pytest_addoption(parser):
    parser.addoption(
        "--update-snapshots",
        action="store_true",
        help="Rewrite the reference files in tests/snapshots/ from the current results.",
    )
