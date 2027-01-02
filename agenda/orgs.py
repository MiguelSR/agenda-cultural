"""The network: organisations (venues, promoters, collectives, festivals, media) with several channels.

Instagram is one channel among others (owner, 2026-11-30): an organiser found only on a venue's
website is as good as one with an account. `sync` builds/updates the organisations from every source
(idempotent, run before each site build):

  Instagram accounts (fetched, classified as an organisation)   → channel instagram (+ web from bio)
  venues.txt / venue_sites                                       → channels web, agenda (+ instagram)
  organisers named on venue event pages (promoters table)        → channel instagram when known
  conciertos.club venue directory                                → channel cc

Duplicates merge on a shared channel (same handle or website) or the same normalised name in the same
province. `org_events` links organisations to events (as venue, organiser or announcer) and is the
evidence for classifying organisations without Instagram and for "visto en …" in the directory.
"""
from __future__ import annotations

import datetime as dt
import functools
import html
import http.client
import json
import re
import time
import unicodedata
import urllib.parse
from difflib import SequenceMatcher

from . import db, llm
from .cc import base_url, norm
from .classify import KINDS, doubt_of
from .config import PROVINCES, STYLES

ORG_KINDS = ("promoter", "venue", "collective", "festival", "media")

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS orgs (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL, key TEXT NOT NULL,   -- display name; cc.norm(name)
    kind TEXT, province TEXT, city TEXT, country TEXT,
    genres TEXT, fit INTEGER, note TEXT,
    class_src TEXT,                          -- ig (from the account) | events (classified here)
    classified_at REAL, created REAL
);
CREATE INDEX IF NOT EXISTS orgs_key ON orgs(key, province);
CREATE TABLE IF NOT EXISTS channels (
    type TEXT NOT NULL,                      -- instagram | web | agenda | cc
    value TEXT NOT NULL,                     -- handle, or URL (web: scheme+host only)
    org_id INTEGER NOT NULL,
    PRIMARY KEY (type, value)
);
CREATE INDEX IF NOT EXISTS channels_org ON channels(org_id);
CREATE TABLE IF NOT EXISTS growth (           -- one snapshot per day (site build), for `status`
    day TEXT PRIMARY KEY, orgs INTEGER, directory INTEGER, with_ig INTEGER, web_only INTEGER,
    sites_read INTEGER, upcoming INTEGER
);
CREATE TABLE IF NOT EXISTS org_events (
    org_id INTEGER NOT NULL, event_key TEXT NOT NULL,
    role TEXT NOT NULL,                      -- venue | organiser | announcer
    PRIMARY KEY (org_id, event_key, role)
);
"""

SOCIAL = re.compile(r"instagram|facebook|linktr\.ee|lnk\.bio|linkin\.bio|beacons|tiktok|twitter|x\.com|"
                    r"youtube|spotify|bandcamp|entradium|dice\.fm|wegow|amzn|amazon|whatsapp|t\.me|"
                    r"google\.|goo\.gl|bit\.ly|smartmenu|netlify|entradas|tickets?\b|ticketgate|qr4events|compralaentrada|"
                    r"forms\.gle|gofund|mtrbio|paypal|bio\.site|hoo\.be|campsite\.bio|solo\.to|carrd\.co|taplink|allmylinks|entrees\.es|tomaticket|ticketmaster|eventbrite|"
                    r"youtu\.be|mtr\.bio|atom\.bio|share\.google|\bg\.co\b|wa\.me|linkfly|notikumi|eventick|soundcloud|mixcloud|helloasso|"
                    r"weezevent|ticketrona|fienta|payhip|musikaze|giglon|mutick|lostmerch|"
                    r"\bra\.co\b|fourvenues|passline|ticketandroll|xceed|shotgun\.live", re.I)


def clean_name(s: str | None) -> str:
    """'𝐖𝐔𝐑𝐋𝐈𝐓𝐙𝐄𝐑 𝐁𝐀𝐋𝐋𝐑𝐎𝐎𝐌' → 'WURLITZER BALLROOM'; 'Sopa Jervía | CSA Las Vegas' → 'Sopa Jervía'."""
    s = unicodedata.normalize("NFKC", s or "")
    s = re.split(r"\s+[|·•/]\s+|\s+[-–—]\s+", s)[0]
    s = re.sub(r"[^\w\s&'.,()!+-]", " ", s)
    return re.sub(r"\s+", " ", s).strip(" .,-")


def readable(name: str) -> bool:
    """Latin letters only: '🅻🅾🅾🅿 🅱🅰🆁' and 'ɢᴀᴢᴘᴀᴛxᴏ' (decorative Unicode) are not."""
    letters = [c for c in name if c.isalpha()]
    return len(letters) >= 2 and all(ord(c) < 0x250 for c in letters)


_NO_NAME = {"sala", "conciertos", "concierto", "de", "en", "club", "live", "music", "musica", "música"} | {p.lower() for p in PROVINCES}


def account_name(full_name: str | None, username: str) -> str:
    n = clean_name(full_name)
    # 'Conciertos Madrid.' (@stonegardencompany), 'Sala de conciertos' (@changoconciertos): no name at all, it joined any venue
    says_nothing = all(w in _NO_NAME for w in re.findall(r"\w+", n.lower()))
    return n if readable(n) and not says_nothing else re.sub(r"[_.]+", " ", username).strip().title()


JUNK_VENUE = re.compile(r"^(varios|varias|online|streaming|por confirmar|tba|tbc|secret[oa]?|lugar secreto|"
                        r"ubicaci[oó]n secreta|on line|internet|calle|la calle|plaza|centro|varios espacios)\b|"
                        r"varias ubicaciones|por determinar|por anunciar|\bonline\b", re.I)


GENERIC = {"gaztetxea", "ateneo", "ateneu", "csa", "cso", "cs", "local", "auditorio", "teatro", "pabellon",
           "polideportivo", "recinto", "recintoferial", "casadecultura", "centrocultural", "plazadetoros"}


def usable_venue(name: str, province: str | None) -> bool:
    """A real place name: not 'Varias ubicaciones', 'Online', 'Por confirmar' or just the city."""
    key = norm(name)
    return (len(key) >= 3 and readable(name) and not JUNK_VENUE.search(name) and key not in GENERIC
            and key != norm(province or "") and key not in {norm(p) for p in PROVINCES})


def site_of(url: str | None) -> str | None:
    """A website channel: scheme+host, unless it's a social network, link page or ticket shop."""
    if not url or SOCIAL.search(url):
        return None
    p = urllib.parse.urlsplit(url if "://" in url else "https://" + url)
    return f"https://{p.netloc.lower().removeprefix('www.')}" if p.netloc else None


EVENT_PATH = re.compile(r"/(events?|eventos?|conciertos?|concerts?|entradas|tickets?|agenda|programacion|shows?)/[^/?#]+",
                        re.I)


def bio_site(url: str | None) -> str | None:
    """The website in an Instagram bio, unless it points at one show on another site: Al-Andalus Dub Culture's
    bio linked its date at El Tren (salaeltren.com/events/…), which made it the venue's org (owner, 2026-12-13)."""
    if url and EVENT_PATH.search(urllib.parse.urlsplit(url if "://" in url else "https://" + url).path):
        return None
    return site_of(url)


# --- matching --------------------------------------------------------------------------------

def by_channel(con, type_: str, value: str | None) -> int | None:
    if not value:
        return None
    r = con.execute("SELECT org_id FROM channels WHERE type=? AND value=?", (type_, value)).fetchone()
    return r["org_id"] if r else None


INSTITUTION = re.compile(r"^(auditori|palacio|palau|plazadetoros|teatro|teatre|pabellon|recinto|polideportivo|"
                         r"centro|casade|casadela|parque|estadio|iglesia|catedral|museo|ayuntamiento|universidad)")


INSTITUTION_NAME = re.compile(r"\b(teatro|teatre|auditori|palacio|palau|plaza de toros|pabell|recinto|"
                              r"polideportivo|centro|casa de|parque|estadio|iglesia|catedral|museo|ayuntamiento)")


@functools.lru_cache(100_000)
def institution(key: str, name: str | None = None) -> bool:
    """'Teatro Circo Murcia' (key 'circomurcia': cc.norm drops 'teatro') is one too."""
    return bool(INSTITUTION.match(key) or (name and INSTITUTION_NAME.search(norm_words(name))))


def _ends(long: str, short: str, name: str | None) -> bool:
    """`long` ends in `short`, at a word of its name when that has several ('Sala Lab Wagon' ↔ 'Wagon', not
    'Tribeca Live' ↔ 'Alive Asturias', 2026-12-22: a fan's account was Tribeca's org)."""
    if not long.endswith(short):
        return False
    words = [w for w in map(norm, re.split(r"\s+", name or "")) if w]
    return len(words) < 2 or "".join(words) != long or any("".join(words[i:]) == short for i in range(len(words)))


_named: tuple = ()  # (connection, its state, what by_name compares with)

# A new mark each time this connection changes a name, a key, a province or a channel, and nothing else: `sync` writes
# thousands of other things, and the names were read again after each (2026-12-27). Random: a rollback can't repeat one.
_NAMES_SQL = ("CREATE TEMP TABLE names_mark(v)", "INSERT INTO names_mark VALUES (random())") + tuple(
    f"CREATE TEMP TRIGGER names_{i} AFTER {what} BEGIN UPDATE names_mark SET v=random(); END" for i, what in enumerate((
        "INSERT ON main.orgs", "DELETE ON main.orgs", "INSERT ON main.channels", "DELETE ON main.channels",
        "UPDATE ON main.channels", "UPDATE OF id, key, name, province ON main.orgs WHEN OLD.id IS NOT NEW.id OR"
        " OLD.key IS NOT NEW.key OR OLD.name IS NOT NEW.name OR OLD.province IS NOT NEW.province")))


