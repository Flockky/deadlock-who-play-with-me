"""Main window: a separate desktop window that shows familiar players of the current match."""
from __future__ import annotations

from typing import Any

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .. import config, present, sensor_install, settings as settings_store
from ..core import Core, visible_entries
from ..notes import NotesStore
from . import theme
from .note_dialog import NoteDialog
from .team_tab import TeamStatsPage
from .widgets import MatchListWidget, PlayerCard, clear_layout, make_dot, repolish

PAGE_WAITING = 0
PAGE_LOADING = 1
PAGE_ERROR = 2
PAGE_EMPTY = 3
PAGE_RESULTS = 4

STEPS = (
    "Нажмите «Установить датчик в Deadlock» — приложение само положит датчик в игру и настроит gameinfo.gi (Deadlock должен быть закрыт).",
    "Запустите Deadlock. В матче откройте табло (Tab). Датчик прочитает имена, account id и команду игроков.",
    "Приложение покажет всех игроков матча по убыванию числа общих игр с вами; кнопка «Заметка» сохранит заметку об игроке локально, и она появится при следующей встрече. На вкладке «Моя команда» — статистика обеих команд: ранг, винрейт, герои, сборки, парирование и хэдшоты.",
)

DEMO_NOTES = (
    ("100000003", "AllyOne", "Токсичный в чате, но хорошо играет на Seven."),
    ("100000011", "EnemyFive", "Постоянно берёт Bebop и часто фидит — играйте осторожнее."),
)


def centered_wrapped(label: QLabel, width: int) -> QWidget:
    """Centre a word-wrapped label in a row.

    Wrapped labels lose height-for-width when added to a layout with an alignment
    flag, so the label sits in its own stretch row instead.
    """
    label.setWordWrap(True)
    label.setFixedWidth(width)
    label.setAlignment(Qt.AlignmentFlag.AlignHCenter)
    box = QWidget()
    row = QHBoxLayout(box)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(0)
    row.addStretch(1)
    row.addWidget(label, 0)
    row.addStretch(1)
    return box


class CoreSignals(QObject):
    """Carries Core notifications from worker threads to the Qt main thread."""

    changed = Signal()
    details_ready = Signal(str, object, object)
    team_ready = Signal(str, object, object)


