"""Promoter discovery from venue websites (owner's idea, 2026-11-30).

The main venues of each city (venues.txt) publish their agenda on their own website, and event pages
often name who organises the show ("SERPIENTE NEGRA PRESENTA: …", "con @undergroundboxingranada").
For each venue: find its agenda page and the links to single events (Claude picks them from the link
list), read the event pages not seen before, and let Claude extract the events and the promoters.
Promoters with an Instagram handle on the page go straight to the pending accounts; the rest are
looked up by name with Claude's WebSearch (only accepted when a result shows the handle).

No Instagram requests here. robots.txt is respected, both for our user agent and for Anthropic's
crawlers (the page text goes to Claude), and each host gets one request every HOST_DELAY seconds.
"""
from __future__ import annotations

import datetime as dt
import html
import json
import re
import sqlite3
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser

from . import budget, llm, metrics
from .cc import norm
from .config import PROVINCES, ROOT, USER_AGENT_CC
from .db import add_account, save_text, upsert_event
from .events import EVENT, RULES, _clean

HOST_DELAY = 5.0
IMAGE_RETRY = 14  # days
RECRAWL_DAYS = 3          # agenda pages are re-read at most this often
EMPTY_DAYS = 30           # a site where no event links were found twice is retried after this
# first-time sites per day: budget.LIMITS["new_sites"]
WORKERS = int(__import__("os").environ.get("AGENDA_WEB_WORKERS", 4))  # sites read at once
MAX_PAGES = 30            # new event pages per venue and run
BATCH = 5                 # event pages per Claude call
TICKETING = re.compile(r"entradium|dice\.fm|wegow|ticketmaster|eventbrite|enterticket|giglon|"
                       r"tickentradas|taquilla|seetickets|fever|elcorteingles|ticketea|universe\.com", re.I)
HANDLE = re.compile(r"^[a-z0-9._]{2,30}$")

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS venue_sites (
    name TEXT PRIMARY KEY, province TEXT NOT NULL, site TEXT NOT NULL, ig TEXT,
    agenda_url TEXT, last_crawled REAL, note TEXT
);
CREATE TABLE IF NOT EXISTS venue_pages (
    url TEXT PRIMARY KEY, venue TEXT NOT NULL, fetched REAL, events INTEGER, promoters TEXT
);
CREATE TABLE IF NOT EXISTS promoters (
    key TEXT PRIMARY KEY,          -- normalised name
    name TEXT NOT NULL, handle TEXT, province TEXT,
    venues TEXT, urls TEXT,        -- JSON lists (where it was seen)
    n INTEGER NOT NULL DEFAULT 0,  -- event pages naming it
    first_seen REAL,
    lookup TEXT                    -- NULL | found | notfound (WebSearch by name)
);
"""

LINKS_PROMPT = """You are mapping the website of the {kind} "{venue}" ({province}, Spain).
Below are the links found on the page {url} (link text → URL). Today is {today}.

Return:
- event_urls: links to pages of single upcoming events/concerts (one show per page).
  Not categories, archives, past events, news, shop/merch, legal pages or ticket platforms.
- agenda_url: if this page is not itself the agenda/calendar of shows but one of the links is
  ("agenda", "conciertos", "programación", "próximos eventos", "calendar"…), that link; else "".
- events_on_page: true if this page itself lists upcoming dated events without separate event
  pages (small sites, festival line-ups). Page text: {text}

Links (JSON):
{links}
"""

PAGES_PROMPT = """These are event pages from the website of {what}.
Today is {today}. For each page (identified by url) extract:

1. events — the show(s) the page announces. Use the page url as "post". {venue_rule}
   "listing", when present, is how the agenda page lists that event: often the only place with
   its date (many event pages leave it out).
   A venue's own event page is a show there on the date its listing or structured data gives, even
   when its text is the band's tour announcement naming other cities (El Tren's Non Servium page).
   A night that starts after midnight has the date it is announced for: "5 de enero, 00:00 (madrugada
   del miércoles 6)" is date 5 January, time 00:00.
   On a page that lists several shows, see first in which order it gives name, support acts and date: when the
   date comes after each name ("Kop + Rat-zinger Viernes 8 Enero EZEZEZ + Sal Del Coche Sábado 9 Enero"), Kop is on
   the 8th and EZEZEZ on the 9th; never give a show the date of the one before it.
   Only the show(s) the page itself is about: not the lists of other events many pages show around
   it ("productos relacionados", "próximos eventos", the other dates of a cycle).
""" + RULES + """
2. promoters — who organises or presents the show, other than "{venue}" itself: promoters, booking
   agencies, collectives, labels, associations, festivals, cycles ("Serpiente Negra presenta…",
   "organiza: …", "una producción de …", "en colaboración con …", logos named as organisers).
   Not the performers, not ticket platforms, not sponsors (beer brands, councils, EU funds).
   instagram: the handle only if the page shows it (an @mention or instagram.com link that belongs
   to that promoter); otherwise "". Never guess a handle. evidence: the few words that show it.
   Most pages have no promoter: return an empty list then.