def _names(con) -> list[tuple]:
    """(id, key, name, province, every name it goes by) of each organisation, in the table's order."""
    global _named
    if not con.execute("SELECT 1 FROM temp.sqlite_master WHERE name='names_mark'").fetchone():
        for stmt in _NAMES_SQL:
            con.execute(stmt)  # not executescript: it would commit what the caller has open
    state = (con.execute("SELECT v FROM temp.names_mark").fetchone()[0], con.execute("PRAGMA data_version").fetchone()[0])
    if (last := _named) and last[0] is con and last[1] == state:
        return last[2]
    aka: dict[int, set] = {}  # other names of an organisation (channel 'name'): 'CSA Las Vegas' = Sopa Jervía
    for c in con.execute("SELECT org_id, value FROM channels WHERE type='name'"):
        aka.setdefault(c["org_id"], set()).add(c["value"])
    rows = [(r["id"], r["key"], r["name"], r["province"],
             {r["key"], norm(r["handle"]) if r["handle"] else ""} | aka.get(r["id"], set()))
            for r in con.execute("SELECT o.id, o.key, o.name, o.province, c.value AS handle FROM orgs o LEFT JOIN channels c"
                                 " ON c.org_id=o.id AND c.type='instagram'")]
    _named = (con, state, rows)
    return rows


def by_name(con, key: str, province: str | None, exclude: int | None = None, name: str | None = None,
            only_exact: bool = False) -> int | None:
    """Same normalised name (or one starting the other, in the same province), same province if both known.
    Also matches an Instagram handle that is the name ('slowlywepromote' ↔ 'Slowly We Promote')."""
    if not key:
        return None
    fuzzy_ok = not institution(key, name)  # 'Auditorio de Adra' ≠ 'Auditorio de Vera'
    rows = _names(con)
    for exact in (True,) if only_exact else (True, False):
        for oid, okey, oname, oprov, cands in rows:
            if oid == exclude or (province and oprov and province != oprov):
                continue
            if exact:
                if key in cands:
                    return oid
                continue
            if province:  # 'Wagon Madrid' ↔ 'Sala Lab Wagon'
                strip = norm(province)
                cands = {c.replace(strip, "") or c for c in cands}
                key2 = key.replace(strip, "") or key
            else:
                key2 = key
            # 'Sala Nazca' ↔ 'Nazca Music Live', 'Garufa Club' ↔ 'Garufaclub': same province only
            if fuzzy_ok and not institution(okey, oname) and province and oprov \
                    and len(key2) >= 4 and any(
                    # a word any name may have is no name: 'JazzMadrid' isn't Jazzville, 'El Cultural' isn't an 'asociación cultural'
                    c and len(c) >= 4 and min(c, key2, key=len) not in _COMMON and (c.startswith(key2) or key2.startswith(c)
                                           or (min(len(c), len(key2)) >= 5 and (_ends(c, key2, oname) or _ends(key2, c, name)))
                                           or (len(key2) >= 8 and SequenceMatcher(None, c, key2).ratio() >= 0.93))
                    for c in cands):  # also 'Sala Lab Wagon' ↔ 'Wagon', 'Guineuta' ↔ 'Guineueta' 
                return oid
    return None


_COMMON = set("""sala club music musica live festival fest conciertos concierto rock records producciones promotora teatro centro
    cultural asociacion oficial official espacio casa social centre civic cafe events eventos band concerts sound metal punk
    hardcore local jazz del las los the bar""".split()) | {norm(p) for p in PROVINCES}


def _kin(con, oid: int, name: str, username: str) -> bool:
    """Is this account the organisation's, or only one that links the same website? They share a word of their names
    (2026-12-23: Bola 8, Xerez Hardcore, Sala Marte, Relapso Records were inside other organisations' entries: they had the
    same ticket shop or link page in their bio, or a promoter linked the venue it works with)."""
    def words(*xs):
        return {w for x in xs for w in re.split(r"[^a-z0-9]+", unicodedata.normalize("NFKD", unicodedata.normalize(
            "NFKC", x or "")).encode("ascii", "ignore").decode().lower().replace("_", " ")) if len(w) >= 4 and w not in _COMMON}
    flat = lambda *xs: " ".join(re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKD", unicodedata.normalize(
        "NFKC", x or "")).encode("ascii", "ignore").decode().lower()) for x in xs)
    o = con.execute("SELECT name FROM orgs WHERE id=?", (oid,)).fetchone()
    theirs = [o["name"]] + [r[0] for r in con.execute(
        "SELECT value FROM channels WHERE org_id=? AND type IN ('instagram', 'name') AND value != ?", (oid, username))]
    a, b = flat(name, username), flat(*theirs)
    return any(w in b for w in words(name, username)) or any(w in a for w in words(*theirs))


def upsert(con, name: str, province: str | None, kind_hint: str | None = None,
           channels: list[tuple[str, str | None]] = (), origin: str | None = None) -> int:
    """The organisation for these channels/name, created if new; adds the missing channels."""
    name = clean_name(name) or name
    key = norm(name) or norm(name.replace(" ", "")) or name.lower()  # 'La Bar' is only words `norm` drops
    oid = None
    ig = next((v for t, v in channels if t == "instagram" and v), None)
    for t, v in channels:
        if oid is None and (found := by_channel(con, t, v)):
            if t == "web" and ig and con.execute("SELECT 1 FROM channels WHERE org_id=? AND type='instagram'", (found,)).fetchone() \
                    and not _kin(con, found, name, ig):
                continue
            oid = found
    oid = oid or by_name(con, key, province, name=name)
    if oid is None:
        oid = con.execute("INSERT INTO orgs(name, key, kind, province, created, origin, found_at)"
                          " VALUES (?,?,?,?,?,?,?)", (name, key, kind_hint, province, time.time(), origin,
                                                     time.time())).lastrowid
    else:
        con.execute("UPDATE orgs SET province=COALESCE(province, ?), kind=COALESCE(kind, ?) WHERE id=?",
                    (province, kind_hint, oid))
    for t, v in channels:
        if v:
            con.execute("INSERT OR IGNORE INTO channels(type, value, org_id) VALUES (?,?,?)", (t, v, oid))
    return oid


# --- merging duplicates created before the matching rules improved ---------------------------------

FIELDS = ("kind", "province", "city", "country", "genres", "fit", "note", "class_src", "classified_at",
          "site_checked", "site_note", "origin")


def merge(con, apply: bool = False, log=print, only: str | None = None, exact: bool = False) -> int:
    """Pairs of organisations that `by_name` would match today (same province). The one classified
    from Instagram (else the older) is kept; the other's channels and links move to it. Pairs with two
    different Instagram accounts or websites are left apart: they may really be two organisations.
    `exact` (each sync): only the very same name, as when a corrected province meets an older entry (La Bohemia)."""
    ensure_schema(con)
    merged, seen = 0, set()
    for o in con.execute("SELECT * FROM orgs WHERE province IS NOT NULL ORDER BY id").fetchall():
        if not con.execute("SELECT 1 FROM orgs WHERE id=?", (o["id"],)).fetchone():
            continue  # already merged into another one
        oid = by_name(con, o["key"], o["province"], exclude=o["id"], name=o["name"], only_exact=exact)
        other = oid and con.execute("SELECT * FROM orgs WHERE id=?", (oid,)).fetchone()
        if exact and other and other["key"] != o["key"]:
            continue
        if not other or other["province"] != o["province"] or frozenset((o["id"], oid)) in seen:
            continue
        seen.add(frozenset((o["id"], oid)))
        if only and not any(only.lower() in n.lower() for n in (o["name"], other["name"])):
            continue  # `merge --only NAME`: one pair checked by hand (the batch had wrong ones)
        ch = lambda i, t: {c["value"] for c in con.execute("SELECT value FROM channels WHERE org_id=? AND type=?", (i, t))}
        clash = [t for t in ("instagram", "web") if ch(o["id"], t) and ch(oid, t) and not ch(o["id"], t) & ch(oid, t)]
        if clash:
            log(f"  · {o['name']} / {other['name']} ({o['province']}): no se juntan, {' y '.join(clash)} distintos")
            continue
        keep, drop = (other, o) if (other["class_src"] == "ig") > (o["class_src"] == "ig") or \
            ((other["class_src"] == "ig") == (o["class_src"] == "ig") and other["id"] < o["id"]) else (o, other)
        log(f"  {'✓' if apply else '·'} {keep['name']} ← {drop['name']} ({o['province']})")
        merged += 1
        if not apply:
            continue
        sets = ", ".join(f"{f}=COALESCE({f}, ?)" for f in FIELDS)
        con.execute(f"UPDATE orgs SET {sets}, created=MIN(created, ?) WHERE id=?",
                    [drop[f] for f in FIELDS] + [drop["created"], keep["id"]])
        con.execute("UPDATE OR IGNORE channels SET org_id=? WHERE org_id=?", (keep["id"], drop["id"]))
        con.execute("DELETE FROM channels WHERE org_id=?", (drop["id"],))
        con.execute("UPDATE accounts SET org_id=? WHERE org_id=?", (keep["id"], drop["id"]))
        con.execute("UPDATE venue_sites SET org_id=? WHERE org_id=?", (keep["id"], drop["id"]))
        con.execute("DELETE FROM orgs WHERE id=?", (drop["id"],))
        con.commit()
    if apply and merged:
        link_events(con)
    return merged


