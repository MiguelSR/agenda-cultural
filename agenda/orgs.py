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
import json
import re
import time
import unicodedata
import urllib.parse

from . import llm
from .cc import base_url, norm
from .classify import KINDS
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
CREATE TABLE IF NOT EXISTS org_events (
    org_id INTEGER NOT NULL, event_key TEXT NOT NULL,
    role TEXT NOT NULL,                      -- venue | organiser | announcer
    PRIMARY KEY (org_id, event_key, role)
);
"""

SOCIAL = re.compile(r"instagram|facebook|linktr\.ee|lnk\.bio|linkin\.bio|beacons|tiktok|twitter|x\.com|"
                    r"youtube|spotify|bandcamp|entradium|dice\.fm|wegow|amzn|amazon|whatsapp|t\.me|"
                    r"google\.|goo\.gl|bit\.ly|smartmenu|netlify|bio\.site|hoo\.be|campsite\.bio|solo\.to|carrd\.co|taplink|allmylinks|entrees\.es|tomaticket|ticketmaster|eventbrite", re.I)


def clean_name(s: str | None) -> str:
    """'𝐖𝐔𝐑𝐋𝐈𝐓𝐙𝐄𝐑 𝐁𝐀𝐋𝐋𝐑𝐎𝐎𝐌' → 'WURLITZER BALLROOM'; 'Sopa Jervía | CSA Las Vegas' → 'Sopa Jervía'."""
    s = unicodedata.normalize("NFKC", s or "")
    s = re.split(r"\s+[|·•/]\s+|\s+[-–—]\s+", s)[0]
    s = re.sub(r"[^\w\s&'.,()!+-]", " ", s)
    return re.sub(r"\s+", " ", s).strip(" .,-")


def site_of(url: str | None) -> str | None:
    """A website channel: scheme+host, unless it's a social network, link page or ticket shop."""
    if not url or SOCIAL.search(url):
        return None
    p = urllib.parse.urlsplit(url if "://" in url else "https://" + url)
    return f"https://{p.netloc.lower().removeprefix('www.')}" if p.netloc else None


# --- matching --------------------------------------------------------------------------------

def by_channel(con, type_: str, value: str | None) -> int | None:
    if not value:
        return None
    r = con.execute("SELECT org_id FROM channels WHERE type=? AND value=?", (type_, value)).fetchone()
    return r["org_id"] if r else None


def by_name(con, key: str, province: str | None) -> int | None:
    """Same normalised name (or one starting the other, in the same province), same province if both known.
    Also matches an Instagram handle that is the name ('slowlywepromote' ↔ 'Slowly We Promote')."""
    if not key:
        return None
    rows = con.execute("SELECT o.id, o.key, o.province, c.value AS handle FROM orgs o LEFT JOIN channels c"
                       " ON c.org_id=o.id AND c.type='instagram'").fetchall()
    for exact in (True, False):
        for r in rows:
            if province and r["province"] and province != r["province"]:
                continue
            cands = {r["key"], norm(r["handle"]) if r["handle"] else ""}
            if exact and key in cands:
                return r["id"]
            # 'Sala Nazca' ↔ 'Nazca Music Live', 'Garufa Club' ↔ 'Garufaclub': same province only
            if not exact and province and r["province"] and len(key) >= 4 and any(
                    c and len(c) >= 4 and (c.startswith(key) or key.startswith(c)) for c in cands):
                return r["id"]
    return None


def upsert(con, name: str, province: str | None, kind_hint: str | None = None,
           channels: list[tuple[str, str | None]] = ()) -> int:
    """The organisation for these channels/name, created if new; adds the missing channels."""
    name = clean_name(name) or name
    key = norm(name)
    oid = None
    for t, v in channels:
        oid = oid or by_channel(con, t, v)
    oid = oid or by_name(con, key, province)
    if oid is None:
        oid = con.execute("INSERT INTO orgs(name, key, kind, province, created) VALUES (?,?,?,?,?)",
                          (name, key, kind_hint, province, time.time())).lastrowid
    else:
        con.execute("UPDATE orgs SET province=COALESCE(province, ?), kind=COALESCE(kind, ?) WHERE id=?",
                    (province, kind_hint, oid))
    for t, v in channels:
        if v:
            con.execute("INSERT OR IGNORE INTO channels(type, value, org_id) VALUES (?,?,?)", (t, v, oid))
    return oid


# --- sync ------------------------------------------------------------------------------------

