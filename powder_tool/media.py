"""Finds the explanatory pictures and videos in the media/ folder."""

from __future__ import annotations

from pathlib import Path
from urllib.parse import quote
from urllib.parse import unquote
import sys

from .paths import _get_bundled_media_dir, _get_executable_base_dir


def _resolve_default_media_dir() -> Path:
    """
    Resolves the default media/ directory dynamically relative to the script or
    PyInstaller executable: prefers an external media/ folder beside the binary
    when present, falling back to bundled sys._MEIPASS/media in frozen mode.
    """
    # Source: Group 5 Dynamic Relative Path & Offline Bundle Specification (Rule #2)
    external_media = _get_executable_base_dir() / "media"
    try:
        if external_media.is_dir():
            return external_media
    except OSError:
        pass

    bundled_media = _get_bundled_media_dir()
    if bundled_media is not None:
        try:
            if bundled_media.is_dir():
                return bundled_media
        except OSError:
            pass

    return external_media


# Source: Python Standard Library (pathlib) & PyInstaller Runtime Specification — dynamic relative paths
# Always resolves media/ relative to the script or executable (never hardcoded absolute paths).
SCRIPT_DIR: Path = _get_executable_base_dir()


MEDIA_DIR: Path = _resolve_default_media_dir()


_INITIAL_MEDIA_DIR: Path = MEDIA_DIR


