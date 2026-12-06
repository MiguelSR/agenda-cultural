"""Concert listings of the metal press (`listings.txt`; owner's list of missing shows, 2026-12-02).

Big national shows (Manowar, Anthrax), tours of small international bands (Atlantean Kodex,
Blasphemy) and small festivals (Metalmaurel, Mediterranean Metal Maniacs) are announced months ahead
and mostly on Instagram/Facebook. conciertos.club only shows ~2 months per province, so they were
missed. Metal webs keep one long agenda page each; it is read whole, cut into chunks at stable
points, and only chunks not seen before go to Claude, so a daily re-read costs little.

Same rules as venue websites: robots.txt must allow us and Anthropic, 5 s between requests per host.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import html
import json
import re
import time

from . import llm
from .config import ROOT
from .db import upsert_event
from .events import EVENT, RULES, _clean
from .venues import ensure_schema, fetch

RECRAWL_HOURS = 20
CHUNK_MIN, CHUNK_MAX = 5000, 9000   # characters of listing text per Claude call

PROMPT = """This is part of the concert listing of the Spanish music website "{name}" ({url}).
Today is {today}. Extract every upcoming show in Spain it lists. Use "{url}" as "post".
Listings often give the year only once, or not at all ("16 Enero - Madrid - La Riviera"): take the
next such date on or after today. A tour or festival is one item per date and place.
venue/city/province: from the listing (never guess a venue that isn't written).
A festival or named night keeps its name first in the title, then the bill:
"Mediterranean Metal Maniacs Fest VI: Vulture + Witchtower + Alien Force" (people search by it).

""" + RULES + """
Listing text:
{text}
"""
SCHEMA = {"type": "object", "properties": {"events": {"type": "array", "items": EVENT}},
          "required": ["events"]}


def load() -> list[dict]:
    """listings.txt: name | agenda URL."""
    out = []
    for line in (ROOT / "listings.txt").read_text().splitlines():
        line = line.split("#")[0].strip()
        if line:
            name, url = [x.strip() for x in line.split("|")][:2]
            out.append({"name": name, "url": url})
    return out


def listing_text(page: str) -> str:
    """Visible text with one line per block (entries stay apart, unlike venues.page_text)."""
    t = re.sub(r"(?is)<(script|style|noscript|svg|nav|header|footer|form|aside)\b.*?</\1>", " ", page)
    t = re.sub(r"(?is)<!--.*?-->", " ", t)
    t = re.sub(r"(?i)<(br|p|/p|div|/div|li|/li|h\d|/h\d|tr|/tr|article|/article)\b[^>]*>", "\n", t)
    t = html.unescape(re.sub(r"<[^>]+>", " ", t))
    t = re.sub(r"[ \t\xa0]+", " ", t)
    # countdowns ("⏳ Faltan 12 días", "HOY") change every day: without them a chunk keeps its hash
    t = re.sub(r"(?im)^\s*(⏳\s*)?(faltan?\s+\d+\s+d[ií]as?|hoy|ma[ñn]ana)\s*$", "", t)
    return re.sub(r"\s*\n\s*", "\n", t).strip()


def chunks(text: str) -> list[str]:
    """Content-defined cuts: after CHUNK_MIN characters, cut after a line whose hash ends in 0 (or at
    CHUNK_MAX). A new show added to the listing changes one chunk; the others keep their hash."""
    out, cur, size = [], [], 0
    for line in text.split("\n"):
        cur.append(line)
        size += len(line) + 1
        h = hashlib.sha1(line.encode()).digest()[0]
        if size >= CHUNK_MAX or (size >= CHUNK_MIN and h % 8 == 0):
            out.append("\n".join(cur)); cur, size = [], 0
    if cur:
        out.append("\n".join(cur))
    return out


def crawl(con, log=print, force: bool = False) -> dict:
    ensure_schema(con)
    today = dt.date.today().isoformat()
    stats = {"listings": 0, "chunks": 0, "events": 0}
    for s in load():
        last = con.execute("SELECT MAX(fetched) FROM venue_pages WHERE venue=?", (s["name"],)).fetchone()[0]
        if not force and last and time.time() - last < RECRAWL_HOURS * 3600:
            continue
        try:
            got = fetch(s["url"])
        except Exception as e:
            log(f"  ✗ {s['name']}: {type(e).__name__}: {e}")
            continue
        if got is None:
            log(f"  · {s['name']}: robots.txt no permite {s['url']}")
            continue
        parts = chunks(listing_text(got[0]))
        new = n_ev = 0
        for part in parts:
            key = f"{s['url']}#{hashlib.sha1(part.encode()).hexdigest()[:16]}"
            if con.execute("SELECT 1 FROM venue_pages WHERE url=?", (key,)).fetchone():
                continue
            res = llm.ask(PROMPT.format(name=s["name"], url=s["url"], today=today,
                                        text=json.dumps(part, ensure_ascii=False)), SCHEMA)
            src = {"type": "web", "url": s["url"], "account": s["name"]}
            n = 0
            for raw in res["events"]:
                ev = _clean(raw)
                if ev and ev["date"] >= today and ev["province"]:
                    upsert_event(con, ev, src)
                    n += 1
            con.execute("INSERT OR REPLACE INTO venue_pages VALUES (?,?,?,?,?)",
                        (key, s["name"], time.time(), n, "[]"))
            con.commit()
            new += 1; n_ev += n
        stats["listings"] += 1; stats["chunks"] += new; stats["events"] += n_ev
        log(f"  {s['name']}: {len(parts)} trozos, {new} nuevos → {n_ev} eventos")
    return stats
