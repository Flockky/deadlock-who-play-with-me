"""One-click sensor installation into Deadlock.

The desktop app can look up the Deadlock installation (Steam registry and
``libraryfolders.vdf``), copy the bundled ``WhoSensor.vpk`` into
``game/citadel/addons`` under a suitable ``pakNN_dir.vpk`` name, and enable the
addons folder in ``gameinfo.gi`` without changing the file size.

Pak selection rules (the same ones described in README):
  * the sensor must have a free number from 01 to 99;
  * if another addon also ships ``citadel_hud_top_bar.xml``, the sensor number
    must be lower than that addon's number (a lower pak number wins in Deadlock);
  * a sensor that is already installed and not overridden by another layout mod
    is left untouched (this also protects a user-specific QOL-merged sensor).
"""
from __future__ import annotations

import ctypes
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Callable

from . import config

PAK_RE = re.compile(r"^pak(\d{1,2})_dir\.vpk$", re.IGNORECASE)
GAME_PROCESSES = ("deadlock.exe", "deadlock_x64.exe")
TOP_BAR_NEEDLE = b"citadel_hud_top_bar"
SENSOR_NEEDLE = b"who_sensor"
ADDONS_REL = Path("game") / "citadel" / "addons"
GAMEINFO_REL = Path("game") / "citadel" / "gameinfo.gi"

BASE_BLOCK = (
    b"\t\t\tGame\t\t\t\tcitadel\r\n"
    b"\t\t\tGame\t\t\t\tcore"
)
ADDON_BLOCK = (
    b"\t\t\tMod\t\t\t\tcitadel\r\n"
    b"\t\t\tWrite\t\t\t\tcitadel\r\n"
    b"\t\t\tGame\t\t\t\tcitadel/addons\r\n"
    b"\t\t\tGame\t\t\t\tcitadel\r\n"
    b"\t\t\tGame\t\t\t\tcore"
)

_COMMON_STEAM_ROOTS = (
    r"C:\Program Files (x86)\Steam",
    r"C:\Program Files\Steam",
    r"C:\Steam",
    r"D:\Steam",
    r"D:\SteamLibrary",
    r"E:\Steam",
    r"E:\SteamLibrary",
    r"F:\Steam",
    r"F:\SteamLibrary",
)


# ---- locating Deadlock -------------------------------------------------------


def sensor_vpk_path() -> Path:
    """Path to the sensor VPK bundled with the app (or ``dist/`` in source runs)."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        bundled = Path(meipass) / "assets" / "WhoSensor.vpk"
        if bundled.is_file():
            return bundled
    return Path(__file__).resolve().parent.parent / "dist" / "WhoSensor.vpk"


def normalize_deadlock_dir(value: Any) -> Path | None:
    """Accept a Deadlock root, its ``game``, ``citadel`` or ``addons`` subfolder."""
    if not value:
        return None
    try:
        path = Path(str(value)).expanduser()
    except (TypeError, ValueError):
        return None
    candidates = [path, *list(path.parents)[:3]]
    for candidate in candidates:
        citadel = candidate / "game" / "citadel"
        if (citadel / "gameinfo.gi").is_file() or (citadel / "addons").is_dir():
            return candidate
    return None


def parse_library_folders(text: str) -> list[str]:
    """Extract library paths from Steam's ``libraryfolders.vdf``."""
    paths: list[str] = []
    for match in re.finditer(r'"path"\s+"([^"]+)"', text, flags=re.IGNORECASE):
        raw = match.group(1).replace("\\\\", "\\")
        if raw and raw not in paths:
            paths.append(raw)
    return paths


def _registry_steam_roots() -> list[Path]:
    roots: list[Path] = []
    try:
        import winreg
    except ImportError:
        return roots
    lookups = (
        (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", ("SteamPath",)),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", ("InstallPath", "SteamPath")),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam", ("InstallPath", "SteamPath")),
    )
    for hive, key_name, value_names in lookups:
        try:
            with winreg.OpenKey(hive, key_name) as key:
                for value_name in value_names:
                    try:
                        value, _ = winreg.QueryValueEx(key, value_name)
                    except OSError:
                        continue
                    if value and Path(str(value)) not in roots:
                        roots.append(Path(str(value)))
        except OSError:
            continue
    return roots


