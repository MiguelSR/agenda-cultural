"""Events from a website's own structured data, read with code (owner, 2026-12-05: fewer Claude calls).

Many venue sites publish their agenda as schema.org Event data (JSON-LD) or an iCal feed (WordPress'
The Events Calendar: `?ical=1`). Dates, times, titles and links are then exact, so only the judgement
goes to Claude, in batches of short items: performers, styles, fit, a short description and the
organisers named. Items already read are remembered in `venue_pages` (key `<agenda>#ev:<id>`).
Sites without structured data are read as before (venues.py: Claude picks links, reads pages).
"""
from __future__ import annotations

import datetime as dt
import html
import json
import re
import time
from urllib.parse import urljoin
from zoneinfo import ZoneInfo

from . import llm
from .config import STYLES
from .db import save_text, upsert_event
from .events import RULES, _clean

BATCH = 40
MADRID = ZoneInfo("Europe/Madrid")

PROMPT = """These are upcoming items from the website of {what}, read from its structured data (exact
dates). Today is {today}. For each item (by id) give:
- skip: true if it is not a public cultural event (closed/private, a class or workshop series, a
  language exchange, a restaurant offer, a sports broadcast…)
- artists: the performers named in the title or text (not the venue, not the promoter)
- genres, fit, description: as in the rules below
And list the promoters/organisers the texts name ("X presenta", "organiza X"), with their Instagram
handle only if the text shows it.

""" + RULES + """
Items (JSON):
{data}
"""
SCHEMA = {
    "type": "object",
    "properties": {
        "items": {"type": "array", "items": {"type": "object", "properties": {
            "id": {"type": "string"}, "skip": {"type": "boolean"},
            "artists": {"type": "array", "items": {"type": "string"}},
            "genres": {"type": "array", "items": {"type": "string", "enum": list(STYLES)}},
            "subgenres": {"type": "array", "items": {"type": "string"}},
            "fit": {"type": "integer", "minimum": 0, "maximum": 3},
            "description": {"type": "string", "description": "Spanish, max 25 words"}},
            "required": ["id", "skip", "artists", "genres", "fit", "description"]}},
        "promoters": {"type": "array", "items": {"type": "object", "properties": {
            "name": {"type": "string"}, "instagram": {"type": "string"}, "evidence": {"type": "string"}},
            "required": ["name", "instagram", "evidence"]}},
    },
    "required": ["items", "promoters"],
}


def _text(s) -> str:
    s = html.unescape(re.sub(r"<[^>]+>", " ", str(s or "")))
    return re.sub(r"\s+", " ", s).strip()


def _when(value: str) -> tuple[str | None, str | None]:
    """'2026-12-12T21:30:00+01:00' / '2026-12-12' → ('2026-12-12', '21:30'), in Madrid time."""
    # milliseconds before the zone (Mardi Gras: '2026-12-26T21:30:00.000Z', a show at 22:30, was stored at 21:30)
    m = re.match(r"(\d{4}-\d{2}-\d{2})(?:[T ](\d{2}:\d{2})(?::\d{2}(?:\.\d+)?)?(Z|[+-]\d{2}:?\d{2})?)?", value or "")
    if not m:
        return None, None
    day, hm, tz = m.groups()
    if hm and tz:
        try:
            t = dt.datetime.fromisoformat(f"{day}T{hm}{'+00:00' if tz == 'Z' else tz}").astimezone(MADRID)
            return t.date().isoformat(), t.strftime("%H:%M")
        except ValueError:
            pass
    return day, (hm if hm and hm != "00:00" else None)


