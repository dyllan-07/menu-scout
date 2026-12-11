"""Example data for new users (Dec 11, owner): 10 Brooklyn restaurants, already read, so the app opens on a real table
before anyone picks an area or adds a key. Email addresses and people's names are taken out, so the same 10 restaurants
don't hear from every new user."""
import json
from pathlib import Path

from . import store

KEY = "example-brooklyn"
PLACE = "Brooklyn, New York, United States"
FILE = Path(__file__).with_name("example.json")


def seed():
    """Add the preloaded area once. It looks like any other area (owner: no "example" wording)."""
    store.write("UPDATE areas SET name='Brooklyn', display_name=? WHERE key=?", (PLACE, KEY))
    if store.query("SELECT 1 FROM areas WHERE key=?", (KEY,)) or not FILE.exists():
        return
    rows = json.loads(FILE.read_text())
    aid = store.write("INSERT INTO areas (key, name, display_name, country_code, bbox, created_at, n_places, places_status) "
                      "VALUES (?, 'Brooklyn', ?, 'us', '[]', ?, ?, 'loading')",
                      (KEY, PLACE, store.now(), len(rows)))
    for table in ("places", "scans"):
        cols = list(rows[0][table])
        store.write_many(f"INSERT OR REPLACE INTO {table} (area_id, {', '.join(cols)}) VALUES (?{', ?' * len(cols)})",
                         [(aid, *(r[table][c] for c in cols)) for r in rows])
    store.write("UPDATE areas SET places_status='ready' WHERE id=?", (aid,))


def is_example(aid):
    return bool(store.query("SELECT 1 FROM areas WHERE id=? AND key=?", (aid, KEY)))
