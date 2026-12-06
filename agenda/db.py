"""SQLite storage: accounts (the directory), posts and events."""
from __future__ import annotations

import json
import sqlite3
import time

from .config import DATA, DB_PATH, ROOT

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
    # tags: subgenres Claude named (see subgenres.py); seo_pages: which generated pages are indexed
    if "tags" not in {r[1] for r in con.execute("PRAGMA table_info(events)")}:
        con.execute("ALTER TABLE events ADD COLUMN tags TEXT")
    con.execute("CREATE TABLE IF NOT EXISTS seo_pages (path TEXT PRIMARY KEY, kind TEXT, indexed INTEGER,"
                " first REAL, changed REAL)")
    return con


def add_account(con, username: str, source: str, discovered_from: str | None = None) -> bool:
    """Insert a pending account; returns True if it is new."""
    username = username.lower().strip().lstrip("@")
    cur = con.execute(
        "INSERT OR IGNORE INTO accounts(username, source, discovered_from) VALUES (?,?,?)",
        (username, source, discovered_from))
    return cur.rowcount > 0


def same_venue(a, b) -> bool:
    """'Rocknrolla' ↔ 'Rocknrollagranada' (Granada), 'Sala El Sol' ↔ 'El Sol Madrid': same name once
    the city/province is removed, or one name starting the other (5+ letters). Same province if known."""
    from .cc import norm
    g = lambda r, k: r[k] if k in r.keys() else None  # dicts (new events) and sqlite rows
    a = {k: g(a, k) for k in ("venue", "city", "province")}
    b = {k: g(b, k) for k in ("venue", "city", "province")}
    if a["province"] and b["province"] and a["province"] != b["province"]:
        return False
    x, y = norm(a["venue"]), norm(b["venue"])
    if not x or not y:
        return False
    if x[:20] == y[:20]:
        return True
    for place in {norm(a["city"]), norm(a["province"]), norm(b["city"]), norm(b["province"])} - {""}:
        x, y = (x.replace(place, "") or x), (y.replace(place, "") or y)
    return x == y or (min(len(x), len(y)) >= 5 and (x.startswith(y) or y.startswith(x)))


COMMON = {"sala", "live", "club", "band", "banda", "trio", "quartet", "cuarteto", "quinteto", "presenta",
          "concierto", "conciertos", "tributo", "tribute", "gira", "tour", "fest", "festival", "friends",
          "noche", "night", "session", "sesion", "musica", "special", "guest", "guests", "invitados", "plays",
          "entrada", "gratis", "ciclo", "jazz", "rock", "punk", "metal"}


