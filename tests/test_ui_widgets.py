"""Smoke tests for the PySide6 player card and its inline match list (no window shown)."""
from __future__ import annotations

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtWidgets import QApplication
except Exception:  # noqa: BLE001 - PySide6 is optional in pure-logic environments
    QApplication = None  # type: ignore[assignment]

_APP = None


def setUpModule() -> None:
    global _APP
    if QApplication is not None:
        _APP = QApplication.instance() or QApplication([])


def make_row(mid: str) -> dict:
    return {
        "mid": mid,
        "hero": "Haze",
        "k": 3,
        "d": 1,
        "a": 5,
        "side": "with",
        "win": 1,
        "yk": 4,
        "yd": 2,
        "ya": 7,
        "time": 1766000000,
        "mode": "Ranked",
    }


@unittest.skipIf(QApplication is None, "PySide6 is not installed")
class PlayerCardTests(unittest.TestCase):
    def test_multi_match_card_expands_and_collapses(self) -> None:
        from app.ui.widgets import MatchListWidget, PlayerCard

        view = {
            "id": "42",
            "name": "Friend",
            "side": "with",
            "hero_line": "Haze · 3/1/5",
            "phrase": "Победил с вами",
            "tone": "good",
            "counts": "2 вместе · 50%",
            "when": "Ranked · 20.12 10:00",
            "total": 2,
            "expandable": True,
            "link_text": "Все 2 матча ▾",
        }
        card = PlayerCard(view)
        details = MatchListWidget(view)
        card.attach_details(details)
        self.assertTrue(details.isHidden())
        self.assertEqual(card._link.text(), "Все 2 матча ▾")

        details.set_result({
            "m": 2,
            "mw": 1,
            "e": 0,
            "ew": 0,
            "local": 0,
            "list": [make_row("200"), make_row("100")],
        })
        self.assertEqual(details.rows_box.count(), 2)
        first_row = details.rows_box.itemAt(0).widget()
        self.assertIsNotNone(first_row)
        self.assertGreaterEqual(first_row.minimumHeight(), 60)
        self.assertEqual(details.counts_label.text().replace("\u00a0", " "), "2 вместе · 50%")
        self.assertEqual(details.counts_label.toolTip(), "2 вместе · 50%")
        self.assertFalse(details.counts_label.isHidden())
        self.assertTrue(details.status_label.isHidden())
        self.assertTrue(details.note_label.isHidden())

        card.set_expanded(True)
        self.assertTrue(card.is_expanded())
        self.assertFalse(details.isHidden())
        self.assertEqual(card._link.text(), "Свернуть ▴")

        card.set_expanded(False)
        self.assertFalse(card.is_expanded())
        self.assertTrue(details.isHidden())
        self.assertEqual(card._link.text(), "Все 2 матча ▾")

        # A truncated list tells the user how many rows are shown.
        data = {
            "m": 5,
            "mw": 3,
            "e": 0,
            "ew": 0,
            "local": 0,
            "list": [make_row("200"), make_row("100")],
        }
        details.set_result(data)
        self.assertEqual(details.rows_box.count(), 2)
        self.assertEqual(details.note_label.text(), "Показаны последние 2 из 5")
        self.assertFalse(details.note_label.isHidden())

    def test_single_match_card_has_no_list_or_pointer(self) -> None:
        from PySide6.QtCore import Qt

        from app.ui.widgets import PlayerCard

        view = {
            "id": "42",
            "name": "Solo",
            "side": "vs",
            "hero_line": "Abrams · 1/6/3",
            "phrase": "Победил против вас",
            "tone": "bad",
            "counts": "1 против · 100%",
            "when": "Normal · 20.12 10:00",
            "total": 1,
            "expandable": False,
            "link_text": "1 общий матч",
        }
        card = PlayerCard(view)
        self.assertIsNone(card.details)
        self.assertEqual(card._link.text(), "1 общий матч")
        self.assertEqual(card.cursor().shape(), Qt.CursorShape.ArrowCursor)
        card.set_expanded(True)  # no-op without a list
        self.assertFalse(card.is_expanded())

    def test_counts_wrap_only_between_counters(self) -> None:
        from app.ui.widgets import counts_for_wrap

        wrapped = counts_for_wrap("4 вместе · 75% · 1 против · недавно")
        self.assertEqual(
            wrapped.split(" \u00b7 "),
            ["4\u00a0вместе", "75%", "1\u00a0против", "недавно"],
        )


