"""Localhost HTTP bridge between the sensor mod and the app."""
from __future__ import annotations

import json
import ssl
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from . import config
from .core import Core


class _Handler(BaseHTTPRequestHandler):
    server_version = "DeadlockTeammatesBridge/1.0"

    def log_message(self, fmt: str, *args: Any) -> None:  # noqa: A003 - stdlib signature
        return

    # ---- helpers ------------------------------------------------------------

    def _send_bytes(
        self,
        status: int,
        body: bytes,
        content_type: str,
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        try:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            # Pages loaded inside the game's HTML panel may have an opaque or
            # local origin; allow them to POST the roster to the bridge.
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            for key, value in (extra_headers or {}).items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass

    def _send_json(self, status: int, data: Any) -> None:
        body = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self._send_bytes(status, body, "application/json; charset=utf-8")

    def _read_json(self) -> Any:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return None
        if length <= 0:
            return None
        if length > config.MAX_BODY_BYTES:
            # Drain a bounded amount before answering 400: otherwise Windows may
            # reset the loopback connection while the client is still sending and
            # the client never sees the response.
            remaining = min(length, config.MAX_BODY_BYTES + 64 * 1024)
            while remaining > 0:
                try:
                    chunk = self.rfile.read(min(remaining, 64 * 1024))
                except (ConnectionError, OSError):
                    break
                if not chunk:
                    break
                remaining -= len(chunk)
            return None
        try:
            raw = self.rfile.read(length)
            return json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError, ConnectionError, OSError):
            return None

    @property
    def core(self) -> Core:
        return self.server.core  # type: ignore[attr-defined]

    # ---- routes -------------------------------------------------------------

    def do_GET(self) -> None:  # noqa: N802 - stdlib naming
        path = urlparse(self.path).path
        if path == "/bridge":
            try:
                self.core.note_bridge_get()
            except Exception:  # noqa: BLE001 - diagnostics must never break the bridge
                pass
            self._send_bytes(200, self.server.bridge_html, "text/html; charset=utf-8")  # type: ignore[attr-defined]
            return
        if path == "/health":
            self._send_json(200, {"ok": True, "app": config.APP_NAME})
            return
        if path == "/api/status":
            self._send_json(200, self.core.snapshot())
            return
        if path == "/api/hello":
            self._send_json(200, self.core.handle_hello())
            return
        self._send_json(404, {"ok": False, "error": "not found"})

    def do_OPTIONS(self) -> None:  # noqa: N802 - stdlib naming
        self._send_bytes(204, b"", "text/plain; charset=utf-8")

    def do_POST(self) -> None:  # noqa: N802 - stdlib naming
        path = urlparse(self.path).path
        if path == "/api/hello":
            self._read_json()
            self._send_json(200, self.core.handle_hello())
            return
        if path == "/api/bye":
            self._read_json()
            self.core.handle_bye()
            self._send_json(200, {"ok": True})
            return
        if path == "/api/roster":
            payload = self._read_json()
            if self.core.handle_roster(payload):
                self._send_json(200, {"ok": True})
            else:
                self._send_json(400, {"ok": False, "error": "bad roster"})
            return
        self._send_json(404, {"ok": False, "error": "not found"})


class BridgeServer:
    def __init__(
        self,
        core: Core,
        host: str = config.BRIDGE_HOST,
        port: int = config.BRIDGE_PORT,
        bridge_html_path: Path | None = None,
        ssl_context: ssl.SSLContext | None = None,
    ) -> None:
        self.core = core
        self.host = host
        path = bridge_html_path or (Path(__file__).resolve().parent / "resources" / "bridge.html")
        self.bridge_html = path.read_bytes()
        self._httpd = ThreadingHTTPServer((host, port), _Handler)
        self._httpd.daemon_threads = True
        self._httpd.core = core  # type: ignore[attr-defined]
        self._httpd.bridge_html = self.bridge_html  # type: ignore[attr-defined]
        self.ssl_context = ssl_context
        if ssl_context is not None:
            # Wrap the listening socket so every accepted connection is TLS.
            self._httpd.socket = ssl_context.wrap_socket(self._httpd.socket, server_side=True)
        self.port = int(self._httpd.server_address[1])
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(
            target=self._httpd.serve_forever,
            kwargs={"poll_interval": 0.2},
            name="bridge-http",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        try:
            self._httpd.shutdown()
        except Exception:  # noqa: BLE001
            pass
        try:
            self._httpd.server_close()
        except Exception:  # noqa: BLE001
            pass
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None

    def __enter__(self) -> "BridgeServer":
        self.start()
        return self

    def __exit__(self, *exc: Any) -> None:
        self.stop()
