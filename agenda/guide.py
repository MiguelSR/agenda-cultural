"""Córdoba Rock's Guía del Rock (owner, 2026-12-06): its directories of rock/metal associations (peñas,
cultural associations, motoclubs that organise concerts and festivals) and venues across Spain. Read
with code, no Claude: each entry's name, kind, town, province and its Instagram or website, which
enter the network (`orgs.sync`). Facts only: its legal notice forbids reproducing its own content for
commercial ends, so no images or text are taken. robots.txt allows these pages (checked 2026-12-06).
"""
from __future__ import annotations

import html
import re
import time
import urllib.parse

from .venues import fetch

DIRS = {  # directory → (link folder of its entries, kind in the network)
    "https://cordobarock.es/asociaciones/": ("/asociacion/", "collective"),
    "https://cordobarock.es/salas/": ("/recinto/", "venue"),
}
REREAD_DAYS = 30
MAX_DIR_PAGES = 10
SOCIAL = re.compile(r"facebook\.|instagram\.|twitter\.|x\.com|tiktok\.|youtube\.|youtu\.be|spotify\.|ivoox\.|"
                    r"bandcamp\.|soundcloud\.|google\.|goo\.gl|wa\.me|whatsapp|t\.me|gmpg\.org|wordpress\.|"
                    r"giglon|entradium|dice\.fm|wegow|ticketmaster|eventbrite|linktr\.ee|bit\.ly|allmylinks|beacons\.ai|"
                    r"linkin\.bio|taplink|campsite\.bio", re.I)

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS guide (
    url TEXT PRIMARY KEY, name TEXT, kind TEXT, type TEXT, city TEXT, province TEXT,
    instagram TEXT, web TEXT, fetched REAL
);
"""


def ensure_schema(con) -> None:
    con.executescript(SCHEMA_SQL)


def _text(page: str) -> list[str]:
    t = re.sub(r"(?is)<(script|style|nav|header|footer)\b.*?</\1>", " ", page)
    t = html.unescape(re.sub(r"<[^>]+>", "\n", t))
    return [l.strip() for l in t.splitlines() if l.strip()]


def _field(lines: list[str], *labels: str) -> str:
    """The value after a label line ('Provincia' / 'Provincia:'), or on the same line after ':'."""
    for i, l in enumerate(lines):
        for lab in labels:
            if l.rstrip(":").strip().lower() == lab.lower() and i + 1 < len(lines):
                nxt = lines[i + 1]
                return "" if nxt.rstrip(":") in labels or nxt.endswith(":") else nxt
            if l.lower().startswith(lab.lower() + ":") and l[len(lab) + 1:].strip():
                return l[len(lab) + 1:].strip()
    return ""


def province(name: str) -> str | None:
    """'Araba', 'Balears, Illes', 'Coruña, A' (INE's order) → our province names."""
    from .geo import _province
    if not name:
        return None
    name = name.strip()
    m = re.fullmatch(r"(.+), (A|Illes|Les|La|Las|Los|El|O)", name)
    if m:
        name = f"{m[2]} {m[1]}"
    return _province({"araba": "Álava"}.get(name.lower(), name))


def links(page: str) -> list[str]:
    return [html.unescape(u) for u in re.findall(r'href=["\'](https?://[^"\']+)', page, re.I)]


def parse(page: str, sitewide: set[str]) -> dict:
    """One entry of the guide: name, type, town, province, Instagram handle, website."""
    title = re.search(r"(?is)<title>(.*?)</title>", page)
    name = html.unescape(title[1]).split(" | ")[0].strip() if title else ""
    lines = _text(page)
    ig = web = None
    for u in links(page):
        if u in sitewide or "cordobarock.es" in u:
            continue
        m = re.match(r"https?://(?:www\.)?instagram\.com/([A-Za-z0-9_.]{2,30})/?(?:\?|$)", u)
        if m and m[1].lower() not in ("p", "reel", "explore", "stories", "accounts"):
            ig = ig or m[1].lower()
        elif not SOCIAL.search(u) and not web:
            p = urllib.parse.urlsplit(u)
            web = f"{p.scheme}://{p.netloc}/"
    return {"name": name, "type": _field(lines, "Tipo", "Tipo de local"),
            "city": _field(lines, "Localidad", "Ciudad"), "province": province(_field(lines, "Provincia")),
            "instagram": ig, "web": web}


def entries(dir_url: str, folder: str) -> tuple[list[str], set[str]]:
    """Entry URLs of a directory over its pages ('?_paginacion=2'), and links found on every page
    (the site's own social accounts, its credits), which belong to no entry."""
    urls, sitewide, page_url = [], None, dir_url
    for n in range(2, MAX_DIR_PAGES + 2):
        got = fetch(page_url)
        if not got:
            break
        found = set(links(got[0]))
        sitewide = found if sitewide is None else sitewide & found
        new = [u for u in dict.fromkeys(re.findall(r'href=["\'](https://cordobarock\.es' + folder + r'[^"\'#?]+)',
                                                   got[0])) if u not in urls]
        if not new:
            break
        urls += new
        page_url = f"{dir_url}?_paginacion={n}"
    return urls, sitewide or set()


def crawl(con, log=print) -> dict:
    ensure_schema(con)
    stats = {"entries": 0, "read": 0}
    for dir_url, (folder, kind) in DIRS.items():
        try:
            urls, sitewide = entries(dir_url, folder)
        except Exception as e:
            log(f"  ✗ guía {dir_url}: {type(e).__name__}: {e}")
            continue
        stats["entries"] += len(urls)
        for u in urls:
            r = con.execute("SELECT fetched FROM guide WHERE url=?", (u,)).fetchone()
            if r and time.time() - r["fetched"] < REREAD_DAYS * 86400:
                continue
            try:
                got = fetch(u)
            except Exception as e:
                log(f"    ✗ {u}: {type(e).__name__}: {e}")
                continue
            if not got:
                continue
            e = parse(got[0], sitewide)
            if e["instagram"]:  # fetched by discovery like a mention, ahead of bands and designers
                from .db import add_account
                if add_account(con, e["instagram"], "guide", "cordobarock"):
                    con.execute("UPDATE accounts SET priority=3, guess=? WHERE username=?",
                                (kind, e["instagram"]))
            con.execute("INSERT OR REPLACE INTO guide VALUES (?,?,?,?,?,?,?,?,?)",
                        (u, e["name"], kind, e["type"], e["city"], e["province"], e["instagram"], e["web"],
                         time.time()))
            con.commit()
            stats["read"] += 1
        log(f"  Guía del Rock {folder.strip('/')}: {len(urls)} fichas")
    return stats
