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
import urllib.parse

from .venues import PAGED, ensure_schema, fetch

RECRAWL_HOURS = 20
MAX_PAGES = 40            # pages of a paginated listing (Córdoba Rock: ?pag=2 … ?pag=26)
EDGE = 10                 # lines of the neighbouring parts given with each
CHUNK_MIN, CHUNK_MAX = 5000, 9000   # characters of listing text per Claude call

PROMPT = """This is part of the concert listing of the Spanish music website "{name}" ({url}).
Today is {today}. Extract every upcoming show in Spain it lists. Use "{url}" as "post", or
the show's own page when its line ends with one (copy that address exactly).
Listings often give the year only once, or not at all ("16 Enero - Madrid - La Riviera"): take the
next such date on or after today, but a date without a year that passed in the last few months is a show
already gone that the listing still shows: leave it out, never move it to next year. A tour or festival is one item per date and place.
venue/city/province: from the listing (never guess a venue that isn't written).
A festival or named night keeps its name first in the title, then the bill:
"Mediterranean Metal Maniacs Fest VI: Vulture + Witchtower + Alien Force" (people search by it).
First see in which order this listing gives each show's date, name and place, and keep it: never give a show
the place or the date of the one before or after it. The text is a part of a longer page: "before" and "after"
are its neighbouring lines, there only so that a show cut at the edge can be read whole.
Styles come from what the listing says or what you know of the band, never from the website being a
metal one: a metal site lists darkwave, punk or rock too (She Past Away, Turkish darkwave, came out as
"metal extremo"; owner, 2026-12-07). A band you don't know: no style claim in the description.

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


def with_edges(parts: list[str], i: int) -> dict:
    """A part and the lines around it. The cuts fall anywhere, also in the middle of a show (owner, 2026-12-25: Meshuggah
    at El Tren: The Metal Family's last part began with the place of the show before, and its 12 shows took each other's)."""
    lines = lambda j: parts[j].split("\n") if 0 <= j < len(parts) else []
    return {"before": "\n".join(lines(i - 1)[-EDGE:]), "text": parts[i], "after": "\n".join(lines(i + 1)[:EDGE])}


def json_listing(raw: str) -> str:
    """A listing published as JSON (zgzenvivo.es' data/datos.json; owner, 2026-12-10): any list of records with
    a date, one line each, upcoming only and in date order, so its chunks keep their hashes as days pass."""
    today = dt.date.today().isoformat()
    lines = set()

    def walk(x):
        if isinstance(x, dict):
            if isinstance(x.get("date"), str) and (x.get("band") or x.get("title")) and not x.get("news"):
                if x["date"] >= today:
                    bill = " + ".join(b for b in (x.get("band") or x.get("title"), x.get("support")) if b)
                    place = ", ".join(p for p in (x.get("venue"), x.get("city")) if p)
                    style = " / ".join(s for s in (x.get("genre"), x.get("estilo")) if s)
                    lines.add(" | ".join(p for p in (f"{x['date']} {x.get('time') or ''}".strip(), bill, place, style) if p))
                return
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(json.loads(raw))
    return "\n".join(sorted(lines))


FICHA = re.compile(r"^(\d{4}-\d\d-\d\d)(?: (\d\d:\d\d))? \|.*\| (https?://\S+)$", re.M)


def rss_listing(raw: str) -> str:
    """ZGZ en vivo's RSS (they offered it, CC BY-NC-ND, naming them with a link; owner, 2026-12-26: "así tenemos enlaces a
    las fichas"): a line per upcoming show with its date, time, name, place, price, styles and its own page. Until then their
    raw data file, which kept errors their site had corrected."""
    today = dt.date.today().isoformat()
    lines = set()
    for item in re.findall(r"(?s)<item>(.*?)</item>", raw):
        get = lambda tag: html.unescape(m[1]).strip() if (m := re.search(rf"(?s)<{tag}\b[^>]*>(.*?)</{tag}>", item)) else ""
        link, day = get("link"), re.search(r"(\d{4}-\d\d-\d\d)/?$", get("link"))
        if not day or day[1] < today:
            continue
        # 'Drugos · Inverfest · Sala López · 9/1' and 'sábado 9 de enero de 2027, 20:00 · Sala López (Zaragoza) · Desde 17,50 € · Rock — …'
        name = " · ".join(get("title").split(" · ")[:-2]) or get("title")
        when, *facts = get("description").split(" — ")[0].split(" · ")
        hour = re.search(r"\d\d:\d\d", when)
        lines.add(" | ".join([day[1] + (f" {hour[0]}" if hour else ""), name, *facts, link]))
    return "\n".join(sorted(lines))


def tour_listing(page: str) -> str:
    """An agency's page of tours made with GigPress (Swamp Booking's; owner, 2026-12-26): a table per band under its name, shows
    of all Europe. A line per upcoming show in Spain with its band: cut in parts, a show would lose the name it is under."""
    today = dt.date.today().isoformat()
    clean = lambda s: " ".join(html.unescape(re.sub(r"<[^>]+>", " ", s)).split())
    lines = set()
    for block in re.split(r'<h3 class="gigpress-artist-heading"[^>]*>', page)[1:]:
        band = clean(re.split(r"<span|</h3>", block)[0])
        for row in re.findall(r'(?s)<tr class="gigpress-row\b.*?</tr>', block):
            get = lambda c: clean(m[1]) if (m := re.search(rf'(?s)class="gigpress-{c}"[^>]*>(.*?)</td>', row)) else ""
            day = re.match(r"(\d\d)/(\d\d)/(\d\d)\b", get("date"))
            if day and get("country").lower() in ("spain", "españa"):
                date = f"20{day[3]}-{day[2]}-{day[1]}"
                if date >= today:
                    lines.add(f"{date} | {band} | {get('venue')} | {get('city')}")
    return "\n".join(sorted(lines))


def own_page(ev: dict, post: str | None, pages: dict[str, tuple]) -> str | None:
    """The page of the show in the listing, when Claude names one of those in its text; its date and time are the line's."""
    if post not in pages:
        return None
    day, hour = pages[post]
    ev["date"], ev["time"] = day, hour or ev.get("time")
    return post


