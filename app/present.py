"""Presentation helpers: turn history entries into ready-to-render text.

This is the pure-Python port of the rendering rules from the original who.js
(main card) and who_profile.js (profile card), with Russian UI strings.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

MATCH_URL = "https://deadlock-api.com/matches/"

SIDE_WITH = "with"
SIDE_VS = "vs"


def short(text: Any, limit: int) -> str:
    value = "" if text is None else str(text)
    if len(value) > limit:
        return value[: limit - 1] + "\u2026"
    return value


def fmt_time(sec: Any) -> str:
    """Local ``DD.MM HH:MM`` for a unix timestamp (empty for 0/invalid)."""
    try:
        value = int(sec or 0)
    except (TypeError, ValueError):
        value = 0
    if not value:
        return ""
    try:
        moment = datetime.fromtimestamp(value)
    except (OverflowError, OSError, ValueError):
        return ""
    return moment.strftime("%d.%m %H:%M")


def fmt_clock(epoch_sec: Any) -> str:
    """Local ``HH:MM:SS`` for a unix timestamp (empty for 0/invalid)."""
    try:
        value = float(epoch_sec or 0)
    except (TypeError, ValueError):
        value = 0.0
    if value <= 0:
        return ""
    try:
        return datetime.fromtimestamp(value).strftime("%H:%M:%S")
    except (OverflowError, OSError, ValueError):
        return ""


def percent(wins: Any, total: Any) -> int:
    """Round wins/total to a whole percent (matches JS Math.round for non-negative values)."""
    try:
        w = float(wins or 0)
        t = float(total or 0)
    except (TypeError, ValueError):
        return 0
    if t <= 0:
        return 0
    return int(w / t * 100 + 0.5)


def plural_ru(count: Any, one: str, few: str, many: str) -> str:
    """Russian plural form for a whole number: 1 матч, 2 матча, 5 матчей."""
    try:
        n = abs(int(count))
    except (TypeError, ValueError):
        n = 0
    if n % 10 == 1 and n % 100 != 11:
        return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return few
    return many


def result_phrase(win: Any, side: Any) -> str:
    """Phrase from the other player's point of view, like the original mod."""
    try:
        w = int(win)
    except (TypeError, ValueError):
        return ""
    if side == SIDE_WITH:
        if w == 1:
            return "Победил с вами"
        if w == 0:
            return "Проиграл с вами"
        return ""
    if side == SIDE_VS:
        if w == 1:
            return "Проиграл против вас"
        if w == 0:
            return "Победил против вас"
        return ""
    return ""


def result_tone(win: Any) -> str:
    """Green = good for the local player, red = bad."""
    try:
        w = int(win)
    except (TypeError, ValueError):
        return "neutral"
    if w == 1:
        return "good"
    if w == 0:
        return "bad"
    return "neutral"


def count_text(entry: dict[str, Any]) -> str:
    """``N вместе · P% · M против · recent`` line (combined across all modes)."""
    m = int(entry.get("m") or 0)
    e = int(entry.get("e") or 0)
    mw = entry.get("mw")
    mw = 0 if mw is None else int(mw)
    ew = int(entry.get("ew") or 0)
    parts: list[str] = []
    if m > 0:
        if mw >= 0:
            parts.append(f"{m} вместе \u00b7 {percent(mw, m)}%")
        else:
            parts.append(f"{m} недавно")
    if e > 0:
        text = f"{e} против"
        if m == 0 and ew >= 0:
            text += f" \u00b7 {percent(ew, e)}%"
        parts.append(text)
    if entry.get("recent") and m > 0 and mw >= 0:
        parts.append("недавно")
    return " \u00b7 ".join(parts)


