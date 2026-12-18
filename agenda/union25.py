"""union25.org: a page per upcoming show in all Spain (owner, 2026-12-10), read with code, no Claude.

Its sitemaps (`concierto-sitemapN.xml`) list every show's page with the town and the date in the URL
('segis-kaos-urbano-granada-19-febrero-2027'), so upcoming pages are known without reading listings. Each
page says, in labelled lines, the venue, town, province, date, time and union25's style category, and its
headline names the bill in full ('Concierto de Segismundo Toxicómano + Kaos Urbano en Sala El Tren
(Granada) · …'). The style category gives styles and fit, as conciertos.club's does (`cc.py`); tributes
are vetoed by veto.txt like any other. Pages are read once (kept in `venue_pages`), soonest first, at
most `MAX_PAGES` a day, 5 s apart (venues.fetch). Its picture is the show's poster ("Cartel oficial
evento", owner, 2026-12-10: take it), from the page's schema.org `image`; `posters.fetch` keeps our copy like
any venue's. It only fills a show without an image (an Instagram post or venue page comes first).
"""
from __future__ import annotations

import datetime as dt
import html
import re
import time

from . import metrics
from .db import upsert_event
from .listings import listing_text
from .venues import fetch

NAME = "Union 25"
SITEMAP = "https://union25.org/sitemap_index.xml"
MAX_PAGES = 300           # ~25 min a day at 5 s per page; the ~2,200 upcoming ones take a week the first time
MONTHS = {m: i + 1 for i, m in enumerate(
    "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split())}
URL_DATE = re.compile(r"-(\d{1,2})-(" + "|".join(MONTHS) + r")-(20\d\d)/?$")

# union25's style categories → (our styles, fit), like config.CC_STYLE. Matched by regex: the first that fits.
STYLE = [
    (r"metal|heavy|hard.?rock", ["metal"], 2),
    (r"punk|post.?punk|hardcore", ["punk"], 2),
    (r"\bska\b|reggae(?!t)", ["reggae"], 2),
    (r"garage|rock and roll|rock&roll|rockabilly", ["rock"], 2),
    (r"experimental|noise", ["electronica"], 2),
    (r"tributo|versiones", ["otros"], 0),
    (r"trap|reggaet|urban[ao]", ["hiphop"], 1),
    (r"latin|salsa|cumbia", ["latina"], 1),
    (r"hip.?hop|rap", ["hiphop"], 1),
    (r"electr|techno|house|dj", ["electronica"], 1),
    (r"jazz|blues|soul|funk|swing", ["jazz"], 1),
    (r"flamenco|copla", ["flamenco"], 1),
    (r"folk|cantautor|tradicional|country|americana", ["folk"], 1),
    (r"indie|alternativ|pop.?rock|rock", ["indie", "rock"], 1),
    (r"musical", ["otros"], 0),
    (r"cl[aá]sica|l[ií]rica|[oó]pera|orquesta", ["clasica"], 1),
    (r"pop|ligera", ["pop"], 1),
]


def styles(category: str) -> tuple[list[str], int]:
    c = (category or "").lower()
    for pat, st, fit in STYLE:
        if re.search(pat, c):
            return st, fit
    return ["otros"], 1


def url_date(url: str) -> str | None:
    m = URL_DATE.search(url)
    return f"{m[3]}-{MONTHS[m[2]]:02d}-{int(m[1]):02d}" if m else None


def upcoming(today: str, fetch=fetch) -> list[str]:
    """Upcoming show pages from the sitemaps, soonest first."""
    got = fetch(SITEMAP)
    if not got:
        return []
    out = []
    for sm in re.findall(r"<loc>(https://union25\.org/concierto-sitemap\d*\.xml)</loc>", got[0]):
        part = fetch(sm)
        for u in re.findall(r"<loc>(https://union25\.org/concierto/[^<]+)</loc>", part[0] if part else ""):
            d = url_date(u)
            if d and d >= today:
                out.append((d, html.unescape(u)))
    return [u for d, u in sorted(set(out))]


def _label(lines: list[str], label: str) -> str:
    for l in lines:
        if l.startswith(label + ":"):
            return l[len(label) + 1:].strip()
    return ""


def _time(s: str) -> str | None:
    m = re.match(r"(\d{1,2}):(\d{2})\s*([ap]m)?", (s or "").strip().lower())
    if not m:
        return None
    h = int(m[1]) % 12 + (12 if m[3] == "pm" else 0) if m[3] else int(m[1])
    return f"{h:02d}:{m[2]}"


HH = r"(\d{1,2})[:.](\d{2})"
DOORS = re.compile(r"(?i)(?:apertura de puertas|puertas)[^.]{0,40}?" + HH)
START = re.compile(r"(?i)(?:inicio|comienz|comenzar|empezar|primer pase|dos pases|horario previsto|arranca)[^.]{0,60}?" + HH)


def _start(text: str, hora: str | None) -> str | None:
    """The hour the show starts, as its text says it: the labelled 'Hora' is often when doors open (2026-12-18:
    Haze 'apertura de puertas 20:00, inicio 21:00', Mikel Erentxun 20:00 with doors at 18:30, Memocracia
    10:30 am in the label and 22:30 in the text)."""
    text = text.split("Biografía")[0]
    hh = lambda m: f"{int(m[1]):02d}:{m[2]}"
    doors = {hh(m) for m in DOORS.finditer(text)}
    m = START.search(text)
    if m and hh(m) not in doors:
        return hh(m)
    if hora in doors:  # 'a las 20:00 h (apertura de puertas a las 18:30)'
        other = [hh(m) for m in re.finditer(r"(?i)a las " + HH, text) if hh(m) not in doors]
        return other[0] if other else hora
    return hora


def image(page: str) -> str | None:
    """The poster: schema.org MusicEvent's `image` (union25's own image host)."""
    import json
    for m in re.findall(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', page, re.S):
        try:
            d = json.loads(m)
        except ValueError:
            continue
        for x in d if isinstance(d, list) else [d]:
            img = isinstance(x, dict) and x.get("image")
            img = img.get("url") if isinstance(img, dict) else img[0] if isinstance(img, list) and img else img
            if isinstance(img, str) and img.startswith("https://"):
                return img
    return None


def parse(page: str, url: str) -> dict | None:
    """One show from its page: title, performers, venue, town, province, date, time, price, styles, fit."""
    from .guide import province as norm_province
    from .cc import norm
    lines = listing_text(page).splitlines()
    i = next((k for k, l in enumerate(lines) if l.startswith("Sala/recinto:")), None)
    if i is None:
        return None
    venue, city = _label(lines, "Sala/recinto"), _label(lines, "Población")
    prov = norm_province(re.sub(r"\s*\(.*\)$", "", _label(lines, "Provincia")))
    date = url_date(url)
    if not (venue and prov and date):
        return None
    category = lines[i - 1] if i else ""
    short = lines[i - 2] if i > 1 else ""
    head = next((l for l in lines if re.match(r"(?i)concierto? de .+ en .+ · ", l)), "")
    m = re.match(r"(?i)concierto? de (.+?) en " + re.escape(venue), head)
    bill = (m[1] if m else short).strip()
    artists = [a.strip() for a in re.split(r"\s+\+\s+", bill) if a.strip()]
    st, fit = styles(category)
    price = next((l for l in lines[:12] if re.fullmatch(r"(?i)(desde )?[\d.,]+ ?€|gratuito|sold-out|agotad[oa]s?", l)), None)
    return {
        "key": f"{date}|{norm(venue)[:20]}|{norm(artists[0] if artists else bill)[:20]}",
        "date": date, "time": _start("\n".join(lines[i:]), _time(_label(lines, "Hora"))), "title": bill, "artists": artists,
        "venue": venue, "city": city or None, "province": prov, "genres": st, "fit": fit,
        "price": {"gratuito": "gratis"}.get((price or "").lower(), price),
        "description": None, "image_url": image(page),
    }


def crawl(con, log=print, limit: int = MAX_PAGES) -> dict:
    today = dt.date.today().isoformat()
    try:
        urls = upcoming(today)
    except Exception as e:
        log(f"  ✗ {NAME}: {type(e).__name__}: {e}")
        return {"pages": 0, "events": 0}
    new = [u for u in urls if not con.execute("SELECT 1 FROM venue_pages WHERE url=?", (u,)).fetchone()][:limit]
    n = 0
    for i, u in enumerate(new):
        metrics.progress(i, len(new))
        try:
            got = fetch(u)
        except Exception as e:
            log(f"    ✗ {u}: {type(e).__name__}: {e}")
            continue
        ev = got and parse(got[0], u)
        if ev:
            from .tickets import from_page
            upsert_event(con, ev, {"type": "web", "url": u, "account": NAME,
                                   "tickets": from_page(got[0], u, ev) or ""})
            n += 1
        con.execute("INSERT OR REPLACE INTO venue_pages VALUES (?,?,?,?,?)", (u, NAME, time.time(), 1 if ev else 0, "[]"))
        con.commit()
    log(f"  {NAME}: {len(urls)} conciertos próximos, {len(new)} páginas nuevas leídas → {n} eventos")
    return {"pages": len(new), "events": n}


# --- its venue pages: website and Instagram of each venue (owner, 2026-12-10) ---------------------------
# union25 keeps a page per venue (`sala-sitemap.xml`, ~300) with town, province, website and Instagram:
# what `orgs.find_sites` otherwise looks for on Instagram bios or by WebSearch. Read with code every
# VENUE_DAYS; `orgs.sync` adds those channels to the venue's organisation when the network already has it.
VENUE_SITEMAP = "https://union25.org/sala-sitemap.xml"
VENUE_DAYS = 30
VENUES_SQL = """
CREATE TABLE IF NOT EXISTS u25_venues (
    url TEXT PRIMARY KEY, name TEXT, city TEXT, province TEXT, instagram TEXT, web TEXT, fetched REAL
);
"""


def parse_venue(page: str) -> dict:
    from .guide import province as norm_province
    from .orgs import site_of
    lines = listing_text(page).splitlines()
    title = re.search(r"(?is)<title>(.*?)</title>", page)
    name = re.sub(r"\s+en\s+[^|]+\|.*$", "", html.unescape(title[1])).strip() if title else ""
    nxt = lambda lab: next((lines[i + 1].strip() for i, l in enumerate(lines[:-1]) if l.strip() == lab), "")
    igs = [h.lower().rstrip(".") for h in re.findall(
        r'href="https?://(?:www\.)?instagram\.com/([A-Za-z0-9_.]{2,30})/?["?]', page)]
    ig = next((h for h in igs if h not in ("p", "reel", "explore") and not h.startswith("union25")), None)
    web = nxt("Pagina web:") or nxt("Página web:")
    return {"name": name, "city": nxt("Población:") or None,
            "province": norm_province(re.sub(r"\s*\(.*\)$", "", nxt("Provincia:"))),
            "instagram": ig,
            "web": site_of(web) if web.startswith("http") else None}


def crawl_venues(con, log=print, fetch=fetch) -> int:
    con.executescript(VENUES_SQL)
    got = fetch(VENUE_SITEMAP)
    urls = re.findall(r"<loc>(https://union25\.org/sala/[^<]+)</loc>", got[0] if got else "")
    n = 0
    for u in urls:
        r = con.execute("SELECT fetched FROM u25_venues WHERE url=?", (u,)).fetchone()
        if r and time.time() - r[0] < VENUE_DAYS * 86400:
            continue
        try:
            page = fetch(u)
        except Exception as e:
            log(f"    ✗ {u}: {type(e).__name__}: {e}")
            continue
        if not page:
            continue
        v = parse_venue(page[0])
        con.execute("INSERT OR REPLACE INTO u25_venues VALUES (?,?,?,?,?,?,?)",
                    (u, v["name"], v["city"], v["province"], v["instagram"], v["web"], time.time()))
        con.commit()
        n += 1
    log(f"  {NAME} salas: {len(urls)} fichas, {n} leídas")
    return n


def fix_places(con, log=print) -> int:
    """Towns by union25's venue pages, which label them, over our guess from an Instagram bio (2026-12-16: Fun
    House, C/ Palafox 8, Madrid, had gone to Zaragoza and its shows appeared there, some twice; El Veintiuno,
    VOL, Zulú Klub… too). The account, its site, its organisation and its upcoming shows at that venue."""
    from .db import same_venue
    con.executescript(VENUES_SQL)
    n = 0
    for v in con.execute("SELECT name, city, province, lower(instagram) ig FROM u25_venues WHERE instagram<>''"
                         " AND province IS NOT NULL AND province<>''").fetchall():
        a = con.execute("SELECT province, org_id FROM accounts WHERE username=? AND kind='venue'", (v["ig"],)).fetchone()
        if a and a["province"] and a["province"] != v["province"]:
            con.execute("UPDATE accounts SET province=?, city=? WHERE username=?", (v["province"], v["city"], v["ig"]))
            con.execute("UPDATE orgs SET province=?, city=? WHERE id=?", (v["province"], v["city"], a["org_id"]))
            log(f"  {v['name']}: {a['province']} → {v['province']}")
        con.execute("UPDATE venue_sites SET province=? WHERE lower(ig)=? AND province<>?", (v["province"], v["ig"], v["province"]))
        by = [v["ig"], *(r[0] for r in con.execute("SELECT name FROM venue_sites WHERE lower(ig)=?", (v["ig"],)))]
        for r in con.execute("SELECT key, venue FROM events WHERE date>=date('now') AND province<>? AND ("
                             + " OR ".join(["sources LIKE ?"] * len(by)) + ")",
                             (v["province"], *(f'%"account": "{x}"%' for x in by))).fetchall():
            if same_venue({"venue": r["venue"], "city": "", "province": "", "title": ""},
                          {"venue": v["name"], "city": "", "province": "", "title": ""}):
                con.execute("UPDATE events SET province=?, city=? WHERE key=?", (v["province"], v["city"], r["key"]))
                n += 1
    con.commit()
    return n