# --- sync ------------------------------------------------------------------------------------

def sync(con, log=print) -> None:
    ensure_schema(con)
    n0 = con.execute("SELECT COUNT(*) FROM orgs").fetchone()[0]

    # 0. A venue's town as union25's page labels it, over our guess from its bio.
    from .union25 import fix_places
    fix_places(con, log)

    # 1. Instagram accounts classified as organisations (their classification wins). An organisation can have several
    #    accounts and the last one read writes it: the owner's seeds go last (2026-12-23: 'Órbita // Püblic Club', a
    #    club night, hid PUBLÏC CLUB from the directory, and Copérnico The Club hid Sala Copérnico), and before them the one
    #    with the highest fit (Club Villanos, party nights, hid Sala Villanos).
    for a in con.execute("SELECT * FROM accounts WHERE status='ok' AND kind IN (%s) ORDER BY source IS 'seed', COALESCE(fit, 0),"
                         " rowid" %
                         ",".join("?" * len(ORG_KINDS)), ORG_KINDS).fetchall():
        oid = upsert(con, account_name(a["full_name"], a["username"]), a["province"], a["kind"],
                     [("instagram", a["username"]), ("web", bio_site(a["external_url"]))], "instagram")
        con.execute("UPDATE orgs SET kind=?, province=COALESCE(?, province), city=COALESCE(?, city), country=?,"
                    " genres=?, fit=?, note=?, doubt=?, class_src='ig', classified_at=? WHERE id=?",
                    (a["kind"], a["province"], a["city"], a["country"], a["genres"],
                     # the owner's seeds are in the directory whatever their tributes or covers say
                     # (owner, 2026-12-08: La Casa del Loco "hace también conciertos normales")
                     max(a["fit"] or 0, 2) if a["source"] == "seed" else a["fit"], a["note"], a["doubt"],
                     a["classified_at"], oid))
        con.execute("UPDATE accounts SET org_id=? WHERE username=?", (oid, a["username"]))
        name = con.execute("SELECT name FROM orgs WHERE id=?", (oid,)).fetchone()["name"]
        if not readable(name):  # created before decorative names were handled
            con.execute("UPDATE orgs SET name=? WHERE id=?", (account_name(a["full_name"], a["username"]), oid))
    for c in con.execute("SELECT value FROM channels WHERE type='web'").fetchall():
        if site_of(c["value"]) is None:  # shops, forms, link pages from older rules
            con.execute("DELETE FROM channels WHERE type='web' AND value=?", (c["value"],))

    # 2. Venues whose website agenda we read.
    for v in con.execute("SELECT * FROM venue_sites").fetchall():
        oid = v["org_id"] or upsert(con, v["name"], v["province"], v["kind"] or "venue",
                                    [("instagram", v["ig"]), ("web", site_of(v["site"]))], "site")
        if v["agenda_url"]:
            con.execute("INSERT OR IGNORE INTO channels VALUES ('agenda', ?, ?)", (v["agenda_url"], oid))
        con.execute("UPDATE venue_sites SET org_id=? WHERE name=?", (oid, v["name"]))

    # 3. Organisers named on venue event pages.
    for p in con.execute("SELECT * FROM promoters").fetchall():
        upsert(con, p["name"], p["province"], None, [("instagram", p["handle"])], "organiser")

    # 4. conciertos.club venue directory.
    for v in con.execute("SELECT * FROM venues").fetchall():
        url = f"{base_url(v['province'])[1]}/sala/{v['cc_slug']}" if v["cc_slug"] else None
        upsert(con, v["name"], v["province"], "venue", [("cc", url)], "cc")

    # 5. Venues named by events from any source (phase 3: the network grows from what it reads).
    #    Only places with relevant shows: 2+ events with fit ≥ 2, or one core (fit 3) event; or any
    #    place with BUSY_VENUE+ upcoming shown shows, so find_sites looks for its own agenda (replacing
    #    conciertos.club, owner 2026-12-05).
    for e in con.execute("SELECT venue, province, COUNT(*) AS n, SUM(fit>=2) AS good, MAX(fit) AS top,"
                         " SUM(date>=date('now') AND COALESCE(fit,1)>=1) AS up FROM events"
                         # a town given as the venue isn't a place ('Dalías', 2026-12-22)
                         " WHERE venue IS NOT NULL AND province IS NOT NULL AND venue IS NOT city"
                         " GROUP BY venue, province").fetchall():
        name = clean_name(e["venue"])
        if (e["good"] or 0) >= 2 or e["top"] == 3 or (e["up"] or 0) >= BUSY_VENUE:
            if usable_venue(name, e["province"]):
                upsert(con, name, e["province"], "venue", origin="event")
    # 6. Córdoba Rock's Guía del Rock (guide.py): its rock/metal associations are scene organisers by
    #    definition (fit 2 until Instagram or their events say otherwise); its venues are classified
    #    like any other, from their events or Instagram.
    from . import guide
    guide.ensure_schema(con)
    for g in con.execute("SELECT * FROM guide WHERE name<>'' AND province IS NOT NULL").fetchall():
        oid = upsert(con, g["name"], g["province"], g["kind"],
                     [("instagram", g["instagram"]), ("web", site_of(g["web"]))], "guide")
        con.execute("UPDATE orgs SET city=COALESCE(city, ?) WHERE id=?", (g["city"] or None, oid))
        if g["kind"] == "collective":
            con.execute("UPDATE orgs SET fit=2, class_src='guide', classified_at=?, note=? WHERE id=?"
                        " AND class_src IS NULL", (time.time(), f"{g['type'] or 'Asociación'} de rock y metal"
                        f" ({g['city'] or g['province']}), en la Guía del Rock de Córdoba Rock.", oid))
    # 7. union25's venue pages (union25.crawl_venues): their website and Instagram join the venue's
    #    organisation when the network already has it (from its shows, step 5, or any other source), so
    #    find_sites reads its agenda without a WebSearch. Not new orgs by themselves.
    from .union25 import VENUES_SQL
    con.executescript(VENUES_SQL)
    for v in con.execute("SELECT * FROM u25_venues WHERE name<>'' AND province IS NOT NULL").fetchall():
        oid = (by_channel(con, "web", v["web"]) or by_channel(con, "instagram", v["instagram"])
               or by_name(con, norm(clean_name(v["name"]) or v["name"]), v["province"], name=v["name"]))
        if oid is None:
            continue
        # its Instagram may be another's (a wine brand for La Bodega, a dance school for Backstage; owner, 2026-12-25)
        a = con.execute("SELECT kind, full_name FROM accounts WHERE username=? AND status='ok'", (v["instagram"],)).fetchone()
        wrong = a and a["kind"] not in ORG_KINDS and not _kin(con, oid, a["full_name"], v["instagram"])
        for t, val in (("web", v["web"]), ("instagram", None if wrong else v["instagram"])):
            if val:
                con.execute("INSERT OR IGNORE INTO channels(type, value, org_id) VALUES (?,?,?)", (t, val, oid))
        con.execute("UPDATE orgs SET city=COALESCE(city, ?) WHERE id=?", (v["city"], oid))
        if v["instagram"]:
            from .db import add_account
            if add_account(con, v["instagram"], "union25", "union25"):
                con.execute("UPDATE accounts SET priority=3, guess='venue' WHERE username=?", (v["instagram"],))
    con.commit()
    _infer_origins(con)

    link_events(con)
    _drop_ghosts(con, log)
    place_by_shows(con, log)
    by_its_shows(con, log)
    from . import review
    review.reapply_orgs(con)  # what the owner or a session corrected wins over all the above
    merge(con, apply=True, log=log, exact=True)
    mark_guessed(con)
    review.org_doubts(con)
    n1 = con.execute("SELECT COUNT(*) FROM orgs").fetchone()[0]
    log(f"  red: {n1} organizaciones ({n1 - n0} nuevas)")


def _drop_ghosts(con, log=print) -> int:
    """Venues made from a show's venue name that no show has any more, with no website or account: a name read wrong and
    corrected later (owner, 2026-12-23: '+Espárrago', a festival, was a venue since Hamlet's tour post)."""
    rows = con.execute("SELECT id, name FROM orgs o WHERE origin='event' AND kind='venue'"
                       " AND NOT EXISTS (SELECT 1 FROM org_events WHERE org_id=o.id)"
                       " AND NOT EXISTS (SELECT 1 FROM channels WHERE org_id=o.id)"
                       " AND NOT EXISTS (SELECT 1 FROM accounts WHERE org_id=o.id)"
                       " AND NOT EXISTS (SELECT 1 FROM venue_sites WHERE org_id=o.id)").fetchall()
    con.executemany("DELETE FROM orgs WHERE id=?", [(r["id"],) for r in rows])
    con.commit()
    if rows:
        log(f"  fichas de salas sin nada detrás, fuera: {', '.join(r['name'] for r in rows)}")
    return len(rows)


