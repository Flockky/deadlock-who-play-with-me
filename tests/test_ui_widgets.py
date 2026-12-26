"""Smoke tests for the PySide6 player card and its inline match list (no window shown)."""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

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


def make_window(roster: dict | None = None, notes=None):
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
    window = MainWindow(core, demo=demo, notes=notes)
    window.resize(980, 900)
    window.show()
    if app is not None:
        app.processEvents()
    return window


def roster_with(players: list[tuple[str, str, str, bool]]) -> dict:
    """Roster helper: (id, name, side, party)."""
    items = [{"id": "100000001", "n": "Me", "side": "TeamFriendly", "party": False, "local": True}]
    for pid, name, side, party in players:
        items.append({"id": pid, "n": name, "side": side, "party": party, "local": False})
    return {
        "v": 1,
        "active": True,
        "me": "100000001",
        "localName": "Me",
        "localSide": "TeamFriendly",
        "players": items,
    }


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


@unittest.skipIf(QApplication is None, "PySide6 is not installed")
class NoteCardTests(unittest.TestCase):
    def test_card_shows_note_preview_and_emits_note_signal(self) -> None:
        from app.ui.widgets import PlayerCard

        view = {
            "id": "42",
            "name": "Friend",
            "side": "with",
            "hero_line": "Haze \u00b7 3/1/5",
            "phrase": "Победил с вами",
            "tone": "good",
            "counts": "2 вместе \u00b7 50%",
            "when": "Ranked \u00b7 20.12 10:00",
            "total": 2,
            "expandable": True,
            "link_text": "Все 2 матча \u25be",
            "note": "Хороший тиммейт, играет на Haze",
        }
        card = PlayerCard(view)
        self.assertEqual(card.note, "Хороший тиммейт, играет на Haze")
        self.assertFalse(card._note_label.isHidden())
        self.assertIn("Хороший тиммейт", card._note_label.text())
        self.assertEqual(card._note_label.toolTip(), "Хороший тиммейт, играет на Haze")
        self.assertEqual(card._note_btn.text(), "Заметка \u2713")
        self.assertEqual(card._note_btn.property("has_note"), "true")

        note_ids: list[str] = []
        expand_ids: list[str] = []
        card.note_clicked.connect(note_ids.append)
        card.clicked.connect(expand_ids.append)
        card._note_btn.click()
        self.assertEqual(note_ids, ["42"])
        self.assertEqual(expand_ids, [], "note button must not expand the card")

        card.set_note("")
        self.assertEqual(card.note, "")
        self.assertTrue(card._note_label.isHidden())
        self.assertEqual(card._note_btn.text(), "Заметка")
        self.assertEqual(card._note_btn.property("has_note"), "false")

    def test_no_note_hides_preview(self) -> None:
        from app.ui.widgets import PlayerCard

        card = PlayerCard({"id": "1", "name": "X", "side": "vs", "total": 0})
        self.assertTrue(card._note_label.isHidden())
        self.assertEqual(card._note_btn.text(), "Заметка")
        self.assertEqual(card._note_btn.property("has_note"), "false")


