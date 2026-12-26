"""Deadlock API client (port of helper/index.html loadStats/loadHeroes/loadMetadata)."""
from __future__ import annotations

import json
import re
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any, Callable

from . import config
from .cache import JsonCache


class ApiError(RuntimeError):
    pass


def http_get_json(url: str, timeout: float = 15.0) -> Any:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": f"DeadlockTeammates/{config.APP_VERSION}",
            "Accept": "application/json",
            "Cache-Control": "no-cache",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            status = getattr(response, "status", 200)
            if status != 200:
                raise ApiError(f"http {status}")
            raw = response.read()
    except urllib.error.HTTPError as exc:
        raise ApiError(f"http {exc.code}") from exc
    except ApiError:
        raise
    except Exception as exc:  # noqa: BLE001 - network failures of any kind are API errors
        raise ApiError(str(exc)) from exc
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise ApiError("bad json") from exc


def to_int(value: Any, default: int = -1) -> int:
    if value is None or isinstance(value, bool):
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        try:
            number = float(value)
        except (TypeError, ValueError):
            return default
        if number != number:  # NaN
            return default
        return int(number)


def meta_mode(meta: dict[str, Any] | None) -> str:
    if not meta:
        return ""
    gm_raw = str(meta.get("game_mode") or "")
    gm = re.sub(r"[\s_]+", "", gm_raw).lower()
    mm = str(meta.get("match_mode") or "")
    if gm == "streetbrawl":
        return "Street Brawl"
    if mm == "Ranked":
        return "Ranked"
    if mm == "Unranked":
        return "Normal"
    if gm == "normal":
        return "Normal"
    if gm == "explorenyc":
        return "Explore NYC"
    return mm or gm_raw or ""


def meta_time(meta: dict[str, Any] | None) -> int:
    if not meta:
        return 0
    value = meta.get("start_time")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return int(value)
    raw = str(value or "")
    if not raw:
        return 0
    iso = raw if "T" in raw else raw.replace(" ", "T") + "Z"
    try:
        parsed = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    except ValueError:
        return 0
    if parsed.tzinfo is None:
        return int(parsed.timestamp())
    return int(parsed.timestamp())


def player_in(meta: dict[str, Any] | None, account_id: Any) -> dict[str, Any] | None:
    target = str(account_id or "")
    for player in (meta or {}).get("players") or []:
        if isinstance(player, dict) and str(player.get("account_id")) == target:
            return player
    return None


def meta_entry(
    meta: dict[str, Any] | None,
    me: Any,
    player_id: Any,
    heroes: dict[str, str],
) -> dict[str, Any] | None:
    if not meta:
        return None
    mine = player_in(meta, me)
    mate = player_in(meta, player_id)
    if not mate:
        return None
    side = "with" if (mine and mine.get("team") == mate.get("team")) else "vs"
    win = -1
    if mine and meta.get("winning_team"):
        win = 1 if mine.get("team") == meta.get("winning_team") else 0
    return {
        "mid": str(meta.get("match_id")),
        "hero": heroes.get(str(mate.get("hero_id")), ""),
        "time": meta_time(meta),
        "mode": meta_mode(meta),
        "side": side,
        "k": to_int(mate.get("kills")),
        "d": to_int(mate.get("deaths")),
        "a": to_int(mate.get("assists")),
        "yk": to_int(mine.get("kills")) if mine else -1,
        "yd": to_int(mine.get("deaths")) if mine else -1,
        "ya": to_int(mine.get("assists")) if mine else -1,
        "win": win,
    }


