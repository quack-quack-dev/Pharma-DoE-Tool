# ===== PICTURES AND VIDEOS OF THE EXPERIMENTS =====
# WHAT: Finds the files in the folder media/ and sends them safely to the browser.
# USED BY: server.py (addresses /api/media and /media/...).
# IN THE APP: fold-out area with the experiment sketches at the bottom of tabs 1 to 3.
# MAIN FUNCTIONS: resolve_media_file(), list_available_media().
"""
Finds the explanatory pictures, videos and PDF files in the media/ folder.

The web page asks for the list of files (`list_available_media`) and then loads
single files (`resolve_media_file`). A missing media/ folder is not an error:
the page then simply shows no pictures.
"""

from __future__ import annotations

from pathlib import Path
from urllib.parse import quote, unquote

from .paths import bundled_media_dir, executable_base_dir

# ===== WHICH FILE TYPES ARE ALLOWED? =====
# Only file endings in this list are sent; everything else is refused.
# File endings that may be shown, with the content type the browser needs
ALLOWED_MEDIA_TYPES = {
    ".svg": "image/svg+xml; charset=utf-8",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".mp4": "video/mp4",
    ".webm": "video/webm",
    ".pdf": "application/pdf",
}

VIDEO_SUFFIXES = (".mp4", ".webm")

# The start of the file name decides which experiment a picture belongs to (sieve, carr, angle, flow).
# A file belongs to an experiment when its name starts with one of these words,
# or when it lies in a folder with one of these names.
# Source: Group 5 Experiment Module Mapping (Ph. Eur. 2.9.16, 2.9.34, 2.9.36, 2.9.38)
EXPERIMENT_MEDIA_PREFIXES = {
    "sieve": ("sieve_analysis", "sieve"),
    "carr": ("carr_hausner", "carr", "density", "hausner"),
    "angle": ("angle_of_repose", "angle", "repose"),
    "flow": ("orifice_flow", "flow_rate", "orifice", "flow"),
}


# =============================================================================
# Where the media files lie
# =============================================================================

# OUTPUT: list of folders that may hold pictures. The folder next to the program comes first.
def get_media_roots() -> list[Path]:
    """
    Returns the folders that may hold media files, the most important first:
    the media/ folder next to the script or executable (a user can add files
    there), then the media/ folder packed into the executable.
    """
    roots = [executable_base_dir() / "media"]
    bundled = bundled_media_dir()
    if bundled is not None and bundled != roots[0]:
        roots.append(bundled)
    return roots


# OUTPUT: only the folders that really exist, without duplicates.
def existing_media_roots() -> list[Path]:
    """Returns those media folders that really exist, without doubles."""
    existing = []
    for root in get_media_roots():
        try:
            resolved = root.resolve()
            if resolved.is_dir() and resolved not in existing:
                existing.append(resolved)
        except OSError:
            continue
    return existing


# OUTPUT: True for hidden files (name starts with a dot). These are never shown.
def is_hidden(relative_path: Path) -> bool:
    """True when the file or one of its folders starts with a dot (for example .DS_Store)."""
    for part in relative_path.parts:
        if part.startswith("."):
            return True
    return False


# =============================================================================
# Serving one file
# =============================================================================

# ===== SAFETY CHECK FOR A REQUESTED FILE =====
# INPUT: file name requested by the browser. OUTPUT: (path, file type) or None.
# WHY: Tricks such as "../" must not make files outside media/ readable.
def resolve_media_file(rel_path: str) -> tuple[Path, str] | None:
    """
    Finds the file for a requested path such as "sieve_analysis.svg".

    Returns (full path, content type), or None when the file does not exist or
    may not be shown. Only files inside a media folder with an allowed ending
    are served; "../", absolute paths, backslashes and hidden files are refused.
    """
    if not rel_path:
        return None

    # The browser sends special characters encoded ("%2e%2e" is ".."), so decode before checking
    decoded = unquote(rel_path)
    if "\x00" in decoded or "\\" in decoded or decoded.startswith("/"):
        return None
    relative = Path(decoded)
    if relative.is_absolute() or ".." in relative.parts or is_hidden(relative):
        return None

    for media_root in existing_media_roots():
        try:
            candidate = (media_root / relative).resolve()
            # Raises ValueError when a link leads out of the media folder
            candidate.relative_to(media_root)
            if not candidate.is_file():
                continue
        except (OSError, ValueError):
            continue

        content_type = ALLOWED_MEDIA_TYPES.get(candidate.suffix.lower())
        if content_type is not None:
            return candidate, content_type
    return None


