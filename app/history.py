"""Familiar-player history logic (port of the original helper page)."""
from __future__ import annotations

import time
from typing import Any, Callable

from . import config
from .api import DeadlockAPI, meta_entry
from .cache import JsonCache


def unique_ids(players: list[dict[str, Any]] | None) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for player in players or []:
        pid = str((player or {}).get("id") or "")
        if not pid or pid in seen:
            continue
        seen.add(pid)
        out.append(pid)
    return out


def same_set(a: list[str] | None, b: list[str] | None) -> bool:
    if not a or not b or len(a) != len(b):
        return False
    return sorted(a) == sorted(b)


def is_subset(a: list[str] | None, b: list[str] | None) -> bool:
    if a is None or b is None:
        return False
    return all(item in b for item in a)


def best_shared(stats: dict[str, Any], player_id: str) -> dict[str, str] | None:
    mate = (stats.get("mates") or {}).get(player_id)
    enemy = (stats.get("enemies") or {}).get(player_id)
    best = 0
    side = ""

    def consider(matches: list[Any] | None, kind: str) -> None:
        nonlocal best, side
        for raw in matches or []:
            try:
                mid = int(raw)
            except (TypeError, ValueError):
                mid = 0
            if mid > best:
                best = mid
                side = kind

    consider(mate.get("matches") if mate else None, "with")
    consider(enemy.get("matches") if enemy else None, "vs")
    if not best:
        return None
    return {"mid": str(best), "side": side}


