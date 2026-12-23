"""Tests for HistoryService (roster history, session cache, local roster memory, profile)."""
from __future__ import annotations

import unittest

from tests.test_api import FakeHttp, ME, meta_row

from app import config
from app.api import DeadlockAPI, meta_time
from app.cache import JsonCache
from app.history import HistoryService, best_shared, is_subset, same_set, unique_ids


def make_players() -> list[dict]:
    """12 players: me + 5 allies + 6 enemies."""
    names = ["Me", "Ally1", "Ally2", "Ally3", "Ally4", "Ally5", "Enemy1", "Enemy2", "Enemy3", "Enemy4", "Enemy5", "Enemy6"]
    out = []
    for i, name in enumerate(names):
        if i == 0:
            out.append({"id": ME, "n": name})
        else:
            out.append({"id": str(2000 + i), "n": name})
    return out


def ids_of(players: list[dict]) -> list[str]:
    return [str(p["id"]) for p in players]


# Player ids (index -> id)
P1, P2, P3, P4, P5, P6, P7, P8, P9, P10, P11 = (str(2000 + i) for i in range(1, 12))
P3 = "2003"  # Ally3: 3 together + 1 against, best (newest) match 600 was as opponent
P4 = "2004"  # Ally4: 1 together, best 100
P7 = "2007"  # Enemy1: 3 against, best 700


def fixture_http() -> FakeHttp:
    http = FakeHttp()
    http.stats[("mate", "normal")] = [
        {"mate_id": int(P3), "matches_played": 2, "wins": 2, "matches": [500, 400]},
        {"mate_id": int(P4), "matches_played": 1, "wins": 0, "matches": [100]},
    ]
    http.stats[("mate", "street_brawl")] = [
        {"mate_id": int(P3), "matches_played": 1, "wins": 0, "matches": [300]},
    ]
    http.stats[("enemy", "normal")] = [
        {"enemy_id": int(P3), "matches_played": 1, "wins": 1, "matches": [600]},
        {"enemy_id": int(P7), "matches_played": 2, "wins": 1, "matches": [700, 450]},
    ]
    http.stats[("enemy", "street_brawl")] = [
        {"enemy_id": int(P7), "matches_played": 1, "wins": 0, "matches": [350]},
    ]

    def players(me_team: str, mate_team: str, mate_id: int, mate_hero: int, k=(3, 2, 5), yk=(4, 1, 6)) -> list[dict]:
        return [
            {"account_id": int(ME), "hero_id": 8, "team": me_team, "kills": yk[0], "deaths": yk[1], "assists": yk[2]},
            {"account_id": mate_id, "hero_id": mate_hero, "team": mate_team, "kills": k[0], "deaths": k[1], "assists": k[2]},
        ]

    http.meta = {
        # P3 vs me: me on Team1, Team0 won -> local loss (win=0)
        "600": meta_row("600", "Team0", players("Team1", "Team0", int(P3), 1), match_mode="Ranked"),
        # P3 with me (older, not used for "last" but used by profile)
        "500": meta_row("500", "Team1", players("Team1", "Team1", int(P3), 8), game_mode="StreetBrawl", match_mode="Unranked"),
        # P4 with me: me on Team0, Team0 won -> local win (win=1)
        "100": meta_row("100", "Team0", players("Team0", "Team0", int(P4), 1, k=(7, 0, 2), yk=(2, 2, 9)), match_mode="Ranked"),
        # P7 vs me: me on Team0, Team1 won -> local loss (win=0)
        "700": meta_row("700", "Team1", players("Team0", "Team1", int(P7), 8, k=(11, 1, 3), yk=(0, 5, 4))),
        "450": meta_row("450", "Team0", players("Team0", "Team1", int(P7), 1), match_mode="Ranked"),
    }
    return http


