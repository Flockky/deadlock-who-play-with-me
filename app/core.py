"""Application state machine, independent from Qt and from the HTTP server."""
from __future__ import annotations

import re
import threading
import time
import uuid
from typing import Any, Callable

from . import config
from .api import to_int

ID_RE = re.compile(r"^[0-9]{3,12}$")


def _is_num(value: Any) -> bool:
    return bool(ID_RE.match(str(value or "")))


def _clean_name(value: Any) -> str:
    return str(value or "").strip()[:64]


def normalize_players(raw: Any) -> list[dict[str, Any]]:
    """Validate and normalise the players list coming from the sensor bridge."""
    if not isinstance(raw, list):
        return []
    seen: set[str] = set()
    out: list[dict[str, Any]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        pid = str(item.get("id") or "")
        if not _is_num(pid) or pid in seen:
            continue
        seen.add(pid)
        side = str(item.get("side") or "")
        if side not in ("TeamFriendly", "TeamEnemy"):
            side = ""
        out.append({
            "id": pid,
            "n": _clean_name(item.get("n")),
            "side": side,
            "party": bool(item.get("party")),
            "local": bool(item.get("local")),
        })
    return out


def parse_roster(data: Any) -> list[dict[str, Any]]:
    """Port of parseRoster() from the original who.js."""
    out: list[dict[str, Any]] = []
    for item in data if isinstance(data, list) else []:
        if not isinstance(item, dict):
            continue
        pid = str(item.get("id") or "")
        if not _is_num(pid):
            continue
        last = None
        raw_last = item.get("last")
        if isinstance(raw_last, dict):
            last = {
                "side": str(raw_last.get("side") or ""),
                "win": to_int(raw_last.get("win")),
                "hero": str(raw_last.get("hero") or ""),
                "k": to_int(raw_last.get("k")),
                "d": to_int(raw_last.get("d")),
                "a": to_int(raw_last.get("a")),
                "time": to_int(raw_last.get("time"), 0),
                "mode": str(raw_last.get("mode") or ""),
            }
        mw_raw = item.get("mw")
        out.append({
            "id": pid,
            "n": str(item.get("n") or ""),
            "m": to_int(item.get("m"), 0),
            "e": to_int(item.get("e"), 0),
            "mw": 0 if mw_raw is None else to_int(mw_raw, 0),
            "ew": to_int(item.get("ew"), 0),
            "recent": bool(item.get("recent")),
            "last": last,
        })
    out.sort(key=lambda x: (-(x["m"] + x["e"]), x["n"].casefold()))
    return out


def visible_entries(
    data: list[dict[str, Any]],
    me: str,
    players: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Hide the local player and current party members (same rules as who.js)."""
    live = {str(p.get("id")): p for p in players}
    out: list[dict[str, Any]] = []
    for entry in data or []:
        if not isinstance(entry, dict) or entry.get("id") == me:
            continue
        player = live.get(str(entry.get("id")))
        if player and player.get("party"):
            continue
        out.append(entry)
    out.sort(key=lambda x: (-(x["m"] + x["e"]), str(x.get("n") or "").casefold()))
    return out


class Core:
    """Holds the current roster, runs history requests and tracks the sensor."""

    def __init__(
        self,
        service: Any,
        clock: Callable[[], float] | None = None,
        wall: Callable[[], float] | None = None,
        team_service: Any = None,
    ) -> None:
        self.service = service
        self.team_service = team_service or service
        self._clock = clock or time.monotonic
        self._wall = wall or time.time
        self.boot_id = uuid.uuid4().hex
        self._lock = threading.RLock()
        self._listeners: list[Callable[[], None]] = []

        self.last_heartbeat = 0.0
        self.last_roster_at = 0.0
        self.last_update_wall = 0.0
        self.data_at = 0.0  # wall time when the history for the current roster was last fetched
        self.got_state = False

        # Diagnostics for the sensor bridge: a GET /bridge hit means the in-game
        # HTML panel actually requested the page; /api/hello means its JS ran.
        self.bridge_hits = 0
        self.bridge_last_wall = 0.0
        self.hello_hits = 0
        self.hello_last_wall = 0.0

        self.payload: dict[str, Any] | None = None
        self.players: list[dict[str, Any]] = []
        self.me = ""
        self.local_name = ""
        self.local_side = "TeamFriendly"

        self.loaded_ids: list[str] = []
        self.loaded_me = ""
        self.data: list[dict[str, Any]] = []
        self.status = "waiting"  # waiting | loading | ok | none | error
        self.error_at = 0.0
        self.retry_at = 0.0
        self.gen = 0

        self._online_notified = False

    # ---- listeners ----------------------------------------------------------

    def add_listener(self, callback: Callable[[], None]) -> None:
        with self._lock:
            self._listeners.append(callback)

    def _notify(self) -> None:
        with self._lock:
            listeners = list(self._listeners)
        for callback in listeners:
            try:
                callback()
            except Exception:  # noqa: BLE001 - a broken listener must not break the core
                pass

    # ---- sensor bridge ------------------------------------------------------

    def is_sensor_online(self) -> bool:
        with self._lock:
            return bool(self.last_heartbeat) and (self._clock() - self.last_heartbeat <= config.HEARTBEAT_TIMEOUT)

    def note_bridge_get(self) -> None:
        """Record that the hidden in-game HTML panel requested the bridge page."""
        with self._lock:
            self.bridge_hits += 1
            self.bridge_last_wall = self._wall()

    def handle_hello(self) -> dict[str, Any]:
        notify = False
        with self._lock:
            self.last_heartbeat = self._clock()
            self.hello_hits += 1
            self.hello_last_wall = self._wall()
            need = not self.got_state
            notify = self._update_online_notified()
        if notify:
            self._notify()
        return {"ok": True, "boot": self.boot_id, "need": need}

    def handle_bye(self) -> None:
        with self._lock:
            self.last_heartbeat = self._clock() - config.HEARTBEAT_TIMEOUT - 1.0
        self._notify()

    def handle_roster(self, payload: Any) -> bool:
        if not isinstance(payload, dict):
            return False
        inactive = payload.get("active") is False or not payload.get("players")
        me = ""
        players: list[dict[str, Any]] = []
        if not inactive:
            # Validate before touching any state: a malformed payload is not a heartbeat.
            me = str(payload.get("me") or "")
            if not _is_num(me):
                return False
            players = normalize_players(payload.get("players"))
            if not players:
                return False

        changed = False
        with self._lock:
            now = self._clock()
            self.last_heartbeat = now
            self.got_state = True

            if inactive:
                if self.payload is not None or self.status != "waiting":
                    changed = True
                self.payload = None
                self.players = []
                self.me = ""
                self.local_name = ""
                self.local_side = "TeamFriendly"
                self.loaded_ids = []
                self.loaded_me = ""
                self.data = []
                self.status = "waiting"
                self.retry_at = 0.0
                self.gen += 1  # invalidate in-flight results
                self.last_update_wall = self._wall()
                self.data_at = 0.0
                if self._update_online_notified():
                    changed = True
            else:
                ids = sorted(p["id"] for p in players)
                self.last_roster_at = now
                self.last_update_wall = self._wall()
                side = str(payload.get("localSide") or "")
                self.payload = {
                    "me": me,
                    "localName": _clean_name(payload.get("localName")),
                    "localSide": side if side in ("TeamFriendly", "TeamEnemy") else "TeamFriendly",
                    "players": players,
                }
                self.players = players
                self.me = me
                self.local_name = self.payload["localName"]
                self.local_side = self.payload["localSide"]
                self._update_online_notified()

                same_match = (
                    self.loaded_me == me
                    and bool(self.loaded_ids)
                    and set(ids).issubset(set(self.loaded_ids))
                    and self.status in ("ok", "none", "loading", "error")
                )
                if not same_match:
                    self._start_fetch_locked(me, players, ids)
                    changed = True
                else:
                    changed = True  # live info (party flags/names) may have changed
        if changed:
            self._notify()
        return True

    def _update_online_notified(self) -> bool:
        online = bool(self.last_heartbeat) and (self._clock() - self.last_heartbeat <= config.HEARTBEAT_TIMEOUT)
        changed = online != self._online_notified
        self._online_notified = online
        return changed

    # ---- history fetching ---------------------------------------------------

    def _start_fetch_locked(self, me: str, players: list[dict[str, Any]], ids: list[str]) -> None:
        self.gen += 1
        gen = self.gen
        self.loaded_me = me
        self.loaded_ids = list(ids)
        self.data = []
        self.status = "loading"
        self.error_at = 0.0
        self.retry_at = 0.0
        self.data_at = 0.0
        simple_players = [{"id": p["id"], "n": p["n"]} for p in players]
        thread = threading.Thread(
            target=self._worker,
            args=(gen, me, simple_players, list(ids)),
            name=f"history-{gen}",
            daemon=True,
        )
        thread.start()

    def _worker(self, gen: int, me: str, players: list[dict[str, Any]], ids: list[str]) -> None:
        try:
            raw = self.service.roster(me, players, fresh=True)
        except Exception:  # noqa: BLE001
            with self._lock:
                if gen != self.gen or self.payload is None:
                    return
                self.status = "error"
                self.error_at = self._clock()
                self.retry_at = self.error_at + config.RETRY_DELAY
                self.last_update_wall = self._wall()
                self.data_at = self.last_update_wall
            self._notify()
            return
        parsed = parse_roster(raw)
        with self._lock:
            if gen != self.gen or self.payload is None:
                return
            self.loaded_ids = ids
            self.data = parsed
            self.status = "ok" if parsed else "none"
            self.error_at = 0.0
            self.retry_at = 0.0
            self.last_update_wall = self._wall()
            self.data_at = self.last_update_wall
        self._notify()

    def force_refresh(self) -> None:
        with self._lock:
            if self.payload is None:
                return
            ids = sorted(p["id"] for p in self.players)
            self._start_fetch_locked(self.me, self.players, ids)
        self._notify()

    def tick(self) -> None:
        """Periodic housekeeping: auto-retry failed requests, detect sensor timeout."""
        retry = False
        notify = False
        with self._lock:
            now = self._clock()
            if self.payload is not None and self.status == "error" and self.retry_at and now >= self.retry_at:
                ids = sorted(p["id"] for p in self.players)
                self._start_fetch_locked(self.me, self.players, ids)
                retry = True
            if self._update_online_notified():
                notify = True
        if retry or notify:
            self._notify()

    # ---- player profile (recent shared matches) -----------------------------

    def request_profile(
        self,
        player_id: str,
        callback: Callable[[dict[str, Any] | None, str | None], None],
    ) -> None:
        """Fetch the profile card data in the background (callback runs on the worker thread)."""
        player_id = str(player_id or "")
        with self._lock:
            me = self.me
        if not me:
            callback(None, "no-me")
            return
        if not _is_num(player_id):
            callback(None, "bad-id")
            return

        def worker() -> None:
            try:
                data = self.service.profile(me, player_id)
            except Exception as exc:  # noqa: BLE001 - any failure -> error state in the dialog
                callback(None, str(exc) or "error")
                return
            callback(data, None)

        threading.Thread(target=worker, name=f"profile-{player_id}", daemon=True).start()

    # ---- team stats tab -----------------------------------------------------

    def request_team_stats(
        self,
        player_id: str,
        callback: Callable[[dict[str, Any] | None, str | None], None],
        force: bool = False,
    ) -> None:
        """Fetch the team-stats summary of one player in the background."""
        player_id = str(player_id or "")
        if not _is_num(player_id):
            callback(None, "bad-id")
            return

        def worker() -> None:
            try:
                data = self.team_service.team_stats(player_id, force=force)
            except Exception as exc:  # noqa: BLE001 - any failure -> error state in the card
                callback(None, str(exc) or "error")
                return
            callback(data, None)

        threading.Thread(target=worker, name=f"team-{player_id}", daemon=True).start()

    # ---- UI snapshot --------------------------------------------------------

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            now = self._clock()
            online = bool(self.last_heartbeat) and (now - self.last_heartbeat <= config.HEARTBEAT_TIMEOUT)
            retry_in = 0.0
            if self.status == "error" and self.retry_at:
                retry_in = max(0.0, self.retry_at - now)
            return {
                "sensor_online": online,
                "status": self.status if (online or self.payload is not None) else "waiting",
                "data": [dict(entry) for entry in self.data],
                "me": self.me,
                "local_name": self.local_name,
                "local_side": self.local_side,
                "players": [dict(player) for player in self.players],
                "last_update_wall": self.last_update_wall,
                "data_at": self.data_at,
                "retry_in": retry_in,
                "has_roster": self.payload is not None,
                "bridge_hits": self.bridge_hits,
                "bridge_last_wall": self.bridge_last_wall,
                "hello_hits": self.hello_hits,
                "hello_last_wall": self.hello_last_wall,
            }