def without_home(con, key: str, name: str, home: str) -> None:
    """A show that has its page in the listing doesn't need the link to the listing's home page any more."""
    r = con.execute("SELECT sources FROM events WHERE key=?", (key,)).fetchone()
    had = json.loads(r["sources"])
    left = [s for s in had if not (s.get("account") == name and s.get("url") == home)]
    if len(left) < len(had):
        con.execute("UPDATE events SET sources=? WHERE key=?", (json.dumps(left, ensure_ascii=False), key))


def gone_by(date: str, text: str, today: str) -> bool:
    """A show a year ahead whose day passed in the last 4 months, with that year nowhere in the text: a past show the
    listing still shows, moved to next year (2026-12-21: MariskalRock's guide gave 43 of November and December 2026 as
    2027, 091 at Tótem twice)."""
    d, t = dt.date.fromisoformat(date), dt.date.fromisoformat(today)
    try:
        before = d.replace(year=d.year - 1)
    except ValueError:  # 29 February
        return False
    # The year counts beside that day, or on a line with no day at all (a heading). Until 2026-12-23 anywhere in the text would
    # do: the guide writes it only for next December, and one such line let 25 of this December through.
    said = any(str(d.year) in l and (re.search(rf"(?<!\d)0?{d.day}(?!\d)", l.replace(str(d.year), " "))
                                     or not re.search(r"(?<!\d)\d{1,2}(?!\d)", l)) for l in text.split("\n"))
    return t - dt.timedelta(days=120) <= before < t and not said


def shown_url(url: str) -> str:
    """The address a reader can open: a listing read from its data file (zgzenvivo.es/data/datos.json) is credited
    with its site (owner, 2026-12-20: "enlazamos un json… ¡raro!")."""
    return urllib.parse.urljoin(url, "/") if url.split("?")[0].endswith((".json", "/rss.xml")) else url


def next_page(page: str, url: str) -> str | None:
    """The link to the next page of a paginated listing ('?pag=3' on '?pag=2'), if any."""
    m = PAGED.search(url)
    want = int(m[1]) + 1 if m else 2
    base = urllib.parse.urlsplit(url)
    for href in re.findall(r'<a\s[^>]*?href=["\']([^"\'#]+)', page, re.I):
        u = urllib.parse.urljoin(url, html.unescape(href.strip()))
        p = urllib.parse.urlsplit(u)
        n = PAGED.search(u)
        if n and int(n[1]) == want and p.netloc == base.netloc and p.path.rstrip("/").startswith(
                base.path.rstrip("/").split("/page")[0]):
            return u
    return None


