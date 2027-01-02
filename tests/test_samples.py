# ===== TESTS OF THE SAMPLE DATA AND TEMPLATES =====
# WHAT: Every file that comes with the tool must load and evaluate without errors.
# CHECKS: run_load_sample() and run_load_template() in api.py.
"""The sample data sets of /api/sample are read from the folder sample_data/."""

import pytest

import powder_tool.api as api
from helpers import SAMPLE_DIR, call, sample_text

SIEVE_SAMPLES = [
    ("sieve_pd01", "sieve_PD01.csv"),
    ("sieve_reference", "sieve_reference.csv"),
    ("sieve_example", "dummy_batch_A.csv"),
]
FLOW_SAMPLES = [
    ("flowability_batch", "flowability_complete_dataset.csv"),
    ("flowability_reference", "flowability_reference.csv"),
    ("flowability_example", "flowability_example.csv"),
]
SAMPLES = SIEVE_SAMPLES + FLOW_SAMPLES


@pytest.mark.parametrize("sample, file_name", SAMPLES)
def test_sample_answer_equals_the_file_content(sample, file_name):
    result = call("/api/sample", {"sample": sample})
    assert result["ok"] is True
    assert result["sample"] == sample
    assert result["csv_text"] == sample_text(file_name)
    assert "\r" not in result["csv_text"]            # the page always gets plain "\n" line ends
    # Same characters as in the file on disk, whatever line endings it is stored with
    file_bytes = (SAMPLE_DIR / file_name).read_bytes()
    assert result["csv_text"] == file_bytes.decode("utf-8").replace("\r\n", "\n")


@pytest.mark.parametrize("sample, file_name", SIEVE_SAMPLES)
def test_sieve_sample_rows_match_the_csv_lines(sample, file_name):
    result = call("/api/sample", {"sample": sample})
    data_lines = result["csv_text"].strip().split("\n")[1:]
    assert len(result["rows"]) == len(data_lines) == 9
    for row, line in zip(result["rows"], data_lines):
        assert [float(cell) for cell in row] == [float(cell) for cell in line.split(",")[:3]]


def test_flowability_sample_can_be_imported():
    sample = call("/api/sample", {"sample": "flowability_batch"})
    assert "rows" not in sample
    batches = call("/api/flowability_import", {"text": sample["csv_text"]})["batches"]
    assert len(batches) == 8
    assert sum(len(batch["runs"]) for batch in batches) == 22
    evaluated = call("/api/flowability", {"batches": batches})["batches"]
    for batch in evaluated:
        assert batch["errors"] == []
        if "before granulation" in batch["name"]:
            assert batch["metrics"]["aor"] is not None
            assert batch["metrics"]["ci"] is None
            assert batch["metrics"]["hr"] is None
        else:
            assert batch["metrics"]["ci"] is not None
            assert batch["metrics"]["hr"] is not None
            assert batch["metrics"]["aor"] is None


@pytest.mark.parametrize("sample_key, expected_batches", [
    ("flowability_reference", 7),
    ("flowability_example", 2),
])
def test_additional_flowability_samples_import_and_evaluate_cleanly(sample_key, expected_batches):
    sample = call("/api/sample", {"sample": sample_key})
    assert "rows" not in sample
    batches = call("/api/flowability_import", {"text": sample["csv_text"]})["batches"]
    assert len(batches) == expected_batches
    evaluated = call("/api/flowability", {"batches": batches})["batches"]
    assert all(batch["errors"] == [] for batch in evaluated)
    if sample_key == "flowability_example":
        # Sample 3 has 3 runs per batch so standard deviations are present (Rule 8: n >= 3)
        assert evaluated[1]["metrics"]["ci"]["sd"] is not None
        assert evaluated[1]["metrics"]["aor"]["sd"] is not None
        assert evaluated[1]["stats"]["t100_n"] == 3


@pytest.mark.parametrize("sample, file_name", SAMPLES)
def test_missing_sample_file_gives_a_clear_error(sample, file_name, monkeypatch, tmp_path):
    monkeypatch.setattr(api, "get_resource_dir", lambda name: tmp_path / name)
    with pytest.raises(ValueError, match=f"Sample file '{file_name}' is missing"):
        call("/api/sample", {"sample": sample})


def test_sample_is_read_from_the_sample_data_folder(monkeypatch, tmp_path):
    folder = tmp_path / "sample_data"
    folder.mkdir()
    (folder / "sieve_PD01.csv").write_text("mesh_um,empty_g,full_g\n500,100,110\n0,100,105\n", encoding="utf-8")
    monkeypatch.setattr(api, "get_resource_dir", lambda name: tmp_path / name)
    assert call("/api/sample", {"sample": "sieve_pd01"})["rows"] == [["500", "100", "110"], ["0", "100", "105"]]


