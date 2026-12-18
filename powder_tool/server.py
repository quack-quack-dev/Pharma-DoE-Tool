"""The local web server and the start of the tool."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler
from http.server import ThreadingHTTPServer
from pathlib import Path
import importlib
import importlib.util
import json
import re
import subprocess
import sys
import threading
import webbrowser

from .api import CALCULATIONS
from .export import TOOL_VERSION
from .media import list_available_media, resolve_media_file
from .paths import _get_executable_base_dir, get_resource_dir


# Optional packages: never required for start-up. Missing ones only disable the named feature.
#   cairosvg / svglib  -> vector PDF export of customized interactive graphs (else raster PDF via Pillow)
OPTIONAL_PACKAGES = (
    ("cairosvg", "vector PDF export of interactive graphs (preferred)"),
    ("svglib", "vector PDF export of interactive graphs (alternative, needs reportlab)"),
)


# "plotly" provides the offline copy of plotly.min.js (<package>/package_data/plotly.min.js) for the
# interactive graphs; only that file is read, the plotly Python API is never imported. When it is
# missing, ensure_plotly() installs it automatically once at start-up (needs internet that one time).
PLOTLY_PACKAGE = "plotly"


def _safe_print(message: str) -> None:
    """
    Writes a status line to stdout when a console stream is attached, silently
    ignoring detached streams (e.g., Windows pythonw / GUI subsystem launches)
    and degrading non-ASCII glyphs safely on legacy Windows codepages (cp437/cp850).
    """
    # Source: Zero-Crash Protocol (Rule #3) / PyInstaller Windows Console & Subsystem Guard
    stream = getattr(sys, "stdout", None)
    if stream is None:
        return
    try:
        stream.write(f"{message}\n")
        stream.flush()
    except UnicodeEncodeError:
        try:
            enc = getattr(stream, "encoding", None) or "ascii"
            safe_msg = message.encode(enc, errors="replace").decode(enc, errors="replace")
            stream.write(f"{safe_msg}\n")
            stream.flush()
        except (OSError, ValueError, AttributeError):
            return
    except (OSError, ValueError, AttributeError):
        return


def optional_package_available(name: str) -> bool:
    """
    Returns True when an optional package can be located AND imported. Any import-time
    failure (e.g. cairosvg installed but the native cairo library missing) counts as
    unavailable; it never propagates, so optional features cannot block start-up.
    """
    try:
        if importlib.util.find_spec(name) is None:
            return False
        importlib.import_module(name)
        return True
    except Exception:  # noqa: BLE001 - optional dependency probing must never crash the app
        return False


# Source: IETF RFC 6335 (local unregistered user port on 127.0.0.1 loopback)
PORT = 8765


# Source: IEC 80000-13 (10 MiB = 10 * 1024^2 bytes payload cap)
MAX_REQUEST_BYTES = 10 * 1024 * 1024


# Larger caps only for endpoints that receive client-rendered graph images (PNG/SVG) for
# PDF conversion or for bundling customized graphs into the existing ZIP downloads.
LARGE_REQUEST_LIMITS: dict[str, int] = {
    "/api/export_pdf": 96 * 1024 * 1024,
    "/api/zip_bundle": 256 * 1024 * 1024,
}


# Source: Group 5 offline asset layout — Plotly.js is bundled locally (never loaded from a CDN)
VENDOR_DIR_NAME = "vendor"


PLOTLY_ASSET_NAME = "plotly.min.js"


_PLOTLY_ASSET_LOCK = threading.Lock()


_PLOTLY_ASSET_CACHE: dict[str, object] = {}


def _plotly_asset_candidates() -> list[tuple[Path, str]]:
    """
    Ordered local candidate paths for plotly.min.js (never a network location):
      a) vendor/plotly.min.js beside the script / executable / .app bundle (optional override,
         e.g. created with --copy-plotly-to-vendor)
      b) sys._MEIPASS/vendor/plotly.min.js (PyInstaller --add-data "vendor:vendor" bundle)
      c) <plotly package folder>/package_data/plotly.min.js of the installed Python 'plotly'
         package (pip install plotly). This is the normal case when running the script; if the
         package is missing, ensure_plotly() installs it automatically at start-up. The package
         is only located with importlib.util.find_spec(); its Python API is never imported.
    """
    candidates: list[tuple[Path, str]] = [
        (_get_executable_base_dir() / VENDOR_DIR_NAME / PLOTLY_ASSET_NAME, "vendor/ folder"),
    ]
    meipass = getattr(sys, "_MEIPASS", None)
    if getattr(sys, "frozen", False) and meipass:
        candidates.append((Path(meipass) / VENDOR_DIR_NAME / PLOTLY_ASSET_NAME, "bundled executable"))
    try:
        spec = importlib.util.find_spec("plotly")
        if spec is not None and spec.origin:
            candidates.append(
                (Path(spec.origin).resolve().parent / "package_data" / PLOTLY_ASSET_NAME, "Python 'plotly' package")
            )
    except (ImportError, ValueError, OSError):
        pass
    return candidates


def _plotly_version(data: bytes) -> str:
    """
    Reads the Plotly.js version from the licence header of plotly.min.js. Matches both
    "plotly.js v4.1.1" and "plotly.js (basic - minified) v4.3.1".
    """
    head = data[:600].decode("utf-8", errors="replace")
    match = re.search(r"plotly\.js[^\n]*? v(\d+\.\d+\.\d+)", head)
    return match.group(1) if match else "unknown"


def load_plotly_asset() -> dict | None:
    """
    Loads plotly.min.js once from the first readable local candidate and caches it.
    Returns {"data": bytes, "source": str, "path": str, "version": str} or None.
    A missing asset never stops the application: the UI falls back to Matplotlib PNGs.
    """
    with _PLOTLY_ASSET_LOCK:
        if "result" in _PLOTLY_ASSET_CACHE:
            return _PLOTLY_ASSET_CACHE["result"]  # type: ignore[return-value]
        result = None
        for path, source in _plotly_asset_candidates():
            try:
                if path.is_file():
                    data = path.read_bytes()
                    if len(data) < 100_000:  # a truncated / placeholder file is not usable
                        continue
                    result = {
                        "data": data,
                        "source": source,
                        "path": str(path),
                        "version": _plotly_version(data),
                    }
                    break
            except OSError:
                continue
        _PLOTLY_ASSET_CACHE["result"] = result
        return result


def get_capabilities() -> dict:
    """Reports offline graph capabilities to the browser UI (no network access involved)."""
    asset = load_plotly_asset()
    vector_pdf = optional_package_available("cairosvg") or (
        optional_package_available("svglib") and optional_package_available("reportlab")
    )
    return {
        "ok": True,
        "tool_version": TOOL_VERSION,
        "plotly": asset is not None,
        "plotly_version": None if asset is None else asset["version"],
        "plotly_source": None if asset is None else asset["source"],
        "pdf_vector": bool(vector_pdf),
        "pdf_raster": optional_package_available("PIL"),
    }


# The page itself: address in the browser -> (file in web/, content type)
WEB_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "application/javascript; charset=utf-8"),
    "/graphs.css": ("graphs.css", "text/css; charset=utf-8"),
    "/graphs.js": ("graphs.js", "application/javascript; charset=utf-8"),
}

# Source: Matplotlib Thread-Safety Guide — serialize pyplot figure creation/closing across HTTP threads
_CALC_LOCK = threading.Lock()


class LocalHTTPServer(ThreadingHTTPServer):
    """
    Threaded 127.0.0.1 HTTP server with daemon worker threads so browser TCP
    preconnect sockets never stall requests or block clean server shutdown.
    """
    daemon_threads = True


class RequestHandler(BaseHTTPRequestHandler):
    """
    HTTP request handler serving embedded offline UI assets, dynamic relative
    media/ experiment files, and JSON calculation endpoints over 127.0.0.1
    with strict anti-crash payload validation.
    """

    def send_answer(self, status: int, content_type: str, data: bytes, cache: bool = False) -> None:
        try:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            # Static third-party library may be cached by the browser; app data/UI never is.
            self.send_header("Cache-Control", "private, max-age=86400" if cache else "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            return

    def send_json(self, status: int, payload: dict) -> None:
        try:
            body = json.dumps(payload, allow_nan=False).encode("utf-8")
        except (TypeError, ValueError) as exc:
            fallback = {"ok": False, "error": f"Response serialization failed: {exc}"}
            body = json.dumps(fallback, allow_nan=False).encode("utf-8")
            status = 500
        self.send_answer(status, "application/json; charset=utf-8", body)

    def do_GET(self) -> None:
        path = self.path.split("?", 1)[0]

        if path == "/api/media":
            self.send_json(200, list_available_media())
            return

        if path == "/api/capabilities":
            self.send_json(200, get_capabilities())
            return

        if path == "/" + VENDOR_DIR_NAME + "/" + PLOTLY_ASSET_NAME:
            asset = load_plotly_asset()
            if asset is None:
                # Served as harmless JS so the page can detect absence and use PNG fallback
                self.send_answer(
                    200,
                    "application/javascript; charset=utf-8",
                    b"window.__G5_PLOTLY_MISSING = true;",
                )
                return
            self.send_answer(200, "application/javascript; charset=utf-8", asset["data"], cache=True)
            return

        if path.startswith("/media/"):
            resolved = resolve_media_file(path[len("/media/"):])
            if resolved is None:
                self.send_answer(404, "text/plain; charset=utf-8", b"Media file not found")
                return
            file_path, content_type = resolved
            try:
                data = file_path.read_bytes()
            except OSError:
                self.send_answer(404, "text/plain; charset=utf-8", b"Unable to read media file")
                return
            self.send_answer(200, content_type, data)
            return

        web_file = WEB_FILES.get(path)
        if web_file is None:
            self.send_answer(404, "text/plain; charset=utf-8", b"Page not found")
            return
        file_name, content_type = web_file
        try:
            data = (get_resource_dir("web") / file_name).read_bytes()
        except OSError:
            self.send_answer(500, "text/plain; charset=utf-8", f"The file web/{file_name} is missing.".encode("utf-8"))
            return
        self.send_answer(200, content_type, data)

    def do_POST(self) -> None:
        path = self.path.split("?", 1)[0]

        if path == "/api/quit":
            self.send_json(200, {"ok": True})
            threading.Thread(target=self.server.shutdown, daemon=True).start()
            return

        if path not in CALCULATIONS:
            self.send_json(404, {"ok": False, "error": f"Unknown API endpoint: {path}"})
            return

        raw_length = self.headers.get("Content-Length", "0")
        try:
            length = int(raw_length)
        except ValueError:
            self.send_json(400, {"ok": False, "error": "Invalid Content-Length header."})
            return

        if length < 0:
            self.send_json(400, {"ok": False, "error": "Content-Length cannot be negative."})
            return
        max_bytes = LARGE_REQUEST_LIMITS.get(path, MAX_REQUEST_BYTES)
        if length > max_bytes:
            self.send_json(
                413,
                {"ok": False, "error": f"Request payload exceeds maximum limit ({max_bytes} bytes)."},
            )
            return

        raw_body = self.rfile.read(length)
        try:
            text_body = raw_body.decode("utf-8")
        except UnicodeDecodeError:
            self.send_json(400, {"ok": False, "error": "Request body must be valid UTF-8 text."})
            return

        try:
            inputs = json.loads(text_body) if text_body.strip() else {}
        except json.JSONDecodeError as exc:
            self.send_json(400, {"ok": False, "error": f"Invalid JSON request body: {exc.msg}"})
            return

        if not isinstance(inputs, dict):
            self.send_json(400, {"ok": False, "error": "JSON request body must be a JSON object."})
            return

        try:
            with _CALC_LOCK:
                answer = CALCULATIONS[path](inputs)
        except (ValueError, KeyError, TypeError, OverflowError) as exc:
            self.send_json(200, {"ok": False, "error": str(exc)})
            return
        except Exception as exc:
            self.send_json(500, {"ok": False, "error": f"Unexpected server error: {exc}"})
            return

        self.send_json(200, answer)

    def log_message(self, format: str, *args) -> None:
        """Suppresses default per-request HTTP stderr logging."""
        return


def report_graph_features() -> None:
    """Prints which interactive-graph / export features are available (never exits)."""
    asset = load_plotly_asset()
    if asset is None:
        _safe_print(
            "Interactive graphs: plotly.min.js NOT found -> static Matplotlib PNG graphs are used. "
            "Fix: pip install plotly"
        )
    else:
        _safe_print(f"Interactive graphs: Plotly.js v{asset['version']} (source: {asset['source']}).")
    missing = [f"{name} ({purpose})" for name, purpose in OPTIONAL_PACKAGES[:2] if not optional_package_available(name)]
    if len(missing) == 2:
        _safe_print(
            "Optional: vector PDF export unavailable (PDF falls back to high-resolution raster). "
            "Enable with: pip install cairosvg"
        )


def _plotly_package_installed() -> bool:
    """True when the Python 'plotly' package can be located (it is never imported)."""
    importlib.invalidate_caches()
    try:
        return importlib.util.find_spec(PLOTLY_PACKAGE) is not None
    except (ImportError, ValueError):
        return False


def install_plotly(upgrade: bool = False) -> bool:
    """
    Installs (or upgrades) the 'plotly' package into exactly the Python interpreter that runs
    this script ("<python> -m pip install plotly"), which is what PyCharm's
    Settings -> Python Interpreter -> + -> plotly -> Install Package does. Needs internet.
    Returns True on success; never raises.
    """
    if getattr(sys, "frozen", False):
        # In a PyInstaller executable sys.executable is the app itself, not a Python interpreter
        return False
    cmd = [sys.executable, "-m", "pip", "install", "--disable-pip-version-check"]
    if upgrade:
        cmd.append("--upgrade")
    cmd.append(PLOTLY_PACKAGE)
    _safe_print("Running: " + " ".join(cmd))
    try:
        proc = subprocess.run(cmd, timeout=600)
    except (OSError, subprocess.SubprocessError) as exc:
        _safe_print(f"Could not run pip: {exc}")
        return False
    with _PLOTLY_ASSET_LOCK:
        _PLOTLY_ASSET_CACHE.clear()  # look for plotly.min.js again after the install
    return proc.returncode == 0 and _plotly_package_installed()


def ensure_plotly() -> None:
    """
    Start-up check for the interactive graphs: when no plotly.min.js is available (no vendor/
    folder, no PyInstaller bundle, no 'plotly' package), installs the 'plotly' package once
    automatically. If that fails (e.g. no internet), the tool still starts and uses the static
    Matplotlib PNG graphs; nothing else depends on plotly.
    """
    if getattr(sys, "frozen", False) or load_plotly_asset() is not None:
        return
    _safe_print("The Python package 'plotly' (needed for the interactive graphs) is not installed.")
    _safe_print("Installing it once automatically (needs an internet connection) ...")
    if install_plotly():
        _safe_print("plotly installed successfully.")
        return
    _safe_print("Automatic installation of plotly failed -> static Matplotlib PNG graphs are used.")
    _safe_print(f"Install it manually with:  \"{sys.executable}\" -m pip install plotly")


def copy_plotly_to_vendor() -> int:
    """
    Copies the plotly.min.js found by load_plotly_asset() to vendor/plotly.min.js next to the
    script (creating the folder if needed). Used before PyInstaller builds:
        python Group_5_tool.py --copy-plotly-to-vendor
        pyinstaller --onefile --name Group_5_tool --add-data "vendor:vendor" \
                    --exclude-module pkg_resources Group_5_tool.py
    (On Windows with PyInstaller < 6, use "vendor;vendor".) Returns a process exit code.
    """
    asset = load_plotly_asset()
    if asset is None:
        _safe_print("Error: plotly.min.js not found. Fix: pip install plotly")
        return 1
    target = _get_executable_base_dir() / VENDOR_DIR_NAME / PLOTLY_ASSET_NAME
    try:
        if Path(asset["path"]).resolve() == target.resolve():
            _safe_print(f"{target} already exists (Plotly.js v{asset['version']}); nothing to copy.")
            return 0
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(asset["data"])
    except OSError as exc:
        _safe_print(f"Error: could not write {target}: {exc}")
        return 1
    _safe_print(f"Copied Plotly.js v{asset['version']} (source: {asset['source']})")
    _safe_print(f"    from: {asset['path']}")
    _safe_print(f"    to:   {target}")
    return 0


def main(argv: list[str] | None = None) -> None:
    """
    Verifies dependencies, starts the local offline HTTP server on 127.0.0.1,
    opens the dashboard in the default browser (unless --no-browser is passed),
    and shuts down cleanly on exit.
    """
    args = sys.argv[1:] if argv is None else list(argv)
    if "--install-plotly" in args:
        # Explicit (re)install / upgrade of plotly into this interpreter, then exit
        ok = install_plotly(upgrade=True)
        asset = load_plotly_asset()
        if ok and asset is not None:
            _safe_print(f"plotly is installed: Plotly.js v{asset['version']} (source: {asset['source']}).")
            return
        _safe_print("Installing plotly failed. Check the internet connection and the messages above.")
        sys.exit(1)
    ensure_plotly()
    if "--copy-plotly-to-vendor" in args:
        code = copy_plotly_to_vendor()
        if code:
            sys.exit(code)
        return
    open_browser = "--no-browser" not in args

    try:
        server = LocalHTTPServer(("127.0.0.1", PORT), RequestHandler)
    except OSError:
        # Fallback to OS-assigned ephemeral port if PORT is already occupied
        server = LocalHTTPServer(("127.0.0.1", 0), RequestHandler)

    address = f"http://127.0.0.1:{server.server_address[1]}/"
    _safe_print("Group 5 — Powder Characterization Tool (Offline Local Mode)")
    _safe_print(f"Open in your browser: {address}")
    report_graph_features()
    _safe_print("To stop: click 'Quit Server' on the web page or press Ctrl+C here.")

    if open_browser:
        try:
            webbrowser.open(address)
        except Exception:
            pass

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()

    _safe_print("Group 5 Powder Characterization Tool stopped cleanly.")
