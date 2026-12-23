"""Runs the real sensor script (who_sensor.js) in a JS engine against a mocked HUD.

Requires the optional ``quickjs`` package; skipped when it is not installed.
"""
from __future__ import annotations

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SENSOR = ROOT / "sensor" / "panorama" / "scripts" / "who" / "who_sensor.js"
HARNESS = Path(__file__).resolve().parent / "sensor_harness.js"
BRIDGE_URL = "https://127.0.0.1:27342/bridge"

try:
    import quickjs  # type: ignore
except Exception:  # noqa: BLE001
    quickjs = None


def make_roster(count: int = 12) -> list[dict]:
    players = []
    names = ["Me", "Pal", "Ally2", "Ally3", "Ally4", "Ally5", "Enemy0", "Enemy1", "Enemy2", "Enemy3", "Enemy4", "Enemy5"]
    for i in range(count):
        players.append(
            {
                "acc": str(900000000 + i + 1),
                "name": names[i] if i < len(names) else f"Player{i}",
                "side": "TeamFriendly" if i < 6 else "TeamEnemy",
                "party": i == 1,
                "local": i == 0,
            }
        )
    return players


@unittest.skipIf(quickjs is None, "quickjs is not installed")
class SensorJsTests(unittest.TestCase):
    def setUp(self) -> None:
        source = SENSOR.read_text(encoding="utf-8").replace("__WHO_BRIDGE_URL__", BRIDGE_URL)
        self.ctx = quickjs.Context()
        self.ctx.eval(HARNESS.read_text(encoding="utf-8"))
        self.ctx.eval("__H.reset([])")
        self.ctx.eval(source)

    # ---- helpers -----------------------------------------------------------

    def js(self, expr: str):
        return self.ctx.eval(f"JSON.stringify({expr})")

    def roster(self, players: list[dict]) -> None:
        self.ctx.eval(f"__H.setRoster({json.dumps(players)})")

    def reset(self, players: list[dict]) -> None:
        # The script is an IIFE that binds the HUD once (setUp resets the harness before
        # evaluating it), so tests only swap the HUD tree via __H.setRoster().
        self.ctx.eval(f"__H.setRoster({json.dumps(players)})")

    def advance(self, ms: int) -> None:
        self.ctx.eval(f"__H.advance({int(ms)})")

    def urls(self) -> list[str]:
        return json.loads(self.js("__H.urls()"))

    def payloads(self) -> list:
        return json.loads(self.js("__H.payloads()"))

    def active(self) -> list[dict]:
        return [p for p in self.payloads() if p and p.get("active") is True]

    def title(self, text: str) -> None:
        self.ctx.eval(f"__H.title({json.dumps(text)})")

    def start_match(self, players: list[dict] | None = None) -> list[dict]:
        """Fresh harness state is provided by setUp; install roster, open scoreboard, push it."""
        players = players if players is not None else make_roster(12)
        self.reset(players)
        self.ctx.eval("__H.open()")
        self.advance(4000)  # scans at 0.8s and 1.3s -> first push at 1.3s
        self.assertEqual(len(self.active()), 1)
        self.title("WHO|ready")  # bridge page answered: switch to the slow 8s resync
        return players

    # ---- tests -------------------------------------------------------------

    def test_starts_inactive_and_uses_hidden_html_panel(self) -> None:
        self.reset([])
        self.advance(900)
        self.assertEqual(self.urls(), [])  # first tick only schedules; nothing to send yet
        self.advance(4000)
        urls = self.urls()
        self.assertEqual(len(urls), 1)
        self.assertTrue(urls[0].startswith(BRIDGE_URL + "?s=1#"))
        self.assertEqual(self.payloads()[0], {"v": 1, "active": False})

    def test_match_roster_is_pushed_after_two_identical_scans(self) -> None:
        players = make_roster(12)
        self.reset(players)
        self.ctx.eval("__H.open()")
        self.advance(900)  # tick at 0.8s: one scan, not settled yet
        self.assertEqual(self.active(), [])
        self.advance(500)  # tick at 1.3s: second identical scan -> settled -> push
        active = self.active()
        self.assertEqual(len(active), 1)
        payload = active[0]
        self.assertEqual(payload["v"], 1)
        self.assertEqual(payload["me"], "900000001")
        self.assertEqual(payload["localName"], "Me")
        self.assertEqual(payload["localSide"], "TeamFriendly")
        self.assertEqual(len(payload["players"]), 12)
        by_id = {p["id"]: p for p in payload["players"]}
        self.assertTrue(by_id["900000001"]["local"])
        self.assertEqual(by_id["900000001"]["side"], "TeamFriendly")
        self.assertTrue(by_id["900000002"]["party"])
        self.assertFalse(by_id["900000003"]["party"])
        self.assertEqual(by_id["900000007"]["side"], "TeamEnemy")
        self.assertEqual(by_id["900000007"]["n"], "Enemy0")
        self.assertTrue(self.urls()[-1].startswith(BRIDGE_URL + "?s="))

    def test_no_repush_without_changes_and_resync_uses_new_seq(self) -> None:
        self.start_match()
        first_count = len(self.urls())
        self.assertEqual(first_count, 1)
        self.advance(3000)
        self.assertEqual(len(self.urls()), first_count, "unchanged roster must not be re-pushed")
        self.advance(9000)  # resync every 8s
        urls = self.urls()
        self.assertGreater(len(urls), first_count)
        self.assertNotEqual(urls[-1], urls[first_count - 1])
        self.assertEqual(self.active()[-1]["players"], self.active()[0]["players"])

    def test_partial_scan_never_shrinks_pushed_roster(self) -> None:
        players = self.start_match()
        before = len(self.urls())
        self.roster(players[:10])  # two enemy panels flickered away
        self.advance(2500)
        self.assertEqual(len(self.urls()), before, "unchanged flags of a subset must not trigger a push")
        self.assertEqual(len(self.active()[-1]["players"]), 12)

    def test_party_flag_change_on_subset_merges_into_known_roster(self) -> None:
        players = self.start_match()
        changed = [dict(p) for p in players[:10]]
        changed[2]["party"] = True  # Ally2 joined the party; enemy panels are missing
        self.roster(changed)
        self.advance(2000)
        last = self.active()[-1]
        self.assertEqual(len(last["players"]), 12)
        by_id = {p["id"]: p for p in last["players"]}
        self.assertTrue(by_id["900000003"]["party"])
        self.assertEqual(by_id["900000012"]["side"], "TeamEnemy")

    def test_need_title_resends_last_payload(self) -> None:
        self.start_match()
        sent = len(self.urls())
        self.title("WHO|need")
        self.advance(600)
        urls = self.urls()
        self.assertEqual(len(urls), sent + 1)
        self.assertEqual(self.active()[-1]["players"], self.active()[0]["players"])

    def test_match_end_sends_inactive_after_misses(self) -> None:
        self.start_match()
        self.roster([])  # back to the menu / match ended
        self.advance(1100)  # two ticks without a roster: still considered in match
        self.assertTrue(self.payloads()[-1].get("active") is True, "not inactive after only a few misses")
        self.advance(4000)  # third miss -> match ended
        self.assertEqual(self.payloads()[-1], {"v": 1, "active": False})

    def test_new_match_replaces_roster(self) -> None:
        self.start_match()
        new_players = make_roster(11)
        new_players[0]["acc"] = "910000001"
        new_players[0]["name"] = "Me"
        self.roster(new_players)
        self.advance(2000)
        last = self.active()[-1]
        self.assertEqual(last["me"], "910000001")
        self.assertEqual(len(last["players"]), 11)
        self.assertNotIn("900000012", [p["id"] for p in last["players"]])

    def test_attribute_based_account_id_is_supported(self) -> None:
        players = make_roster(12)
        for p in players:
            p["accAttr"] = True
        self.reset(players)
        self.ctx.eval("__H.open()")
        self.advance(4000)
        self.title("WHO|ready")
        self.assertEqual(len(self.active()[-1]["players"]), 12)

    def test_scoreboard_closed_still_scans_slower(self) -> None:
        players = make_roster(12)
        self.reset(players)
        self.advance(3500)  # never opened; closed scan every 2s
        self.assertEqual(self.active(), [])
        self.advance(2500)
        self.assertEqual(len(self.active()), 1)
        self.assertEqual(len(self.active()[0]["players"]), 12)


if __name__ == "__main__":
    unittest.main()
