"""SQLite database helper for Park Prahari.

All records stored here are mock data for the hackathon prototype.
"""
# hi. i am new contributor

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

from dotenv import load_dotenv

from backend.services.nepal import normalise_plate

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")

DEFAULT_DB_PATH = PROJECT_ROOT / os.getenv("DB_PATH", "data/park_prahari.db")

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS owners (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    plate TEXT NOT NULL UNIQUE,
    plate_key TEXT NOT NULL UNIQUE,
    plate_en TEXT NOT NULL DEFAULT '',
    plate_ne TEXT NOT NULL DEFAULT '',
    full_name TEXT NOT NULL,
    phone TEXT NOT NULL,
    vehicle_type TEXT NOT NULL DEFAULT 'bike',
    telegram_chat_id TEXT,
    is_mock INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS parking_spots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    area TEXT NOT NULL DEFAULT '',
    address TEXT NOT NULL,
    type TEXT NOT NULL DEFAULT 'open lot',
    lat REAL NOT NULL,
    lng REAL NOT NULL,
    capacity INTEGER NOT NULL DEFAULT 20,
    free_spots INTEGER NOT NULL DEFAULT 10,
    is_free INTEGER NOT NULL DEFAULT 1,
    fee_note TEXT NOT NULL DEFAULT 'Demo rate',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS zones (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    location TEXT NOT NULL,
    zone_type TEXT NOT NULL CHECK(zone_type IN ('no_parking', 'footpath')),
    warn_seconds INTEGER NOT NULL DEFAULT 10,
    lat REAL NOT NULL,
    lng REAL NOT NULL,
    active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS violations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    track_id TEXT,
    plate TEXT NOT NULL,
    plate_key TEXT NOT NULL DEFAULT '',
    owner_id INTEGER REFERENCES owners(id) ON DELETE SET NULL,
    zone_id INTEGER NOT NULL REFERENCES zones(id) ON DELETE RESTRICT,
    zone_type TEXT NOT NULL CHECK(zone_type IN ('no_parking', 'footpath')),
    status TEXT NOT NULL CHECK(status IN ('warning', 'pending', 'approved', 'rejected', 'cancelled')),
    warn_seconds INTEGER NOT NULL DEFAULT 10,
    fine_npr INTEGER NOT NULL DEFAULT 500,
    photo_path TEXT,
    suggested_spot_id INTEGER REFERENCES parking_spots(id) ON DELETE SET NULL,
    suggested_distance_m REAL,
    sms_preview TEXT NOT NULL DEFAULT '',
    sms_preview_ne TEXT NOT NULL DEFAULT '',
    sms_preview_en TEXT NOT NULL DEFAULT '',
    telegram_sent INTEGER NOT NULL DEFAULT 0,
    telegram_status TEXT NOT NULL DEFAULT 'pending',
    repeat_count INTEGER NOT NULL DEFAULT 0,
    source TEXT NOT NULL DEFAULT 'simulate',
    note TEXT,
    created_at TEXT NOT NULL,
    date_bs TEXT NOT NULL DEFAULT '',
    warned_at TEXT,
    escalated_at TEXT,
    resolved_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_owners_plate_key ON owners(plate_key);
CREATE INDEX IF NOT EXISTS idx_violations_status ON violations(status);
CREATE INDEX IF NOT EXISTS idx_violations_plate ON violations(plate);
CREATE INDEX IF NOT EXISTS idx_violations_plate_key ON violations(plate_key);
CREATE INDEX IF NOT EXISTS idx_violations_zone ON violations(zone_id);
CREATE INDEX IF NOT EXISTS idx_violations_created ON violations(created_at);
CREATE INDEX IF NOT EXISTS idx_violations_track ON violations(track_id);
"""


def get_db_path() -> Path:
    raw = os.getenv("DB_PATH")
    if raw:
        p = Path(raw)
        return p if p.is_absolute() else PROJECT_ROOT / p
    return DEFAULT_DB_PATH


def get_connection(db_path: Path | None = None) -> sqlite3.Connection:
    """Open a SQLite connection that returns dict-like rows."""
    target = db_path or get_db_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def _migrate_columns(conn: sqlite3.Connection) -> None:
    """Safely add newer columns to existing SQLite databases without losing data."""
    owner_cols = {r[1] for r in conn.execute("PRAGMA table_info(owners)").fetchall()}
    if "plate_en" not in owner_cols:
        conn.execute("ALTER TABLE owners ADD COLUMN plate_en TEXT NOT NULL DEFAULT ''")
        conn.execute("UPDATE owners SET plate_en = plate WHERE plate_en = ''")

    spot_cols = {r[1] for r in conn.execute("PRAGMA table_info(parking_spots)").fetchall()}
    if "area" not in spot_cols:
        conn.execute("ALTER TABLE parking_spots ADD COLUMN area TEXT NOT NULL DEFAULT ''")
    if "type" not in spot_cols:
        conn.execute("ALTER TABLE parking_spots ADD COLUMN type TEXT NOT NULL DEFAULT 'open lot'")


def init_db(db_path: Path | None = None) -> Path:
    """Create all tables if they don't already exist and run lightweight migrations."""
    target = db_path or get_db_path()
    conn = get_connection(target)
    try:
        conn.executescript(SCHEMA_SQL)
        _migrate_columns(conn)
        conn.commit()
    finally:
        conn.close()
    return target


def normalize_plate(plate: str) -> str:
    """Normalize Latin embossed or Devanagari plates for reliable DB lookup."""
    return normalise_plate(plate)