def _local_as_utc(page: str) -> bool:
    """Some WordPress themes write the local hour with a '+00:00' that isn't true (Fórum Evolución's page says
    '18/12/26 - 19:30' and its data 19:30+00:00, stored as 20:30; 2026-12-17). The hour the reader sees decides."""
    starts = re.findall(r'"startDate"\s*:\s*"(\d{4}-\d{2}-\d{2}T\d{2}:\d{2})(?::\d{2}(?:\.\d+)?)?(?:Z|\+00:?00)"', page)
    if not starts:
        return False
    text = re.sub(r"<[^>]+>", " ", re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", page))
    seen = {f"{int(h):02d}:{m}" for h, m in re.findall(r"(?<![\d:.])(\d{1,2})[:.](\d{2})(?![\d])", text)}
    return sum(s[11:] in seen for s in starts) > sum(_when(s + "Z")[1] in seen for s in starts)


MONTHS = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre",
          "diciembre")


def _announced_night(page: str, day: str, start: str) -> str | None:
    """The day before, when the page's own title gives it for a night whose data starts after midnight: PUBLÏC CLUB
    (Oviedo, 2026-12-23) announces 'Noche de Reyes · 5 de enero' with a startDate of the 6th at 00:00. A club night
    belongs to the day it is announced for."""
    if not re.search(r"[T ]0[0-5]:\d{2}", start):
        return None
    head = " ".join(re.findall(r"(?is)<title[^>]*>(.*?)</title>", page)).lower()
    says = lambda d: re.search(rf"(?<!\d)0?{d.day} de {MONTHS[d.month - 1]}\b", head)
    d = dt.date.fromisoformat(day)
    before = d - dt.timedelta(days=1)
    if says(before) and not says(d):
        return before.isoformat()
    # or the first date under the page's heading: Siroco's 'Sábado 26 de diciembre de 2026 … Inicio 00:30', data of the 27th
    body = re.sub(r"(?is)<(script|style)\b.*?</\1>|<[^>]+>", " ", re.split(r"(?i)<h1\b", page, maxsplit=1)[-1]).lower() if "<h1" in page.lower() else ""
    first = re.search(rf"(?<!\d)(\d{{1,2}}) de ({'|'.join(MONTHS)})\b", " ".join(body.split())[:600])
    return before.isoformat() if first and (int(first[1]), first[2]) == (before.day, MONTHS[before.month - 1]) else None


def _offer_prices(offers) -> list[float]:
    out = []
    for o in offers if isinstance(offers, list) else [offers]:
        if isinstance(o, dict):
            for k in ("price", "lowPrice", "highPrice"):
                try:
                    out.append(float(str(o.get(k) or 0).replace(",", ".")))
                except ValueError:
                    pass
            out += _offer_prices(o.get("offers")) if o.get("offers") else []
    return [p for p in out if p > 0]


def _from(prices: list[float]) -> str:
    """'Desde 25 €' for tickets of several prices, '' for one: the cheapest alone reads as the price, and it's the first to sell out."""
    from .db import euros
    return f"Desde {euros(min(prices))}" if len(set(prices)) > 1 else ""


def from_price(page: str) -> str:
    """'Desde 25 €' when a show's own page sells it at several prices (owner, 2026-12-30: Independance's New Year's Eve, at 25,
    50, 60 and 250 €, the two cheapest sold out, its Event data saying only 25). '' for one price or a page of several shows."""
    found = {}

    def walk(o):
        if isinstance(o, list):
            for x in o:
                walk(x)
        elif isinstance(o, dict):
            types = o.get("@type") if isinstance(o.get("@type"), list) else [o.get("@type")]
            kind = next((k for k in ("ProductGroup", "Product", "Event") if any(str(t).endswith(k) for t in types)), None)
            if kind:
                prices = _offer_prices(o.get("offers"))
                for v in o.get("hasVariant") or []:
                    prices += _offer_prices(v.get("offers")) if isinstance(v, dict) else []
                found.setdefault((kind == "Event", _text(o.get("name"))), []).extend(prices)
            for k in ("@graph", "itemListElement", "item", "mainEntity"):
                walk(o.get(k))

    for block in re.findall(r'(?is)<script[^>]+application/ld\+json[^>]*>(.*?)</script>', page):
        try:
            walk(json.loads(block.strip()))
        except ValueError:
            continue
    events, products = ([p for (ev, _), p in found.items() if ev is which] for which in (True, False))
    if len(events) > 1 or len(products) > 1:
        return ""
    return _from([p for ps in events + products for p in ps])


