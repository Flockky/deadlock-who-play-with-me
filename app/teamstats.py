"""Team stats tab: per-player season winrate, heroes, items, parry/headshot.

All heavy API responses are reduced to a small summary before being cached, so
the JSON cache stays small even though match history and match metadata are
large. The pure helpers are kept separate from the service for easy testing.
"""
from __future__ import annotations

import math
import threading
import time
from typing import Any, Callable

from . import config
from .api import ApiError, to_int


def ratio_pct(part: Any, total: Any) -> float | None:
    """Percentage rounded to one decimal, or None when there is no data."""
    try:
        p = float(part or 0)
        t = float(total or 0)
    except (TypeError, ValueError):
        return None
    if t <= 0 or not math.isfinite(p) or not math.isfinite(t):
        return None
    return round(p / t * 100.0, 1)


def _pct01(value: Any) -> float | None:
    """Convert an API 0..1 rate to a one-decimal percentage."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    if not math.isfinite(number):
        return None
    return round(number * 100.0, 1)


def _is_normal_match(entry: dict[str, Any]) -> bool:
    """Ranked/unranked Normal matches (excludes Street Brawl, lobbies, labs)."""
    return to_int(entry.get("game_mode"), 0) == 1 and to_int(entry.get("match_mode"), 0) in (1, 4)


def _outcome(entry: dict[str, Any]) -> int:
    """1 = win, 2 = loss, anything else (penalized/not scored) is ignored."""
    return to_int(entry.get("player_match_outcome"), 0)


def current_season(seasons: Any, now: float) -> tuple[str, int]:
    """Return (season name, unix start) of the ranked season active at ``now``."""
    best: tuple[str, int] | None = None
    latest: tuple[str, int] | None = None
    for season in seasons if isinstance(seasons, list) else []:
        if not isinstance(season, dict):
            continue
        name = str(season.get("name") or season.get("class_name") or "")
        for interval in season.get("intervals") or []:
            if not isinstance(interval, dict):
                continue
            start = to_int(interval.get("start_timestamp"), 0)
            end = to_int(interval.get("end_timestamp"), 0)
            if start <= 0:
                continue
            if latest is None or start > latest[1]:
                latest = (name, start)
            if start <= now < end:
                return name, start
            if start <= now and (best is None or start > best[1]):
                best = (name, start)
    if best is not None:
        return best
    if latest is not None:
        return latest
    return "", 0


def summarize_history(history: Any, season_start: int) -> dict[str, Any]:
    """Season totals, last-10 results and total games from match history."""
    rows = [m for m in history if isinstance(m, dict)] if isinstance(history, list) else []
    normal = [m for m in rows if _is_normal_match(m)]
    start = int(season_start or 0)
    season_rows = [m for m in normal if to_int(m.get("start_time"), 0) >= start]
    season_wins = sum(1 for m in season_rows if _outcome(m) == 1)
    season_losses = sum(1 for m in season_rows if _outcome(m) == 2)

    ordered = sorted(normal, key=lambda m: to_int(m.get("start_time"), 0), reverse=True)
    last_rows = ordered[: config.TEAM_RECENT_MATCHES]
    results: list[int] = []
    for m in last_rows:
        outcome = _outcome(m)
        results.append(1 if outcome == 1 else (0 if outcome == 2 else -1))
    last_wins = sum(1 for r in results if r == 1)
    last_losses = sum(1 for r in results if r == 0)

    return {
        "total_games": len(rows),
        "season": {
            "games": len(season_rows),
            "wins": season_wins,
            "losses": season_losses,
            "winrate": ratio_pct(season_wins, season_wins + season_losses),
        },
        "last10": {
            "games": len(last_rows),
            "wins": last_wins,
            "losses": last_losses,
            "winrate": ratio_pct(last_wins, last_wins + last_losses),
            "results": results,
        },
    }


def summarize_hero_stats(rows: Any, heroes: dict[str, str]) -> list[dict[str, Any]]:
    """Per-hero season rows from /v1/players/hero-stats."""
    out: list[dict[str, Any]] = []
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        games = to_int(row.get("matches_played"), 0)
        if games <= 0:
            continue
        hid = to_int(row.get("hero_id"), -1)
        if hid < 0:
            continue
        wins = to_int(row.get("wins"), 0)
        accuracy = row.get("accuracy")
        crit = row.get("crit_shot_rate")
        out.append({
            "id": str(hid),
            "name": heroes.get(str(hid), "") or f"Герой #{hid}",
            "games": games,
            "wins": wins,
            "winrate": ratio_pct(wins, games),
            "kills": round(to_int(row.get("kills"), 0) / games, 1),
            "deaths": round(to_int(row.get("deaths"), 0) / games, 1),
            "assists": round(to_int(row.get("assists"), 0) / games, 1),
            "accuracy": _pct01(accuracy),
            "crit": _pct01(crit),
        })
    out.sort(key=lambda h: (-int(h["games"]), str(h["name"]).casefold()))
    return out


def heroes_from_history(history: Any, season_start: int, heroes: dict[str, str]) -> list[dict[str, Any]]:
    """Fallback when hero-stats is unavailable: derive season heroes from history."""
    start = int(season_start or 0)
    buckets: dict[int, dict[str, Any]] = {}
    for entry in history if isinstance(history, list) else []:
        if not isinstance(entry, dict) or not _is_normal_match(entry):
            continue
        if to_int(entry.get("start_time"), 0) < start:
            continue
        hid = to_int(entry.get("hero_id"), -1)
        if hid < 0:
            continue
        bucket = buckets.setdefault(hid, {"games": 0, "wins": 0, "k": 0, "d": 0, "a": 0})
        bucket["games"] += 1
        if _outcome(entry) == 1:
            bucket["wins"] += 1
        bucket["k"] += max(0, to_int(entry.get("player_kills"), 0))
        bucket["d"] += max(0, to_int(entry.get("player_deaths"), 0))
        bucket["a"] += max(0, to_int(entry.get("player_assists"), 0))
    out: list[dict[str, Any]] = []
    for hid, bucket in buckets.items():
        games = bucket["games"]
        out.append({
            "id": str(hid),
            "name": heroes.get(str(hid), "") or f"Герой #{hid}",
            "games": games,
            "wins": bucket["wins"],
            "winrate": ratio_pct(bucket["wins"], games),
            "kills": round(bucket["k"] / games, 1),
            "deaths": round(bucket["d"] / games, 1),
            "assists": round(bucket["a"] / games, 1),
            "accuracy": None,
            "crit": None,
        })
    out.sort(key=lambda h: (-int(h["games"]), str(h["name"]).casefold()))
    return out


def format_rank(rank_row: Any, ranks_asset: dict[str, str]) -> dict[str, Any]:
    """Turn a batch-rank row into a displayable rank label."""
    row = rank_row if isinstance(rank_row, dict) else {}
    badge = to_int(row.get("badge"), 0)
    if badge <= 0:
        return {"badge": 0, "name": "", "tier": 0, "subrank": 0, "label": "Без ранга"}
    tier = to_int(row.get("rank"), 0) or (badge // 10)
    subrank = to_int(row.get("subrank"), 0) or (badge % 10)
    name = str((ranks_asset or {}).get(str(tier)) or "")
    if name and subrank:
        label = f"{name} {subrank}"
    elif name:
        label = name
    else:
        label = f"Ранг {badge}"
    return {"badge": badge, "name": name, "tier": tier, "subrank": subrank, "label": label}


def _is_normal_meta(meta: dict[str, Any]) -> bool:
    """Metadata rows carry mode names as strings; skip non-Normal modes when present."""
    game_mode = str(meta.get("game_mode") or "").strip().casefold()
    if game_mode and game_mode != "normal":
        return False
    match_mode = str(meta.get("match_mode") or "").strip().casefold()
    if match_mode and match_mode not in ("ranked", "unranked"):
        return False
    return True


def summarize_recent(
    metadata: Any,
    account_id: str,
    items_asset: dict[str, dict[str, Any]],
    heroes: dict[str, str],
) -> dict[str, Any]:
    """Parry/headshot/accuracy and final item builds from recent match metadata."""
    target = str(account_id or "")
    parry_success = 0
    parry_miss = 0
    hs_hits = 0
    hs_crits = 0
    shots_hit = 0
    shots_missed = 0
    matches = 0
    hero_games: dict[int, int] = {}
    hero_items: dict[int, dict[str, int]] = {}

    for meta in metadata if isinstance(metadata, list) else []:
        if not isinstance(meta, dict) or not _is_normal_meta(meta):
            continue
        player = None
        for candidate in meta.get("players") or []:
            if isinstance(candidate, dict) and str(candidate.get("account_id")) == target:
                player = candidate
                break
        if player is None:
            continue
        matches += 1
        hid = to_int(player.get("hero_id"), -1)
        if hid >= 0:
            hero_games[hid] = hero_games.get(hid, 0) + 1

        final_stats = player.get("final_stats") if isinstance(player.get("final_stats"), dict) else {}
        custom = final_stats.get("custom_user_stats") if isinstance(final_stats.get("custom_user_stats"), dict) else {}
        parry_success += max(0, to_int(custom.get("Parry Success"), 0))
        parry_miss += max(0, to_int(custom.get("Parry Miss"), 0))

        hero_hits = to_int(final_stats.get("hero_bullets_hit"), 0)
        hero_crits = to_int(final_stats.get("hero_bullets_hit_crit"), 0)
        if hero_hits > 0:
            hs_hits += hero_hits
            hs_crits += max(0, hero_crits)
        else:
            enemy_hits = to_int(custom.get("Enemy Hero Accuracy##Hits"), 0)
            enemy_headshots = to_int(custom.get("Enemy Hero Accuracy##Headshots"), 0)
            if enemy_hits > 0:
                hs_hits += enemy_hits
                hs_crits += max(0, enemy_headshots)

        hit = to_int(final_stats.get("shots_hit"), 0)
        missed = to_int(final_stats.get("shots_missed"), 0)
        if hit + missed > 0:
            shots_hit += max(0, hit)
            shots_missed += max(0, missed)
        else:
            enemy_hits = to_int(custom.get("Enemy Hero Accuracy##Hits"), 0)
            enemy_shots = to_int(custom.get("Enemy Hero Accuracy##Shots"), 0)
            if enemy_shots > 0:
                shots_hit += max(0, enemy_hits)
                shots_missed += max(0, enemy_shots - enemy_hits)

        if hid >= 0 and items_asset:
            for item in player.get("items") or []:
                if not isinstance(item, dict):
                    continue
                if to_int(item.get("sold_time_s"), 0) != 0 or to_int(item.get("flags"), 0) != 0:
                    continue
                item_id = str(item.get("item_id") or "")
                if not item_id or item_id not in items_asset:
                    continue
                bucket = hero_items.setdefault(hid, {})
                bucket[item_id] = bucket.get(item_id, 0) + 1

    items_out: list[dict[str, Any]] = []
    for hid, counts in hero_items.items():
        games = hero_games.get(hid, 0)
        items: list[dict[str, Any]] = []
        for item_id, count in counts.items():
            info = items_asset.get(item_id) or {}
            items.append({
                "id": item_id,
                "name": str(info.get("name") or f"#{item_id}"),
                "slot": str(info.get("slot") or ""),
                "count": count,
                "games": games,
            })
        items.sort(key=lambda item: (-int(item["count"]), str(item["name"]).casefold()))
        items_out.append({
            "hero_id": str(hid),
            "hero_name": heroes.get(str(hid), "") or f"Герой #{hid}",
            "games": games,
            "items": items[:8],
        })
    items_out.sort(key=lambda row: (-int(row["games"]), str(row["hero_name"]).casefold()))

    return {
        "matches": matches,
        "parry": {
            "success": parry_success,
            "miss": parry_miss,
            "pct": ratio_pct(parry_success, parry_success + parry_miss),
        },
        "headshot": {
            "hits": hs_hits,
            "crits": hs_crits,
            "pct": ratio_pct(hs_crits, hs_hits),
        },
        "accuracy": {
            "hit": shots_hit,
            "missed": shots_missed,
            "pct": ratio_pct(shots_hit, shots_hit + shots_missed),
        },
        "items": items_out,
    }


class TeamStatsService:
    """Fetches and caches the team-stats summary of one player."""

    def __init__(
        self,
        api: Any,
        cache: Any,
        now: Callable[[], float] | None = None,
        max_parallel: int = 4,
    ) -> None:
        self.api = api
        self.cache = cache
        self.now = now or time.time
        # The API allows 16 concurrent requests; stay well below that so a
        # 12-player roster does not flood the shared rate-limit budget.
        self._sem = threading.Semaphore(max(1, int(max_parallel)))

    def team_stats(self, account_id: str, force: bool = False) -> dict[str, Any]:
        pid = str(account_id or "")
        key = config.TEAM_STATS_PREFIX + pid
        if not force:
            cached = self.cache.read(key, config.TEAM_STATS_TTL)
            if isinstance(cached, dict):
                return cached
        try:
            with self._sem:
                data = self._fetch(pid)
        except Exception as exc:  # noqa: BLE001 - fall back to stale cache, then surface error
            stale = self.cache.read(key, 365 * 24 * 60 * 60 * 1000)
            if isinstance(stale, dict):
                return stale
            if isinstance(exc, ApiError):
                raise
            raise ApiError(str(exc)) from exc
        self.cache.write(key, data, save=True)
        return data

    def _fetch(self, pid: str) -> dict[str, Any]:
        heroes = self.api.load_heroes() or {}
        seasons = self.api.load_seasons() or []
        season_name, season_start = current_season(seasons, self.now())

        history = self.api.load_match_history(pid)
        summary = summarize_history(history, season_start)

        try:
            rows = self.api.load_hero_stats([pid], season_start)
            hero_rows = [row for row in rows if str(row.get("account_id")) == pid]
            hero_list = summarize_hero_stats(hero_rows, heroes)
            if not hero_list:
                hero_list = heroes_from_history(history, season_start, heroes)
        except ApiError:
            hero_list = heroes_from_history(history, season_start, heroes)

        try:
            ranks = self.api.load_ranks([pid])
            rank = format_rank(ranks.get(pid), self.api.load_ranks_asset() or {})
        except ApiError:
            rank = format_rank(None, {})

        try:
            metadata = self.api.load_recent_metadata(pid, config.TEAM_RECENT_MATCHES)
            items_asset = self.api.load_items() or {}
            recent = summarize_recent(metadata, pid, items_asset, heroes)
        except ApiError:
            recent = summarize_recent([], pid, {}, heroes)

        return {
            "id": pid,
            "season_name": season_name,
            "season_start": season_start,
            "total_games": summary["total_games"],
            "season": summary["season"],
            "last10": summary["last10"],
            "rank": rank,
            "heroes": hero_list,
            "recent": recent,
        }