class MainWindow(QMainWindow):
    def __init__(
        self,
        core: Core,
        server: Any = None,
        demo: bool = False,
        parent: QWidget | None = None,
        notes: NotesStore | None = None,
    ) -> None:
        super().__init__(parent)
        self.core = core
        self.server = server
        self.demo = demo
        if notes is not None:
            self.notes = notes
        else:
            # In-memory by default (tests, --demo); the real app passes a
            # persistent NotesStore(config.data_dir() / "notes.json").
            self.notes = NotesStore(None)
            if demo:
                for pid, name, text in DEMO_NOTES:
                    self.notes.set_note(pid, text, name)
        self._closing = False
        self._last_key: Any = None
        self._views: list[dict[str, Any]] = []
        self._snap: dict[str, Any] = {}
        self._settings = settings_store.load()
        # Inline per-player match lists: expanded ids, loaded profiles and
        # the currently visible cards.
        self._expanded: set[str] = set()
        self._details_cache: dict[str, dict[str, Any]] = {}
        self._details_loading: set[str] = set()
        self._cards: dict[str, PlayerCard] = {}

        # Team stats tab: active tab, per-player loaded summaries, loading/error
        # sets and the roster key that triggers a rebuild on a new match.
        self._active_tab = "familiar"
        self._team_stats: dict[str, dict[str, Any]] = {}
        self._team_loading: set[str] = set()
        self._team_errors: dict[str, str] = {}
        self._team_roster_key: Any = None

        self.setWindowTitle("Deadlock Teammates")
        # Two side-by-side team columns need a bit more horizontal room than
        # the old single-column list.
        self.resize(980, 820)
        self.setMinimumSize(880, 500)

        self._signals = CoreSignals(self)
        self._signals.changed.connect(self._on_changed)
        self._signals.details_ready.connect(self._on_details_ready)
        self._signals.team_ready.connect(self._on_team_ready)
        self.core.add_listener(self._emit_changed)

        self._build_ui()

        geo = settings_store.geometry_bytes(self._settings)
        if geo:
            self.restoreGeometry(geo)
            # A geometry saved by the old single-column layout may be narrower
            # than the new minimum; grow it instead of squeezing the columns.
            width = max(self.width(), self.minimumWidth())
            height = max(self.height(), self.minimumHeight())
            if (width, height) != (self.width(), self.height()):
                self.resize(width, height)
        if self._settings.get("always_on_top"):
            self.pin_btn.setChecked(True)

        self.refresh()

        self._timer = QTimer(self)
        self._timer.setInterval(500)
        self._timer.timeout.connect(self._on_timer)
        self._timer.start()

    # ---- construction -------------------------------------------------------

    def _build_ui(self) -> None:
        central = QWidget()
        central.setObjectName("Root")
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        root.addWidget(self._build_header())
        root.addWidget(self._build_strip())
        root.addWidget(self._build_tabs())

        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_waiting_page())
        self.stack.addWidget(self._build_loading_page())
        self.stack.addWidget(self._build_error_page())
        self.stack.addWidget(self._build_empty_page())
        self.stack.addWidget(self._build_results_page())

        # Two independent tabs: the familiar-players history and the team stats
        # tab. The team tab has its own state and never touches the history cards.
        self.team_page = TeamStatsPage()
        self.tab_stack = QStackedWidget()
        self.tab_stack.addWidget(self.stack)
        self.tab_stack.addWidget(self.team_page)
        root.addWidget(self.tab_stack, 1)

        root.addWidget(self._build_footer())

    def _build_header(self) -> QWidget:
        header = QFrame()
        header.setObjectName("Header")
        header.setFixedHeight(58)
        row = QHBoxLayout(header)
        row.setContentsMargins(20, 0, 16, 0)
        row.setSpacing(10)

        dot = make_dot(theme.ACCENT, 8)
        row.addWidget(dot, 0, Qt.AlignmentFlag.AlignVCenter)

        title = QLabel("WHO DID I PLAY WITH")
        title.setObjectName("Title")
        font = QFont(title.font())
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.2)
        title.setFont(font)
        row.addWidget(title, 0, Qt.AlignmentFlag.AlignVCenter)

        self.count_badge = QLabel("")
        self.count_badge.setObjectName("CountBadge")
        row.addWidget(self.count_badge, 0, Qt.AlignmentFlag.AlignVCenter)

        hint = QLabel("все игроки текущего матча")
        hint.setObjectName("TitleHint")
        row.addSpacing(4)
        row.addWidget(hint, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addStretch(1)

        self.pill = QLabel("\u25cf Датчик не найден")
        self.pill.setObjectName("SensorPill")
        self.pill.setProperty("online", "false")
        row.addWidget(self.pill, 0, Qt.AlignmentFlag.AlignVCenter)

        self.refresh_btn = QPushButton("Обновить")
        self.refresh_btn.setObjectName("HeaderButton")
        self.refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.refresh_btn.setToolTip("Перезапросить статистику у Deadlock API")
        self.refresh_btn.clicked.connect(self._on_refresh)
        row.addWidget(self.refresh_btn, 0, Qt.AlignmentFlag.AlignVCenter)

        self.pin_btn = QPushButton("Поверх окон")
        self.pin_btn.setObjectName("HeaderButton")
        self.pin_btn.setCheckable(True)
        self.pin_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.pin_btn.setToolTip("Держать окно поверх остальных (удобно на втором мониторе)")
        self.pin_btn.toggled.connect(self._on_pin)
        row.addWidget(self.pin_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        return header

    def _build_strip(self) -> QWidget:
        strip = QWidget()
        strip.setFixedHeight(30)
        row = QHBoxLayout(strip)
        row.setContentsMargins(20, 0, 20, 0)
        row.setSpacing(14)

        self._legend_with = self._make_legend(theme.GREEN, "сейчас в вашей команде", "LegendWith")
        self._legend_vs = self._make_legend(theme.RED, "сейчас против вас", "LegendVs")
        row.addWidget(self._legend_with)
        row.addWidget(self._legend_vs)

        self._strip_info = QLabel("")
        self._strip_info.setObjectName("Strip")
        row.addWidget(self._strip_info)
        row.addStretch(1)

        self._strip_right = QLabel("")
        self._strip_right.setObjectName("Strip")
        row.addWidget(self._strip_right)
        return strip

    def _make_legend(self, color: str, text: str, object_name: str) -> QWidget:
        box = QWidget()
        lay = QHBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(5)
        lay.addWidget(make_dot(color, 7))
        label = QLabel(text)
        label.setObjectName(object_name)
        lay.addWidget(label)
        return box

    def _build_tabs(self) -> QWidget:
        bar = QWidget()
        bar.setObjectName("TabBar")
        row = QHBoxLayout(bar)
        row.setContentsMargins(20, 6, 20, 0)
        row.setSpacing(4)
        self._tab_buttons: dict[str, QPushButton] = {}
        for key, label, tip in (
            ("familiar", "Знакомые", "Игроки, с которыми вы уже играли, и заметки о них"),
            ("team", "Моя команда", "Статистика всех игроков матча: ваша команда и команда противника"),
        ):
            button = QPushButton(label)
            button.setObjectName("TabButton")
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.setToolTip(tip)
            button.clicked.connect(lambda _checked=False, k=key: self._set_active_tab(k))
            row.addWidget(button)
            self._tab_buttons[key] = button
        self._tab_buttons["familiar"].setChecked(True)
        row.addStretch(1)
        self._tab_hint = QLabel("Сезон \u00b7 последние 10 матчей")
        self._tab_hint.setObjectName("TabHint")
        self._tab_hint.hide()
        row.addWidget(self._tab_hint, 0, Qt.AlignmentFlag.AlignVCenter)
        return bar

    def _set_active_tab(self, key: str) -> None:
        if key not in ("familiar", "team"):
            return
        for name, button in self._tab_buttons.items():
            button.setChecked(name == key)
        if self._active_tab == key:
            return
        self._active_tab = key
        self.tab_stack.setCurrentIndex(0 if key == "familiar" else 1)
        self._tab_hint.setVisible(key == "team")
        self._last_key = None
        self.refresh()

    def _build_waiting_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(44, 30, 44, 18)
        layout.setSpacing(0)
        layout.addStretch(1)

        title = QLabel("Ожидание матча")
        title.setObjectName("BigTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        layout.addWidget(title)

        self._wait_sub = QLabel("")
        self._wait_sub.setObjectName("SubTitle")
        layout.addSpacing(8)
        layout.addWidget(centered_wrapped(self._wait_sub, 540))
        layout.addSpacing(16)

        self.install_btn = QPushButton("Установить датчик в Deadlock")
        self.install_btn.setObjectName("PrimaryButton")
        self.install_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.install_btn.setToolTip(
            "Скопировать датчик в папку Deadlock и включить addons в gameinfo.gi. "
            "Перед установкой полностью закройте игру."
        )
        self.install_btn.clicked.connect(self._on_install_sensor)
        layout.addWidget(self.install_btn, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addSpacing(18)

        box = QFrame()
        box.setObjectName("PanelBox")
        box.setFixedWidth(570)
        inner = QVBoxLayout(box)
        inner.setContentsMargins(24, 18, 24, 20)
        inner.setSpacing(11)

        heading = QLabel("КАК ЭТО РАБОТАЕТ")
        heading.setObjectName("PanelTitle")
        inner.addWidget(heading)
        for index, text in enumerate(STEPS, start=1):
            step = QHBoxLayout()
            step.setSpacing(10)
            num = QLabel(str(index))
            num.setObjectName("StepNum")
            num.setFixedWidth(14)
            num.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)
            body = QLabel(text)
            body.setObjectName("StepText")
            body.setWordWrap(True)
            body.setFixedWidth(498)
            step.addWidget(num, 0, Qt.AlignmentFlag.AlignTop)
            step.addWidget(body, 1)
            inner.addLayout(step)
        layout.addWidget(box, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addStretch(1)

        port = self._bridge_port()
        hull = QLabel(f"Локальный мост приложения: https://127.0.0.1:{port}/bridge")
        hull.setObjectName("Hint")
        hull.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        layout.addWidget(hull)
        return page

    def _build_loading_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(40, 30, 40, 30)
        layout.setSpacing(0)
        layout.addStretch(1)

        title = QLabel("Проверяем историю матчей\u2026")
        title.setObjectName("LoadingTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        layout.addWidget(title)

        self._loading_sub = QLabel("")
        self._loading_sub.setObjectName("SubTitle")
        layout.addSpacing(8)
        layout.addWidget(centered_wrapped(self._loading_sub, 540))
        layout.addSpacing(22)

        bar = QProgressBar()
        bar.setRange(0, 0)
        bar.setTextVisible(False)
        bar.setFixedSize(320, 4)
        layout.addWidget(bar, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addStretch(1)
        return page

    def _build_error_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(40, 30, 40, 30)
        layout.setSpacing(0)
        layout.addStretch(1)

        title = QLabel("История недоступна")
        title.setObjectName("BigTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        layout.addWidget(title)

        sub = QLabel(
            "Не удалось получить статистику с api.deadlock-api.com.\n"
            "Проверьте подключение к интернету \u2014 запрос повторится автоматически."
        )
        sub.setObjectName("SubTitle")
        layout.addSpacing(8)
        layout.addWidget(centered_wrapped(sub, 540))
        layout.addSpacing(10)

        self._retry_label = QLabel("")
        self._retry_label.setObjectName("Hint")
        self._retry_label.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        layout.addWidget(self._retry_label)
        layout.addSpacing(16)

        button = QPushButton("Повторить сейчас")
        button.setObjectName("PrimaryButton")
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(self._on_refresh)
        layout.addWidget(button, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addStretch(1)
        return page

    def _build_empty_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(40, 30, 40, 30)
        layout.setSpacing(0)
        layout.addStretch(1)

        self._empty_title = QLabel("")
        self._empty_title.setObjectName("BigTitle")
        self._empty_title.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        layout.addWidget(self._empty_title)

        self._empty_sub = QLabel("")
        self._empty_sub.setObjectName("SubTitle")
        layout.addSpacing(8)
        layout.addWidget(centered_wrapped(self._empty_sub, 540))
        layout.addStretch(1)
        return page

    def _build_results_page(self) -> QWidget:
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        container = QWidget()
        self._cards_layout = QVBoxLayout(container)
        self._cards_layout.setContentsMargins(20, 12, 20, 20)
        self._cards_layout.setSpacing(10)
        self._cards_layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        # Two equal columns: my team on the left, the enemy team on the right.
        columns = QHBoxLayout()
        columns.setContentsMargins(0, 0, 0, 0)
        columns.setSpacing(12)
        self._column_layouts: dict[str, QVBoxLayout] = {}
        self._column_empty: dict[str, QLabel] = {}
        self._column_count: dict[str, QLabel] = {}
        for side in ("with", "vs"):
            widget, cards_layout, count_label, empty_label = self._build_column(side)
            self._column_layouts[side] = cards_layout
            self._column_empty[side] = empty_label
            self._column_count[side] = count_label
            columns.addWidget(widget, 1)
        self._cards_layout.addLayout(columns)

        # Players whose current team is not known yet (e.g. HUD did not report it).
        unknown, unknown_layout, unknown_count, unknown_empty = self._build_column("")
        self._unknown_widget = unknown
        self._column_layouts[""] = unknown_layout
        self._column_empty[""] = unknown_empty
        self._column_count[""] = unknown_count
        self._unknown_widget.hide()
        self._cards_layout.addWidget(self._unknown_widget)
        self._cards_layout.addStretch(1)

        self.scroll.setWidget(container)
        return self.scroll

    def _build_column(self, side: str) -> tuple[QWidget, QVBoxLayout, QLabel, QLabel]:
        color, title, title_style, empty_text = {
            "with": (theme.GREEN, "МОЯ КОМАНДА", "ColTitleWith", "В вашей команде нет других игроков"),
            "vs": (theme.RED, "ВРАЖЕСКАЯ КОМАНДА", "ColTitleVs", "В команде противника нет других игроков"),
            "": (theme.DIM, "КОМАНДА НЕИЗВЕСТНА", "ColTitleUnknown", "Других игроков нет"),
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

    def _build_footer(self) -> QWidget:
        footer = QWidget()
        footer.setFixedHeight(26)
        row = QHBoxLayout(footer)
        row.setContentsMargins(20, 0, 20, 8)
        row.setSpacing(10)
        port = self._bridge_port()
        left = QLabel(
            "Демо-режим: данные вымышленные"
            if self.demo
            else f"Датчик \u2192 https://127.0.0.1:{port}/bridge"
        )
        left.setObjectName("Footer")
        right = QLabel("Данные: api.deadlock-api.com (Deadlock API)")
        right.setObjectName("Footer")
        row.addWidget(left)
        row.addStretch(1)
        row.addWidget(right)
        return footer

    def _bridge_port(self) -> int:
        if self.server is not None:
            return int(getattr(self.server, "port", config.BRIDGE_HTTPS_PORT))
        return int(config.BRIDGE_HTTPS_PORT)

    # ---- core -> UI ---------------------------------------------------------

    def _emit_changed(self) -> None:
        if not self._closing:
            self._signals.changed.emit()

    def _on_changed(self) -> None:
        if not self._closing:
            self.refresh()

    def _on_timer(self) -> None:
        if self._closing:
            return
        if self.demo:
            self.core.handle_hello()  # keeps the demo "sensor" online
        self.core.tick()
        self.refresh()

    def _set_pill(self, text: str, online: bool) -> None:
        value = "true" if online else "false"
        if self.pill.text() == text and self.pill.property("online") == value:
            return
        self.pill.setText(text)
        self.pill.setProperty("online", value)
        repolish(self.pill)

    def _update_retry(self) -> None:
        snap = self._snap
        if not snap or snap.get("status") != "error" or not snap.get("sensor_online"):
            return
        secs = int(round(float(snap.get("retry_in") or 0.0)))
        self._retry_label.setText(f"Повтор через {secs} с" if secs > 0 else "Повторяем\u2026")

    def refresh(self) -> None:
        if self._closing:
            return
        snap = self.core.snapshot()
        self._snap = snap
        online = bool(snap.get("sensor_online"))
        has_roster = bool(snap.get("has_roster"))
        raw_status = str(snap.get("status") or "waiting")
        players = snap.get("players") or []
        data = snap.get("data") or []
        me = str(snap.get("me") or "")
        entries = visible_entries(data, me, players)
        views = present.all_player_views(snap, entries)
        for view in views:
            view["note"] = self.notes.get(view["id"])
        self._views = views

        if self.demo:
            self._set_pill("\u25cf Демо-режим", True)
        elif online:
            self._set_pill("\u25cf Датчик в игре", True)
        else:
            self._set_pill("\u25cf Датчик не найден", False)

        if not online and not self.demo:
            page = PAGE_WAITING
        elif raw_status == "loading":
            page = PAGE_LOADING
        elif raw_status == "error":
            page = PAGE_ERROR
        elif raw_status in ("ok", "none"):
            # Even with zero shared matches every current-match player is shown
            # (so notes can be written); the empty page is only for me + party.
            page = PAGE_RESULTS if views else PAGE_EMPTY
        else:
            page = PAGE_WAITING

        self.refresh_btn.setEnabled(
            has_roster and (page in (PAGE_RESULTS, PAGE_EMPTY, PAGE_ERROR) or self._active_tab == "team")
        )
        self.install_btn.setVisible(not self.demo and page == PAGE_WAITING and not online)

        count = len(players)
        self._wait_sub.setText(
            "Датчик на связи. Запустите матч в Deadlock и откройте табло (Tab) \u2014 "
            "приложение прочитает состав и покажет знакомых."
            if online
            else "Датчик не найден. Нажмите «Установить датчик в Deadlock» \u2014 приложение "
            "само положит его в игру и настроит gameinfo.gi (Deadlock должен быть закрыт)."
        )
        if page == PAGE_LOADING:
            self._loading_sub.setText(
                f"В матче {count} игроков. Запрашиваем статистику у api.deadlock-api.com\u2026"
            )
        elif page == PAGE_EMPTY:
            party_count = sum(
                1 for p in players if p.get("party") and str(p.get("id") or "") != me
            )
            if party_count:
                self._empty_title.setText("Кроме вас и вашей пати, в матче никого нет")
                self._empty_sub.setText(
                    "Игроки вашей текущей группы не показываются в списке. "
                    "В следующем матче здесь появятся все остальные игроки \u2014 "
                    "с вашими заметками, если вы их оставите."
                )
            else:
                self._empty_title.setText("В этом матче нет других игроков")
                self._empty_sub.setText(
                    "Датчик не увидел в составе других игроков. "
                    "В следующем матче здесь появятся все игроки \u2014 "
                    "с вашими заметками, если вы их оставите."
                )
        self._update_retry()

        updated = present.fmt_clock(snap.get("data_at"))
        if self._active_tab == "team":
            self._ensure_team_tab()
        key = (
            self._active_tab,
            page,
            len(data),
            count,
            online,
            updated,
            tuple(
                (
                    v["id"],
                    v["name"],
                    v["side"],
                    v["hero_line"],
                    v["phrase"],
                    v["tone"],
                    v["counts"],
                    v["when"],
                    v["total"],
                    v.get("note") or "",
                )
                for v in views
            ),
        )
        if key == self._last_key:
            return
        self._last_key = key

        prev_page = self.stack.currentIndex()
        prev_ids = set(self._cards)
        scroll_pos = self.scroll.verticalScrollBar().value()
        self.stack.setCurrentIndex(page)
        if self._active_tab == "team":
            self.count_badge.setText(str(count) if has_roster else "")
            self._legend_with.setVisible(False)
            self._legend_vs.setVisible(False)
            self._strip_info.setVisible(True)
            self._strip_info.setText("Статистика команд" if has_roster else "Ожидание матча")
            if has_roster:
                right = f"Игроков в матче: {count}"
                if updated:
                    right += f" \u00b7 Обновлено {updated}"
                self._strip_right.setText(right)
            else:
                self._strip_right.setText("")
        else:
            self.count_badge.setText(str(len(views)) if page == PAGE_RESULTS else "")
            show_legend = page == PAGE_RESULTS
            self._legend_with.setVisible(show_legend)
            self._legend_vs.setVisible(show_legend)
            self._strip_info.setVisible(not show_legend)
            info = {
                PAGE_WAITING: "Ожидание матча",
                PAGE_LOADING: "Проверка истории\u2026",
                PAGE_ERROR: "История недоступна",
                PAGE_EMPTY: "Матч просмотрен",
                PAGE_RESULTS: "",
            }
            self._strip_info.setText(info.get(page, ""))
            if page in (PAGE_RESULTS, PAGE_EMPTY):
                right = f"Игроков в матче: {count}"
                if updated:
                    right += f" \u00b7 Обновлено {updated}"
                self._strip_right.setText(right)
            else:
                self._strip_right.setText("")

        if page == PAGE_RESULTS:
            for layout in self._column_layouts.values():
                clear_layout(layout)
            self._cards = {}
            visible: set[str] = set()
            grouped: dict[str, list[dict[str, Any]]] = {"with": [], "vs": [], "": []}
            for view in views:
                side = str(view.get("side") or "")
                grouped[side if side in ("with", "vs") else ""].append(view)
            for side, side_views in grouped.items():
                layout = self._column_layouts[side]
                for view in side_views:
                    pid = str(view.get("id") or "")
                    visible.add(pid)
                    card = PlayerCard(view)
                    self._cards[pid] = card
                    card.note_clicked.connect(self._on_edit_note)
                    if view.get("expandable"):
                        card.attach_details(MatchListWidget(view))
                        card.clicked.connect(self._toggle_details)
                        if pid in self._expanded:
                            card.set_expanded(True)
                            self._ensure_details(pid)
                    else:
                        # One shared match is already shown on the card; no list.
                        self._expanded.discard(pid)
                    layout.addWidget(card)
                self._column_count[side].setText(f"\u00b7 {len(side_views)}")
                self._column_empty[side].setVisible(not side_views)
            self._unknown_widget.setVisible(bool(grouped[""]))
            self._expanded &= visible
            if prev_page == PAGE_RESULTS and prev_ids == visible:
                self.scroll.verticalScrollBar().setValue(scroll_pos)
            else:
                self.scroll.verticalScrollBar().setValue(0)

    # ---- actions ------------------------------------------------------------

    @staticmethod
    def _run_sensor_install(deadlock_dir: Any) -> dict[str, Any]:
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        QApplication.processEvents()
        try:
            return sensor_install.install_sensor(deadlock_dir)
        finally:
            QApplication.restoreOverrideCursor()

    def _on_install_sensor(self) -> None:
        if self.demo:
            return
        result = self._run_sensor_install(self._settings.get("deadlock_dir") or None)
        if not result.get("ok") and result.get("error") == "deadlock_not_found":
            directory = QFileDialog.getExistingDirectory(self, "Укажите папку Deadlock", "")
            if not directory:
                return
            root = sensor_install.normalize_deadlock_dir(directory)
            if root is None:
                QMessageBox.warning(
                    self,
                    "Установка датчика",
                    "В выбранной папке не найден Deadlock (нужен файл game\\citadel\\gameinfo.gi).",
                )
                return
            self._settings["deadlock_dir"] = str(root)
            settings_store.save(self._settings)
            result = self._run_sensor_install(root)
        if not result.get("ok") and result.get("need_elevation"):
            directory = result.get("deadlock_dir") or self._settings.get("deadlock_dir") or None
            result = sensor_install.run_elevated_install(directory)

        if result.get("ok"):
            if result.get("deadlock_dir"):
                self._settings["deadlock_dir"] = str(result["deadlock_dir"])
                settings_store.save(self._settings)
            text = str(result.get("message") or "Датчик установлен.")
            if result.get("warning"):
                text += "\n\n" + str(result["warning"])
            text += "\n\nЗапустите Deadlock и один раз откройте табло (Tab) в матче."
            QMessageBox.information(self, "Установка датчика", text)
            return
        QMessageBox.warning(
            self,
            "Установка датчика",
            str(result.get("message") or "Не удалось установить датчик."),
        )

    def _on_edit_note(self, player_id: str) -> None:
        pid = str(player_id or "")
        view = next((item for item in self._views if item.get("id") == pid), None)
        name = str((view or {}).get("full_name") or (view or {}).get("name") or "")
        dialog = NoteDialog(name, pid, self.notes.get(pid), self)
        if not dialog.exec():
            return
        text = "" if dialog.was_deleted() else dialog.note_text()
        self._apply_note(pid, text, name)

    def _apply_note(self, player_id: str, text: Any, name: str = "") -> bool:
        """Save or (for empty text) delete a local note and refresh the cards."""
        pid = str(player_id or "")
        try:
            changed = self.notes.set_note(pid, text, name)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(
                self,
                "Заметка об игроке",
                f"Не удалось сохранить заметку.\n\n{exc}",
            )
            return False
        if changed:
            self._last_key = None
            self.refresh()
        return bool(changed)

    def _on_refresh(self) -> None:
        self.core.force_refresh()
        if self._active_tab == "team":
            self._ensure_team_tab(force=True)

    def _on_pin(self, checked: bool) -> None:
        self._settings["always_on_top"] = bool(checked)
        settings_store.save(self._settings)
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, bool(checked))
        if self.isVisible():
            self.show()
            self.raise_()

    def _toggle_details(self, player_id: str) -> None:
        pid = str(player_id)
        card = self._cards.get(pid)
        if card is None or card.details is None:
            return
        if pid in self._expanded:
            self._expanded.discard(pid)
            card.set_expanded(False)
            return
        self._expanded.add(pid)
        card.set_expanded(True)
        self._ensure_details(pid)

    def _ensure_details(self, pid: str) -> None:
        card = self._cards.get(pid)
        if card is None or card.details is None:
            return
        cached = self._details_cache.get(pid)
        if cached is not None:
            card.details.set_result(cached)
            return
        if pid in self._details_loading:
            card.details.set_loading()
            return
        self._details_loading.add(pid)
        card.details.set_loading()
        self.core.request_profile(
            pid,
            lambda data, err, player_id=pid: self._signals.details_ready.emit(player_id, data, err),
        )

    def _on_details_ready(self, pid: str, data: Any, err: Any) -> None:
        if self._closing:
            return
        pid = str(pid)
        self._details_loading.discard(pid)
        card = self._cards.get(pid)
        details = card.details if card is not None else None
        if err or not isinstance(data, dict):
            code = present.short(str(err), 22) if err else ""
            text = f"История недоступна ({code})" if code else "История недоступна"
            if details is not None:
                details.set_error(text)
            return
        self._details_cache[pid] = data
        if details is not None and pid in self._expanded:
            details.set_result(data)

    # ---- team stats tab -----------------------------------------------------

    def _team_roster_key_for(self, snap: dict[str, Any]) -> Any:
        players = snap.get("players") or []
        return (
            str(snap.get("me") or ""),
            str(snap.get("local_side") or "TeamFriendly"),
            tuple(
                sorted(
                    (
                        str(p.get("id") or ""),
                        str(p.get("n") or ""),
                        str(p.get("side") or ""),
                        bool(p.get("party")),
                        bool(p.get("local")),
                    )
                    for p in players
                    if isinstance(p, dict)
                )
            ),
        )

    def _ensure_team_tab(self, force: bool = False) -> None:
        """Rebuild the team cards on a new roster and fetch missing stats."""
        snap = self._snap or {}
        players = snap.get("players") or []
        local_side = str(snap.get("local_side") or "TeamFriendly")
        key = self._team_roster_key_for(snap)
        if key != self._team_roster_key:
            self._team_roster_key = key
            self._team_stats.clear()
            self._team_loading.clear()
            self._team_errors.clear()
            self.team_page.set_players(players, local_side)
            if not players:
                if self.demo or snap.get("sensor_online"):
                    self.team_page.show_waiting(
                        "Ожидание матча \u2014 статистика появится, когда датчик увидит состав."
                    )
                else:
                    self.team_page.show_waiting(
                        "Датчик не найден. Откройте вкладку «Знакомые» и установите датчик в Deadlock."
                    )
        for pid, card in list(self.team_page.cards.items()):
            if not force:
                cached = self._team_stats.get(pid)
                if cached is not None:
                    if card.stats is not cached:
                        card.set_result(cached)
                    continue
                if pid in self._team_loading:
                    continue
                error = self._team_errors.get(pid)
                if error:
                    if card.stats is not None or card._status_label.text() != error:
                        card.set_error(error)
                    continue
            self._request_team_player(pid, force=force)

    def _request_team_player(self, pid: str, force: bool = False) -> None:
        card = self.team_page.cards.get(pid)
        if card is None or pid in self._team_loading:
            return
        self._team_loading.add(pid)
        self._team_errors.pop(pid, None)
        card.set_loading()
        self.core.request_team_stats(
            pid,
            lambda data, err, player_id=pid: self._signals.team_ready.emit(player_id, data, err),
            force=force,
        )

    def _on_team_ready(self, pid: str, data: Any, err: Any) -> None:
        if self._closing:
            return
        pid = str(pid)
        self._team_loading.discard(pid)
        card = self.team_page.cards.get(pid)
        if card is None:
            return
        if err or not isinstance(data, dict):
            code = present.short(str(err), 22) if err else ""
            text = f"Статистика недоступна ({code})" if code else "Статистика недоступна"
            self._team_errors[pid] = text
            self._team_stats.pop(pid, None)
            card.set_error(text)
            return
        self._team_stats[pid] = data
        self._team_errors.pop(pid, None)
        card.set_result(data)

    # ---- shutdown -----------------------------------------------------------

    def closeEvent(self, event: Any) -> None:  # noqa: N802 - Qt naming
        self._closing = True
        self._timer.stop()
        settings_store.set_geometry(self._settings, self.saveGeometry())
        settings_store.save(self._settings)
        super().closeEvent(event)