def _jsonld(page: str) -> list[dict]:
    out = []
    local = _local_as_utc(page)

    def walk(o):
        if isinstance(o, list):
            for x in o:
                walk(x)
        elif isinstance(o, dict):
            types = o.get("@type")
            types = types if isinstance(types, list) else [types]
            if any(isinstance(t, str) and t.endswith("Event") for t in types) and o.get("startDate"):
                start = o["startDate"]
                if local and isinstance(start, str):
                    start = re.sub(r"(?:Z|\+00:?00)$", "", start)
                day, hm = _when(start)
                if day and (night := _announced_night(page, day, str(start))):
                    day, hm = night, hm or "00:00"
                loc = o.get("location") or {}
                loc = loc[0] if isinstance(loc, list) and loc else loc
                offers = o.get("offers") or {}
                offers = offers[0] if isinstance(offers, list) and offers else offers
                img = o.get("image")
                img = (img[0] if isinstance(img, list) and img else img) or ""
                img = img.get("url", "") if isinstance(img, dict) else img
                price = offers.get("price") if isinstance(offers, dict) else None
                least = _from(_offer_prices(o.get("offers")))
                if day:
                    out.append({"title": _text(o.get("name")), "date": day, "time": hm, "url": o.get("url") or "",
                                "place": _text(loc.get("name")) if isinstance(loc, dict) else _text(loc),
                                "desc": _text(o.get("description"))[:400],
                                "price": least or (f"{price} €" if price not in (None, "", "0", 0) else ""),
                                "image": img if isinstance(img, str) else "",
                                "tickets": offers.get("url") or "" if isinstance(offers, dict) else ""})
            for k in ("@graph", "itemListElement", "item", "subEvent", "event", "events"):
                if k in o:
                    walk(o[k])

    for block in re.findall(r'(?is)<script[^>]+application/ld\+json[^>]*>(.*?)</script>', page):
        try:
            walk(json.loads(block.strip()))
        except ValueError:
            continue
    return out


def _ics_links(page: str, base: str) -> list[str]:
    links = []
    for href in re.findall(r'href="([^"]+)"', page):
        h = html.unescape(href)
        if re.search(r"\.ics\b|[?&]ical=1\b|^webcal:", h, re.I):
            u = urljoin(base, h.replace("webcal://", "https://"))
            if u not in links:
                links.append(u)
    return links


def _ics(text: str) -> list[dict]:
    text = re.sub(r"\r?\n[ \t]", "", text)  # unfold
    out = []
    for block in re.findall(r"(?s)BEGIN:VEVENT(.*?)END:VEVENT", text):
        f = {}
        for line in block.splitlines():
            m = re.match(r"([A-Z-]+)((?:;[^:]*)?):(.*)", line)
            if m:
                f.setdefault(m[1], (m[2], m[3]))
        un = lambda s: re.sub(r"\\([,;\\])", r"\1", (s or "").replace("\\n", " ").replace("\\N", " ")).strip()
        params, start = f.get("DTSTART", ("", ""))
        m = re.match(r"(\d{4})(\d{2})(\d{2})(?:T(\d{2})(\d{2})\d{0,2}(Z)?)?", start)
        if not m:
            continue
        day = f"{m[1]}-{m[2]}-{m[3]}"
        hm = f"{m[4]}:{m[5]}" if m[4] else None
        if hm and m[6]:  # UTC
            day, hm = _when(f"{day}T{hm}Z")
        out.append({"title": un(f.get("SUMMARY", ("", ""))[1]), "date": day, "time": hm if hm != "00:00" else None,
                    "url": un(f.get("URL", ("", ""))[1]), "place": un(f.get("LOCATION", ("", ""))[1]),
                    "desc": un(f.get("DESCRIPTION", ("", ""))[1])[:400], "price": "", "image": "",
                    "uid": un(f.get("UID", ("", ""))[1])})
    return out


