"""
Snapshot tests: every calculation is run on the sample data and its complete
answer is compared with a stored reference file in tests/snapshots/.

If one of these tests fails after a change, a result of the tool has changed.
When the change is intended, run `pytest --update-snapshots` and check the
difference of the reference files with `git diff` before committing.
"""

import pytest

from helpers import call, check_snapshot, sample_rows, sample_text

LIMITS = {
    "d50": {"min": "200", "max": "900"},
    "relative_span": {"max": "1.5"},
    "recovery_pct": {"min": "95"},
    "carr": {"max": "15"},
}


def compare_files(*file_names: str) -> list:
    return [{"name": name, "text": sample_text(name)} for name in file_names]


def graph_items(datasets: list) -> list:
    """The (x, Q3) grids as the web page sends them to the graph endpoints."""
    return [
        {"key": d["key"], "x": d["grid"]["x"], "q3": d["grid"]["q3"], "mode": d["interpolation_mode"]}
        for d in datasets
    ]


@pytest.mark.parametrize("file_name, mode", [
    ("sieve_PD01.csv", "linear"),
    ("sieve_PD01.csv", "log"),
    ("sieve_reference.csv", "linear"),
])
def test_sieve(request, file_name, mode):
    result = call("/api/sieve", {"rows": sample_rows(file_name), "x_max_um": "2000", "interp_mode": mode})
    check_snapshot(request, f"sieve_{file_name[:-4]}_{mode}", result)


def test_sieve_report(request):
    result = call("/api/sieve_report", {
        "rows": sample_rows("sieve_PD01.csv"),
        "x_max_um": "2000",
        "interp_mode": "linear",
        "initial_mass": "100",
        "formulation": {"Formulation": "PD01", "Binder": "PVP K30"},
        "limits": LIMITS,
    })
    check_snapshot(request, "sieve_report", result)


def test_sieve_report_without_optional_inputs(request):
    result = call("/api/sieve_report", {"rows": sample_rows("sieve_reference.csv")})
    check_snapshot(request, "sieve_report_plain", result)


def test_read_sieve_csv(request):
    result = call("/api/read_sieve_csv", {"text": sample_text("dummy_batch_A.csv")})
    check_snapshot(request, "read_sieve_csv", result)


@pytest.mark.parametrize("sample", ["sieve_pd01", "sieve_reference", "flowability_batch"])
def test_sample(request, sample):
    check_snapshot(request, f"sample_{sample}", call("/api/sample", {"sample": sample}))


def test_flowability_import_and_calculation(request):
    imported = call("/api/flowability_import", {"text": sample_text("flowability_complete_dataset.csv")})
    check_snapshot(request, "flowability_import", imported)
    result = call("/api/flowability", {"batches": imported["batches"]})
    check_snapshot(request, "flowability", result)


def test_compare_three_batches(request):
    result = call("/api/compare", {
        "files": compare_files("dummy_batch_A.csv", "dummy_batch_B.csv", "dummy_batch_C.csv"),
        "x_max_um": "2000",
        "interp_mode": "linear",
        "limits": LIMITS,
    })
    check_snapshot(request, "compare_three_batches", result)


def test_compare_two_batches_log(request):
    result = call("/api/compare", {
        "files": compare_files("sieve_PD01.csv", "sieve_reference.csv"),
        "interp_mode": "log",
    })
    check_snapshot(request, "compare_two_batches_log", result)


def test_graph_query(request):
    compared = call("/api/compare", {"files": compare_files("sieve_PD01.csv", "sieve_reference.csv")})
    items = graph_items(compared["graph"]["datasets"])
    by_size = call("/api/graph_query", {"query": {"type": "size", "value": 500}, "items": items})
    by_percent = call("/api/graph_query", {"query": {"type": "percent", "value": 75}, "items": items})
    check_snapshot(request, "graph_query", {"size": by_size, "percent": by_percent})


def test_graph_reference(request):
    compared = call("/api/compare", {
        "files": compare_files("dummy_batch_A.csv", "dummy_batch_B.csv", "dummy_batch_C.csv"),
    })
    items = graph_items(compared["graph"]["datasets"])
    result = call("/api/graph_reference", {"reference": items[0]["key"], "items": items})
    check_snapshot(request, "graph_reference", result)


def test_export_pdf_from_image():
    chart_png = call("/api/sieve", {"rows": sample_rows("sieve_PD01.csv")})["charts"][0]
    result = call("/api/export_pdf", {"png": chart_png, "dpi": 300, "vector": False})
    assert result["ok"] is True
    assert result["vector"] is False


def test_zip_bundle(request):
    report = call("/api/sieve_report", {"rows": sample_rows("sieve_PD01.csv")})
    result = call("/api/zip_bundle", {
        "base_zip": report["zip"],
        "files": [{"name": "custom/notes.txt", "text": "hello"}],
        "zip_name": "my bundle",
    })
    check_snapshot(request, "zip_bundle", result)
