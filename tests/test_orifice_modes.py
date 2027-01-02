# ===== TESTS OF THE ORIFICE TEST =====
# WHAT: Checks the three input modes (constant mass, constant time, free) and the CSV export/import.
# CHECKS: flowability.py and api.py.
"""
The three input modes of the orifice test: mass constant, time constant and free input.

Source: Ph. Eur. 2.9.36 (Flow through an orifice): the flow rate can be measured in
discrete samples, as the time 100 g of powder need to the nearest tenth of a second,
or as the amount of powder passing in 10 s to the nearest tenth of a gram.
The result is the flow time per 100 g of Ph. Eur. 2.9.16 in every mode.
"""

import csv
import io

import pytest

from helpers import call, sample_text

DENSITY_RUN = {"m": "100", "v0": "100", "vf": "80", "ht": "50", "hb": "0", "d": "100"}
REQUIRED_HEADER = "sample_code,group_run,mass_g,v0_ml,vt_ml,total_height_mm,h_base_mm,diameter_mm"


def one_batch(runs: list, **batch_fields) -> dict:
    """Calculates one batch and returns its result."""
    return call("/api/flowability", {"batches": [{"name": "Test", "runs": runs, **batch_fields}]})["batches"][0]


def without_mode_column(csv_runs: str) -> list:
    """The exported run table without the column "orifice mode", which names the mode."""
    table = list(csv.reader(io.StringIO(csv_runs)))
    position = table[0].index("orifice mode")
    return [cells[:position] + cells[position + 1:] if len(cells) > position else cells for cells in table]


# ----- The same result as with the constant typed into every run -----

@pytest.mark.parametrize("mode, field, constant, reading_key, constant_key, readings", [
    ("mass", "orifice_mass_g", "100", "ft", "fm", ["12.3", "12,8", "13.0", ""]),
    ("mass", "orifice_mass_g", "50", "ft", "fm", ["7.1", "6.9"]),
    ("time", "orifice_time_s", "10", "fm", "ft", ["81.2", "79,5", "", "80.0"]),
    ("time", "orifice_time_s", "7.5", "fm", "ft", ["60.4"]),
])
def test_constant_mode_equals_the_constant_typed_into_every_run(mode, field, constant, reading_key, constant_key, readings):
    constant_runs = [{**DENSITY_RUN, reading_key: reading} for reading in readings]
    free_runs = [
        {**DENSITY_RUN, reading_key: reading, constant_key: constant if reading else ""} for reading in readings
    ]
    with_constant = one_batch(constant_runs, **{"orifice_mode": mode, field: constant})
    typed = one_batch(free_runs, orifice_mode="free")
    typed_without_mode = one_batch(free_runs)           # a request without a mode is free input

    for key in ("n_valid", "errors", "flags", "metrics", "stats", "t100_per_run"):
        assert with_constant[key] == typed[key] == typed_without_mode[key]
    assert with_constant["stats"]["t100_n"] == len([reading for reading in readings if reading])
    assert without_mode_column(with_constant["csv_runs"]) == without_mode_column(typed["csv_runs"])
    assert typed["csv_runs"] == typed_without_mode["csv_runs"]


def test_constant_mass_by_hand():
    # 50 g in 10.0 s and in 12.0 s: 100 g would need 20 s and 24 s (t100 = 100 * t / m)
    batch = one_batch([{"ft": "10.0"}, {"ft": "12.0"}], orifice_mode="mass", orifice_mass_g="50")
    assert batch["t100_per_run"] == [pytest.approx(20.0), pytest.approx(24.0)]
    assert batch["stats"]["t100"] == pytest.approx(22.0)


def test_constant_time_by_hand():
    # 80 g and 40 g in 10 s: 100 g would need 12.5 s and 25 s
    batch = one_batch([{"fm": "80.0"}, {"fm": "40.0"}], orifice_mode="time", orifice_time_s="10")
    assert batch["t100_per_run"] == [pytest.approx(12.5), pytest.approx(25.0)]
    assert batch["stats"]["t100"] == pytest.approx(18.75)