def collect(page: str, page_url: str, fetch) -> list[dict]:
    """Structured events on this page (JSON-LD), else from the first iCal feed it links to."""
    items = _jsonld(page)
    if not items:
        for link in _ics_links(page, page_url)[:1]:
            try:
                got = fetch(link)
            except Exception:
                got = None
            if got:
                items = _ics(got[0])
    for it in items:
        it["id"] = (it.get("url") or it.get("uid") or it["title"])[:200] + "|" + it["date"]
    return [it for it in items if it["title"]]


def read(con, v: dict, page: str, page_url: str, today: str, fetch, log=print) -> tuple[int, int] | None:
    """Save the venue's upcoming structured events; None when the page has no structured data."""
    from .venues import KIND_EN, TICKETING, _record, norm
    items = [it for it in collect(page, page_url, fetch) if it["date"] >= today]
    v["structured_urls"] = [it["url"] for it in items if it["url"]]  # venues.crawl looks for more in the sitemap
    if not items:
        return None
    key = lambda it: f"{page_url}#ev:{it['id']}"
    new = [it for it in items if not con.execute("SELECT 1 FROM venue_pages WHERE url=?", (key(it),)).fetchone()]
    is_venue = (v["kind"] or "venue") == "venue"
    what = (f'the venue "{v["name"]}" ({v["province"]})' if is_venue else
            f'the {KIND_EN.get(v["kind"], "organisation")} "{v["name"]}" (based in {v["province"]})')
    n_ev = n_pr = 0
    for i in range(0, len(new), BATCH):
        part = new[i:i + BATCH]
        data = [{"id": it["id"], "title": it["title"], "date": it["date"], "place": it["place"], "text": it["desc"]}
                for it in part]
        res = llm.ask(PROMPT.format(what=what, today=today, data=json.dumps(data, ensure_ascii=False)), SCHEMA)
        got = {x["id"]: x for x in res["items"]}
        for it in part:
            x = got.get(it["id"])
            if x and not x["skip"]:
                ev = _clean({"post": it["url"] or page_url, "title": it["title"], "artists": x["artists"],
                             "date": it["date"], "time": it["time"] or "",
                             "venue": v["name"] if is_venue else (it["place"] or ""), "city": "",
                             "province": v["province"], "genres": x["genres"], "subgenres": x.get("subgenres") or [], "price": it["price"],
                             "fit": x["fit"], "description": x["description"]})
                if ev:
                    if it["image"].startswith("https://"):
                        ev["image_url"] = it["image"]
                    from .tickets import clean, _is_shop
                    tk = clean(it.get("tickets") or "")
                    upsert_event(con, ev, {"type": "web", "url": it["url"] or page_url, "account": v["name"],
                                           **({"tickets": tk} if tk and _is_shop(tk) else {})})
                    save_text(con, it["url"], f"{it['title']}\n{it['desc'] or ''}")
                    n_ev += 1
            con.execute("INSERT OR REPLACE INTO venue_pages VALUES (?,?,?,?,?)",
                        (key(it), v["name"], time.time(), int(bool(x and not x["skip"])), "[]"))
        venue_keys = {norm(v["name"]), norm(v["ig"] or "")}
        for pr in res["promoters"]:
            name, handle = pr["name"].strip(), pr["instagram"].strip().lstrip("@").lower()
            k = norm(name)
            if k and k not in venue_keys and not TICKETING.search(name):
                handle = handle if handle and handle in json.dumps(data).lower() else ""
                n_pr += 1
                _record(con, k, name, handle, v, page_url)
        con.commit()
    log(f"  {v['name']} ({v['province']}): datos estructurados, {len(items)} eventos, {len(new)} nuevos"
        f" → {n_ev} guardados, {n_pr} menciones de promotoras")
    return n_ev, n_pr
