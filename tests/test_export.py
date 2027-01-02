# ===== TESTS OF THE EXPORT =====
# WHAT: PDF conversion and ZIP file, also with damaged pictures and dangerous file names.
# CHECKS: powder_tool/export.py.
"""Tests of the PDF conversion and the ZIP download of customized graphs."""

import base64

import pytest

from helpers import call, sample_rows, unzip


def test_pdf_from_graph_image():
    chart_png = call("/api/sieve", {"rows": sample_rows("sieve_PD01.csv")})["charts"][0]
    result = call("/api/export_pdf", {"png": chart_png, "dpi": 300, "vector": False})
    assert base64.b64decode(result["pdf"]).startswith(b"%PDF")


def test_damaged_image_gives_a_readable_error():
    # Bug B11: this used to end in "Unexpected server error" (HTTP 500)
    not_an_image = base64.b64encode(b"this is not a PNG file").decode("ascii")
    with pytest.raises(ValueError, match="could not be read as a PNG file"):
        call("/api/export_pdf", {"png": not_an_image, "vector": False})


@pytest.mark.parametrize("payload, message", [
    ({"png": "###", "vector": False}, "not valid base64"),
    ({"vector": False}, "no PNG fallback image"),
    ({"png": "AAAA", "dpi": 5}, "between"),
])
def test_bad_pdf_requests(payload, message):
    with pytest.raises(ValueError, match=message):
        call("/api/export_pdf", payload)


def test_zip_bundle_adds_files_and_keeps_the_report():
    report = call("/api/sieve_report", {"rows": sample_rows("sieve_PD01.csv")})
    bundle = call("/api/zip_bundle", {
        "base_zip": report["zip"],
        "files": [{"name": "custom/graph.svg", "text": "<svg/>"}],
    })
    files = unzip(bundle["zip"])
    assert files["custom/graph.svg"] == b"<svg/>"
    assert "metadata.txt" in files and "cumulative_Q3.png" in files


@pytest.mark.parametrize("name", ["../outside.txt", "/absolute.txt", "a\\b.txt", ""])
def test_zip_bundle_rejects_unsafe_file_names(name):
    with pytest.raises(ValueError, match="Unsafe or invalid file name"):
        call("/api/zip_bundle", {"files": [{"name": name, "text": "x"}]})
