# ===== EXPORT: METADATA, ZIP AND PDF =====
# WHAT: Writes down the details of an evaluation and packs files for download.
# Metadata = information about the evaluation (version, date, settings, data hash).
# USED BY: api.py, server.py (version), plots.py (version) and doe/api.py, doe/data_input.py.
# MAIN FUNCTIONS: metadata_lines(), zip_base64(), run_zip_bundle(), run_export_pdf().
"""
Report files: the metadata lines printed under every exported plot, ZIP
archives, and the conversion of a customized graph to PDF.

Words used here:
    metadata lines   short text lines that say which tool version, which data and
                     which settings produced a picture (so a result can be traced back)
    data hash        a 12-character fingerprint of the raw sieve weights; two reports
                     with the same hash were calculated from the same numbers
    base64           binary files (PNG, PDF, ZIP) written as plain text, the form in
                     which they travel between the web page and this program
"""

from __future__ import annotations

from datetime import datetime
import base64
import hashlib
import io
import json
import re
import zipfile

from .numeric import parse_finite_float
from .sieve import balance_warning

# Name and version of the tool; shown in reports, pictures and metadata.txt.
# Name and version of the tool, written into every exported PNG and ZIP report
TOOL_VERSION = "Group 5 Powder Characterization Tool v1.3"

# Allowed resolution of an exported PDF [dpi]
EXPORT_MIN_DPI = 36.0
EXPORT_MAX_DPI = 1200.0

# File names allowed inside a ZIP bundle: letters, digits and a few signs, at most three
# folders deep. This keeps out absolute paths and names that climb out of the archive ("../").
ZIP_NAME_PART = r"[A-Za-z0-9_][A-Za-z0-9_. ()+\-]{0,120}"
ZIP_MEMBER_NAME = re.compile("^" + ZIP_NAME_PART + "(/" + ZIP_NAME_PART + "){0,3}$")


# =============================================================================
# Metadata lines
# =============================================================================

# ===== METADATA OF AN EVALUATION =====
# Replaces special characters so that a batch name works as a file name.
def safe_filename(name: str) -> str:
    """Turns a batch name into a file name: everything except letters, digits, "_", "." and "-" becomes "_"."""
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", str(name)).strip("_") or "batch"


# WHAT: Builds a short fingerprint (hash) from the sieve data.
# MEANING: Equal data give equal hashes, so a picture can be traced back to its raw data.
def hash_sieve_rows(mesh: list[float], empty: list[float], full: list[float]) -> str:
    """Returns the data hash of a sieve stack: the first 12 characters of its SHA-256 fingerprint."""
    # The same numbers always give the same hash, on every computer
    return hashlib.sha256(json.dumps([mesh, empty, full]).encode("utf-8")).hexdigest()[:12]


# OUTPUT: the formulation details in one line.
def details_text(details: dict[str, str]) -> str:
    """Writes the formulation details in one line, e.g. "API: Ibuprofen; Binder: PVP"."""
    return "; ".join(f"{name}: {value}" for name, value in details.items())


# OUTPUT: the flow results in one line.
def flow_line(flow: dict) -> str:
    """Returns the metadata line with the flowability results, or "" when there are none."""
    parts = []
    if "carr" in flow:
        parts.append(
            f"Carr {flow['carr']:.1f} % ({flow['carr_rating']}) | "
            f"Hausner {flow['hausner']:.3f} ({flow['hausner_rating']})"
        )
    if "aor" in flow:
        parts.append(f"angle of repose {flow['aor']:.1f} deg ({flow['aor_rating']})")
    if not parts:
        return ""
    return "Flow: " + " | ".join(parts)


# INPUT: raw data and results. OUTPUT: lines of text for metadata.txt and the edge of the pictures.
# IN THE APP: card with the metadata in the report of tab 1.
def metadata_lines(
    name: str,
    mesh: list[float],
    empty: list[float],
    full: list[float],
    metrics: dict,
    balance: dict | None,
    details: dict[str, str],
    flow: dict | None = None,
) -> list[str]:
    """
    Returns the metadata lines of one sieve analysis for plots and metadata.txt:
    tool version and time, sample and settings, the results, and (when given)
    the powder balance, the flowability results (rounded) and the formulation details.
    """
    lines = [
        f"{TOOL_VERSION} | created {datetime.now():%Y-%m-%d %H:%M}",
        f"Sample: {name} | interpolation: {metrics['interpolation_mode']} | x_max: {metrics['x_max_um']:g} um"
        f" | data hash: {hash_sieve_rows(mesh, empty, full)}",
        f"D10/D50/D90: {metrics['D10_um']:.1f} / {metrics['D50_um']:.1f} / {metrics['D90_um']:.1f} um"
        f" | relative span: {metrics['relative_span']:.3f} | retained mass: {metrics['total_mass_g']:.2f} g",
    ]
    if balance is not None:
        warning = balance_warning(balance)
        loss_flag = f" [{warning}]" if warning else ""
        lines.append(
            f"Initial mass: {balance['initial']:.2f} g | lost: {balance['lost']:.2f} g"
            f" | recovery: {balance['recovery_pct']:.1f} %{loss_flag}"
        )
    if flow:
        line = flow_line(flow)
        if line:
            lines.append(line)
    if details:
        lines.append("Details: " + details_text(details))
    return lines