# Source: IANA Media Types (RFC 6838) — offline MIME mapping for external media/ assets
ALLOWED_MEDIA_TYPES: dict[str, str] = {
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


# Source: Group 5 Experiment Module Mapping (Ph. Eur. 2.9.16, 2.9.34, 2.9.36, 2.9.38)
EXPERIMENT_MEDIA_PREFIXES: dict[str, tuple[str, ...]] = {
    "sieve": ("sieve_analysis", "sieve"),
    "carr": ("carr_hausner", "carr", "density", "hausner"),
    "angle": ("angle_of_repose", "angle", "repose"),
    "flow": ("orifice_flow", "flow_rate", "orifice", "flow"),
    "batch": ("batch_flowability", "batch"),
}


def _media_kind_for_suffix(suffix: str) -> str:
    """Maps a validated lowercase file extension to a UI rendering category."""
    if suffix in (".mp4", ".webm"):
        return "video"
    if suffix == ".pdf":
        return "pdf"
    return "image"


def _humanize_media_label(rel_posix: str) -> str:
    """Creates a clean display label from a relative media path."""
    stem = Path(rel_posix).stem.replace("_", " ").replace("-", " ").strip()
    return " ".join(word.capitalize() for word in stem.split()) if stem else rel_posix


def get_media_roots() -> list[Path]:
    """
    Returns ordered candidate media/ root directories (highest priority first):
      - If MEDIA_DIR was explicitly reassigned (e.g., in tests), uses [MEDIA_DIR].
      - In frozen PyInstaller mode, checks external media/ beside the executable
        (or beside the macOS .app bundle) first so optional user-added files override
        or extend defaults, then falls back to bundled sys._MEIPASS/media so single-file
        executables work 100% standalone with zero external folders.
      - In standard Python script mode, checks [SCRIPT_DIR / 'media'].
    """
    # Source: Group 5 Dynamic Relative Path & PyInstaller Packaging Specification (Rule #2)
    if MEDIA_DIR != _INITIAL_MEDIA_DIR:
        return [MEDIA_DIR]

    if getattr(sys, "frozen", False):
        roots: list[Path] = []
        external_media = _get_executable_base_dir() / "media"
        roots.append(external_media)
        bundled_media = _get_bundled_media_dir()
        if bundled_media is not None and bundled_media != external_media:
            roots.append(bundled_media)
        return roots

    return [_get_executable_base_dir() / "media"]


def resolve_media_file(rel_path: str) -> tuple[Path, str] | None:
    """
    Resolves a requested relative path strictly inside active media/ roots
    (external media/ beside script/executable, falling back to bundled
    sys._MEIPASS/media in PyInstaller frozen mode) without hardcoded absolute
    paths. Blocks directory traversal, symlinks escaping media/, and disallowed
    file extensions.
    """
    if not isinstance(rel_path, str) or not rel_path:
        return None

    decoded = unquote(rel_path)
    if "\x00" in decoded or "\\" in decoded or decoded.startswith("/"):
        return None

    rel_candidate = Path(decoded)
    if rel_candidate.is_absolute() or ".." in rel_candidate.parts:
        return None

    # Hide dotfiles / hidden path segments consistently with list_available_media()
    if any(part.startswith(".") for part in rel_candidate.parts):
        return None

    for raw_root in get_media_roots():
        try:
            media_root = raw_root.resolve()
            if not media_root.is_dir():
                continue
            candidate = (media_root / rel_candidate).resolve()
            # Strict containment check prevents any path traversal or symlink escape
            candidate.relative_to(media_root)
        except (OSError, ValueError):
            continue

        if not candidate.is_file():
            continue

        suffix = candidate.suffix.lower()
        content_type = ALLOWED_MEDIA_TYPES.get(suffix)
        if content_type is None:
            continue

        return candidate, content_type

    return None


def list_available_media() -> dict:
    """
    Scans active media/ directory roots dynamically relative to the running script
    or PyInstaller bundle and categorizes discovered offline media files by
    experiment tab. Never crashes if media/ is absent or unreadable.
    """
    experiments: dict[str, list[dict]] = {key: [] for key in EXPERIMENT_MEDIA_PREFIXES}
    all_files: list[dict] = []
    valid_roots: list[Path] = []

    for raw_root in get_media_roots():
        try:
            resolved_root = raw_root.resolve()
            if resolved_root.is_dir() and resolved_root not in valid_roots:
                valid_roots.append(resolved_root)
        except OSError:
            continue

    if not valid_roots:
        return {
            "ok": True,
            "media_dir_exists": False,
            "experiments": experiments,
            "all_files": all_files,
        }

    seen_rel_paths: set[str] = set()
    discovered_items: list[tuple[str, Path, Path]] = []

    for media_root in valid_roots:
        try:
            entries = sorted(media_root.rglob("*"), key=lambda p: p.as_posix().lower())
        except OSError:
            entries = []

        for entry in entries:
            try:
                if not entry.is_file():
                    continue
                resolved = entry.resolve()
                rel_path = resolved.relative_to(media_root)
            except (OSError, ValueError):
                continue

            # Skip hidden files or dotfiles (e.g., .DS_Store)
            if any(part.startswith(".") for part in rel_path.parts):
                continue

            suffix = resolved.suffix.lower()
            if suffix not in ALLOWED_MEDIA_TYPES:
                continue

            rel_posix = rel_path.as_posix()
            dedup_key = rel_posix.lower()
            if dedup_key in seen_rel_paths:
                continue
            seen_rel_paths.add(dedup_key)
            discovered_items.append((rel_posix, rel_path, resolved))

    discovered_items.sort(key=lambda tup: tup[0].lower())

    for rel_posix, rel_path, resolved in discovered_items:
        suffix = resolved.suffix.lower()
        item = {
            "filename": rel_posix,
            "label": _humanize_media_label(rel_posix),
            "kind": _media_kind_for_suffix(suffix),
            "url": "/media/" + quote(rel_posix, safe="/"),
        }
        all_files.append(item)

        stem_lower = resolved.stem.lower()
        parts_lower = [p.lower() for p in rel_path.parts[:-1]]
        for exp_key, prefixes in EXPERIMENT_MEDIA_PREFIXES.items():
            if any(
                stem_lower.startswith(pref) or pref in parts_lower
                for pref in prefixes
            ):
                experiments[exp_key].append(item)

    return {
        "ok": True,
        "media_dir_exists": True,
        "experiments": experiments,
        "all_files": all_files,
    }