def place_by_shows(con, log=print) -> int:
    """A festival is where its shows are, not where the promoter whose website names it is (owner, 2026-12-17:
    Okkult Session and Rock The Sun, both at Barcelona's Poble Espanyol, in Madrid because Madness Live! is). Also
    the venues and collectives without a province. Only when all their shows are in one; never over the province
    of an Instagram account, nor for promoters, who work anywhere. A venue is only placed by shows at itself, not by
    one it announces elsewhere (Rainbow, a pub in Granada, went to Armilla for a show at Sala Riff). A venue without
    a town takes the one most of those shows name (La Perrera, Lezo)."""
    n = 0
    own = lambda o, r: r["role"] == "venue" or db.same_venue(*({"venue": v, "city": "", "province": "", "title": ""}
                                                               for v in (r["venue"], o["name"])))
    for o in con.execute("SELECT * FROM orgs WHERE kind='festival' AND (class_src IS NOT 'ig' OR province IS NULL)"
                         " OR kind IN ('venue','collective') AND province IS NULL").fetchall():
        at = con.execute("SELECT e.province, e.city, oe.role, e.venue, COUNT(*) AS n FROM org_events oe JOIN events e"
                         " ON e.key=oe.event_key WHERE oe.org_id=? AND e.province IS NOT NULL GROUP BY 1, 2, 3, 4"
                         " ORDER BY n DESC", (o["id"],)).fetchall()
        if o["kind"] == "venue":
            at = [r for r in at if own(o, r)]
        if len({r["province"] for r in at}) != 1 or at[0]["province"] == o["province"]:
            continue
        con.execute("UPDATE orgs SET province=?, city=? WHERE id=?", (at[0]["province"], at[0]["city"], o["id"]))
        con.execute("UPDATE promoters SET province=? WHERE key IN (?,?)", (at[0]["province"], o["key"], norm(o["name"])))
        log(f"  · {o['name']}: {o['province'] or 'sin provincia'} → {at[0]['province']}, donde son sus conciertos")
        n += 1
    for o in con.execute("SELECT * FROM orgs WHERE kind='venue' AND COALESCE(city, '')='' AND province IS NOT NULL").fetchall():
        towns = [r["city"] for r in con.execute(
            "SELECT e.city, e.venue, oe.role FROM org_events oe JOIN events e ON e.key=oe.event_key"
            " WHERE oe.org_id=? AND e.province=? AND COALESCE(e.city, '')<>''", (o["id"], o["province"])) if own(o, r)]
        town = max(sorted(set(towns)), key=towns.count, default=None)
        if town and towns.count(town) * 2 > len(towns):
            con.execute("UPDATE orgs SET city=? WHERE id=?", (town, o["id"]))
    con.commit()
    return n


SEVERAL = 3
BIG = re.compile(r"\b(arena|recinto|coliseum|plaza|placa|parc|pabell\w+|estadio|infraestructura|institucional|municipal|multiusos"
                 r"|congresos|auditorio|teatro cultural|clasica|comedia|entidad bancaria|fundacion|mercado|gran(des)? (formato|escala|aforo|giras|festival\w*|nombres)|conciertos grandes"
                 r"|grandes (giras|conciertos)|microteatro|warner)\b")


def by_its_shows(con, log=print) -> int:
    """A room with several shows that we accept (fit ≥ 1, so no tributes) is in the directory, though its account reads like a
    nightclub's (owner, 2027-01-01, on Sala Vizzio: "cuando tenga varios conciertos q nosotros aceptamos la metemos"). Not arenas,
    theatres nor institutions, which have hundreds. The note said why it was out: it isn't for readers."""
    n = 0
    for o in con.execute("SELECT o.* FROM orgs o JOIN org_events x ON x.org_id=o.id AND x.role='venue' JOIN events e ON e.key=x.event_key"
                         " WHERE o.kind='venue' AND o.fit<2 AND e.fit>=1 AND e.date>=date('now', '-180 days')"
                         " GROUP BY o.id HAVING COUNT(*)>=?", (SEVERAL,)).fetchall():
        if institution(o["key"], o["name"]) or BIG.search(norm_words(f"{o['name']} {o['note'] or ''}")):
            continue
        con.execute("UPDATE orgs SET fit=2, note='' WHERE id=?", (o["id"],))
        n += 1
    con.commit()
    log(f"  {n} salas en el directorio por sus conciertos")
    return n


def s_kind_organiser(kind: str | None) -> bool:
    return bool(kind) and kind != "venue"


def ensure_schema(con) -> None:
    from . import venues
    con.executescript(SCHEMA_SQL)
    venues.ensure_schema(con)
    cols = {r[1] for r in con.execute("PRAGMA table_info(orgs)")}
    for col, typ in (("site_checked", "REAL"), ("site_note", "TEXT"),  # find_sites
                     ("origin", "TEXT"),  # how it entered: instagram | site | organiser | cc | event
                     ("place_guessed", "INTEGER"),  # 1: its province is only that of the show that named it (mark_guessed)
                     ("found_at", "REAL"),  # when it entered (network page); see network.backfill_found
                     ("doubt", "TEXT"),  # what the classification wasn't sure of (review.org_doubts)
                     ("last_new", "REAL")):  # when we last found a new show of it (org_seen; stale_report)
        if col not in cols:
            con.execute(f"ALTER TABLE orgs ADD COLUMN {col} {typ}")
    con.execute(NOTE_EN_SQL)


def _signers(con, ig_orgs: dict[str, int]) -> dict[str, int]:
    """{post: the org that signs it}, when it was read on another account's page: a collab post ('Photo by Colilla
    Records', on @doctrinapunk's; owner, 2026-12-23) is also its author's announcement."""
    key = lambda x: re.sub(r"[^a-z0-9]", "", norm(x or ""))
    names = {r["username"]: key(r["full_name"]) for r in con.execute("SELECT username, full_name FROM accounts")}
    out = {}
    for p in con.execute("SELECT shortcode, username, alt, mentions FROM posts WHERE alt LIKE '% by %' AND mentions<>'[]'"):
        m = re.match(r"(?:Photo|Video)(?: shared)? by (.+?) (?:on [A-Z][a-z]+ \d|in )", p["alt"])
        by = key(m[1]) if m else ""
        for u in json.loads(p["mentions"] or "[]") if len(by) >= 4 else []:
            if u != p["username"] and u in ig_orgs and by in (key(u), names.get(u)):
                out[p["shortcode"]] = ig_orgs[u]
    return out


TITLE_ORG = re.compile(r"\s*([^:]{3,80}?)(?:(?:\s+(?:presenta|presentan|presents?|pres\.))?\s*:\s|\s+vol(?:umen)?\.?\s*\d)", re.I)


def _agenda_pages(con) -> set[str]:
    """Pages listing over 3 different shows: who one of them names doesn't organise them all (owner, 2026-12-30: Neon
    Collective had the 39 shows of Teatro Carrión's agenda). A tour or a run of dates is one show."""
    shows: dict[str, set[str]] = {}
    for e in con.execute("SELECT title, sources FROM events"):
        for s in json.loads(e["sources"]):
            if s.get("url") and s["type"] != "ig":
                shows.setdefault(s["url"], set()).add(norm(e["title"] or "")[:6])
    return {u for u, t in shows.items() if len(t) > 3}


def link_events(con) -> None:
    """Rebuild org_events: venue (event's venue name), organiser (named on the venue page the event
    came from), announcer (Instagram account that posted it)."""
    con.execute("DELETE FROM org_events")
    venue_orgs = {}
    for r in con.execute("SELECT id, key, province FROM orgs WHERE kind='venue' OR kind IS NULL"):
        venue_orgs.setdefault((r["key"], r["province"]), r["id"])
    # another name of an org is the place's name, whatever its kind ('CSA Las Vegas' = Sopa Jervía, a collective)
    for r in con.execute("SELECT c.value, o.id, o.province FROM channels c JOIN orgs o ON o.id=c.org_id"
                         " WHERE c.type='name'"):
        venue_orgs.setdefault((r["value"], r["province"]), r["id"])
    # a social centre or an ateneu hosts its shows though it is a collective (La Casa Invisible, 2026-12-23)
    for r in con.execute("SELECT id, key, province FROM orgs WHERE kind IN ('collective', 'festival') ORDER BY fit DESC, id"):
        venue_orgs.setdefault((r["key"], r["province"]), r["id"])
    ig_orgs = {r["value"]: r["org_id"] for r in con.execute("SELECT * FROM channels WHERE type='instagram'")}
    page_orgs: dict[str, list[int]] = {}
    agendas = _agenda_pages(con)
    placed = {r["key"]: r["province"] for r in con.execute("SELECT key, province FROM promoters")}
    for pg in con.execute("SELECT p.url, p.promoters, s.province, s.kind, s.org_id FROM venue_pages p"
                          " JOIN venue_sites s ON s.name=p.venue"):
        if s_kind_organiser(pg["kind"]) and pg["org_id"]:  # a promoter's/festival's own site
            page_orgs.setdefault(pg["url"], []).append(pg["org_id"])
        for name in json.loads(pg["promoters"] or "[]"):
            key = norm(clean_name(name))
            if pg["url"] in agendas and key not in norm(pg["url"]):  # a cycle's own page (…/ciclos/inverfest-2027) is all its
                continue
            oid = by_name(con, key, placed.get(key) or placed.get(norm(name)) or pg["province"], name=name)
            if oid:
                page_orgs.setdefault(pg["url"], []).append(oid)
    signed = _signers(con, ig_orgs)
    presents = {(r["key"], r["province"]): r["id"] for r in con.execute(
        "SELECT id, key, province FROM orgs WHERE kind IN ('promoter', 'collective', 'festival') ORDER BY fit, id DESC")}
    rows = []
    for e in con.execute("SELECT key, title, venue, province, sources FROM events"):
        # 'Martell Rovellat presenta: Mothgruth + …', 'Diabolical Mayhem: Sepulcre + …' (owner, 2026-12-27)
        if (m := TITLE_ORG.match(e["title"] or "")) and (oid := presents.get((norm(m[1]), e["province"]))):
            rows.append((oid, e["key"], "organiser"))
        # without a venue it is nobody's: 'Loopbar Records', whose key was empty, had every such show of Granada (owner, 2026-12-29)
        vid = (v := norm(e["venue"])) and venue_orgs.get((v, e["province"]))
        if vid:
            rows.append((vid, e["key"], "venue"))
        for s in json.loads(e["sources"]):
            if s["type"] == "ig" and s.get("account") in ig_orgs:
                rows.append((ig_orgs[s["account"]], e["key"], "announcer"))
            if s["type"] == "ig" and (m := re.search(r"/(?:p|reel|tv)/([\w-]+)", s.get("url") or "")) and m[1] in signed:
                rows.append((signed[m[1]], e["key"], "announcer"))
            for oid in page_orgs.get(s.get("url"), []):
                rows.append((oid, e["key"], "organiser"))
    con.executemany("INSERT OR IGNORE INTO org_events VALUES (?,?,?)", rows)
    _seen(con)
    con.commit()


