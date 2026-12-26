"""Tests for the team stats tab backend: pure summaries, service caching, API calls."""
from __future__ import annotations

import unittest
from urllib.parse import parse_qs, urlparse

from app import config
from app.api import ApiError, DeadlockAPI
from app.cache import JsonCache
from app.teamstats import (
    TeamStatsService,
    current_season,
    format_rank,
    heroes_from_history,
    ratio_pct,
    summarize_hero_stats,
    summarize_history,
    summarize_recent,
)

PID = "123"
SEASON_START = 1793908800


def history_row(
    start: int,
    outcome: int = 1,
    hero: int = 1,
    match_mode: int = 4,
    game_mode: int = 1,
    k: int = 5,
    d: int = 2,
    a: int = 7,
) -> dict:
    return {
        "match_id": start,
        "start_time": start,
        "player_match_outcome": outcome,
        "hero_id": hero,
        "match_mode": match_mode,
        "game_mode": game_mode,
        "player_kills": k,
        "player_deaths": d,
        "player_assists": a,
    }


def meta_row(
    match_id: int,
    players: list[dict],
    match_mode: str = "Ranked",
    game_mode: str = "Normal",
) -> dict:
    return {
        "match_id": match_id,
        "start_time": "2026-12-22 13:25:35",
        "match_mode": match_mode,
        "game_mode": game_mode,
        "players": players,
    }


def meta_player(account_id: str = PID, hero_id: int = 1, **extra) -> dict:
    row = {
        "account_id": int(account_id),
        "hero_id": hero_id,
        "final_stats": {
            "custom_user_stats": {"Parry Success": 10, "Parry Miss": 5},
            "hero_bullets_hit": 100,
            "hero_bullets_hit_crit": 25,
            "shots_hit": 200,
            "shots_missed": 100,
        },
        "items": [
            {"item_id": 555, "sold_time_s": 0, "flags": 0},
            {"item_id": 555, "sold_time_s": 0, "flags": 0},
            {"item_id": 777, "sold_time_s": 0, "flags": 0},
            {"item_id": 555, "sold_time_s": 100, "flags": 1},
            {"item_id": 999, "sold_time_s": 0, "flags": 0},  # ability, not in items asset
        ],
    }
    row.update(extra)
    return row


ITEMS_ASSET = {
    "555": {"name": "Headhunter", "slot": "weapon", "cost": 3000},
    "777": {"name": "Battle Vest", "slot": "vitality", "cost": 1250},
}
HEROES = {"1": "Infernus", "8": "Seven", "10": "Paradox"}