def hero_kda(last: dict[str, Any] | None) -> tuple[str, str, str]:
    """Return (hero_line, hero, kda) from the last shared match."""
    if not last:
        return "\u2014", "", ""
    hero = str(last.get("hero") or "").strip()
    kda = ""
    try:
        k, d, a = int(last.get("k", -1)), int(last.get("d", -1)), int(last.get("a", -1))
    except (TypeError, ValueError):
        k = d = a = -1
    if k >= 0 and d >= 0 and a >= 0:
        kda = f"{k}/{d}/{a}"
    if hero and kda:
        line = f"{hero} \u00b7 {kda}"
    elif hero:
        line = hero
    elif kda:
        line = kda
    else:
        line = "\u2014"
    return short(line, 32), hero, kda


def when_text(last: dict[str, Any] | None) -> str:
    if not last:
        return ""
    parts: list[str] = []
    mode = str(last.get("mode") or "").strip()
    if mode:
        parts.append(mode)
    date = fmt_time(last.get("time"))
    if date:
        parts.append(date)
    return " \u00b7 ".join(parts)


def entry_view(entry: dict[str, Any], live: dict[str, Any] | None, local_side: str) -> dict[str, Any]:
    """Build the view model of one familiar player row."""
    entry = entry or {}
    live = live or {}
    last = entry.get("last") if isinstance(entry.get("last"), dict) else None

    name = live.get("n") or entry.get("n") or "Неизвестный"
    side = ""
    if live.get("side"):
        side = SIDE_WITH if live.get("side") == local_side else SIDE_VS

    hero_line, hero, kda = hero_kda(last)
    phrase = ""
    tone = "neutral"
    counts = ""
    m = int(entry.get("m") or 0)
    e = int(entry.get("e") or 0)
    mw = entry.get("mw")
    mw = 0 if mw is None else int(mw)
    last_win = last.get("win") if last else None
    last_side = last.get("side") if last else None

    if last and last_win in (0, 1) and last_side in (SIDE_WITH, SIDE_VS):
        phrase = result_phrase(last_win, last_side)
        tone = result_tone(last_win)
        counts = count_text(entry)
    elif entry.get("recent") and m > 0 and mw < 0:
        phrase = "Встречались недавно"
        tone = "neutral"
        counts = count_text(entry) if e > 0 else ""
    elif m + e > 0:
        phrase = "Уже играли раньше"
        tone = "neutral"
        counts = count_text(entry)

    return {
        "id": str(entry.get("id") or ""),
        "name": short(name, 24),
        "full_name": str(name),
        "side": side,
        "hero": hero,
        "kda": kda,
        "hero_line": hero_line,
        "phrase": phrase,
        "tone": tone,
        "counts": counts,
        "when": when_text(last),
        "recent": bool(entry.get("recent")),
        "has_last": bool(last),
        "total": m + e,
        "expandable": (m + e) > 1,
        "link_text": (
            f"Все {m + e} {plural_ru(m + e, 'матч', 'матча', 'матчей')} \u25be"
            if m + e > 1
            else ("1 общий матч" if m + e == 1 else "")
        ),
    }


def visible_views(snapshot: dict[str, Any], visible_entries: Any) -> list[dict[str, Any]]:
    """Combine a Core snapshot with the already filtered (no me/party) entries."""
    players = snapshot.get("players") or []
    live = {str(p.get("id")): p for p in players if isinstance(p, dict)}
    local_side = str(snapshot.get("local_side") or "TeamFriendly")
    return [entry_view(entry, live.get(str(entry.get("id"))), local_side) for entry in visible_entries or []]