@unittest.skipIf(QApplication is None, "PySide6 is not installed")
class ElidedLabelTests(unittest.TestCase):
    def test_elides_when_narrow_and_restores_with_width(self) -> None:
        from app.ui.widgets import ElidedLabel

        full = "Очень длинное имя игрока для проверки"
        label = ElidedLabel(full)
        label.setObjectName("CardName")
        label.resize(60, 24)
        label.show()
        QApplication.processEvents()
        self.assertNotEqual(label.text(), full)
        self.assertTrue(label.text().endswith("\u2026"))
        self.assertEqual(label.toolTip(), full)

        label.resize(2000, 24)
        QApplication.processEvents()
        self.assertEqual(label.text(), full)
        self.assertEqual(label.toolTip(), "")
        label.hide()


def wait_until(predicate, timeout: float = 4.0) -> bool:
    """Spin the Qt event loop until a background worker has delivered its result."""
    import time

    app = QApplication.instance()
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if app is not None:
            app.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    return bool(predicate())


def make_window(roster: dict | None = None):
    """Build a shown MainWindow on demo data (or on a custom roster)."""
    from app.core import Core
    from app.demo import DemoService, build_demo_core
    from app.ui import theme
    from app.ui.main_window import MainWindow

    app = QApplication.instance()
    if app is not None:
        app.setStyleSheet(theme.QSS)
    if roster is None:
        core = build_demo_core()
        demo = True
    else:
        core = Core(DemoService())
        core.handle_hello()
        assert core.handle_roster(roster)
        demo = False
    assert wait_until(lambda: core.snapshot()["status"] in ("ok", "none"))
    window = MainWindow(core, demo=demo)
    window.resize(980, 900)
    window.show()
    if app is not None:
        app.processEvents()
    return window


def close_window(window) -> None:
    """Tear the window down without closeEvent(), so real user settings are not overwritten."""
    import time

    app = QApplication.instance()
    window._closing = True
    window._timer.stop()
    window.hide()
    window.deleteLater()
    if app is not None:
        app.processEvents()
    time.sleep(0.01)


def column_ids(window, side: str) -> list[str]:
    layout = window._column_layouts[side]
    ids: list[str] = []
    for index in range(layout.count()):
        widget = layout.itemAt(index).widget()
        if widget is not None and hasattr(widget, "player_id"):
            ids.append(widget.player_id)
    return ids


@unittest.skipIf(QApplication is None, "PySide6 is not installed")
class SensorInstallButtonTests(unittest.TestCase):
    def test_install_button_is_visible_when_sensor_is_offline(self) -> None:
        from app.core import Core
        from app.demo import DemoService
        from app.ui.main_window import MainWindow

        core = Core(DemoService())
        window = MainWindow(core, demo=False)
        self.addCleanup(close_window, window)
        window._closing = True  # close_window() sets this; prevent timer callbacks while hidden
        window._closing = False
        try:
            self.assertEqual(window.stack.currentIndex(), 0)  # waiting page
            self.assertFalse(window.install_btn.isHidden())
            self.assertEqual(window.install_btn.text(), "Установить датчик в Deadlock")

            core.handle_hello()  # sensor is online, waiting for a roster
            window.refresh()
            self.assertEqual(window.stack.currentIndex(), 0)
            self.assertTrue(window.install_btn.isHidden())
        finally:
            window._closing = True

    def test_install_button_is_hidden_in_demo(self) -> None:
        window = make_window()
        self.addCleanup(close_window, window)
        try:
            self.assertTrue(window.install_btn.isHidden())
        finally:
            window._closing = True