@unittest.skipIf(QApplication is None, "PySide6 is not installed")
class NoteDialogTests(unittest.TestCase):
    def test_editor_saves_trimmed_text_and_caps_length(self) -> None:
        from app.ui.note_dialog import NoteDialog

        dialog = NoteDialog("AllyOne", "100000003")
        self.assertEqual(dialog.windowTitle(), "Заметка об игроке")
        self.assertEqual(dialog.note_text(), "")
        self.assertEqual(dialog.counter.text(), "0 / 1000")
        self.assertTrue(dialog.delete_btn.isHidden(), "delete is unavailable when there is no note yet")
        self.assertIn("AllyOne", dialog.findChild(type(dialog.counter), "DialogWho").text())

        dialog.edit.setPlainText("  Первая заметка  ")
        self.assertEqual(dialog.note_text(), "Первая заметка")
        dialog.edit.setPlainText("я" * 1200)
        self.assertEqual(len(dialog.edit.toPlainText()), 1000)
        self.assertEqual(dialog.counter.text(), "1000 / 1000")

        dialog.edit.setPlainText("Черновик")
        dialog.save_btn.click()
        self.assertEqual(dialog.result(), 1)
        self.assertFalse(dialog.was_deleted())
        self.assertEqual(dialog.note_text(), "Черновик")

    def test_existing_note_can_be_edited_or_deleted(self) -> None:
        from app.ui.note_dialog import NoteDialog

        dialog = NoteDialog("Enemy", "100000007", "Старая заметка")
        self.assertEqual(dialog.edit.toPlainText(), "Старая заметка")
        self.assertFalse(dialog.delete_btn.isHidden())
        dialog.edit.setPlainText("Новая заметка")
        dialog.save_btn.click()
        self.assertEqual(dialog.note_text(), "Новая заметка")
        self.assertFalse(dialog.was_deleted())

        dialog2 = NoteDialog("Enemy", "100000007", "Старая заметка")
        dialog2.delete_btn.click()
        self.assertEqual(dialog2.result(), 1)
        self.assertTrue(dialog2.was_deleted())