def all_player_views(snapshot: dict[str, Any], visible_entries: Any) -> list[dict[str, Any]]:
    """Build card views for every current-match player except the local player and party.

    History entries are merged in by account id; players with no shared matches
    still get a card (``total == 0``) so a note can be written about them.
    Cards are ordered by shared match count descending, then by name.
    """
    players = snapshot.get("players") or []
    me = str(snapshot.get("me") or "")
    live: dict[str, dict[str, Any]] = {}
    for player in players:
        if not isinstance(player, dict):
            continue
        pid = str(player.get("id") or "")
        if pid and pid not in live:
            live[pid] = player

    entries_by_id: dict[str, dict[str, Any]] = {}
    ordered_entries: list[dict[str, Any]] = []
    for entry in visible_entries or []:
        if not isinstance(entry, dict):
            continue
        pid = str(entry.get("id") or "")
        if not pid or pid == me or pid in entries_by_id:
            continue
        entries_by_id[pid] = entry
        ordered_entries.append(entry)

    local_side = str(snapshot.get("local_side") or "TeamFriendly")
    views: list[dict[str, Any]] = []
    seen: set[str] = set()

    def add(entry: dict[str, Any], live_player: dict[str, Any] | None) -> None:
        pid = str(entry.get("id") or "")
        if not pid or pid in seen:
            return
        seen.add(pid)
        view = entry_view(entry, live_player, local_side)
        if view["total"] == 0:
            view["phrase"] = "Общих матчей нет"
            view["tone"] = "neutral"
            view["counts"] = ""
        views.append(view)

    for pid, player in live.items():
        if pid == me or player.get("party"):
            continue
        entry = entries_by_id.get(pid) or {"id": pid, "n": str(player.get("n") or ""), "m": 0, "e": 0}
        add(entry, player)
    for entry in ordered_entries:
        pid = str(entry.get("id") or "")
        if pid in seen:
            continue
        player = live.get(pid)
        if player is not None and (pid == me or player.get("party")):
            continue
        add(entry, player)

    views.sort(
        key=lambda view: (
            -int(view.get("total") or 0),
            str(view.get("full_name") or view.get("name") or "").casefold(),
        )
    )
    return views


# ---- profile card (recent shared matches) ----------------------------------


def profile_counts(data: dict[str, Any]) -> str:
    m = int(data.get("m") or 0)
    e = int(data.get("e") or 0)
    mw = int(data.get("mw") or 0)
    ew = int(data.get("ew") or 0)
    local = int(data.get("local") or 0)
    parts: list[str] = []
    if m:
        parts.append(f"{m} вместе \u00b7 {percent(mw, m)}%")
    if e:
        text = f"{e} против"
        if m == 0:
            text += f" \u00b7 {percent(ew, e)}%"
        parts.append(text)
    if local > 0:
        parts.append(f"{local} недавно")
    return " \u00b7 ".join(parts)


def profile_row(item: dict[str, Any]) -> dict[str, Any]:
    """View model for one shared match row of the profile card."""
    hero = str(item.get("hero") or "").strip() or "Матч"
    try:
        k, d, a = int(item.get("k", -1)), int(item.get("d", -1)), int(item.get("a", -1))
    except (TypeError, ValueError):
        k = d = a = -1
    kda = f"{k}/{d}/{a}" if k >= 0 else ""
    left = short(f"{hero} {kda}".strip(), 34)
    side = SIDE_VS if item.get("side") == SIDE_VS else SIDE_WITH
    side_text = "против" if side == SIDE_VS else "вместе"
    try:
        win = int(item.get("win", -1))
    except (TypeError, ValueError):
        win = -1
    result_text = "Победа" if win == 1 else ("Поражение" if win == 0 else "")
    result_tone = "good" if win == 1 else ("bad" if win == 0 else "neutral")

    mid = str(item.get("mid") or "")
    detail_parts: list[str] = []
    try:
        yk, yd, ya = int(item.get("yk", -1)), int(item.get("yd", -1)), int(item.get("ya", -1))
    except (TypeError, ValueError):
        yk = yd = ya = -1
    you = f"Вы {yk}/{yd}/{ya}" if yk >= 0 else ""
    date = fmt_time(item.get("time"))
    mode = str(item.get("mode") or "").strip()
    detail = f"#{mid}"
    if mode:
        detail += f" \u00b7 {mode}"
    if date:
        detail += f" \u00b7 {date}"
    if you:
        detail += f" \u00b7 {you}"
    detail_parts.append(detail)

    return {
        "mid": mid,
        "url": MATCH_URL + mid,
        "left": left,
        "side": side,
        "side_text": side_text,
        "result_text": result_text,
        "result_tone": result_tone,
        "detail": "".join(detail_parts),
    }