def sync(con, log=print) -> None:
    con.executescript(SCHEMA_SQL)
    from . import venues
    con.executescript(venues.SCHEMA_SQL)
    n0 = con.execute("SELECT COUNT(*) FROM orgs").fetchone()[0]

    # 1. Instagram accounts classified as organisations (their classification wins).
    for a in con.execute("SELECT * FROM accounts WHERE status='ok' AND kind IN (%s)" %
                         ",".join("?" * len(ORG_KINDS)), ORG_KINDS).fetchall():
        oid = upsert(con, a["full_name"] or a["username"], a["province"], a["kind"],
                     [("instagram", a["username"]), ("web", site_of(a["external_url"]))])
        con.execute("UPDATE orgs SET kind=?, province=COALESCE(?, province), city=COALESCE(?, city), country=?,"
                    " genres=?, fit=?, note=?, class_src='ig', classified_at=? WHERE id=?",
                    (a["kind"], a["province"], a["city"], a["country"], a["genres"], a["fit"], a["note"],
                     a["classified_at"], oid))
        con.execute("UPDATE accounts SET org_id=? WHERE username=?", (oid, a["username"]))

    # 2. Venues whose website agenda we read.
    for v in con.execute("SELECT * FROM venue_sites").fetchall():
        upsert(con, v["name"], v["province"], "venue",
               [("instagram", v["ig"]), ("web", site_of(v["site"])), ("agenda", v["agenda_url"])])

    # 3. Organisers named on venue event pages.
    for p in con.execute("SELECT * FROM promoters").fetchall():
        upsert(con, p["name"], p["province"], None, [("instagram", p["handle"])])

    # 4. conciertos.club venue directory.
    for v in con.execute("SELECT * FROM venues").fetchall():
        url = f"{base_url(v['province'])[1]}/sala/{v['cc_slug']}" if v["cc_slug"] else None
        upsert(con, v["name"], v["province"], "venue", [("cc", url)])
    con.commit()

    link_events(con)
    n1 = con.execute("SELECT COUNT(*) FROM orgs").fetchone()[0]
    log(f"  red: {n1} organizaciones ({n1 - n0} nuevas)")


def link_events(con) -> None:
    """Rebuild org_events: venue (event's venue name), organiser (named on the venue page the event
    came from), announcer (Instagram account that posted it)."""
    con.execute("DELETE FROM org_events")
    venue_orgs = {}
    for r in con.execute("SELECT id, key, province FROM orgs WHERE kind='venue' OR kind IS NULL"):
        venue_orgs.setdefault((r["key"], r["province"]), r["id"])
    ig_orgs = {r["value"]: r["org_id"] for r in con.execute("SELECT * FROM channels WHERE type='instagram'")}
    page_orgs: dict[str, list[int]] = {}
    for pg in con.execute("SELECT p.url, p.promoters, s.province FROM venue_pages p JOIN venue_sites s"
                          " ON s.name=p.venue"):
        for name in json.loads(pg["promoters"] or "[]"):
            oid = by_name(con, norm(clean_name(name)), pg["province"])
            if oid:
                page_orgs.setdefault(pg["url"], []).append(oid)
    rows = []
    for e in con.execute("SELECT key, venue, province, sources FROM events"):
        vid = venue_orgs.get((norm(e["venue"]), e["province"]))
        if vid:
            rows.append((vid, e["key"], "venue"))
        for s in json.loads(e["sources"]):
            if s["type"] == "ig" and s.get("account") in ig_orgs:
                rows.append((ig_orgs[s["account"]], e["key"], "announcer"))
            for oid in page_orgs.get(s.get("url"), []):
                rows.append((oid, e["key"], "organiser"))
    con.executemany("INSERT OR IGNORE INTO org_events VALUES (?,?,?)", rows)
    con.commit()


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
        },
        "required": ["id", "kind", "province", "city", "genres", "fit", "note"]}}},
    "required": ["items"],
}

PROMPT = """Classify these organisations for a personal agenda of UNDERGROUND cultural events in Spain.
They were found on venue websites and event listings, not on social media: judge them by the events
they organise or host (given below with style and a relevance score 0–3 computed per event).

The owner likes: metal, hardcore, punk, post-punk, noise, emo/post-hardcore, DIY and self-managed
spaces (CSA, ateneos), flamenco, and any niche or independent scene (jazz, experimental, folk, small
indie). The owner does NOT want big commercial pop, mainstream "música urbana" (reggaeton/trap),
tribute/cover bands or nightclub/party promoters.

For each organisation give:
- kind: promoter (organises concerts), venue (sala/bar/space with shows), collective (CSA, ateneo,
  asociación cultural), festival, media, label, band, artist, shop, other (sponsors, majors, ticket
  sellers, institutions)
- province, city (Spain)
- genres: styles of what it programmes
- fit: 3 core underground scene the owner likes; 2 relevant (independent, niche, alternative);
  1 borderline (generalist, mixed); 0 irrelevant (mainstream, majors, party/perreo, tributes, not culture)
- note: very short description in Spanish

Organisations (JSON):
{data}
"""


