"""Where the tool finds its own folders (next to the script, or inside the packaged executable)."""

from __future__ import annotations

from pathlib import Path
import sys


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
    # This file lies in powder_tool/, one level below the start file Group_5_tool.py
    return Path(__file__).resolve().parent.parent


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


def get_resource_dir(name: str) -> Path:
    """
    Returns a folder that belongs to the tool itself (web/, vendor/, sample_data/):
    next to Group_5_tool.py, or inside the PyInstaller bundle (sys._MEIPASS) when
    running as a packaged executable.
    """
    meipass = getattr(sys, "_MEIPASS", None)
    if getattr(sys, "frozen", False) and meipass:
        return Path(meipass).resolve() / name
    return Path(__file__).resolve().parent.parent / name