def find_deadlock_dir(steam_roots: list[Any] | None = None) -> Path | None:
    """Find the Deadlock folder containing ``game/citadel/gameinfo.gi``."""
    override = os.environ.get("DT_DEADLOCK_DIR")
    if override:
        found = normalize_deadlock_dir(override)
        if found is not None:
            return found

    if steam_roots is None:
        roots: list[Path] = []
        for item in [*_registry_steam_roots(), *[Path(p) for p in _COMMON_STEAM_ROOTS]]:
            if item not in roots:
                roots.append(item)
    else:
        roots = [Path(item) for item in steam_roots]

    libraries: list[Path] = []
    for root in roots:
        vdf = root / "steamapps" / "libraryfolders.vdf"
        if vdf.is_file():
            try:
                text = vdf.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                text = ""
            for raw in parse_library_folders(text):
                lib = Path(raw)
                if lib not in libraries:
                    libraries.append(lib)
        if root not in libraries:
            libraries.append(root)

    for library in libraries:
        deadlock = library / "steamapps" / "common" / "Deadlock"
        if deadlock.is_dir():
            found = normalize_deadlock_dir(deadlock)
            if found is not None:
                return found
    return None


def find_gameinfo_path(deadlock_dir: Any = None) -> Path | None:
    root = normalize_deadlock_dir(deadlock_dir) if deadlock_dir else find_deadlock_dir()
    if root is None:
        return None
    gameinfo = root / GAMEINFO_REL
    return gameinfo if gameinfo.is_file() else None


def is_deadlock_running() -> bool:
    """True when Deadlock's game process is running (files must not be changed then)."""
    try:
        proc = subprocess.run(
            ["tasklist", "/FO", "CSV", "/NH"],
            capture_output=True,
            text=True,
            timeout=6,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError):
        return False
    running: set[str] = set()
    for line in (proc.stdout or "").splitlines():
        line = line.strip()
        if line.startswith('"'):
            running.add(line.split('","', 1)[0].strip('"').lower())
    return any(name in running for name in GAME_PROCESSES)


# ---- gameinfo.gi -------------------------------------------------------------


# gameinfo.gi uses tabs (older builds, CRLF) or spaces (current builds, LF);
# KeyValues also allows quoted values, so match any whitespace/quoting.
_RE_ADDON_PATH = re.compile(rb"(?mi)^[ \t]*Game[ \t]+(?:\"citadel/addons\"|citadel/addons)[ \t]*(?://[^\r\n]*)?\r?$")
_RE_MOD_CITADEL = re.compile(rb"(?mi)^[ \t]*Mod[ \t]+(?:\"citadel\"|citadel)[ \t]*(?://[^\r\n]*)?\r?$")
_RE_WRITE_CITADEL = re.compile(rb"(?mi)^[ \t]*Write[ \t]+(?:\"citadel\"|citadel)[ \t]*(?://[^\r\n]*)?\r?$")
_RE_BASE_BLOCK = re.compile(
    rb"(?mi)^(?P<indent>[ \t]*)Game(?P<sep>[ \t]+)citadel[ \t]*(?P<eol>\r?\n)"
    rb"(?P=indent)Game(?P=sep)core[ \t]*(?=\r?\n|$)"
)


def has_addon_lines(data: bytes) -> bool:
    """True when gameinfo.gi already mounts citadel/addons with Mod/Write access."""
    return bool(
        _RE_ADDON_PATH.search(data)
        and _RE_MOD_CITADEL.search(data)
        and _RE_WRITE_CITADEL.search(data)
    )


def trim_comment(data: bytes, amount: int) -> bytes:
    if amount <= 0:
        return data
    sep = b"\r\n" if b"\r\n" in data else b"\n"
    lines = data.split(sep)
    candidates = []
    for idx, line in enumerate(lines):
        pos = line.find(b"//")
        if pos < 0:
            continue
        # Only trim pure comment lines (leading whitespace + //).
        if line[:pos].strip(b" \t"):
            continue
        if len(line) - pos >= amount + 6:
            candidates.append((len(line), idx, pos))
    if not candidates:
        raise ValueError("No long enough comment line to trim")
    # Prefer a comment inside the FileSystem block, otherwise the top-most one.
    preferred = [c for c in candidates if b"These currently hold" in lines[c[1]]]
    candidates = preferred or candidates
    candidates.sort(key=lambda x: x[1])
    _, idx, pos = candidates[0]
    line = lines[idx]
    cut = len(line) - amount
    if cut < pos + 3:
        raise ValueError("Comment trim would remove the // marker")
    lines[idx] = line[:cut]
    return sep.join(lines)