def _evidence(con, oid: int) -> list[dict]:
    return [{"date": r["date"], "title": r["title"], "venue": r["venue"], "role": r["role"],
             "styles": json.loads(r["genres"] or "[]"), "fit": r["fit"]}
            for r in con.execute("SELECT e.date, e.title, e.venue, e.genres, e.fit, oe.role FROM org_events oe"
                                 " JOIN events e ON e.key=oe.event_key WHERE oe.org_id=?"
                                 " ORDER BY e.date DESC LIMIT 10", (oid,))]


def classify(con, batch: int = 15, limit: int = 120, log=print) -> int:
    """Organisations not classified from Instagram, with events as evidence. Venues from
    conciertos.club are only classified when at least one of their events is relevant (fit ≥ 2):
    hundreds of auditoriums, churches and bars would otherwise eat the quota."""
    rows = con.execute(
        "SELECT o.* FROM orgs o WHERE o.class_src IS NULL AND o.classified_at IS NULL AND EXISTS ("
        " SELECT 1 FROM org_events oe JOIN events e ON e.key=oe.event_key WHERE oe.org_id=o.id"
        " AND (oe.role<>'venue' OR e.fit>=2)) ORDER BY o.id LIMIT ?", (limit,)).fetchall()
    done = 0
    for i in range(0, len(rows), batch):
        part = rows[i:i + batch]
        data = []
        for o in part:
            chans = {c["type"]: c["value"] for c in con.execute("SELECT * FROM channels WHERE org_id=?", (o["id"],))}
            data.append({"id": o["id"], "name": o["name"], "seen_as": o["kind"] or "organiser",
                         "province": o["province"], "website": chans.get("web"),
                         "instagram": chans.get("instagram"), "events": _evidence(con, o["id"])})
        res = llm.ask(PROMPT.format(data=json.dumps(data, ensure_ascii=False, indent=1)), SCHEMA)
        got = {it["id"]: it for it in res["items"]}
        now = time.time()
        for o in part:
            it = got.get(o["id"])
            if it is None:
                con.execute("UPDATE orgs SET classified_at=? WHERE id=?", (now, o["id"]))
                continue
            con.execute("UPDATE orgs SET kind=?, province=COALESCE(?, province), city=?, country='ES', genres=?,"
                        " fit=?, note=?, class_src='events', classified_at=? WHERE id=?",
                        (it["kind"], it["province"] or None, it["city"] or None, json.dumps(it["genres"]),
                         it["fit"], it["note"], now, o["id"]))
        con.commit()
        done += len(part)
    if done:
        log(f"  {done} organizaciones clasificadas por sus eventos")
    return done


# --- directory for the site ------------------------------------------------------------------

def directory(con, since: str) -> list[dict]:
    out = []
    con.executescript(SCHEMA_SQL)
    for o in con.execute("SELECT * FROM orgs WHERE fit>=2 AND COALESCE(country,'ES')='ES' AND kind IN (%s)"
                         " ORDER BY province, kind, name" % ",".join("?" * len(ORG_KINDS)), ORG_KINDS):
        ch = {c["type"]: c["value"] for c in con.execute("SELECT * FROM channels WHERE org_id=?", (o["id"],))}
        acc = ch.get("instagram") and con.execute("SELECT followers FROM accounts WHERE username=?",
                                                  (ch["instagram"],)).fetchone()
        seen: dict[str, int] = {}
        n = 0
        for r in con.execute("SELECT DISTINCT e.key, e.venue, oe.role FROM org_events oe JOIN events e"
                             " ON e.key=oe.event_key WHERE oe.org_id=? AND e.date>=?", (o["id"], since)):
            n += 1
            if r["role"] == "organiser" and r["venue"]:
                seen[r["venue"]] = seen.get(r["venue"], 0) + 1
        out.append({"n": o["name"], "k": o["kind"], "p": o["province"], "c": o["city"],
                    "g": json.loads(o["genres"] or "[]"), "f": o["fit"], "no": o["note"],
                    "ig": ch.get("instagram"), "w": ch.get("web"), "fo": acc["followers"] if acc else None,
                    "e": n, "sv": sorted(seen.items(), key=lambda x: -x[1])[:4]})
    return out


def status(con) -> None:
    con.executescript(SCHEMA_SQL)
    q = lambda s: con.execute(s).fetchall()
    print("organizaciones:", q("SELECT COUNT(*) FROM orgs")[0][0],
          "· en el directorio (fit≥2):", q("SELECT COUNT(*) FROM orgs WHERE fit>=2 AND kind IN"
                                           " ('promoter','venue','collective','festival','media')")[0][0])
    print("  con Instagram:", q("SELECT COUNT(DISTINCT org_id) FROM channels WHERE type='instagram'")[0][0],
          "· con web:", q("SELECT COUNT(DISTINCT org_id) FROM channels WHERE type='web'")[0][0],
          "· sin Instagram y fit≥2:", q("SELECT COUNT(*) FROM orgs o WHERE fit>=2 AND NOT EXISTS (SELECT 1 FROM"
                                        " channels c WHERE c.org_id=o.id AND c.type='instagram')")[0][0])
