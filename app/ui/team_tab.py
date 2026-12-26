"""Team stats tab: compact scout-style table for both teams of the match.

Two stacked sections (my team / enemy team, plus an unknown-team section when
needed) with a shared column layout: player, rank, season, last 10, heroes,
parry, headshots and accuracy. Clicking a row expands the detailed hero list,
item builds and recent-match summary for that player.
"""
from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ..present import plural_ru
from . import theme
from .widgets import ElidedLabel, clear_layout

# Column widths. Flexible columns (player / heroes) get their widths from
# TeamStatsPage._sync_column_widths so header and rows always line up.
COL_PLAYER_MIN = 128
COL_RANK = 92
COL_SEASON = 96
COL_LAST10 = 98
COL_HEROES_MIN = 130
COL_PARRY = 56
COL_HS = 58
COL_ACC = 58
COL_GAP = 5
COL_FIXED = COL_RANK + COL_SEASON + COL_LAST10 + COL_PARRY + COL_HS + COL_ACC
COL_COUNT = 8
CARD_MARGINS = 16
SECTION_BORDER = 2
BODY_MARGINS = 12
ROW_MARGINS = 10

COLUMN_TITLES = (
    ("player", "ИГРОК"),
    ("rank", "РАНГ"),
    ("season", "СЕЗОН"),
    ("last10", "ПОСЛ. 10"),
    ("heroes", "ГЕРОИ"),
    ("parry", "ПАРИР."),
    ("hs", "ХЭДШОТЫ"),
    ("acc", "ТОЧНОСТЬ"),
)


def fmt_pct(value: Any) -> str:
    if value is None:
        return "\u2014"
    try:
        return f"{float(value):.1f}%"
    except (TypeError, ValueError):
        return "\u2014"


def fmt_kda(hero: dict[str, Any]) -> str:
    try:
        return f"{float(hero.get('kills') or 0):.1f}/{float(hero.get('deaths') or 0):.1f}/{float(hero.get('assists') or 0):.1f}"
    except (TypeError, ValueError):
        return "\u2014"


def hero_stats_text(hero: dict[str, Any]) -> str:
    games = int(hero.get("games") or 0)
    parts = [
        f"{games} {plural_ru(games, 'игра', 'игры', 'игр')}",
        fmt_pct(hero.get("winrate")),
        f"KDA {fmt_kda(hero)}",
    ]
    if hero.get("accuracy") is not None:
        parts.append(f"точность {fmt_pct(hero.get('accuracy'))}")
    if hero.get("crit") is not None:
        parts.append(f"криты {fmt_pct(hero.get('crit'))}")
    return " \u00b7 ".join(parts)


def items_text(items: list[dict[str, Any]]) -> str:
    names: list[str] = []
    for item in items or []:
        name = str(item.get("name") or "").strip()
        if not name:
            continue
        count = int(item.get("count") or 0)
        names.append(f"{name} \u00d7{count}" if count > 1 else name)
    return ", ".join(names)


def _make_columns() -> QHBoxLayout:
    layout = QHBoxLayout()
    layout.setContentsMargins(ROW_MARGINS, 0, ROW_MARGINS, 0)
    layout.setSpacing(COL_GAP)
    return layout


def build_column_header() -> tuple[QWidget, dict[str, QLabel]]:
    """Header row with column titles; returns (widget, labels by key)."""
    widget = QWidget()
    widget.setObjectName("TeamColumnHeader")
    layout = _make_columns()
    widget.setLayout(layout)
    labels: dict[str, QLabel] = {}
    widths = {
        "rank": COL_RANK,
        "season": COL_SEASON,
        "last10": COL_LAST10,
        "heroes": COL_HEROES_MIN,
        "parry": COL_PARRY,
        "hs": COL_HS,
        "acc": COL_ACC,
    }
    for key, title in COLUMN_TITLES:
        label = QLabel(title)
        label.setObjectName("TeamColTitle")
        if key == "player":
            label.setFixedWidth(COL_PLAYER_MIN)
        elif key == "heroes":
            label.setFixedWidth(COL_HEROES_MIN)
        else:
            label.setFixedWidth(widths[key])
        labels[key] = label
        layout.addWidget(label, 0, Qt.AlignmentFlag.AlignVCenter)
    return widget, labels