def test_a_value_left_over_from_free_input_is_not_used():
    # The run still holds a mass typed in the free mode. With a constant mass it does not count,
    # and text that is not a number in this hidden field gives no error.
    runs = [{"fm": "20", "ft": "10.0"}, {"fm": "abc", "ft": "10.0"}]
    batch = one_batch(runs, orifice_mode="mass", orifice_mass_g="50")
    assert batch["errors"] == []
    assert batch["t100_per_run"] == [pytest.approx(20.0), pytest.approx(20.0)]
    assert [line.split(",")[8] for line in batch["csv_runs"].splitlines()[1:3]] == ["50", "50"]


def test_the_constant_does_not_make_an_empty_run_valid():
    batch = one_batch([{}, {"ft": ""}, {"ft": "10.0"}], orifice_mode="mass", orifice_mass_g="100")
    assert batch["errors"] == []
    assert batch["t100_per_run"] == [None, None, pytest.approx(10.0)]
    assert batch["n_valid"] == 1


# ----- Bad constants: a readable message that names the field -----

@pytest.mark.parametrize("constant, expected", [
    ("", "Orifice constant mass is missing: enter the value in g that applies to every run."),
    (None, "Orifice constant mass is missing: enter the value in g that applies to every run."),
    ("   ", "Orifice constant mass is missing: enter the value in g that applies to every run."),
    ("0", "Orifice constant mass must be > 0 g (received 0 g)."),
    ("-100", "Orifice constant mass must be > 0 g (received -100 g)."),
    ("abc", "Invalid value for 'Orifice constant mass': could not parse 'abc' as a number."),
    ("1.000,5", "Invalid value for 'Orifice constant mass' ('1.000,5'): ambiguous number format"),
    ("nan", "Invalid value for 'Orifice constant mass': value must be finite (received 'nan')."),
    ("inf", "Invalid value for 'Orifice constant mass': value must be finite (received 'inf')."),
    (True, "Invalid value for 'Orifice constant mass': expected a finite number, received True."),
    ("1e13", "Invalid value for 'Orifice constant mass': '1e13' is unrealistically large"),
])
def test_bad_constant_mass(constant, expected):
    runs = [{**DENSITY_RUN, "ft": "12.3"}, {**DENSITY_RUN, "ft": "12.5"}]
    batch = one_batch(runs, orifice_mode="mass", orifice_mass_g=constant)
    assert len(batch["errors"]) == 1                       # one message for the batch, not one per run
    assert batch["errors"][0].startswith(expected)
    assert batch["errors"][0].endswith("The orifice test of this batch is not evaluated.")
    assert batch["stats"]["t100"] is None and batch["stats"]["t100_n"] == 0
    assert batch["t100_per_run"] == [None, None]
    assert batch["metrics"]["ci"]["n"] == 2                # the other tests of the batch are not affected
    assert batch["metrics"]["aor"]["n"] == 2


def test_bad_constant_time_names_the_time():
    batch = one_batch([{"fm": "80.0"}], orifice_mode="time", orifice_time_s="0")
    assert batch["errors"] == [
        "Orifice constant time must be > 0 s (received 0 s). The orifice test of this batch is not evaluated."
    ]
    batch = one_batch([{"fm": "80.0"}], orifice_mode="time")
    assert batch["errors"][0].startswith("Orifice constant time is missing: enter the value in s")


def test_missing_constant_without_any_reading_gives_no_message():
    # A new batch whose constant was deleted and that has no orifice reading yet
    assert one_batch([DENSITY_RUN], orifice_mode="mass", orifice_mass_g="")["errors"] == []


def test_impossible_constant_is_reported_even_without_a_reading():
    batch = one_batch([DENSITY_RUN], orifice_mode="time", orifice_time_s="-1")
    assert batch["errors"][0].startswith("Orifice constant time must be > 0 s (received -1 s).")


@pytest.mark.parametrize("mode", ["", "Mass", "constant", None, 1, ["mass"]])
def test_unknown_mode_is_refused(mode):
    with pytest.raises(ValueError, match="Batch 1: the orifice mode must be 'free', 'mass' or 'time'"):
        one_batch([{"ft": "10"}], orifice_mode=mode)


# ----- One decimal in the two constant modes: refused, never rounded -----

