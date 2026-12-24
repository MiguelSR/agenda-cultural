"""conciertos.club (and its sister sites for Granada and Sevilla): events and venue directory.

Province pages carry schema.org MusicEvent microdata; one request per province, CC_DELAY apart.
robots.txt disallows /promotores and /flamenco — never request those.
"""
from __future__ import annotations

import html
import json
import re
import time
import unicodedata
import urllib.request
from functools import lru_cache

from .config import CC_DELAY, CC_STYLE, PROVINCES, USER_AGENT_CC
from .db import upsert_event

SISTER = {"Granada": "https://www.conciertosengranada.es", "Sevilla": "https://www.escenaensevilla.es"}

LI_RE = re.compile(r'<li itemscope[^>]*>.*?</li>', re.S)  # new template: ListItem; old (Sevilla): MusicEvent


def base_url(province: str) -> tuple[str, str]:
    """(page url, prefix for venue links)."""
    if province in SISTER:
        return SISTER[province] + "/", SISTER[province]
    return f"https://conciertos.club/{PROVINCES[province]}", "https://conciertos.club"


def _get(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT_CC})
    with urllib.request.urlopen(req, timeout=60) as r:
        raw = r.read()
        charset = r.headers.get_content_charset()
    if not charset:
        m = re.search(rb'charset=["\']?([A-Za-z0-9_-]+)', raw[:4000])
        charset = m.group(1).decode() if m else "utf-8"
    return raw.decode(charset, "replace")


def _meta(block: str, prop: str) -> str | None:
    m = re.search(rf'itemprop="{prop}" content="([^"]*)"', block)
    return html.unescape(m.group(1)).strip() if m else None


@lru_cache(maxsize=100_000)
def norm(s: str | None) -> str:
    s = unicodedata.normalize("NFKD", (s or "").lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r"\b(sala|the|la|el|club|bar|pub|cafe|teatro)\b", " ", s)
    return re.sub(r"[^a-z0-9]+", "", s)


def event_key(date: str, venue: str | None, headliner: str | None) -> str:
    return f"{date}|{norm(venue)[:20]}|{norm(headliner)[:20]}"


def _title(inner: str) -> str:
    """A listing's name in two lines, '<strong>Show, tour, cycle or promoter</strong><br /><strong>Bands</strong>',
    becomes 'First: Bands'. Joined without a space they read 'Serpiente NegraLos Saxos del Averno' (owner,
    2026-12-09). A first line that is a promoter we know is left out by `update` (`_promoter_prefix`)."""
    t = re.sub(r"\s*<br\s*/?>\s*", ": ", inner)
    t = html.unescape(re.sub(r"<[^>]+>", "", t))
    return re.sub(r"\s*:\s*(:\s*)+", ": ", re.sub(r"\s+", " ", t)).strip(" :")


def _promoter_prefix(con, title: str, province: str) -> str:
    """'Serpiente Negra: Los Saxos del Averno' → 'Los Saxos del Averno' when the first part is a promoter of
    the network (the band is the show; who presents it is its organiser)."""
    head, sep, rest = title.partition(": ")
    if not sep or not rest:
        return title
    from .orgs import by_name
    oid = by_name(con, norm(head), province, name=head)
    kind = oid and con.execute("SELECT kind FROM orgs WHERE id=?", (oid,)).fetchone()
    return rest if kind and kind[0] == "promoter" else title


def parse(page: str, province: str, prefix: str) -> tuple[list[dict], list[dict]]:
    events, venues = [], {}
    for li in LI_RE.findall(page):
        if "schema.org/MusicEvent" not in li and "schema.org/Event" not in li:
            continue
        start = _meta(li, "startDate")
        if not start:
            continue
        nm = re.search(r'class="nombre" href="([^"]+)"[^>]*>(.*?)</a>', li, re.S)
        st = re.search(r'class="estilo">\s*/?\s*([^<]*)<', li)
        loc = re.search(r'class="local" href="([^"]+)"', li)
        place = re.search(r'itemprop="location".*?itemprop="name" content="([^"]*)"', li, re.S)
        venue = html.unescape(place.group(1)).strip() if place else None
        locality = _meta(li, "addressLocality") or ""
        city = locality.split(",")[0].strip() or None
        style = (st.group(1).strip() if st else "") or None
        genres, fit = CC_STYLE.get(style or "", (["otros"], 1))
        performers = [html.unescape(p) for p in re.findall(
            r'itemtype="http://schema.org/MusicGroup">\s*<meta itemprop="name" content="([^"]*)"', li)]
        title = _title(nm.group(2)) if nm else ""
        title = title or (_meta(li, "name") or "").rstrip(". ")
        url = nm.group(1) if nm else None
        if url and url.startswith("/"):
            url = prefix + url
        price = _meta(li, "price")
        pw = re.search(r'class="precio_wrap">(.*?)</span>\s*</div>', li, re.S)
        price_text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html.unescape(pw.group(1)))).strip() if pw else ""
        if price_text and not re.search(r"comprar", price_text, re.I):
            price = None
        if re.search(r"comprar", price_text, re.I) and not re.search(r"\d", price_text):
            price_text = ""  # the button's text (2026-12-16)
        buy = re.search(r'class="comprarentradas" href="([^"]+)"', li)
        from .tickets import clean
        date, _, hour = start.partition("T")
        bill = [title.partition(": ")[2] or title]  # no performers listed: the second line names them
        events.append({
            "key": event_key(date, venue, (performers or bill)[0]), "date": date, "time": hour[:5] or None,
            "title": title, "artists": performers or bill, "venue": venue, "city": city,
            "province": province, "genres": genres, "price": f"{price} €" if price else (price_text or None), "fit": fit,
            "description": None, "url": url, "tickets": (buy and clean(buy[1])) or "",  # no image: theirs isn't ours to show (owner, 2026-12-06)
        })
        if venue and loc:
            venues[venue] = {"name": venue, "city": city, "cc_slug": loc.group(1).rsplit("/", 1)[-1]}
    seen = {e["url"] for e in events}
    # only Granada's own site: on conciertos.club every page's map holds all of Spain (3,444 shows, 2026-12-24)
    for e in _map_data(page, province, prefix) if province in SISTER else []:
        if e["url"] not in seen:
            seen.add(e["url"])
            events.append(e)
            if e["venue"]:
                venues.setdefault(e["venue"], {"name": e["venue"], "city": e["city"], "cc_slug": None})
    return events, list(venues.values())