class PureSummaryTests(unittest.TestCase):
    def test_ratio_pct(self) -> None:
        self.assertEqual(ratio_pct(1, 3), 33.3)
        self.assertEqual(ratio_pct(0, 0), None)
        self.assertEqual(ratio_pct(None, None), None)
        self.assertEqual(ratio_pct(2, 2), 100.0)

    def test_current_season_picks_active_interval(self) -> None:
        seasons = [
            {"name": "Beta Season 1", "intervals": [{"start_timestamp": 100, "end_timestamp": 200}]},
            {"name": "Beta Season 2", "intervals": [{"start_timestamp": 200, "end_timestamp": 400}]},
        ]
        self.assertEqual(current_season(seasons, 250), ("Beta Season 2", 200))
        # Before the first season -> latest known start.
        self.assertEqual(current_season(seasons, 50), ("Beta Season 2", 200))
        # After the last season -> the last started season.
        self.assertEqual(current_season(seasons, 999), ("Beta Season 2", 200))
        self.assertEqual(current_season([], 999), ("", 0))
        self.assertEqual(current_season(None, 999), ("", 0))

    def test_summarize_history_season_last10_and_total(self) -> None:
        rows = [
            # Season 2 normal matches: 7 wins, 3 losses (newest first after sorting).
            history_row(SEASON_START + 100, 1, hero=1),
            history_row(SEASON_START + 90, 2, hero=1),
            history_row(SEASON_START + 80, 1, hero=8),
            history_row(SEASON_START + 70, 1, hero=8),
            history_row(SEASON_START + 60, 2, hero=1),
            history_row(SEASON_START + 50, 1, hero=1),
            history_row(SEASON_START + 40, 1, hero=8),
            history_row(SEASON_START + 30, 1, hero=1),
            history_row(SEASON_START + 20, 2, hero=1),
            history_row(SEASON_START + 10, 1, hero=8),
            # Older season match: counts in total, not in season/last10.
            history_row(SEASON_START - 10, 1, hero=1),
            # Street Brawl in season: counts in total only.
            history_row(SEASON_START + 5, 1, hero=1, match_mode=1, game_mode=4),
            # Penalized/not scored outcomes are ignored in W/L but count as games.
            history_row(SEASON_START + 4, 3, hero=1),
            history_row(SEASON_START + 3, 5, hero=1),
        ]
        out = summarize_history(rows, SEASON_START)
        self.assertEqual(out["total_games"], 14)
        self.assertEqual(out["season"]["games"], 12)
        self.assertEqual(out["season"]["wins"], 7)
        self.assertEqual(out["season"]["losses"], 3)
        self.assertEqual(out["season"]["winrate"], 70.0)
        self.assertEqual(out["last10"]["games"], 10)
        self.assertEqual(out["last10"]["wins"], 7)
        self.assertEqual(out["last10"]["losses"], 3)
        self.assertEqual(out["last10"]["winrate"], 70.0)
        self.assertEqual(out["last10"]["results"], [1, 0, 1, 1, 0, 1, 1, 1, 0, 1])

    def test_summarize_history_empty(self) -> None:
        out = summarize_history([], SEASON_START)
        self.assertEqual(out["total_games"], 0)
        self.assertEqual(out["season"]["games"], 0)
        self.assertIsNone(out["season"]["winrate"])
        self.assertEqual(out["last10"]["games"], 0)
        self.assertIsNone(out["last10"]["winrate"])

    def test_summarize_hero_stats(self) -> None:
        rows = [
            {"account_id": 123, "hero_id": 1, "matches_played": 10, "wins": 6, "kills": 50, "deaths": 20, "assists": 70, "accuracy": 0.5, "crit_shot_rate": 0.2},
            {"account_id": 123, "hero_id": 8, "matches_played": 4, "wins": 1, "kills": 10, "deaths": 12, "assists": 8, "accuracy": 0.4, "crit_shot_rate": 0.1},
            {"account_id": 123, "hero_id": 10, "matches_played": 0, "wins": 0},
        ]
        out = summarize_hero_stats(rows, HEROES)
        self.assertEqual([h["name"] for h in out], ["Infernus", "Seven"])
        first = out[0]
        self.assertEqual(first["games"], 10)
        self.assertEqual(first["winrate"], 60.0)
        self.assertEqual((first["kills"], first["deaths"], first["assists"]), (5.0, 2.0, 7.0))
        self.assertEqual(first["accuracy"], 50.0)
        self.assertEqual(first["crit"], 20.0)

    def test_heroes_from_history_fallback(self) -> None:
        rows = [
            history_row(SEASON_START + 10, 1, hero=1, k=10, d=2, a=5),
            history_row(SEASON_START + 20, 2, hero=1, k=4, d=6, a=3),
            history_row(SEASON_START + 30, 1, hero=8, k=8, d=1, a=9),
            history_row(SEASON_START - 5, 1, hero=10, k=1, d=1, a=1),  # previous season
        ]
        out = heroes_from_history(rows, SEASON_START, HEROES)
        self.assertEqual([h["name"] for h in out], ["Infernus", "Seven"])
        self.assertEqual(out[0]["games"], 2)
        self.assertEqual(out[0]["winrate"], 50.0)
        self.assertEqual(out[0]["kills"], 7.0)
        self.assertEqual(out[1]["winrate"], 100.0)

    def test_format_rank(self) -> None:
        ranks = {"11": "Eternus", "4": "Sentinel"}
        self.assertEqual(format_rank({"badge": 116, "rank": 11, "subrank": 6}, ranks)["label"], "Eternus 6")
        self.assertEqual(format_rank({"badge": 45}, ranks)["label"], "Sentinel 5")
        self.assertEqual(format_rank({"badge": 0}, ranks)["label"], "Без ранга")
        self.assertEqual(format_rank(None, ranks)["label"], "Без ранга")
        self.assertEqual(format_rank({"badge": 999}, {})["label"], "Ранг 999")

    def test_summarize_recent_parry_headshot_items(self) -> None:
        metadata = [
            meta_row(1, [meta_player()]),
            meta_row(
                2,
                [
                    meta_player(
                        final_stats={
                            "custom_user_stats": {"Parry Success": 5, "Parry Miss": 5},
                            "hero_bullets_hit": 50,
                            "hero_bullets_hit_crit": 5,
                            "shots_hit": 100,
                            "shots_missed": 100,
                        },
                        items=[{"item_id": 777, "sold_time_s": 0, "flags": 0}],
                    )
                ],
            ),
            # Street Brawl metadata is ignored.
            meta_row(3, [meta_player()], match_mode="Unranked", game_mode="StreetBrawl"),
            # Another player's match is ignored.
            meta_row(4, [meta_player(account_id="999")]),
        ]
        out = summarize_recent(metadata, PID, ITEMS_ASSET, HEROES)
        self.assertEqual(out["matches"], 2)
        self.assertEqual(out["parry"], {"success": 15, "miss": 10, "pct": 60.0})
        self.assertEqual(out["headshot"], {"hits": 150, "crits": 30, "pct": 20.0})
        self.assertEqual(out["accuracy"], {"hit": 300, "missed": 200, "pct": 60.0})
        self.assertEqual(len(out["items"]), 1)
        hero = out["items"][0]
        self.assertEqual(hero["hero_id"], "1")
        self.assertEqual(hero["hero_name"], "Infernus")
        self.assertEqual(hero["games"], 2)
        by_name = {item["name"]: item["count"] for item in hero["items"]}
        self.assertEqual(by_name, {"Headhunter": 2, "Battle Vest": 2})

    def test_summarize_recent_falls_back_to_custom_stats(self) -> None:
        player = {
            "account_id": int(PID),
            "hero_id": 8,
            "final_stats": {
                "custom_user_stats": {
                    "Parry Success": 3,
                    "Parry Miss": 1,
                    "Enemy Hero Accuracy##Hits": 40,
                    "Enemy Hero Accuracy##Headshots": 10,
                    "Enemy Hero Accuracy##Shots": 100,
                }
            },
            "items": [],
        }
        out = summarize_recent([meta_row(1, [player])], PID, ITEMS_ASSET, HEROES)
        self.assertEqual(out["parry"]["pct"], 75.0)
        self.assertEqual(out["headshot"], {"hits": 40, "crits": 10, "pct": 25.0})
        self.assertEqual(out["accuracy"], {"hit": 40, "missed": 60, "pct": 40.0})
        self.assertEqual(out["items"], [])

    def test_summarize_recent_empty(self) -> None:
        out = summarize_recent([], PID, ITEMS_ASSET, HEROES)
        self.assertEqual(out["matches"], 0)
        self.assertIsNone(out["parry"]["pct"])
        self.assertIsNone(out["headshot"]["pct"])
        self.assertIsNone(out["accuracy"]["pct"])
        self.assertEqual(out["items"], [])