@unittest.skipIf(QApplication is None, "PySide6 is not installed")
class TwoColumnLayoutTests(unittest.TestCase):
    def test_demo_cards_split_into_team_columns_preserving_order(self) -> None:
        from PySide6.QtWidgets import QLabel

        window = make_window()
        self.addCleanup(close_window, window)
        try:
            self.assertEqual(
                column_ids(window, "with"),
                ["100000006", "100000003", "100000004", "100000005"],
            )
            self.assertEqual(
                column_ids(window, "vs"),
                ["100000011", "100000008", "100000010", "100000007", "100000012", "100000009"],
            )
            self.assertEqual(window._column_count["with"].text(), "\u00b7 4")
            self.assertEqual(window._column_count["vs"].text(), "\u00b7 6")
            self.assertTrue(window._column_empty["with"].isHidden())
            self.assertTrue(window._column_empty["vs"].isHidden())
            self.assertTrue(window._unknown_widget.isHidden())
            self.assertEqual(window.findChild(QLabel, "ColTitleWith").text(), "МОЯ КОМАНДА")
            self.assertEqual(window.findChild(QLabel, "ColTitleVs").text(), "ВРАЖЕСКАЯ КОМАНДА")
        finally:
            window._closing = True

    def test_expanding_card_stays_in_its_column(self) -> None:
        window = make_window()
        self.addCleanup(close_window, window)
        try:
            window._toggle_details("100000003")  # AllyOne, 5 shared matches, my team
            card = window._cards["100000003"]
            self.assertTrue(card.is_expanded())
            self.assertIsNotNone(card.details)
            self.assertTrue(
                wait_until(lambda: card.details is not None and card.details.rows_box.count() == 5)
            )
            self.assertTrue(card.details.isVisible())
            self.assertEqual(
                column_ids(window, "with"),
                ["100000006", "100000003", "100000004", "100000005"],
            )
            self.assertEqual(window._cards["100000003"], card)
            self.assertEqual(card.details.rows_box.count(), 5)

            window._toggle_details("100000003")
            self.assertFalse(card.is_expanded())
            self.assertTrue(card.details.isHidden())
        finally:
            window._closing = True

    def test_empty_column_shows_placeholder_and_unknown_side_has_own_section(self) -> None:
        from PySide6.QtWidgets import QLabel

        roster = {
            "v": 1,
            "active": True,
            "me": "100000001",
            "localName": "Me",
            "localSide": "TeamFriendly",
            "players": [
                {"id": "100000001", "n": "Me", "side": "TeamFriendly", "party": False, "local": True},
                {"id": "100000007", "n": "EnemyOne", "side": "TeamEnemy", "party": False, "local": False},
                {"id": "100000005", "n": "AllyThree", "side": "", "party": False, "local": False},
            ],
        }
        window = make_window(roster)
        self.addCleanup(close_window, window)
        try:
            self.assertEqual(column_ids(window, "with"), [])
            self.assertEqual(window._column_count["with"].text(), "\u00b7 0")
            self.assertFalse(window._column_empty["with"].isHidden())
            self.assertIn("нет", window._column_empty["with"].text())
            self.assertEqual(column_ids(window, "vs"), ["100000007"])
            self.assertTrue(window._column_empty["vs"].isHidden())

            self.assertFalse(window._unknown_widget.isHidden())
            self.assertEqual(column_ids(window, ""), ["100000005"])
            self.assertEqual(window._column_count[""].text(), "\u00b7 1")
            self.assertTrue(window._column_empty[""].isHidden())
            self.assertEqual(window.findChild(QLabel, "ColTitleUnknown").text(), "КОМАНДА НЕИЗВЕСТНА")
        finally:
            window._closing = True


if __name__ == "__main__":
    unittest.main()