def patch_gameinfo_bytes(data: bytes) -> bytes:
    """Return gameinfo bytes with the addons block inserted, size unchanged."""
    if has_addon_lines(data):
        return data
    match = _RE_BASE_BLOCK.search(data)
    if match is None:
        raise ValueError("SearchPaths 'Game citadel / Game core' block not found")
    indent = match.group("indent")
    sep = match.group("sep")
    eol = match.group("eol")
    insert = (
        indent + b"Mod" + sep + b"citadel" + eol
        + indent + b"Write" + sep + b"citadel" + eol
        + indent + b"Game" + sep + b"citadel/addons" + eol
    )
    patched = data[: match.start()] + insert + data[match.start():]
    extra = len(patched) - len(data)
    patched = trim_comment(patched, extra)
    if len(patched) != len(data):
        raise ValueError(f"size mismatch: original={len(data)} patched={len(patched)}")
    return patched


def _unique_backup_path(directory: Path) -> Path:
    stamp = time.strftime("%Y%m%d-%H%M%S")
    candidate = directory / f"gameinfo.gi.stock-{stamp}"
    counter = 2
    while candidate.exists():
        candidate = directory / f"gameinfo.gi.stock-{stamp}-{counter}"
        counter += 1
    return candidate


def _permission_error(deadlock_dir: Path | str | None = None, detail: str = "") -> dict[str, Any]:
    message = (
        "Нет прав на запись в папку Deadlock. Нажмите «Установить датчик» ещё раз "
        "и подтвердите запрос прав администратора."
    )
    if detail:
        message += f"\n{detail}"
    return {
        "ok": False,
        "error": "permission",
        "need_elevation": True,
        "deadlock_dir": str(deadlock_dir) if deadlock_dir else "",
        "message": message,
    }


def enable_gameinfo(gameinfo: Any = None) -> dict[str, Any]:
    """Enable ``citadel/addons`` in gameinfo.gi, keeping the file size intact."""
    path = Path(gameinfo) if gameinfo else find_gameinfo_path()
    if path is None or not path.is_file():
        return {
            "ok": False,
            "error": "gameinfo_missing",
            "message": "Не найден gameinfo.gi. Укажите папку Deadlock вручную.",
        }
    try:
        original = path.read_bytes()
    except PermissionError as exc:
        return _permission_error(path, str(exc))
    except OSError as exc:
        return {"ok": False, "error": "gameinfo_unreadable", "message": f"Не удалось прочитать gameinfo.gi: {exc}"}

    if has_addon_lines(original):
        return {
            "ok": True,
            "changed": False,
            "path": str(path),
            "backup": "",
            "message": "gameinfo.gi уже настроен (citadel/addons подключён).",
        }
    try:
        patched = patch_gameinfo_bytes(original)
    except ValueError as exc:
        return {"ok": False, "error": "gameinfo_patch", "message": f"Не удалось автоматически настроить gameinfo.gi: {exc}"}

    backup_path = ""
    try:
        backup_dir = config.data_dir() / "backup"
        backup_dir.mkdir(parents=True, exist_ok=True)
        backup = _unique_backup_path(backup_dir)
        shutil.copy2(path, backup)
        backup_path = str(backup)
    except OSError:
        # A backup is nice to have; do not block the installation because of it.
        backup_path = ""

    try:
        path.write_bytes(patched)
    except PermissionError as exc:
        return _permission_error(path.parent, str(exc))
    except OSError as exc:
        return {"ok": False, "error": "gameinfo_write", "message": f"Не удалось записать gameinfo.gi: {exc}"}
    return {
        "ok": True,
        "changed": True,
        "path": str(path),
        "backup": backup_path,
        "message": f"gameinfo.gi настроен, размер файла сохранён ({len(original)} байт).",
    }


# ---- pak selection and installation -----------------------------------------