# =============================================================================
# Listing all files
# =============================================================================

# OUTPUT: all allowed media files in alphabetical order.
def find_media_files(media_roots: list[Path]) -> list[Path]:
    """
    Returns the relative paths of all media files in the given folders, sorted by name.
    Hidden files and files with other endings are skipped. A file found in an
    earlier folder hides a file with the same relative path in a later one.
    """
    found = {}  # lower-case relative path -> relative path
    for media_root in media_roots:
        try:
            entries = sorted(media_root.rglob("*"), key=lambda path: path.as_posix().lower())
        except OSError:
            entries = []

        for entry in entries:
            try:
                if not entry.is_file():
                    continue
                # Raises ValueError when a link leads out of the media folder
                relative = entry.resolve().relative_to(media_root)
            except (OSError, ValueError):
                continue
            if is_hidden(relative) or relative.suffix.lower() not in ALLOWED_MEDIA_TYPES:
                continue
            found.setdefault(relative.as_posix().lower(), relative)

    return [found[name] for name in sorted(found)]


# OUTPUT: "image", "video" or "pdf"; the page uses it to decide how to show the file.
def media_kind(suffix: str) -> str:
    """Says how the web page shows a file with this ending: "image", "video" or "pdf"."""
    if suffix in VIDEO_SUFFIXES:
        return "video"
    if suffix == ".pdf":
        return "pdf"
    return "image"


# Turns the file name into a readable title, e.g. angle_of_repose.svg -> Angle Of Repose.
def media_label(relative: Path) -> str:
    """Makes a readable title from a file name: "angle_of_repose.svg" -> "Angle Of Repose"."""
    words = relative.stem.replace("_", " ").replace("-", " ").split()
    if not words:
        return relative.as_posix()
    return " ".join(word.capitalize() for word in words)


# OUTPUT: the experiments for which this file is shown.
def experiments_of(relative: Path) -> list[str]:
    """Returns the experiments ("sieve", "carr", ...) a media file belongs to."""
    file_name = relative.stem.lower()
    folders = [part.lower() for part in relative.parts[:-1]]
    matching = []
    for experiment, prefixes in EXPERIMENT_MEDIA_PREFIXES.items():
        for prefix in prefixes:
            if file_name.startswith(prefix) or prefix in folders:
                matching.append(experiment)
                break
    return matching


# ===== ANSWER FOR /api/media =====
# OUTPUT: all files, and the same files sorted by experiment. app.js builds the picture areas from it.
def list_available_media() -> dict:
    """
    Answer of /api/media: all media files, and the same files sorted by experiment.
    Never fails: without a media/ folder the lists are empty and "media_dir_exists" is False.
    """
    media_roots = existing_media_roots()
    experiments = {experiment: [] for experiment in EXPERIMENT_MEDIA_PREFIXES}
    all_files = []

    for relative in find_media_files(media_roots):
        file_name = relative.as_posix()
        item = {
            "filename": file_name,
            "label": media_label(relative),
            "kind": media_kind(relative.suffix.lower()),
            "url": "/media/" + quote(file_name, safe="/"),
        }
        all_files.append(item)
        for experiment in experiments_of(relative):
            experiments[experiment].append(item)

    return {
        "ok": True,
        "media_dir_exists": bool(media_roots),
        "experiments": experiments,
        "all_files": all_files,
    }