def _map_data(page: str, province: str, prefix: str) -> list[dict]:
    """The shows of the page's map: conciertosengranada.es lists the first 39 and loads the rest as one scrolls, but its map
    has them all (2026-12-24: 127, to March; Sylvania at Sala Riff was missing its room and style for it)."""
    m = re.search(r"window\.CONCIERTOS_DATA\s*=\s*(\[.*?\]);?\s*</script>", page, re.S)
    try:
        rows = json.loads(m[1]) if m else []
    except ValueError:
        return []
    from .tickets import clean
    out = []
    for x in rows:
        place, date, name = x.get("local") or {}, x.get("fecha_dia"), html.unescape(x.get("artista") or "").strip()
        if not (date and name and x.get("url")):
            continue
        head = html.unescape(x.get("evento") or "").strip()
        genres, fit = CC_STYLE.get(x.get("estilo") or "", (["otros"], 1))
        venue = html.unescape(place.get("nombre") or "").strip() or None
        bill = [a.strip() for a in name.split(" + ") if a.strip()]
        url = x["url"]
        out.append({
            "key": event_key(date, venue, bill[0]), "date": date, "time": x.get("hora") or None,
            "title": f"{head}: {name}" if head and head.lower() not in name.lower() else name, "artists": bill,
            "venue": venue, "city": place.get("ciudad") or None, "province": province, "genres": genres,
            "price": x.get("precio") or None, "fit": fit, "description": None,
            "url": prefix + url if url.startswith("/") else url, "tickets": (x.get("entradas") and clean(x["entradas"])) or ""})
    return out


def update(con, provinces: list[str] | None = None, log=print) -> int:
    total = 0
    today = time.strftime("%Y-%m-%d")
    for i, prov in enumerate(provinces or list(PROVINCES)):
        if i:
            time.sleep(CC_DELAY)
        url, prefix = base_url(prov)
        try:
            page = _get(url)
        except Exception as e:  # one province failing must not stop the rest
            log(f"  ✗ {prov}: {e}")
            continue
        events, venues = parse(page, prov, prefix)
        events = [e for e in events if e["date"] >= today]
        for e in events:
            e["title"] = _promoter_prefix(con, e["title"], prov)
            src = {"type": "cc", "url": e.pop("url"), "account": None, "tickets": e.pop("tickets")}
            upsert_event(con, e, src)
        for v in venues:
            con.execute("INSERT INTO venues(province, name, city, cc_slug) VALUES (?,?,?,?) ON CONFLICT"
                        " DO UPDATE SET city=excluded.city, cc_slug=COALESCE(excluded.cc_slug, cc_slug)",
                        (prov, v["name"], v["city"], v["cc_slug"]))
        con.commit()
        total += len(events)
        log(f"  {prov}: {len(events)} eventos, {len(venues)} salas")
    if not provinces:  # a full refresh: `cloud` skips its own when this one is recent
        con.execute("CREATE TABLE IF NOT EXISTS runs (name TEXT PRIMARY KEY, at REAL)")
        con.execute("INSERT OR REPLACE INTO runs VALUES ('cc', ?)", (time.time(),))
        con.commit()
    return total


def hours_since_update(con) -> float:
    con.execute("CREATE TABLE IF NOT EXISTS runs (name TEXT PRIMARY KEY, at REAL)")
    r = con.execute("SELECT at FROM runs WHERE name='cc'").fetchone()
    return (time.time() - r[0]) / 3600 if r else float("inf")
