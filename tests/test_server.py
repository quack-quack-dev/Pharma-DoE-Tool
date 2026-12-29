"""
Tests of the local web server: the page is served, bad requests get a clear
answer instead of a crash, and only the tool's own page may send commands.
"""

import json
import re
import threading
import urllib.error
import urllib.request

import pytest

from powder_tool.server import LocalHTTPServer, RequestHandler, WEB_FILES


@pytest.fixture(scope="module")
def address():
    """Starts the server on a free port for the tests in this file."""
    server = LocalHTTPServer(("127.0.0.1", 0), RequestHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def get(url: str):
    with urllib.request.urlopen(url, timeout=10) as answer:
        return answer.status, answer.read()


def post(url: str, body: bytes, headers: dict = None):
    """Returns (status, JSON answer), also for error answers."""
    request = urllib.request.Request(url, data=body, headers=headers or {}, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=10) as answer:
            return answer.status, json.loads(answer.read())
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read())


def test_every_page_file_is_served(address):
    for path in WEB_FILES:
        status, data = get(address + path)
        assert status == 200, path
        assert len(data) > 1000, path


def test_every_script_named_in_the_page_is_served(address):
    page = get(address + "/")[1].decode("utf-8")
    scripts = re.findall(r'<script src="([^"]+)"', page)
    assert len(scripts) >= 3
    for path in scripts:
        assert get(address + path)[0] == 200, path


def test_plotly_is_shipped_with_the_tool(address):
    # The interactive graphs must work without any download (AGENTS.md rule 1)
    status, data = get(address + "/vendor/plotly.min.js")
    assert status == 200
    assert b"plotly.js v" in data[:200]
    capabilities = json.loads(get(address + "/api/capabilities")[1])
    assert capabilities["plotly"] is True


def test_media_pictures_are_listed_and_served(address):
    media = json.loads(get(address + "/api/media")[1])
    assert media["media_dir_exists"] is True
    assert len(media["all_files"]) == 4
    status, data = get(address + "/media/sieve_analysis.svg")
    assert status == 200 and b"<svg" in data


@pytest.mark.parametrize("path", ["/media/../Group_5_tool.py", "/media/missing.svg", "/unknown"])
def test_unknown_files_give_404(address, path):
    with pytest.raises(urllib.error.HTTPError) as error:
        get(address + path)
    assert error.value.code == 404


def test_calculation_over_http(address):
    status, answer = post(address + "/api/sample", b'{"sample": "sieve_pd01"}')
    assert status == 200 and answer["ok"] is True


@pytest.mark.parametrize("template, expected_file", [
    ("sieve", "template_sieve.csv"),
    ("compare", "template_sieve_comparison.csv"),
    ("flowability", "template_flowability.csv"),
])
def test_template_download_over_http(address, template, expected_file):
    payload = json.dumps({"template": template}).encode("utf-8")
    status, answer = post(address + "/api/template", payload, {"Origin": address})
    assert status == 200 and answer["ok"] is True
    assert answer["filename"] == expected_file
    assert len(answer["csv_text"]) > 50


def test_bad_input_gives_a_readable_error(address):
    status, answer = post(address + "/api/sieve", b'{"rows": "nonsense"}')
    assert status == 200
    assert answer["ok"] is False
    assert "rows" in answer["error"]


@pytest.mark.parametrize("body", [b"{not json", b"\xff\xfe", b"[1, 2, 3]", b'{"a": NaN}'])
def test_unreadable_request_bodies_are_rejected(address, body):
    status, answer = post(address + "/api/sieve", body)
    assert answer["ok"] is False
    assert status in (200, 400)


def test_unknown_api_address(address):
    status, answer = post(address + "/api/does_not_exist", b"{}")
    assert status == 404 and answer["ok"] is False


@pytest.mark.parametrize("headers", [
    {"Origin": "https://example.com"},          # another website open in the browser
    {"Host": "evil.example.com"},               # a foreign name pointed at 127.0.0.1
])
def test_other_websites_cannot_send_commands(address, headers):
    for path in ("/api/quit", "/api/sample"):
        status, answer = post(address + path, b'{"sample": "sieve_pd01"}', headers)
        assert status == 403
        assert answer["ok"] is False
    # The server is still running
    assert get(address + "/")[0] == 200