def scan_addons(addons_dir: Path) -> list[dict[str, Any]]:
    """Inspect pakNN_dir.vpk files in addons for the top-bar layout and sensor."""
    paks: list[dict[str, Any]] = []
    if not addons_dir.is_dir():
        return paks
    for path in sorted(addons_dir.iterdir(), key=lambda p: p.name.lower()):
        match = PAK_RE.match(path.name)
        if not match or not path.is_file():
            continue
        try:
            data = path.read_bytes()
        except OSError:
            data = b""
        paks.append(
            {
                "name": path.name,
                "number": int(match.group(1)),
                "path": path,
                "has_top_bar": TOP_BAR_NEEDLE in data,
                "has_sensor": SENSOR_NEEDLE in data,
            }
        )
    return paks


def choose_sensor_slot(paks: list[dict[str, Any]]) -> dict[str, Any]:
    """Decide whether a sensor is already active, which pak number to use, or fail.

    Pak numbers are compared numerically: ``pak01`` overrides ``pak04`` when both
    contain the same file.  Only non-sensor addons that contain the top-bar layout
    compete with the sensor.
    """
    sensor_paks = sorted((p for p in paks if p["has_sensor"]), key=lambda p: p["number"])
    conflicting = sorted(
        (p for p in paks if p["has_top_bar"] and not p["has_sensor"]),
        key=lambda p: p["number"],
    )
    limit = conflicting[0]["number"] if conflicting else 100
    effective = [p for p in sensor_paks if p["number"] < limit]
    if effective:
        return {"action": "installed", "pak": effective[0], "conflicting": conflicting, "limit": limit}

    occupied = {p["number"] for p in paks}
    for number in range(1, min(limit, 100)):
        if number not in occupied:
            return {
                "action": "install",
                "number": number,
                "conflicting": conflicting,
                "limit": limit,
                "overridden_sensor": [p for p in sensor_paks if p["number"] >= limit],
            }
    return {
        "action": "conflict",
        "conflicting": conflicting,
        "sensor_paks": sensor_paks,
        "limit": limit,
    }


def _conflict_message(choice: dict[str, Any]) -> str:
    conflicting = choice.get("conflicting") or []
    sensor_paks = choice.get("sensor_paks") or []
    parts: list[str] = []
    if conflicting:
        names = ", ".join(p["name"] for p in conflicting[:3])
        parts.append(
            f"Верхнюю панель Deadlock уже меняет мод {names}; датчик должен иметь номер меньше, "
            "но свободных номеров меньше него нет."
        )
    else:
        parts.append("Не удалось подобрать свободный номер пака (pak01–pak99).")
    if sensor_paks:
        names = ", ".join(p["name"] for p in sensor_paks[:3])
        parts.append(f"Найденный датчик ({names}) перекрыт модом с меньшим номером.")
    parts.append("Отключите или переименуйте конфликтующий мод и повторите установку.")
    return " ".join(parts)


