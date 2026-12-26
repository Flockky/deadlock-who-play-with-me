"""Demo mode: canned roster + history so the window can be previewed without the game or network."""
from __future__ import annotations

import time
from typing import Any

from .core import Core
from .teamstats import ratio_pct

DEMO_ME = "100000001"

DEMO_HEROES = [
    "Haze", "Seven", "Mina", "Lash", "Wraith", "Warden",
    "Abrams", "Bebop", "Dynamo", "Infernus", "Paradox", "Vindicta",
]
DEMO_ITEMS = [
    "Headhunter", "Trophy Collector", "Mystic Shot", "Battle Vest",
    "Slowing Hex", "Weakening Headshot", "Stamina Mastery", "Counterspell",
    "Kinetic Dash", "Pulse Grenade", "Improved Bullet Armor", "Spirit Lifesteal",
]
DEMO_RANK_NAMES = [
    "Obscurus", "Initiate", "Seeker", "Acolyte", "Sentinel", "Mystic",
    "Ritualist", "Emissary", "Oracle", "Phantom", "Ascendant", "Eternus",
]


def demo_team_stats(player_id: str) -> dict[str, Any]:
    """Deterministic canned team-stats summary for --demo (no network)."""
    pid = str(player_id or "0")
    seed = sum((index + 1) * int(ch) for index, ch in enumerate(pid) if ch.isdigit())
    badge = [116, 101, 86, 64, 54, 73, 92, 45, 33, 27, 18, 116][seed % 12]
    tier, subrank = badge // 10, badge % 10
    rank_name = DEMO_RANK_NAMES[tier] if 0 <= tier < len(DEMO_RANK_NAMES) else ""
    rank_label = f"{rank_name} {subrank}".strip() if rank_name else "Без ранга"

    season_games = 120 + seed % 300
    season_wr = 45 + seed % 25
    season_wins = int(round(season_games * season_wr / 100.0))
    season_losses = season_games - season_wins

    last_wins = 3 + seed % 7
    last_losses = 10 - last_wins
    results = [1] * last_wins + [0] * last_losses
    shift = seed % 10
    results = results[shift:] + results[:shift]

    hero_count = 4 + seed % 3
    heroes: list[dict[str, Any]] = []
    for index in range(hero_count):
        name = DEMO_HEROES[(seed + index * 3) % len(DEMO_HEROES)]
        games = max(5, 95 - index * 22 - (seed % 7))
        wr = 42 + (seed + index * 11) % 28
        wins = int(round(games * wr / 100.0))
        heroes.append({
            "id": str(index + 1),
            "name": name,
            "games": games,
            "wins": wins,
            "winrate": ratio_pct(wins, games),
            "kills": round(4.0 + (seed + index) % 6 + index * 0.3, 1),
            "deaths": round(2.5 + (seed + index * 2) % 5 + index * 0.2, 1),
            "assists": round(6.0 + (seed + index * 3) % 9 + index * 0.4, 1),
            "accuracy": round(42.0 + (seed + index * 5) % 22, 1),
            "crit": round(13.0 + (seed + index * 4) % 16, 1),
        })

    parry_success = 20 + seed % 80
    parry_miss = 5 + seed % 30
    hs_hits = 300 + seed % 500
    hs_crits = int(round(hs_hits * (0.12 + (seed % 15) / 100.0)))
    shots_hit = 500 + seed % 700
    shots_missed = 250 + seed % 400

    items_out: list[dict[str, Any]] = []
    for index, hero in enumerate(heroes[:2]):
        items = []
        for item_index in range(5):
            name = DEMO_ITEMS[(seed + index * 5 + item_index * 2) % len(DEMO_ITEMS)]
            items.append({
                "id": str(item_index + 1),
                "name": name,
                "slot": ("weapon", "vitality", "spirit")[item_index % 3],
                "count": max(1, 10 - item_index * 2 - index),
                "games": 10,
            })
        items_out.append({
            "hero_id": hero["id"],
            "hero_name": hero["name"],
            "games": 10 - index * 3,
            "items": items,
        })

    return {
        "id": pid,
        "season_name": "Beta Season 2",
        "season_start": 1793908800,
        "total_games": 500 + seed % 4000,
        "season": {
            "games": season_games,
            "wins": season_wins,
            "losses": season_losses,
            "winrate": ratio_pct(season_wins, season_wins + season_losses),
        },
        "last10": {
            "games": 10,
            "wins": last_wins,
            "losses": last_losses,
            "winrate": ratio_pct(last_wins, last_wins + last_losses),
            "results": results,
        },
        "rank": {
            "badge": badge,
            "name": rank_name,
            "tier": tier,
            "subrank": subrank,
            "label": rank_label,
        },
        "heroes": heroes,
        "recent": {
            "matches": 10,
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
        },
    }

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

    def team_stats(self, player_id: str, force: bool = False) -> dict[str, Any]:
        return demo_team_stats(player_id)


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