@pytest.mark.parametrize("payload, message", [
    ({"sample": "no_such_sample"}, "Unknown sample 'no_such_sample'"),
    ({"sample": ""}, "non-empty string"),
    ({"sample": 5}, "non-empty string"),
    ({}, "Missing required input field: sample"),
])
def test_unknown_or_missing_sample_name_is_refused(payload, message):
    with pytest.raises(ValueError, match=message):
        call("/api/sample", payload)


TEMPLATES = [
    ("sieve", "template_sieve.csv"),
    ("compare", "template_sieve_comparison.csv"),
    ("flowability", "template_flowability.csv"),
]


@pytest.mark.parametrize("template, file_name", TEMPLATES)
def test_template_answer_equals_the_file_content(template, file_name):
    result = call("/api/template", {"template": template})
    assert result["ok"] is True
    assert result["template"] == template
    assert result["filename"] == file_name
    assert result["csv_text"] == sample_text(file_name)
    assert "\r" not in result["csv_text"]


def test_templates_upload_cleanly_without_errors_or_warnings():
    sieve_tpl = call("/api/template", {"template": "sieve"})["csv_text"]
    parsed_sieve = call("/api/read_sieve_csv", {"text": sieve_tpl})
    assert parsed_sieve["warnings"] == []
    assert parsed_sieve["initial_mass"] == "65.5"
    assert parsed_sieve["formulation"]["batch_id"] == "PD01-CON-S2"
    assert call("/api/sieve", {"rows": parsed_sieve["rows"], "x_max_um": parsed_sieve["x_max_um"]})["ok"] is True

    compare_tpl = call("/api/template", {"template": "compare"})
    compared = call("/api/compare", {"files": [{"name": compare_tpl["filename"], "text": compare_tpl["csv_text"]}]})
    assert compared["ok"] is True
    assert compared["warnings"] == []

    flow_tpl = call("/api/template", {"template": "flowability"})["csv_text"]
    flow_batches = call("/api/flowability_import", {"text": flow_tpl})["batches"]
    assert len(flow_batches) == 2
    evaluated_flow = call("/api/flowability", {"batches": flow_batches})["batches"]
    assert all(batch["errors"] == [] for batch in evaluated_flow)


@pytest.mark.parametrize("payload, message", [
    ({"template": "no_such_template"}, "Unknown template 'no_such_template'"),
    ({"template": ""}, "non-empty string"),
    ({"template": 7}, "non-empty string"),
    ({}, "Missing required input field: template"),
])
def test_unknown_or_missing_template_name_is_refused(payload, message):
    with pytest.raises(ValueError, match=message):
        call("/api/template", payload)


def test_frozen_executable_falls_back_to_external_sample_data_next_to_exe(monkeypatch, tmp_path):
    import sys
    from powder_tool import paths

    meipass = tmp_path / "meipass"
    (meipass / "sample_data").mkdir(parents=True)  # bundled folder exists but is empty or incomplete
    exe_dir = tmp_path / "app"
    (exe_dir / "sample_data").mkdir(parents=True)
    csv_content = "mesh_um,empty_g,full_g\n500,100,110\n0,100,105\n"
    (exe_dir / "sample_data" / "sieve_PD01.csv").write_text(csv_content, encoding="utf-8")

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(meipass), raising=False)
    monkeypatch.setattr(sys, "executable", str(exe_dir / "Group_5_tool.exe"))
    monkeypatch.setattr(api, "_PRELOADED_SAMPLE_FILES", {})

    assert call("/api/sample", {"sample": "sieve_pd01"})["rows"] == [["500", "100", "110"], ["0", "100", "105"]]

    # When sys._MEIPASS has no sample_data folder at all, get_resource_dir itself resolves to exe_dir/sample_data
    (meipass / "sample_data").rmdir()
    assert paths.get_resource_dir("sample_data") == (exe_dir / "sample_data").resolve()


def test_frozen_executable_survives_temp_cleanup_via_preloaded_samples(monkeypatch, tmp_path):
    import sys

    meipass = tmp_path / "meipass"
    bundled_samples = meipass / "sample_data"
    bundled_samples.mkdir(parents=True)
    exe_dir = tmp_path / "app"
    exe_dir.mkdir()

    sieve_file = bundled_samples / "sieve_PD01.csv"
    tpl_file = bundled_samples / "template_sieve_comparison.csv"
    sieve_file.write_text("mesh_um,empty_g,full_g\n500,100,112\n0,100,104\n", encoding="utf-8")
    tpl_file.write_text("mesh_um,empty_g,full_g\n1000,100,120\n0,100,105\n", encoding="utf-8")

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(meipass), raising=False)
    monkeypatch.setattr(sys, "executable", str(exe_dir / "Group_5_tool.exe"))
    monkeypatch.setattr(api, "_PRELOADED_SAMPLE_FILES", {})

    api.preload_sample_files()
    sieve_file.unlink()
    tpl_file.unlink()

    assert call("/api/sample", {"sample": "sieve_pd01"})["rows"] == [["500", "100", "112"], ["0", "100", "104"]]
    assert "1000,100,120" in call("/api/template", {"template": "compare"})["csv_text"]