class FakeTeamApi:
    def __init__(self) -> None:
        self.calls: list[str] = []
        self.fail: set[str] = set()
        self.history = [
            history_row(SEASON_START + 100, 1, hero=1),
            history_row(SEASON_START + 90, 2, hero=1),
            history_row(SEASON_START + 80, 1, hero=8),
        ]
        self.hero_stats = [
            {"account_id": int(PID), "hero_id": 1, "matches_played": 2, "wins": 1, "kills": 10, "deaths": 4, "assists": 12, "accuracy": 0.6, "crit_shot_rate": 0.2},
            {"account_id": int(PID), "hero_id": 8, "matches_played": 1, "wins": 1, "kills": 5, "deaths": 1, "assists": 6, "accuracy": 0.5, "crit_shot_rate": 0.1},
        ]
        self.metadata = [meta_row(1, [meta_player()])]
        self.hero_stats_season: list[int] = []

    def _check(self, name: str) -> None:
        self.calls.append(name)
        if name in self.fail:
            raise ApiError("down: " + name)

    def load_heroes(self):
        self._check("heroes")
        return dict(HEROES)

    def load_seasons(self):
        self._check("seasons")
        return [{"name": "Beta Season 2", "intervals": [{"start_timestamp": SEASON_START, "end_timestamp": SEASON_START + 1000}]}]

    def load_match_history(self, account_id):
        self._check("history")
        return list(self.history)

    def load_hero_stats(self, account_ids, season_start=0):
        self._check("hero_stats")
        self.hero_stats_season.append(int(season_start))
        return list(self.hero_stats)

    def load_ranks(self, account_ids):
        self._check("ranks")
        return {PID: {"badge": 116, "rank": 11, "subrank": 6}}

    def load_ranks_asset(self):
        self._check("ranks_asset")
        return {"11": "Eternus"}

    def load_recent_metadata(self, account_id, limit=10):
        self._check("metadata")
        return list(self.metadata)

    def load_items(self):
        self._check("items")
        return dict(ITEMS_ASSET)


