"""Report files: metadata lines, ZIP archives and PDF conversion."""

from __future__ import annotations

from datetime import datetime
import base64
import hashlib
import io
import json
import re
import zipfile

from .sieve import balance_warning
from .numeric import parse_finite_float


# Source: Group 5 Software Versioning Metadata (embedded in exported PNG/ZIP reports)
TOOL_VERSION = "Group 5 Powder Characterization Tool v1.3"


def _safe_filename(name: str) -> str:
    """Sanitizes a batch display name into a portable ASCII ZIP/PNG filename stem."""
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", str(name)).strip("_") or "batch"


def _hash_sieve_rows(mesh: list[float], empty: list[float], full: list[float]) -> str:
    """Computes a deterministic 12-hex-character SHA-256 fingerprint of raw sieve measurements."""
    # Source: FIPS 180-4 (SHA-256 cryptographic hash for data traceability in exported reports)
    return hashlib.sha256(json.dumps([mesh, empty, full]).encode("utf-8")).hexdigest()[:12]


def _details_text(details: dict[str, str]) -> str:
    """Formats cleaned formulation metadata dictionary as a single semicolon-separated line."""
    return "; ".join(f"{k}: {v}" for k, v in details.items())


def _meta_lines(
    name: str,
    mesh: list[float],
    empty: list[float],
    full: list[float],
    metrics: dict,
    bal: dict | None,
    details: dict[str, str],
    flow: dict | None = None,
) -> list[str]:
    """Builds traceable metadata footer lines for exported plots and metadata.txt."""
    lines = [
        f"{TOOL_VERSION} | created {datetime.now():%Y-%m-%d %H:%M}",
        f"Sample: {name} | interpolation: {metrics['interpolation_mode']} | x_max: {metrics['x_max_um']:g} um"
        f" | data hash: {_hash_sieve_rows(mesh, empty, full)}",
        f"D10/D50/D90: {metrics['D10_um']:.1f} / {metrics['D50_um']:.1f} / {metrics['D90_um']:.1f} um"
        f" | relative span: {metrics['relative_span']:.3f} | retained mass: {metrics['total_mass_g']:.2f} g",
    ]
    if bal is not None:
        loss_flag = f" [{balance_warning(bal)}]" if balance_warning(bal) else ""
        lines.append(
            f"Initial mass: {bal['initial']:.2f} g | lost: {bal['lost']:.2f} g"
            f" | recovery: {bal['recovery_pct']:.1f} %{loss_flag}"
        )
    if flow:
        parts = []
        if "carr" in flow:
            parts.append(
                f"Carr {flow['carr']:.1f} % ({flow['carr_rating']}) | "
                f"Hausner {flow['hausner']:.3f} ({flow['hausner_rating']})"
            )
        if "aor" in flow:
            parts.append(f"angle of repose {flow['aor']:.1f} deg ({flow['aor_rating']})")
        if parts:
            lines.append("Flow: " + " | ".join(parts))
    if details:
        lines.append("Details: " + _details_text(details))
    return lines