def test_more_than_one_decimal_is_refused_with_a_constant_mass():
    runs = [{"ft": "12.3"}, {"ft": "12.34"}, {"ft": "12,30"}, {"ft": "12"}]
    batch = one_batch(runs, orifice_mode="mass", orifice_mass_g="100")
    assert batch["errors"] == [
        "Run 2: orifice t = 12.34 s has more than one decimal. With a constant mass the time is read to the "
        "nearest tenth of a second (Ph. Eur. 2.9.36). Enter one decimal, or choose 'Free input'. "
        "This run is left out of the orifice flow time."
    ]
    assert batch["t100_per_run"] == [pytest.approx(12.3), None, pytest.approx(12.3), pytest.approx(12.0)]
    assert batch["stats"]["t100_n"] == 3


def test_more_than_one_decimal_is_refused_with_a_constant_time():
    batch = one_batch([{"fm": "80.25"}], orifice_mode="time", orifice_time_s="10")
    assert batch["errors"] == [
        "Run 1: orifice m = 80.25 g has more than one decimal. With a constant time the mass is read to the "
        "nearest tenth of a gram (Ph. Eur. 2.9.36). Enter one decimal, or choose 'Free input'. "
        "This run is left out of the orifice flow time."
    ]
    assert batch["stats"]["t100"] is None


def test_the_constant_itself_may_have_more_decimals():
    batch = one_batch([{"ft": "10.0"}], orifice_mode="mass", orifice_mass_g="100.25")
    assert batch["errors"] == []
    assert batch["t100_per_run"] == [pytest.approx(1000.0 / 100.25)]


def test_free_input_has_no_one_decimal_rule():
    batch = one_batch([{"fm": "80.25", "ft": "10.123"}], orifice_mode="free")
    assert batch["errors"] == []
    assert batch["t100_per_run"] == [pytest.approx(100 * 10.123 / 80.25)]


@pytest.mark.parametrize("reading", ["0.1", "0.3", "0.7", "1.1", "2.3", "4.35e1", "1234567.9", "100"])
def test_one_decimal_readings_are_accepted(reading):
    # 0.1, 0.3 and 0.7 have no exact binary form; they must still count as one decimal
    assert one_batch([{"ft": reading}], orifice_mode="mass", orifice_mass_g="100")["errors"] == []


# ----- No SD for 2 or fewer valid runs (AGENTS.md rule 8): the orifice test never reports one -----

def test_orifice_result_has_no_standard_deviation():
    batch = one_batch([{"ft": "10.0"}, {"ft": "12.0"}], orifice_mode="mass", orifice_mass_g="100")
    assert set(batch["stats"]) == {"bulk", "tapped", "hcone", "t100", "t100_n"}
    assert "SD" not in batch["csv_runs"] and "±" not in batch["csv_runs"]


# ----- CSV: export and import of each mode -----

def page_batch(imported: dict) -> dict:
    """An imported batch as the page sends it back to the calculation."""
    return {"name": imported["name"], "runs": imported["runs"], **{
        key: imported[key] for key in ("orifice_mode", "orifice_mass_g", "orifice_time_s") if key in imported
    }}


@pytest.mark.parametrize("batch", [
    {"orifice_mode": "mass", "orifice_mass_g": "100",
     "runs": [{**DENSITY_RUN, "ft": "12.3"}, {**DENSITY_RUN, "ft": "12,8"}, {**DENSITY_RUN, "ft": ""}]},
    {"orifice_mode": "time", "orifice_time_s": "10",
     "runs": [{"fm": "81.2"}, {"fm": "79.5"}, {"fm": "80.0"}]},
    {"orifice_mode": "free",
     "runs": [{**DENSITY_RUN, "fm": "50", "ft": "10.25"}, {"fm": "52.75", "ft": "11"}]},
    {"orifice_mode": "mass", "orifice_mass_g": "", "runs": [{**DENSITY_RUN, "ft": "12.3"}]},
])
def test_csv_round_trip(batch):
    batch = {"name": "Batch, with comma", **batch}
    first = call("/api/flowability", {"batches": [batch]})["batches"][0]

    imported = call("/api/flowability_import", {"text": first["csv_runs"]})["batches"]
    assert len(imported) == 1
    assert imported[0]["name"] == "Batch, with comma"
    assert imported[0]["orifice_mode"] == batch["orifice_mode"]
    for field in ("orifice_mass_g", "orifice_time_s"):
        assert imported[0].get(field) == batch.get(field)          # only the constant of the mode comes back

    second = call("/api/flowability", {"batches": [page_batch(imported[0])]})["batches"][0]
    assert second == first                                          # every result and the exported file


