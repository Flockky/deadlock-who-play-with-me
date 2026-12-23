"""HTTP-level tests for the local bridge server (GET /bridge, /api/* endpoints)."""
from __future__ import annotations

import json
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from tests.test_core import Clock, FakeService, ME, payload, wait_until

from app import config
from app.core import Core
from app.server import BridgeServer

BRIDGE_HTML = Path(__file__).resolve().parent.parent / "app" / "resources" / "bridge.html"


class BridgeServerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.clock = Clock()
        self.service = FakeService()
        self.core = Core(self.service, clock=self.clock, wall=Clock(1_800_000_000.0))
        self.server = BridgeServer(self.core, host="127.0.0.1", port=0)
        self.server.start()
        self.base = f"http://127.0.0.1:{self.server.port}"

    def tearDown(self) -> None:
        self.server.stop()

    # ---- helpers -----------------------------------------------------------

    def request(self, method: str, path: str, body=None, raw: bytes | None = None, headers: dict | None = None):
        data = raw
        hdrs = dict(headers or {})
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            hdrs.setdefault("Content-Type", "application/json")
        req = urllib.request.Request(self.base + path, data=data, method=method, headers=hdrs)
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status, dict(resp.headers), resp.read()
        except urllib.error.HTTPError as exc:
            return exc.code, dict(exc.headers), exc.read()

    def get_json(self, path: str):
        status, _, raw = self.request("GET", path)
        return status, json.loads(raw.decode("utf-8"))

    def post_json(self, path: str, body=None, **kwargs):
        status, _, raw = self.request("POST", path, body=body if body is not None else {}, **kwargs)
        return status, json.loads(raw.decode("utf-8"))

    # ---- tests -------------------------------------------------------------

    def test_bridge_page_is_served(self) -> None:
        status, headers, raw = self.request("GET", "/bridge?s=7")
        self.assertEqual(status, 200)
        self.assertIn("text/html", headers.get("Content-Type", ""))
        self.assertEqual(headers.get("Cache-Control"), "no-store")
        html = raw.decode("utf-8")
        self.assertIn("WHO|need", html)
        self.assertIn("WHO|ready", html)
        self.assertEqual(raw, BRIDGE_HTML.read_bytes())
        self.assertEqual(raw, self.server.bridge_html)
        # The GET is recorded as a diagnostic (the in-game HTML panel reached the app).
        _, snap = self.get_json("/api/status")
        self.assertEqual(snap["bridge_hits"], 1)
        self.assertGreater(snap["bridge_last_wall"], 0)
        self.assertEqual(snap["hello_hits"], 0)

    def test_health_and_unknown_routes(self) -> None:
        status, data = self.get_json("/health")
        self.assertEqual(status, 200)
        self.assertEqual(data["ok"], True)
        self.assertEqual(data["app"], config.APP_NAME)
        self.assertEqual(self.get_json("/nope")[0], 404)
        self.assertEqual(self.post_json("/api/nope")[0], 404)

    def test_status_snapshot(self) -> None:
        status, snap = self.get_json("/api/status")
        self.assertEqual(status, 200)
        self.assertFalse(snap["sensor_online"])
        self.assertEqual(snap["status"], "waiting")
        self.assertFalse(snap["has_roster"])
        self.assertEqual(snap["players"], [])

    def test_full_bridge_flow(self) -> None:
        # 1. The bridge page greets the app: the app has no state yet -> need=True.
        status, hello = self.post_json("/api/hello")
        self.assertEqual(status, 200)
        self.assertEqual(hello["ok"], True)
        self.assertEqual(hello["need"], True)
        self.assertEqual(hello["boot"], self.core.boot_id)
        _, snap = self.get_json("/api/status")
        self.assertTrue(snap["sensor_online"])
        self.assertEqual(snap["hello_hits"], 1)
        self.assertGreater(snap["hello_last_wall"], 0)

        # 2. The page posts the roster.
        status, ack = self.post_json("/api/roster", payload())
        self.assertEqual(status, 200)
        self.assertEqual(ack, {"ok": True})

        # 3. History resolves in the worker thread.
        self.assertTrue(wait_until(lambda: self.get_json("/api/status")[1]["status"] == "ok"))
        _, snap = self.get_json("/api/status")
        self.assertTrue(snap["sensor_online"])
        self.assertTrue(snap["has_roster"])
        self.assertEqual(snap["me"], ME)
        self.assertEqual(len(snap["players"]), 12)
        self.assertEqual(len(snap["data"]), 4)

        # 4. Next hello no longer asks for a resend.
        _, hello2 = self.post_json("/api/hello")
        self.assertEqual(hello2["need"], False)

        # 5. Match ended.
        status, ack = self.post_json("/api/roster", {"v": 1, "active": False})
        self.assertEqual(status, 200)
        _, snap = self.get_json("/api/status")
        self.assertEqual(snap["status"], "waiting")
        self.assertEqual(snap["data"], [])
        self.assertTrue(snap["sensor_online"])

        # 6. The game closed (legacy /api/bye is still accepted).
        status, ack = self.post_json("/api/bye")
        self.assertEqual(status, 200)
        self.assertFalse(self.get_json("/api/status")[1]["sensor_online"])

    def test_invalid_roster_is_rejected(self) -> None:
        status, data = self.post_json("/api/roster", {"v": 1, "active": True, "me": "abc", "players": [{"id": "2001", "n": "A"}]})
        self.assertEqual(status, 400)
        self.assertEqual(data["ok"], False)
        status, data = self.post_json("/api/roster", {"v": 1, "active": True, "me": ME, "players": [{"id": "x"}]})
        self.assertEqual(status, 400)
        self.assertEqual(self.get_json("/api/status")[1]["status"], "waiting")
        self.assertEqual(self.service.calls, [])

    def test_malformed_and_oversized_bodies(self) -> None:
        # Broken JSON.
        status, _, _ = self.request("POST", "/api/roster", raw=b"{not json", headers={"Content-Type": "application/json"})
        self.assertEqual(status, 400)
        # Empty body.
        status, _, _ = self.request("POST", "/api/roster", raw=b"")
        self.assertEqual(status, 400)
        # Body over the limit is refused before parsing.
        big = b'{"x":"' + b"a" * (config.MAX_BODY_BYTES + 10) + b'"}'
        status, _, _ = self.request("POST", "/api/roster", raw=big, headers={"Content-Type": "application/json"})
        self.assertEqual(status, 400)
        self.assertEqual(self.service.calls, [])
        self.assertEqual(self.post_json("/api/hello")[0], 200)

    def test_hello_with_empty_body(self) -> None:
        req = urllib.request.Request(self.base + "/api/hello", data=b"", method="POST")
        with urllib.request.urlopen(req, timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            data = json.loads(resp.read().decode("utf-8"))
        self.assertEqual(data["ok"], True)

    def test_get_hello_and_cors_headers(self) -> None:
        status, headers, raw = self.request("GET", "/api/hello?src=test", headers={"Origin": "null"})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(raw)["ok"], True)
        self.assertEqual(headers.get("Access-Control-Allow-Origin"), "*")
        self.assertEqual(self.get_json("/api/status")[1]["hello_hits"], 1)
        status, headers, raw = self.request(
            "OPTIONS",
            "/api/roster",
            headers={"Origin": "null", "Access-Control-Request-Method": "POST"},
        )
        self.assertEqual(status, 204)
        self.assertEqual(headers.get("Access-Control-Allow-Origin"), "*")
        self.assertEqual(headers.get("Access-Control-Allow-Methods"), "GET, POST, OPTIONS")
        self.assertEqual(headers.get("Access-Control-Allow-Headers"), "Content-Type")
        self.assertEqual(raw, b"")

    def test_server_stop_is_idempotent(self) -> None:
        self.server.stop()
        self.server.stop()
        with self.assertRaises(Exception):
            urllib.request.urlopen(self.base + "/health", timeout=2)


if __name__ == "__main__":
    unittest.main()
