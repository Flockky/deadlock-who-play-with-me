"""Tests for the local per-player notes store (JSON persistence, edit/delete)."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app import config
from app.notes import NotesStore, clean_note, valid_player_id


class Clock:
    def __init__(self, value: float = 100.0) -> None:
        self.value = value

    def __call__(self) -> float:
        return self.value


class CleanNoteTests(unittest.TestCase):
    def test_normalises_line_endings_and_trims(self) -> None:
        self.assertEqual(clean_note("  a\r\nb\rc  "), "a\nb\nc")
        self.assertEqual(clean_note("   "), "")
        self.assertEqual(clean_note(None), "")

    def test_caps_length(self) -> None:
        long_text = "я" * (config.NOTE_MAX_LEN + 50)
        self.assertEqual(len(clean_note(long_text)), config.NOTE_MAX_LEN)

    def test_valid_player_id(self) -> None:
        self.assertTrue(valid_player_id("1513237019"))
        self.assertTrue(valid_player_id("123"))
        self.assertFalse(valid_player_id("abc"))
        self.assertFalse(valid_player_id(""))
        self.assertFalse(valid_player_id("12"))
        self.assertFalse(valid_player_id("1234567890123"))
        self.assertFalse(valid_player_id(None))


class NotesStoreTests(unittest.TestCase):
    def test_in_memory_create_edit_delete(self) -> None:
        clock = Clock()
        store = NotesStore(None, now=clock)
        self.assertEqual(store.get("123"), "")
        self.assertFalse(store.has("123"))
        self.assertEqual(store.updated_at("123"), 0.0)

        self.assertTrue(store.set_note("123", "  Первая заметка  ", "Player"))
        self.assertEqual(store.get("123"), "Первая заметка")
        self.assertTrue(store.has("123"))
        self.assertEqual(store.name_of("123"), "Player")
        self.assertEqual(store.updated_at("123"), 100.0)
        self.assertEqual(store.count(), 1)

        clock.value = 200.0
        self.assertTrue(store.set_note("123", "Вторая", "Player"))
        self.assertEqual(store.get("123"), "Вторая")
        self.assertEqual(store.updated_at("123"), 200.0)
        self.assertFalse(store.set_note("123", "Вторая", "Player"), "unchanged note is not rewritten")
        self.assertFalse(store.set_note("123", "Вторая", ""), "empty name keeps the stored one")

        self.assertEqual(store.items(), {"123": "Вторая"})
        self.assertTrue(store.set_note("123", "   "))
        self.assertFalse(store.has("123"))
        self.assertEqual(store.count(), 0)
        self.assertFalse(store.set_note("123", ""), "deleting a missing note changes nothing")

    def test_invalid_id_raises_value_error(self) -> None:
        store = NotesStore(None)
        with self.assertRaises(ValueError):
            store.set_note("bad", "text")
        with self.assertRaises(ValueError):
            store.set_note("", "text")
        self.assertEqual(store.count(), 0)

    def test_persists_unicode_and_survives_reload(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sub" / "notes.json"
            store = NotesStore(path)
            store.set_note("100000003", "Привет, мир!\nВторая строка", "AllyOne")
            self.assertTrue(path.exists())
            self.assertFalse((path.parent / "notes.json.tmp").exists())
            raw = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(raw["notes"]["100000003"]["text"], "Привет, мир!\nВторая строка")
            self.assertEqual(raw["notes"]["100000003"]["name"], "AllyOne")

            again = NotesStore(path)
            self.assertEqual(again.get("100000003"), "Привет, мир!\nВторая строка")
            self.assertEqual(again.name_of("100000003"), "AllyOne")
            self.assertEqual(again.items(), {"100000003": "Привет, мир!\nВторая строка"})

            again.set_note("100000003", "Изменённая")
            reloaded = NotesStore(path)
            self.assertEqual(reloaded.get("100000003"), "Изменённая")
            self.assertEqual(reloaded.name_of("100000003"), "AllyOne", "name survives an edit without a new name")

            reloaded.set_note("100000003", "")
            self.assertEqual(NotesStore(path).count(), 0)

    def test_bad_file_and_bad_entries_are_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "notes.json"
            path.write_text("{not json", encoding="utf-8")
            self.assertEqual(NotesStore(path).count(), 0)

            path.write_text("[]", encoding="utf-8")
            self.assertEqual(NotesStore(path).count(), 0)

            payload = {
                "version": 1,
                "notes": {
                    "bad": {"text": "x"},
                    "123": "junk",
                    "456": {"text": "   "},
                    "789": {"text": "ок", "name": "N" * 100, "updated_at": "oops"},
                },
            }
            path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            store = NotesStore(path)
            self.assertEqual(store.items(), {"789": "ок"})
            self.assertEqual(store.updated_at("789"), 0.0)
            self.assertEqual(len(store.name_of("789")), 64)

    def test_failed_save_rolls_back_memory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = NotesStore(Path(tmp) / "notes.json")
            store.set_note("123", "old")
            with mock.patch.object(store, "_save", side_effect=OSError("disk full")):
                with self.assertRaises(OSError):
                    store.set_note("123", "new")
                self.assertEqual(store.get("123"), "old")
                with self.assertRaises(OSError):
                    store.set_note("123", "")
                self.assertEqual(store.get("123"), "old")
                with self.assertRaises(OSError):
                    store.set_note("456", "fresh")
                self.assertEqual(store.get("456"), "")


if __name__ == "__main__":
    unittest.main()
