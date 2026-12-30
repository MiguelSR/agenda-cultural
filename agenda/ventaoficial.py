"""ventaoficial.es: a page per show in all Spain, read with code (owner, 2026-12-19).

A guide to official ticket shops (Entrance, Ticketmaster, Última Entrada…; it earns a commission on tickets,
like conciertos.club), with sister city sites such as conciertosensevilla.es. Its robots.txt welcomes ClaudeBot
by name; its legal notice forbids reproducing its content, so only facts are taken (date, time, bill, venue,
town, price, its genre), never its pictures or texts, like Córdoba Rock's.

Each page (`/c/<slug>/`, from `conciertos-sitemapN.xml`) carries a schema.org MusicEvent; theatre, comedy and
musicals are TheaterEvent or ComedyEvent and are left out. Pages are read once (kept in `venue_pages`), soonest
first by the date in the address when it has one, at most `MAX_PAGES` a day, 5 s apart (`venues.fetch`). The
place gives only the town: its province comes from towns we already know, else from one Claude call for all
the new towns of the day, kept in `towns` (Nominatim's and Photon's robots.txt disallow their search).
"""
from __future__ import annotations

import datetime as dt
import html
import json
import re
import time

from . import metrics
from .db import upsert_event
from .union25 import MONTHS, styles
from .venues import fetch

NAME = "Venta Oficial"
SITEMAP = "https://ventaoficial.es/sitemap_index.xml"
MAX_PAGES = 300           # ~25 min a day at 5 s per page; the first ~2,100 take a week
KINDS = ("MusicEvent", "Festival")
MONTH = "|".join(MONTHS)
DAY_DATE = re.compile(r"-(\d{1,2})-(" + MONTH + r")-(20\d\d)/?$")
MONTH_DATE = re.compile(r"-(" + MONTH + r")-(20\d\d)/?$")
TOWNS_SQL = "CREATE TABLE IF NOT EXISTS towns (town TEXT PRIMARY KEY, province TEXT, at REAL)"


def url_date(url: str) -> str | None:
    """The date in the address: '-22-enero-2027' (that day) or '-enero-2027' (that month's first day), else None."""
    if m := DAY_DATE.search(url):
        return f"{m[3]}-{MONTHS[m[2]]:02d}-{int(m[1]):02d}"
    if m := MONTH_DATE.search(url):
        return f"{m[2]}-{MONTHS[m[1]]:02d}-01"
    return None


def upcoming(today: str, fetch=fetch) -> list[str]:
    """Show pages from the sitemaps that may be upcoming: dated ones from this month on, soonest first, then the
    undated ones."""
    got = fetch(SITEMAP)
    if not got:
        return []
    month = today[:8] + "01"
    dated, undated = [], []
    for sm in re.findall(r"<loc>(https://ventaoficial\.es/conciertos-sitemap\d*\.xml)</loc>", got[0]):
        part = fetch(sm)
        for u in re.findall(r"<loc>(https://ventaoficial\.es/c/[^<]+)</loc>", part[0] if part else ""):
            u = html.unescape(u)
            d = url_date(u)
            if d is None:
                undated.append(u)
            elif d >= month:
                dated.append((d, u))
    return list(dict.fromkeys([u for _, u in sorted(set(dated))] + undated))