class HelperTests(unittest.TestCase):
    def test_unique_ids(self) -> None:
        self.assertEqual(unique_ids([{"id": "1"}, {"id": "1"}, {"id": ""}, None, {"id": 2}]), ["1", "2"])
        self.assertEqual(unique_ids(None), [])

    def test_same_set_and_subset(self) -> None:
        self.assertTrue(same_set(["1", "2"], ["2", "1"]))
        self.assertFalse(same_set(["1"], ["1", "2"]))
        self.assertFalse(same_set([], []))
        self.assertTrue(is_subset(["1"], ["1", "2"]))
        self.assertTrue(is_subset([], ["1"]))
        self.assertFalse(is_subset(["3"], ["1", "2"]))
        self.assertFalse(is_subset(None, ["1"]))

    def test_best_shared_prefers_highest_match_id_across_sides(self) -> None:
        stats = {
            "mates": {"7": {"matches": ["10", "300"]}},
            "enemies": {"7": {"matches": ["250"]}},
        }
        self.assertEqual(best_shared(stats, "7"), {"mid": "300", "side": "with"})
        stats["enemies"]["7"]["matches"].append("900")
        self.assertEqual(best_shared(stats, "7"), {"mid": "900", "side": "vs"})
        self.assertIsNone(best_shared(stats, "8"))
        self.assertIsNone(best_shared({"mates": {"8": {"matches": []}}, "enemies": {}}, "8"))


