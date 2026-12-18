"""Tests of the Sieve Comparison tab (several CSV files side by side)."""

import csv
import io

import pytest

from helpers import call, sample_text, unzip


def compare(*names: str, **options) -> dict:
    """Compares the PD01 sample under the given batch names."""
    files = [{"name": name, "text": sample_text("sieve_PD01.csv")} for name in names]
    return call("/api/compare", dict(options, files=files))


def batch_names(result: dict) -> list:
    return [row[0] for row in result["table_rows"]]


def test_batches_with_the_same_file_name_get_different_names():
    # Bug B4: the third "a" used to collide with the second one ("a (2)" twice)
    result = compare("a.csv", "a.csv", "a.csv", "a (2).csv")
    assert batch_names(result) == ["a", "a (2)", "a (3)", "a (2) (2)"]
    assert len(set(batch_names(result))) == 4


def test_file_ending_is_removed_from_the_batch_name():
    assert batch_names(compare("Batch one.CSV", "")) == ["Batch one", "batch_2"]


def test_more_than_ten_files_are_rejected_with_a_clear_message():
    with pytest.raises(ValueError, match="At most 10 files"):
        compare(*[f"batch {i}.csv" for i in range(11)])


def test_no_file_is_rejected():
    with pytest.raises(ValueError, match="at least 1"):
        call("/api/compare", {"files": []})


def test_error_in_one_file_names_that_file():
    files = [
        {"name": "good.csv", "text": sample_text("sieve_PD01.csv")},
        {"name": "broken.csv", "text": "mesh_um,empty_g,full_g\n1000,100,abc\n0,100,110\n"},
    ]
    with pytest.raises(ValueError, match="^broken: "):
        call("/api/compare", {"files": files})


def test_german_excel_table_uses_decimal_commas_everywhere():
    # Bug B5: "141,0" and "16.0 (Fair)" used to be mixed in the same file
    files = [{"name": "1.5 mm batch.csv", "text": sample_text("dummy_batch_A.csv")}]
    result = call("/api/compare", {"files": files})
    table = unzip(result["zip"])["comparison_table.csv"].decode("utf-8-sig")
    header, row = list(csv.reader(io.StringIO(table), delimiter=";"))
    values = dict(zip(header, row))
    assert values["Batch"] == "1.5 mm batch"            # a name is text and stays as it is
    assert values["Carr index [%]"] == "16,0 (Fair)"
    assert values["Hausner ratio [-]"] == "1,190 (Fair)"
    for title, cell in values.items():
        if title not in ("Batch", "Formulation details"):
            assert "." not in cell.split(" ")[0], f"{title}: {cell}"
