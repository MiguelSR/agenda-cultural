"""Build the static site: site/index.html (from agenda/templates/index.html, with a static block of
upcoming shows for crawlers and the first paint) + site/data.js and site/data-more.js (generated).

Scripts (data_files), not JSON, so the page also works when opened from disk (file://), where
fetch() of a JSON file is blocked. The page itself brings today's first shows (first_data), so it is drawn
before data.js arrives (owner, 2026-12-25). data.js, data-2.js… hold the next NEAR_DAYS days of shows; data-more*.js
the rest, loaded after the first render (owner, 2026-12-05: 470 KB gzipped
before anything showed).
"""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path
from zoneinfo import ZoneInfo

from . import review
from . import config
from .config import FOLLOW_BOT, PROVINCES, ROOT, SITE, STYLES, count_tag

NEAR_DAYS = 21          # shows in data.js; the rest come in data-more.js
PART_SIZE = 250_000     # characters of each data file
FIRST_SHOWS = 40        # today's first shows, inside the page itself: drawn without waiting for data.js
STATIC_DAYS = 7         # the home page's static block: scene shows of the next days
STATIC_MAX = 40
TEMPLATE = ROOT / "agenda" / "templates" / "index.html"


def fill_places(con) -> None:
    """Events whose post didn't say where: take city/province from other shows at the same venue (owner,
    2026-12-10: a show at 'Calle Andrés Pérez, 8' had no town at all), else from the announcing account."""
    from collections import Counter
    from .db import _key
    known: dict[str, Counter] = {}
    bare = lambda k: k.removeprefix("sala")
    rooms: dict[str, Counter] = {}  # 'Sala Plantabaja' is 'Planta Baja', when all of that name are in one town
    for r in con.execute("SELECT venue, city, province FROM events WHERE province IS NOT NULL AND province != ''"
                         " AND venue IS NOT NULL"):
        k = _key(r["venue"])
        if len(k) >= 5:
            known.setdefault(k, Counter())[(r["city"], r["province"])] += 1
        if len(bare(k)) >= 5:
            rooms.setdefault(bare(k), Counter())[(r["city"], r["province"])] += 1
    for r in con.execute("SELECT key, venue, sources, city FROM events WHERE province IS NULL OR province = ''").fetchall():
        place = None
        c = known.get(_key(r["venue"]))
        if c:
            (top, n), *rest = c.most_common(2)
            if not rest or n > rest[0][1]:
                place = top
        elif len(c := rooms.get(bare(_key(r["venue"])), ())) == 1:
            [place] = c
        if not place:
            for s in json.loads(r["sources"]):
                a = s.get("account") and con.execute(
                    "SELECT city, province FROM accounts WHERE username=? AND province IS NOT NULL", (s["account"],)).fetchone()
                if a:
                    place = (a["city"], a["province"])
                    break
        if place:
            con.execute("UPDATE events SET province=?, city=COALESCE(NULLIF(city, ''), ?) WHERE key=?",
                        (place[1], place[0], r["key"]))
    fill_towns(con)
    con.commit()


def fill_towns(con) -> None:
    """Shows with a province and no town: the town most of the venue's other shows in that province name, else its entry's
    (owner, 2027-01-01: 'Sala Fundición' alone on an Instagram image; its website never says Logroño)."""
    from collections import Counter
    from .db import _key
    bare = lambda v: _key(v).removeprefix("sala")
    towns: dict[tuple, Counter] = {}
    for r in con.execute("SELECT venue, city, province FROM events WHERE COALESCE(city, '')!='' AND COALESCE(province, '')!=''"
                         " AND venue IS NOT NULL"):
        towns.setdefault((bare(r["venue"]), r["province"]), Counter())[r["city"]] += 1
    entry: dict[tuple, set] = {}
    for r in con.execute("SELECT name, city, province FROM orgs WHERE kind='venue' AND COALESCE(city, '')!=''"):
        entry.setdefault((bare(r["name"]), r["province"]), set()).add(r["city"])
    for r in con.execute("SELECT key, venue, province FROM events WHERE COALESCE(city, '')='' AND COALESCE(province, '')!=''"
                         " AND COALESCE(venue, '')!=''").fetchall():
        k = (bare(r["venue"]), r["province"])
        if len(k[0]) < 4:
            continue
        top = towns.get(k, Counter()).most_common(2)
        town = top[0][0] if top and (len(top) == 1 or top[0][1] > top[1][1]) else None
        if not top and len(entry.get(k, ())) == 1:
            [town] = entry[k]
        if town:
            con.execute("UPDATE events SET city=? WHERE key=?", (town, r["key"]))


