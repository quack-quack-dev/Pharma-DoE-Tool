# WHAT: Turns the folder doe/ into a sub-package (DoE = design of experiments, statistical planning of tests).
# Passes only two functions on to the outside: create a plan and analyse the results.
# USED BY: powder_tool/api.py.
"""Design of Experiments (DoE)."""

from .api import run_doe_analyze, run_doe_design

__all__ = ["run_doe_analyze", "run_doe_design"]
