"""Local per-player notes, stored in ``notes.json`` in the app data directory.

Notes are keyed by the player's Deadlock account id (the same id the sensor
reads from the scoreboard), not by nickname, so they survive nickname changes
and are found again whenever the player shows up in a future match.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import Any, Callable

from . import config

ID_RE = re.compile(r"^[0-9]{3,12}$")


def clean_note(text: Any) -> str:
    """Normalise line endings, trim and cap a note at ``NOTE_MAX_LEN``."""
    if text is None:
        return ""
    value = str(text).replace("\r\n", "\n").replace("\r", "\n").strip()
    if len(value) > config.NOTE_MAX_LEN:
        value = value[: config.NOTE_MAX_LEN].rstrip()
    return value


def valid_player_id(player_id: Any) -> bool:
    return bool(ID_RE.match(str(player_id or "")))


class NotesStore:
    """Mapping ``player_id -> note`` with atomic persistence to a JSON file.

    ``path=None`` keeps notes in memory only (used by demo mode and tests).
    The store is intentionally simple and not thread-safe: use it from the UI
    thread only.
    """

    def __init__(
        self,
        path: str | os.PathLike[str] | None = None,
        now: Callable[[], float] | None = None,
    ) -> None:
        self.path = Path(path) if path is not None else None
        self._now = now or time.time
        self._notes: dict[str, dict[str, Any]] = {}
        self._load()

    # ---- loading / saving ---------------------------------------------------

    def _load(self) -> None:
        if self.path is None:
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        entries = raw.get("notes") if isinstance(raw, dict) else None
        if not isinstance(entries, dict):
            return
        for raw_id, item in entries.items():
            pid = str(raw_id)
            if not valid_player_id(pid) or not isinstance(item, dict):
                continue
            text = clean_note(item.get("text"))
            if not text:
                continue
            try:
                updated_at = float(item.get("updated_at") or 0.0)
            except (TypeError, ValueError):
                updated_at = 0.0
            self._notes[pid] = {
                "text": text,
                "name": str(item.get("name") or "")[:64],
                "updated_at": updated_at,
            }

    def _save(self) -> None:
        if self.path is None:
            return
        data = json.dumps({"version": 1, "notes": self._notes}, ensure_ascii=False, indent=2)
        tmp = self.path.with_name(self.path.name + ".tmp")
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp.write_text(data, encoding="utf-8")
            os.replace(tmp, self.path)
        except OSError:
            try:
                tmp.unlink()
            except OSError:
                pass
            raise

    # ---- reading ------------------------------------------------------------

    def get(self, player_id: Any) -> str:
        item = self._notes.get(str(player_id or ""))
        return str(item["text"]) if item else ""

    def has(self, player_id: Any) -> bool:
        return bool(self.get(player_id))

    def name_of(self, player_id: Any) -> str:
        item = self._notes.get(str(player_id or ""))
        return str(item["name"]) if item else ""

    def updated_at(self, player_id: Any) -> float:
        item = self._notes.get(str(player_id or ""))
        return float(item["updated_at"]) if item else 0.0

    def items(self) -> dict[str, str]:
        return {pid: str(item["text"]) for pid, item in self._notes.items()}

    def count(self) -> int:
        return len(self._notes)

    # ---- writing ------------------------------------------------------------

    def set_note(self, player_id: Any, text: Any, name: Any = "") -> bool:
        """Create, update or (for empty text) delete a note.

        Returns True when something changed. Raises ``ValueError`` for a bad
        player id and ``OSError`` when the notes file cannot be written (the
        in-memory state is rolled back in that case).
        """
        pid = str(player_id or "")
        if not valid_player_id(pid):
            raise ValueError(f"bad player id: {player_id!r}")
        value = clean_note(text)
        display_name = str(name or "")[:64]
        old = self._notes.get(pid)

        if not value:
            if old is None:
                return False
            del self._notes[pid]
            try:
                self._save()
            except OSError:
                self._notes[pid] = old
                raise
            return True

        if old is not None and old.get("text") == value and (
            not display_name or old.get("name") == display_name
        ):
            return False

        entry = {"text": value, "name": display_name or (old or {}).get("name", ""), "updated_at": float(self._now())}
        self._notes[pid] = entry
        try:
            self._save()
        except OSError:
            if old is None:
                self._notes.pop(pid, None)
            else:
                self._notes[pid] = old
            raise
        return True
