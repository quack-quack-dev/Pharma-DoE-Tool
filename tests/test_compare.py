# ===== TESTS OF THE SIEVE COMPARISON (TAB 2) =====
# WHAT: Unique batch names, at most 10 files, warnings, table for German Excel.
# CHECKS: run_compare() in api.py.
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


# ----- Warnings: the comparison goes on -----

SIEVE_PART = "mesh_um,empty_g,full_g"
SIEVE_LINES = ("1000,100,110", "500,100,130", "0,100,120")


def flow_file(columns: str, first_row: str, second_row: str = "") -> str:
    """A small sieve file with extra columns; their values stand in the first (and second) data row."""
    empty = "," * columns.count(",")
    rows = [f"{SIEVE_LINES[0]},{first_row}", f"{SIEVE_LINES[1]},{second_row or empty}", f"{SIEVE_LINES[2]},{empty}"]
    return "\n".join([f"{SIEVE_PART},{columns}", *rows]) + "\n"


def compare_with(text: str) -> dict:
    """Compares the sample batch A ("good") with one more file ("odd")."""
    files = [{"name": "good.csv", "text": sample_text("dummy_batch_A.csv")}, {"name": "odd.csv", "text": text}]
    return call("/api/compare", {"files": files})


def table_values(result: dict, batch_name: str) -> dict:
    row = next(row for row in result["table_rows"] if row[0] == batch_name)
    return dict(zip(result["table_header"], row))


def test_tapped_volume_larger_than_bulk_volume_does_not_stop_the_comparison():
    # AGENTS.md rule 8: V_f > V_0 is rejected by name and left out; nothing is swapped or clamped
    result = compare_with(flow_file("powder_mass_g,v0_ml,vf_ml,aor_height_mm,aor_diameter_mm", "25,42,50,18,60"))
    assert result["warnings"] == [
        "odd: V_f (50 mL) is larger than V_0 (42 mL). "
        "This batch is left out of bulk and tapped density, Carr index and Hausner ratio."
    ]
    odd = table_values(result, "odd")
    for title in ("Bulk dens. [g/mL]", "Tapped dens. [g/mL]", "Carr index [%]", "Hausner ratio [-]"):
        assert odd[title] == "N/A"
    assert odd["Angle of repose [°]"].startswith("31.0")      # arctan(18 / 30): still evaluated
    assert odd["D50 [µm]"] != "N/A"
    # The other batch is shown as before
    assert table_values(result, "good")["Carr index [%]"] == "16.0 (Fair)"
    # The interactive flow graph has no density values for the rejected batch
    flow_graph = {entry["name"]: entry for entry in result["graph"]["flow"]}
    assert set(flow_graph["odd"]) == {"key", "name", "aor"}
    # The ZIP file explains the "N/A" as well
    assert "Warning: odd: V_f (50 mL) is larger than V_0 (42 mL)." in unzip(result["zip"])["metadata.txt"].decode()


def test_rejected_flow_value_counts_as_missing_in_the_limit_check():
    files = [{"name": "odd.csv", "text": flow_file("powder_mass_g,v0_ml,vf_ml", "25,42,50")}]
    result = call("/api/compare", {"files": files, "limits": {"carr": {"max": "15"}}})
    assert table_values(result, "odd")["Limits"] == "Incomplete"


def test_impossible_cone_does_not_stop_the_comparison():
    result = compare_with(flow_file("aor_height_mm,aor_diameter_mm,aor_base_height_mm", "18,60,20"))
    assert len(result["warnings"]) == 1
    assert result["warnings"][0].startswith("odd: Net cone height")
    assert result["warnings"][0].endswith("This batch is left out of the angle of repose.")
    assert table_values(result, "odd")["Angle of repose [°]"] == "N/A"


def test_incomplete_flow_columns_give_a_warning():
    result = compare_with(flow_file("powder_mass_g,v0_ml,aor_base_height_mm", "25,50,5"))
    assert result["warnings"] == [
        "odd: Carr index and Hausner ratio need powder_mass_g, v0_ml, vf_ml, but vf_ml is empty or missing. "
        "This batch is left out of bulk and tapped density, Carr index and Hausner ratio.",
        "odd: The angle of repose needs aor_height_mm, aor_diameter_mm, but aor_height_mm, aor_diameter_mm "
        "is empty or missing. This batch is left out of the angle of repose.",
    ]


def test_flow_value_in_a_later_row_gives_a_warning():
    result = compare_with(flow_file("powder_mass_g,v0_ml,vf_ml", "25,50,42", "25,50,45"))
    assert result["warnings"] == [
        "odd: Column 'vf_ml': line 3 holds '45', but the first data row holds '42'. "
        "Optional columns are read from the first data row only, so '42' is used."
    ]
    assert table_values(result, "odd")["Carr index [%]"] == "16.0 (Fair)"


def test_text_in_a_flow_column_still_stops_the_comparison_and_names_the_file():
    with pytest.raises(ValueError, match="^odd: Invalid value for 'vf_ml'"):
        compare_with(flow_file("powder_mass_g,v0_ml,vf_ml", "25,50,abc"))
