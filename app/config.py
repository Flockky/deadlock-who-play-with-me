"""Configuration constants for the standalone app.

The cache/API constants mirror the original helper page (helper/index.html) so the
standalone app keeps the same caching and "last shared match" behaviour.
"""
from __future__ import annotations

import os
from pathlib import Path

APP_NAME = "Deadlock Teammates"
APP_VERSION = "1.2.1"

# Local bridge between the in-game sensor mod and this app (localhost only).
BRIDGE_HOST = "127.0.0.1"
BRIDGE_PORT = int(os.environ.get("DT_BRIDGE_PORT", "27341"))
# HTTPS listener used by the sensor (Deadlock's HTML panel loads only https://).
BRIDGE_HTTPS_PORT = int(os.environ.get("DT_BRIDGE_HTTPS_PORT", "27342"))

API_BASE = "https://api.deadlock-api.com/v1/players/"
MATCH_API = "https://api.deadlock-api.com/v1/matches/"
ASSETS_API = "https://api.deadlock-api.com/v1/assets/heroes"
RANKS_API = "https://api.deadlock-api.com/v1/assets/ranks"
ITEMS_API = "https://api.deadlock-api.com/v1/assets/items"
SEASONS_API = "https://api.deadlock-api.com/v1/assets/ranked-seasons"

MODES = ("normal", "street_brawl")

STATS_TTL = 2 * 60 * 1000
HERO_TTL = 24 * 60 * 60 * 1000
META_TTL = 7 * 24 * 60 * 60 * 1000
SESSION_TTL = 10 * 60 * 1000
ROSTER_TTL = 24 * 60 * 60 * 1000
ROSTER_MAX = 15

# Team stats tab: how many recent matches are inspected for parry/headshot
# percentages and final item builds, and how long the computed stats are cached.
TEAM_RECENT_MATCHES = 10
TEAM_STATS_TTL = 10 * 60 * 1000
SEASONS_TTL = 24 * 60 * 60 * 1000
ITEMS_TTL = 24 * 60 * 60 * 1000
RANKS_TTL = 24 * 60 * 60 * 1000

# How many shared matches one player card can expand into. The API lists are
# usually much shorter; the cap only protects the UI and the metadata request.
PROFILE_MAX_ROWS = 50

# Maximum length of a local player note, characters.
NOTE_MAX_LEN = 1000

STATS_PREFIX = "who_stats_v3_"
META_PREFIX = "who_meta_v1_"
SESSION_KEY = "who_session_roster_v5"
HERO_KEY = "who_heroes_v1"
ROSTER_PREFIX = "who_rosters_v2_"

# Team stats tab cache keys.
TEAM_STATS_PREFIX = "team_stats_v1_"
SEASONS_KEY = "team_seasons_v1"
ITEMS_KEY = "team_items_v1"
RANKS_KEY = "team_ranks_v1"

# Seconds without a bridge heartbeat before the sensor is treated as disconnected.
HEARTBEAT_TIMEOUT = 8.0
# Seconds before an automatic retry after a failed history request.
RETRY_DELAY = 15.0
# Maximum accepted POST body size for the local bridge.
MAX_BODY_BYTES = 256 * 1024


def data_dir() -> Path:
    """Return the directory for cache/settings and make sure it exists."""
    override = os.environ.get("DT_DATA_DIR")
    if override:
        path = Path(override)
    else:
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        path = Path(base) / "DeadlockTeammates"
    path.mkdir(parents=True, exist_ok=True)
    return path