def _seen(con) -> None:
    """org_seen: when each org's show was first linked to it; orgs.last_new: its newest one (owner,
    2026-12-14: which organisations went quiet). The first time, the date is estimated from the show's
    sources: its Instagram post's time, its web page's first read."""
    con.execute("CREATE TABLE IF NOT EXISTS org_seen (org_id INTEGER NOT NULL, event_key TEXT NOT NULL,"
                " first_seen REAL NOT NULL, PRIMARY KEY (org_id, event_key))")
    now = time.time()
    if not con.execute("SELECT 1 FROM org_seen LIMIT 1").fetchone():
        posts = {r[0]: r[1] for r in con.execute("SELECT shortcode, taken_at FROM posts WHERE taken_at IS NOT NULL")}
        pages = {r[0]: r[1] for r in con.execute("SELECT url, fetched FROM venue_pages WHERE fetched IS NOT NULL")}
        when = {}
        for e in con.execute("SELECT key, sources FROM events WHERE key IN (SELECT event_key FROM org_events)"):
            ts = []
            for src in json.loads(e["sources"]):
                u = src.get("url") or ""
                m = re.search(r"instagram\.com/p/([\w-]+)", u)
                t = posts.get(m[1]) if m else pages.get(u)
                if t:
                    ts.append(t / 1000 if t > 1e11 else t)
            when[e["key"]] = min(ts) if ts else now
        con.executemany("INSERT OR IGNORE INTO org_seen VALUES (?,?,?)",
                        [(r[0], r[1], when.get(r[1], now)) for r in
                         con.execute("SELECT DISTINCT org_id, event_key FROM org_events").fetchall()])
    else:
        con.execute("INSERT OR IGNORE INTO org_seen SELECT DISTINCT org_id, event_key, ? FROM org_events", (now,))
    con.execute("UPDATE orgs SET last_new=(SELECT MAX(first_seen) FROM org_seen WHERE org_id=orgs.id)")


STALE_DAYS = 30


def stale_report(con, days: int = STALE_DAYS) -> str | None:
    """The directory's organisations with no new show for `days` (owner, 2026-12-14: a monthly Telegram
    report of the "rotten" ones), by province; None if there are none."""
    cut = time.time() - days * 86400
    rows = con.execute(
        "SELECT name, kind, province, last_new, found_at FROM orgs WHERE fit>=2 AND COALESCE(country,'ES')='ES'"
        " AND COALESCE(last_new, found_at, created) < ? ORDER BY province, COALESCE(last_new, 0)", (cut,)).fetchall()
    if not rows:
        return None
    total = con.execute("SELECT COUNT(*) FROM orgs WHERE fit>=2 AND COALESCE(country,'ES')='ES'").fetchone()[0]
    out = [f"🍂 {len(rows)} de {total} organizaciones del directorio llevan más de {days} días sin un concierto nuevo:"]
    prov = None
    for r in rows:
        if r["province"] != prov:
            prov = r["province"]
            out.append(f"\n{prov or 'Sin provincia'}")
        last = time.strftime("%-d %b %Y", time.localtime(r["last_new"])) if r["last_new"] else "nunca"
        out.append(f"· {r['name']} ({r['kind'] or '?'}): último {last}")
    return "\n".join(out)


# --- classification of organisations without an Instagram classification ----------------------

SCHEMA = {
    "type": "object",
    "properties": {"items": {"type": "array", "items": {
        "type": "object",
        "properties": {
            "id": {"type": "integer"},
            "kind": {"type": "string", "enum": KINDS},
            "province": {"type": "string", "enum": [""] + list(PROVINCES)},
            "city": {"type": "string"},
            "genres": {"type": "array", "items": {"type": "string", "enum": list(STYLES)}},
            "fit": {"type": "integer", "minimum": 0, "maximum": 3},
            "note": {"type": "string", "description": "max 12 words, Spanish"},
            "doubt": {"type": "string", "description": "Spanish, '' if none"},
            "doubt_about": {"type": "string", "enum": ["none", "place", "deduced", "identity", "closed", "edition", "fit"]},
        },
        "required": ["id", "kind", "province", "city", "genres", "fit", "note", "doubt", "doubt_about"]}}},
    "required": ["items"],
}

PROMPT = """Classify these organisations for an agenda of independent and underground concerts in Spain.
They were found on venue websites and event listings, not on social media: judge them by the events
they organise or host (given below with style and a relevance score 0–3 computed per event; a
sample, best-described first, out of events_total).
Many events come from listings that give only a band name: an event with style "otros" and a low
score is usually a band nobody could identify, not evidence of mainstream music. Judge a venue by the
events that say what they are (a bar with a blues jam, rock, soul and punk nights is relevant even if
most of its other nights are unknown local bands); fit 0 needs events that are clearly tributes,
covers or parties. Arenas, pavilions, fairgrounds, congress palaces and big theatres that host
large touring acts are fit 1 at most, even when some of those tours are metal or punk: the owner
looks for the scene's own places, not the infrastructure of big tours.

The site is about non-commercial, independent live music of any style: small venues, bars with live
music, social centres, self-managed spaces, independent promoters and festivals (metal, punk, hardcore,
but also jazz, pop, hip hop, flamenco, electronic, folk). It leaves out tribute/cover bands and
nightclub/party promoters.

For each organisation give:
- kind: promoter (organises concerts), venue (sala/bar/space with shows), collective (CSA, ateneo,
  asociación cultural), festival, media, label, band, artist, shop, other (sponsors, majors, ticket
  sellers, institutions)
- province, city (Spain)
- genres: styles of what it programmes
- fit: 3 core underground scene (metal, hardcore, punk, DIY/CSA); 2 any small or independent place or
  organiser of original live music, any style, mixed programming included; 1 big commercial or institutional
  infrastructure (arenas, auditoriums, big theatres, chains, big tour promoters); 0 mostly tributes/covers,
  party/perreo nights, majors, not culture
- note: very short description in Spanish, read by the public: never your doubts or what is missing
  ("verificar provincia", "ubicación no indicada")
- doubt: for the site's owner, never public: what you weren't sure of and would mislead a reader if wrong (the
  town or province, whether it is one place or another, whether it still exists), with what made you doubt, in
  one short Spanish sentence; '' if none. A promoter, label or media without a known town is not a doubt, nor is
  how much of the programme is DJs, parties or covers, how commercial or self-managed it is, or not seeing concerts
  in the posts: that is what fit is for
- doubt_about: what the doubt is about: place (its town or province: you can't tell between places, or something
  contradicts it), deduced (nothing contradicts the town you gave, it is only not stated outright: taken from its name,
  a tag, a venue, its shows), identity (whether it is one place or another, or what it is), closed (whether it still
  exists), edition (a festival's last edition has passed, or the next isn't announced), fit (its style, its programme, how
  commercial, municipal or self-managed it is, few or no concerts seen), none

Organisations (JSON):
{data}
"""


def _events(con, oid: int) -> list:
    """The org's events but the vetoed ones (tributes, Candlelight): a venue is judged by the rest of its
    nights (owner, 2026-12-08: La Casa del Loco, fit 1 from its tribute nights, has normal concerts too)."""
    return [r for r in con.execute("SELECT e.date, e.title, e.artists, e.venue, e.city, e.genres, e.fit, oe.role"
                                   " FROM org_events oe JOIN events e ON e.key=oe.event_key WHERE oe.org_id=?"
                                   # events that say what they are first: a sample of the latest only was
                                   # mostly bare band names from conciertos.club (Lemon Rock, 2026-12-03)
                                   " ORDER BY e.genres NOT LIKE '%otros%' DESC, e.fit DESC, e.date DESC", (oid,))
            if not db.vetoed(r["title"], json.loads(r["artists"] or "[]"))]


def _evidence(con, oid: int) -> list[dict]:
    return [{"date": r["date"], "title": r["title"], "venue": r["venue"], "city": r["city"], "role": r["role"],
             "styles": json.loads(r["genres"] or "[]"), "fit": r["fit"]} for r in _events(con, oid)[:12]]


RECLASSIFY_DAYS = 30   # orgs classified from their events are judged again: more events, better evidence