def _make_mouse_transparent(widget: QWidget) -> None:
    widget.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
    for child in widget.findChildren(QWidget):
        child.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)


class HeroRow(QWidget):
    """One hero line in the expanded row: name + season stats + item build."""

    def __init__(self, hero: dict[str, Any], items: list[dict[str, Any]] | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.hero = hero
        self.setObjectName("TeamHeroRow")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 1, 0, 1)
        layout.setSpacing(10)

        name = QLabel(str(hero.get("name") or "\u2014"))
        name.setObjectName("TeamHeroName")
        name.setFixedWidth(112)
        name.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        name.setWordWrap(True)
        layout.addWidget(name, 0, Qt.AlignmentFlag.AlignTop)

        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(1)

        stats = QLabel(hero_stats_text(hero))
        stats.setObjectName("TeamHeroStats")
        stats.setWordWrap(True)
        stats.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        right.addWidget(stats)

        self.items_label: QLabel | None = None
        build = items_text(items or [])
        if build:
            self.items_label = QLabel("Сборка: " + build)
            self.items_label.setObjectName("TeamHeroItems")
            self.items_label.setWordWrap(True)
            self.items_label.setToolTip("Самые частые предметы в финальной сборке за последние матчи на этом герое")
            right.addWidget(self.items_label)
        layout.addLayout(right, 1)


class _DetailsFrame(QFrame):
    """Expanded details block; clicks inside it must not collapse the row."""

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt naming
        event.accept()