class HistoryService:
    def __init__(
        self,
        api: DeadlockAPI,
        cache: JsonCache,
        now: Callable[[], float] | None = None,
    ) -> None:
        self.api = api
        self.cache = cache
        self.now = now or time.time

    def _now_ms(self) -> int:
        return int(self.now() * 1000)

    # ---- roster memory (local "recent" meetings) ---------------------------

    def _load_rosters(self, me: str) -> list[dict[str, Any]]:
        cached = self.cache.read(config.ROSTER_PREFIX + str(me), config.ROSTER_TTL)
        return cached if isinstance(cached, list) else []

    def _save_rosters(self, me: str, rosters: list[dict[str, Any]]) -> None:
        self.cache.write(config.ROSTER_PREFIX + str(me), list(rosters)[-config.ROSTER_MAX:], save=True)

    # ---- short-lived session cache -----------------------------------------

    def _read_session(self, me: str, ids: list[str]) -> list[dict[str, Any]] | None:
        cached = self.cache.read(config.SESSION_KEY, config.SESSION_TTL)
        if not isinstance(cached, dict):
            return None
        if str(cached.get("me") or "") != str(me):
            return None
        cached_ids = cached.get("ids")
        cached_list = cached.get("list")
        if not isinstance(cached_ids, list) or not isinstance(cached_list, list):
            return None
        allowed = {str(x) for x in cached_ids}
        for pid in ids:
            if str(pid) not in allowed:
                return None
        wanted = {str(pid) for pid in ids}
        return [entry for entry in cached_list if isinstance(entry, dict) and str(entry.get("id")) in wanted]

    def _save_session(self, me: str, ids: list[str], entries: list[dict[str, Any]]) -> None:
        self.cache.write(config.SESSION_KEY, {"me": str(me), "ids": ids, "list": entries}, save=True)

    # ---- public API ---------------------------------------------------------

    def roster(self, me: str, players: list[dict[str, Any]] | None, fresh: bool = True) -> list[dict[str, Any]]:
        me = str(me or "")
        player_list = [p for p in (players or []) if isinstance(p, dict)]
        roster_ids = unique_ids(player_list)

        session = self._read_session(me, roster_ids)
        if session is not None:
            return session

        try:
            self.api.load_heroes()
        except Exception:  # noqa: BLE001 - best-effort prefetch, like the helper
            pass

        stats = self.api.load_stats(me, force=bool(fresh))

        out: list[dict[str, Any]] = []
        by_id: dict[str, dict[str, Any]] = {}
        for player in player_list:
            pid = str(player.get("id") or "")
            if not pid or pid == me:
                continue
            mate = (stats.get("mates") or {}).get(pid)
            enemy = (stats.get("enemies") or {}).get(pid)
            if not mate and not enemy:
                continue
            entry = {
                "id": pid,
                "n": str(player.get("n") or ""),
                "m": int((mate or {}).get("m") or 0),
                "mw": int((mate or {}).get("w") or 0),
                "e": int((enemy or {}).get("e") or 0),
                "ew": int((enemy or {}).get("w") or 0),
            }
            out.append(entry)
            by_id[pid] = entry

        ids = unique_ids(player_list)
        if len(ids) >= 8:
            rosters = self._load_rosters(me)
            last = rosters[-1] if rosters else None
            now = self._now_ms()
            same = bool(last and same_set(ids, last.get("ids")))
            sub = bool(last and is_subset(ids, last.get("ids")))
            sup = bool(last and is_subset(last.get("ids"), ids))
            same_match = bool(last and (same or sub or (sup and now - int(last.get("at") or 0) < 3 * 60 * 1000)))
            prev = rosters[:-1] if same_match else rosters
            counts: dict[str, int] = {}
            for roster in prev:
                for rid in roster.get("ids") or []:
                    rid = str(rid)
                    if rid == me:
                        continue
                    if rid in ids:
                        counts[rid] = counts.get(rid, 0) + 1
            for cid, count in counts.items():
                if cid in by_id:
                    by_id[cid]["recent"] = True
                    by_id[cid]["recentCount"] = count
                else:
                    pname = ""
                    for candidate in player_list:
                        if str(candidate.get("id") or "") == cid:
                            pname = str(candidate.get("n") or "")
                    out.append({
                        "id": cid,
                        "n": pname,
                        "m": count,
                        "mw": -1,
                        "e": 0,
                        "ew": 0,
                        "recent": True,
                        "recentCount": count,
                    })
            if same_match:
                merged = list(last.get("ids") or [])
                for pid in ids:
                    if pid not in merged:
                        merged.append(pid)
                last["ids"] = merged
                last["at"] = now
            else:
                rosters.append({"at": now, "ids": ids})
            self._save_rosters(me, rosters)

        out.sort(key=lambda x: -(x["m"] + x["e"]))
        top = out[:12]
        if not top:
            self._save_session(me, ids, out)
            return out

        wanted: list[str] = []
        best_by_id: dict[str, dict[str, str]] = {}
        for entry in top:
            best = best_shared(stats, entry["id"])
            if not best:
                continue
            best_by_id[entry["id"]] = best
            if best["mid"] not in wanted:
                wanted.append(best["mid"])

        try:
            heroes = self.api.load_heroes()
        except Exception:  # noqa: BLE001
            heroes = {}
        try:
            metadata = self.api.load_metadata(wanted)
        except Exception:  # noqa: BLE001
            metadata = {}

        for entry in top:
            choice = best_by_id.get(entry["id"])
            if not choice:
                continue
            item = meta_entry(metadata.get(choice["mid"]), me, entry["id"], heroes)
            if not item:
                continue
            entry["last"] = {
                "mid": item["mid"],
                "side": item["side"],
                "hero": item["hero"],
                "k": item["k"],
                "d": item["d"],
                "a": item["a"],
                "time": item["time"],
                "mode": item["mode"],
                "win": item["win"],
            }

        self._save_session(me, ids, out)
        return out

    def profile(self, me: str, player_id: str) -> dict[str, Any]:
        me = str(me or "")
        player_id = str(player_id or "")
        stats = self.api.load_stats(me, force=False)
        try:
            heroes = self.api.load_heroes()
        except Exception:  # noqa: BLE001
            heroes = {}

        mate = (stats.get("mates") or {}).get(player_id)
        enemy = (stats.get("enemies") or {}).get(player_id)
        shared: dict[str, str] = {}
        for mid in (mate or {}).get("matches") or []:
            shared[str(mid)] = "with"
        for mid in (enemy or {}).get("matches") or []:
            if str(mid) not in shared:
                shared[str(mid)] = "vs"

        def sort_key(value: str) -> int:
            try:
                return int(value)
            except (TypeError, ValueError):
                return 0

        ordered = sorted(shared.keys(), key=sort_key, reverse=True)
        pick = ordered[: config.PROFILE_MAX_ROWS]
        metadata: dict[str, Any] = {}
        # The metadata endpoint accepts a comma-separated list; keep each URL
        # modest so very old accounts with a long shared history still work.
        for start in range(0, len(pick), 25):
            try:
                metadata.update(self.api.load_metadata(pick[start : start + 25]))
            except Exception:  # noqa: BLE001
                continue

        rows: list[dict[str, Any]] = []
        for mid in pick:
            item = meta_entry(metadata.get(mid), me, player_id, heroes)
            if item:
                rows.append(item)

        rosters = self._load_rosters(me)
        prev = rosters[:-1]
        local = 0
        for roster in prev:
            if player_id in [str(x) for x in (roster.get("ids") or [])]:
                local += 1

        return {
            "m": int((mate or {}).get("m") or 0),
            "e": int((enemy or {}).get("e") or 0),
            "mw": int((mate or {}).get("w") or 0),
            "ew": int((enemy or {}).get("w") or 0),
            "local": local,
            "list": rows,
        }