def classify(con, batch: int = 15, limit: int = 120, log=print) -> int:
    """Organisations not classified from Instagram, with events as evidence (again after
    RECLASSIFY_DAYS: Lemon Rock was judged fit 0 from ten bare band names; owner, 2026-12-03). Venues from
    conciertos.club are only classified when at least one of their events is relevant (fit ≥ 2):
    hundreds of auditoriums, churches and bars would otherwise eat the quota."""
    rows = con.execute(
        "SELECT o.* FROM orgs o WHERE ((o.class_src IS NULL AND o.classified_at IS NULL)"
        " OR (o.class_src='events' AND o.classified_at < ?)) AND EXISTS ("
        " SELECT 1 FROM org_events oe JOIN events e ON e.key=oe.event_key WHERE oe.org_id=o.id"
        " AND (oe.role<>'venue' OR e.fit>=2)) ORDER BY o.classified_at IS NOT NULL, o.id LIMIT ?",
        (time.time() - RECLASSIFY_DAYS * 86400, limit)).fetchall()
    done = 0
    for i in range(0, len(rows), batch):
        part = rows[i:i + batch]
        data = []
        for o in part:
            chans = {c["type"]: c["value"] for c in con.execute("SELECT * FROM channels WHERE org_id=?", (o["id"],))}
            data.append({"id": o["id"], "name": o["name"], "seen_as": o["kind"] or "organiser",
                         "province": o["province"], "website": chans.get("web"),
                         "instagram": chans.get("instagram"), "events": _evidence(con, o["id"]),
                         "events_total": len(_events(con, o["id"]))})
        res = llm.ask(PROMPT.format(data=json.dumps(data, ensure_ascii=False, indent=1)), SCHEMA)
        got = {it["id"]: it for it in res["items"]}
        now = time.time()
        for o in part:
            it = got.get(o["id"])
            if it is None:
                con.execute("UPDATE orgs SET classified_at=? WHERE id=?", (now, o["id"]))
                continue
            con.execute("UPDATE orgs SET kind=?, province=COALESCE(?, province), city=?, country='ES', genres=?,"
                        " fit=?, note=?, doubt=?, class_src='events', classified_at=? WHERE id=?",
                        (it["kind"], it["province"] or None, it["city"] or None, json.dumps(it["genres"]),
                         it["fit"], it["note"], doubt_of(it), now, o["id"]))
        con.commit()
        done += len(part)
    if done:
        log(f"  {done} organizaciones clasificadas por sus eventos")
    return done


# --- the directory's notes in English (owner, 2026-12-19: the page in English showed them in Spanish) ----------
# Kept by the Spanish text, so a note that changes is translated again and the same note is translated once.
NOTE_EN_SQL = "CREATE TABLE IF NOT EXISTS note_en (es TEXT PRIMARY KEY, en TEXT)"
NOTE_PROMPT = """Translate into natural British English these short Spanish descriptions of Spanish music venues,
promoters, collectives and festivals, for a gig guide's English page. Keep names of places, bands, people and
neighbourhoods as they are; keep the meaning and length; no comments. Return each with its id.

{notes}"""
NOTE_SCHEMA = {"type": "object", "properties": {"notes": {"type": "array", "items": {"type": "object", "properties": {
    "id": {"type": "integer"}, "en": {"type": "string"}}, "required": ["id", "en"]}}}, "required": ["notes"]}


def translate_notes(con, log=print, batch: int = 60) -> int:
    """English for the directory's notes not translated yet, a batch of notes per Claude call."""
    ensure_schema(con)
    todo = [r[0] for r in con.execute(
        "SELECT DISTINCT note FROM orgs WHERE fit>=2 AND note<>'' AND note NOT IN (SELECT es FROM note_en)")]
    done = 0
    for k in range(0, len(todo), batch):
        part = todo[k:k + batch]
        got = llm.ask(NOTE_PROMPT.format(notes="\n".join(f"{i}. {t}" for i, t in enumerate(part))), NOTE_SCHEMA)
        en = {x["id"]: x["en"].strip() for x in got["notes"] if x["en"].strip()}
        con.executemany("INSERT OR REPLACE INTO note_en VALUES (?,?)", [(t, en[i]) for i, t in enumerate(part) if i in en])
        con.commit()
        done += len(en)
    if done:
        log(f"  {done} notas del directorio traducidas al inglés")
    return done


# --- directory for the site ------------------------------------------------------------------

def directory(con, since: str) -> list[dict]:
    out = []
    ensure_schema(con)
    note_en = dict(con.execute("SELECT es, en FROM note_en"))
    for o in con.execute("SELECT * FROM orgs WHERE fit>=2 AND COALESCE(country,'ES')='ES' AND kind IN (%s)"
                         " ORDER BY province, kind, name" % ",".join("?" * len(ORG_KINDS)), ORG_KINDS):
        ch = {c["type"]: c["value"] for c in con.execute("SELECT * FROM channels WHERE org_id=?", (o["id"],))}
        acc = ch.get("instagram") and con.execute("SELECT followers, last_fetched FROM accounts WHERE username=?",
                                                  (ch["instagram"],)).fetchone()
        seen: dict[str, int] = {}
        keys: list[str] = []
        for r in con.execute("SELECT DISTINCT e.key, e.venue, oe.role FROM org_events oe JOIN events e"
                             " ON e.key=oe.event_key WHERE oe.org_id=? AND e.date>=? ORDER BY e.date, e.time",
                             (o["id"], since)):
            if r["key"] not in keys:  # one event can link as venue and announcer
                keys.append(r["key"])
            if r["role"] == "organiser" and r["venue"]:
                seen[r["venue"]] = seen.get(r["venue"], 0) + 1
        out.append({"n": o["name"], "k": o["kind"], "p": o["province"], "c": o["city"],
                    "g": json.loads(o["genres"] or "[]"), "f": o["fit"], "no": o["note"], "ne": note_en.get(o["note"]),
                    "ig": ch.get("instagram"), "w": ch.get("web"), "fo": acc["followers"] if acc else None,
                    "e": len(keys), "ek": keys, "sv": sorted(seen.items(), key=lambda x: -x[1])[:4],
                    "rd": _reading(con, o, acc)})
    return out


# A postal code's first two figures are the province
POSTAL = dict(zip(range(1, 53), (
    "Álava", "Albacete", "Alicante", "Almería", "Ávila", "Badajoz", "Baleares", "Barcelona", "Burgos", "Cáceres", "Cádiz", "Castellón",
    "Ciudad Real", "Córdoba", "A Coruña", "Cuenca", "Girona", "Granada", "Guadalajara", "Gipuzkoa", "Huelva", "Huesca", "Jaén", "León", "Lleida",
    "La Rioja", "Lugo", "Madrid", "Málaga", "Murcia", "Navarra", "Ourense", "Asturias", "Palencia", "Las Palmas", "Pontevedra", "Salamanca",
    "Santa Cruz de Tenerife", "Cantabria", "Segovia", "Sevilla", "Soria", "Tarragona", "Teruel", "Toledo", "Valencia", "Valladolid", "Bizkaia",
    "Zamora", "Zaragoza", "Ceuta", "Melilla")))
CODE = re.compile(r"(?<![\d.,/+-])((?:0[1-9]|[1-4]\d|5[0-2])\d{3})(?=[\s,.()·–-]{1,4}[A-ZÁÉÍÓÚÀÈÒÑ])")  # a name after it: the town (Clubtura's 'Rexistro 15986 de 27 de xullo' isn't one)
LEGAL = ("/aviso-legal/", "/contacto/", "/politica-de-privacidad/")
OWN_ADDRESS = re.compile(r"domicili|direcci[oó]n|adre[cç]a|enderezo|helbide|sede|seu social|\b[NC]\.?I\.?F\b|contact|\b(?:c/|calle|carrer|r[uú]a|avda|avenida|plaza|pla[cç]a|barri[oa]|ronda|paseo)", re.I)
HOSTING = re.compile(r"hosting|alojad|alojamiento|allotja|servidor|encargad[oa]s? del? tratamiento|agencia espa[nñ]ola|protecci[oó]n de datos \(|aepd|jorge juan", re.I)


def address_in(text: str) -> tuple[str, str] | None:
    """(province, the words that say it): the postal code a website gives as its own address. Not its hosting company's, nor when it gives several provinces alike."""
    found: dict[str, list[str]] = {}
    for m in CODE.finditer(text):
        before = text[max(0, m.start() - 160):m.start()]
        if OWN_ADDRESS.search(before) and not HOSTING.search(text[max(0, m.start() - 260):m.end() + 60]):
            found.setdefault(POSTAL[int(m[1][:2])], []).append(text[max(0, m.start() - 60):m.end() + 30].strip())
    top = sorted(found.items(), key=lambda x: -len(x[1]))
    return (top[0][0], top[0][1][0]) if top and (len(top) == 1 or len(top[0][1]) > len(top[1][1])) else None


def read_address(url: str) -> tuple[str, str, str] | None:
    """The address on a website's legal notice or contact page: (province, its words, the page)."""
    from .venues import fetch
    p = urllib.parse.urlsplit(url if "://" in url else "https://" + url)
    for path in LEGAL:
        try:
            got = fetch(f"{p.scheme}://{p.netloc}{path}")
        except (OSError, ValueError, http.client.HTTPException):
            continue
        to = got and urllib.parse.urlsplit(got[1])
        if to and to.path.strip("/") and to.netloc.removeprefix("www.") == p.netloc.removeprefix("www."):  # nor sent to the front page or another site
            text = re.sub(r"<(script|style)\b.*?</\1>|<[^>]+>", " ", got[0], flags=re.S | re.I)
            if at := address_in(re.sub(r"\s+", " ", html.unescape(text))):
                return *at, got[1]
    return None


