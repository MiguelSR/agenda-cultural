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
    (r"hardcore", ["hardcore", "punk"], 2),
    (r"punk|post.?punk", ["punk"], 2),
    (r"ska", ["punk"], 2),
    (r"garage|rock and roll|rock&roll|rockabilly", ["rock"], 2),
    (r"experimental|noise", ["electronica"], 2),
    (r"tributo|versiones", ["otros"], 0),
    (r"trap|reggaet|urbana|latin", ["hiphop"], 1),
    (r"hip.?hop|rap", ["hiphop"], 1),
    (r"electr|techno|house|dj", ["electronica"], 1),
    (r"jazz|blues|soul|funk|swing", ["jazz"], 1),
    (r"flamenco|copla", ["flamenco"], 1),
    (r"folk|cantautor|tradicional|country|americana", ["folk"], 1),
    (r"indie|alternativ|pop.?rock|rock", ["indie", "rock"], 1),
    (r"musical", ["otros"], 0),
    (r"pop|ligera|cl[aá]sica|l[ií]rica|orquesta", ["otros"], 1),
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
        "date": date, "time": _time(_label(lines, "Hora")), "title": bill, "artists": artists,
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
    for u in new:
        try:
            got = fetch(u)
        except Exception as e:
            log(f"    ✗ {u}: {type(e).__name__}: {e}")
            continue
        ev = got and parse(got[0], u)
        if ev:
            upsert_event(con, ev, {"type": "web", "url": u, "account": NAME})
            n += 1
        con.execute("INSERT OR REPLACE INTO venue_pages VALUES (?,?,?,?,?)", (u, NAME, time.time(), 1 if ev else 0, "[]"))
        con.commit()
    log(f"  {NAME}: {len(urls)} conciertos próximos, {len(new)} páginas nuevas leídas → {n} eventos")
    return {"pages": len(new), "events": n}
