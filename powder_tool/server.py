"""
The local web server and the start of the tool.

The server only listens on this computer (127.0.0.1). The browser asks it for
the page (files in web/), for pictures (media/), for Plotly.js (vendor/) and
for calculations (the /api/... addresses listed in api.py).
"""

from __future__ import annotations

from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib
import json
import os
import re
import signal
import socket
import sys
import threading
from urllib.parse import urlsplit
import webbrowser

from .api import CALCULATIONS, preload_sample_files
from .export import TOOL_VERSION
from .media import list_available_media, resolve_media_file
from .paths import executable_base_dir, get_resource_dir

# Port of the local web page. If it is already in use, a free one is chosen at start-up.
PORT = 8765

# Largest request body accepted by a calculation: 10 MiB
MAX_REQUEST_BYTES = 10 * 1024 * 1024

# Larger limits only where the browser sends finished graph images (PNG/SVG):
# for the PDF conversion and for adding customized graphs to a ZIP download.
LARGE_REQUEST_LIMITS = {
    "/api/export_pdf": 96 * 1024 * 1024,
    "/api/zip_bundle": 256 * 1024 * 1024,
}

# Plotly.js draws the interactive graphs. It ships with the tool in vendor/
# and is never loaded from the internet (AGENTS.md rule 1).
PLOTLY_ADDRESS = "/vendor/plotly.min.js"
PLOTLY_FILE = "plotly.min.js"

# The page itself: address in the browser -> (file in web/, content type)
WEB_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/favicon.svg": ("favicon.svg", "image/svg+xml; charset=utf-8"),
    "/logo.svg": ("logo.svg", "image/svg+xml; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "application/javascript; charset=utf-8"),
    "/doe.css": ("doe.css", "text/css; charset=utf-8"),
    "/doe.js": ("doe.js", "application/javascript; charset=utf-8"),
    "/graphs.css": ("graphs.css", "text/css; charset=utf-8"),
    "/graphs/core.js": ("graphs/core.js", "application/javascript; charset=utf-8"),
    "/graphs/style.js": ("graphs/style.js", "application/javascript; charset=utf-8"),
    "/graphs/figures.js": ("graphs/figures.js", "application/javascript; charset=utf-8"),
    "/graphs/graph.js": ("graphs/graph.js", "application/javascript; charset=utf-8"),
    "/graphs/graph-interaction.js": ("graphs/graph-interaction.js", "application/javascript; charset=utf-8"),
    "/graphs/graph-inspector.js": ("graphs/graph-inspector.js", "application/javascript; charset=utf-8"),
    "/graphs/export.js": ("graphs/export.js", "application/javascript; charset=utf-8"),
    "/graphs/drawer.js": ("graphs/drawer.js", "application/javascript; charset=utf-8"),
    "/graphs/api.js": ("graphs/api.js", "application/javascript; charset=utf-8"),
}

# In-memory copy of bundled web/ files populated at server start-up so a running
# single-file executable survives temporary-folder clean-up on Windows.
_PRELOADED_WEB_FILES: dict[str, bytes] = {}

# Matplotlib must not draw two figures at the same time, so calculations run one after another.
CALCULATION_LOCK = threading.Lock()


def is_hosted_mode() -> bool:
    """True when running in a hosted web environment (for example Cloud Run)."""
    return bool(os.environ.get("K_SERVICE") or os.environ.get("PORT"))


def _resolve_hosted_port() -> int:
    """Reads the listening port from PORT in hosted mode, falling back to 8080."""
    raw = os.environ.get("PORT", "8080").strip()
    try:
        port = int(raw)
    except ValueError:
        return 8080
    return port if 1 <= port <= 65535 else 8080


def optional_package_available(name: str) -> bool:
    """True when an optional package is installed and can be imported."""
    try:
        importlib.import_module(name)
        return True
    except Exception:  # an optional package must never stop the tool
        return False


@lru_cache(maxsize=1)
def load_plotly() -> bytes | None:
    """Reads vendor/plotly.min.js once. Returns None when the file is missing."""
    try:
        return (get_resource_dir("vendor") / PLOTLY_FILE).read_bytes()
    except OSError:
        if getattr(sys, "frozen", False):
            try:
                return (executable_base_dir() / "vendor" / PLOTLY_FILE).read_bytes()
            except OSError:
                return None
        return None


def preload_runtime_resources() -> None:
    """Caches sample CSVs, web page files and Plotly.js in memory at server start-up."""
    load_plotly()
    preload_sample_files()
    for file_name, _content_type in WEB_FILES.values():
        path = get_resource_dir("web") / file_name
        if not path.is_file() and getattr(sys, "frozen", False):
            path = executable_base_dir() / "web" / file_name
        if path.is_file():
            try:
                _PRELOADED_WEB_FILES[file_name] = path.read_bytes()
            except OSError:
                continue


