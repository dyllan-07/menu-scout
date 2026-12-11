"""Local storage: one SQLite file plus a settings file in the data folder. Nothing leaves the computer except the
requests the tool makes (restaurant websites, the map data download, the place search, and the user's own model calls)."""
import json
import os
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

DATA = Path(os.environ.get("MENU_SCOUT_DATA", Path(__file__).resolve().parent.parent / "data"))
DATA.mkdir(parents=True, exist_ok=True)
DB = DATA / "scout.db"
SETTINGS = DATA / "settings.json"
_lock = threading.Lock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS areas (id INTEGER PRIMARY KEY AUTOINCREMENT, key TEXT UNIQUE, name TEXT, display_name TEXT,
  country_code TEXT, bbox TEXT, lat REAL, lon REAL, created_at TEXT, n_places INTEGER, places_status TEXT, error TEXT);
CREATE TABLE IF NOT EXISTS places (id TEXT, area_id INTEGER, overture_id TEXT, name TEXT, category TEXT, kind TEXT,
  website TEXT, address TEXT, locality TEXT, lat REAL, lon REAL, phone TEXT, same_name_count INTEGER, veg_place INTEGER,
  veg_nearby INTEGER, PRIMARY KEY (id, area_id));
CREATE TABLE IF NOT EXISTS scans (place_id TEXT, area_id INTEGER, status TEXT, error TEXT, menu_urls TEXT, menu_text TEXT,
  homepage TEXT, contacts TEXT, raw TEXT, profile TEXT, model TEXT, cost_usd REAL, scanned_at TEXT, PRIMARY KEY (place_id, area_id));
CREATE TABLE IF NOT EXISTS notes (place_id TEXT, area_id INTEGER, starred INTEGER DEFAULT 0, stage TEXT, note TEXT,
  updated_at TEXT, PRIMARY KEY (place_id, area_id));
CREATE TABLE IF NOT EXISTS sent (id INTEGER PRIMARY KEY AUTOINCREMENT, place_id TEXT, area_id INTEGER, from_email TEXT,
  to_email TEXT, subject TEXT, body TEXT, message_id TEXT, sent_at TEXT);
"""


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect():
    con = sqlite3.connect(DB, timeout=30, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.executescript(SCHEMA)
    cols = {r[1] for r in con.execute("PRAGMA table_info(areas)")}
    if "shape" not in cols:
        con.execute("ALTER TABLE areas ADD COLUMN shape TEXT")
    if "contacted_at" not in {r[1] for r in con.execute("PRAGMA table_info(notes)")}:  # marked as contacted by the user, or sent from the app
        con.execute("ALTER TABLE notes ADD COLUMN contacted_at TEXT")
    if "removed" not in {r[1] for r in con.execute("PRAGMA table_info(notes)")}:  # deleted from the table by the user
        con.execute("ALTER TABLE notes ADD COLUMN removed INTEGER DEFAULT 0")
    return con


def write(sql, args=()):
    with _lock:
        con = connect()
        try:
            cur = con.execute(sql, args)
            con.commit()
            return cur.lastrowid
        finally:
            con.close()


def write_many(sql, rows):
    with _lock:
        con = connect()
        try:
            con.executemany(sql, rows)
            con.commit()
        finally:
            con.close()


def query(sql, args=()):
    con = connect()
    try:
        return [dict(r) for r in con.execute(sql, args).fetchall()]
    finally:
        con.close()


def settings() -> dict:
    try:
        return json.loads(SETTINGS.read_text())
    except (OSError, ValueError):
        return {}


def save_settings(s: dict):
    SETTINGS.write_text(json.dumps(s, indent=2))
    try:
        os.chmod(SETTINGS, 0o600)  # holds the user's API key
    except OSError:
        pass
