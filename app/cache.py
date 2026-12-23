"""Small JSON-file cache with TTL entries (a drop-in for the helper's localStorage)."""
from __future__ import annotations

import copy
import json
import os
import threading
import time
from pathlib import Path
from typing import Any, Callable


class JsonCache:
    def __init__(self, path: Path | None = None, now: Callable[[], float] | None = None) -> None:
        self.path = Path(path) if path else None
        self._now = now or time.time
        self._lock = threading.RLock()
        self._data: dict[str, dict[str, Any]] = {}
        self._dirty = False
        if self.path and self.path.exists():
            try:
                loaded = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    self._data = {
                        k: v for k, v in loaded.items()
                        if isinstance(v, dict) and isinstance(v.get("at"), (int, float)) and "data" in v
                    }
            except (OSError, ValueError):
                self._data = {}

    def _now_ms(self) -> int:
        return int(self._now() * 1000)

    def read(self, key: str, ttl_ms: float) -> Any:
        """Return cached data if it exists and is not older than ttl_ms, else None."""
        with self._lock:
            entry = self._data.get(key)
            if not isinstance(entry, dict):
                return None
            at = entry.get("at")
            if not isinstance(at, (int, float)):
                return None
            if self._now_ms() - at > ttl_ms:
                return None
            return copy.deepcopy(entry.get("data"))

    def write(self, key: str, data: Any, save: bool = True) -> None:
        with self._lock:
            self._data[key] = {"at": self._now_ms(), "data": copy.deepcopy(data)}
            self._dirty = True
            if save:
                self._save_locked()

    def save(self) -> None:
        with self._lock:
            self._save_locked()

    def _save_locked(self) -> None:
        if not self.path or not self._dirty:
            return
        self._dirty = False
        tmp = self.path.with_name(self.path.name + ".tmp")
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp.write_text(json.dumps(self._data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
            os.replace(tmp, self.path)
        except OSError:
            # A cache write failure must never break the app.
            pass
