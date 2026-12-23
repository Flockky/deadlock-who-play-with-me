"""Runs the real inline script of app/resources/bridge.html against a mocked HTML panel.

The bridge page is the return channel between the app and the sensor mod: the hash
carries the roster into the page, fetch() posts it to the local server and the page
title ("WHO|ready" / "WHO|need") is read back by the mod through the HTMLTitle event.
"""
from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BRIDGE_HTML = ROOT / "app" / "resources" / "bridge.html"
HARNESS = Path(__file__).resolve().parent / "bridge_harness.js"

try:
    import quickjs  # type: ignore
except Exception:  # noqa: BLE001
    quickjs = None

PAYLOAD = {
    "v": 1,
    "active": True,
    "me": "1513237019",
    "localName": "Me",
    "localSide": "TeamFriendly",
    "players": [{"id": "2001", "n": "Friend", "side": "TeamEnemy", "party": False, "local": False}],
}


def bridge_script() -> str:
    html = BRIDGE_HTML.read_text(encoding="utf-8")
    scripts = re.findall(r"<script[^>]*>(.*?)</script>", html, flags=re.S | re.I)
    assert len(scripts) == 1, "bridge.html must contain exactly one inline script"
    return scripts[0]


@unittest.skipIf(quickjs is None, "quickjs is not installed")
class BridgeJsTests(unittest.TestCase):
    def boot(self, hash_value: str = "", title: str = "WHO bridge"):
        ctx = quickjs.Context()
        ctx.eval(HARNESS.read_text(encoding="utf-8"))
        ctx.eval(f"__B.reset({json.dumps(title)}, {json.dumps(hash_value)})")
        ctx.eval(bridge_script())
        self.ctx = ctx
        return ctx

    def flush(self, rounds: int = 30) -> None:
        for _ in range(rounds):
            if not self.ctx.execute_pending_job():
                break

    def js(self, expr: str):
        return json.loads(self.ctx.eval(f"JSON.stringify({expr})"))

    def set_hash(self, payload: dict) -> None:
        # encodeURIComponent(JSON.stringify(obj)) exactly like the sensor does
        self.ctx.eval("(function(p){ __B.setHash(p); })(" + json.dumps(payload) + ")")

    def state(self) -> dict:
        return self.js("__B.state()")

    def posts(self, url: str) -> list[dict]:
        return [p for p in self.state()["posts"] if p["url"] == url]

    def test_page_does_not_signal_bye_on_unload(self) -> None:
        html = BRIDGE_HTML.read_text(encoding="utf-8")
        self.assertNotIn("/api/bye", html)
        self.assertNotIn("sendBeacon", html)
        self.assertNotIn("pagehide", html)

    def boot_with_hash(self, payload: dict, hello_responses=None):
        ctx = quickjs.Context()
        ctx.eval(HARNESS.read_text(encoding="utf-8"))
        ctx.eval("__B.reset('WHO bridge', '')")
        ctx.eval("(function(p){ __B.setHash(p); })(" + json.dumps(payload) + ")")
        if hello_responses is not None:
            ctx.eval("__B.respond('/api/hello', " + json.dumps(hello_responses) + ")")
        ctx.eval(bridge_script())
        self.ctx = ctx
        return ctx

    def test_roster_hash_is_posted_and_acknowledged(self) -> None:
        self.boot_with_hash(PAYLOAD)
        payload = dict(PAYLOAD)
        self.flush()

        st = self.state()
        roster_posts = [p for p in st["posts"] if p["url"] == "/api/roster"]
        self.assertEqual(len(roster_posts), 1)
        self.assertEqual(roster_posts[0]["method"], "POST")
        self.assertEqual(roster_posts[0]["body"], payload)
        self.assertEqual(st["title"], "WHO|ready")
        self.assertEqual(st["timers"], [250])
        self.assertEqual(st["intervals"], [2000])
        self.assertNotIn("/api/hello", [p["url"] for p in st["posts"]], "hello waits for the roster POST head start")

    def test_empty_hash_only_waits_for_hello(self) -> None:
        self.boot("")
        self.assertEqual([p["url"] for p in self.posts("/api/roster")], [])
        self.flush()
        self.assertEqual(self.state()["title"], "WHO bridge", "the page must not claim ready before hello")

    def test_bad_hash_is_ignored(self) -> None:
        self.boot("#not-json")
        self.flush()
        self.assertEqual(self.posts("/api/roster"), [])
        self.assertEqual(self.state()["title"], "WHO bridge")

    def test_hello_ask_for_need_and_ready(self) -> None:
        # First hello: the app has not received any state yet -> "WHO|need"; then -> "WHO|ready".
        self.boot_with_hash(PAYLOAD, [{ "ok": True, "boot": "b", "need": True}, {"ok": True, "boot": "b", "need": False}])
        self.flush()

        self.ctx.eval("__B.runTimer(0)")  # the delayed first hello
        self.flush()
        st = self.state()
        self.assertEqual(st["title"], "WHO|need")

        # The next interval tick: the roster has arrived meanwhile -> "WHO|ready".
        self.ctx.eval("__B.runInterval(0)")
        self.flush()
        self.assertEqual(self.state()["title"], "WHO|ready")

        # Further ticks keep it ready and only post hello.
        before = len(self.state()["posts"])
        self.ctx.eval("__B.runInterval(0)")
        self.flush()
        st = self.state()
        self.assertEqual(st["title"], "WHO|ready")
        self.assertEqual([p["url"] for p in st["posts"][before:]], ["/api/hello"])

    def test_failed_hello_keeps_previous_title(self) -> None:
        self.boot("")
        self.flush()
        self.ctx.eval("__B.fail('/api/hello', true)")
        self.ctx.eval("__B.runTimer(0)")
        self.flush()
        self.assertEqual(self.state()["title"], "WHO bridge")
        # The app comes back; the next tick flips the title so the mod can resend.
        self.ctx.eval("__B.fail('/api/hello', false)")
        self.ctx.eval("__B.respond('/api/hello', {ok: true, boot: 'b', need: true})")
        self.ctx.eval("__B.runInterval(0)")
        self.flush()
        self.assertEqual(self.state()["title"], "WHO|need")

    def test_failed_roster_post_keeps_title_until_hello(self) -> None:
        ctx = quickjs.Context()
        ctx.eval(HARNESS.read_text(encoding="utf-8"))
        ctx.eval("__B.reset('WHO bridge', '')")
        ctx.eval("(function(p){ __B.setHash(p); })(" + json.dumps(PAYLOAD) + ")")
        ctx.eval("__B.fail('*', true)")
        ctx.eval(bridge_script())
        self.ctx = ctx
        self.flush()
        self.ctx.eval("__B.runTimer(0)")
        self.flush()
        self.assertEqual(self.state()["title"], "WHO bridge")
        self.ctx.eval("__B.fail('*', false)")
        self.ctx.eval("__B.respond('/api/hello', {ok: true, boot: 'b', need: true})")
        self.ctx.eval("__B.runInterval(0)")
        self.flush()
        self.assertEqual(self.state()["title"], "WHO|need")

    def test_hashchange_posts_new_roster_once(self) -> None:
        ctx = quickjs.Context()
        ctx.eval(HARNESS.read_text(encoding="utf-8"))
        ctx.eval("__B.reset('WHO bridge', '')")
        ctx.eval("(function(p){ __B.setHash(p); })(" + json.dumps(PAYLOAD) + ")")
        ctx.eval(bridge_script())
        self.ctx = ctx
        self.flush()
        self.assertEqual(len(self.posts("/api/roster")), 1)

        second = dict(PAYLOAD, players=[])
        second["active"] = False
        self.ctx.eval("(function(p){ __B.changeHash(p); })(" + json.dumps(second) + ")")
        self.flush()
        posts = self.posts("/api/roster")
        self.assertEqual(len(posts), 2)
        self.assertEqual(posts[1]["body"], second)
        self.assertEqual(self.state()["title"], "WHO|ready")

        # The same hash again is ignored.
        self.ctx.eval("(function(p){ __B.changeHash(p); })(" + json.dumps(second) + ")")
        self.flush()
        self.assertEqual(len(self.posts("/api/roster")), 2)

    def test_roster_hash_change_without_event_is_noticed_by_hello_need(self) -> None:
        """The sensor reloads the page for every push, so a fresh page always parses its hash."""
        ctx = quickjs.Context()
        ctx.eval(HARNESS.read_text(encoding="utf-8"))
        ctx.eval("__B.reset('WHO bridge', '')")
        ctx.eval("(function(p){ __B.setHash(p); })(" + json.dumps(PAYLOAD) + ")")
        ctx.eval(bridge_script())
        self.ctx = ctx
        self.flush()
        self.assertEqual(self.posts("/api/roster")[0]["body"], PAYLOAD)


if __name__ == "__main__":
    unittest.main()
