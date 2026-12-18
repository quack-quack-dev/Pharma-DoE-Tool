"""Shared pytest settings for the test suite."""


def pytest_addoption(parser):
    parser.addoption(
        "--update-snapshots",
        action="store_true",
        help="Rewrite the reference files in tests/snapshots/ from the current results.",
    )