@unittest.skipIf(QApplication is None, "PySide6 is not installed")
class AllPlayersAndNotesTests(unittest.TestCase):
    def test_all_players_shown_sorted_with_zero_game_cards(self) -> None:
        roster = roster_with([
            ("100000002", "PartyPal", "TeamFriendly", True),
            ("100000099", "Newbie", "TeamFriendly", False),
            ("100000005", "AllyThree", "TeamFriendly", False),
            ("100000012", "EnemySix", "TeamEnemy", False),
            ("100000077", "EnemyNew", "TeamEnemy", False),
        ])
        window = make_window(roster)
        self.addCleanup(close_window, window)
        try:
            from app.ui.main_window import PAGE_RESULTS

            self.assertEqual(window.stack.currentIndex(), PAGE_RESULTS)
            self.assertEqual(column_ids(window, "with"), ["100000005", "100000099"])
            self.assertEqual(column_ids(window, "vs"), ["100000012", "100000077"])
            self.assertTrue(all("100000002" not in ids for ids in [
                column_ids(window, "with"), column_ids(window, "vs"), column_ids(window, ""),
            ]))
            zero = window._cards["100000099"]
            self.assertEqual(zero.note, "")
            self.assertEqual(zero._link.text(), "")
            zero_view = next(v for v in window._views if v["id"] == "100000099")
            self.assertEqual(zero_view["total"], 0)
            self.assertEqual(zero_view["phrase"], "Общих матчей нет")
            self.assertEqual(window._column_count["with"].text(), "\u00b7 2")
            self.assertEqual(window._column_count["vs"].text(), "\u00b7 2")
        finally:
            window._closing = True

    def test_none_history_still_shows_all_players_for_notes(self) -> None:
        roster = roster_with([
            ("100000099", "Newbie", "TeamFriendly", False),
            ("100000077", "EnemyNew", "TeamEnemy", False),
        ])
        window = make_window(roster)
        self.addCleanup(close_window, window)
        try:
            from app.ui.main_window import PAGE_RESULTS

            self.assertEqual(window.stack.currentIndex(), PAGE_RESULTS)
            self.assertEqual(column_ids(window, "with"), ["100000099"])
            self.assertEqual(column_ids(window, "vs"), ["100000077"])
        finally:
            window._closing = True

    def test_empty_page_only_when_everyone_else_is_party(self) -> None:
        roster = roster_with([("100000002", "PartyPal", "TeamFriendly", True)])
        window = make_window(roster)
        self.addCleanup(close_window, window)
        try:
            from app.ui.main_window import PAGE_EMPTY

            self.assertEqual(window.stack.currentIndex(), PAGE_EMPTY)
            self.assertIn("\u043f\u0430\u0442\u0438", window._empty_title.text())
            self.assertEqual(window._cards, {})
        finally:
            window._closing = True

    def test_note_is_shown_edited_and_deleted_on_the_card(self) -> None:
        from app.notes import NotesStore

        store = NotesStore(None)
        store.set_note("100000077", "Снайпер, играет на Wraith", "EnemyNew")
        roster = roster_with([
            ("100000005", "AllyThree", "TeamFriendly", False),
            ("100000077", "EnemyNew", "TeamEnemy", False),
        ])
        window = make_window(roster, notes=store)
        self.addCleanup(close_window, window)
        try:
            card = window._cards["100000077"]
            self.assertEqual(card.note, "Снайпер, играет на Wraith")
            self.assertIn("Снайпер", card._note_label.text())
            self.assertEqual(card._note_btn.text(), "Заметка \u2713")
            self.assertFalse(card._note_label.isHidden())

            self.assertTrue(window._apply_note("100000077", "Новая заметка", "EnemyNew"))
            self.assertEqual(store.get("100000077"), "Новая заметка")
            card2 = window._cards["100000077"]
            self.assertIn("Новая заметка", card2._note_label.text())
            self.assertEqual(card2.note, "Новая заметка")

            self.assertTrue(window._apply_note("100000077", "", "EnemyNew"))
            self.assertFalse(store.has("100000077"))
            card3 = window._cards["100000077"]
            self.assertTrue(card3._note_label.isHidden())
            self.assertEqual(card3._note_btn.text(), "Заметка")
            self.assertEqual(card3.note, "")
        finally:
            window._closing = True

    def test_note_button_opens_dialog_and_saves(self) -> None:
        from app.notes import NotesStore

        store = NotesStore(None)
        roster = roster_with([("100000099", "Newbie", "TeamEnemy", False)])
        window = make_window(roster, notes=store)
        self.addCleanup(close_window, window)
        try:
            created: list[tuple] = []

            class FakeDialog:
                def __init__(self, name: str, pid: str, note: str, parent=None) -> None:
                    created.append((name, pid, note))
                    self._text = "Заметка из диалога"
                    self._deleted = False

                def exec(self) -> int:
                    return 1

                def was_deleted(self) -> bool:
                    return self._deleted

                def note_text(self) -> str:
                    return self._text

            with mock.patch("app.ui.main_window.NoteDialog", FakeDialog):
                window._cards["100000099"]._note_btn.click()
            self.assertEqual(created, [("Newbie", "100000099", "")])
            self.assertEqual(store.get("100000099"), "Заметка из диалога")
            self.assertIn("Заметка из диалога", window._cards["100000099"]._note_label.text())
            self.assertEqual(window._expanded, set())

            class DeleteDialog(FakeDialog):
                def __init__(self, *args, **kwargs) -> None:
                    super().__init__(*args, **kwargs)
                    self._deleted = True

                def exec(self) -> int:
                    return 1

            with mock.patch("app.ui.main_window.NoteDialog", DeleteDialog):
                window._cards["100000099"]._note_btn.click()
            self.assertFalse(store.has("100000099"))
            self.assertTrue(window._cards["100000099"]._note_label.isHidden())
        finally:
            window._closing = True

    def test_note_survives_reload_and_appears_in_next_match(self) -> None:
        from app.notes import NotesStore

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "notes.json"
            roster1 = roster_with([("100000005", "AllyThree", "TeamFriendly", False)])
            window1 = make_window(roster1, notes=NotesStore(path))
            self.addCleanup(close_window, window1)
            try:
                self.assertTrue(window1._apply_note("100000005", "Хороший тиммейт", "AllyThree"))
            finally:
                window1._closing = True
            self.assertEqual(NotesStore(path).get("100000005"), "Хороший тиммейт")

            # Next match: the same player is now an enemy; a fresh store reads the file.
            roster2 = roster_with([("100000005", "AllyThree", "TeamEnemy", False)])
            window2 = make_window(roster2, notes=NotesStore(path))
            self.addCleanup(close_window, window2)
            try:
                card = window2._cards["100000005"]
                self.assertEqual(card.note, "Хороший тиммейт")
                self.assertIn("Хороший тиммейт", card._note_label.text())
                self.assertEqual(card._note_btn.text(), "Заметка \u2713")
                self.assertEqual(column_ids(window2, "vs"), ["100000005"])
            finally:
                window2._closing = True

    def test_demo_has_sample_notes_but_does_not_use_real_store(self) -> None:
        window = make_window()
        self.addCleanup(close_window, window)
        try:
            self.assertEqual(window.notes.count(), 2)
            self.assertIn("Seven", window._cards["100000003"].note)
            self.assertIn("Bebop", window._cards["100000011"].note)
        finally:
            window._closing = True

    def test_real_click_on_note_button_does_not_expand_the_card(self) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        window = make_window()
        self.addCleanup(close_window, window)
        try:
            card = window._cards["100000003"]
            self.assertTrue(card._expandable)

            class RejectDialog:
                def __init__(self, *args, **kwargs) -> None:
                    self.args = args

                def exec(self) -> int:
                    return 0

            with mock.patch("app.ui.main_window.NoteDialog", RejectDialog):
                QTest.mouseClick(card._note_btn, Qt.MouseButton.LeftButton)
            self.assertEqual(window._expanded, set())
            self.assertFalse(window._cards["100000003"].is_expanded())
            self.assertEqual(window._cards["100000003"].note, "Токсичный в чате, но хорошо играет на Seven.")
        finally:
            window._closing = True