class HistoryServiceTests(unittest.TestCase):
    def build(self):
        clock = {"t": 1_800_000_000.0}
        http = fixture_http()
        cache = JsonCache(None, now=lambda: clock["t"])
        api = DeadlockAPI(cache, http_get=http, now=lambda: clock["t"])
        service = HistoryService(api, cache, now=lambda: clock["t"])
        return service, http, cache, clock

    def roster(self, service, players=None):
        return service.roster(ME, players if players is not None else make_players(), fresh=True)

    def test_roster_finds_familiar_players_and_last_shared_match(self) -> None:
        service, http, cache, clock = self.build()
        players = make_players()
        # Fill the session roster with a previous match so "recent" flags appear.
        result = self.roster(service, players)
        by_id = {e["id"]: e for e in result}
        self.assertEqual(set(by_id), {P3, P4, P7})

        self.assertEqual(by_id[P3]["n"], "Ally3")
        self.assertEqual((by_id[P3]["m"], by_id[P3]["mw"], by_id[P3]["e"], by_id[P3]["ew"]), (3, 2, 1, 1))
        last = by_id[P3]["last"]
        self.assertEqual(last["mid"], "600")
        self.assertEqual(last["side"], "vs")
        self.assertEqual(last["win"], 0)
        self.assertEqual(last["hero"], "Infernus")
        self.assertEqual((last["k"], last["d"], last["a"]), (3, 2, 5))
        self.assertEqual(last["mode"], "Ranked")
        self.assertEqual(last["time"], meta_time(http.meta["600"]))

        self.assertEqual(by_id[P4]["last"]["mid"], "100")
        self.assertEqual(by_id[P4]["last"]["side"], "with")
        self.assertEqual(by_id[P4]["last"]["win"], 1)
        self.assertEqual((by_id[P4]["last"]["k"], by_id[P4]["last"]["d"], by_id[P4]["last"]["a"]), (7, 0, 2))
        self.assertEqual(by_id[P4]["last"]["mode"], "Ranked")
        # Roster entries keep the friend's KDA only; the local KDA is part of profile rows.
        self.assertNotIn("yk", by_id[P4]["last"])

        self.assertEqual((by_id[P7]["m"], by_id[P7]["e"], by_id[P7]["ew"]), (0, 3, 1))
        self.assertEqual(by_id[P7]["last"]["mid"], "700")
        self.assertEqual(by_id[P7]["last"]["side"], "vs")
        self.assertEqual(by_id[P7]["last"]["win"], 0)
        self.assertEqual(by_id[P7]["last"]["hero"], "Seven")
        self.assertEqual(by_id[P7]["last"]["mode"], "Normal")  # Unranked + Normal -> "Normal"

        # Sorted by total meetings.
        self.assertEqual([e["id"] for e in result], [P3, P7, P4])

        # Session cache and roster memory were persisted.
        self.assertIsNotNone(cache.read(config.SESSION_KEY, config.SESSION_TTL))
        rosters = cache.read(config.ROSTER_PREFIX + ME, config.ROSTER_TTL)
        self.assertEqual(len(rosters), 1)
        self.assertEqual(rosters[0]["ids"], ids_of(players))

    def test_session_cache_serves_same_or_subset_roster_without_network(self) -> None:
        service, http, _, _ = self.build()
        players = make_players()
        first = service.roster(ME, players)
        http.calls.clear()
        second = service.roster(ME, players)  # fresh=True would refetch stats without the session cache
        self.assertEqual(http.calls, [], "session cache must answer the repeated roster")
        self.assertEqual([e["id"] for e in second], [e["id"] for e in first])
        self.assertEqual(second, first)

        # Subset (scoreboard briefly shows fewer panels) is also served from the session cache.
        subset = [p for p in players if p["id"] != P11]
        third = service.roster(ME, subset)
        self.assertEqual(http.calls, [])
        self.assertEqual(third, first)

        # A new player in the roster invalidates the session cache.
        other = {"id": "9999", "n": "Newbie"}
        service.roster(ME, players + [other])
        self.assertGreater(len(http.calls), 0)

    def test_unknown_player_only_roster_is_cached_as_empty(self) -> None:
        service, http, _, _ = self.build()
        players = make_players()
        result = self.roster(service, players)
        self.assertEqual(len(result), 3)

        # A completely different lobby (nobody from the previous roster, no API history) -> empty result.
        http.calls.clear()
        others = [{"id": ME, "n": "Me"}] + [{"id": str(6000 + i), "n": f"Newbie{i}"} for i in range(11)]
        out = service.roster(ME, others)
        self.assertEqual(out, [])
        self.assertGreater(len(http.calls), 0)

        # Re-requesting the same unknown lobby is answered from the (empty) session cache.
        http.calls.clear()
        self.assertEqual(service.roster(ME, others), [])
        self.assertEqual(http.calls, [])

    def test_second_match_marks_recent_meetings_from_roster_memory(self) -> None:
        service, http, cache, clock = self.build()
        players = make_players()
        first = self.roster(service, players)
        self.assertFalse(any(e.get("recent") for e in first))

        # Next match, 3 minutes later, with 3 overlapping players (P3, P4, P7) and 9 new ones.
        clock["t"] += 180
        second_players = [
            {"id": ME, "n": "Me"},
            {"id": P3, "n": "Ally3"},
            {"id": P4, "n": "Ally4"},
            {"id": P7, "n": "Enemy1"},
        ] + [{"id": str(5000 + i), "n": f"Stranger{i}"} for i in range(8)]
        second = self.roster(service, second_players)
        by_id = {e["id"]: e for e in second}
        self.assertEqual(set(by_id), {P3, P4, P7})
        for pid in (P3, P4, P7):
            self.assertTrue(by_id[pid]["recent"])
            self.assertEqual(by_id[pid]["recentCount"], 1)
        # The "recent" flag is appended by countText, not baked into counts.
        self.assertEqual(by_id[P4]["m"], 1)

        rosters = cache.read(config.ROSTER_PREFIX + ME, config.ROSTER_TTL)
        self.assertEqual(len(rosters), 2)

    def test_local_memory_recent_entry_without_api_history(self) -> None:
        """A player remembered from an earlier roster but absent from fresh stats still shows up."""
        service, http, cache, clock = self.build()
        players = make_players()
        self.roster(service, players)
        # Next match: API no longer knows P4 as a familiar player (e.g. stats lag), but memory does.
        clock["t"] += 120
        http.stats[("mate", "normal")] = [row for row in http.stats[("mate", "normal")] if row["mate_id"] != int(P4)]
        http.stats[("enemy", "normal")] = [row for row in http.stats[("enemy", "normal")] if row["enemy_id"] != int(P7)]
        second_players = [
            {"id": ME, "n": "Me"},
            {"id": P3, "n": "Ally3"},
            {"id": P4, "n": "Ally4"},
        ] + [{"id": str(5000 + i), "n": f"Stranger{i}"} for i in range(9)]
        second = {e["id"]: e for e in self.roster(service, second_players)}
        self.assertIn(P4, second)
        self.assertEqual((second[P4]["m"], second[P4]["mw"], second[P4]["e"], second[P4]["ew"]), (1, -1, 0, 0))
        self.assertTrue(second[P4]["recent"])
        self.assertEqual(second[P4]["recentCount"], 1)
        self.assertEqual(second[P4]["n"], "Ally4")
        self.assertNotIn("last", second[P4])
        self.assertIn(P3, second)
        self.assertNotIn(P7, second)  # not in the current roster and no longer in the API stats

    def test_same_match_reentry_does_not_duplicate_roster_memory(self) -> None:
        service, http, cache, clock = self.build()
        players = make_players()
        self.roster(service, players)
        clock["t"] += 30
        service.cache.write(config.SESSION_KEY, {}, save=False)  # force a recompute
        http.stats[("mate", "normal")][0]["matches"] = [500, 400]
        self.roster(service, players)
        rosters = cache.read(config.ROSTER_PREFIX + ME, config.ROSTER_TTL)
        self.assertEqual(len(rosters), 1)
        # Re-entry within the same match is not counted as "recent".
        result = {e["id"]: e for e in self.roster(service, players)}
        self.assertFalse(any(e.get("recent") for e in result.values()))

    def test_superset_right_after_last_roster_counts_as_same_match_but_not_later(self) -> None:
        service, http, cache, clock = self.build()
        players = make_players()
        self.roster(service, players)
        # Immediately (within 3 minutes): roster grew by one player (scoreboard finished loading) -> same match.
        clock["t"] += 20
        bigger = players + [{"id": "9999", "n": "Late"}]
        out = self.roster(service, bigger)
        self.assertFalse(any(e.get("recent") for e in out))
        self.assertEqual(len(cache.read(config.ROSTER_PREFIX + ME, config.ROSTER_TTL)), 1)

        # More than 3 minutes later a superset is treated as a new match.
        clock["t"] += 200
        bigger2 = bigger + [{"id": "9998", "n": "Later"}]
        out = self.roster(service, bigger2)
        self.assertTrue(any(e.get("recent") for e in out))
        self.assertEqual(len(cache.read(config.ROSTER_PREFIX + ME, config.ROSTER_TTL)), 2)

    def test_roster_memory_is_limited_to_15_entries(self) -> None:
        service, http, cache, clock = self.build()
        base = make_players()
        for i in range(18):
            clock["t"] += 600
            roster = [{"id": ME, "n": "Me"}, {"id": P3, "n": "Ally3"}] + [
                {"id": str(70000 + i * 10 + j), "n": f"X{j}"} for j in range(10)
            ]
            service.cache._data.pop(config.SESSION_KEY, None)
            service.roster(ME, roster)
        rosters = cache.read(config.ROSTER_PREFIX + ME, config.ROSTER_TTL)
        self.assertEqual(len(rosters), config.ROSTER_MAX)
        # The oldest entries were dropped.
        self.assertEqual(rosters[-1]["ids"], [ME, P3] + [str(70000 + 17 * 10 + j) for j in range(10)])
        self.assertNotIn(str(70000 + 2 * 10), [rid for roster in rosters for rid in roster["ids"]])

    def test_small_lobby_is_not_remembered(self) -> None:
        service, http, cache, _ = self.build()
        small = [{"id": ME, "n": "Me"}, {"id": P3, "n": "Ally3"}, {"id": P4, "n": "Ally4"}]
        self.roster(service, small)
        self.assertIsNone(cache.read(config.ROSTER_PREFIX + ME, config.ROSTER_TTL))

    def test_statistics_error_propagates(self) -> None:
        service, http, _, _ = self.build()
        http.fail_all = True
        with self.assertRaises(Exception):
            self.roster(service, make_players())

    def test_profile_returns_all_available_shared_matches(self) -> None:
        service, http, cache, clock = self.build()
        # Two earlier matches (rosters) contained P3, so "local" (recent meetings) = 2.
        players = make_players()
        now_ms = int(clock["t"] * 1000)
        cache.write(
            config.ROSTER_PREFIX + ME,
            [
                {"at": now_ms - 7200_000, "ids": [ME, P3, "8001"] + [str(8100 + i) for i in range(9)]},
                {"at": now_ms - 3600_000, "ids": [ME, P3, "8002"] + [str(8200 + i) for i in range(9)]},
            ],
        )
        result = self.roster(service, players)
        self.assertIn(P3, [e["id"] for e in result])

        profile = service.profile(ME, P3)
        self.assertEqual((profile["m"], profile["mw"], profile["e"], profile["ew"]), (3, 2, 1, 1))
        self.assertEqual(profile["local"], 2)
        rows = profile["list"]
        # P3's shared matches: 600 (vs), 500, 400, 300 (with). Metadata only exists for 600 and 500.
        self.assertEqual([r["mid"] for r in rows], ["600", "500"])
        self.assertEqual(rows[0]["side"], "vs")
        self.assertEqual(rows[0]["win"], 0)
        self.assertEqual(rows[1]["side"], "with")
        self.assertEqual(rows[1]["win"], 1)  # me on Team1, winning_team Team1
        self.assertEqual(rows[1]["mode"], "Street Brawl")
        self.assertEqual(rows[1]["hero"], "Seven")

    def test_profile_returns_all_shared_matches_and_caps_at_limit(self) -> None:
        service, http, _, _ = self.build()
        http.stats[("mate", "normal")] = [
            {"mate_id": 42, "matches_played": 5, "wins": 5, "matches": [1, 2, 3, 4, 5]},
        ]
        http.meta = {
            str(mid): meta_row(str(mid), "Team1", [
                {"account_id": int(ME), "hero_id": 8, "team": "Team1", "kills": 1, "deaths": 1, "assists": 1},
                {"account_id": 42, "hero_id": 1, "team": "Team1", "kills": 2, "deaths": 2, "assists": 2},
            ])
            for mid in range(1, 6)
        }
        players = [{"id": ME, "n": "Me"}, {"id": "42", "n": "Five"}]
        self.roster(service, players)
        profile = service.profile(ME, "42")
        self.assertEqual([r["mid"] for r in profile["list"]], ["5", "4", "3", "2", "1"])
        self.assertEqual(profile["local"], 0)

        # A long shared history is capped, keeping the newest matches first.
        count = config.PROFILE_MAX_ROWS + 7
        http.stats[("mate", "normal")] = [
            {"mate_id": 42, "matches_played": count, "wins": count, "matches": list(range(1, count + 1))},
        ]
        http.meta = {
            str(mid): meta_row(str(mid), "Team1", [
                {"account_id": int(ME), "hero_id": 8, "team": "Team1", "kills": 1, "deaths": 1, "assists": 1},
                {"account_id": 42, "hero_id": 1, "team": "Team1", "kills": 2, "deaths": 2, "assists": 2},
            ])
            for mid in range(1, count + 1)
        }
        service.api.load_stats(ME, force=True)
        profile = service.profile(ME, "42")
        self.assertEqual(len(profile["list"]), config.PROFILE_MAX_ROWS)
        self.assertEqual(
            [r["mid"] for r in profile["list"]],
            [str(n) for n in range(count, count - config.PROFILE_MAX_ROWS, -1)],
        )

        empty = service.profile(ME, "999")
        self.assertEqual(empty, {"m": 0, "e": 0, "mw": 0, "ew": 0, "local": 0, "list": []})


if __name__ == "__main__":
    unittest.main()