def install_sensor(
    deadlock_dir: Any = None,
    source_vpk: Any = None,
    running_check: Callable[[], bool] | None = None,
) -> dict[str, Any]:
    """Install the sensor into Deadlock and enable addons in gameinfo.gi.

    Returns a JSON-serialisable dict with ``ok``, ``message`` and diagnostics.
    If Windows rights are insufficient, ``ok`` is False with ``need_elevation``.
    """
    source = Path(source_vpk) if source_vpk else sensor_vpk_path()
    if not source.is_file():
        return {
            "ok": False,
            "error": "sensor_vpk_missing",
            "message": f"Не найден файл датчика WhoSensor.vpk ({source}). Пересоберите приложение.",
        }

    root = normalize_deadlock_dir(deadlock_dir) if deadlock_dir else find_deadlock_dir()
    if root is None:
        return {
            "ok": False,
            "error": "deadlock_not_found",
            "message": (
                "Deadlock не найден. Укажите папку с установленной игрой "
                "(например, steamapps\\common\\Deadlock)."
            ),
        }

    addons = root / ADDONS_REL
    gameinfo = root / GAMEINFO_REL
    if not gameinfo.is_file():
        return {
            "ok": False,
            "error": "gameinfo_missing",
            "deadlock_dir": str(root),
            "message": f"В папке Deadlock не найден game/citadel/gameinfo.gi: {root}",
        }

    checker = running_check or is_deadlock_running
    if checker():
        return {
            "ok": False,
            "error": "game_running",
            "deadlock_dir": str(root),
            "message": "Deadlock запущен. Полностью закройте игру и нажмите «Установить датчик» ещё раз.",
        }

    # Validate gameinfo before changing anything in the addons folder.
    try:
        original_gameinfo = gameinfo.read_bytes()
    except PermissionError as exc:
        return _permission_error(root, str(exc))
    except OSError as exc:
        return {"ok": False, "error": "gameinfo_unreadable", "deadlock_dir": str(root),
                "message": f"Не удалось прочитать gameinfo.gi: {exc}"}
    if not has_addon_lines(original_gameinfo):
        try:
            patch_gameinfo_bytes(original_gameinfo)
        except ValueError as exc:
            return {
                "ok": False,
                "error": "gameinfo_patch",
                "deadlock_dir": str(root),
                "message": f"Не удалось автоматически настроить gameinfo.gi: {exc}",
            }

    try:
        if not addons.is_dir():
            addons.mkdir(parents=True, exist_ok=True)
        paks = scan_addons(addons)
    except PermissionError as exc:
        return _permission_error(root, str(exc))
    except OSError as exc:
        return {"ok": False, "error": "addons_unreadable", "deadlock_dir": str(root),
                "message": f"Не удалось прочитать папку addons: {exc}"}

    choice = choose_sensor_slot(paks)
    if choice["action"] == "conflict":
        return {
            "ok": False,
            "error": "pak_conflict",
            "deadlock_dir": str(root),
            "message": _conflict_message(choice),
        }

    target = addons / choice["pak"]["name"] if choice["action"] == "installed" else addons / f"pak{choice['number']:02d}_dir.vpk"
    installed_now = False
    if choice["action"] == "install":
        tmp = target.with_name(target.name + ".dt-tmp")
        try:
            tmp.write_bytes(source.read_bytes())
            os.replace(tmp, target)
        except PermissionError as exc:
            try:
                tmp.unlink()
            except OSError:
                pass
            return _permission_error(root, str(exc))
        except OSError as exc:
            try:
                tmp.unlink()
            except OSError:
                pass
            return {"ok": False, "error": "copy_failed", "deadlock_dir": str(root),
                    "message": f"Не удалось скопировать датчик в addons: {exc}"}
        installed_now = True

    gi = enable_gameinfo(gameinfo)
    if not gi.get("ok"):
        if gi.get("need_elevation"):
            gi.setdefault("deadlock_dir", str(root))
        return gi

    pak_name = target.name
    warning = ""
    conflicting = choice.get("conflicting") or []
    if installed_now and conflicting:
        warning = (
            f"Мод {conflicting[0]['name']} тоже меняет верхнюю панель Deadlock. Датчик получил номер "
            "меньше, поэтому вместо панели этого мода будет стандартная верхняя панель с датчиком "
            "(виджеты мода в ней работать не будут)."
        )

    message = f"Датчик установлен: {pak_name}." if installed_now else f"Датчик уже установлен: {pak_name}."
    if gi.get("changed"):
        message += " gameinfo.gi настроен."
    return {
        "ok": True,
        "error": "",
        "deadlock_dir": str(root),
        "pak_name": pak_name,
        "pak_path": str(target),
        "installed": installed_now,
        "gameinfo_changed": bool(gi.get("changed")),
        "backup": gi.get("backup") or "",
        "warning": warning,
        "message": message,
    }


# ---- UAC elevation for write-protected game folders --------------------------


class _SHELLEXECUTEINFOW(ctypes.Structure):
    _fields_ = [
        ("cbSize", ctypes.c_ulong),
        ("fMask", ctypes.c_ulong),
        ("hwnd", ctypes.c_void_p),
        ("lpVerb", ctypes.c_wchar_p),
        ("lpFile", ctypes.c_wchar_p),
        ("lpParameters", ctypes.c_wchar_p),
        ("lpDirectory", ctypes.c_wchar_p),
        ("nShow", ctypes.c_int),
        ("hInstApp", ctypes.c_void_p),
        ("lpIDList", ctypes.c_void_p),
        ("lpClass", ctypes.c_wchar_p),
        ("hkeyClass", ctypes.c_void_p),
        ("dwHotKey", ctypes.c_ulong),
        ("hIconOrMonitor", ctypes.c_void_p),
        ("hProcess", ctypes.c_void_p),
    ]


