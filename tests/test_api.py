"""Tests for the Deadlock API client (caching, merging, metadata parsing)."""
from __future__ import annotations

import unittest
from urllib.parse import parse_qs, urlparse

from app import config
from app.api import ApiError, DeadlockAPI, meta_entry, meta_mode, meta_time, to_int
from app.cache import JsonCache

ME = "1513237019"

HEROES = [{"id": 1, "name": "Infernus"}, {"id": 8, "name": "Seven"}]


def meta_row(mid: str, winning_team: str, players: list[dict], **extra) -> dict:
    row = {
        "match_id": int(mid),
        "start_time": "2026-12-20 23:41:47",
        "winning_team": winning_team,
        "duration_s": 1662,
        "match_mode": "Unranked",
        "game_mode": "Normal",
        "players": players,
    }
    row.update(extra)
    return row


class FakeHttp:
    def __init__(self) -> None:
        self.calls: list[str] = []
        self.heroes = HEROES
        self.heroes_fail = False
        self.stats: dict[tuple[str, str], list[dict]] = {}
        self.stats_fail_modes: set[str] = set()
        self.meta: dict[str, dict] = {}
        self.meta_404 = False
        self.fail_all = False

    def __call__(self, url: str, timeout: float = 15.0):
        self.calls.append(url)
        if self.fail_all:
            raise ApiError("offline")
        parsed = urlparse(url)
        path = parsed.path
        query = parse_qs(parsed.query)
        if path == "/v1/assets/heroes":
            if self.heroes_fail:
                raise ApiError("heroes down")
            return self.heroes
        if path.endswith("/mate-stats") or path.endswith("/enemy-stats"):
            kind = "mate" if path.endswith("/mate-stats") else "enemy"
            mode = query.get("game_mode", [""])[0]
            if mode in self.stats_fail_modes:
                raise ApiError("mode down")
            return self.stats.get((kind, mode), [])
        if path == "/v1/matches/metadata":
            if self.meta_404:
                raise ApiError("http 404")
            ids = query.get("match_ids", [""])[0].split(",")
            assert query.get("include_player_kda") == ["true"]
            return [self.meta[i] for i in ids if i in self.meta]
        raise AssertionError("unexpected url " + url)


