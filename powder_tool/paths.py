# ===== WHERE ARE THE FOLDERS OF THE PROGRAM? =====
# WHAT: Finds the folders web/, vendor/, sample_data/ and media/, wherever the program is stored.
# WHY: As a Python script and as a finished .exe/.app the files are in different places.
# USED BY: server.py, api.py, media.py.
# MAIN FUNCTIONS: executable_base_dir(), bundled_media_dir(), get_resource_dir().
"""
Where the tool finds its own folders.

The tool runs in two ways: as a Python script (Group_5_tool.py) or as a
packaged executable built with PyInstaller. In both cases every folder is
found relative to the running program, never through a fixed absolute path
(AGENTS.md rule 2).
"""

from __future__ import annotations

import sys
from pathlib import Path

# This file lies in powder_tool/, one level below the start file Group_5_tool.py
PROJECT_DIR = Path(__file__).resolve().parent.parent


# ===== FOLDER THAT THE USER SEES =====
# OUTPUT: folder that holds Group_5_tool.py or the finished program file.
# "sys.frozen" is a mark set by PyInstaller (the tool that builds the .exe).
def executable_base_dir() -> Path:
    """
    Returns the folder a user sees the program in: the folder of Group_5_tool.py,
    or the folder of the packaged executable. A media/ folder placed there is found.
    """
    # PyInstaller sets sys.frozen in a packaged executable
    if not getattr(sys, "frozen", False):
        return PROJECT_DIR

    executable_dir = Path(sys.executable).resolve().parent
    # A macOS app is a folder: Name.app/Contents/MacOS/<program>. The user sees the folder around Name.app.
    inside_mac_app = (
        executable_dir.name == "MacOS"
        and executable_dir.parent.name == "Contents"
        and executable_dir.parent.parent.suffix.lower() == ".app"
    )
    if inside_mac_app:
        return executable_dir.parent.parent.parent
    return executable_dir


# OUTPUT: the media/ folder packed into the .exe, or None (= "nothing") with a normal Python start.
def bundled_media_dir() -> Path | None:
    """Returns the media/ folder packed into the executable, or None when running as a script."""
    # A packaged executable unpacks its files into a temporary folder named in sys._MEIPASS
    unpacked_dir = getattr(sys, "_MEIPASS", None)
    if not getattr(sys, "frozen", False) or not unpacked_dir:
        return None
    return Path(unpacked_dir).resolve() / "media"


# ===== FIND THE FOLDER WITH THE PROGRAM FILES =====
# INPUT: folder name, e.g. "web". OUTPUT: full path.
# Order: first inside the .exe, then next to it, otherwise next to Group_5_tool.py.
def get_resource_dir(name: str) -> Path:
    """
    Returns a folder that belongs to the tool itself (web/, vendor/, sample_data/):
    inside the packaged executable, next to the packaged executable, or next to Group_5_tool.py.
    """
    if getattr(sys, "frozen", False):
        unpacked_dir = getattr(sys, "_MEIPASS", None)
        if unpacked_dir:
            bundled = Path(unpacked_dir).resolve() / name
            if bundled.is_dir():
                return bundled
        external = executable_base_dir() / name
        if external.is_dir():
            return external
        if unpacked_dir:
            return Path(unpacked_dir).resolve() / name
        return external
    return PROJECT_DIR / name