def _day(ts: float | None) -> str | None:
    return dt.datetime.fromtimestamp(ts).date().isoformat() if ts else None


def tidy(con, log=print) -> None:
    """The stored shows put in order before the page is written (no files here)."""
    from . import names
    from .db import apply_veto, clean_stored, dedupe_events, from_prices, merge_styles, misread_dates, new_years_nights, venue_hours
    fill_places(con)
    merge_styles(con)
    n = apply_veto(con)
    if n:
        log(f"  {n} eventos vetados (veto.txt)")
    clean_stored(con)
    n = venue_hours(con)
    if n:
        log(f"  {n} conciertos con la hora de la web de la sala, no la de apertura que da una guía")
    n = from_prices(con)
    if n:
        log(f"  {n} precios con «Desde»: hay entradas de varios precios")
    review.reapply(con)
    n = new_years_nights(con)
    if n:
        log(f"  {n} fiestas de Nochevieja pasadas del 1 de enero al 31 de diciembre")
    n = misread_dates(con)
    if n:
        log(f"  {n} conciertos con el día que da la misma cuenta en otros posts, no el leído en un cartel")
    names.apply(con)  # the bands' names, not their handles, before looking for the same show twice
    n = dedupe_events(con)
    if n:
        log(f"  {n} eventos duplicados juntados")
        review.reapply(con)  # joining takes the higher fit: what was hidden by hand came back (2026-12-24)