class DeadlockAPI:
    """Cached access to the public Deadlock API."""

    def __init__(
        self,
        cache: JsonCache,
        http_get: Callable[[str, float], Any] | None = None,
        now: Callable[[], float] | None = None,
        api_base: str = config.API_BASE,
        match_api: str = config.MATCH_API,
        assets_api: str = config.ASSETS_API,
        modes: tuple[str, ...] = config.MODES,
    ) -> None:
        self.cache = cache
        self._http_get = http_get or http_get_json
        self._now = now or time.time
        self.api_base = api_base
        self.match_api = match_api
        self.assets_api = assets_api
        self.modes = tuple(modes)
        self._heroes_lock = threading.Lock()
        self._meta_lock = threading.Lock()
        self._assets_lock = threading.Lock()

    def _get(self, url: str, timeout: float = 15.0) -> Any:
        return self._http_get(url, timeout)

    # ---- heroes -----------------------------------------------------------

    def load_heroes(self) -> dict[str, str]:
        cached = self.cache.read(config.HERO_KEY, config.HERO_TTL)
        if isinstance(cached, dict):
            return cached
        with self._heroes_lock:
            cached = self.cache.read(config.HERO_KEY, config.HERO_TTL)
            if isinstance(cached, dict):
                return cached
            try:
                raw = self._get(self.assets_api, 8.0)
            except ApiError:
                return {}
            mapping: dict[str, str] = {}
            if isinstance(raw, list):
                for item in raw:
                    if isinstance(item, dict) and item.get("id") is not None:
                        mapping[str(item.get("id"))] = str(item.get("name") or "")
            if mapping:
                self.cache.write(config.HERO_KEY, mapping, save=False)
                self.cache.save()
            return mapping

    # ---- team stats assets (ranks, items, ranked seasons) -------------------

    def load_ranks_asset(self) -> dict[str, str]:
        """Map rank tier number (as a string) to its display name."""
        cached = self.cache.read(config.RANKS_KEY, config.RANKS_TTL)
        if isinstance(cached, dict):
            return cached
        with self._assets_lock:
            cached = self.cache.read(config.RANKS_KEY, config.RANKS_TTL)
            if isinstance(cached, dict):
                return cached
            try:
                raw = self._get(config.RANKS_API, 10.0)
            except ApiError:
                return {}
            mapping: dict[str, str] = {}
            if isinstance(raw, list):
                for item in raw:
                    if isinstance(item, dict) and item.get("tier") is not None:
                        mapping[str(item.get("tier"))] = str(item.get("name") or "")
            if mapping:
                self.cache.write(config.RANKS_KEY, mapping, save=False)
                self.cache.save()
            return mapping

    def load_items(self) -> dict[str, dict[str, Any]]:
        """Shopable upgrade items only: id -> {name, slot, cost}."""
        cached = self.cache.read(config.ITEMS_KEY, config.ITEMS_TTL)
        if isinstance(cached, dict):
            return cached
        with self._assets_lock:
            cached = self.cache.read(config.ITEMS_KEY, config.ITEMS_TTL)
            if isinstance(cached, dict):
                return cached
            try:
                raw = self._get(config.ITEMS_API, 20.0)
            except ApiError:
                return {}
            mapping: dict[str, dict[str, Any]] = {}
            if isinstance(raw, list):
                for item in raw:
                    if not isinstance(item, dict) or item.get("id") is None:
                        continue
                    if item.get("type") != "upgrade" or item.get("shopable") is False:
                        continue
                    mapping[str(item.get("id"))] = {
                        "name": str(item.get("name") or ""),
                        "slot": str(item.get("item_slot_type") or ""),
                        "cost": to_int(item.get("cost"), 0),
                    }
            if mapping:
                self.cache.write(config.ITEMS_KEY, mapping, save=False)
                self.cache.save()
            return mapping

    def load_seasons(self) -> list[dict[str, Any]]:
        """Ranked season definitions (intervals in unix seconds)."""
        cached = self.cache.read(config.SEASONS_KEY, config.SEASONS_TTL)
        if isinstance(cached, list):
            return cached
        with self._assets_lock:
            cached = self.cache.read(config.SEASONS_KEY, config.SEASONS_TTL)
            if isinstance(cached, list):
                return cached
            try:
                raw = self._get(config.SEASONS_API, 10.0)
            except ApiError:
                return []
            seasons = [item for item in raw if isinstance(item, dict)] if isinstance(raw, list) else []
            if seasons:
                self.cache.write(config.SEASONS_KEY, seasons, save=False)
                self.cache.save()
            return seasons

    # ---- team stats player endpoints ---------------------------------------

    def load_ranks(self, account_ids: list[str]) -> dict[str, dict[str, Any]]:
        """Batch rank lookup: account id -> {badge, rank, subrank}."""
        ids = [str(pid) for pid in account_ids if str(pid or "")]
        if not ids:
            return {}
        url = f"{self.api_base}rank?account_ids={','.join(ids)}"
        rows = self._get(url, 15.0)
        out: dict[str, dict[str, Any]] = {}
        if isinstance(rows, list):
            for row in rows:
                if not isinstance(row, dict) or row.get("account_id") is None:
                    continue
                out[str(row.get("account_id"))] = {
                    "badge": to_int(row.get("badge"), 0),
                    "rank": to_int(row.get("rank"), 0),
                    "subrank": to_int(row.get("subrank"), 0),
                }
        return out

    def load_match_history(self, account_id: str) -> list[dict[str, Any]]:
        url = f"{self.api_base}{account_id}/match-history"
        rows = self._get(url, 30.0)
        return [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []

    def load_hero_stats(self, account_ids: list[str], season_start: int = 0) -> list[dict[str, Any]]:
        ids = [str(pid) for pid in account_ids if str(pid or "")]
        if not ids:
            return []
        url = (
            f"{self.api_base}hero-stats?account_ids={','.join(ids)}"
            "&match_mode=ranked,unranked&game_mode=normal"
        )
        if int(season_start or 0) > 0:
            url += f"&min_unix_timestamp={int(season_start)}"
        rows = self._get(url, 30.0)
        return [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []

    def load_recent_metadata(self, account_id: str, limit: int = 10) -> list[dict[str, Any]]:
        """Recent matches of one player with final stats and item purchases."""
        url = (
            f"{self.match_api}metadata?account_ids={account_id}"
            "&only_filtered_players=true&include_player_items=true"
            "&include_player_final_stats=true&order_by=start_time"
            f"&order_direction=desc&limit={int(limit)}"
        )
        rows = self._get(url, 30.0)
        return [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []

    # ---- mate/enemy stats --------------------------------------------------

    def _stats_urls(self, me: str) -> list[str]:
        urls: list[str] = []
        for mode in self.modes:
            urls.append(f"{self.api_base}{me}/mate-stats?game_mode={mode}")
            urls.append(f"{self.api_base}{me}/enemy-stats?game_mode={mode}")
        return urls

    def _fetch_stats(self, me: str) -> dict[str, Any]:
        urls = self._stats_urls(me)
        with ThreadPoolExecutor(max_workers=max(1, len(urls))) as pool:
            responses = list(pool.map(lambda url: self._get(url, 20.0), urls))
        mates: dict[str, dict[str, Any]] = {}
        enemies: dict[str, dict[str, Any]] = {}
        for index in range(len(self.modes)):
            mate_rows = responses[index * 2] or []
            enemy_rows = responses[index * 2 + 1] or []
            for row in mate_rows:
                if not isinstance(row, dict) or row.get("mate_id") is None:
                    continue
                pid = str(row.get("mate_id"))
                entry = mates.setdefault(pid, {"m": 0, "w": 0, "matches": []})
                entry["m"] += to_int(row.get("matches_played"), 0)
                entry["w"] += to_int(row.get("wins"), 0)
                for match_id in row.get("matches") or []:
                    entry["matches"].append(str(match_id))
            for row in enemy_rows:
                if not isinstance(row, dict) or row.get("enemy_id") is None:
                    continue
                pid = str(row.get("enemy_id"))
                entry = enemies.setdefault(pid, {"e": 0, "w": 0, "matches": []})
                entry["e"] += to_int(row.get("matches_played"), 0)
                entry["w"] += to_int(row.get("wins"), 0)
                for match_id in row.get("matches") or []:
                    entry["matches"].append(str(match_id))
        return {"mates": mates, "enemies": enemies}

    def load_stats(self, me: str, force: bool = False) -> dict[str, Any]:
        me = str(me)
        key = config.STATS_PREFIX + me
        if not force:
            cached = self.cache.read(key, config.STATS_TTL)
            if isinstance(cached, dict):
                return cached
        try:
            data = self._fetch_stats(me)
        except Exception as exc:  # noqa: BLE001
            # Fall back to an older cached copy if the API is briefly unavailable.
            stale = self.cache.read(key, 365 * 24 * 60 * 60 * 1000)
            if isinstance(stale, dict):
                return stale
            if isinstance(exc, ApiError):
                raise
            raise ApiError(str(exc)) from exc
        self.cache.write(key, data, save=False)
        self.cache.save()
        return data

    # ---- match metadata -----------------------------------------------------

    def load_metadata(self, ids: list[str]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        missing: list[str] = []
        for raw_id in ids:
            mid = str(raw_id)
            cached = self.cache.read(config.META_PREFIX + mid, config.META_TTL)
            if isinstance(cached, dict):
                out[mid] = cached
            else:
                missing.append(mid)
        if not missing:
            return out
        with self._meta_lock:
            # Another thread could have filled the cache meanwhile; keep it simple and refetch missing.
            url = f"{self.match_api}metadata?match_ids={','.join(missing)}&include_player_kda=true"
            try:
                rows = self._get(url, 12.0)
            except ApiError:
                # The API answers 404 when none of the requested matches are stored yet.
                return out
            if isinstance(rows, list):
                for meta in rows:
                    if not isinstance(meta, dict) or meta.get("match_id") is None:
                        continue
                    mid = str(meta.get("match_id"))
                    out[mid] = meta
                    self.cache.write(config.META_PREFIX + mid, meta, save=False)
                self.cache.save()
        return out