def place_by_site(con, limit: int = 40, log=print) -> int:
    """Where an organisation without a province is, from its own website's legal notice (owner, 2027-01-02: many of them on
    the map were out of Spain's provinces: agencies and magazines that say they work everywhere). Each asked once in 60 days.
    Checked that day on 130 whose province we knew: 25 gave an address, 20 the same. Not festivals: theirs is the company's."""
    from . import review
    from concurrent.futures import ThreadPoolExecutor
    review.ensure_schema(con)
    con.execute("CREATE TABLE IF NOT EXISTS place_asked (org_id INTEGER PRIMARY KEY, at REAL)")
    todo = []
    for o in con.execute("SELECT * FROM orgs WHERE fit>=2 AND COALESCE(province, '')='' AND COALESCE(country, 'ES')='ES' AND kind NOT IN ('venue', 'festival') AND id NOT IN"
                         " (SELECT org_id FROM place_asked WHERE at>?)", (time.time() - 60 * 86400,)).fetchall():
        sites = [r[0] for r in con.execute("SELECT value FROM channels WHERE org_id=? AND type='web'", (o["id"],))]
        sites += [u for (x,) in con.execute("SELECT external_url FROM accounts WHERE org_id=?", (o["id"],)) if (u := bio_site(x))]
        if sites:
            todo.append((o["id"], o["name"], sites[0]))
    todo = todo[:limit]
    with ThreadPoolExecutor(8) as pool:
        got = list(pool.map(lambda t: read_address(t[2]), todo))
    n = 0
    for (oid, name, _), at in zip(todo, got):
        con.execute("INSERT OR REPLACE INTO place_asked VALUES (?, ?)", (oid, time.time()))
        if at:
            review.fix(con, f"org:{oid}", "province", at[0], f"{at[2]}: «{at[1]}»")
            log(f"  · {name}: {at[0]} («{at[1]}»)")
            n += 1
    con.commit()
    log(f"  {n} de {len(todo)} organizaciones situadas por el aviso legal de su web")
    return n


def mark_guessed(con) -> int:
    """`orgs.place_guessed`: 1 when the place is only deduced, 0 when we know it (owner, 2026-12-29, after Humo
    Internacional, from Oviedo, was in Barcelona; only to query, never shown). Named on a venue's website, an organiser
    takes the place of that show. Sure ones: an Instagram account that was read says it, or a person or a session checked
    it (`review --set org:ID province …`, also with the same value), unless its reason begins with "deducida" (2027-01-02: an
    organiser that says nowhere where it is, whose nights are all in one town). Venues and festivals are where their shows are."""
    from . import review
    ensure_schema(con)
    review.ensure_schema(con)
    con.execute(
        "UPDATE orgs SET place_guessed = (origin='organiser' AND province IS NOT NULL AND kind NOT IN ('venue', 'festival')"
        " AND NOT EXISTS (SELECT 1 FROM accounts a WHERE a.classified_at IS NOT NULL AND a.province=orgs.province"
        " AND (a.org_id=orgs.id OR a.username IN (SELECT value FROM channels WHERE org_id=orgs.id AND type='instagram')))"
        " AND NOT EXISTS (SELECT 1 FROM review_log l WHERE l.key='org:' || orgs.id AND l.op='org' AND l.field='province'"
        " AND l.status='applied') OR COALESCE((SELECT l.why FROM review_log l WHERE l.key='org:' || orgs.id AND l.op='org' AND l.field='province'"
        " AND l.status='applied' ORDER BY l.at DESC LIMIT 1), '') LIKE 'deducida%')")
    con.commit()
    return con.execute("SELECT COUNT(*) FROM orgs WHERE place_guessed=1 AND fit>=2").fetchone()[0]


def _reading(con, o, acc) -> dict:
    """What is read of an organisation and when, or why its website isn't read (shown in the directory;
    it replaced the separate "fuentes" page, owner 2026-12-05)."""
    day = lambda ts: dt.datetime.fromtimestamp(ts).date().isoformat() if ts else None
    rd = {}
    if acc and acc["last_fetched"]:
        rd["ig"] = day(acc["last_fetched"])
    vs = con.execute("SELECT site, agenda_url, last_crawled, empty_runs FROM venue_sites WHERE org_id=?"
                     " ORDER BY last_crawled DESC", (o["id"],)).fetchone()
    if vs:
        rd["web"] = {"u": vs["agenda_url"] or vs["site"], "lf": day(vs["last_crawled"]),
                     "z": bool(vs["last_crawled"] and (vs["empty_runs"] or 0) >= 1)}
    elif o["site_checked"] is None:
        rd["why"] = "pending"
    else:
        note = o["site_note"] or ""
        m = re.match(r"https?://\S+?: (.+)$", note)
        rd["why"] = m[1] if m else "sin web conocida" if note in ("", "sin web") else None
    return rd


DIRECTORY_SQL = ("SELECT COUNT(*) FROM orgs WHERE fit>=2 AND COALESCE(country,'ES')='ES' AND kind IN"
                 " ('promoter','venue','collective','festival','media')")
ORIGIN_ES = {"instagram": "Instagram", "site": "webs de venues.txt", "organiser": "organizadores en webs",
             "cc": "conciertos.club", "event": "salas de eventos", None: "?"}


def _infer_origins(con) -> None:
    """Organisations created before `origin` existed: guess it from their channels."""
    organisers = {norm(clean_name(r["name"])) for r in con.execute("SELECT name FROM promoters")}
    for o in con.execute("SELECT id, key FROM orgs WHERE origin IS NULL").fetchall():
        types = {c["type"] for c in con.execute("SELECT type FROM channels WHERE org_id=?", (o["id"],))}
        origin = ("instagram" if "instagram" in types else "site" if "agenda" in types else
                  "cc" if "cc" in types else "organiser" if o["key"] in organisers else "event")
        con.execute("UPDATE orgs SET origin=? WHERE id=?", (origin, o["id"]))
    con.commit()


def snapshot(con, since: str) -> None:
    """Today's size of the network (one row per day; the last build of the day wins)."""
    ensure_schema(con)
    q = lambda sql, *a: con.execute(sql, a).fetchone()[0]
    con.execute("INSERT OR REPLACE INTO growth VALUES (?,?,?,?,?,?,?)", (
        dt.date.today().isoformat(), q("SELECT COUNT(*) FROM orgs"), q(DIRECTORY_SQL),
        q("SELECT COUNT(DISTINCT org_id) FROM channels WHERE type='instagram'"),
        q(DIRECTORY_SQL + " AND NOT EXISTS (SELECT 1 FROM channels c WHERE c.org_id=orgs.id AND c.type='instagram')"),
        q("SELECT COUNT(*) FROM venue_sites WHERE last_crawled IS NOT NULL"),
        q("SELECT COUNT(*) FROM events WHERE date>=?", since)))
    con.commit()


def status(con) -> None:
    from . import budget
    ensure_schema(con)
    q = lambda sql, *a: con.execute(sql, a).fetchall()
    print("organizaciones:", q("SELECT COUNT(*) FROM orgs")[0][0], "· en el directorio (fit≥2):", q(DIRECTORY_SQL)[0][0])
    print("  con Instagram:", q("SELECT COUNT(DISTINCT org_id) FROM channels WHERE type='instagram'")[0][0],
          "· con web:", q("SELECT COUNT(DISTINCT org_id) FROM channels WHERE type='web'")[0][0],
          "· webs leídas:", q("SELECT COUNT(*) FROM venue_sites WHERE last_crawled IS NOT NULL")[0][0],
          "· sin Instagram en el directorio:",
          q(DIRECTORY_SQL + " AND NOT EXISTS (SELECT 1 FROM channels c WHERE c.org_id=orgs.id AND c.type='instagram')")[0][0])
    week = time.time() - 7 * 86400
    new = q("SELECT origin, COUNT(*), SUM(fit>=2) FROM orgs WHERE created>=? GROUP BY origin ORDER BY 2 DESC", week)
    if new:
        print("  nuevas en 7 días por origen:",
              ", ".join(f"{ORIGIN_ES.get(o, o)} {n} ({g or 0} relevantes)" for o, n, g in new))
    rows = q("SELECT * FROM growth ORDER BY day DESC LIMIT 8")[::-1]
    if rows:
        print("  crecimiento:   día         orgs  directorio  sin IG  webs  eventos")
        for r in rows:
            print(f"                {r['day']}  {r['orgs']:5}  {r['directory']:10}  {r['web_only']:6}"
                  f"  {r['sites_read']:4}  {r['upcoming']:7}")
    print("  hoy:", " · ".join(f"{budget.NAMES[k]} {u}/{lim}" for k, (u, lim) in budget.usage().items()))


# --- phase 2: find websites so the list of sites to read grows by itself --------------------------

LINKPAGE = re.compile(r"linktr\.ee|lnk\.bio|linkin\.bio|beacons\.ai|bio\.site|hoo\.be|campsite\.bio|solo\.to|"
                      r"taplink|allmylinks|carrd\.co", re.I)
DIRECTORIES = re.compile(r"conciertos\.club|conciertosen|escenaensevilla|laganzua|songkick|bandsintown|"
                         r"wikipedia|tripadvisor|yelp|google\.|facebook|instagram|timeout|guiadelocio|"
                         r"lavanguardia|elpais|diario|europapress|20minutos|eventbrite|ticket|entradas", re.I)

SITE_PROMPT = """Find the official website of "{name}", a {kind} in {place}, Spain. {note}

Search the web. Return the organisation's own website (its own domain, ideally with its agenda of
concerts or events), not social networks, link-in-bio pages, ticket shops, news, listings or
directories (conciertos.club, La Ganzúa, Songkick…). If you are not sure it is this organisation,
or it has no website of its own, return url "" and confident false.
"""
SITE_SCHEMA = {"type": "object", "properties": {"url": {"type": "string"}, "confident": {"type": "boolean"}},
               "required": ["url", "confident"]}