def build(con, log=print) -> None:
    from .db import fix_images, next_day, shown_row
    tidy(con, log)
    from . import styles
    n = styles.outvoted(con)
    if n:
        log(f"  {n} conciertos con el estilo de todas las demás fechas del grupo, no el que les puso una sola fuente")
    n = styles.apply(con)
    if n:
        log(f"  {n} conciertos con el estilo de otras fechas del grupo o ya preguntado")
    n = fix_images(con)
    if n:
        log(f"  {n} carteles cambiados por el de un post sobre ese concierto")
    since = (dt.date.today() - dt.timedelta(days=1)).isoformat()
    events, index = [], {}
    # fit 0 (tributes, what isn't a concert) is never shown: not shipped either (28% of the file)
    from . import subgenres, posters, tickets
    from .pages import poster, PAGE_DAYS_BACK
    from . import pages as _pages
    _pages._PUBLIC = None  # the posters on disk now
    n = posters.to_site(con, PAGE_DAYS_BACK)
    log(f"  carteles propios en la web: {n}")
    used = set()
    for r in con.execute("SELECT * FROM events WHERE date>=? AND COALESCE(fit, 1)>0 ORDER BY date, time", (since,)):
        r = shown_row(r)
        index[r["key"]] = len(events)
        sg = subgenres.of_event(r)
        used.update(sg)
        events.append({
            "k": r["key"].replace("|", "_"),  # stable id for a show's permalink (?e=)
            "d": r["date"], "t": r["time"], "ti": r["title"], "a": json.loads(r["artists"] or "[]"),
            "v": r["venue"], "c": r["city"], "p": r["province"], "g": json.loads(r["genres"] or "[]") or ["otros"],
            "pr": r["price"], "f": r["fit"], "de": r["description"], "im": poster(r["image_url"]),
            "s": [{"t": s["type"], "u": s["url"], "a": s.get("account")} for s in json.loads(r["sources"])],
            **({"sg": sg} if sg else {}),
            **({"tk": tk} if (tk := tickets.best(r["sources"], r["price"])) and r["date"] >= dt.date.today().isoformat() else {}),
            **({"fr": 1} if tk and tickets.is_free(r["price"]) else {"fr": 2} if tk and tickets.is_pass(tk) else {}),
            **({"nx": nx} if (nx := next_day(r)) else {}),  # it starts after midnight: the day it really is
        })
    from . import orgs
    directory = orgs.directory(con, since)
    orgs.snapshot(con, since)
    for o in directory:  # the organisation's events, as positions in `events` (shown when it's clicked)
        o["ev"] = [index[k] for k in o.pop("ek") if k in index]
    # an open show links its venue's page (owner, 2027-01-01): after the pages, since only then it's known which exist
    from . import pages
    H = pages.write(con, log)
    for key, i in index.items():
        if u := H.org_url(H.venue_of.get(key)):
            events[i]["vo"] = u.strip("/").removeprefix("org/")
    data = {"built": dt.datetime.now(ZoneInfo("Europe/Madrid")).isoformat(timespec="minutes"), "styles": STYLES,
            "sub": {k: subgenres.label(k) for k in sorted(used)}, "provinces": list(PROVINCES), "directory": directory,
            **({"bot": FOLLOW_BOT} if FOLLOW_BOT else {}), **({"gc": config.GOATCOUNTER} if config.GOATCOUNTER else {})}
    from . import follow
    SITE.mkdir(exist_ok=True)
    (SITE / "seguir.json").write_text(json.dumps(follow.site_file(), ensure_ascii=False))
    week = follow.week_file(con)
    (SITE / "seguir-7d.json").write_text(json.dumps(week, ensure_ascii=False, separators=(",", ":")))
    # and one file per province (its place in PROVINCES): the Worker reads only those of the search, since reading all
    # of Spain took ~9 of its 10 ms of CPU (owner, 2026-12-18: the first list sometimes came minutes late)
    (SITE / "seguir-7d").mkdir(exist_ok=True)
    for i, p in enumerate(follow.PROV):
        (SITE / "seguir-7d" / f"{i}.json").write_text(json.dumps([w for w in week if w["p"] == p], ensure_ascii=False,
                                                                  separators=(",", ":")))
    near_end = (dt.date.today() + dt.timedelta(days=NEAR_DAYS)).isoformat()
    cut = next((i for i, ev in enumerate(events) if ev["d"] > near_end), len(events))  # events are by date
    data["events"] = events[:cut]  # the directory's `ev` positions still index the whole list
    more = events[cut:]
    dated = lambda files: [f"{f}?v={data['built']}" for f in files]
    if more:
        data["more"] = dated(data_files("data-more", {"events": more}))
    near = dated(data_files("data", data))
    page = TEMPLATE.read_text().replace("<!--DATA-->", "<script>window.AGENDA=" + first_data(data, near) + ";</script>", 1)
    page = page.replace("</head>", count_tag() + "</head>", 1)
    if FOLLOW_BOT:  # in the first paint, so it doesn't push the list down when the script shows it (follow.py)
        page = page.replace('<a class="follow" id="follow" target="_blank" rel="noopener" hidden data-nosnippet></a>',
                            f'<a class="follow" id="follow" target="_blank" rel="noopener" data-nosnippet'
                            f' href="https://t.me/{FOLLOW_BOT}?start=t">Seguir esta búsqueda en Telegram ↗</a>', 1)
    (SITE / "index.html").write_text(page.replace("<!--STATIC-->", static_block(events)).replace(
        '"@type": "WebSite", ', f'"@type": "WebSite", "dateModified": "{dt.date.today().isoformat()}", ', 1))
    from . import network
    network.build(con, log)
    log(f"  web: {len(events)} eventos ({cut} en data.js), {len(directory)} organizaciones en el directorio")


def data_files(name: str, data: dict) -> list[str]:
    """Write a set of data as name.js, name-2.js…, each a JSON text of about PART_SIZE; returns their names (owner, 2026-12-26,
    PageSpeed's Total Blocking Time: one file of 3.6 MB kept a phone from answering while it was read)."""
    dump = lambda x: json.dumps(x, ensure_ascii=False, separators=(",", ":"))
    parts = [("", dump({k: v for k, v in data.items() if k not in ("events", "directory")}))]
    for k in ("events", "directory"):
        cur, size = [], 0
        for x in [*map(dump, data.get(k) or []), None]:
            if x is not None:
                cur.append(x); size += len(x)
            if cur and (x is None or size >= PART_SIZE):
                parts.append((k, f"[{','.join(cur)}]")); cur, size = [], 0
    if len(parts) > 1:  # the first file with the rest of the data and the first shows
        parts[:2] = [("", parts[0][1][:-1] + ("," if len(parts[0][1]) > 2 else "") + f'"{parts[1][0]}":{parts[1][1]}' + "}")]
    for old in SITE.glob(f"{name}-[0-9]*.js"):
        old.unlink()
    files = []
    for n, (k, t) in enumerate(parts, 1):
        t = t.replace("\\", "\\\\").replace("'", "\\'")
        files.append(f"{name}{f'-{n}' if n > 1 else ''}.js")
        (SITE / files[-1]).write_text(f"window.AGENDA_PART=['{k}','{t}'];\n")
    return files


