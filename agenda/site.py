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


def sources(con, since: str) -> dict:
    """Per province, what is read, by organisation: each one's channels (Instagram account, website
    agenda) with when they were last read and how many upcoming events each brought; relevant
    organisations with nothing to read, and why; plus conciertos.club and radar.squat.net."""
    from . import orgs as orgs_mod
    from .cc import base_url
    ig_count: dict[str, int] = {}
    web_count: dict[str, int] = {}
    radar_count: dict[tuple, int] = {}
    cc_count: dict[str, int] = {}
    for r in con.execute("SELECT province, sources FROM events WHERE date>=?", (since,)):
        for s in json.loads(r["sources"]):
            if s["type"] == "ig" and s.get("account"):
                ig_count[s["account"]] = ig_count.get(s["account"], 0) + 1
            elif s["type"] == "web" and s.get("account"):
                web_count[s["account"]] = web_count.get(s["account"], 0) + 1
            elif s["type"] == "radar":
                k = (r["province"], s.get("account") or "?")
                radar_count[k] = radar_count.get(k, 0) + 1
            elif s["type"] == "cc" and r["province"]:
                cc_count[r["province"]] = cc_count.get(r["province"], 0) + 1
    new = lambda: {"o": [], "radar": [], "cc": None}
    out: dict[str, dict] = {}
    orgs: dict[int, dict] = {}

    def entry(oid, name, kind, fit, province):
        if oid not in orgs:
            orgs[oid] = {"n": name, "k": kind, "f": fit, "ch": [], "w": None}
            out.setdefault(province, new())["o"].append(orgs[oid])
        return orgs[oid]

    for r in con.execute(
            "SELECT a.username, a.full_name, a.kind, a.fit, a.province, a.last_fetched, a.org_id,"
            " o.name AS oname, o.kind AS okind, o.fit AS ofit, o.province AS oprov FROM accounts a"
            " LEFT JOIN orgs o ON o.id=a.org_id WHERE a.status='ok' AND (a.fit>=1 OR a.source='seed')"
            " AND COALESCE(a.country,'ES')='ES' AND COALESCE(o.province, a.province) IS NOT NULL"):
        key = r["org_id"] or "ig:" + r["username"]
        e = entry(key, r["oname"] or orgs_mod.account_name(r["full_name"], r["username"]), r["okind"] or r["kind"],
                  r["ofit"] if r["org_id"] else r["fit"], r["oprov"] or r["province"])
        e["ch"].append({"t": "ig", "u": r["username"], "e": ig_count.get(r["username"], 0), "lf": _day(r["last_fetched"])})
    for r in con.execute(
            "SELECT s.name, s.province, s.site, s.agenda_url, s.last_crawled, s.empty_runs, s.org_id,"
            " o.name AS oname, o.kind, o.fit, o.province AS oprov FROM venue_sites s LEFT JOIN orgs o ON o.id=s.org_id"
            " WHERE COALESCE(o.province, s.province) IS NOT NULL"):
        e = entry(r["org_id"] or "web:" + r["name"], r["oname"] or r["name"], r["kind"] or "venue", r["fit"],
                  r["oprov"] or r["province"])
        e["ch"].append({"t": "web", "u": r["agenda_url"] or r["site"], "e": web_count.get(r["name"], 0),
                        "lf": _day(r["last_crawled"]), "z": bool(r["last_crawled"] and (r["empty_runs"] or 0) >= 1)})
    for r in con.execute(  # relevant, but nothing of theirs is read
            "SELECT id, name, kind, fit, province, site_note FROM orgs o WHERE fit>=2 AND province IS NOT NULL"
            " AND COALESCE(country,'ES')='ES' AND kind IN ('promoter','venue','collective','festival','media')"
            " AND NOT EXISTS (SELECT 1 FROM accounts a WHERE a.org_id=o.id AND a.status='ok')"
            " AND NOT EXISTS (SELECT 1 FROM venue_sites s WHERE s.org_id=o.id)"):
        entry(r["id"], r["name"], r["kind"], r["fit"], r["province"])["w"] = r["site_note"] or "sin web conocida"
    for (prov, place), n in radar_count.items():
        if prov:
            out.setdefault(prov, new())["radar"].append({"n": place, "e": n})
    for prov in PROVINCES:
        if prov in cc_count:
            out.setdefault(prov, new())["cc"] = {"u": base_url(prov)[0], "e": cc_count[prov]}
    for p in out.values():
        p["o"].sort(key=lambda x: (not x["ch"], -sum(c["e"] for c in x["ch"]), -(x["f"] or 0), x["n"].lower()))
        p["radar"].sort(key=lambda x: -x["e"])
    return out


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
            "provinces": list(PROVINCES), "events": events, "directory": directory, "venues": venues,
            "sources": sources(con, since)}
    SITE.mkdir(exist_ok=True)
    (SITE / "data.js").write_text("window.AGENDA=" + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n")
    write_api(con, events, data["built"], log)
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
            body=e(r["description"] or ""), card="summary_large_image" if img else "summary",
            image=f'<meta property="og:image" content="{e(img)}">\n' if img else "",
            ld=json.dumps(ld, ensure_ascii=False).replace("</", "<\\/")))
        n += 1
    log(f"  páginas de concierto: {n}")
    return n