class TeamStatsServiceTests(unittest.TestCase):
    def make_service(self, now: float = SEASON_START + 50):
        api = FakeTeamApi()
        clock = {"t": now}
        cache = JsonCache(None, now=lambda: clock["t"])
        service = TeamStatsService(api, cache, now=lambda: clock["t"])
        return service, api, cache, clock

    def test_fetch_builds_summary_and_caches(self) -> None:
        service, api, cache, clock = self.make_service()
        data = service.team_stats(PID)
        self.assertEqual(data["id"], PID)
        self.assertEqual(data["season_name"], "Beta Season 2")
        self.assertEqual(data["season_start"], SEASON_START)
        self.assertEqual(data["total_games"], 3)
        self.assertEqual(data["season"]["games"], 3)
        self.assertEqual(data["season"]["winrate"], 66.7)
        self.assertEqual(data["last10"]["wins"], 2)
        self.assertEqual(data["last10"]["losses"], 1)
        self.assertEqual(data["rank"]["label"], "Eternus 6")
        self.assertEqual([h["name"] for h in data["heroes"]], ["Infernus", "Seven"])
        self.assertEqual(data["recent"]["parry"]["pct"], 66.7)
        self.assertEqual(data["recent"]["headshot"]["pct"], 25.0)
        self.assertEqual(data["recent"]["items"][0]["items"][0]["name"], "Headhunter")
        self.assertEqual(api.hero_stats_season, [SEASON_START])
        self.assertIsNotNone(cache.read(config.TEAM_STATS_PREFIX + PID, config.TEAM_STATS_TTL))

        api.calls.clear()
        self.assertEqual(service.team_stats(PID), data)
        self.assertEqual(api.calls, [], "fresh summary must come from cache")

        clock["t"] += config.TEAM_STATS_TTL / 1000 + 1
        service.team_stats(PID)
        self.assertIn("history", api.calls)

        api.calls.clear()
        service.team_stats(PID, force=True)
        self.assertIn("history", api.calls)

    def test_stale_cache_is_used_on_error(self) -> None:
        service, api, _, clock = self.make_service()
        first = service.team_stats(PID)
        clock["t"] += 30 * 24 * 3600
        api.fail = {"history", "hero_stats", "ranks", "metadata"}
        self.assertEqual(service.team_stats(PID), first)

    def test_error_without_cache_raises(self) -> None:
        service, api, _, _ = self.make_service()
        api.fail = {"history"}
        with self.assertRaises(ApiError):
            service.team_stats(PID)

    def test_hero_stats_failure_falls_back_to_history(self) -> None:
        service, api, _, _ = self.make_service()
        api.fail = {"hero_stats"}
        data = service.team_stats(PID)
        self.assertEqual([h["name"] for h in data["heroes"]], ["Infernus", "Seven"])
        self.assertEqual(data["heroes"][0]["games"], 2)
        self.assertIsNone(data["heroes"][0]["accuracy"])

    def test_metadata_failure_keeps_other_stats(self) -> None:
        service, api, _, _ = self.make_service()
        api.fail = {"metadata"}
        data = service.team_stats(PID)
        self.assertEqual(data["season"]["games"], 3)
        self.assertEqual(data["recent"]["matches"], 0)
        self.assertEqual(data["recent"]["items"], [])