def test_own_page_may_send_commands(address):
    status, answer = post(address + "/api/sample", b'{"sample": "sieve_pd01"}', {"Origin": address})
    assert status == 200 and answer["ok"] is True


def test_many_requests_at_the_same_moment_are_all_answered(address):
    # A browser asks for all page files at once when the page opens.
    # None of these connections may be refused, or the page starts without some of its scripts.
    answers = []

    def fetch(path):
        try:
            answers.append(get(address + path)[0])
        except Exception as error:
            answers.append(repr(error))

    paths = [path for path in WEB_FILES if path != "/"] * 5
    threads = [threading.Thread(target=fetch, args=(path,)) for path in paths]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert answers == [200] * len(paths)


def test_second_server_on_occupied_port_is_refused(address):
    occupied_port = int(address.rsplit(":", 1)[1])
    with pytest.raises(OSError):
        duplicate = LocalHTTPServer(("127.0.0.1", occupied_port), RequestHandler)
        duplicate.server_close()


def test_frozen_server_survives_temp_cleanup_of_web_files(address, monkeypatch, tmp_path):
    import sys
    import powder_tool.server as srv

    meipass = tmp_path / "meipass"
    (meipass / "web").mkdir(parents=True)
    index_file = meipass / "web" / "index.html"
    index_file.write_text("<html><body>Preloaded Powder Tool</body></html>", encoding="utf-8")
    exe_dir = tmp_path / "app"
    exe_dir.mkdir()

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(meipass), raising=False)
    monkeypatch.setattr(sys, "executable", str(exe_dir / "Group_5_tool.exe"))
    monkeypatch.setattr(srv, "_PRELOADED_WEB_FILES", {})

    srv.preload_runtime_resources()
    index_file.unlink()

    status, body = get(address + "/")
    assert status == 200
    assert b"Preloaded Powder Tool" in body


def test_branding_assets_and_macos_app_base_dir(address, monkeypatch, tmp_path):
    import sys
    from powder_tool.paths import PROJECT_DIR, executable_base_dir

    page = get(address + "/")[1].decode("utf-8")
    assert 'href="/favicon.svg"' in page
    assert 'class="brand-logo"' in page

    for svg_route in ("/favicon.svg", "/logo.svg"):
        status, svg_bytes = get(address + svg_route)
        assert status == 200 and b"<svg" in svg_bytes

    assert (PROJECT_DIR / ".github" / "icons" / "Group_5_tool.ico").is_file()
    assert (PROJECT_DIR / ".github" / "icons" / "Group_5_tool.icns").is_file()

    mac_bin = tmp_path / "Applications" / "Group_5_tool.app" / "Contents" / "MacOS" / "Group_5_tool"
    mac_bin.parent.mkdir(parents=True)
    mac_bin.write_text("", encoding="utf-8")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(mac_bin))
    assert executable_base_dir() == (tmp_path / "Applications").resolve()


def test_loading_overlay_and_desktop_splash_asset(address):
    import struct
    from powder_tool.paths import PROJECT_DIR

    page = get(address + "/")[1].decode("utf-8")
    assert 'id="app-loading-overlay"' in page
    assert 'id="app-loading-bar"' in page
    assert 'id="app-loading-status"' in page
    assert len(re.findall(r"<h1\b", page)) == 1

    css = get(address + "/style.css")[1].decode("utf-8")
    assert ".app-loading-overlay" in css
    assert ".app-loading-overlay.is-ready" in css

    splash_png = PROJECT_DIR / ".github" / "icons" / "Group_5_splash.png"
    assert splash_png.is_file()
    raw = splash_png.read_bytes()
    assert raw[:8] == b"\x89PNG\r\n\x1a\n"
    assert raw[12:16] == b"IHDR"
    width, height, bit_depth, color_type = struct.unpack(">IIBB", raw[16:26])
    # Opaque RGB (color_type == 2) avoids semi-transparent magenta fringes in Windows Tcl splash
    assert (width, height) == (560, 284)
    assert bit_depth == 8 and color_type == 2