def read_data(files: list[Path]) -> dict:
    """What the page gets from those files (tests)."""
    out: dict = {"events": [], "directory": []}
    for f in files:
        k, t = re.fullmatch(r"window\.AGENDA_PART=\['(\w*)','(.*)'\];\n", f.read_text(), re.S).groups()
        x = json.loads(re.sub(r"\\(.)", r"\1", t))
        for name, v in ({k: x} if k else x).items():
            out[name] = out[name] + v if name in ("events", "directory") else v
    return out


def first_data(data: dict, near: list[str]) -> str:
    """What the page brings inside (owner, 2026-12-25, PageSpeed on a phone: 4.7 s until the list, waiting for data.js): the
    first shows from today on, in the page's own order, so data.js only adds to them. Safe inside a <script>."""
    today = dt.date.today().isoformat()
    first = sorted((ev for ev in data["events"] if ev["d"] >= today),
                   key=lambda ev: (ev["d"], ("90" if ev.get("nx") else "") + (ev["t"] or "99")))[:FIRST_SHOWS]
    head = {**data, "directory": [], "events": first, "near": near}
    head.pop("more", None)
    return json.dumps(head, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")


def static_block(events: list[dict]) -> str:
    """Plain HTML inside the agenda's list: what crawlers and link previews that don't run JavaScript
    see. With JavaScript it is never shown: the page draws its own first shows (first_data)."""
    import html as H
    from .pages import day_short, slug, small_hours
    e = lambda s: H.escape(str(s or ""), quote=True)
    today = dt.date.today().isoformat()
    end = (dt.date.today() + dt.timedelta(days=STATIC_DAYS)).isoformat()
    picks = [ev for ev in events if today <= ev["d"] <= end and (ev["f"] or 0) >= 2][:STATIC_MAX]
    from .pages import long_date
    # Same markup as the page's own list (day sections, event rows), so the first paint looks like what
    # replaces it (owner, 2026-12-06: it showed as an unstyled list first). The heading and the date go
    # after the days, below the first screen.
    out, cur = ['<div class="static">'], None
    for ev in picks:
        if ev["d"] != cur:
            if cur:
                out.append('</div></section>')
            cur = ev["d"]
            day = day_short(cur)
            out.append(f'<section class="day"><h2><span class="dn" aria-hidden="true">{int(cur[8:])}</span>'
                       f'<span class="dt">{e(day[0].upper() + day[1:])}</span></h2><div class="evs">')
        where = " · ".join(x for x in (small_hours(ev.get("nx")), ev["v"], ev["c"] if ev["c"] != ev["v"] else None) if x)
        out.append(f'<article class="ev"><div class="time">{e(ev.get("t"))}</div><div><div class="title">'
                   f'<a href="e/{e(ev["k"])}">{e(ev["ti"] or ", ".join(ev["a"]))}</a></div>'
                   f'<div class="meta">{e(where)}</div></div></article>')
    if cur:
        out.append('</div></section>')
    out += ['<h2 class="sh">Próximos conciertos independientes y underground</h2>',
            f'<p>Actualizado el <time datetime="{today}">{long_date(dt.date.today())}</time>.</p>',
            *([f'<p>Filtra por provincia, estilo o grupo y recibe cada día en Telegram los conciertos nuevos de tu búsqueda, gratis y sin '
               f'registro, con el bot <a href="https://t.me/{FOLLOW_BOT}">@{FOLLOW_BOT}</a>.</p>'] if FOLLOW_BOT else [])]
    counts: dict[str, int] = {}
    for ev in events:
        if ev["d"] >= today and ev["p"]:
            counts[ev["p"]] = counts.get(ev["p"], 0) + 1
    out.append('<h2 class="sh">Conciertos por provincia</h2><p class="provs">' + " · ".join(
        f'<a href="{e(slug(p))}/">{e(p)}</a> ({n})' for p, n in sorted(counts.items(), key=lambda x: slug(x[0]))) + "</p></div>")
    return "\n".join(out)
