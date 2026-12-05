"""Build the static site: site/index.html (hand-written) + site/data.js (generated).

data.js sets window.AGENDA so the page also works when opened from disk (file://), where
fetch() of a JSON file is blocked.
"""
from __future__ import annotations

import datetime as dt
import json
from zoneinfo import ZoneInfo

from .config import PROVINCES, SITE, STYLES


def fill_places(con) -> None:
    """Events whose post didn't say where: take city/province from the announcing account."""
    for r in con.execute("SELECT key, sources, city FROM events WHERE province IS NULL").fetchall():
        for s in json.loads(r["sources"]):
            a = s.get("account") and con.execute(
                "SELECT city, province FROM accounts WHERE username=? AND province IS NOT NULL", (s["account"],)).fetchone()
            if a:
                con.execute("UPDATE events SET province=?, city=COALESCE(city, ?) WHERE key=?",
                            (a["province"], a["city"], r["key"]))
                break
    con.commit()


def _day(ts: float | None) -> str | None:
    return dt.datetime.fromtimestamp(ts).date().isoformat() if ts else None


def build(con, log=print) -> None:
    from .db import dedupe_events
    fill_places(con)
    n = dedupe_events(con)
    if n:
        log(f"  {n} eventos duplicados juntados")
    since = (dt.date.today() - dt.timedelta(days=1)).isoformat()
    events, index = [], {}
    # fit 0 (mainstream, tributes, party nights) is never shown: not shipped either (28% of the file)
    for r in con.execute("SELECT * FROM events WHERE date>=? AND COALESCE(fit, 1)>0 ORDER BY date, time", (since,)):
        index[r["key"]] = len(events)
        events.append({
            "k": r["key"].replace("|", "_"),  # stable id for a show's permalink (?e=)
            "d": r["date"], "t": r["time"], "ti": r["title"], "a": json.loads(r["artists"] or "[]"),
            "v": r["venue"], "c": r["city"], "p": r["province"], "g": json.loads(r["genres"] or "[]"),
            "pr": r["price"], "f": r["fit"], "de": r["description"], "im": r["image_url"],
            "s": [{"t": s["type"], "u": s["url"], "a": s.get("account")} for s in json.loads(r["sources"])],
        })
    from . import orgs
    directory = orgs.directory(con, since)
    orgs.snapshot(con, since)
    for o in directory:  # the organisation's events, as positions in `events` (shown when it's clicked)
        o["ev"] = [index[k] for k in o.pop("ek") if k in index]
    venues = [{"n": r["name"], "p": r["province"], "c": r["city"]} for r in
              con.execute("SELECT * FROM venues ORDER BY province, name")]
    data = {"built": dt.datetime.now(ZoneInfo("Europe/Madrid")).isoformat(timespec="minutes"), "styles": STYLES,
            "provinces": list(PROVINCES), "events": events, "directory": directory, "venues": venues}
    SITE.mkdir(exist_ok=True)
    (SITE / "data.js").write_text("window.AGENDA=" + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n")
    write_event_pages(con, log)
    from . import network
    network.build(con, log)
    log(f"  web: {len(events)} eventos, {len(directory)} organizaciones en el directorio, {len(venues)} salas")


SITE_URL = "https://miguelsr.js.org/agenda-cultural/"
PAGE_DAYS_BACK = 120   # a shared link keeps working (and says the show is over) for a while
MONTHS = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
          "octubre", "noviembre", "diciembre"]
DAYS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]

EVENT_PAGE = """<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} · {when} · Agenda underground</title>
<meta name="description" content="{desc}">
<link rel="canonical" href="{url}">
<link rel="icon" href="../favicon.svg" type="image/svg+xml">
<link rel="icon" href="../favicon-32.png" sizes="32x32" type="image/png">
<meta property="og:type" content="website">
<meta property="og:site_name" content="Agenda underground">
<meta property="og:locale" content="es_ES">
<meta property="og:url" content="{url}">
<meta property="og:title" content="{title}">
<meta property="og:description" content="{desc}">
{image}<meta name="twitter:card" content="{card}">
<script type="application/ld+json">{ld}</script>
<script>location.replace("../?e={id}" + location.hash);</script>
<style>body{{font:16px/1.5 system-ui,sans-serif;max-width:40rem;margin:2rem auto;padding:0 16px;color:#1d1b18;background:#f6f4ef}}
@media (prefers-color-scheme:dark){{body{{color:#ece7dc;background:#141311}}a{{color:#ff6b5e}}}}a{{color:#b3261e}}</style>
</head>
<body>
<h1>{title}</h1>
<p>{when}<br>{where}</p>
<p>{body}</p>
<p><a href="../?e={id}">Ver en la Agenda underground</a></p>
</body>
</html>
"""


def write_event_pages(con, log=print) -> int:
    """site/e/<id>.html, one per show: a shared link must carry its own title, date and poster in the
    HTML, since WhatsApp and other link previews don't run JavaScript (owner, 2026-12-05). A browser is
    sent on to the agenda with that show highlighted (?e=<id>). Past shows keep their page for a while."""
    import html as H
    out = SITE / "e"
    if out.exists():
        for f in out.glob("*.html"):
            f.unlink()
    out.mkdir(parents=True, exist_ok=True)
    since = (dt.date.today() - dt.timedelta(days=PAGE_DAYS_BACK)).isoformat()
    n = 0
    for r in con.execute("SELECT * FROM events WHERE date>=? AND COALESCE(fit, 1)>0", (since,)):
        eid = r["key"].replace("|", "_")
        d = dt.date.fromisoformat(r["date"])
        when = f"{DAYS[d.weekday()]} {d.day} de {MONTHS[d.month - 1]} de {d.year}" + (f", {r['time']}" if r["time"] else "")
        place = ", ".join(x for x in (r["venue"], r["city"] if r["city"] != r["venue"] else None,
                                      r["province"] if r["province"] != r["city"] else None) if x)
        title = r["title"] or ", ".join(json.loads(r["artists"] or "[]")) or "Concierto"
        desc = " · ".join(x for x in (when[0].upper() + when[1:], place, r["price"]) if x)
        if r["description"]:
            desc += ". " + r["description"]
        url = f"{SITE_URL}e/{eid}"
        img = r["image_url"] if (r["image_url"] or "").startswith("https://") else ""
        og_img = img or SITE_URL + "og.png"  # the site's own preview when the show has no poster
        ld = {"@context": "https://schema.org", "@type": "MusicEvent", "name": title, "startDate":
              r["date"] + (f"T{r['time']}" if r["time"] else ""), "url": url,
              "eventAttendanceMode": "https://schema.org/OfflineEventAttendanceMode",
              "location": {"@type": "Place", "name": r["venue"] or r["city"] or r["province"],
                           "address": {"@type": "PostalAddress", "addressLocality": r["city"] or "",
                                       "addressRegion": r["province"] or "", "addressCountry": "ES"}},
              "performer": [{"@type": "MusicGroup", "name": a} for a in json.loads(r["artists"] or "[]")]}
        if r["description"]:
            ld["description"] = r["description"]
        if img:
            ld["image"] = img
        e = lambda s: H.escape(s or "", quote=True)
        (out / f"{eid}.html").write_text(EVENT_PAGE.format(
            title=e(title), when=e(when), where=e(place), desc=e(desc[:300]), url=e(url), id=e(eid),
            body=e(r["description"] or ""), card="summary_large_image",
            image=f'<meta property="og:image" content="{e(og_img)}">\n',
            ld=json.dumps(ld, ensure_ascii=False).replace("</", "<\\/")))
        n += 1
    log(f"  páginas de concierto: {n}")
    return n
