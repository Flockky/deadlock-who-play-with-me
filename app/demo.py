"""Demo mode: canned roster + history so the window can be previewed without the game or network."""
from __future__ import annotations

import time
from typing import Any

from .core import Core

DEMO_ME = "100000001"

# id, name, side, party, local, hero (irrelevant), history spec
DEMO_PLAYERS: list[dict[str, Any]] = [
    {"id": "100000001", "n": "Me", "side": "TeamFriendly", "party": False, "local": True},
    {"id": "100000002", "n": "PartyPal", "side": "TeamFriendly", "party": True, "local": False},
    {"id": "100000003", "n": "AllyOne", "side": "TeamFriendly", "party": False, "local": False},
    {"id": "100000004", "n": "AllyTwo", "side": "TeamFriendly", "party": False, "local": False},
    {"id": "100000005", "n": "AllyThree", "side": "TeamFriendly", "party": False, "local": False},
    {"id": "100000006", "n": "AllyFour", "side": "TeamFriendly", "party": False, "local": False},
    {"id": "100000007", "n": "EnemyOne", "side": "TeamEnemy", "party": False, "local": False},
    {"id": "100000008", "n": "EnemyTwo", "side": "TeamEnemy", "party": False, "local": False},
    {"id": "100000009", "n": "EnemyThree", "side": "TeamEnemy", "party": False, "local": False},
    {"id": "100000010", "n": "EnemyFour", "side": "TeamEnemy", "party": False, "local": False},
    {"id": "100000011", "n": "EnemyFive", "side": "TeamEnemy", "party": False, "local": False},
    {"id": "100000012", "n": "EnemySix", "side": "TeamEnemy", "party": False, "local": False},
]

HOUR = 3600
DAY = 24 * HOUR


def _specs(now: int) -> dict[str, dict[str, Any]]:
    def last(side: str, win: int, hero: str, k: int, d: int, a: int, ago: int, mode: str) -> dict[str, Any]:
        return {"side": side, "win": win, "hero": hero, "k": k, "d": d, "a": a, "time": now - ago, "mode": mode}

    return {
        "100000002": {"m": 5, "mw": 5, "e": 0, "ew": 0, "recent": False, "last": last("with", 1, "Haze", 5, 2, 7, 20 * HOUR, "Ranked")},
        "100000003": {"m": 4, "mw": 3, "e": 1, "ew": 0, "recent": True, "last": last("with", 0, "Seven", 3, 1, 5, 1 * DAY, "Ranked")},
        "100000004": {"m": 2, "mw": 2, "e": 0, "ew": 0, "recent": False, "last": last("with", 1, "Mina", 6, 4, 1, 2 * DAY, "Normal")},
        "100000005": {"m": 0, "mw": 0, "e": 1, "ew": 0, "recent": False, "last": last("vs", 0, "Abrams", 0, 6, 3, 3 * DAY, "Street Brawl")},
        "100000006": {"m": 3, "mw": 1, "e": 2, "ew": 2, "recent": False, "last": last("with", 0, "Warden", 2, 2, 9, 4 * DAY, "Normal")},
        "100000007": {"m": 0, "mw": 0, "e": 2, "ew": 1, "recent": False, "last": last("vs", 0, "Wraith", 7, 4, 2, 5 * DAY, "Ranked")},
        "100000008": {"m": 0, "mw": 0, "e": 3, "ew": 1, "recent": False, "last": last("vs", 1, "Lash", 9, 3, 0, 6 * DAY, "Street Brawl")},
        "100000009": {"m": 1, "mw": -1, "e": 0, "ew": 0, "recent": True, "last": None},
        "100000010": {"m": 2, "mw": 1, "e": 0, "ew": 0, "recent": False, "last": None},
        "100000011": {"m": 6, "mw": 0, "e": 0, "ew": 0, "recent": False, "last": last("with", 0, "Bebop", 0, 8, 6, 7 * DAY, "Normal")},
        "100000012": {"m": 0, "mw": 0, "e": 1, "ew": 0, "recent": False, "last": last("vs", 0, "Dynamo", 1, 3, 12, 8 * DAY, "Ranked")},
    }


class DemoService:
    """Duck-typed stand-in for HistoryService."""

    def __init__(self) -> None:
        self.now = int(time.time())

    def roster(self, me: str, players: list[dict[str, Any]] | None, fresh: bool = True) -> list[dict[str, Any]]:
        specs = _specs(self.now)
        out: list[dict[str, Any]] = []
        for player in players or []:
            pid = str(player.get("id") or "")
            if not pid or pid == str(me):
                continue
            spec = specs.get(pid)
            if not spec:
                continue
            entry: dict[str, Any] = {
                "id": pid,
                "n": player.get("n") or "",
                "m": spec["m"],
                "mw": spec["mw"],
                "e": spec["e"],
                "ew": spec["ew"],
                "recent": spec["recent"],
            }
            if spec["last"]:
                entry["last"] = dict(spec["last"])
            out.append(entry)
        return out

    def profile(self, me: str, player_id: str) -> dict[str, Any]:
        specs = _specs(self.now)
        spec = specs.get(str(player_id), {"m": 0, "mw": 0, "e": 0, "ew": 0, "last": None})
        base = spec.get("last")
        heroes = ["Haze", "Seven", "Mina", "Lash", "Wraith", "Warden"]
        modes = ["Ranked", "Normal", "Street Brawl"]
        rows: list[dict[str, Any]] = []
        total = max(1, int(spec.get("m", 0)) + int(spec.get("e", 0)))
        for index in range(min(total, 8)):
            side = (base or {}).get("side") or ("with" if index != 1 else "vs")
            win = 1 if index != 1 else 0
            k, d, a = (base or {}).get("k", 3 + index), (base or {}).get("d", 2 + index), (base or {}).get("a", 5 + index)
            rows.append(
                {
                    "mid": str(136057027 - index * 100000 - (int(player_id) % 97)),
                    "hero": (base or {}).get("hero") or heroes[index % len(heroes)],
                    "time": self.now - (index + 1) * 2 * DAY - index * HOUR,
                    "mode": modes[index % len(modes)],
                    "side": side,
                    "k": k,
                    "d": d,
                    "a": a,
                    "yk": 4 + index,
                    "yd": 4 + index,
                    "ya": 5 - index,
                    "win": win,
                }
            )
        return {
            "m": spec.get("m", 0),
            "e": spec.get("e", 0),
            "mw": spec.get("mw", 0),
            "ew": spec.get("ew", 0),
            "local": 2,
            "list": rows,
        }


def build_demo_core() -> Core:
    core = Core(DemoService())
    core.handle_hello()
    core.handle_roster(
        {
            "v": 1,
            "active": True,
            "me": DEMO_ME,
            "localName": "Me",
            "localSide": "TeamFriendly",
            "players": [dict(p) for p in DEMO_PLAYERS],
        }
    )
    return core