def plotly_version(data: bytes) -> str:
    """Reads the version from the licence header at the top of plotly.min.js."""
    head = data[:600].decode("utf-8", errors="replace")
    match = re.search(r"plotly\.js[^\n]*? v(\d+\.\d+\.\d+)", head)
    return match.group(1) if match else "unknown"


def get_capabilities() -> dict:
    """Tells the page which graph and export features work on this computer."""
    plotly = load_plotly()
    vector_pdf = optional_package_available("cairosvg") or (
        optional_package_available("svglib") and optional_package_available("reportlab")
    )
    return {
        "ok": True,
        "tool_version": TOOL_VERSION,
        "plotly": plotly is not None,
        "plotly_version": None if plotly is None else plotly_version(plotly),
        "pdf_vector": vector_pdf,
        "pdf_raster": optional_package_available("PIL"),
        "hosted": is_hosted_mode(),
    }


class LocalHTTPServer(ThreadingHTTPServer):
    """Web server whose worker threads end together with the tool."""

    daemon_threads = True
    # On Windows, SO_REUSEADDR lets a second running instance bind the same port 8765 instead
    # of raising OSError, allowing a stale background server to steal requests from the new one.
    allow_reuse_address = os.name != "nt"
    # How many new connections may wait until the server gets to them. The page consists of
    # 16 files that a browser requests at the same moment; with Python's default of 5,
    # some of those connections are refused and the page starts without some of its scripts.
    request_queue_size = 128

    def server_bind(self) -> None:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