def _run_elevated(exe: str, args: list[str], timeout_ms: int) -> tuple[int, int]:
    """Run a command with UAC; returns ``(exit_code, last_error)``.

    ``exit_code`` is -1 when the process was not started (``last_error`` holds
    the Win32 error, e.g. 1223 when the user cancelled UAC).
    """
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    info = _SHELLEXECUTEINFOW()
    info.cbSize = ctypes.sizeof(_SHELLEXECUTEINFOW)
    info.fMask = 0x00000040  # SEE_MASK_NOCLOSEPROCESS
    info.lpVerb = "runas"
    info.lpFile = exe
    info.lpParameters = subprocess.list2cmdline(args)
    info.nShow = 0  # SW_HIDE
    if not shell32.ShellExecuteExW(ctypes.byref(info)):
        return -1, ctypes.get_last_error()
    if not info.hProcess:
        return 0, 0
    try:
        wait = kernel32.WaitForSingleObject(ctypes.c_void_p(info.hProcess), int(timeout_ms))
        if wait != 0:  # WAIT_OBJECT_0
            kernel32.TerminateProcess(ctypes.c_void_p(info.hProcess), 1)
            return -1, 0
        code = ctypes.c_ulong(0)
        kernel32.GetExitCodeProcess(ctypes.c_void_p(info.hProcess), ctypes.byref(code))
        return int(code.value), 0
    finally:
        kernel32.CloseHandle(ctypes.c_void_p(info.hProcess))


def run_elevated_install(deadlock_dir: Any = None, timeout_ms: int = 120000) -> dict[str, Any]:
    """Install the sensor through a UAC-elevated helper process."""
    if os.name != "nt":
        return {"ok": False, "error": "not_windows", "message": "Установка датчика поддерживается только в Windows."}
    result_path = Path(tempfile.gettempdir()) / f"deadlock-teammates-install-{os.getpid()}-{int(time.time() * 1000)}.json"
    try:
        if result_path.exists():
            result_path.unlink()
    except OSError:
        pass
    if getattr(sys, "frozen", False):
        exe = sys.executable
        args = ["--install-sensor", "--install-result", str(result_path)]
    else:
        exe = sys.executable
        args = ["-m", "app", "--install-sensor", "--install-result", str(result_path)]
    if deadlock_dir:
        args += ["--deadlock-dir", str(deadlock_dir)]
    try:
        exit_code, last_error = _run_elevated(exe, args, timeout_ms)
    except Exception as exc:  # noqa: BLE001 - report any shell failure as a dialog
        return {"ok": False, "error": "elevation_failed", "message": f"Не удалось запросить права администратора: {exc}"}
    if exit_code < 0:
        if last_error == 1223:  # ERROR_CANCELLED
            return {
                "ok": False,
                "error": "cancelled",
                "message": "Установка отменена: для записи в папку Deadlock нужны права администратора.",
            }
        if last_error == 0:
            return {"ok": False, "error": "elevated_timeout", "message": "Установка не завершилась вовремя."}
        return {
            "ok": False,
            "error": "elevation_failed",
            "message": f"Не удалось запустить установку с правами администратора (код {last_error}).",
        }
    data: Any = None
    try:
        if result_path.is_file():
            data = json.loads(result_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = None
    finally:
        try:
            result_path.unlink()
        except OSError:
            pass
    if isinstance(data, dict):
        return data
    return {
        "ok": False,
        "error": "elevated_failed",
        "message": f"Установка с правами администратора не завершилась (код {exit_code}).",
    }


def install_with_elevation(deadlock_dir: Any = None, source_vpk: Any = None) -> dict[str, Any]:
    """Try a normal install; if Windows denies writing, retry through UAC."""
    result = install_sensor(deadlock_dir=deadlock_dir, source_vpk=source_vpk)
    if not result.get("ok") and result.get("need_elevation"):
        result = run_elevated_install(deadlock_dir)
    return result
