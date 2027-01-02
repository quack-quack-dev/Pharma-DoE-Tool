# ===== TESTS WITH UNUSUAL INPUTS =====
# WHAT: Values exactly on a class limit, special characters, damaged files, huge numbers.
# CHECKS: calculation modules and server.py. Aim: always a readable message, never a crash.
"""
Edge cases found by the blind QA (AGENTS.md rule 5): unusual input must give a
readable message, and a value that lies exactly on a limit must get the right class.
"""

import base64
import io
import json
import threading
import urllib.error
import urllib.request
import zipfile

import pytest

from helpers import call
from powder_tool.flowability import classify_carr_index, classify_hausner_ratio, carr_hausner
from powder_tool.server import LocalHTTPServer, RequestHandler
from powder_tool.sieve import powder_balance

SIEVE_ROWS = [[1000, 100, 110], [500, 100, 130], [250, 100, 140], [0, 100, 120]]


@pytest.fixture(scope="module")
def address():
    """Starts the server on a free port for the tests in this file."""
    server = LocalHTTPServer(("127.0.0.1", 0), RequestHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def post(url: str, body: bytes):
    """Returns (status, JSON answer), also for error answers."""
    request = urllib.request.Request(url, data=body, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=10) as answer:
            return answer.status, json.loads(answer.read())
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read())


# ----- Values exactly on a limit -----

@pytest.mark.parametrize("v0, vf, expected", [
    (51.0, 45.9, "Excellent"),   # Carr index exactly 10 %
    (50.5, 40.4, "Fair"),        # exactly 20 %
    (50.4, 37.8, "Passable"),    # exactly 25 %
])
def test_carr_index_exactly_on_a_class_limit(v0, vf, expected):
    # The computer calculates 100 * (51.0 - 45.9) / 51.0 as 10.000000000000004.
    # Ph. Eur. 2.9.36, Table 2.9.36.-2: 10 % still belongs to "Excellent".
    carr = carr_hausner(50.0, v0, vf)["carr"]
    assert classify_carr_index(carr) == expected


@pytest.mark.parametrize("v0, vf, expected", [
    (64.9, 55.0, "Good"),    # Hausner ratio exactly 1.18
    (104.4, 72.0, "Poor"),   # exactly 1.45
])
def test_hausner_ratio_exactly_on_a_class_limit(v0, vf, expected):
    hausner = carr_hausner(50.0, v0, vf)["hausner"]
    assert classify_hausner_ratio(hausner) == expected


def test_values_just_above_a_class_limit_keep_the_next_class():
    assert classify_carr_index(10.01) == "Good"
    assert classify_hausner_ratio(1.1801) == "Fair"


@pytest.mark.parametrize("initial, retained", [(50.2, 47.69), (50.6, 48.07), (52.0, 49.4)])
def test_a_loss_of_exactly_5_percent_is_within_the_limit(initial, retained):
    # Ph. Eur. 2.9.38: the loss must not exceed 5 %; exactly 5 % is allowed
    assert powder_balance(retained, initial)["exceeds_loss_limit"] is False


def test_a_loss_just_above_5_percent_is_flagged():
    assert powder_balance(94.99, 100.0)["exceeds_loss_limit"] is True


# ----- Unusual text -----

@pytest.mark.parametrize("name", ["$$", "$\\frac{$", "cost $5 and $6"])
def test_dollar_signs_in_the_formulation_name_are_printed_as_typed(name):
    result = call("/api/sieve_report", {"rows": SIEVE_ROWS, "formulation": {"Formulation": name}})
    assert result["ok"] is True


def test_dollar_signs_in_a_file_name_do_not_stop_the_comparison():
    text = "mesh_um,empty_g,full_g\n1000,100,110\n500,100,130\n0,100,160\n"
    result = call("/api/compare", {"files": [{"name": "$$.csv", "text": text}]})
    assert result["ok"] is True


def test_csv_with_old_mac_line_endings_is_read():
    text = "mesh_um,empty_g,full_g,initial_mass_g\r1000,100,110,80\r0,100,160,\r"
    result = call("/api/read_sieve_csv", {"text": text})
    assert len(result["rows"]) == 2
    assert float(result["initial_mass"]) == 80.0


@pytest.mark.parametrize("route, text", [
    ("/api/read_sieve_csv", "mesh_um,empty_g,full_g,initial_mass_g,initial_mass_g\n500,0,60,100,50\n0,0,35,,\n"),
    ("/api/flowability_import",
     "sample_code,group_run,mass_g,v0_ml,vt_ml,total_height_mm,h_base_mm,diameter_mm,note,note\n"
     "A,1,25,50,42,30,0,60,x,y\n"),
])
def test_a_column_that_appears_twice_is_rejected(route, text):
    with pytest.raises(ValueError, match="twice|duplicate"):
        call(route, {"text": text})


def test_several_empty_columns_at_the_end_are_still_allowed():
    # Excel adds empty columns when cells to the right were touched once
    text = "mesh_um,empty_g,full_g,,\n1000,100,110,,\n0,100,160,,\n"
    assert len(call("/api/read_sieve_csv", {"text": text})["rows"]) == 2


# ----- Requests that must not give a server error -----

def test_deeply_nested_json_gives_a_readable_error(address):
    body = ('{"rows": ' + "[" * 100000 + "]" * 100000 + "}").encode("utf-8")
    status, answer = post(address + "/api/sieve", body)
    assert status == 400
    assert answer["ok"] is False


@pytest.mark.parametrize("route, inputs", [
    ("/api/flowability", {"batches": [{"name": "A", "runs": [{"m": 1e12, "v0": 1e12, "vf": 1e-300}]}]}),
    ("/api/sieve_report", {"rows": SIEVE_ROWS, "initial_mass": "1e-310"}),
])
def test_results_too_large_to_calculate_give_a_readable_error(address, route, inputs):
    status, answer = post(address + route, json.dumps(inputs).encode("utf-8"))
    assert status == 200
    assert answer["ok"] is False
    assert "too large" in answer["error"]


def damaged_zip() -> bytes:
    """A ZIP file whose packed content was overwritten."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("metadata.txt", "some text that is long enough to be packed " * 40)
    data = bytearray(buffer.getvalue())
    start = data.index(b"metadata.txt") + len(b"metadata.txt")
    data[start:start + 12] = b"\xff" * 12
    return bytes(data)


def test_a_damaged_report_zip_gives_a_readable_error(address):
    inputs = {"base_zip": base64.b64encode(damaged_zip()).decode("ascii"), "files": []}
    status, answer = post(address + "/api/zip_bundle", json.dumps(inputs).encode("utf-8"))
    assert status == 200
    assert answer["ok"] is False
    assert "ZIP" in answer["error"]


def test_half_a_character_in_a_text_gives_a_readable_error(address):
    # "\ud800" is only one half of a two-part character and cannot be written to a file
    body = b'{"rows": [[1000, 100, 110], [0, 100, 160]], "formulation": {"Formulation": "\\ud800"}}'
    status, answer = post(address + "/api/sieve_report", body)
    assert status == 400
    assert "character" in answer["error"]
