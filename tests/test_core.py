"""Tests for the Core state machine (sensor heartbeat, history fetch lifecycle, profiles)."""
from __future__ import annotations

import threading
import time
import unittest

from app import config
from app.core import Core, normalize_players, parse_roster, visible_entries

ME = "1513237019"


class Clock:
    def __init__(self, start: float = 100.0) -> None:
        self.t = start

    def __call__(self) -> float:
        return self.t

    def advance(self, seconds: float) -> None:
        self.t += seconds


class FakeService:
    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.result: list[dict] = [
            {"id": "2001", "n": "Ally", "m": 2, "mw": 1, "e": 0, "ew": 0},
            {"id": "2002", "n": "Enemy", "m": 0, "e": 3, "ew": 2},
            {"id": "2003", "n": "PartyPal", "m": 5, "mw": 5, "e": 0, "ew": 0},
            {"id": "2004", "n": "Me", "m": 0, "e": 0, "ew": 0},
        ]
        self.error: Exception | None = None
        self.gate: threading.Event | None = None
        self.started = threading.Event()
        self.profile_data: dict = {"m": 1, "e": 0, "mw": 1, "ew": 0, "local": 0, "list": []}
        self.profile_error: Exception | None = None
        self.profile_calls: list[tuple] = []

    def roster(self, me, players, fresh=True):
        self.calls.append((me, [dict(p) for p in players], fresh))
        self.started.set()
        gate = self.gate
        if gate is not None:
            gate.wait(3.0)
        if self.error is not None:
            raise self.error
        return [dict(e) for e in self.result]

    def profile(self, me, player_id):
        self.profile_calls.append((me, player_id))
        if self.profile_error is not None:
            raise self.profile_error
        return dict(self.profile_data)


def make_players(n: int = 12) -> list[dict]:
    out = [{"id": ME, "n": "Me", "side": "TeamFriendly", "party": False, "local": True}]
    for i in range(1, n):
        side = "TeamFriendly" if i < 6 else "TeamEnemy"
        out.append({
            "id": str(2000 + i),
            "n": "PartyPal" if i == 3 else f"Player{i}",
            "side": side,
            "party": i == 3,
            "local": False,
        })
    return out


def payload(players: list[dict] | None = None, **overrides) -> dict:
    data = {
        "v": 1,
        "active": True,
        "me": ME,
        "localName": "Me",
        "localSide": "TeamFriendly",
        "players": make_players() if players is None else players,
    }
    data.update(overrides)
    return data


def wait_until(predicate, timeout: float = 3.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.005)
    return bool(predicate())


class HelperTests(unittest.TestCase):
    def test_normalize_players(self) -> None:
        raw = [
            {"id": "123", "n": "  Name  ", "side": "TeamEnemy", "party": 1, "local": 0},
            {"id": "123", "n": "Duplicate"},
            {"id": "abc", "n": "Bad"},
            {"id": "456", "n": "X" * 100, "side": "Weird"},
            "junk",
            None,
            {"id": 789, "n": "Num"},
        ]
        out = normalize_players(raw)
        self.assertEqual([p["id"] for p in out], ["123", "456", "789"])
        self.assertEqual(out[0]["n"], "Name")
        self.assertEqual(out[0]["side"], "TeamEnemy")
        self.assertTrue(out[0]["party"])
        self.assertFalse(out[0]["local"])
        self.assertEqual(out[1]["side"], "")
        self.assertEqual(len(out[1]["n"]), 64)
        self.assertEqual(out[2]["n"], "Num")
        self.assertEqual(normalize_players("nope"), [])

    def test_parse_roster_sorts_and_fills_defaults(self) -> None:
        parsed = parse_roster([
            {"id": "200", "n": "b", "m": 1, "e": 1, "last": {"side": "with", "win": 1, "hero": "Haze", "k": 1, "d": 2, "a": 3, "time": 50, "mode": "Ranked"}},
            {"id": "100", "n": "A", "m": 5, "mw": 4, "e": 0, "ew": 0},
            {"id": "bad"},
            {"id": "12"},
            "junk",
        ])
        self.assertEqual([e["id"] for e in parsed], ["100", "200"])
        self.assertEqual(parsed[0]["mw"], 4)
        self.assertIsNone(parsed[0]["last"])
        self.assertEqual(parsed[1]["last"], {"side": "with", "win": 1, "hero": "Haze", "k": 1, "d": 2, "a": 3, "time": 50, "mode": "Ranked"})
        self.assertEqual(parsed[1]["mw"], 0)
        self.assertFalse(parsed[1]["recent"])

    def test_visible_entries_hides_local_and_party_and_sorts(self) -> None:
        data = [
            {"id": ME, "n": "Me", "m": 0, "e": 0},
            {"id": "10", "n": "Party", "m": 9, "e": 0},
            {"id": "11", "n": "beta", "m": 1, "e": 0},
            {"id": "12", "n": "Alpha", "m": 0, "e": 1},
            {"id": "13", "n": "Gone", "m": 4, "e": 0},
        ]
        players = [
            {"id": "10", "party": True},
            {"id": "11", "party": False},
            {"id": "12", "party": False},
        ]
        out = visible_entries(data, ME, players)
        self.assertEqual([e["id"] for e in out], ["13", "12", "11"])


class CoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.clock = Clock()
        self.wall = Clock(1_800_000_000.0)
        self.service = FakeService()
        self.core = Core(self.service, clock=self.clock, wall=self.wall)
        self.events: list[str] = []
        self.core.add_listener(self._on_change)

    def _on_change(self) -> None:
        self.events.append(self.core.status)

    # ---- heartbeat ---------------------------------------------------------

    def test_hello_reports_need_until_any_state_was_received(self) -> None:
        first = self.core.handle_hello()
        self.assertTrue(first["ok"])
        self.assertTrue(first["need"])
        self.assertEqual(first["boot"], self.core.boot_id)
        self.assertTrue(self.core.handle_roster({"v": 1, "active": False}))
        second = self.core.handle_hello()
        self.assertFalse(second["need"])

    def test_sensor_online_flag_and_change_notifications(self) -> None:
        self.assertFalse(self.core.snapshot()["sensor_online"])
        self.core.handle_hello()
        self.assertTrue(self.core.snapshot()["sensor_online"])
        self.assertEqual(len(self.events), 1, "offline -> online must notify")
        self.core.handle_hello()
        self.core.handle_hello()
        self.assertEqual(len(self.events), 1, "repeated hello while online must not notify")

        # Just below the timeout: still online.
        self.clock.advance(config.HEARTBEAT_TIMEOUT - 0.1)
        self.core.tick()
        self.assertTrue(self.core.snapshot()["sensor_online"])

        # Past the timeout: tick detects the lost sensor and notifies once.
        self.clock.advance(0.2)
        self.core.tick()
        self.assertFalse(self.core.snapshot()["sensor_online"])
        self.assertEqual(len(self.events), 2)
        self.core.tick()
        self.assertEqual(len(self.events), 2)

        # The sensor comes back: hello notifies again.
        self.core.handle_hello()
        self.assertEqual(len(self.events), 3)
        self.assertTrue(self.core.snapshot()["sensor_online"])

    def test_bye_marks_sensor_offline(self) -> None:
        self.core.handle_hello()
        self.core.handle_bye()
        self.assertFalse(self.core.is_sensor_online())
        self.assertFalse(self.core.snapshot()["sensor_online"])

    # ---- validation --------------------------------------------------------

    def test_invalid_payloads_are_rejected_without_side_effects(self) -> None:
        self.assertFalse(self.core.handle_roster("nope"))
        self.assertFalse(self.core.handle_roster(None))
        self.assertFalse(self.core.handle_roster(payload(me="abc")))
        self.assertFalse(self.core.handle_roster(payload(players=[{"id": "x"}])))
        self.assertEqual(self.service.calls, [])
        self.assertEqual(self.core.status, "waiting")
        self.assertEqual(self.events, [])
        self.assertFalse(self.core.snapshot()["sensor_online"], "rejected payloads are not heartbeats")
        self.assertTrue(self.core.handle_hello()["need"], "rejected payloads do not count as received state")

    def test_active_payload_without_players_is_treated_as_inactive(self) -> None:
        self.assertTrue(self.core.handle_roster({"v": 1, "active": True, "me": ME, "players": []}))
        snap = self.core.snapshot()
        self.assertEqual(snap["status"], "waiting")
        self.assertFalse(snap["has_roster"])
        self.assertEqual(self.service.calls, [])

    def test_active_payload_normalisation(self) -> None:
        players = [
            {"id": ME, "n": "Me", "side": "TeamFriendly", "local": True},
            {"id": "2001", "n": "A" * 80, "side": "Weird", "party": True},
            {"id": "2001", "n": "dup"},
        ]
        self.assertTrue(self.core.handle_roster(payload(players=players, localSide="Nope", localName="N" * 100)))
        snap = self.core.snapshot()
        self.assertEqual(snap["local_side"], "TeamFriendly")
        self.assertEqual(len(snap["local_name"]), 64)
        self.assertEqual([p["id"] for p in snap["players"]], [ME, "2001"])
        self.assertEqual(snap["players"][1]["side"], "")
        self.assertEqual(len(snap["players"][1]["n"]), 64)

    # ---- fetch lifecycle ---------------------------------------------------

    def test_fetch_loading_then_ok(self) -> None:
        self.service.gate = threading.Event()
        self.assertTrue(self.core.handle_roster(payload()))
        snap = self.core.snapshot()
        self.assertEqual(snap["status"], "loading")
        self.assertEqual(snap["data"], [])
        self.assertTrue(snap["has_roster"])
        self.assertEqual(self.events, ["loading"])
        self.assertTrue(self.service.started.wait(2.0))
        self.assertEqual(self.service.calls[0][0], ME)
        self.assertEqual(self.service.calls[0][2], True)  # fresh=True
        # Players sent to the service only need id and name.
        self.assertEqual(set(self.service.calls[0][1][0]), {"id", "n"})

        self.service.gate.set()
        self.assertTrue(wait_until(lambda: self.core.status == "ok"))
        snap = self.core.snapshot()
        self.assertEqual([e["id"] for e in snap["data"]], ["2003", "2002", "2001", "2004"])
        self.assertEqual(snap["data"][0]["m"], 5)
        self.assertEqual(snap["data_at"], self.wall.t)
        self.assertEqual(self.events, ["loading", "ok"])

    def test_empty_result_is_none_status(self) -> None:
        self.service.result = []
        self.core.handle_roster(payload())
        self.assertTrue(wait_until(lambda: self.core.status == "none"))
        snap = self.core.snapshot()
        self.assertEqual(snap["data"], [])
        self.assertEqual(snap["status"], "none")

    def test_subset_roster_keeps_history_and_does_not_refetch(self) -> None:
        self.core.handle_roster(payload())
        self.assertTrue(wait_until(lambda: self.core.status == "ok"))
        data_before = self.core.snapshot()["data"]
        self.events.clear()

        # Temporary subset with a changed flag (party pal joined the party) and a renamed player.
        smaller = make_players()[:10]
        smaller[1] = dict(smaller[1], n="Renamed", party=True)
        self.assertTrue(self.core.handle_roster(payload(players=smaller)))
        self.assertEqual(len(self.service.calls), 1, "a subset of the loaded roster must not refetch")
        snap = self.core.snapshot()
        self.assertEqual(snap["status"], "ok")
        self.assertEqual(snap["data"], data_before)
        self.assertEqual(len(snap["players"]), 10)
        self.assertEqual(snap["players"][1]["n"], "Renamed")
        self.assertTrue(snap["players"][1]["party"])
        self.assertEqual(self.events, ["ok"], "live info change notifies the UI")

        # The same full roster (names unchanged) does not refetch either.
        self.core.handle_roster(payload())
        self.assertEqual(len(self.service.calls), 1)
        self.assertEqual(self.core.snapshot()["players"][1]["n"], "Player1")

    def test_new_player_in_roster_triggers_refetch(self) -> None:
        self.core.handle_roster(payload())
        self.assertTrue(wait_until(lambda: self.core.status == "ok"))
        bigger = make_players() + [{"id": "9999", "n": "NewGuy", "side": "TeamEnemy", "party": False, "local": False}]
        self.service.result = [{"id": "9999", "n": "NewGuy", "m": 1, "mw": 1, "e": 0, "ew": 0}]
        self.service.gate = threading.Event()
        self.service.started.clear()
        self.core.handle_roster(payload(players=bigger))
        snap = self.core.snapshot()
        self.assertEqual(snap["status"], "loading")
        self.assertEqual(snap["data"], [])
        self.assertTrue(self.service.started.wait(2.0))
        self.service.gate.set()
        self.assertTrue(wait_until(lambda: self.core.status == "ok"))
        self.assertEqual(len(self.service.calls), 2)
        self.assertEqual([e["id"] for e in self.core.snapshot()["data"]], ["9999"])
        # Subset of the NEW roster is again served without refetch.
        self.core.handle_roster(payload(players=bigger[:10]))
        self.assertEqual(len(self.service.calls), 2)

    def test_changed_me_triggers_refetch(self) -> None:
        self.core.handle_roster(payload())
        self.assertTrue(wait_until(lambda: self.core.status == "ok"))
        other_me = "777777777"
        players = make_players()
        players[0] = {"id": other_me, "n": "Other", "side": "TeamFriendly", "party": False, "local": True}
        self.core.handle_roster(payload(players=players, me=other_me, localName="Other"))
        self.assertEqual(len(self.service.calls), 2)
        self.assertEqual(self.service.calls[1][0], other_me)
        self.assertTrue(wait_until(lambda: self.core.status == "ok"))
        self.assertEqual(self.core.snapshot()["me"], other_me)

    def test_inactive_payload_resets_and_discards_late_results(self) -> None:
        self.service.gate = threading.Event()
        self.core.handle_roster(payload())
        self.assertTrue(self.service.started.wait(2.0))
        self.events.clear()

        self.assertTrue(self.core.handle_roster({"v": 1, "active": False}))
        snap = self.core.snapshot()
        self.assertEqual(snap["status"], "waiting")
        self.assertEqual(snap["data"], [])
        self.assertEqual(snap["players"], [])
        self.assertEqual(snap["me"], "")
        self.assertFalse(snap["has_roster"])
        self.assertTrue(snap["sensor_online"], "inactive state still proves the sensor is alive")
        self.assertEqual(self.events, ["waiting"])

        # The in-flight fetch finishes after the match ended: its result must be dropped.
        self.service.gate.set()
        time.sleep(0.05)
        snap = self.core.snapshot()
        self.assertEqual(snap["status"], "waiting")
        self.assertEqual(snap["data"], [])
        self.assertEqual(self.events, ["waiting"])

        # An inactive payload repeated is a no-op for listeners.
        self.core.handle_roster({"v": 1, "active": False})
        self.assertEqual(self.events, ["waiting"])

    def test_error_then_automatic_retry(self) -> None:
        self.service.error = RuntimeError("boom")
        self.core.handle_roster(payload())
        self.assertTrue(wait_until(lambda: self.core.status == "error"))
        snap = self.core.snapshot()
        self.assertEqual(snap["status"], "error")
        self.assertEqual(snap["data"], [])
        self.assertAlmostEqual(snap["retry_in"], config.RETRY_DELAY, places=3)
        self.assertEqual(snap["data_at"], self.wall.t)

        # Before the delay nothing happens.
        self.clock.advance(config.RETRY_DELAY - 1.0)
        self.core.tick()
        self.assertEqual(len(self.service.calls), 1)
        self.assertAlmostEqual(self.core.snapshot()["retry_in"], 1.0, places=3)
        self.assertEqual(self.core.snapshot()["status"], "error")

        # At the retry time tick() starts a new fetch.
        self.clock.advance(1.5)
        self.service.error = None
        self.core.tick()
        self.assertEqual(len(self.service.calls), 2)
        self.assertTrue(wait_until(lambda: self.core.status == "ok"))
        snap = self.core.snapshot()
        self.assertEqual(snap["retry_in"], 0.0)
        self.assertEqual(len(snap["data"]), 4)

    def test_inactive_while_error_clears_retry(self) -> None:
        self.service.error = RuntimeError("boom")
        self.core.handle_roster(payload())
        self.assertTrue(wait_until(lambda: self.core.status == "error"))
        self.core.handle_roster({"v": 1, "active": False})
        snap = self.core.snapshot()
        self.assertEqual(snap["status"], "waiting")
        self.assertEqual(snap["retry_in"], 0.0)
        self.clock.advance(config.RETRY_DELAY + 5)
        self.core.tick()
        self.assertEqual(len(self.service.calls), 1)

    def test_force_refresh(self) -> None:
        self.core.force_refresh()  # no roster yet: no-op
        self.assertEqual(self.service.calls, [])
        self.core.handle_roster(payload())
        self.assertTrue(wait_until(lambda: self.core.status == "ok"))
        self.service.gate = threading.Event()
        self.core.force_refresh()
        self.assertEqual(self.core.snapshot()["status"], "loading")
        self.assertEqual(len(self.service.calls), 2)
        self.service.gate.set()
        self.service.gate = None
        self.assertTrue(wait_until(lambda: self.core.status == "ok"))
        self.assertEqual(self.core.status, "ok")

    # ---- profiles ----------------------------------------------------------

    def test_request_profile_success_and_error(self) -> None:
        self.core.handle_roster(payload())
        self.assertTrue(wait_until(lambda: self.core.status == "ok"))

        got: list[tuple] = []
        done = threading.Event()

        def callback(data, err):
            got.append((data, err))
            done.set()

        self.core.request_profile("2001", callback)
        self.assertTrue(done.wait(2.0))
        self.assertEqual(got[0][1], None)
        self.assertEqual(got[0][0]["m"], 1)
        self.assertEqual(self.service.profile_calls, [(ME, "2001")])

        self.service.profile_error = RuntimeError("offline")
        done.clear()
        self.core.request_profile("2002", callback)
        self.assertTrue(done.wait(2.0))
        self.assertIsNone(got[1][0])
        self.assertEqual(got[1][1], "offline")

    def test_request_profile_validation(self) -> None:
        calls: list[tuple] = []
        self.core.request_profile("2001", lambda d, e: calls.append((d, e)))
        self.assertEqual(calls, [(None, "no-me")])

        self.core.handle_roster(payload())
        self.assertTrue(wait_until(lambda: self.core.status == "ok"))
        self.core.request_profile("not-a-number", lambda d, e: calls.append((d, e)))
        self.assertEqual(calls[-1], (None, "bad-id"))
        self.assertEqual(self.service.profile_calls, [])


if __name__ == "__main__":
    unittest.main()