class HelperTests(unittest.TestCase):
    def test_to_int(self) -> None:
        self.assertEqual(to_int("5"), 5)
        self.assertEqual(to_int(5.9), 5)
        self.assertEqual(to_int(None), -1)
        self.assertEqual(to_int(None, 0), 0)
        self.assertEqual(to_int(True, 0), 0)
        self.assertEqual(to_int("x", 7), 7)
        self.assertEqual(to_int(float("nan"), 3), 3)

    def test_meta_mode(self) -> None:
        self.assertEqual(meta_mode({"game_mode": "StreetBrawl", "match_mode": "Unranked"}), "Street Brawl")
        self.assertEqual(meta_mode({"game_mode": "street_brawl"}), "Street Brawl")
        self.assertEqual(meta_mode({"game_mode": "Normal", "match_mode": "Ranked"}), "Ranked")
        self.assertEqual(meta_mode({"game_mode": "Normal", "match_mode": "Unranked"}), "Normal")
        self.assertEqual(meta_mode({"game_mode": "Normal"}), "Normal")
        self.assertEqual(meta_mode({"game_mode": "ExploreNYC"}), "Explore NYC")
        # Precedence of the original helper: match_mode wins over a non-normal game_mode.
        self.assertEqual(meta_mode({"game_mode": "ExploreNYC", "match_mode": "Unranked"}), "Normal")
        self.assertEqual(meta_mode({}), "")
        self.assertEqual(meta_mode(None), "")

    def test_meta_time_parses_api_string_as_utc(self) -> None:
        # The API returns "YYYY-MM-DD HH:MM:SS" in UTC (same format as the JS Date parser treats it).
        from datetime import datetime, timezone

        expected = int(datetime(2026, 12, 20, 23, 41, 47, tzinfo=timezone.utc).timestamp())
        self.assertEqual(meta_time({"start_time": "2026-12-20 23:41:47"}), expected)
        self.assertEqual(meta_time({"start_time": 1766274107}), 1766274107)
        self.assertEqual(meta_time({"start_time": "2026-12-20T23:41:47Z"}), expected)
        self.assertEqual(meta_time({"start_time": "bad"}), 0)
        self.assertEqual(meta_time({}), 0)

    def test_meta_entry_from_probe_like_payload(self) -> None:
        meta = meta_row(
            "157953491",
            "Team0",
            [
                {"account_id": 1513237019, "hero_id": 8, "team": "Team1", "kills": 2, "deaths": 6, "assists": 2},
                {"account_id": 61692643, "hero_id": 1, "team": "Team0", "kills": 9, "deaths": 3, "assists": 4},
            ],
        )
        entry = meta_entry(meta, ME, "61692643", {"1": "Infernus", "8": "Seven"})
        self.assertIsNotNone(entry)
        assert entry is not None
        self.assertEqual(entry["mid"], "157953491")
        self.assertEqual(entry["hero"], "Infernus")
        self.assertEqual(entry["mode"], "Normal")
        self.assertEqual(entry["side"], "vs")
        self.assertEqual(entry["win"], 0)  # local player is on Team1; Team0 won
        self.assertEqual((entry["k"], entry["d"], entry["a"]), (9, 3, 4))
        self.assertEqual((entry["yk"], entry["yd"], entry["ya"]), (2, 6, 2))
        self.assertEqual(entry["time"], meta_time(meta))

    def test_meta_entry_together_win(self) -> None:
        meta = meta_row(
            "10",
            "Team1",
            [
                {"account_id": 1, "hero_id": 8, "team": "Team1", "kills": 1, "deaths": 2, "assists": 3},
                {"account_id": 2, "hero_id": 1, "team": "Team1", "kills": 4, "deaths": 5, "assists": 6},
            ],
            match_mode="Ranked",
        )
        entry = meta_entry(meta, "1", "2", {"1": "Infernus"})
        assert entry is not None
        self.assertEqual(entry["side"], "with")
        self.assertEqual(entry["win"], 1)
        self.assertEqual(entry["mode"], "Ranked")

    def test_meta_entry_missing_parts(self) -> None:
        self.assertIsNone(meta_entry(None, "1", "2", {}))
        meta = meta_row("10", "Team1", [{"account_id": 1, "hero_id": 1, "team": "Team1"}])
        self.assertIsNone(meta_entry(meta, "1", "2", {}))  # friend is not in the match
        entry = meta_entry(meta, "999", "1", {})
        assert entry is not None
        self.assertEqual(entry["side"], "vs")  # local player missing -> treated as opponent
        self.assertEqual(entry["win"], -1)
        self.assertEqual(entry["yk"], -1)
        self.assertEqual(entry["hero"], "")


