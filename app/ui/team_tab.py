"""Team stats tab: two columns (my team / enemy team) with per-player stats."""
from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ..present import plural_ru
from . import theme
from .widgets import ElidedLabel, clear_layout, make_dot

TEAM_HEROES_PREVIEW = 4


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


class HeroRow(QWidget):
    """One hero line: name + season stats, optionally followed by item build."""

    def __init__(self, hero: dict[str, Any], items: list[dict[str, Any]] | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.hero = hero
        self.setObjectName("TeamHeroRow")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(1)

        top = QHBoxLayout()
        top.setSpacing(8)
        name = ElidedLabel(str(hero.get("name") or "\u2014"))
        name.setObjectName("TeamHeroName")
        top.addWidget(name, 0)
        stats = QLabel(hero_stats_text(hero))
        stats.setObjectName("TeamHeroStats")
        stats.setWordWrap(True)
        stats.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        top.addWidget(stats, 1)
        layout.addLayout(top)

        self.items_label: QLabel | None = None
        build = items_text(items or [])
        if build:
            self.items_label = QLabel("Сборка: " + build)
            self.items_label.setObjectName("TeamHeroItems")
            self.items_label.setWordWrap(True)
            self.items_label.setToolTip("Самые частые предметы в финальной сборке за последние матчи на этом герое")
            layout.addWidget(self.items_label)


class TeamStatsCard(QFrame):
    """One player card of the team stats tab."""

    def __init__(self, player: dict[str, Any], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.player_id = str(player.get("id") or "")
        self.player_name = str(player.get("name") or "Неизвестный")
        self.side = str(player.get("side") or "")
        self.local = bool(player.get("local"))
        self.party = bool(player.get("party"))
        self.stats: dict[str, Any] | None = None
        self.hero_rows: list[HeroRow] = []
        self._heroes_expanded = False

        self.setObjectName("TeamCard")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        header = QWidget()
        root = QHBoxLayout(header)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        outer.addWidget(header)

        accent = QFrame()
        accent.setFixedWidth(3)
        accent.setStyleSheet(
            f"background-color: {theme.SIDE_COLOR.get(self.side, theme.DIM)}; border: none; border-radius: 1px;"
        )
        root.addWidget(accent)

        body = QVBoxLayout()
        body.setContentsMargins(13, 10, 14, 11)
        body.setSpacing(4)
        root.addLayout(body, 1)

        line1 = QHBoxLayout()
        line1.setSpacing(7)
        dot = make_dot(theme.SIDE_COLOR.get(self.side, theme.DIM), 8)
        dot_box = QVBoxLayout()
        dot_box.setContentsMargins(0, 5, 0, 0)
        dot_box.addWidget(dot)
        line1.addLayout(dot_box)
        name = ElidedLabel(self.player_name)
        name.setObjectName("TeamCardName")
        line1.addWidget(name, 1)
        if self.local:
            badge = QLabel("Вы")
            badge.setObjectName("TeamBadgeLocal")
            line1.addWidget(badge, 0)
        if self.party:
            badge = QLabel("Пати")
            badge.setObjectName("TeamBadgeParty")
            line1.addWidget(badge, 0)
        self._rank_label = QLabel("\u2014")
        self._rank_label.setObjectName("TeamRank")
        self._rank_label.setToolTip("Ранг в конце последнего рейтингового матча")
        line1.addWidget(self._rank_label, 0)
        body.addLayout(line1)

        self._season_label = QLabel("")
        self._season_label.setObjectName("TeamStat")
        self._season_label.setWordWrap(True)
        body.addWidget(self._season_label)

        self._last10_label = QLabel("")
        self._last10_label.setObjectName("TeamStat")
        self._last10_label.setWordWrap(True)
        body.addWidget(self._last10_label)

        self._total_label = QLabel("")
        self._total_label.setObjectName("TeamStatMuted")
        body.addWidget(self._total_label)

        self._status_label = QLabel("")
        self._status_label.setObjectName("TeamStatus")
        self._status_label.setWordWrap(True)
        body.addWidget(self._status_label)

        self._content = QWidget()
        content_layout = QVBoxLayout(self._content)
        content_layout.setContentsMargins(0, 4, 0, 0)
        content_layout.setSpacing(5)

        self._heroes_title = QLabel("Герои за сезон")
        self._heroes_title.setObjectName("TeamSectionTitle")
        content_layout.addWidget(self._heroes_title)

        self._heroes_box = QVBoxLayout()
        self._heroes_box.setContentsMargins(0, 0, 0, 0)
        self._heroes_box.setSpacing(5)
        content_layout.addLayout(self._heroes_box)

        self._more_btn = QPushButton("")
        self._more_btn.setObjectName("TeamMoreButton")
        self._more_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._more_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._more_btn.clicked.connect(self._toggle_heroes)
        self._more_btn.hide()
        content_layout.addWidget(self._more_btn, 0, Qt.AlignmentFlag.AlignLeft)

        self._recent_label = QLabel("")
        self._recent_label.setObjectName("TeamRecent")
        self._recent_label.setWordWrap(True)
        content_layout.addWidget(self._recent_label)

        body.addWidget(self._content)
        self._content.hide()
        self.set_loading()

    # ---- states -------------------------------------------------------------

    def set_loading(self) -> None:
        self.stats = None
        self._rank_label.setText("\u2014")
        self._season_label.setText("")
        self._last10_label.setText("")
        self._total_label.setText("")
        self._status_label.setText("Загружаем статистику\u2026")
        self._status_label.show()
        self._content.hide()

    def set_error(self, text: str) -> None:
        self.stats = None
        self._rank_label.setText("\u2014")
        self._season_label.setText("")
        self._last10_label.setText("")
        self._total_label.setText("")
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
            text = (
                f"Сезон: {games} {plural_ru(games, 'игра', 'игры', 'игр')} \u00b7 "
                f"{fmt_pct(season.get('winrate'))}"
            )
        else:
            text = "Сезон: нет матчей"
        self._season_label.setText(text)
        season_name = str(stats.get("season_name") or "")
        self._season_label.setToolTip(
            f"{season_name}: рейтинговые и обычные матчи с начала сезона" if season_name else "Матчи с начала сезона"
        )

        last10 = stats.get("last10") if isinstance(stats.get("last10"), dict) else {}
        last_games = int(last10.get("games") or 0)
        if last_games:
            wins = int(last10.get("wins") or 0)
            losses = int(last10.get("losses") or 0)
            text = f"Последние {last_games}: {wins}\u2013{losses} ({fmt_pct(last10.get('winrate'))})"
            results = last10.get("results") or []
            seq = " ".join("П" if r == 1 else ("Н" if r == 0 else "?") for r in results)
            self._last10_label.setToolTip(f"От новых к старым: {seq}" if seq else "")
        else:
            text = "Последние матчи: нет данных"
            self._last10_label.setToolTip("")
        self._last10_label.setText(text)

        total = int(stats.get("total_games") or 0)
        self._total_label.setText(f"Всего игр: {total}")

        self._populate_heroes(stats)
        self._populate_recent(stats)
        self._content.show()

    # ---- content ------------------------------------------------------------

    def _populate_heroes(self, stats: dict[str, Any]) -> None:
        clear_layout(self._heroes_box)
        self.hero_rows = []
        self._heroes_expanded = False

        recent = stats.get("recent") if isinstance(stats.get("recent"), dict) else {}
        items_by_hero: dict[str, list[dict[str, Any]]] = {}
        for row in recent.get("items") or []:
            if isinstance(row, dict):
                items_by_hero[str(row.get("hero_id") or "")] = list(row.get("items") or [])

        heroes = [h for h in (stats.get("heroes") or []) if isinstance(h, dict)]
        seen: set[str] = set()
        for hero in heroes:
            hid = str(hero.get("id") or "")
            seen.add(hid)
            row = HeroRow(hero, items_by_hero.get(hid))
            self.hero_rows.append(row)
            self._heroes_box.addWidget(row)

        # Heroes that only appear in the recent item builds (e.g. hero-stats failed).
        for row in recent.get("items") or []:
            if not isinstance(row, dict):
                continue
            hid = str(row.get("hero_id") or "")
            if hid in seen:
                continue
            hero = {
                "id": hid,
                "name": str(row.get("hero_name") or f"Герой #{hid}"),
                "games": 0,
                "winrate": None,
                "kills": 0,
                "deaths": 0,
                "assists": 0,
            }
            widget = HeroRow(hero, list(row.get("items") or []))
            self.hero_rows.append(widget)
            self._heroes_box.addWidget(widget)

        if not self.hero_rows:
            empty = QLabel("Нет данных о героях за сезон")
            empty.setObjectName("TeamStatus")
            self._heroes_box.addWidget(empty)
            self._more_btn.hide()
            return

        self._apply_heroes_visibility()

    def _apply_heroes_visibility(self) -> None:
        total = len(self.hero_rows)
        for index, row in enumerate(self.hero_rows):
            row.setVisible(self._heroes_expanded or index < TEAM_HEROES_PREVIEW)
        if total > TEAM_HEROES_PREVIEW:
            self._more_btn.show()
            if self._heroes_expanded:
                self._more_btn.setText(f"Свернуть \u25b4")
            else:
                self._more_btn.setText(f"Все герои ({total}) \u25be")
        else:
            self._more_btn.hide()

    def _toggle_heroes(self) -> None:
        self._heroes_expanded = not self._heroes_expanded
        self._apply_heroes_visibility()

    def _populate_recent(self, stats: dict[str, Any]) -> None:
        recent = stats.get("recent") if isinstance(stats.get("recent"), dict) else {}
        matches = int(recent.get("matches") or 0)
        parry = recent.get("parry") if isinstance(recent.get("parry"), dict) else {}
        headshot = recent.get("headshot") if isinstance(recent.get("headshot"), dict) else {}
        accuracy = recent.get("accuracy") if isinstance(recent.get("accuracy"), dict) else {}

        parts: list[str] = []
        if parry.get("pct") is not None:
            total = int(parry.get("success") or 0) + int(parry.get("miss") or 0)
            parts.append(
                f"Парирование: {fmt_pct(parry.get('pct'))} "
                f"({int(parry.get('success') or 0)}/{total})"
            )
        if headshot.get("pct") is not None:
            parts.append(f"Хэдшоты: {fmt_pct(headshot.get('pct'))}")
        if accuracy.get("pct") is not None:
            parts.append(f"Точность: {fmt_pct(accuracy.get('pct'))}")

        if matches and parts:
            prefix = f"За {matches} {plural_ru(matches, 'матч', 'матча', 'матчей')}: "
            self._recent_label.setText(prefix + " \u00b7 ".join(parts))
        else:
            self._recent_label.setText("Парирование и хэдшоты: нет данных за последние матчи")
        self._recent_label.setToolTip(
            "Парирование = успешные парирования / (успешные + промахи).\n"
            "Хэдшоты = критические попадания по героям / попадания по героям.\n"
            "Точность = попадания / все выстрелы.\n"
            "Считается по метаданным последних матчей."
        )


class TeamStatsPage(QWidget):
    """Scrollable two-column team stats view (my team / enemy team)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.cards: dict[str, TeamStatsCard] = {}
        self._column_layouts: dict[str, QVBoxLayout] = {}
        self._column_empty: dict[str, QLabel] = {}
        self._column_count: dict[str, QLabel] = {}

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
        self._cards_layout.setContentsMargins(20, 12, 20, 20)
        self._cards_layout.setSpacing(10)
        self._cards_layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        columns = QHBoxLayout()
        columns.setContentsMargins(0, 0, 0, 0)
        columns.setSpacing(12)
        for side in ("with", "vs"):
            widget, cards_layout, count_label, empty_label = self._build_column(side)
            self._column_layouts[side] = cards_layout
            self._column_empty[side] = empty_label
            self._column_count[side] = count_label
            columns.addWidget(widget, 1)
        self._cards_layout.addLayout(columns)

        unknown, unknown_layout, unknown_count, unknown_empty = self._build_column("")
        self._unknown_widget = unknown
        self._column_layouts[""] = unknown_layout
        self._column_empty[""] = unknown_empty
        self._column_count[""] = unknown_count
        self._unknown_widget.hide()
        self._cards_layout.addWidget(self._unknown_widget)
        self._cards_layout.addStretch(1)

        self.scroll.setWidget(container)
        root.addWidget(self.scroll, 1)
        self.show_waiting("Ожидание матча")

    def _build_column(self, side: str) -> tuple[QWidget, QVBoxLayout, QLabel, QLabel]:
        color, title, title_style, empty_text = {
            "with": (theme.GREEN, "МОЯ КОМАНДА", "ColTitleWith", "В вашей команде нет игроков"),
            "vs": (theme.RED, "ВРАЖЕСКАЯ КОМАНДА", "ColTitleVs", "В команде противника нет игроков"),
            "": (theme.DIM, "КОМАНДА НЕИЗВЕСТНА", "ColTitleUnknown", "Игроков с неизвестной командой нет"),
        }[side]

        widget = QWidget()
        widget.setObjectName("Column")
        widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        header = QWidget()
        header.setObjectName("ColumnHeader")
        row = QHBoxLayout(header)
        row.setContentsMargins(2, 0, 2, 2)
        row.setSpacing(6)
        row.addWidget(make_dot(color, 7), 0, Qt.AlignmentFlag.AlignVCenter)
        label = QLabel(title)
        label.setObjectName(title_style)
        row.addWidget(label, 0, Qt.AlignmentFlag.AlignVCenter)
        count = QLabel("")
        count.setObjectName("ColCount")
        row.addWidget(count, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addStretch(1)
        layout.addWidget(header)

        cards_layout = QVBoxLayout()
        cards_layout.setContentsMargins(0, 0, 0, 0)
        cards_layout.setSpacing(8)
        layout.addLayout(cards_layout)

        empty = QLabel(empty_text)
        empty.setObjectName("ColEmpty")
        empty.setWordWrap(True)
        empty.setContentsMargins(2, 4, 2, 0)
        layout.addWidget(empty)

        layout.addStretch(1)
        return widget, cards_layout, count, empty

    def show_waiting(self, text: str) -> None:
        self._empty_label.setText(text)
        self._empty_label.show()
        self.scroll.hide()

    def set_players(self, players: list[dict[str, Any]], local_side: str = "TeamFriendly") -> None:
        """Rebuild the cards for the current roster (including me and party)."""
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

        def order(player: dict[str, Any]) -> tuple[int, int, str]:
            return (
                0 if player.get("local") else (1 if player.get("party") else 2),
                str(player.get("name") or "").casefold(),
                0,
            )

        for side, side_players in grouped.items():
            side_players.sort(key=order)
            layout = self._column_layouts[side]
            for player in side_players:
                card = TeamStatsCard(player)
                self.cards[player["id"]] = card
                layout.addWidget(card)
            self._column_count[side].setText(f"\u00b7 {len(side_players)}")
            self._column_empty[side].setVisible(not side_players)
        self._unknown_widget.setVisible(bool(grouped[""]))
