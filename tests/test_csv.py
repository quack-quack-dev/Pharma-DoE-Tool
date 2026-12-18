"""Tests for reading CSV files, including files saved by Excel with German settings."""

from helpers import call, sample_text


def as_german_excel(csv_text: str) -> str:
    """Rewrites a CSV text the way German Excel saves it: ";" between columns, decimal comma."""
    return "\ufeff" + csv_text.replace(",", ";").replace(".", ",").replace("\n", "\r\n")


def test_semicolon_sieve_file_is_read_like_the_comma_file():
    # Bug B8: such a file used to be rejected with "CSV is missing required column(s)"
    normal = call("/api/read_sieve_csv", {"text": sample_text("sieve_PD01.csv")})
    german = call("/api/read_sieve_csv", {"text": as_german_excel(sample_text("sieve_PD01.csv"))})
    assert german["rows"] == normal["rows"]


def test_semicolon_file_keeps_optional_columns():
    text = "mesh_um;empty_g;full_g;initial_mass_g;binder\n1000;100;110,5;104,2;PVP\n0;100;110;;\n"
    answer = call("/api/read_sieve_csv", {"text": text})
    assert answer["rows"][0] == ["1000", "100", "110.5"]
    assert answer["initial_mass"] == "104.2"
    assert answer["formulation"] == {"binder": "PVP"}


def test_semicolon_file_in_the_comparison():
    files = [
        {"name": "normal.csv", "text": sample_text("dummy_batch_A.csv")},
        {"name": "german.csv", "text": as_german_excel(sample_text("dummy_batch_A.csv"))},
    ]
    normal_row, german_row = call("/api/compare", {"files": files})["table_rows"]
    assert german_row[2:] == normal_row[2:]      # every result is the same (columns 0 and 1 are text)


def test_semicolon_flowability_file_is_read_like_the_comma_file():
    text = sample_text("flowability_complete_dataset.csv")
    german = "\n".join(line.replace(",", ";").replace(".", ",") for line in text.splitlines())
    normal_batches = call("/api/flowability_import", {"text": text})["batches"]
    german_batches = call("/api/flowability_import", {"text": german})["batches"]
    normal_result = call("/api/flowability", {"batches": normal_batches})["batches"]
    german_result = call("/api/flowability", {"batches": german_batches})["batches"]
    assert [b["metrics"] for b in german_result] == [b["metrics"] for b in normal_result]
