"""Tiny persistent preferences file (always-on-top, window geometry)."""
from __future__ import annotations

import base64
import json
from typing import Any

from . import config


def _path():
    return config.data_dir() / "settings.json"


def load() -> dict[str, Any]:
    try:
        data = json.loads(_path().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save(data: dict[str, Any]) -> None:
    try:
        _path().write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass


def geometry_bytes(settings: dict[str, Any]) -> bytes | None:
    raw = settings.get("geometry")
    if not isinstance(raw, str) or not raw:
        return None
    try:
        return base64.b64decode(raw.encode("ascii"))
    except (ValueError, TypeError):
        return None


def set_geometry(settings: dict[str, Any], qt_geometry: Any) -> None:
    try:
        raw = bytes(qt_geometry)
        settings["geometry"] = base64.b64encode(raw).decode("ascii")
    except Exception:  # noqa: BLE001 - geometry is a nicety, never fail on it
        pass