def test_windowed_none_streams_and_splash_lifecycle(monkeypatch):
    import sys
    import types
    import Group_5_tool as entry
    import powder_tool.server as srv

    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    # Before ensure_standard_streams(), say() still must not crash when stdout is None
    srv.say("no console attached")

    entry.ensure_standard_streams()
    assert sys.stdout is not None and sys.stderr is not None
    print("windowed print works", flush=True)
    sys.stderr.write("windowed stderr works\n")
    sys.stderr.flush()

    # Without pyi_splash installed, splash helpers are safe no-ops
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    entry.update_startup_splash("Loading (NumPy)...")
    srv.update_splash("Starting (127.0.0.1)...")
    srv.close_splash()

    # With active pyi_splash, status updates strip Tcl RPC parentheses and close() shuts it down
    events = []
    fake_splash = types.SimpleNamespace(
        alive=True,
        is_alive=lambda: fake_splash.alive,
        update_text=lambda msg: events.append(("text", msg)),
        close=lambda: (events.append(("close", "")), setattr(fake_splash, "alive", False)),
    )
    monkeypatch.setitem(sys.modules, "pyi_splash", fake_splash)
    entry.update_startup_splash("Loading (scientific) libraries...")
    srv.update_splash("Binding (127.0.0.1)...")
    srv.close_splash()
    srv.update_splash("Ignored after close")
    assert events == [
        ("text", "Loading scientific libraries..."),
        ("text", "Binding 127.0.0.1..."),
        ("close", ""),
    ]

    # Faulty pyi_splash IPC socket must never crash startup
    broken_splash = types.SimpleNamespace(
        is_alive=lambda: True,
        update_text=lambda _msg: (_ for _ in ()).throw(ConnectionError("IPC closed")),
        close=lambda: (_ for _ in ()).throw(RuntimeError("not initialized")),
    )
    monkeypatch.setitem(sys.modules, "pyi_splash", broken_splash)
    entry.update_startup_splash("Still safe")
    srv.update_splash("Still safe")
    srv.close_splash()


def test_server_main_writes_url_file_and_quits_cleanly(tmp_path):
    import time
    import powder_tool.server as srv

    url_file = tmp_path / "url.txt"
    worker = threading.Thread(
        target=srv.main,
        args=(["--no-browser", "--url-file", str(url_file)],),
        daemon=True,
    )
    worker.start()

    deadline = time.monotonic() + 10.0
    listen_url = ""
    while time.monotonic() < deadline:
        if url_file.is_file():
            content = url_file.read_text(encoding="utf-8").strip()
            if content.startswith("http://127.0.0.1:"):
                listen_url = content.rstrip("/")
                break
        time.sleep(0.05)

    assert listen_url.startswith("http://127.0.0.1:")
    status, html = get(listen_url + "/")
    assert status == 200 and b"app-loading-overlay" in html

    q_status, q_res = post(listen_url + "/api/quit", b"{}", {"Origin": listen_url})
    assert q_status == 200 and q_res["ok"] is True
    worker.join(timeout=5.0)
    assert not worker.is_alive()


def test_hosted_mode_allows_same_origin_and_blocks_quit(address, monkeypatch):
    local_status, local_html = get(address + "/")
    assert local_status == 200
    assert b'id="btn-quit"' in local_html

    monkeypatch.setenv("K_SERVICE", "pharma-doe-tool")

    hosted_status, hosted_html = get(address + "/")
    assert hosted_status == 200
    assert b'id="btn-quit"' not in hosted_html
    assert b"Quit server" not in hosted_html
    assert b'id="quit-overlay"' not in hosted_html
    assert b"Web edition" in hosted_html

    health_status, health_body = get(address + "/healthz")
    assert health_status == 200
    assert json.loads(health_body)["ok"] is True

    caps = json.loads(get(address + "/api/capabilities")[1])
    assert caps["hosted"] is True

    ok_status, ok_res = post(
        address + "/api/sample",
        b'{"sample": "sieve_pd01"}',
        {"Host": "pharma-doe.cloud.run", "Origin": "https://pharma-doe.cloud.run"},
    )
    assert ok_status == 200 and ok_res["ok"] is True

    bad_status, bad_res = post(
        address + "/api/sample",
        b'{"sample": "sieve_pd01"}',
        {"Host": "pharma-doe.cloud.run", "Origin": "https://evil.example.com"},
    )
    assert bad_status == 403 and bad_res["ok"] is False

    quit_status, quit_res = post(
        address + "/api/quit",
        b"{}",
        {"Host": "pharma-doe.cloud.run", "Origin": "https://pharma-doe.cloud.run"},
    )
    assert quit_status == 403 and quit_res["ok"] is False
    assert get(address + "/healthz")[0] == 200