def read_all(url: str, first: str, log=print) -> str:
    """The listing's text across its pages (owner, 2026-12-06: Córdoba Rock lists ~50 shows a page)."""
    texts, page, cur = [listing_text(first)], first, url
    for _ in range(MAX_PAGES - 1):
        nxt = next_page(page, cur)
        if not nxt:
            break
        try:
            got = fetch(nxt)
        except Exception as e:
            log(f"    ✗ {nxt}: {type(e).__name__}: {e}")
            break
        if not got:
            break
        page, cur = got[0], nxt
        texts.append(listing_text(page))
    return "\n".join(texts)


def crawl(con, log=print, force: bool = False) -> dict:
    """Listings due: read 4 sites at once (each its own host, 5 s between its pages), then their new chunks go to
    Claude llm.WORKERS at a time (owner, 2026-12-20). The database is written here only, in this thread."""
    ensure_schema(con)
    today = dt.date.today().isoformat()
    stats = {"listings": 0, "chunks": 0, "events": 0}
    due = []
    for s in load():
        last = con.execute("SELECT MAX(fetched) FROM venue_pages WHERE venue=?", (s["name"],)).fetchone()[0]
        if force or not last or time.time() - last >= RECRAWL_HOURS * 3600:
            due.append(s)

    def read(s: dict) -> list[str] | None:
        got = fetch(s["url"])
        if got is None:
            log(f"  · {s['name']}: robots.txt no permite {s['url']}")
            return None
        file = s["url"].split("?")[0]
        text = (json_listing(got[0]) if file.endswith(".json") else rss_listing(got[0]) if file.endswith("/rss.xml")
                else tour_listing(got[0]) if 'class="gigpress-artist-heading"' in got[0] else read_all(s["url"], got[0], log))
        return chunks(text)

    asks, per = [], {}
    for s, parts in llm.each(read, due):  # network only in the threads (each listing is another site)
        if isinstance(parts, Exception):
            log(f"  ✗ {s['name']}: {type(parts).__name__}: {parts}")
            continue
        if parts is None:
            continue
        new = [(s, f"{s['url']}#{hashlib.sha1(part.encode()).hexdigest()[:16]}", with_edges(parts, i)) for i, part in enumerate(parts)]
        new = [x for x in new if not con.execute("SELECT 1 FROM venue_pages WHERE url=?", (x[1],)).fetchone()]
        per[s["name"]] = {"parts": len(parts), "new": 0, "events": 0}
        asks += new
        stats["listings"] += 1

    def ask(x):
        s, _, part = x
        put = lambda text: llm.ask(PROMPT.format(name=s["name"], url=s["url"], today=today,
                                                 text=json.dumps(text, ensure_ascii=False)), SCHEMA)
        res = put(part)
        # where each show has its page, the ones left out are known: asked again, once (2026-12-26: 33 in a row were skipped)
        got = {e.get("post") for e in res["events"]}
        left = [m[0] for m in FICHA.finditer(part["text"]) if m[3] not in got]
        if left:
            res["events"] += put({"text": "\n".join(left)})["events"]
        return res

    for (s, key, part), res in llm.each(ask, asks):
        if isinstance(res, Exception):
            log(f"  ✗ {s['name']}: {type(res).__name__}: {res}")
            continue
        home = shown_url(s["url"])
        pages = {m[3]: (m[1], m[2]) for m in FICHA.finditer("\n".join(part.values()))}
        n = 0
        for raw in res["events"]:
            page = own_page(raw, raw.get("post"), pages)
            if pages and not page:
                continue  # every show of this listing has its page: one without isn't credited to another's
            src = {"type": "web", "url": page or home, "account": s["name"]}
            ev = _clean(raw)
            if ev and ev["date"] >= today and ev["province"] and not gone_by(ev["date"], "\n".join(part.values()), today):
                stored, _ = upsert_event(con, ev, src)
                if page:
                    without_home(con, stored, s["name"], home)
                n += 1
        con.execute("INSERT OR REPLACE INTO venue_pages VALUES (?,?,?,?,?)", (key, s["name"], time.time(), n, "[]"))
        con.commit()
        per[s["name"]]["new"] += 1; per[s["name"]]["events"] += n
        stats["chunks"] += 1; stats["events"] += n
    for name, x in per.items():
        log(f"  {name}: {x['parts']} trozos, {x['new']} nuevos → {x['events']} eventos")
    return stats