def team_column_ids(window, side: str) -> list[str]:
    layout = window.team_page._column_layouts[side]
    ids: list[str] = []
    for index in range(layout.count()):
        widget = layout.itemAt(index).widget()
        if widget is not None and hasattr(widget, "player_id"):
            ids.append(widget.player_id)
    return ids


@unittest.skipIf(QApplication is None, "PySide6 is not installed")
class TeamTabTests(unittest.TestCase):
    def test_tabs_are_separate_and_team_tab_shows_both_teams(self) -> None:
        from PySide6.QtWidgets import QLabel

        from app.ui.main_window import PAGE_RESULTS

        window = make_window()
        self.addCleanup(close_window, window)
        try:
            self.assertEqual(window._active_tab, "familiar")
            self.assertEqual(window.tab_stack.currentIndex(), 0)
            self.assertEqual(window.stack.currentIndex(), PAGE_RESULTS)
            familiar_ids = set(column_ids(window, "with")) | set(column_ids(window, "vs"))
            self.assertEqual(len(familiar_ids), 10)
            self.assertNotIn("100000001", familiar_ids)
            self.assertNotIn("100000002", familiar_ids)

            window._tab_buttons["team"].click()
            self.assertEqual(window._active_tab, "team")
            self.assertEqual(window.tab_stack.currentIndex(), 1)
            self.assertTrue(window._tab_buttons["team"].isChecked())
            self.assertFalse(window._tab_buttons["familiar"].isChecked())
            self.assertTrue(
                wait_until(lambda: len(window._team_stats) == 12 and not window._team_loading)
            )

            self.assertEqual(len(window.team_page.cards), 12)
            self.assertEqual(
                team_column_ids(window, "with"),
                ["100000001", "100000002", "100000006", "100000003", "100000005", "100000004"],
            )
            self.assertEqual(
                team_column_ids(window, "vs"),
                ["100000011", "100000010", "100000007", "100000012", "100000009", "100000008"],
            )
            self.assertEqual(window.team_page._column_count["with"].text(), "\u00b7 6")
            self.assertEqual(window.team_page._column_count["vs"].text(), "\u00b7 6")
            self.assertTrue(window.team_page._unknown_widget.isHidden())
            self.assertEqual(window.count_badge.text(), "12")
            self.assertTrue(window._legend_with.isHidden())
            self.assertTrue(window._legend_vs.isHidden())
            self.assertEqual(window._strip_info.text(), "Статистика команд")

            # The shared-history tab is untouched: same cards, no me/party.
            self.assertEqual(
                set(window._cards),
                familiar_ids,
            )
            self.assertEqual(window.stack.currentIndex(), PAGE_RESULTS)

            me_card = window.team_page.cards["100000001"]
            self.assertTrue(me_card.local)
            me_badges = [
                w for w in me_card._player_cell.findChildren(QLabel)
                if w.objectName() == "TeamBadgeLocal"
            ]
            self.assertEqual(len(me_badges), 1)
            # Table rows are compact by default; details expand on click.
            self.assertTrue(me_card._content.isHidden())
            self.assertIn("%", me_card._season_label.text())
            self.assertIn("игр", me_card._season_label.text())
            self.assertIn("%", me_card._last10_label.text())
            self.assertIn("\u2013", me_card._last10_label.text())
            self.assertTrue(me_card._total_label.text().startswith("Всего "))
            self.assertNotEqual(me_card._rank_label.text(), "\u2014")
            self.assertNotEqual(me_card._hero_main.text(), "\u2014")
            self.assertIn("%", me_card._hero_main.text())
            self.assertIn("\u25be", me_card._hero_more.text())
            self.assertNotEqual(me_card._parry_label.text(), "\u2014")
            self.assertNotEqual(me_card._hs_label.text(), "\u2014")
            self.assertNotEqual(me_card._acc_label.text(), "\u2014")
            self.assertIn("Парирование:", me_card._recent_label.text())
            self.assertIn("Хэдшоты:", me_card._recent_label.text())
            self.assertTrue(me_card.hero_rows)
            self.assertTrue(any(row.items_label is not None for row in me_card.hero_rows))

            me_card.toggle_expanded()
            self.assertFalse(me_card._content.isHidden())
            self.assertIn("\u25b4", me_card._hero_more.text())
            self.assertIn("Герои за сезон (", me_card._details_title.text())
            me_card.toggle_expanded()
            self.assertTrue(me_card._content.isHidden())

            party_card = window.team_page.cards["100000002"]
            self.assertTrue(party_card.party)

            # Switching back restores the familiar strip and badge.
            window._tab_buttons["familiar"].click()
            self.assertEqual(window._active_tab, "familiar")
            self.assertEqual(window.tab_stack.currentIndex(), 0)
            self.assertEqual(window.count_badge.text(), "10")
            self.assertFalse(window._legend_with.isHidden())
            self.assertFalse(window._legend_vs.isHidden())
        finally:
            window._closing = True

    def test_team_tab_row_expands_with_heroes_and_builds(self) -> None:
        from app.demo import demo_team_stats
        from app.ui.team_tab import TeamStatsRow

        stats = demo_team_stats("100000001")
        self.assertGreater(len(stats["heroes"]), 1)
        row = TeamStatsRow({"id": "100000001", "name": "Me", "side": "with", "local": True})
        row.set_result(stats)
        self.assertEqual(len(row.hero_rows), len(stats["heroes"]))
        self.assertTrue(row._content.isHidden())
        self.assertIn("\u25be", row._hero_more.text())
        self.assertIn(f"+{len(stats['heroes']) - 1}", row._hero_more.text())
        self.assertIn(stats["heroes"][0]["name"], row._hero_main.text())
        self.assertTrue(any(hero.items_label is not None for hero in row.hero_rows))

        row.toggle_expanded()
        self.assertFalse(row._content.isHidden())
        self.assertIn("\u25b4", row._hero_more.text())
        self.assertEqual(row._details_title.text(), f"Герои за сезон ({len(stats['heroes'])})")
        self.assertIn("За 10 матчей:", row._recent_label.text())

        row.toggle_expanded()
        self.assertTrue(row._content.isHidden())
        self.assertIn("\u25be", row._hero_more.text())

        # While loading there is nothing to expand.
        loading = TeamStatsRow({"id": "100000005", "name": "Ally", "side": "with"})
        loading.toggle_expanded()
        self.assertTrue(loading._content.isHidden())
        self.assertIn("Загружаем", loading._status_label.text())
        loading.set_result(stats)
        self.assertTrue(loading._status_label.isHidden())
        self.assertTrue(loading._content.isHidden())

    def test_team_tab_errors_are_cached_and_force_refresh_retries(self) -> None:
        roster = roster_with([
            ("100000005", "AllyThree", "TeamFriendly", False),
            ("100000007", "EnemyOne", "TeamEnemy", False),
        ])
        window = make_window(roster)
        self.addCleanup(close_window, window)
        try:
            calls: list[tuple[str, bool]] = []

            def fake_request(pid, callback, force=False):
                calls.append((pid, bool(force)))
                callback(None, "http 500")

            window.core.request_team_stats = fake_request
            window._tab_buttons["team"].click()
            self.assertEqual(sorted(pid for pid, _ in calls), ["100000001", "100000005", "100000007"])
            for card in window.team_page.cards.values():
                self.assertIn("Статистика недоступна", card._status_label.text())
                self.assertTrue(card._content.isHidden())

            # Errors are remembered: a normal refresh does not hammer the API.
            calls.clear()
            window._ensure_team_tab()
            self.assertEqual(calls, [])

            # Force refresh retries every player.
            window._ensure_team_tab(force=True)
            self.assertEqual(sorted(pid for pid, _ in calls), ["100000001", "100000005", "100000007"])
            self.assertTrue(all(force for _, force in calls))

            # A late success replaces the error state.
            from app.demo import demo_team_stats

            window._on_team_ready("100000005", demo_team_stats("100000005"), None)
            card = window.team_page.cards["100000005"]
            self.assertIsNotNone(card.stats)
            self.assertTrue(card._content.isHidden())
            self.assertTrue(card._status_label.isHidden())
            self.assertNotEqual(card._hero_main.text(), "\u2014")
            self.assertNotIn("100000005", window._team_errors)
        finally:
            window._closing = True

    def test_team_tab_rebuilds_on_roster_change(self) -> None:
        roster = roster_with([
            ("100000005", "AllyThree", "TeamFriendly", False),
            ("100000007", "EnemyOne", "TeamEnemy", False),
        ])
        window = make_window(roster)
        self.addCleanup(close_window, window)
        try:
            window._tab_buttons["team"].click()
            self.assertTrue(
                wait_until(lambda: len(window._team_stats) == 3 and not window._team_loading)
            )
            self.assertEqual(sorted(window.team_page.cards), ["100000001", "100000005", "100000007"])

            new_roster = roster_with([
                ("100000006", "AllyFour", "TeamFriendly", False),
                ("100000008", "EnemyTwo", "TeamEnemy", False),
            ])
            self.assertTrue(window.core.handle_roster(new_roster))
            window.refresh()
            self.assertTrue(
                wait_until(
                    lambda: sorted(window.team_page.cards) == ["100000001", "100000006", "100000008"]
                    and len(window._team_stats) == 3
                    and not window._team_loading
                )
            )
            self.assertEqual(team_column_ids(window, "with"), ["100000001", "100000006"])
            self.assertEqual(team_column_ids(window, "vs"), ["100000008"])
            self.assertNotIn("100000005", window._team_stats)
        finally:
            window._closing = True

    def test_team_tab_waiting_and_unknown_side(self) -> None:
        from app.core import Core
        from app.demo import DemoService
        from app.ui.main_window import MainWindow

        core = Core(DemoService())
        window = MainWindow(core, demo=False)
        self.addCleanup(close_window, window)
        try:
            window._tab_buttons["team"].click()
            self.assertEqual(window.team_page.cards, {})
            self.assertTrue(window.team_page.scroll.isHidden())
            self.assertFalse(window.team_page._empty_label.isHidden())
            self.assertIn("Датчик не найден", window.team_page._empty_label.text())
            core.handle_hello()
            window._team_roster_key = None
            window.refresh()
            self.assertIn("Ожидание матча", window.team_page._empty_label.text())
        finally:
            window._closing = True

        roster = roster_with([
            ("100000005", "AllyThree", "TeamFriendly", False),
            ("100000009", "UnknownSide", "", False),
        ])
        window2 = make_window(roster)
        self.addCleanup(close_window, window2)
        try:
            window2._tab_buttons["team"].click()
            self.assertTrue(
                wait_until(lambda: len(window2._team_stats) == 3 and not window2._team_loading)
            )
            self.assertFalse(window2.team_page._unknown_widget.isHidden())
            self.assertEqual(team_column_ids(window2, ""), ["100000009"])
            self.assertEqual(window2.team_page._column_count[""].text(), "\u00b7 1")
        finally:
            window2._closing = True


if __name__ == "__main__":
    unittest.main()