Pages (JSON):
{data}
"""

PAGES_SCHEMA = {
    "type": "object",
    "properties": {"pages": {"type": "array", "items": {
        "type": "object",
        "properties": {
            "url": {"type": "string"},
            "events": {"type": "array", "items": EVENT},
            "promoters": {"type": "array", "items": {
                "type": "object",
                "properties": {"name": {"type": "string"}, "instagram": {"type": "string"},
                               "evidence": {"type": "string"}},
                "required": ["name", "instagram", "evidence"]}},
        },
        "required": ["url", "events", "promoters"]}}},
    "required": ["pages"],
}
LINKS_SCHEMA = {
    "type": "object",
    "properties": {"event_urls": {"type": "array", "items": {"type": "string"}},
                   "agenda_url": {"type": "string"}, "events_on_page": {"type": "boolean"}},
    "required": ["event_urls", "agenda_url", "events_on_page"],
}

LOOKUP_PROMPT = """Find the official Instagram account of "{name}", a concert promoter / collective /
organiser seen at these venues in {province}, Spain: {venues}. Example evidence: {evidence}

Search the web. Answer with the handle only if a search result clearly shows instagram.com/<handle>
(or the organiser's own site linking to it) and it is this organiser, not a band or venue with a
similar name. Otherwise handle "" and confident false.
"""
LOOKUP_SCHEMA = {
    "type": "object",
    "properties": {"handle": {"type": "string"}, "evidence_url": {"type": "string"},
                   "confident": {"type": "boolean"}},
    "required": ["handle", "evidence_url", "confident"],
}


# --- polite fetching -------------------------------------------------------------------------

_robots: dict[str, urllib.robotparser.RobotFileParser | None] = {}
_last_hit: dict[str, float] = {}


_host_locks: dict[str, threading.Lock] = {}
_locks_lock = threading.Lock()


def _wait(host: str) -> None:
    """HOST_DELAY between two requests to one host, whichever thread asks (crawl reads several sites at once)."""
    with _locks_lock:
        lock = _host_locks.setdefault(host, threading.Lock())
    with lock:
        gap = time.time() - _last_hit.get(host, 0)
        if gap < HOST_DELAY:
            time.sleep(HOST_DELAY - gap)
        _last_hit[host] = time.time()


def allowed(url: str) -> bool:
    """robots.txt must allow our agent and Anthropic's (the text is sent to Claude)."""
    parts = urllib.parse.urlsplit(url)
    host = f"{parts.scheme}://{parts.netloc}"
    if host not in _robots:
        rp = urllib.robotparser.RobotFileParser()
        try:
            _wait(parts.netloc)
            req = urllib.request.Request(host + "/robots.txt", headers={"User-Agent": USER_AGENT_CC})
            with urllib.request.urlopen(req, timeout=30) as r:
                rp.parse(r.read().decode("utf-8", "replace").splitlines())
        except Exception:
            rp.parse([])  # no robots.txt: everything allowed
        _robots[host] = rp
    rp = _robots[host]
    return all(rp.can_fetch(ua, url) for ua in ("AgendaCultural", "ClaudeBot", "anthropic-ai"))


def ascii_url(url: str) -> str:
    """urllib only sends ASCII: 'españa-2027' → 'espa%C3%B1a-2027', 'ñandú.es' → punycode.
    Existing %XX escapes are kept, so an already-encoded URL comes back unchanged."""
    p = urllib.parse.urlsplit(url)
    host = p.netloc.encode("idna").decode() if not p.netloc.isascii() else p.netloc
    q = lambda s, safe: urllib.parse.quote(s, safe=safe + "%")
    return urllib.parse.urlunsplit((p.scheme, host, q(p.path, "/:@!$&'()*+,;="),
                                    q(p.query, "/?:@!$&'()*+,;="), q(p.fragment, "/?:@")))


def share_image(page: str, url: str) -> str | None:
    """The image an event page publishes for link previews (og:image): the venue's or promoter's own
    picture of the show (owner, 2026-12-06: instead of conciertos.club's). Logos are left out."""
    m = (re.search(r'<meta[^>]+property=["\']og:image(?::secure_url)?["\'][^>]+content=["\']([^"\']+)', page, re.I)
         or re.search(r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image["\']', page, re.I))
    if not m:
        return None
    img = urllib.parse.urljoin(url, html.unescape(m[1]).strip())
    # logos and placeholders, by file name: not 'thumb_11761_default_card.jpeg' (Apolo's poster; owner,
    # 2026-12-07, asked why so many shows had no image: 'default' anywhere in the URL dropped them all)
    name = urllib.parse.urlsplit(img).path.rsplit("/", 1)[-1]
    bad = re.search(r"logo|favicon|placeholder|^default[._-]|^no[-_]?image", name, re.I)
    return img if img.startswith("https://") and not bad else None


def page_images(con, limit: int = 200, log=print) -> int:
    """Upcoming shows without an image whose source page was a page per show (one event): the page's
    og:image, read again with code (no Claude). For pages read before images were taken or while a
    filter dropped them (Apolo). Never Venta Oficial's pictures (its legal notice; 51 had come in this way until
    2026-12-22). A page without one is looked at again after IMAGE_RETRY days, and a site that doesn't answer twice is
    left for another day: on 2026-12-22 its 64 pages, a minute each until they timed out, made this step last 101 min."""
    con.execute("CREATE TABLE IF NOT EXISTS image_tries (url TEXT PRIMARY KEY, at REAL)")
    rows = con.execute(
        "SELECT DISTINCT e.key, p.url FROM events e, json_each(e.sources) j JOIN venue_pages p"
        " ON p.url=json_extract(j.value, '$.url') WHERE e.date>=date('now') AND COALESCE(e.fit, 1)>=1"
        " AND e.image_url IS NULL AND p.events=1 AND p.url NOT LIKE '%ventaoficial.es/%'"
        " AND p.url NOT IN (SELECT url FROM image_tries WHERE at>?) ORDER BY e.date LIMIT ?",
        (time.time() - IMAGE_RETRY * 86400, limit)).fetchall()
    found, silent = [], {}
    for r in rows:
        host = urllib.parse.urlsplit(r["url"]).netloc
        if silent.get(host, 0) >= 2:
            continue
        try:
            got = fetch(r["url"])
        except Exception as e:
            log(f"    ✗ {r['url']}: {e}")
            if not isinstance(e, urllib.error.HTTPError):  # no answer at all, not "this page is gone"
                silent[host] = silent.get(host, 0) + 1
                continue
            got = None
        con.execute("INSERT OR REPLACE INTO image_tries VALUES (?,?)", (r["url"], time.time()))
        con.commit()
        img = got and share_image(got[0], r["url"])
        if img:
            found.append((r["key"], img))
    # the same picture on 3+ shows is the site's own, not a poster
    from collections import Counter
    seen = Counter(img for _, img in found)
    n = 0
    for key, img in found:
        if seen[img] < 3:
            con.execute("UPDATE events SET image_url=? WHERE key=? AND image_url IS NULL", (img, key))
            n += 1
    con.commit()
    log(f"  imágenes de páginas de concierto: {n} de {len(rows)}")
    return n


def fetch(url: str) -> tuple[str, str] | None:
    """(html, final url), or None if robots.txt forbids it."""
    if not allowed(url):
        return None
    _wait(urllib.parse.urlsplit(url).netloc)
    req = urllib.request.Request(ascii_url(url), headers={"User-Agent": USER_AGENT_CC})
    with urllib.request.urlopen(req, timeout=60) as r:
        raw, final = r.read(), r.geturl()
        charset = r.headers.get_content_charset() or "utf-8"
    return raw.decode(charset, "replace"), final


def links(page: str, base: str) -> list[dict]:
    """Same-site links with their text, deduplicated, without fragments, files and obvious junk."""
    host = urllib.parse.urlsplit(base).netloc.removeprefix("www.")
    out, seen = [], set()
    for href, inner in re.findall(r'<a\s[^>]*?href=["\']([^"\'#]+)[^>]*>(.*?)</a>', page, re.S | re.I):
        u = urllib.parse.urljoin(base, html.unescape(href.strip()))
        p = urllib.parse.urlsplit(u)
        if p.scheme not in ("http", "https") or p.netloc.removeprefix("www.") != host:
            continue
        if re.search(r"\.(jpe?g|png|gif|webp|pdf|zip|mp3|css|js)$|/wp-(admin|login|json)|/feed/?$|"
                     r"add-to-cart|/cart|/carrito|/checkout|/my-account|/mi-cuenta|cookie|privacidad|"
                     r"legal|/tag/|/author/|replytocom|/page/\d", u, re.I):
            continue
        u = u.split("#")[0]
        if u in seen:
            continue
        seen.add(u)
        text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", inner))).strip()
        out.append({"text": text[:90], "url": u})
    return out[:300]


def page_text(page: str, limit: int = 3500) -> str:
    """Visible text of an event page plus the Instagram handles it links or mentions."""
    igs = sorted({h.lower() for h in re.findall(r'instagram\.com/([A-Za-z0-9_.]{2,30})', page)}
                 - {"p", "reel", "explore", "stories", "accounts"})
    t = re.sub(r"(?is)<(script|style|noscript|svg|nav|header|footer|form)\b.*?</\1>", " ", page)
    t = re.sub(r"(?is)<!--.*?-->", " ", t)
    title = re.search(r"(?is)<title>(.*?)</title>", page)
    t = html.unescape(re.sub(r"<[^>]+>", " ", t))
    t = re.sub(r"\s+", " ", t).strip()
    head = html.unescape(title.group(1)).strip() if title else ""
    # the site's own labels, wherever they are (owner, 2026-12-24: Taberna JJ's 'Categorías: Canción de autor')
    tags = [html.unescape(re.sub(r"<[^>]+>", "", x)).strip() for x in re.findall(r'(?is)<a\b[^>]*\brel="[^"]*\btag\b[^"]*"[^>]*>(.*?)</a>', page)]
    cats = f"[categories] {', '.join(list(dict.fromkeys(x for x in tags if x))[:8])}\n" if any(tags) else ""
    return (f"[title] {head}\n" + cats + t[:limit] + (f"\n[instagram links] {', '.join(igs)}" if igs else ""))


# --- venues ----------------------------------------------------------------------------------

KIND_EN = {"venue": "music venue", "promoter": "concert promoter", "collective": "cultural collective",
           "festival": "festival", "media": "music media/agenda"}


def ensure_schema(con) -> None:
    con.executescript(SCHEMA_SQL)
    cols = {r[1] for r in con.execute("PRAGMA table_info(venue_sites)")}
    for col, typ in (("kind", "TEXT"), ("org_id", "INTEGER"), ("auto", "INTEGER DEFAULT 0"),
                     ("empty_runs", "INTEGER DEFAULT 0")):  # sites added by orgs.find_sites (phase 2)
        if col not in cols:
            con.execute(f"ALTER TABLE venue_sites ADD COLUMN {col} {typ}")


def load(con) -> None:
    """venues.txt → venue_sites (keeps the agenda_url learnt for each venue)."""
    ensure_schema(con)
    names = []
    for line in (ROOT / "venues.txt").read_text().splitlines():
        line = line.split("#")[0].strip()
        if not line:
            continue
        prov, name, site, ig = ([x.strip() for x in line.split("|")] + [""])[:4]
        if prov not in PROVINCES:
            raise ValueError(f"venues.txt: unknown province {prov!r}")
        con.execute("INSERT INTO venue_sites(name, province, site, ig, kind) VALUES (?,?,?,?,'venue')"
                    " ON CONFLICT(name) DO UPDATE SET province=excluded.province, ig=excluded.ig, auto=0,"
                    " kind='venue', agenda_url=CASE WHEN"
                    " venue_sites.site=excluded.site THEN agenda_url END, site=excluded.site",
                    (name, prov, site, ig.lstrip("@").lower() or None))
        names.append(name)
    con.execute("DELETE FROM venue_sites WHERE COALESCE(auto, 0)=0 AND name NOT IN (%s)" % ",".join("?" * len(names)),
                names)  # removed from venues.txt
    con.commit()


# A site's front page, in any of its languages, is never the page of one show (2027-01-02: Jimmy Jazz Gasteiz's '/' and '/eu/')
HOME = re.compile(r"^https?://[^/]+/?(?:(?:es|eu|ca|gl|en|va|fr|pt)/?)?(?:#.*)?$", re.I)


def _event_links(v, today: str, log) -> list[str]:
    """Event page URLs from the venue's agenda page; learns the agenda URL from the home page once.
    A home page that shows a few featured shows still leads to the agenda (owner, 2026-12-06:
    Baluarte, Berlín, JJ Taberna were read from their home page only). Sites that list their events
    on the agenda page itself get that page in v["inline_page"]."""
    url = v["agenda_url"] or v["site"]
    found: list[str] = []
    for _ in range(2):  # home page → agenda page at most once
        got = fetch(url)
        if got is None:
            log(f"  · {v['name']}: robots.txt no permite {url}")
            return found
        page, final = got
        ls = links(page, final)
        res = llm.ask(LINKS_PROMPT.format(kind=KIND_EN.get(v["kind"] or "venue", "music organisation"),
                                          venue=v["name"], province=v["province"], url=final, today=today,
                                          text=json.dumps(page_text(page, 2500), ensure_ascii=False),
                                          links=json.dumps(ls, ensure_ascii=False)), LINKS_SCHEMA)
        known = {x["url"] for x in ls}
        v.setdefault("listing", {}).update({x["url"]: x["text"] for x in ls})
        evs = [u for u in res["event_urls"] if u in known and u not in found and not HOME.search(u)]
        found += evs
        nxt = res["agenda_url"] if res["agenda_url"] in known and res["agenda_url"] != final else ""
        if not nxt or v["agenda_url"]:
            if not found and res.get("events_on_page"):
                v["inline_page"] = {"url": final, "text": page_text(page, 6000)}
            return found + (_more_pages(v, page, final, found) if evs else [])
        url = nxt
        v["agenda_url"] = nxt
    return found


YEAR = re.compile(r"(?<!\d)(20\d\d)(?!\d)")


def next_year_agenda(agenda: str, pages: list[tuple[str, str]]) -> str | None:
    """An agenda named after a year ('calendario-2026', 'programacion-2026/') gives way to the same address
    with a later year once the site links it (owner, 2026-12-14: Quintessence Metal Club, In-Edit).
    `pages`: (html, url) of the agenda page and the home page."""
    path = urllib.parse.urlsplit(agenda).path
    years = YEAR.findall(path)
    if len(years) != 1:
        return None
    y = int(years[0])
    norm = lambda u: urllib.parse.urlsplit(u)._replace(netloc=urllib.parse.urlsplit(u).netloc.removeprefix("www."),
                                                       query="", fragment="").geturl().rstrip("/")
    want = {y2: norm(agenda.replace(str(y), str(y2))) for y2 in range(y + 1, y + 3)}
    best = None
    for page, base in pages:
        for x in links(page, base):
            for y2, u in want.items():
                if norm(x["url"]) == u and (best is None or y2 > best[0]):
                    best = (y2, x["url"])
    return best[1] if best else None


def _follow_year(con, v, log) -> None:
    """Moves v's agenda to next year's page when the site links it."""
    a = v["agenda_url"]
    if not a or not YEAR.search(urllib.parse.urlsplit(a).path):
        return
    pages = [g for g in (fetch(a), fetch(v["site"]) if v["site"].rstrip("/") != a.rstrip("/") else None) if g]
    nxt = next_year_agenda(a, [(g[0], g[1]) for g in pages])
    if nxt:
        log(f"  · {v['name']}: agenda de otro año, {a} → {nxt}")
        v["agenda_url"] = nxt
        con.execute("UPDATE venue_sites SET agenda_url=? WHERE name=?", (nxt, v["name"]))
        con.commit()


# '?page=2', '?7638fa97_page=2' (Webflow), '?pno=2' (Kafe Antzokia), '?pg=2', '?paged=2', '/page/2/', '/pagina/2'
PAGED = re.compile(r"(?:[?&](?:[\w-]*page(?:-[a-z0-9]+)?|paged|pno|pg|pag|pagina|p)=|/(?:page|pagina|p%C3%A1gina|página)/)(\d+)/?(?:&|$)", re.I)
FEW_SHOWS = 3             # a page with up to 3 shows (one night's rooms) shares its ticket link
MORE_PAGES = 4            # further pages of a paginated agenda


def _more_pages(v, page: str, url: str, evs: list[str]) -> list[str]:
    """Event links on the agenda's next pages (owner, 2026-12-06: Clamores' /livemusic shows 20 shows
    and '?7638fa97_page=2'): links in the same folder as the event links Claude picked on the first."""
    folders = {_parent(u) for u in evs}
    host = urllib.parse.urlsplit(url).netloc.removeprefix("www.")
    out, seen, todo = [], {url}, [page]
    while todo and len(seen) <= MORE_PAGES:
        cur = todo.pop(0)
        for href in re.findall(r'<a\s[^>]*?href=["\']([^"\'#]+)', cur, re.I):
            u = urllib.parse.urljoin(url, html.unescape(href.strip()))
            m = PAGED.search(u)
            if m and int(m[1]) >= 2 and u not in seen and len(seen) <= MORE_PAGES \
                    and urllib.parse.urlsplit(u).netloc.removeprefix("www.") == host:
                seen.add(u)
                try:
                    got = fetch(u)
                except Exception:
                    continue
                if not got:
                    continue
                todo.append(got[0])
                for x in links(got[0], got[1]):
                    if _parent(x["url"]) in folders and x["url"] not in evs and x["url"] not in out:
                        out.append(x["url"])
                        v.setdefault("listing", {})[x["url"]] = x["text"]
    return out


SITEMAP_HINT = re.compile(r"event|evento|tribe|concert|agenda|show|espectacul|actividad|programa", re.I)
DATE_IN_URL = re.compile(r"(?<!\d)(20\d\d)[-/_]?(0[1-9]|1[0-2])[-/_]?(0[1-9]|[12]\d|3[01])(?!\d)")
SOON_DAYS = 45           # sitemap pages dated in these days come before the undated
UNDATED_DAYS = 180        # sitemap pages without a date in the URL: only if changed this recently


def sitemap_urls(site: str) -> list[tuple[str, str]]:
    """(url, lastmod) from the site's sitemaps: robots.txt's 'Sitemap:' lines, else /sitemap.xml.
    An index is followed one level, only into sitemaps named like events ('tribe_events-sitemap1.xml',
    not posts, pages or products)."""
    allowed(site)  # loads robots.txt
    p = urllib.parse.urlsplit(site)
    rp = _robots.get(f"{p.scheme}://{p.netloc}")
    todo = list((rp and rp.site_maps()) or [f"{p.scheme}://{p.netloc}/sitemap.xml"])[:3]
    out, seen = [], set()
    while todo and len(seen) < 8:
        sm = todo.pop(0)
        if sm in seen:
            continue
        seen.add(sm)
        try:
            got = fetch(sm)
        except Exception:
            continue
        if not got:
            continue
        xml = got[0]
        if "<sitemapindex" in xml:
            todo += [html.unescape(u) for u in re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", xml)
                     if SITEMAP_HINT.search(u.rsplit("/", 1)[-1])]
            continue
        for block in re.findall(r"<url>(.*?)</url>", xml, re.S):
            loc = re.search(r"<loc>\s*([^<\s]+)\s*</loc>", block)
            mod = re.search(r"<lastmod>\s*([^<\s]+)", block)
            if loc:
                out.append((html.unescape(loc[1]), mod[1][:10] if mod else ""))
    return out


def _parent(url: str) -> str:
    """'…/es/evento/brighton-64-20261212-7248' → '…/es/evento/'; '…/evento/jam-4/2026-12-09/' → '…/evento/'."""
    p = urllib.parse.urlsplit(url)
    segs = [s for s in p.path.split("/") if s]
    if segs and DATE_IN_URL.fullmatch(segs[-1]):
        segs = segs[:-1]
    return p.netloc.removeprefix("www.") + "/" + "/".join(segs[:-1]) + ("/" if segs[:-1] else "")


def sitemap_events(site: str, found: list[str], today: str) -> list[str]:
    """More event pages like those the agenda links to, from the sitemap (owner, 2026-12-06): agendas
    with infinite scroll or "load more" show only the next few shows, and the endpoint behind the
    scroll may be off limits (Apolo's robots.txt disallows /load-events; its sitemap lists all 142).
    Same folder as the agenda's event links ('/es/evento/'); a date in the URL keeps upcoming ones,
    soonest first; undated ones only if changed in the last UNDATED_DAYS, newest first, after the next
    SOON_DAYS."""
    folders = {_parent(u) for u in found}
    if not folders:
        return []
    since = (dt.date.fromisoformat(today) - dt.timedelta(days=UNDATED_DAYS)).isoformat()
    dated, undated, known = [], [], set(found)
    for u, mod in sitemap_urls(site):
        if u in known or _parent(u) not in folders:
            continue
        known.add(u)
        m = DATE_IN_URL.search(urllib.parse.urlsplit(u).path)
        if m:
            d = "-".join(m.groups())
            if d >= today:
                dated.append((d, u))
        elif mod >= since:
            undated.append((mod, u))
    soon = (dt.date.fromisoformat(today) + dt.timedelta(days=SOON_DAYS)).isoformat()
    dated.sort()
    # one-off shows often have undated URLs while a weekly jam has a page per date (Clasijazz: 170
    # dated pages, mostly series): the next weeks first, then the undated, then the rest
    return ([u for d, u in dated if d <= soon] + [u for _, u in sorted(undated, reverse=True)]
            + [u for d, u in dated if d > soon])


def crawl(con, log=print, force: bool = False, only: str | None = None) -> dict:
    """Read venue agendas that are due (all with force; one venue by name with only)."""
    load(con)
    today = dt.date.today().isoformat()
    stats = {"venues": 0, "pages": 0, "events": 0, "promoters": 0, "new_accounts": 0}
    due = []
    # never read yet: the scene's first, then those waiting longest (2026-12-22: the order was the province's name, so
    # with 25 a day the 117 in the queue were Sevilla's, Valencia's, Zaragoza's: 'Sala Palo Palo', Fun Club, Sala Even)
    for row in con.execute("SELECT v.* FROM venue_sites v LEFT JOIN orgs o ON o.id=v.org_id ORDER BY v.auto,"
                           " COALESCE(o.fit, 0) DESC, v.rowid").fetchall():
        v = dict(row)
        if only and v["name"].lower() != only.lower():
            continue
        age = time.time() - (v["last_crawled"] or 0)
        if not force and (age < RECRAWL_DAYS * 86400 or (v["empty_runs"] >= 2 and age < EMPTY_DAYS * 86400)):
            continue
        due.append(v)
    news = sum(v["last_crawled"] is None for v in due)  # only as many as today's budget allows are read
    total = len(due) - news + min(news, budget.usage()["new_sites"][1] - budget.usage()["new_sites"][0])
    todo = [v for v in due if v["last_crawled"] is not None or only or budget.try_take("new_sites")]  # a venue named by hand isn't growth
    # Several sites at once (owner, 2026-12-20: "paralelizar entre ellas"): the sites of one host in one thread, one
    # after another, so a host still gets one request every HOST_DELAY; each thread its own SQLite connection.
    groups: dict[str, list[dict]] = {}
    for v in todo:
        groups.setdefault(urllib.parse.urlsplit(v["agenda_url"] or v["site"]).hostname or v["name"], []).append(v)
    con.commit()
    path = con.execute("PRAGMA database_list").fetchone()[2]
    done = [0]
    lock = threading.Lock()
    stop = threading.Event()

    def run(group: list[dict]) -> None:
        c = con
        if path and WORKERS > 1:
            c = sqlite3.connect(path, timeout=300)
            c.row_factory = sqlite3.Row
        try:
            for v in group:
                if stop.is_set():
                    return
                got = _crawl_one(c, v, today, log)
                with lock:
                    for k, n in got.items():
                        stats[k] += n
                    done[0] += 1
                    metrics.progress(done[0], total)
        except budget.Exhausted:
            stop.set()
            raise
        finally:
            if c is not con:
                c.close()

    if not path or WORKERS == 1 or len(groups) == 1:
        for g in groups.values():
            run(g)
        return stats
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(WORKERS) as pool:
        futures = [pool.submit(run, g) for g in groups.values()]
        errors = [f.exception() for f in futures]
    if exhausted := next((e for e in errors if isinstance(e, budget.Exhausted)), None):
        raise exhausted
    for e in errors:
        if e:
            log(f"  ✗ {type(e).__name__}: {e}")
    return stats


def _crawl_one(con, v: dict, today: str, log) -> dict:
    """One site: its agenda, its new event pages, what they say. Its own counts."""
    stats = {"venues": 0, "pages": 0, "events": 0, "promoters": 0, "new_accounts": 0}
    # Structured data (JSON-LD events, iCal feed) is read with code; Claude only judges (structured.py)
    try:
        _follow_year(con, v, log)
    except Exception as e:
        log(f"  · {v['name']}: agenda del año siguiente: {type(e).__name__}: {e}")
    try:
        from . import structured
        first = fetch(v["agenda_url"] or v["site"])
        st = first and structured.read(con, v, first[0], v["agenda_url"] or v["site"], today, fetch, log)
    except budget.Exhausted:
        raise
    except Exception as e:
        log(f"  · {v['name']}: datos estructurados: {type(e).__name__}: {e}")
        st = None
    if st is not None:
        con.execute("UPDATE venue_sites SET last_crawled=?, empty_runs=0 WHERE name=?", (time.time(), v["name"]))
        con.commit()
        stats["venues"] += 1; stats["events"] += st[0]; stats["promoters"] += st[1]
        # structured data often covers only the next few shows (Clasijazz: 5 of 251 in its sitemap)
        try:
            urls = sitemap_events(v["agenda_url"] or v["site"], v.get("structured_urls") or [], today)
        except Exception:
            urls = []
        if not urls:
            return stats
    try:
        if st is None:
            urls = _event_links(v, today, log)
            urls += sitemap_events(v["agenda_url"] or v["site"], urls, today)
    except budget.Exhausted:
        raise
    except Exception as e:
        log(f"  ✗ {v['name']}: {type(e).__name__}: {e}")
        return stats
    # a series with a page per date (Clasijazz's weekly "intercambio de idiomas") that gave no
    # show once isn't read again for its other dates
    dull = {DATE_IN_URL.sub("", r["url"]) for r in con.execute(
        "SELECT url FROM venue_pages WHERE venue=? AND events=0", (v["name"],))}
    new = [u for u in dict.fromkeys(urls) if DATE_IN_URL.sub("", u) not in dull
           and not con.execute("SELECT 1 FROM venue_pages WHERE url=?", (u,)).fetchone()][:MAX_PAGES]
    found = bool(urls or v.get("inline_page"))
    con.execute("UPDATE venue_sites SET agenda_url=?, last_crawled=?, empty_runs=? WHERE name=?",
                (v["agenda_url"], time.time(), 0 if found else (v["empty_runs"] or 0) + 1, v["name"]))
    con.commit()
    pages = []
    for u in new:
        try:
            got = fetch(u)
        except Exception as e:
            log(f"    ✗ {u}: {e}")
            continue
        if got:
            pages.append({"url": u, "listing": _listing(v, u, got[0]), "text": page_text(got[0]),
                          "image": share_image(got[0], u), "html": got[0]})
    if v.get("inline_page"):  # re-read on every crawl: its content changes
        pages.append(v["inline_page"])
    n_ev = n_pr = 0
    for i in range(0, len(pages), BATCH):
        e, p, a = _extract(con, v, pages[i:i + BATCH], today)
        n_ev += e; n_pr += p; stats["new_accounts"] += a
    stats["venues"] += 1; stats["pages"] += len(pages); stats["events"] += n_ev; stats["promoters"] += n_pr
    log(f"  {v['name']} ({v['province']}): {len(urls)} eventos en la agenda, {len(pages)} nuevos leídos"
        f" → {n_ev} eventos, {n_pr} menciones de promotoras")
    return stats


def _listing(v: dict, url: str, page: str) -> str:
    """How the agenda lists the page, plus the page's own structured data (owner, 2026-12-10: El Tren's
    Non Servium page said 'Ene 23 2027' and named Girona and Santurtzi as the tour's first stops, and gave no
    show; its JSON-LD had the date)."""
    from . import structured
    text = v.get("listing", {}).get(url, "")
    try:
        items = structured._jsonld(page)
    except Exception:
        items = []
    for it in items[:3]:
        bits = [it.get("title"), it.get("date"), it.get("time"), it.get("venue")]
        text += " | datos estructurados de la página: " + ", ".join(b for b in bits if b)
    return text.strip(" |")


def _extract(con, v: dict, pages: list[dict], today: str) -> tuple[int, int, int]:
    if (v["kind"] or "venue") == "venue":
        what = f'the venue "{v["name"]}" ({v["province"]})'
        rule = f'venue is "{v["name"]}" unless the page says the show is elsewhere.'
    else:
        what = f'the {KIND_EN.get(v["kind"], "organisation")} "{v["name"]}" (based in {v["province"]})'
        rule = "venue, city and province: where the show takes place, from the page."
    data = [{k: x for k, x in p.items() if k not in ("image", "html")} for p in pages]  # for us, not Claude
    res = llm.ask(PAGES_PROMPT.format(what=what, venue_rule=rule, venue=v["name"], today=today,
                                      data=json.dumps(data, ensure_ascii=False, indent=1)), PAGES_SCHEMA)
    by_url = {p["url"]: p for p in res["pages"]}
    n_ev = n_pr = n_acc = 0
    venue_keys = {norm(v["name"]), norm(v["ig"] or "")}
    for page in pages:
        out = by_url.get(page["url"], {"events": [], "promoters": []})
        src = {"type": "web", "url": page["url"], "account": v["name"]}
        for raw in out["events"]:
            ev = _clean(raw)
            if ev and not ev["province"] and not ev["city"] and (v["kind"] or "venue") in ("promoter", "collective", "media"):
                # A promoter's tour page without the town (2026-12-18: HFMN Crew's Ignite and Chuck Ragan pages gave
                # shows at venue 'Ignite' in Barcelona, the agency's town, beside the real dates in Donostia,
                # Oviedo, Castelló): no place, no show. A venue's or a festival's own site is where it is.
                ev = None
            if ev:
                ev["province"] = ev["province"] or v["province"]
                if page.get("image") and len(out["events"]) == 1:  # a page per show: its own image
                    ev["image_url"] = page["image"]
                s_ = src
                if page.get("html") and len(out["events"]) <= FEW_SHOWS:  # and where to buy (a night's 2 rooms share it)
                    from . import structured
                    from .tickets import from_page
                    if len(out["events"]) == 1 and (low := structured.from_price(page["html"])):
                        ev["price"] = low
                    s_ = {**src, "tickets": from_page(page["html"], page["url"], ev) or ""}
                upsert_event(con, ev, s_)
                n_ev += 1
        if 0 < len(out["events"]) <= FEW_SHOWS:
            save_text(con, page["url"], f"{page.get('listing') or ''}\n{page['text']}")
        # Named on a promoter's own website: from where the show is, not from where that promoter is (owner,
        # 2026-12-17: Okkult Session and Rock The Sun, in Barcelona, were put in Madrid, Madness Live's town)
        there = {e.get("province") for e in out["events"]} - {"", None}
        where = there.pop() if (v["kind"] or "venue") != "venue" and len(there) == 1 else v["province"]
        names = []
        for pr in out["promoters"]:
            name = pr["name"].strip()
            handle = pr["instagram"].strip().lstrip("@").lower().removesuffix("/")
            handle = handle.rsplit("/", 1)[-1]
            key = norm(name)
            if not key or key in venue_keys or TICKETING.search(name) or (handle and handle == v["ig"]):
                continue
            if handle and (not HANDLE.match(handle) or handle not in page["text"].lower()):
                handle = ""  # a handle must appear on the page
            names.append(name)
            n_pr += 1
            n_acc += _record(con, key, name, handle, v, page["url"], where)
        con.execute("INSERT OR REPLACE INTO venue_pages VALUES (?,?,?,?,?)",
                    (page["url"], v["name"], time.time(), len(out["events"]), json.dumps(names, ensure_ascii=False)))
    con.commit()
    return n_ev, n_pr, n_acc


def _add_handle(con, handle: str, venue_ig: str | None) -> int:
    """New pending account from a venue page, fetched right after the seeds (source 'web')."""
    new = add_account(con, handle, "web", venue_ig)
    con.execute("UPDATE accounts SET source='web', priority=3 WHERE username=? AND status='pending'", (handle,))
    return int(new)


def known_handle(con, key: str) -> str | None:
    """An account we already have whose name or handle is this promoter's name."""
    for r in con.execute("SELECT username, full_name FROM accounts WHERE status IN ('ok','pending')"):
        full, user = norm(r["full_name"]), norm(r["username"])
        if key in (full, user) or (len(key) >= 6 and user.rstrip("xs") == key.rstrip("xs")) or (
                len(key) >= 8 and full.startswith(key)):  # "Serpiente Negra ★ Granada"
            return r["username"]
    return None


def _record(con, key, name, handle, v, url, province: str | None = None) -> int:
    handle = handle or known_handle(con, key) or ""
    row = con.execute("SELECT * FROM promoters WHERE key=?", (key,)).fetchone()
    if row is None:
        con.execute("INSERT INTO promoters(key, name, handle, province, venues, urls, n, first_seen)"
                    " VALUES (?,?,?,?,?,?,1,?)", (key, name, handle or None, province or v["province"],
                                                  json.dumps([v["name"]], ensure_ascii=False),
                                                  json.dumps([url]), time.time()))
    else:
        venues = sorted(set(json.loads(row["venues"])) | {v["name"]})
        urls = (json.loads(row["urls"]) + [url])[-10:]
        con.execute("UPDATE promoters SET n=n+1, venues=?, urls=?, handle=COALESCE(handle, ?) WHERE key=?",
                    (json.dumps(venues, ensure_ascii=False), json.dumps(urls), handle or None, key))
    return _add_handle(con, handle, v["ig"]) if handle else 0


def resolve(con, max_lookups: int = 5, log=print) -> int:
    """Promoters seen without a handle: look the handle up by name (Claude + WebSearch)."""
    ensure_schema(con)
    rows = con.execute("SELECT * FROM promoters WHERE handle IS NULL AND lookup IS NULL ORDER BY n DESC"
                       " LIMIT ?", (max_lookups,)).fetchall()
    added = 0
    for r in rows:
        try:
            res = llm.ask(LOOKUP_PROMPT.format(name=r["name"], province=r["province"],
                                               venues=", ".join(json.loads(r["venues"])),
                                               evidence=json.loads(r["urls"])[0]), LOOKUP_SCHEMA,
                          web_search=True, timeout=300)
        except budget.Exhausted:
            raise
        except Exception as e:
            log(f"  ✗ {r['name']}: {e}")
            continue
        h = res["handle"].strip().lstrip("@").lower().rsplit("/", 1)[-1] if res["handle"] else ""
        if res["confident"] and HANDLE.match(h or "-"):
            con.execute("UPDATE promoters SET handle=?, lookup='found' WHERE key=?", (h, r["key"]))
            added += _add_handle(con, h, None)
            log(f"  ✓ {r['name']} → @{h} ({res['evidence_url']})")
        else:
            con.execute("UPDATE promoters SET lookup='notfound' WHERE key=?", (r["key"],))
            log(f"  · {r['name']}: sin cuenta clara")
        con.commit()
    return added


def report(con) -> None:
    ensure_schema(con)
    for r in con.execute("SELECT p.*, a.status, a.kind, a.fit FROM promoters p LEFT JOIN accounts a"
                         " ON a.username=p.handle ORDER BY p.province, p.n DESC"):
        state = f"@{r['handle']} [{r['status'] or '-'}{', ' + r['kind'] if r['kind'] else ''}" \
                f"{', fit ' + str(r['fit']) if r['fit'] is not None else ''}]" if r["handle"] else \
                f"(sin cuenta{', buscada' if r['lookup'] else ''})"
        print(f"{r['province']:8} {r['n']:2}× {r['name']} {state} — {', '.join(json.loads(r['venues']))}")