class TeamStatsRow(QFrame):
    """One player row of the team table (click to expand hero/item details)."""

    def __init__(self, player: dict[str, Any], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.player_id = str(player.get("id") or "")
        self.player_name = str(player.get("name") or "Неизвестный")
        self.side = str(player.get("side") or "")
        self.local = bool(player.get("local"))
        self.party = bool(player.get("party"))
        self.stats: dict[str, Any] | None = None
        self.hero_rows: list[HeroRow] = []
        self._expanded = False

        self.setObjectName("TeamRow")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        root = QVBoxLayout(self)
        root.setContentsMargins(ROW_MARGINS, 6, ROW_MARGINS, 6)
        root.setSpacing(6)

        head = QWidget()
        row = _make_columns()
        row.setContentsMargins(0, 0, 0, 0)
        head.setLayout(row)
        root.addWidget(head)

        # ---- player cell (name + badges + loading/error status) ----
        self._player_cell = QWidget()
        self._player_cell.setFixedWidth(COL_PLAYER_MIN + 20)
        pl = QVBoxLayout(self._player_cell)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.setSpacing(1)
        name_line = QHBoxLayout()
        name_line.setContentsMargins(0, 0, 0, 0)
        name_line.setSpacing(5)
        name = ElidedLabel(self.player_name)
        name.setObjectName("TeamRowName")
        name_line.addWidget(name, 1)
        if self.local:
            badge = QLabel("Вы")
            badge.setObjectName("TeamBadgeLocal")
            name_line.addWidget(badge, 0, Qt.AlignmentFlag.AlignVCenter)
        if self.party:
            badge = QLabel("Пати")
            badge.setObjectName("TeamBadgeParty")
            name_line.addWidget(badge, 0, Qt.AlignmentFlag.AlignVCenter)
        pl.addLayout(name_line)
        self._status_label = QLabel("")
        self._status_label.setObjectName("TeamStatus")
        self._status_label.setWordWrap(True)
        self._status_label.hide()
        pl.addWidget(self._status_label)
        row.addWidget(self._player_cell, 0, Qt.AlignmentFlag.AlignVCenter)

        # ---- rank ----
        self._rank_label = QLabel("\u2014")
        self._rank_label.setObjectName("TeamRank")
        self._rank_label.setFixedWidth(COL_RANK)
        self._rank_label.setToolTip("Ранг в конце последнего рейтингового матча")
        row.addWidget(self._rank_label, 0, Qt.AlignmentFlag.AlignVCenter)

        # ---- season + total games ----
        season_cell = QWidget()
        season_cell.setFixedWidth(COL_SEASON)
        sl = QVBoxLayout(season_cell)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(0)
        self._season_label = QLabel("")
        self._season_label.setObjectName("TeamCell")
        sl.addWidget(self._season_label)
        self._total_label = QLabel("")
        self._total_label.setObjectName("TeamCellMuted")
        sl.addWidget(self._total_label)
        row.addWidget(season_cell, 0, Qt.AlignmentFlag.AlignVCenter)

        # ---- last 10 matches ----
        self._last10_label = QLabel("")
        self._last10_label.setObjectName("TeamCell")
        self._last10_label.setFixedWidth(COL_LAST10)
        row.addWidget(self._last10_label, 0, Qt.AlignmentFlag.AlignVCenter)

        # ---- top hero + expand chevron ----
        self._hero_cell = QWidget()
        self._hero_cell.setFixedWidth(COL_HEROES_MIN + 20)
        hl = QHBoxLayout(self._hero_cell)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(4)
        self._hero_main = QLabel("\u2014")
        self._hero_main.setObjectName("TeamHeroMain")
        hl.addWidget(self._hero_main, 1)
        self._hero_more = QLabel("")
        self._hero_more.setObjectName("TeamHeroMore")
        hl.addWidget(self._hero_more, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(self._hero_cell, 0, Qt.AlignmentFlag.AlignVCenter)

        # ---- recent accuracy columns ----
        self._parry_label = QLabel("\u2014")
        self._parry_label.setObjectName("TeamCell")
        self._parry_label.setFixedWidth(COL_PARRY)
        self._parry_label.setToolTip("Парирование за последние 10 матчей: успешные / (успешные + промахи)")
        row.addWidget(self._parry_label, 0, Qt.AlignmentFlag.AlignVCenter)

        self._hs_label = QLabel("\u2014")
        self._hs_label.setObjectName("TeamCell")
        self._hs_label.setFixedWidth(COL_HS)
        self._hs_label.setToolTip("Хэдшоты за последние 10 матчей: критические попадания по героям / попадания по героям")
        row.addWidget(self._hs_label, 0, Qt.AlignmentFlag.AlignVCenter)

        self._acc_label = QLabel("\u2014")
        self._acc_label.setObjectName("TeamCell")
        self._acc_label.setFixedWidth(COL_ACC)
        self._acc_label.setToolTip("Точность за последние 10 матчей: попадания / все выстрелы")
        row.addWidget(self._acc_label, 0, Qt.AlignmentFlag.AlignVCenter)

        _make_mouse_transparent(head)

        # ---- expandable details ----
        self._content = _DetailsFrame()
        self._content.setObjectName("TeamRowDetails")
        dl = QVBoxLayout(self._content)
        dl.setContentsMargins(10, 8, 10, 8)
        dl.setSpacing(5)

        self._details_title = QLabel("Герои за сезон")
        self._details_title.setObjectName("TeamDetailsTitle")
        dl.addWidget(self._details_title)

        self._heroes_box = QVBoxLayout()
        self._heroes_box.setContentsMargins(0, 0, 0, 0)
        self._heroes_box.setSpacing(4)
        dl.addLayout(self._heroes_box)

        self._heroes_empty_label = QLabel("Нет данных о героях за сезон")
        self._heroes_empty_label.setObjectName("TeamStatus")
        self._heroes_empty_label.hide()
        dl.addWidget(self._heroes_empty_label)

        self._recent_label = QLabel("")
        self._recent_label.setObjectName("TeamRecent")
        self._recent_label.setWordWrap(True)
        self._recent_label.setToolTip(
            "Парирование = успешные парирования / (успешные + промахи).\n"
            "Хэдшоты = критические попадания по героям / попадания по героям.\n"
            "Точность = попадания / все выстрелы.\n"
            "Считается по метаданным последних матчей."
        )
        dl.addWidget(self._recent_label)

        self._content.hide()
        root.addWidget(self._content)

        self.set_loading()

    # ---- states -------------------------------------------------------------

    def _clear_values(self) -> None:
        self._rank_label.setText("\u2014")
        self._season_label.setText("")
        self._total_label.setText("")
        self._last10_label.setText("")
        self._hero_main.setText("\u2014")
        self._hero_more.setText("")
        self._parry_label.setText("\u2014")
        self._hs_label.setText("\u2014")
        self._acc_label.setText("\u2014")
        self._set_expanded(False)

    def set_loading(self) -> None:
        self.stats = None
        self._clear_values()
        self._status_label.setText("Загружаем статистику\u2026")
        self._status_label.show()
        self._content.hide()

    def set_error(self, text: str) -> None:
        self.stats = None
        self._clear_values()
        self._status_label.setText(text or "Статистика недоступна")
        self._status_label.show()
        self._content.hide()

    def set_result(self, stats: dict[str, Any]) -> None:
        self.stats = stats
        self._status_label.hide()

        rank = stats.get("rank") if isinstance(stats.get("rank"), dict) else {}
        self._rank_label.setText(str(rank.get("label") or "\u2014"))

        season = stats.get("season") if isinstance(stats.get("season"), dict) else {}
        games = int(season.get("games") or 0)
        if games:
            self._season_label.setText(
                f"{games} {plural_ru(games, 'игра', 'игры', 'игр')} \u00b7 {fmt_pct(season.get('winrate'))}"
            )
        else:
            self._season_label.setText("нет матчей")
        season_name = str(stats.get("season_name") or "")
        self._season_label.setToolTip(
            f"{season_name}: рейтинговые и обычные матчи с начала сезона" if season_name else "Матчи с начала сезона"
        )
        self._total_label.setText(f"Всего {int(stats.get('total_games') or 0)}")
        self._total_label.setToolTip("Всего матчей в истории игрока")

        last10 = stats.get("last10") if isinstance(stats.get("last10"), dict) else {}
        last_games = int(last10.get("games") or 0)
        if last_games:
            wins = int(last10.get("wins") or 0)
            losses = int(last10.get("losses") or 0)
            self._last10_label.setText(f"{wins}\u2013{losses} \u00b7 {fmt_pct(last10.get('winrate'))}")
            results = last10.get("results") or []
            seq = " ".join(
                "П" if r == 1 else ("Н" if r == 0 else ("?" if r == -1 else "?")) for r in results
            )
            self._last10_label.setToolTip(
                f"Последние {last_games} матчей, от новых к старым: {seq}" if seq else "Последние матчи"
            )
        else:
            self._last10_label.setText("\u2014")
            self._last10_label.setToolTip("Нет данных о последних матчах")

        self._populate_recent(stats)
        self._populate_details(stats)
        self._update_hero_cell(stats)
        self._set_expanded(False)

    # ---- content ------------------------------------------------------------

    def _hero_list(self, stats: dict[str, Any]) -> list[dict[str, Any]]:
        recent = stats.get("recent") if isinstance(stats.get("recent"), dict) else {}
        items_by_hero: dict[str, list[dict[str, Any]]] = {}
        for row in recent.get("items") or []:
            if isinstance(row, dict):
                items_by_hero[str(row.get("hero_id") or "")] = list(row.get("items") or [])

        heroes = [h for h in (stats.get("heroes") or []) if isinstance(h, dict)]
        resolved: list[tuple[dict[str, Any], list[dict[str, Any]]]] = []
        seen: set[str] = set()
        for hero in heroes:
            hid = str(hero.get("id") or "")
            seen.add(hid)
            resolved.append((hero, items_by_hero.get(hid) or []))

        # Heroes that only appear in recent item builds (e.g. hero-stats failed).
        for row in recent.get("items") or []:
            if not isinstance(row, dict):
                continue
            hid = str(row.get("hero_id") or "")
            if hid in seen:
                continue
            seen.add(hid)
            resolved.append((
                {
                    "id": hid,
                    "name": str(row.get("hero_name") or f"Герой #{hid}"),
                    "games": 0,
                    "winrate": None,
                    "kills": 0,
                    "deaths": 0,
                    "assists": 0,
                },
                list(row.get("items") or []),
            ))
        return [{"hero": hero, "items": items} for hero, items in resolved]

    def _update_hero_cell(self, stats: dict[str, Any]) -> None:
        heroes = [h for h in (stats.get("heroes") or []) if isinstance(h, dict)]
        if heroes:
            top = heroes[0]
            name = str(top.get("name") or f"Герой #{top.get('id')}")
            winrate = top.get("winrate")
            self._hero_main.setText(f"{name} {fmt_pct(winrate)}" if winrate is not None else name)
            self._hero_main.setToolTip(
                "\n".join(
                    f"{h.get('name')}: {int(h.get('games') or 0)} {plural_ru(int(h.get('games') or 0), 'игра', 'игры', 'игр')}, "
                    f"{fmt_pct(h.get('winrate'))}"
                    for h in heroes
                )
            )
            extra = f"+{len(heroes) - 1} " if len(heroes) > 1 else ""
        else:
            self._hero_main.setText("\u2014")
            self._hero_main.setToolTip("Нет данных о героях за сезон")
            extra = ""
        arrow = "\u25b4" if self._expanded else "\u25be"
        self._hero_more.setText(extra + arrow)

    def _populate_details(self, stats: dict[str, Any]) -> None:
        clear_layout(self._heroes_box)
        self.hero_rows = []
        resolved = self._hero_list(stats)
        for entry in resolved:
            row = HeroRow(entry["hero"], entry["items"])
            self.hero_rows.append(row)
            self._heroes_box.addWidget(row)
        self._heroes_empty_label.setVisible(not self.hero_rows)
        count = len(resolved)
        self._details_title.setText(
            f"Герои за сезон ({count})" if count else "Герои за сезон"
        )

    def _populate_recent(self, stats: dict[str, Any]) -> None:
        recent = stats.get("recent") if isinstance(stats.get("recent"), dict) else {}
        matches = int(recent.get("matches") or 0)
        parry = recent.get("parry") if isinstance(recent.get("parry"), dict) else {}
        headshot = recent.get("headshot") if isinstance(recent.get("headshot"), dict) else {}
        accuracy = recent.get("accuracy") if isinstance(recent.get("accuracy"), dict) else {}

        parry_pct = parry.get("pct")
        hs_pct = headshot.get("pct")
        acc_pct = accuracy.get("pct")
        self._parry_label.setText(fmt_pct(parry_pct))
        self._hs_label.setText(fmt_pct(hs_pct))
        self._acc_label.setText(fmt_pct(acc_pct))

        parts: list[str] = []
        if parry_pct is not None:
            total = int(parry.get("success") or 0) + int(parry.get("miss") or 0)
            parts.append(
                f"Парирование: {fmt_pct(parry_pct)} "
                f"({int(parry.get('success') or 0)}/{total})"
            )
        if hs_pct is not None:
            parts.append(f"Хэдшоты: {fmt_pct(hs_pct)}")
        if acc_pct is not None:
            parts.append(f"Точность: {fmt_pct(acc_pct)}")

        if matches and parts:
            prefix = f"За {matches} {plural_ru(matches, 'матч', 'матча', 'матчей')}: "
            self._recent_label.setText(prefix + " \u00b7 ".join(parts))
        else:
            self._recent_label.setText("Парирование и хэдшоты: нет данных за последние матчи")

    # ---- expand / collapse --------------------------------------------------

    def _set_expanded(self, value: bool) -> None:
        self._expanded = bool(value)
        self._content.setVisible(self._expanded)
        self._update_hero_arrow()

    def _update_hero_arrow(self) -> None:
        if self.stats is None:
            return
        arrow = "\u25b4" if self._expanded else "\u25be"
        text = self._hero_more.text()
        base = text.rstrip("\u25b4\u25be ").strip()
        self._hero_more.setText((base + " " if base else "") + arrow)

    def toggle_expanded(self) -> None:
        if self.stats is None:
            return
        self._set_expanded(not self._expanded)

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt naming
        if event.button() == Qt.MouseButton.LeftButton:
            self.toggle_expanded()
            event.accept()
            return
        super().mousePressEvent(event)


class TeamStatsPage(QWidget):
    """Scrollable scout-style table with two team sections."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.cards: dict[str, TeamStatsRow] = {}
        self._column_layouts: dict[str, QVBoxLayout] = {}
        self._column_empty: dict[str, QLabel] = {}
        self._column_count: dict[str, QLabel] = {}
        self._sections: dict[str, QFrame] = {}
        self._header_flex: dict[str, tuple[QLabel, QLabel]] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._empty_label = QLabel("")
        self._empty_label.setObjectName("SubTitle")
        self._empty_label.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self._empty_label.setWordWrap(True)
        self._empty_label.setContentsMargins(40, 40, 40, 40)
        root.addWidget(self._empty_label, 1)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        container = QWidget()
        self._cards_layout = QVBoxLayout(container)
        self._cards_layout.setContentsMargins(CARD_MARGINS, 10, CARD_MARGINS, 20)
        self._cards_layout.setSpacing(12)
        self._cards_layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        for side in ("with", "vs", ""):
            section, rows_layout, count_label, empty_label = self._build_section(side)
            self._sections[side] = section
            self._column_layouts[side] = rows_layout
            self._column_count[side] = count_label
            self._column_empty[side] = empty_label
            if side == "":
                self._unknown_widget = section
                section.hide()
            self._cards_layout.addWidget(section)
        self._cards_layout.addStretch(1)

        self.scroll.setWidget(container)
        root.addWidget(self.scroll, 1)
        self.show_waiting("Ожидание матча")

    def _build_section(self, side: str) -> tuple[QFrame, QVBoxLayout, QLabel, QLabel]:
        color, title, title_style, empty_text = {
            "with": (theme.GREEN, "МОЯ КОМАНДА", "ColTitleWith", "В вашей команде нет игроков"),
            "vs": (theme.RED, "ВРАЖЕСКАЯ КОМАНДА", "ColTitleVs", "В команде противника нет игроков"),
            "": (theme.DIM, "КОМАНДА НЕИЗВЕСТНА", "ColTitleUnknown", "Игроков с неизвестной командой нет"),
        }[side]

        section = QFrame()
        section.setObjectName("TeamSection")
        section.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        outer = QVBoxLayout(section)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        header = QFrame()
        header.setObjectName("TeamSectionHeader")
        hl = QHBoxLayout(header)
        hl.setContentsMargins(12, 8, 12, 8)
        hl.setSpacing(7)
        accent = QFrame()
        accent.setFixedSize(3, 14)
        accent.setStyleSheet(
            f"background-color: {color}; border: none; border-radius: 1px;"
        )
        hl.addWidget(accent, 0, Qt.AlignmentFlag.AlignVCenter)
        label = QLabel(title)
        label.setObjectName(title_style)
        hl.addWidget(label, 0, Qt.AlignmentFlag.AlignVCenter)
        count = QLabel("")
        count.setObjectName("ColCount")
        hl.addWidget(count, 0, Qt.AlignmentFlag.AlignVCenter)
        hl.addStretch(1)
        outer.addWidget(header)

        body = QWidget()
        bl = QVBoxLayout(body)
        bl.setContentsMargins(BODY_MARGINS, 8, BODY_MARGINS, 10)
        bl.setSpacing(5)

        header_row, header_labels = build_column_header()
        self._header_flex[side] = (header_labels["player"], header_labels["heroes"])
        bl.addWidget(header_row)

        cards_layout = QVBoxLayout()
        cards_layout.setContentsMargins(0, 0, 0, 0)
        cards_layout.setSpacing(5)
        bl.addLayout(cards_layout)

        empty = QLabel(empty_text)
        empty.setObjectName("ColEmpty")
        empty.setWordWrap(True)
        empty.setContentsMargins(2, 4, 2, 4)
        bl.addWidget(empty)

        outer.addWidget(body)
        return section, cards_layout, count, empty

    def show_waiting(self, text: str) -> None:
        self._empty_label.setText(text)
        self._empty_label.show()
        self.scroll.hide()

    def set_players(self, players: list[dict[str, Any]], local_side: str = "TeamFriendly") -> None:
        """Rebuild the rows for the current roster (including me and party)."""
        for layout in self._column_layouts.values():
            clear_layout(layout)
        self.cards = {}

        if not players:
            self.show_waiting("Ожидание матча \u2014 статистика появится, когда датчик увидит состав.")
            return

        self._empty_label.hide()
        self.scroll.show()

        grouped: dict[str, list[dict[str, Any]]] = {"with": [], "vs": [], "": []}
        for raw in players:
            if not isinstance(raw, dict):
                continue
            pid = str(raw.get("id") or "")
            if not pid:
                continue
            side = str(raw.get("side") or "")
            if raw.get("local"):
                side = local_side
            if side == local_side:
                bucket = "with"
            elif side in ("TeamFriendly", "TeamEnemy"):
                bucket = "vs"
            else:
                bucket = ""
            grouped[bucket].append({
                "id": pid,
                "name": str(raw.get("n") or raw.get("name") or "Неизвестный"),
                "side": bucket,
                "local": bool(raw.get("local")),
                "party": bool(raw.get("party")),
            })

        def order(player: dict[str, Any]) -> tuple[int, str]:
            return (
                0 if player.get("local") else (1 if player.get("party") else 2),
                str(player.get("name") or "").casefold(),
            )

        for side, side_players in grouped.items():
            side_players.sort(key=order)
            layout = self._column_layouts[side]
            for player in side_players:
                row = TeamStatsRow(player)
                self.cards[player["id"]] = row
                layout.addWidget(row)
            self._column_count[side].setText(f"\u00b7 {len(side_players)}")
            self._column_empty[side].setVisible(not side_players)
            self._sections[side].setVisible(side != "" or bool(side_players))
        self._sync_column_widths()

    def _sync_column_widths(self) -> None:
        view_w = self.scroll.viewport().width()
        if view_w <= 0:
            view_w = 980
        columns_w = (
            view_w
            - CARD_MARGINS * 2
            - SECTION_BORDER
            - BODY_MARGINS * 2
            - ROW_MARGINS * 2
        )
        spaces = (COL_COUNT - 1) * COL_GAP
        flex = max(COL_PLAYER_MIN + COL_HEROES_MIN, columns_w - COL_FIXED - spaces)
        player_w = int(round(flex * 0.48))
        heroes_w = flex - player_w
        for side, (player_hdr, heroes_hdr) in self._header_flex.items():
            player_hdr.setFixedWidth(player_w)
            heroes_hdr.setFixedWidth(heroes_w)
        for row in self.cards.values():
            row._player_cell.setFixedWidth(player_w)
            row._hero_cell.setFixedWidth(heroes_w)

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt naming
        super().resizeEvent(event)
        self._sync_column_widths()

    def showEvent(self, event) -> None:  # noqa: N802 - Qt naming
        super().showEvent(event)
        self._sync_column_widths()
