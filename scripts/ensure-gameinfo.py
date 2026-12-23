"""Enable game/citadel/addons in Deadlock's gameinfo.gi without changing the file size.

Steam's quick launch check restores gameinfo.gi when its size differs from the depot
version. The addon block is therefore balanced by trimming the same number of bytes
from the end of a harmless // comment line, keeping the KeyValues content valid and the
file length identical to stock.

Usage:
    python scripts/ensure-gameinfo.py [--gameinfo PATH]
"""
import argparse
import shutil
import sys
import time
from pathlib import Path

BACKUP_DIR = Path(__file__).resolve().parent.parent / "backup"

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


def find_gameinfo() -> Path | None:
    """Try the Windows registry and common Steam library locations."""
    candidates: list[Path] = []
    try:
        import winreg

        for hive, key in (
            (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam"),
        ):
            try:
                with winreg.OpenKey(hive, key) as handle:
                    steam_path, _ = winreg.QueryValueEx(handle, "SteamPath")
                    candidates.append(
                        Path(steam_path) / "steamapps" / "common" / "Deadlock" / "game" / "citadel" / "gameinfo.gi"
                    )
            except OSError:
                pass
    except ImportError:
        pass

    for root in ("C:", "D:", "E:", "F:"):
        candidates.append(Path(root) / "SteamLibrary" / "steamapps" / "common" / "Deadlock" / "game" / "citadel" / "gameinfo.gi")
        candidates.append(Path(root) / "Steam" / "steamapps" / "common" / "Deadlock" / "game" / "citadel" / "gameinfo.gi")
        candidates.append(Path(root) / "Program Files (x86)" / "Steam" / "steamapps" / "common" / "Deadlock" / "game" / "citadel" / "gameinfo.gi")

    for candidate in candidates:
        if candidate.exists():
            return candidate
    return None


def has_all_lines(data: bytes) -> bool:
    return (
        b"citadel/addons" in data
        and b"\t\t\tMod\t\t\t\tcitadel" in data
        and b"\t\t\tWrite\t\t\t\tcitadel" in data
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
        raise RuntimeError("No long enough comment line to trim")
    # Prefer a comment inside the FileSystem block, otherwise the top-most one.
    preferred = [c for c in candidates if b"These currently hold" in lines[c[1]]]
    candidates = preferred or candidates
    candidates.sort(key=lambda x: x[1])
    _, idx, pos = candidates[0]
    line = lines[idx]
    cut = len(line) - amount
    if cut < pos + 3:
        raise RuntimeError("Comment trim would remove the // marker")
    lines[idx] = line[:cut]
    return sep.join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gameinfo", type=Path, help="Path to Deadlock's game/citadel/gameinfo.gi")
    args = parser.parse_args()

    gameinfo = args.gameinfo or find_gameinfo()
    if not gameinfo:
        print("gameinfo.gi not found. Pass --gameinfo \"<Deadlock>\\game\\citadel\\gameinfo.gi\".")
        return 1
    if not gameinfo.exists():
        print(f"gameinfo.gi not found at {gameinfo}")
        return 1

    original = gameinfo.read_bytes()
    if has_all_lines(original):
        print(f"already enabled, size={len(original)} bytes")
        return 0
    if BASE_BLOCK not in original:
        print("SearchPaths 'Game citadel / Game core' block not found")
        return 1

    patched = original.replace(BASE_BLOCK, ADDON_BLOCK, 1)
    extra = len(patched) - len(original)
    patched = trim_comment(patched, extra)
    if len(patched) != len(original):
        print(f"size mismatch: original={len(original)} patched={len(patched)}")
        return 1

    BACKUP_DIR.mkdir(exist_ok=True)
    backup = BACKUP_DIR / f"gameinfo.gi.stock-{time.strftime('%Y%m%d-%H%M%S')}"
    shutil.copy2(gameinfo, backup)
    try:
        gameinfo.write_bytes(patched)
    except PermissionError:
        print("Cannot write gameinfo.gi: close Deadlock completely and run the script again.")
        return 1
    print(f"enabled addons with size preserved: {len(original)} bytes (backup: {backup.name})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