class RequestHandler(BaseHTTPRequestHandler):
    """Answers every request of the browser. No request may crash the tool (AGENTS.md rule 3)."""

    def send_answer(self, status: int, content_type: str, data: bytes, cache: bool = False) -> None:
        """Sends one complete answer (status, headers and content) to the browser."""
        try:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            # Only the unchanging Plotly file may be kept by the browser; results never are.
            self.send_header("Cache-Control", "private, max-age=86400" if cache else "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            return  # the browser tab was closed in the meantime

    def send_text(self, status: int, message: str) -> None:
        """Sends a short plain-text answer, used for "not found" messages."""
        self.send_answer(status, "text/plain; charset=utf-8", message.encode("utf-8"))

    def send_json(self, status: int, payload: dict) -> None:
        """Sends a dict as JSON. NaN and Infinity are not valid JSON and give an error answer instead."""
        try:
            body = json.dumps(payload, allow_nan=False).encode("utf-8")
        except (TypeError, ValueError) as exc:
            body = json.dumps({"ok": False, "error": f"Response serialization failed: {exc}"}).encode("utf-8")
            status = 500
        self.send_answer(status, "application/json; charset=utf-8", body)

    def send_error_json(self, status: int, message: str) -> None:
        """Sends an error message in the form the page expects: {"ok": false, "error": ...}."""
        self.send_json(status, {"ok": False, "error": message})

    def request_comes_from_own_page(self) -> bool:
        """
        True when a POST request was sent by the tool's own page (or by a program
        on this computer), and not by some other website open in the browser.

        Browsers add an "Origin" header that names the page a request comes from.
        The "Host" check stops websites that point their own name at 127.0.0.1.
        """
        if is_hosted_mode():
            host = self.headers.get("Host", "").strip().lower()
            if not host:
                return False
            origin = self.headers.get("Origin")
            if origin is None:
                return True
            return urlsplit(origin).netloc.lower() == host

        own_port = self.server.server_address[1]
        own_hosts = {f"127.0.0.1:{own_port}", f"localhost:{own_port}"}
        if self.headers.get("Host", "") not in own_hosts:
            return False
        origin = self.headers.get("Origin")
        if origin is None:
            return True  # not sent by a web page (for example a test script)
        return urlsplit(origin).netloc in own_hosts

    def do_HEAD(self) -> None:
        """Answers lightweight health/availability probes without sending a body."""
        path = self.path.split("?", 1)[0]
        if path == "/healthz":
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
        elif path in WEB_FILES or path == PLOTLY_ADDRESS:
            self.send_response(200)
            self.end_headers()
        else:
            self.send_response(404)
            self.end_headers()

    def do_GET(self) -> None:
        """Answers a request for a file: the page, a picture, Plotly.js, or the two small info lists."""
        path = self.path.split("?", 1)[0]

        if path == "/healthz":
            self.send_json(200, {"ok": True})
        elif path == "/api/media":
            self.send_json(200, list_available_media())
        elif path == "/api/capabilities":
            self.send_json(200, get_capabilities())
        elif path == PLOTLY_ADDRESS:
            self.send_plotly()
        elif path.startswith("/media/"):
            self.send_media_file(path[len("/media/"):])
        elif path in WEB_FILES:
            self.send_web_file(*WEB_FILES[path])
        else:
            self.send_text(404, "Page not found")

    def send_plotly(self) -> None:
        """Sends vendor/plotly.min.js, or a one-line stand-in when the file is missing."""
        content_type = "application/javascript; charset=utf-8"
        plotly = load_plotly()
        if plotly is None:
            # A harmless script, so the page notices the missing file and shows the static images instead
            self.send_answer(200, content_type, b"window.__G5_PLOTLY_MISSING = true;")
        else:
            self.send_answer(200, content_type, plotly, cache=True)

    def send_media_file(self, relative_path: str) -> None:
        """Sends one picture, video or PDF from the media/ folder."""
        resolved = resolve_media_file(relative_path)
        if resolved is None:
            self.send_text(404, "Media file not found")
            return
        file_path, content_type = resolved
        try:
            data = file_path.read_bytes()
        except OSError:
            self.send_text(404, "Unable to read media file")
            return
        self.send_answer(200, content_type, data)

    def send_web_file(self, file_name: str, content_type: str) -> None:
        """Sends one file of the page from the web/ folder."""
        data: bytes | None = None
        try:
            data = (get_resource_dir("web") / file_name).read_bytes()
        except OSError:
            if getattr(sys, "frozen", False):
                try:
                    data = (executable_base_dir() / "web" / file_name).read_bytes()
                except OSError:
                    data = _PRELOADED_WEB_FILES.get(file_name)
        if data is None:
            self.send_text(500, f"The file web/{file_name} is missing.")
            return
        if file_name == "index.html" and is_hosted_mode():
            text = data.decode("utf-8")
            text = re.sub(r'[ \t]*<button\b[^>]*\bid="btn-quit"[^>]*>.*?</button>\r?\n?', "", text, flags=re.DOTALL)
            text = re.sub(r'[ \t]*<div\b[^>]*\bid="quit-overlay"[^>]*>.*?</div>\s*</div>\r?\n?', "", text, flags=re.DOTALL)
            text = text.replace("Runs offline on this computer", "Web edition")
            text = text.replace("Offline local execution (127.0.0.1)", "Web edition")
            data = text.encode("utf-8")
        self.send_answer(200, content_type, data)

    def do_POST(self) -> None:
        """Answers a calculation request: checks the sender, reads the JSON body and runs the function from api.py."""
        path = self.path.split("?", 1)[0]

        if not self.request_comes_from_own_page():
            self.send_error_json(403, "Requests are only accepted from the tool's own page.")
            return

        if path == "/api/quit":
            if is_hosted_mode():
                self.send_error_json(403, "Server shutdown is disabled in hosted web mode.")
                return
            self.send_json(200, {"ok": True})
            threading.Thread(target=self.server.shutdown, daemon=True).start()
            return

        if path not in CALCULATIONS:
            self.send_error_json(404, f"Unknown API endpoint: {path}")
            return

        inputs = self.read_json_body(LARGE_REQUEST_LIMITS.get(path, MAX_REQUEST_BYTES))
        if inputs is None:
            return  # read_json_body has already sent the error

        try:
            with CALCULATION_LOCK:
                answer = CALCULATIONS[path](inputs)
        except (ValueError, KeyError, TypeError, OverflowError) as exc:
            # Bad input: the page shows this message next to the form
            self.send_error_json(200, str(exc))
            return
        except Exception as exc:  # anything unforeseen must not stop the server
            self.send_error_json(500, f"Unexpected server error: {exc}")
            return

        # Extreme input (for example a volume of 1e-300 mL) passes the checks of the single
        # values but gives a result beyond what a computer can calculate (infinity).
        try:
            json.dumps(answer, allow_nan=False)
        except ValueError:
            self.send_error_json(200, "The entered values give a result that is too large to calculate. "
                                      "Please check the numbers for typing mistakes.")
            return
        self.send_json(200, answer)

    def read_json_body(self, max_bytes: int) -> dict | None:
        """Reads and checks the JSON body of a request. Sends an error and returns None if it is unusable."""
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self.send_error_json(400, "Invalid Content-Length header.")
            return None
        if length < 0:
            self.send_error_json(400, "Content-Length cannot be negative.")
            return None
        if length > max_bytes:
            self.send_error_json(413, f"Request payload exceeds maximum limit ({max_bytes} bytes).")
            return None

        try:
            text = self.rfile.read(length).decode("utf-8")
        except UnicodeDecodeError:
            self.send_error_json(400, "Request body must be valid UTF-8 text.")
            return None
        try:
            inputs = json.loads(text) if text.strip() else {}
        except json.JSONDecodeError as exc:
            self.send_error_json(400, f"Invalid JSON request body: {exc.msg}")
            return None
        except RecursionError:
            self.send_error_json(400, "Invalid JSON request body: lists are nested too deeply.")
            return None
        if not isinstance(inputs, dict):
            self.send_error_json(400, "JSON request body must be a JSON object.")
            return None
        # JSON can spell a character as "\ud83d\ude00". Only one half of such a pair is not a
        # character and could not be written to a file later, so it is refused here.
        if "\\ud" in text.lower():
            try:
                json.dumps(inputs, ensure_ascii=False).encode("utf-8")
            except UnicodeEncodeError:
                self.send_error_json(400, "The request contains a damaged character in a text field.")
                return None
        return inputs

    def log_message(self, format: str, *args) -> None:
        """Keeps the console quiet: no line per request."""


def say(message: str) -> None:
    """Prints a status line. Does nothing when no console is attached (packaged executable)."""
    if sys.stdout is None:
        return
    try:
        print(message, flush=True)
    except (OSError, ValueError, AttributeError):
        pass


def update_splash(status: str) -> None:
    """Updates the native PyInstaller splash screen caption when running as a packaged app."""
    if not getattr(sys, "frozen", False) and "pyi_splash" not in sys.modules:
        return
    try:
        import pyi_splash  # type: ignore[import-not-found]
        if pyi_splash.is_alive():
            clean = status.replace("(", "").replace(")", "")
            pyi_splash.update_text(clean)
    except Exception:
        pass


def close_splash() -> None:
    """Dismisses the native PyInstaller splash screen once the server is ready."""
    if not getattr(sys, "frozen", False) and "pyi_splash" not in sys.modules:
        return
    try:
        import pyi_splash  # type: ignore[import-not-found]
        pyi_splash.close()
    except Exception:
        pass


def _parse_url_file_arg(args: list[str]) -> str | None:
    """Extracts an optional --url-file path used by automated smoke tests of windowed builds."""
    for idx, arg in enumerate(args):
        if arg == "--url-file" and idx + 1 < len(args):
            return args[idx + 1]
        if arg.startswith("--url-file="):
            return arg.split("=", 1)[1]
    return None


def report_graph_features() -> None:
    """Prints whether the interactive graphs and the vector PDF export are available."""
    plotly = load_plotly()
    if plotly is None:
        say("Interactive graphs: vendor/plotly.min.js is missing, so static images are shown instead.")
    else:
        say(f"Interactive graphs: Plotly.js v{plotly_version(plotly)} from the vendor/ folder.")
    if not get_capabilities()["pdf_vector"]:
        say("Optional: for vector PDF export of graphs install cairosvg (without it, PDFs contain an image).")


def main(argv: list[str] | None = None) -> None:
    """Starts the server, opens the page locally when appropriate, and waits until stopped."""
    args = sys.argv[1:] if argv is None else list(argv)
    hosted = is_hosted_mode()
    open_browser = (not hosted) and ("--no-browser" not in args)
    url_file = _parse_url_file_arg(args)

    update_splash("Preloading offline web interface...")
    preload_runtime_resources()

    if hosted:
        listen_port = _resolve_hosted_port()
        server = LocalHTTPServer(("0.0.0.0", listen_port), RequestHandler)
        address = f"http://0.0.0.0:{server.server_address[1]}/"
    else:
        update_splash("Binding local server on 127.0.0.1...")
        try:
            server = LocalHTTPServer(("127.0.0.1", PORT), RequestHandler)
        except OSError:
            # The usual port is taken (for example the tool is already running): let the system pick a free one
            server = LocalHTTPServer(("127.0.0.1", 0), RequestHandler)
        address = f"http://127.0.0.1:{server.server_address[1]}/"

    if url_file:
        try:
            with open(url_file, "w", encoding="utf-8") as fh:
                fh.write(address + "\n")
        except OSError:
            pass

    if hosted:
        say("Group 5 - Powder Characterization Tool (Hosted Web Mode)")
        say(f"Listening on: {address}")
        report_graph_features()
        if threading.current_thread() is threading.main_thread():
            def _handle_sigterm(_signum, _frame) -> None:
                threading.Thread(target=server.shutdown, daemon=True).start()
            signal.signal(signal.SIGTERM, _handle_sigterm)
    else:
        say("Group 5 - Powder Characterization Tool (Offline Local Mode)")
        say(f"Open in your browser: {address}")
        report_graph_features()
        say("To stop: click 'Quit Server' on the web page or press Ctrl+C here.")

    if open_browser:
        update_splash("Opening browser...")
        try:
            webbrowser.open(address)
        except Exception:  # no browser available: the address is printed above
            pass

    close_splash()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        close_splash()
        server.server_close()

    say("Group 5 Powder Characterization Tool stopped cleanly.")