def _zip_b64(files: dict[str, bytes]) -> str:
    """Bundles in-memory byte files into a compressed ZIP archive encoded as base64 ASCII."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in files.items():
            zf.writestr(name, data)
    return base64.b64encode(buf.getvalue()).decode("ascii")


# Export resolution bounds for the PDF converter (DPI) and physical size (inch)
EXPORT_MIN_DPI = 36.0


EXPORT_MAX_DPI = 1200.0


EXPORT_MAX_INCH = 60.0


# Safe relative ZIP member names for customized graph bundles (no traversal, no absolute paths)
_ZIP_MEMBER_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_. ()+\-]{0,120}(/[A-Za-z0-9_][A-Za-z0-9_. ()+\-]{0,120}){0,3}$")


def _pdf_from_png(png_bytes: bytes, dpi: float) -> bytes:
    """Raster PDF fallback via Pillow (bundled with Matplotlib); page size = pixels / dpi."""
    from PIL import Image  # Matplotlib hard dependency (always present when Matplotlib is)
    with Image.open(io.BytesIO(png_bytes)) as img:
        img.load()
        if img.mode in ("RGBA", "LA", "P"):
            rgba = img.convert("RGBA")
            background = Image.new("RGB", rgba.size, (255, 255, 255))
            background.paste(rgba, mask=rgba.split()[-1])
            rgb = background
        else:
            rgb = img.convert("RGB")
        out = io.BytesIO()
        rgb.save(out, format="PDF", resolution=float(dpi))
        return out.getvalue()


def run_export_pdf(inputs: dict) -> dict:
    """
    API adapter for `/api/export_pdf`. Converts a customized interactive graph to PDF:
      1. vector PDF from the client-generated SVG via cairosvg (optional dependency), else
      2. vector PDF via svglib + reportlab (optional dependency), else
      3. raster PDF from the client-generated high-resolution PNG via Pillow.
    The method actually used is reported back to the user. Never modifies data.
    """
    dpi = parse_finite_float(inputs.get("dpi", 300), "Export resolution [dpi]")
    if not (EXPORT_MIN_DPI <= dpi <= EXPORT_MAX_DPI):
        raise ValueError(f"Export resolution must be between {EXPORT_MIN_DPI:g} and {EXPORT_MAX_DPI:g} dpi.")
    svg = inputs.get("svg")
    png_b64 = inputs.get("png")
    want_vector = inputs.get("vector", True) is not False
    notes: list[str] = []

    if want_vector and isinstance(svg, str) and svg.strip():
        svg_bytes = svg.encode("utf-8")
        try:
            import cairosvg  # type: ignore[import-not-found]
            pdf = cairosvg.svg2pdf(bytestring=svg_bytes)
            return {"ok": True, "pdf": base64.b64encode(pdf).decode("ascii"), "vector": True, "method": "cairosvg (vector)"}
        except ImportError:
            notes.append("cairosvg not installed")
        except Exception as exc:  # noqa: BLE001 - optional converter failure falls through to next method
            notes.append(f"cairosvg failed ({exc})")
        try:
            from svglib.svglib import svg2rlg  # type: ignore[import-not-found]
            from reportlab.graphics import renderPDF  # type: ignore[import-not-found]
            drawing = svg2rlg(io.BytesIO(svg_bytes))
            if drawing is None:
                raise ValueError("svglib could not parse the SVG")
            pdf = renderPDF.drawToString(drawing)
            return {"ok": True, "pdf": base64.b64encode(pdf).decode("ascii"), "vector": True, "method": "svglib/reportlab (vector)"}
        except ImportError:
            notes.append("svglib/reportlab not installed")
        except Exception as exc:  # noqa: BLE001
            notes.append(f"svglib failed ({exc})")

    if not isinstance(png_b64, str) or not png_b64.strip():
        raise ValueError("No vector converter available and no PNG fallback image supplied.")
    try:
        png_bytes = base64.b64decode(png_b64, validate=True)
    except (ValueError, TypeError) as exc:
        raise ValueError("PNG fallback image is not valid base64.") from exc
    try:
        pdf = _pdf_from_png(png_bytes, dpi)
    except Exception as exc:  # Pillow raises several error types for damaged image files
        raise ValueError(f"The graph image could not be read as a PNG file ({type(exc).__name__}).") from exc
    method = f"Pillow (raster, {dpi:g} dpi)"
    if notes:
        method += " — vector converter unavailable: " + "; ".join(notes)
    return {"ok": True, "pdf": base64.b64encode(pdf).decode("ascii"), "vector": False, "method": method}


def run_zip_bundle(inputs: dict) -> dict:
    """
    API adapter for `/api/zip_bundle`. Merges an existing report ZIP (as produced by
    /api/sieve_report or /api/compare, base64) with client-rendered customized graph files
    (PNG/SVG/JSON) under safe relative member names. Existing members are kept unchanged.
    """
    files: dict[str, bytes] = {}
    base = inputs.get("base_zip")
    if isinstance(base, str) and base.strip():
        try:
            raw = base64.b64decode(base, validate=True)
            with zipfile.ZipFile(io.BytesIO(raw)) as zf:
                for info in zf.infolist():
                    if info.is_dir():
                        continue
                    files[info.filename] = zf.read(info)
        except (ValueError, zipfile.BadZipFile) as exc:
            raise ValueError(f"Base ZIP archive is invalid: {exc}") from exc

    extra = inputs.get("files")
    if not isinstance(extra, list):
        raise ValueError("'files' must be a list of {name, b64 | text} objects.")
    for item in extra:
        if not isinstance(item, dict):
            raise ValueError("Each file entry must be an object.")
        name = str(item.get("name", ""))
        if not _ZIP_MEMBER_RE.match(name) or ".." in name:
            raise ValueError(f"Unsafe or invalid file name in bundle: {name!r}.")
        if isinstance(item.get("b64"), str):
            try:
                data = base64.b64decode(item["b64"], validate=True)
            except (ValueError, TypeError) as exc:
                raise ValueError(f"{name}: invalid base64 content.") from exc
        elif isinstance(item.get("text"), str):
            data = item["text"].encode("utf-8")
        else:
            raise ValueError(f"{name}: missing content.")
        files[name] = data

    zip_name = _safe_filename(str(inputs.get("zip_name") or f"graphs_{datetime.now():%Y%m%d_%H%M}"))
    if not zip_name.lower().endswith(".zip"):
        zip_name += ".zip"
    return {"ok": True, "zip": _zip_b64(files), "zip_name": zip_name}