API_VERSION = 1


def write_api(con, events: list[dict], built: str, log=print) -> None:
    """site/api/events.json: the upcoming events with coordinates, for other websites (CORS is open on
    GitHub Pages). Filtering by distance and dates happens in the caller (site/api/agenda.js), since
    a static host can't answer query parameters. Documented in site/api/index.html."""
    from . import places
    try:
        places.update(con, log)
    except Exception as e:  # locating towns is a nicety; the site must still build
        log(f"  · lugares: {type(e).__name__}: {e}")
    towns, provs = places.coords(con)
    out = []
    for e in events:
        ll, prec = towns.get(places.key(e["c"], e["p"])) if e["c"] else None, "town"
        if not ll:
            ll, prec = provs.get(e["p"]), "province"
        if not ll:
            prec = None
        first = next((s["u"] for s in e["s"] if s.get("u")), None)
        out.append({
            "date": e["d"], "time": e["t"], "title": e["ti"], "artists": e["a"],
            "venue": e["v"], "city": e["c"], "province": e["p"],
            "lat": ll and round(ll[0], 4), "lon": ll and round(ll[1], 4), "precision": prec,
            "styles": e["g"], "fit": e["f"], "price": e["pr"], "description": e["de"], "image": e["im"],
            "url": first, "sources": [{"type": s["t"], "url": s["u"], "account": s["a"]} for s in e["s"]],
        })
    meta = {"version": API_VERSION, "generated": built, "attribution": places.ATTRIBUTION,
            "docs": "https://miguelsr.js.org/agenda-cultural/api/"}
    api = SITE / "api"
    api.mkdir(exist_ok=True)
    dump = lambda o: json.dumps(o, ensure_ascii=False, separators=(",", ":"))
    (api / "events.json").write_text(dump({**meta, "styles": STYLES, "count": len(out), "events": out}))
    (api / "places.json").write_text(dump({**meta,
        # every town ever located (not only this week's), so `near=` keeps working for quiet towns
        "towns": sorted(({"name": r["city"], "province": r["province"], "lat": round(r["lat"], 4),
                          "lon": round(r["lon"], 4)} for r in con.execute(
                             "SELECT city, province, lat, lon FROM places WHERE lat IS NOT NULL")),
                        key=lambda t: (t["province"], t["name"])),
        "provinces": [{"name": p, "lat": ll[0], "lon": ll[1]} for p, ll in sorted(provs.items())]}))
    exact = sum(1 for e in out if e["precision"] == "town")
    log(f"  api: {len(out)} eventos ({exact} con coordenadas del pueblo, {len(out) - exact} de la provincia o sin ellas)")