class TeamHttp:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def __call__(self, url: str, timeout: float = 15.0):
        self.calls.append(url)
        parsed = urlparse(url)
        path = parsed.path
        query = parse_qs(parsed.query)
        if path == "/v1/assets/ranks":
            return [{"tier": 11, "name": "Eternus"}, {"tier": 4, "name": "Sentinel"}]
        if path == "/v1/assets/items":
            return [
                {"id": 555, "name": "Headhunter", "type": "upgrade", "shopable": True, "item_slot_type": "weapon", "cost": 3000},
                {"id": 777, "name": "Battle Vest", "type": "upgrade", "shopable": True, "item_slot_type": "vitality", "cost": 1250},
                {"id": 888, "name": "Old Item", "type": "upgrade", "shopable": False, "item_slot_type": "spirit", "cost": 500},
                {"id": 999, "name": "Pulse Grenade", "type": "ability", "item_slot_type": None, "cost": 0},
            ]
        if path == "/v1/assets/ranked-seasons":
            return [{"name": "Beta Season 2", "intervals": [{"start_timestamp": SEASON_START, "end_timestamp": SEASON_START + 1000}]}]
        if path == "/v1/players/rank":
            assert query.get("account_ids") == ["123,456"]
            return [{"account_id": 123, "badge": 116, "rank": 11, "subrank": 6}]
        if path == "/v1/players/123/match-history":
            return [history_row(SEASON_START + 1, 1)]
        if path == "/v1/players/hero-stats":
            assert query.get("account_ids") == ["123"]
            assert query.get("match_mode") == ["ranked,unranked"]
            assert query.get("game_mode") == ["normal"]
            assert query.get("min_unix_timestamp") == [str(SEASON_START)]
            return [{"account_id": 123, "hero_id": 1, "matches_played": 1, "wins": 1}]
        if path == "/v1/matches/metadata":
            assert query.get("account_ids") == ["123"]
            assert query.get("only_filtered_players") == ["true"]
            assert query.get("include_player_items") == ["true"]
            assert query.get("include_player_final_stats") == ["true"]
            assert query.get("order_by") == ["start_time"]
            assert query.get("order_direction") == ["desc"]
            assert query.get("limit") == ["10"]
            return [meta_row(1, [meta_player()])]
        raise AssertionError("unexpected url " + url)


class TeamApiTests(unittest.TestCase):
    def make_api(self):
        http = TeamHttp()
        cache = JsonCache(None, now=lambda: 1000.0)
        api = DeadlockAPI(cache, http_get=http, now=lambda: 1000.0)
        return api, http, cache

    def test_assets_are_parsed_and_cached(self) -> None:
        api, http, _ = self.make_api()
        self.assertEqual(api.load_ranks_asset(), {"11": "Eternus", "4": "Sentinel"})
        self.assertEqual(api.load_items(), {
            "555": {"name": "Headhunter", "slot": "weapon", "cost": 3000},
            "777": {"name": "Battle Vest", "slot": "vitality", "cost": 1250},
        })
        self.assertEqual(api.load_seasons()[0]["name"], "Beta Season 2")
        self.assertEqual(len(http.calls), 3)
        api.load_ranks_asset()
        api.load_items()
        api.load_seasons()
        self.assertEqual(len(http.calls), 3, "assets must come from cache")

    def test_player_endpoints(self) -> None:
        api, http, _ = self.make_api()
        self.assertEqual(api.load_ranks(["123", "456"]), {"123": {"badge": 116, "rank": 11, "subrank": 6}})
        self.assertEqual(len(api.load_match_history("123")), 1)
        self.assertEqual(len(api.load_hero_stats(["123"], SEASON_START)), 1)
        self.assertEqual(len(api.load_recent_metadata("123", 10)), 1)
        self.assertEqual(len(http.calls), 4)

    def test_hero_stats_without_season_omits_timestamp(self) -> None:
        api, http, _ = self.make_api()

        def handler(url: str, timeout: float = 15.0):
            http.calls.append(url)
            return []

        api._http_get = handler
        api.load_hero_stats(["123"], 0)
        self.assertNotIn("min_unix_timestamp", http.calls[0])


if __name__ == "__main__":
    unittest.main()
