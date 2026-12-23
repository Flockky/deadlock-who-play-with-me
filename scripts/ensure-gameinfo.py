"""Enable game/citadel/addons in Deadlock's gameinfo.gi without changing the file size.

Steam's quick launch check restores gameinfo.gi when its size differs from the depot
version. The addon block is therefore balanced by trimming the same number of bytes
from the end of a harmless // comment line, keeping the KeyValues content valid and
the file length identical to stock.

Usage:
    python scripts/ensure-gameinfo.py [--gameinfo PATH]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.sensor_install import enable_gameinfo  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gameinfo", type=Path, help="Path to Deadlock's game/citadel/gameinfo.gi")
    args = parser.parse_args()
    result = enable_gameinfo(args.gameinfo)
    message = str(result.get("message") or "")
    if result.get("ok") and result.get("changed") and result.get("backup"):
        message += f" (backup: {Path(result['backup']).name})"
    print(message)
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