def event(page: str) -> dict | None:
    """The page's own schema.org event (theatre, comedy and musicals aren't concerts: None)."""
    for m in re.findall(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', page, re.S):
        try:
            d = json.loads(m)
        except ValueError:
            continue
        for x in d.get("@graph", [d]) if isinstance(d, dict) else d:
            t = isinstance(x, dict) and x.get("@type")
            if t and "Event" in str(t):
                return x if any(k in str(t) for k in KINDS) else None
    return None


def genre(page: str) -> str:
    """Its genre, from the page's link to it ('/genero/jazz/' → 'jazz'). 'Rock e indie' is its catch-all
    (Hardcore Punk Fest, Basht): left to the daily step `estilos`, like a show without a style."""
    m = re.search(r'href="https://ventaoficial\.es/genero/([a-z0-9-]+)/', page)
    return m[1].replace("-", " ") if m and m[1] != "rock-indie" else ""


def parse(page: str, url: str) -> dict | None:
    """One show from its page: title, performers, venue, town, date, time, price, styles, fit (province: `place`)."""
    from .cc import norm
    from .tickets import clean, _is_shop
    ev = event(page)
    if not ev or not str(ev.get("startDate") or "")[:10]:
        return None
    start = ev["startDate"]
    date, hour = start[:10], start[11:16] if len(start) > 15 else None
    loc = ev.get("location") or {}
    loc = loc[0] if isinstance(loc, list) else loc
    addr = loc.get("address") or {}
    venue = html.unescape(loc.get("name") or "").strip().rstrip(".").strip()  # 'Teatro Calderón.'
    town = (addr.get("addressLocality") or "").strip() if isinstance(addr, dict) else ""
    if not venue:
        return None
    perf = ev.get("performer") or []
    perf = perf if isinstance(perf, list) else [perf]
    artists = [a.strip() for p in perf if isinstance(p, dict) for a in re.split(r"\s+\+\s+", p.get("name") or "") if a.strip()]
    title = re.sub(r"\s+(en|in)\s+" + re.escape(town) + r"(\s+20\d\d)?$", "", html.unescape(ev.get("name") or ""), flags=re.I) if town \
        else html.unescape(ev.get("name") or "")
    st, fit = styles(genre(page))
    offer = ev.get("offers") or {}
    offer = offer[0] if isinstance(offer, list) and offer else offer
    price = offer.get("price") if isinstance(offer, dict) else None
    price = None if price in (None, "") else "gratis" if float(price) == 0 else "Desde " + \
        f"{float(price):.2f}".rstrip("0").rstrip(".").replace(".", ",") + " €"
    shop = clean(offer.get("url")) if isinstance(offer, dict) else None
    return {
        "key": f"{date}|{norm(venue)[:20]}|{norm(artists[0] if artists else title)[:20]}",
        "date": date, "time": None if hour in (None, "00:00") else hour, "title": title.strip(), "artists": artists,
        "venue": venue, "city": town or None, "province": None, "region": addr.get("addressRegion") if isinstance(addr, dict) else None,
        "genres": st, "fit": fit, "price": price, "description": None, "image_url": None,
        "tickets": shop if shop and _is_shop(shop) else "",
    }


def known_province(con, town: str) -> str | None:
    """A town's province from what we already know: the town is a province, or our shows, union25's venues and
    earlier answers put it in one."""
    from .guide import province
    from .cc import norm
    if not town:
        return None
    if p := province(town):
        return p
    con.execute(TOWNS_SQL)
    r = con.execute("SELECT province FROM towns WHERE town=?", (norm(town),)).fetchone()
    if r:
        return r[0]
    rows = con.execute("SELECT province, COUNT(*) n FROM events WHERE lower(city)=lower(?) AND province IS NOT NULL"
                       " GROUP BY province ORDER BY n DESC", (town,)).fetchall()
    if rows and (len(rows) == 1 or rows[0][1] >= 3 * rows[1][1]):
        return rows[0][0]
    return None


PROMPT = """Spanish towns, as a concert listing writes them, some with their autonomous community. For each, the
Spanish province it is in, by its usual Spanish name ("Sevilla", "Bizkaia", "Baleares", "A Coruña"…). If a name
is ambiguous (several towns of that name) and the community doesn't settle it, or it isn't a Spanish town,
answer null. Only what you know for sure.

{towns}"""
SCHEMA = {"type": "object", "properties": {"towns": {"type": "array", "items": {"type": "object", "properties": {
    "town": {"type": "string"}, "province": {"type": ["string", "null"]}}, "required": ["town", "province"]}}},
    "required": ["towns"]}


def ask_provinces(con, towns: dict[str, str | None], log=print) -> None:
    """One Claude call for the towns no source of ours places: {town: community}. Kept in `towns`, nulls too
    (asked again after 60 days)."""
    from . import llm
    from .guide import province
    from .cc import norm
    if not towns:
        return
    con.execute(TOWNS_SQL)
    lines = "\n".join(f"- {t}" + (f" ({r})" if r else "") for t, r in towns.items())
    try:
        got = llm.ask(PROMPT.format(towns=lines), SCHEMA)["towns"]
    except Exception as e:
        log(f"  ✗ {NAME}: provincias: {type(e).__name__}: {e}")
        return
    said = {norm(x["town"]): province(x["province"] or "") for x in got}
    for t in towns:
        con.execute("INSERT OR REPLACE INTO towns VALUES (?,?,?)", (norm(t), said.get(norm(t)), time.time()))
    con.commit()


def crawl(con, log=print, limit: int = MAX_PAGES, fetch=fetch) -> dict:
    from .cc import norm
    today = dt.date.today().isoformat()
    con.execute(TOWNS_SQL)
    try:
        urls = upcoming(today, fetch)
    except Exception as e:
        log(f"  ✗ {NAME}: {type(e).__name__}: {e}")
        return {"pages": 0, "events": 0}
    new = [u for u in urls if not con.execute("SELECT 1 FROM venue_pages WHERE url=?", (u,)).fetchone()][:limit]
    shows = []
    for i, u in enumerate(new):
        metrics.progress(i, len(new))
        try:
            got = fetch(u)
        except Exception as e:
            log(f"    ✗ {u}: {type(e).__name__}: {e}")
            continue
        ev = got and parse(got[0], u)
        if ev and ev["date"] >= today:
            shows.append((u, ev))
        con.execute("INSERT OR REPLACE INTO venue_pages VALUES (?,?,?,?,?)", (u, NAME, time.time(), 1 if ev else 0, "[]"))
        con.commit()
    # the province of each town, those we don't know in one question
    stale = time.time() - 60 * 86400
    unknown = {}
    for _, ev in shows:
        t = ev["city"]
        if t and not known_province(con, t):
            r = con.execute("SELECT at FROM towns WHERE town=?", (norm(t),)).fetchone()
            if not r or r[0] < stale:
                unknown[t] = ev["region"]
    ask_provinces(con, unknown, log)
    n = lost = 0
    for u, ev in shows:
        ev["province"] = known_province(con, ev["city"])
        if not ev["province"]:
            lost += 1
            continue
        tickets = ev.pop("tickets")
        ev.pop("region")
        upsert_event(con, ev, {"type": "web", "url": u, "account": NAME, "tickets": tickets})
        n += 1
    con.commit()
    log(f"  {NAME}: {len(urls)} páginas, {len(new)} nuevas leídas → {n} conciertos"
        + (f" ({lost} sin provincia)" if lost else ""))
    return {"pages": len(new), "events": n}