# =============================================================================
# ZIP archives
# =============================================================================

# ===== BUILD ZIP FILES =====
# INPUT: file names with content. OUTPUT: ZIP file as text (base64) for the browser.
def zip_base64(files: dict[str, bytes]) -> str:
    """Packs files {name: content} into one ZIP archive and returns it as base64 text."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return base64.b64encode(buffer.getvalue()).decode("ascii")


# Unpacks the existing report so that more files can be added.
def read_base_zip(base_zip) -> dict[str, bytes]:
    """
    Unpacks the report ZIP (base64 text) that the bundle starts from.
    Returns {file name: content}; nothing when no ZIP was sent.
    """
    files = {}
    if not isinstance(base_zip, str) or not base_zip.strip():
        return files
    try:
        raw = base64.b64decode(base_zip, validate=True)
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            for member in archive.infolist():
                if not member.is_dir():
                    files[member.filename] = archive.read(member)
    except Exception as exc:  # a damaged ZIP file can fail in many ways while it is unpacked
        raise ValueError(f"Base ZIP archive is invalid: {exc}") from exc
    return files


# Checks the additional files; dangerous file names such as "../x" are refused.
def read_extra_files(extra) -> dict[str, bytes]:
    """
    Reads the files the web page wants to add to a bundle: a list of
    {"name": ..., "b64": ...} or {"name": ..., "text": ...}.
    Returns {file name: content}. Unsafe names and missing content raise a ValueError.
    """
    if not isinstance(extra, list):
        raise ValueError("'files' must be a list of {name, b64 | text} objects.")
    files = {}
    for item in extra:
        if not isinstance(item, dict):
            raise ValueError("Each file entry must be an object.")
        name = str(item.get("name", ""))
        if not ZIP_MEMBER_NAME.match(name) or ".." in name:
            raise ValueError(f"Unsafe or invalid file name in bundle: {name!r}.")
        if isinstance(item.get("b64"), str):
            try:
                content = base64.b64decode(item["b64"], validate=True)
            except (ValueError, TypeError) as exc:
                raise ValueError(f"{name}: invalid base64 content.") from exc
        elif isinstance(item.get("text"), str):
            content = item["text"].encode("utf-8")
        else:
            raise ValueError(f"{name}: missing content.")
        files[name] = content
    return files


# Address /api/zip_bundle: adds graphs you customized to the ZIP file.
def run_zip_bundle(inputs: dict) -> dict:
    """
    Answers `/api/zip_bundle`: adds customized graph files (PNG, SVG, JSON) drawn
    by the web page to an existing report ZIP and returns the new ZIP.
    A file of the report is only replaced when a new file has the same name.
    """
    files = read_base_zip(inputs.get("base_zip"))
    files.update(read_extra_files(inputs.get("files")))

    zip_name = safe_filename(str(inputs.get("zip_name") or f"graphs_{datetime.now():%Y%m%d_%H%M}"))
    if not zip_name.lower().endswith(".zip"):
        zip_name += ".zip"
    return {"ok": True, "zip": zip_base64(files), "zip_name": zip_name}


# =============================================================================
# PDF export of a customized graph
# =============================================================================

# ===== PDF EXPORT OF A GRAPH =====
# Way 1: sharp vector PDF with the optional package cairosvg.
def pdf_with_cairosvg(svg_bytes: bytes) -> bytes:
    """Converts an SVG drawing to a vector PDF with the optional package cairosvg."""
    import cairosvg  # type: ignore[import-not-found]  # optional: imported only when needed
    return cairosvg.svg2pdf(bytestring=svg_bytes)


# Way 2: vector PDF with the optional packages svglib and reportlab.
def pdf_with_svglib(svg_bytes: bytes) -> bytes:
    """Converts an SVG drawing to a vector PDF with the optional packages svglib and reportlab."""
    from svglib.svglib import svg2rlg  # type: ignore[import-not-found]  # optional
    from reportlab.graphics import renderPDF  # type: ignore[import-not-found]  # optional
    drawing = svg2rlg(io.BytesIO(svg_bytes))
    if drawing is None:
        raise ValueError("svglib could not parse the SVG")
    return renderPDF.drawToString(drawing)


# Way 3: put a pixel picture on a PDF page (Pillow is installed together with matplotlib).
def pdf_from_png(png_bytes: bytes, dpi: float) -> bytes:
    """
    Puts a PNG picture on one PDF page with Pillow (always installed together
    with Matplotlib). The page size is the picture size in pixels divided by dpi.
    """
    from PIL import Image
    with Image.open(io.BytesIO(png_bytes)) as image:
        image.load()
        if image.mode in ("RGBA", "LA", "P"):
            # A PDF page cannot be see-through: put the picture on a white background
            rgba = image.convert("RGBA")
            page = Image.new("RGB", rgba.size, (255, 255, 255))
            page.paste(rgba, mask=rgba.split()[-1])
        else:
            page = image.convert("RGB")
        buffer = io.BytesIO()
        page.save(buffer, format="PDF", resolution=float(dpi))
        return buffer.getvalue()


# Tries way 1 and way 2 one after the other. Vector = can be enlarged without getting blurry.
def vector_pdf(svg: str, notes: list[str]) -> tuple[bytes, str] | None:
    """
    Tries the two vector converters one after the other. Returns (PDF bytes,
    name of the converter), or None when neither worked; the reasons are
    then added to `notes`.
    """
    svg_bytes = svg.encode("utf-8")
    try:
        return pdf_with_cairosvg(svg_bytes), "cairosvg (vector)"
    except ImportError:
        notes.append("cairosvg not installed")
    except Exception as exc:  # a converter can fail in many ways; the next one is tried
        notes.append(f"cairosvg failed ({exc})")
    try:
        return pdf_with_svglib(svg_bytes), "svglib/reportlab (vector)"
    except ImportError:
        notes.append("svglib/reportlab not installed")
    except Exception as exc:  # see above
        notes.append(f"svglib failed ({exc})")
    return None


# Calls way 3 after checking the picture and the resolution (dpi).
def raster_pdf(png_base64, dpi: float) -> bytes:
    """Converts the PNG picture sent by the web page (base64 text) to a PDF page."""
    if not isinstance(png_base64, str) or not png_base64.strip():
        raise ValueError("No vector converter available and no PNG fallback image supplied.")
    try:
        png_bytes = base64.b64decode(png_base64, validate=True)
    except (ValueError, TypeError) as exc:
        raise ValueError("PNG fallback image is not valid base64.") from exc
    try:
        return pdf_from_png(png_bytes, dpi)
    except Exception as exc:  # Pillow raises several error types for damaged image files
        raise ValueError(f"The graph image could not be read as a PNG file ({type(exc).__name__}).") from exc


# Builds the answer for the browser.
def pdf_answer(pdf: bytes, vector: bool, method: str) -> dict:
    """Builds the answer of `/api/export_pdf`."""
    return {"ok": True, "pdf": base64.b64encode(pdf).decode("ascii"), "vector": vector, "method": method}


# Address /api/export_pdf: INPUT: graph as SVG and PNG. OUTPUT: PDF, as vector if possible.
def run_export_pdf(inputs: dict) -> dict:
    """
    Answers `/api/export_pdf`: converts a customized graph to PDF.

    The web page sends the graph as an SVG drawing and as a PNG picture. Tried in this order:
      1. vector PDF from the SVG with cairosvg (optional package),
      2. vector PDF from the SVG with svglib + reportlab (optional packages),
      3. PDF page from the PNG picture with Pillow (always available).
    The answer names the method that was used.
    """
    dpi = parse_finite_float(inputs.get("dpi", 300), "Export resolution [dpi]")
    if not (EXPORT_MIN_DPI <= dpi <= EXPORT_MAX_DPI):
        raise ValueError(f"Export resolution must be between {EXPORT_MIN_DPI:g} and {EXPORT_MAX_DPI:g} dpi.")

    svg = inputs.get("svg")
    want_vector = inputs.get("vector", True) is not False
    notes: list[str] = []  # why a vector converter could not be used

    if want_vector and isinstance(svg, str) and svg.strip():
        converted = vector_pdf(svg, notes)
        if converted is not None:
            return pdf_answer(converted[0], True, converted[1])

    pdf = raster_pdf(inputs.get("png"), dpi)
    method = f"Pillow (raster, {dpi:g} dpi)"
    if notes:
        method += " — vector converter unavailable: " + "; ".join(notes)
    return pdf_answer(pdf, False, method)
