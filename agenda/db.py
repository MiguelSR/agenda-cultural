"""SQLite storage: accounts (the directory), posts and events."""
from __future__ import annotations

import json
import sqlite3
import time

from .config import DATA, DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
    username TEXT PRIMARY KEY,
    full_name TEXT, bio TEXT, followers INTEGER, external_url TEXT,
    status TEXT NOT NULL DEFAULT 'pending',   -- pending | ok | private | missing | error
    source TEXT,                              -- seed | web | mention
    discovered_from TEXT,
    mentions INTEGER NOT NULL DEFAULT 0,      -- times mentioned by relevant accounts
    last_fetched REAL, last_post REAL,
    -- classification (LLM)
    kind TEXT,          -- promoter | venue | collective | festival | band | artist | media | label | shop | other
    country TEXT, province TEXT, city TEXT,
    genres TEXT,        -- JSON list of STYLES keys
    fit INTEGER,        -- 0 irrelevant/mainstream, 1 borderline, 2 relevant, 3 core scene
    classified_at REAL, note TEXT
);
CREATE TABLE IF NOT EXISTS posts (
    shortcode TEXT PRIMARY KEY,
    username TEXT NOT NULL, taken_at REAL, caption TEXT, alt TEXT, image_url TEXT,
    mentions TEXT,       -- JSON list
    extracted INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS events (
    key TEXT PRIMARY KEY,         -- date|venue|headliner, normalised
    date TEXT NOT NULL, time TEXT,
    title TEXT, artists TEXT,     -- JSON list
    venue TEXT, city TEXT, province TEXT,
    genres TEXT, price TEXT, fit INTEGER,
    description TEXT, image_url TEXT,
    sources TEXT,                 -- JSON list of {type, url, account}
    updated_at REAL
);
CREATE TABLE IF NOT EXISTS venues (
    province TEXT NOT NULL, name TEXT NOT NULL, city TEXT, cc_slug TEXT, ig TEXT,
    PRIMARY KEY (province, name)
);
CREATE INDEX IF NOT EXISTS posts_user ON posts(username);
CREATE INDEX IF NOT EXISTS events_date ON events(date);
"""


def connect() -> sqlite3.Connection:
    DATA.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH, timeout=120)  # discovery and extraction may run at the same time
    con.execute("PRAGMA journal_mode=WAL")
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    cols = {r[1] for r in con.execute("PRAGMA table_info(accounts)")}
    # guess/priority: triage before fetching; claimed: a process is fetching it (see discover.next_pending)
    for col, typ in (("guess", "TEXT"), ("priority", "INTEGER"), ("claimed", "REAL"), ("org_id", "INTEGER")):
        if col not in cols:
            con.execute(f"ALTER TABLE accounts ADD COLUMN {col} {typ}")
    return con


def add_account(con, username: str, source: str, discovered_from: str | None = None) -> bool:
    """Insert a pending account; returns True if it is new."""
    username = username.lower().strip().lstrip("@")
    cur = con.execute(
        "INSERT OR IGNORE INTO accounts(username, source, discovered_from) VALUES (?,?,?)",
        (username, source, discovered_from))
    return cur.rowcount > 0


def upsert_event(con, ev: dict, source: dict) -> None:
    """Insert an event or merge a new source into an existing one with the same key."""
    row = con.execute("SELECT sources, description, image_url, time, price FROM events WHERE key=?",
                      (ev["key"],)).fetchone()
    if row is None and ev.get("venue"):
        # Same date and venue from another source (or with the artists in another order) is the same
        # event. Two listings from conciertos.club at one venue on one day stay separate (tablaos, pubs).
        from .cc import norm
        v = norm(ev["venue"])[:20]
        for other in con.execute("SELECT key, venue, sources FROM events WHERE date=?", (ev["date"],)):
            if v and norm(other["venue"])[:20] == v and not (
                    source.get("type") == "cc" and all(s["type"] == "cc" for s in json.loads(other["sources"]))):
                ev = {**ev, "key": other["key"]}
                row = con.execute("SELECT sources, description, image_url, time, price FROM events WHERE key=?",
                                  (other["key"],)).fetchone()
                break
    if row is None and ev.get("artists"):
        # Without a usable venue match: same date and same headliner is the same event.
        from .cc import norm
        head = norm(ev["artists"][0])[:20]
        for other in con.execute("SELECT key, artists, venue FROM events WHERE date=?", (ev["date"],)):
            arts = json.loads(other["artists"] or "[]")
            if head and arts and norm(arts[0])[:20] == head and (not ev.get("venue") or not other["venue"]):
                ev = {**ev, "key": other["key"]}
                row = con.execute("SELECT sources, description, image_url, time, price FROM events WHERE key=?",
                                  (other["key"],)).fetchone()
                break
    now = time.time()
    if row is None:
        con.execute(
            "INSERT INTO events(key,date,time,title,artists,venue,city,province,genres,price,fit,"
            "description,image_url,sources,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (ev["key"], ev["date"], ev.get("time"), ev.get("title"), json.dumps(ev.get("artists") or [], ensure_ascii=False),
             ev.get("venue"), ev.get("city"), ev.get("province"), json.dumps(ev.get("genres") or []),
             ev.get("price"), ev.get("fit"), ev.get("description"), ev.get("image_url"),
             json.dumps([source], ensure_ascii=False), now))
        return
    sources = json.loads(row["sources"])
    if not any(s.get("url") == source.get("url") for s in sources):
        sources.append(source)
    # Instagram text is usually richer than a listing; keep what is missing, prefer IG descriptions.
    con.execute(
        "UPDATE events SET sources=?, updated_at=?, time=COALESCE(time, ?), price=COALESCE(price, ?),"
        " image_url=COALESCE(image_url, ?), description=CASE WHEN ?='ig' AND ? IS NOT NULL THEN ? ELSE"
        " COALESCE(description, ?) END, fit=MAX(COALESCE(fit,0), COALESCE(?,0)) WHERE key=?",
        (json.dumps(sources, ensure_ascii=False), now, ev.get("time"), ev.get("price"), ev.get("image_url"),
         source.get("type"), ev.get("description"), ev.get("description"), ev.get("description"),
         ev.get("fit"), ev["key"]))