def test_exported_file_resaved_by_german_excel_is_imported():
    batch = {"name": "A", "orifice_mode": "time", "orifice_time_s": "10", "runs": [{"fm": "81.2"}, {"fm": "79.5"}]}
    exported = call("/api/flowability", {"batches": [batch]})["batches"][0]["csv_runs"]
    table = list(csv.reader(io.StringIO(exported)))
    width = len(table[0])
    # German Excel: ";" between columns, decimal comma, and every line filled up to the full width
    lines = [";".join([cell.replace(".", ",") for cell in cells] + [""] * (width - len(cells))) for cells in table]
    german = "\ufeff" + "\r\n".join(lines) + "\r\n"
    imported = call("/api/flowability_import", {"text": german})["batches"][0]
    assert imported["orifice_mode"] == "time"
    assert imported["orifice_time_s"] == "10"
    assert [run["fm"] for run in imported["runs"]] == ["81,2", "79,5"]


def test_old_csv_file_is_free_input():
    text = REQUIRED_HEADER + ",orifice_mass_g,orifice_time_s\nA,1,100,100,80,50,0,100,50,10\nA,2,100,100,80,50,0,100,60,10\n"
    batch = call("/api/flowability_import", {"text": text})["batches"][0]
    assert batch["orifice_mode"] == "free"
    assert "orifice_mass_g" not in batch and "orifice_time_s" not in batch
    assert [(run["fm"], run["ft"]) for run in batch["runs"]] == [("50", "10"), ("60", "10")]
    result = call("/api/flowability", {"batches": [page_batch(batch)]})["batches"][0]
    assert result["t100_per_run"] == [pytest.approx(20.0), pytest.approx(100 * 10 / 60, abs=1e-6)]


def test_import_file_with_a_mode_column():
    text = (
        REQUIRED_HEADER + ",orifice_mode,orifice_mass_g,orifice_time_s\n"
        "A,1,,,,,,,Mass,100,12.3\n"
        "A,2,,,,,,,,100.0,12.5\n"          # the mode may be left empty in later lines
        "B,1,,,,,,,time,81.2,10\n"
        "C,1,,,,,,,,50,10\n"               # no mode: free input
    )
    a, b, c = call("/api/flowability_import", {"text": text})["batches"]
    assert (a["orifice_mode"], a["orifice_mass_g"]) == ("mass", "100")
    assert [(run["fm"], run["ft"]) for run in a["runs"]] == [("", "12.3"), ("", "12.5")]
    assert (b["orifice_mode"], b["orifice_time_s"]) == ("time", "10")
    assert [(run["fm"], run["ft"]) for run in b["runs"]] == [("81.2", "")]
    assert c["orifice_mode"] == "free" and c["runs"][0]["fm"] == "50"


@pytest.mark.parametrize("lines, expected", [
    (["A,1,,,,,,,fast,100,12.3"], "CSV line 2: 'orifice_mode' must be 'free', 'mass' or 'time' (received 'fast')."),
    (["A,1,,,,,,,mass,100,12.3", "A,2,,,,,,,time,100,12.3"],
     "CSV line 3: 'orifice_mode' is 'time', but an earlier line of the batch 'A' holds 'mass'."),
    (["A,1,,,,,,,mass,100,12.3", "A,2,,,,,,,mass,90,12.3"],
     "CSV line 3: 'orifice_mass_g' is '90', but an earlier line of the batch 'A' holds '100'."),
    (["A,1,,,,,,,time,80.1,10", "A,2,,,,,,,,80.3,10", "A,3,,,,,,,,80.3,12"],
     "CSV line 4: 'orifice_time_s' is '12', but an earlier line of the batch 'A' holds '10'."),
])
def test_import_refuses_a_contradiction(lines, expected):
    text = REQUIRED_HEADER + ",orifice_mode,orifice_mass_g,orifice_time_s\n" + "\n".join(lines) + "\n"
    with pytest.raises(ValueError) as error:
        call("/api/flowability_import", {"text": text})
    assert str(error.value).startswith(expected)


def test_sample_file_is_free_input():
    batches = call("/api/flowability_import", {"text": sample_text("flowability_complete_dataset.csv")})["batches"]
    assert {batch["orifice_mode"] for batch in batches} == {"free"}