def _looks_like(con_text: str, name: str) -> bool:
    """The page mentions the organisation's name (its longest word, at least)."""
    words = [w for w in re.findall(r"\w+", norm_words(name)) if len(w) >= 4 and w not in
             {"sala", "club", "live", "music", "producciones", "promociones", "festival", "fest", "granada",
              "madrid", "malaga", "conciertos", "rock", "espacio", "asociacion", "cultural"}]
    t = norm_words(con_text)
    return bool(words) and any(w in t for w in sorted(words, key=len, reverse=True)[:2])


@functools.lru_cache(100_000)
def norm_words(s: str | None) -> str:
    s = unicodedata.normalize("NFKD", (s or "").lower())
    return "".join(c for c in s if not unicodedata.combining(c))


def _from_link_page(url: str) -> list[str]:
    """Non-social links of a link-in-bio page (Linktree…), in page order."""
    from . import venues
    try:
        got = venues.fetch(url)
    except Exception:
        return []
    if not got:
        return []
    out = []
    for href in re.findall(r'href=["\'](https?://[^"\']+)', got[0]):
        s = site_of(href)
        if s and not LINKPAGE.search(href) and not DIRECTORIES.search(href) and s not in out:
            out.append(s)
    return out


def _validate(url: str, name: str, handle: str | None = None) -> tuple[str | None, str]:
    """(site, why not): the home page loads, robots.txt lets us (and Anthropic) read it, and the page
    or the domain names the organisation ('salavol.com' for VOL)."""
    from . import venues
    if not venues.allowed(url):
        return None, "robots.txt no permite leerla"
    try:
        got = venues.fetch(url)
    except Exception as e:
        return None, f"no carga ({type(e).__name__})"
    if not got:
        return None, "robots.txt no permite leerla"
    host = norm(urllib.parse.urlsplit(got[1]).netloc)
    words = [w for w in re.findall(r"\w+", norm_words(name)) if len(w) >= 3] + ([norm(handle)] if handle else [])
    if not (_looks_like(got[0][:200000], name) or any(norm(w) and norm(w) in host for w in words)):
        return None, "no parece suya"
    return site_of(got[1]), ""


# Venues whose own agenda we want even if they aren't "scene" (owner, 2026-12-05): any venue with
# BUSY_VENUE+ upcoming shown shows. Their shows came only from conciertos.club, which is to be replaced
# by the venues' own websites (see `cc_coverage`).
BUSY_VENUE = 2
# find_sites looks up the website of any venue (already an org) with an upcoming shown show, busiest
# first (owner, 2026-12-07: Cadillac Solitario, organizer of a show page, had no url in its schema.org
# data: one upcoming show, so its website, cadillacsolitario.com, was never looked for).
SITE_LOOKUP_UP = 1
UPCOMING_AT = """(SELECT COUNT(*) FROM org_events oe JOIN events e ON e.key=oe.event_key WHERE oe.org_id=o.id AND oe.role='venue' AND e.date>=date('now') AND COALESCE(e.fit,1)>=1)"""


def find_sites(con, max_lookups: int = 30, log=print) -> int:
    """Organisations without a read website — relevant ones (fit ≥ 2) and any venue with upcoming
    shown shows — busiest first: try the link page in their Instagram bio, then a WebSearch by name;
    a found site is validated and added to the sites whose agenda is read. Organisations with a site
    that isn't read yet are added too."""
    ensure_schema(con)
    added = 0
    # Already known websites that aren't read yet.
    for r in con.execute(
            "SELECT o.*, c.value AS web FROM orgs o JOIN channels c ON c.org_id=o.id AND c.type='web'"
            " WHERE ((o.fit>=2 AND o.kind IN ('venue','promoter','collective','festival'))"
            f"  OR (o.kind='venue' AND {UPCOMING_AT}>=?)) AND o.province IS NOT NULL"
            " AND NOT EXISTS (SELECT 1 FROM venue_sites s WHERE s.org_id=o.id)"
            # not checked yet, or checked before this website joined the org (Sala Villanos: 'sin web'
            # on 2026-11-30, then its Instagram account brought villanosdeljazz.es and it was never read)
            " AND (o.site_checked IS NULL OR COALESCE(o.site_note, '') NOT LIKE c.value || '%')",
            (SITE_LOOKUP_UP,)).fetchall():
        ig = con.execute("SELECT value FROM channels WHERE org_id=? AND type='instagram'", (r["id"],)).fetchone()
        site, why = _validate(r["web"], r["name"], ig["value"] if ig else None)  # bio links: shops, forms…
        con.execute("UPDATE orgs SET site_checked=?, site_note=? WHERE id=?",
                    (time.time(), site or f"{r['web']}: {why}", r["id"]))
        if site:
            added += _add_site(con, r, site)
    con.commit()
    rows = con.execute(
        f"SELECT o.*, (SELECT COUNT(*) FROM org_events oe WHERE oe.org_id=o.id) AS n, {UPCOMING_AT} AS up,"
        " (SELECT a.external_url FROM channels c JOIN accounts a ON a.username=c.value WHERE c.org_id=o.id"
        "  AND c.type='instagram' LIMIT 1) AS bio_url"
        " FROM orgs o WHERE ((o.fit>=2 AND o.kind IN ('venue','promoter','collective','festival'))"
        "  OR (o.kind='venue' AND up>=?))"
        " AND o.province IS NOT NULL AND o.site_checked IS NULL"
        " AND NOT EXISTS (SELECT 1 FROM channels c WHERE c.org_id=o.id AND c.type='web')"
        " AND NOT EXISTS (SELECT 1 FROM venue_sites s WHERE s.org_id=o.id)"
        " ORDER BY up DESC, o.province IN ('Granada','Málaga','Madrid') DESC, n DESC LIMIT ?",
        (SITE_LOOKUP_UP, max_lookups)).fetchall()
    for o in rows:
        site, how, why = None, "", ""
        if o["bio_url"] and LINKPAGE.search(o["bio_url"]):
            for cand in _from_link_page(o["bio_url"])[:4]:
                site, why = _validate(cand, o["name"])
                if site:
                    how = "enlace de la bio"
                    break
        if not site:
            try:
                res = llm.ask(SITE_PROMPT.format(name=o["name"], kind=KIND_ES_EN.get(o["kind"], o["kind"]),
                                                 place=", ".join(x for x in (o["city"], o["province"]) if x),
                                                 note=o["note"] or ""), SITE_SCHEMA, web_search=True, timeout=300)
            except llm.budget.Exhausted:
                raise
            except Exception as e:
                log(f"  ✗ {o['name']}: {e}")
                continue
            if res["confident"] and res["url"] and site_of(res["url"]) and not DIRECTORIES.search(res["url"]):
                site, why = _validate(res["url"], o["name"])
                how = "búsqueda web"
                why = f"{res['url']}: {why}" if why else ""
        con.execute("UPDATE orgs SET site_checked=?, site_note=? WHERE id=?",
                    (time.time(), site or why or "sin web", o["id"]))
        if site:
            con.execute("INSERT OR IGNORE INTO channels VALUES ('web', ?, ?)", (site, o["id"]))
            added += _add_site(con, o, site)
            log(f"  ✓ {o['name']} ({o['province']}): {site} ({how})")
        else:
            log(f"  · {o['name']} ({o['province']}): {why or 'sin web propia'}")
        con.commit()
    return added


KIND_ES_EN = {"venue": "concert venue", "promoter": "concert promoter", "collective": "cultural collective",
              "festival": "music festival"}


def cc_coverage(con) -> tuple[int, int]:
    """Upcoming shown shows listed by conciertos.club, and how many of them also came from another
    source: the measure for dropping conciertos.club (owner, 2026-12-05: aim for ~85%)."""
    total = also = 0
    for r in con.execute("SELECT sources FROM events WHERE date>=date('now') AND COALESCE(fit,1)>=1"):
        types = {s["type"] for s in json.loads(r["sources"])}
        if "cc" in types:
            total += 1
            also += len(types) > 1
    return total, also


def _add_site(con, o, site: str) -> int:
    """Put an organisation's website on the list whose agenda is read (venues.crawl)."""
    if con.execute("SELECT 1 FROM venue_sites WHERE org_id=? OR site LIKE ?", (o["id"], site + "%")).fetchone():
        return 0
    ig = con.execute("SELECT value FROM channels WHERE org_id=? AND type='instagram'", (o["id"],)).fetchone()
    name = o["name"]
    if con.execute("SELECT 1 FROM venue_sites WHERE name=?", (name,)).fetchone():
        name = f"{name} ({o['province']})"
    con.execute("INSERT OR IGNORE INTO venue_sites(name, province, site, ig, kind, org_id, auto)"
                " VALUES (?,?,?,?,?,?,1)", (name, o["province"], site + "/", ig["value"] if ig else None,
                                            o["kind"], o["id"]))
    return 1


def monthly_stale(con, log=print) -> bool:
    """Sends stale_report to the owner's Telegram once every 30 days (daily run)."""
    from . import telegram
    con.execute("CREATE TABLE IF NOT EXISTS runs (name TEXT PRIMARY KEY, at REAL)")
    last = con.execute("SELECT at FROM runs WHERE name='stale_report'").fetchone()
    if last and time.time() - last[0] < STALE_DAYS * 86400:
        return False
    text = stale_report(con)
    if text and not telegram.notify(text):
        return False
    con.execute("INSERT OR REPLACE INTO runs VALUES ('stale_report', ?)", (time.time(),))
    con.commit()
    log("informe de organizaciones sin actividad enviado" if text else "ninguna organización sin actividad")
    return True
