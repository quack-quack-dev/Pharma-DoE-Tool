# ===== TESTS FOR READING CSV FILES =====
# WHAT: Mainly files from German Excel (semicolon, decimal comma) and optional columns.
# CHECKS: numeric.py and the CSV functions in api.py.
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


# ----- Bug B9: a file with sieves of 2000 µm or more loaded fine, then "Calculate" failed -----

LARGE_SIEVES = "mesh_um,empty_g,full_g\n2500,100,110\n1000,100,140\n0,100,150\n"


def test_upload_suggests_an_upper_size_limit_that_fits_the_file():
    answer = call("/api/read_sieve_csv", {"text": LARGE_SIEVES})
    assert answer["x_max_um"] == "3125"       # 25 % above the 2500 µm sieve
    result = call("/api/sieve", {"rows": answer["rows"], "x_max_um": answer["x_max_um"]})
    assert result["ok"] is True


def test_usual_sieve_stack_keeps_the_default_limit():
    answer = call("/api/read_sieve_csv", {"text": sample_text("sieve_PD01.csv")})
    assert answer["x_max_um"] == "2000"


# ----- Optional columns are read from the first data row; a value in a later row is reported -----

def test_optional_value_in_a_later_row_gives_a_warning():
    text = "mesh_um,empty_g,full_g,initial_mass_g,binder\n1000,100,110,,PVP\n\n0,100,110,104.2,HPMC\n"
    answer = call("/api/read_sieve_csv", {"text": text})
    assert answer["initial_mass"] is None            # the value of line 4 is not used ...
    assert answer["formulation"] == {"binder": "PVP"}
    assert answer["warnings"] == [                   # ... and the user is told so, with the real line number
        "Column 'initial_mass_g' is empty in the first data row, so its value in line 4 ('104.2') is not used. "
        "Optional columns are read from the first data row only.",
        "Column 'binder': line 4 holds 'HPMC', but the first data row holds 'PVP'. "
        "Optional columns are read from the first data row only, so 'PVP' is used.",
    ]


def test_optional_value_repeated_in_every_row_gives_no_warning():
    text = "mesh_um;empty_g;full_g;initial_mass_g;binder\n1000;100;110;104,20;PVP\n0;100;110;104.2;PVP\n"
    assert call("/api/read_sieve_csv", {"text": text})["warnings"] == []


def test_sample_files_give_no_warning():
    for file_name in ("sieve_PD01.csv", "sieve_reference.csv", "dummy_batch_A.csv"):
        assert call("/api/read_sieve_csv", {"text": sample_text(file_name)})["warnings"] == []
        files = [{"name": file_name, "text": sample_text(file_name)}]
        assert call("/api/compare", {"files": files})["warnings"] == []


def test_flow_columns_are_not_mentioned_in_the_sieve_tab():
    # The Sieve Analysis tab does not use the flowability columns at all
    text = "mesh_um,empty_g,full_g,v0_ml\n1000,100,110,50\n0,100,110,60\n"
    assert call("/api/read_sieve_csv", {"text": text})["warnings"] == []