def _words(r) -> set[str]:
    import unicodedata
    g = lambda k: r[k] if k in r.keys() else None
    arts = g("artists")
    arts = " ".join(json.loads(arts) if isinstance(arts, str) else (arts or []))
    t = unicodedata.normalize("NFKD", f"{g('title') or ''} {arts}".lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    import re
    return {w for w in re.findall(r"[a-z0-9]{4,}", t)} - COMMON


def same_bill_in_town(a, b) -> bool:
    """Same headliner in the same town on the same day, whatever the venue: a show moved to another
    room keeps its old venue in some listings (owner, 2026-12-02: Bloodhunter + Death & Legacy, Sala Uni
    per conciertos.club and the promoter, Sala Nazca per Hellpress's older announcement)."""
    from .cc import norm
    g = lambda r, k: r[k] if k in r.keys() else None
    if not g(a, "province") or g(a, "province") != g(b, "province"):
        return False
    if not norm(g(a, "city")) or norm(g(a, "city")) != norm(g(b, "city")):
        return False
    head = lambda r: (lambda arts: norm(arts[0])[:20] if arts else "")(
        json.loads(g(r, "artists")) if isinstance(g(r, "artists"), str) else (g(r, "artists") or []))
    h = head(a)
    return len(h) >= 4 and h == head(b)


def same_show(a, b) -> bool:
    """Same venue (see same_venue) and the title/artists share a word that isn't the venue's own name:
    'Mea Culpa + Lluvia' ↔ 'Meaculpa + Lluvia', not 'Fuet!' ↔ 'HERDOIL + Chulería Joder!' at one venue.
    An event without usable words (a poster with no names) matches on the venue alone."""
    if same_bill_in_town(a, b):
        return True
    if not same_venue(a, b):
        return False
    wa, wb = _words(a), _words(b)
    import re
    venue_words = set(re.findall(r"[a-z0-9]{4,}", " ".join(
        str(r[k] if k in r.keys() else "") for r in (a, b) for k in ("venue", "city", "province")).lower()))
    wa, wb = wa - venue_words, wb - venue_words
    if wa and wb:
        return bool(wa & wb)
    # Without names to compare, the venue alone is weak evidence (owner, 2026-12-06: an Instagram post
    # of a techno night, extracted with only "SSF" as title, joined Saratoga's concert the same night
    # at El Tren and replaced its description). Not the same show if the styles or the times disagree.
    return _compatible(a, b)


def _compatible(a, b) -> bool:
    g = lambda r, k: r[k] if k in r.keys() else None
    styles = lambda r: set(json.loads(g(r, "genres")) if isinstance(g(r, "genres"), str) else (g(r, "genres") or [])) - {"otros"}
    sa, sb = styles(a), styles(b)
    if sa and sb and not sa & sb:
        return False
    mins = lambda t: int(t[:2]) * 60 + int(t[3:5]) if t and len(t) >= 5 and t[2] == ":" else None
    ta, tb = mins(g(a, "time")), mins(g(b, "time"))
    return ta is None or tb is None or abs(ta - tb) <= 90


def _plain(s: str) -> str:
    import unicodedata
    s = unicodedata.normalize("NFD", (s or "").lower())
    return "".join(c for c in s if not unicodedata.combining(c))


def fix_images(con) -> int:
    """Give each upcoming show the poster of a post about it (owner, 2026-12-06: Avulsed showed an afro
    party's poster). The first Instagram image a show gets is kept, and it may come from a monthly agenda
    post or from a post joined by mistake; if that post's text names none of the show's words and another
    of its Instagram posts does, that post's image is used instead."""
    import re
    posts = {r["shortcode"]: r for r in con.execute("SELECT shortcode, caption, alt, image_url FROM posts")}
    pic = lambda u: (m.group(1) if (m := re.search(r"/(\d+_\d+_\d+)_n\.", u or "")) else None)
    n = 0
    for r in con.execute("SELECT key, title, artists, image_url, sources FROM events WHERE date>=date('now')"
                         " AND image_url LIKE '%cdninstagram%'").fetchall():
        words = {w for a in json.loads(r["artists"] or "[]") + [r["title"] or ""]
                 for w in re.findall(r"[a-z0-9]{4,}", _plain(a))}
        ig = [posts[m.group(1)] for s in json.loads(r["sources"] or "[]")
              if s.get("type") == "ig" and (m := re.search(r"/p/([^/]+)/", s.get("url") or "")) and m.group(1) in posts]
        about = lambda p: any(w in _plain(f"{p['caption'] or ''} {p['alt'] or ''}") for w in words)
        cur = next((p for p in ig if pic(p["image_url"]) and pic(p["image_url"]) == pic(r["image_url"])), None)
        if cur is not None and about(cur):
            continue  # (no `cur`: the image's post is no longer one of the show's sources)
        better = next((p for p in ig if p["image_url"] and about(p)), None)
        if better:
            con.execute("UPDATE events SET image_url=? WHERE key=?", (better["image_url"], r["key"]))
            n += 1
    con.commit()
    return n


def dedupe_events(con) -> int:
    """Join upcoming events that `upsert_event` would join today (rules improve; order of arrival
    matters): the one with more non-conciertos.club sources is kept, the other's sources move to it."""
    rows = con.execute("SELECT * FROM events WHERE date>=date('now','-1 day') AND venue IS NOT NULL"
                       " ORDER BY date").fetchall()
    rich = lambda r: sum(s["type"] != "cc" for s in json.loads(r["sources"]))
    gone, n = set(), 0
    for i, a in enumerate(rows):
        for b in rows[i + 1:]:
            if b["date"] != a["date"]:
                break
            if a["key"] in gone or b["key"] in gone or not same_show(a, b):
                continue
            if rich(a) == 0 and rich(b) == 0:  # two conciertos.club listings: tablaos, pubs
                continue
            keep, drop = (a, b) if rich(a) >= rich(b) else (b, a)
            gone.add(drop["key"])
            con.execute("DELETE FROM events WHERE key=?", (drop["key"],))
            ev = {k: drop[k] for k in ("date", "time", "title", "venue", "city", "province", "price", "fit",
                                       "description", "image_url")}
            ev.update(key=keep["key"], artists=json.loads(drop["artists"] or "[]"),
                      genres=json.loads(drop["genres"] or "[]"), subgenres=json.loads(drop["tags"] or "[]"))
            for src in json.loads(drop["sources"]):
                upsert_event(con, ev, src)
            n += 1
    con.commit()
    return n


_VETO = None


def vetoed(title: str | None, artists) -> bool:
    """The owner's veto (veto.txt): kinds of event never shown, e.g. Candlelight (owner, 2026-12-06)."""
    global _VETO
    if _VETO is None:
        import re
        pats = [l.split("#", 1)[0].strip() for l in (ROOT / "veto.txt").read_text().splitlines()]
        _VETO = re.compile("|".join(f"(?:{p})" for p in pats if p) or r"(?!)", re.I)
    if isinstance(artists, str):
        artists = json.loads(artists or "[]")
    return bool(_VETO.search(" | ".join([title or "", *(artists or [])])))


def apply_veto(con) -> int:
    """fit 0 for vetoed events (run by build: a merge could raise a vetoed show's fit again)."""
    keys = [r["key"] for r in con.execute("SELECT key, title, artists FROM events WHERE COALESCE(fit, 1)>0")
            if vetoed(r["title"], r["artists"])]
    con.executemany("UPDATE events SET fit=0 WHERE key=?", [(k,) for k in keys])
    con.commit()
    return len(keys)


def upsert_event(con, ev: dict, source: dict) -> None:
    """Insert an event or merge a new source into an existing one with the same key."""
    if vetoed(ev.get("title"), ev.get("artists")):
        ev = {**ev, "fit": 0}
    row = con.execute("SELECT sources, description, image_url, time, price, tags FROM events WHERE key=?",
                      (ev["key"],)).fetchone()
    if row is None and ev.get("venue"):
        # Same date and venue from another source (or with the artists in another order) is the same
        # event. Two listings from conciertos.club at one venue on one day stay separate (tablaos, pubs).
        for other in con.execute("SELECT key, venue, city, province, title, artists, sources, genres, time FROM events"
                                 " WHERE date=?", (ev["date"],)):
            if same_show(ev, other) and not (
                    source.get("type") == "cc" and all(s["type"] == "cc" for s in json.loads(other["sources"]))):
                ev = {**ev, "key": other["key"]}
                row = con.execute("SELECT sources, description, image_url, time, price, tags FROM events WHERE key=?",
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
                row = con.execute("SELECT sources, description, image_url, time, price, tags FROM events WHERE key=?",
                                  (other["key"],)).fetchone()
                break
    now = time.time()
    subs = [s.strip().lower() for s in ev.get("subgenres") or [] if s.strip()]
    if row is None:
        con.execute(
            "INSERT INTO events(key,date,time,title,artists,venue,city,province,genres,price,fit,"
            "description,image_url,sources,updated_at,tags) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (ev["key"], ev["date"], ev.get("time"), ev.get("title"), json.dumps(ev.get("artists") or [], ensure_ascii=False),
             ev.get("venue"), ev.get("city"), ev.get("province"), json.dumps(ev.get("genres") or []),
             ev.get("price"), ev.get("fit"), ev.get("description"), ev.get("image_url"),
             json.dumps([source], ensure_ascii=False), now, json.dumps(subs, ensure_ascii=False) if subs else None))
        return
    sources = json.loads(row["sources"])
    old = json.loads(row["tags"] or "[]")
    tags = old + [s for s in subs if s not in old]
    if not any(s.get("url") == source.get("url") for s in sources):
        sources.append(source)
    # Instagram text is usually richer than a listing; keep what is missing, prefer IG descriptions.
    con.execute(
        "UPDATE events SET sources=?, updated_at=?, time=COALESCE(time, ?), price=COALESCE(price, ?),"
        " image_url=CASE WHEN ? IS NOT NULL AND (image_url IS NULL OR image_url LIKE '%conciertos.club/%'"
        " OR image_url LIKE '%escenaensevilla.es/%' OR image_url LIKE '%conciertosengranada.es/%') THEN ?"
        " ELSE image_url END, description=CASE WHEN ?='ig' AND ? IS NOT NULL THEN ? ELSE"
        " COALESCE(description, ?) END, fit=MAX(COALESCE(fit,0), COALESCE(?,0)), tags=? WHERE key=?",
        (json.dumps(sources, ensure_ascii=False), now, ev.get("time"), ev.get("price"), ev.get("image_url"),
         ev.get("image_url"),
         source.get("type"), ev.get("description"), ev.get("description"), ev.get("description"),
         ev.get("fit"), json.dumps(tags, ensure_ascii=False) if tags else None, ev["key"]))