class DeadlockApiTests(unittest.TestCase):
    def make_api(self, http: FakeHttp | None = None, now: float = 1000.0):
        http = http or FakeHttp()
        clock = {"t": now}
        cache = JsonCache(None, now=lambda: clock["t"])
        api = DeadlockAPI(cache, http_get=http, now=lambda: clock["t"])
        return api, http, cache, clock

    def test_stats_merges_modes_and_caches(self) -> None:
        api, http, cache, clock = self.make_api()
        http.stats[("mate", "normal")] = [{"mate_id": 7, "matches_played": 2, "wins": 1, "matches": [10, 20]}]
        http.stats[("mate", "street_brawl")] = [{"mate_id": 7, "matches_played": 1, "wins": 1, "matches": [30]}]
        http.stats[("enemy", "normal")] = [{"enemy_id": 7, "matches_played": 1, "wins": 0, "matches": [5]}]
        http.stats[("enemy", "street_brawl")] = [{"enemy_id": 9, "matches_played": 2, "wins": 2, "matches": [40, 50]}]

        data = api.load_stats(ME)
        self.assertEqual(data["mates"]["7"], {"m": 3, "w": 2, "matches": ["10", "20", "30"]})
        self.assertEqual(data["enemies"]["7"], {"e": 1, "w": 0, "matches": ["5"]})
        self.assertEqual(data["enemies"]["9"], {"e": 2, "w": 2, "matches": ["40", "50"]})
        expected_urls = {
            f"{config.API_BASE}{ME}/mate-stats?game_mode=normal",
            f"{config.API_BASE}{ME}/mate-stats?game_mode=street_brawl",
            f"{config.API_BASE}{ME}/enemy-stats?game_mode=normal",
            f"{config.API_BASE}{ME}/enemy-stats?game_mode=street_brawl",
        }
        self.assertEqual(set(http.calls), expected_urls)
        self.assertIsNotNone(cache.read(config.STATS_PREFIX + ME, config.STATS_TTL))

        # Second call within TTL is served from cache.
        http.calls.clear()
        self.assertEqual(api.load_stats(ME), data)
        self.assertEqual(http.calls, [])

        # Expired -> refetched.
        clock["t"] += config.STATS_TTL / 1000 + 1
        api.load_stats(ME)
        self.assertEqual(len(http.calls), 4)

        # force=True refetches even when fresh.
        http.calls.clear()
        api.load_stats(ME, force=True)
        self.assertEqual(len(http.calls), 4)

    def test_stats_falls_back_to_stale_cache_on_error(self) -> None:
        api, http, _, clock = self.make_api()
        http.stats[("mate", "normal")] = [{"mate_id": 7, "matches_played": 1, "wins": 1, "matches": [10]}]
        first = api.load_stats(ME)
        clock["t"] += 30 * 24 * 3600  # far beyond the 2 minute TTL
        http.fail_all = True
        self.assertEqual(api.load_stats(ME), first)

    def test_stats_raises_without_cache(self) -> None:
        api, http, _, _ = self.make_api()
        http.stats_fail_modes = {"street_brawl"}
        with self.assertRaises(ApiError):
            api.load_stats(ME)

    def test_heroes_are_cached_and_optional(self) -> None:
        api, http, _, _ = self.make_api()
        self.assertEqual(api.load_heroes(), {"1": "Infernus", "8": "Seven"})
        self.assertEqual(len(http.calls), 1)
        api.load_heroes()
        self.assertEqual(len(http.calls), 1, "heroes must come from cache")

    def test_heroes_failure_returns_empty(self) -> None:
        api, http, _, _ = self.make_api()
        http.heroes_fail = True
        self.assertEqual(api.load_heroes(), {})
        # Nothing cached, so a later call retries.
        http.heroes_fail = False
        self.assertEqual(api.load_heroes(), {"1": "Infernus", "8": "Seven"})

    def test_metadata_fetches_missing_and_caches(self) -> None:
        api, http, _, clock = self.make_api()
        http.meta = {"100": meta_row("100", "Team0", []), "200": meta_row("200", "Team1", [])}
        out = api.load_metadata(["100", "200"])
        self.assertEqual(set(out), {"100", "200"})
        self.assertEqual(len(http.calls), 1)
        self.assertIn("match_ids=100,200", http.calls[0])
        # Cached now.
        http.calls.clear()
        self.assertEqual(set(api.load_metadata(["100", "200"])), {"100", "200"})
        self.assertEqual(http.calls, [])
        # Only the missing id is requested, with numeric ids too.
        api.load_metadata(["100", 300])
        self.assertEqual(len(http.calls), 1)
        self.assertIn("match_ids=300", http.calls[0])
        clock["t"] += config.META_TTL / 1000 + 1
        http.calls.clear()
        api.load_metadata(["100"])
        self.assertEqual(len(http.calls), 1)

    def test_metadata_404_is_not_fatal(self) -> None:
        api, http, _, _ = self.make_api()
        http.meta_404 = True
        self.assertEqual(api.load_metadata(["123"]), {})


if __name__ == "__main__":
    unittest.main()
