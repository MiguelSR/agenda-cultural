"""Event extraction with Claude: Instagram posts (caption, then poster if needed) and radar.squat.net."""
from __future__ import annotations

import datetime as dt
import json
import re
import time
import urllib.request

from . import db, llm, metrics
from .cc import event_key
from .config import IMG, PROVINCES, STYLES, USER_AGENT_CC
from .db import upsert_event

WEEKDAYS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]

EVENT = {
    "type": "object",
    "properties": {
        "post": {"type": "string"},
        "title": {"type": "string"},
        "artists": {"type": "array", "items": {"type": "string"}},
        "date": {"type": "string", "description": "YYYY-MM-DD"},
        "time": {"type": "string", "description": "HH:MM or ''"},
        "venue": {"type": "string"}, "city": {"type": "string"},
        "province": {"type": "string", "enum": [""] + list(PROVINCES)},
        "genres": {"type": "array", "items": {"type": "string", "enum": list(STYLES)}},
        "subgenres": {"type": "array", "items": {"type": "string"}},
        "price": {"type": "string"},
        "fit": {"type": "integer", "minimum": 0, "maximum": 3},
        "description": {"type": "string", "description": "Spanish, max 25 words"},
    },
    "required": ["post", "title", "artists", "date", "time", "venue", "city", "province", "genres",
                 "price", "fit", "description"],
}
SCHEMA = {
    "type": "object",
    "properties": {
        "events": {"type": "array", "items": EVENT},
        "needs_poster": {"type": "array", "items": {"type": "string"},
                         "description": "post ids announcing an event whose date/venue is only on the image"},
    },
    "required": ["events", "needs_poster"],
}

RULES = """Rules:
- Only real upcoming events open to the public (concerts, festivals, DJ sets, jams, theatre, film,
  exhibitions, talks with music/culture, flamenco shows...). Skip merch, recaps of past shows,
  "thank you" posts, band news without a date, recruitment, assemblies, political calls.
- A post can announce several events (a tour, a monthly calendar): output one item per date & place
  in Spain. Skip dates outside Spain.
- Resolve relative dates ("SÁBADO 28", "este viernes", "mañana") against the post date: the event is
  on or after the post date (within ~4 months). Never invent a date: if unknown, skip the event
  (or list the post in needs_poster when the image probably has it).
  When a weekday or "mañana" contradicts the written date, the date is a slip: "Mañana sábado 28.12.26" posted
  on 27 November is 28 November.
- 28 December is Spain's April Fools' Day (Santos Inocentes, "Sants Innocents", "inocentada"): skip a joke posted
  around that day, such as an act far too big for who announces it (Radiohead at a small town's festival).
- A night that starts after midnight has the date of the night it is announced for, with its real hour:
  "Nochevieja, apertura 01:00" is 31 December at 01:00, not 1 January.
- venue/city/province: use the account context when the post doesn't say (a venue's own posts are at
  that venue). province must be one of the allowed Spanish provinces.
- fit: 3 core underground (metal, hardcore, punk, DIY, CSA), 2 independent/niche (incl. flamenco,
  jazz, experimental, independent hip hop), 1 any other concert or DJ set, mainstream pop, urbana,
  reggaeton and trap included, 0 only tribute/cover bands and what isn't a concert (comedy, theatre,
  musicals, talks, workshops, themed disco/party nights with no named artist).
- genres: 1-3 of the keys. punk: also hardcore, emo, post-hardcore (named in subgenres); pop: mainstream pop; reggae: also ska, rocksteady, dub; latina: salsa, cumbia,
  bolero, son; clasica: classical, opera, choirs, orchestras; hiphop: also trap, reggaeton, urbana.
  otros only when you know the style and none fits; [] when you don't know it. What is played, not
  what the text calls an influence: a house DJ "con influencias de indie rock y hip-hop" is electronica.
- subgenres: the specific subgenres the text names or makes plain (grindcore, stoner, crust, black
  metal, techno, drum and bass, boom bap, free jazz…), lowercase, as people write them; [] if none.
  Don't guess them from band names you don't know.
- price like "10 €", "gratis", "socios", or ''. Tickets of several prices (by batches, types, zones): "Desde 10 €", the
  cheapest, even if sold out; only advance and door are given both, "10 € anticipada / 12 € taquilla". "gratis" only when it is free for everybody, all the time:
  a free pass or guest list for some hours ("FREE PASS de 22:30h a 23h") is "gratis de 22:30 a 23:00". artists: real performer names, not handles: turn
  "@wearenoviembre" into "Noviembre" when the post makes the name clear; otherwise the handle without @.
- title: the bill as people would say it ("Liturgy + Simón del Desierto"), not a description.
- description is read by the public: what the show is. Never how it was found or rated: nothing about the
  listing, poster, post or source, about missing data ("sin sala indicada"), or about fit ("fiesta de
  club, no de escena", "formato comercial"). Nor that tickets are on sale or where ("entradas a la venta", "Entradas en
  Dice"): any paid show has them. Plain facts, no filler. With nothing to say, ''.
- A festival announces its bill act by act, a post each: "primera confirmación", "segunda confirmación", "se suma al
  cartel", "también estarán", or just "Killdozer en Jerez este 16 de enero" with the festival's hashtag or signed by it
  (image_alt "Photo by ROCK AM SHERRY METAL FEST"). That is not a show of that act: it is the festival. Title "<Festival>:
  <act>" with its whole name, the same in every post ("Rock Am Sherry Metal Fest: Killdozer"), artists the act.
- artists are only who plays. The name of the night, party, cycle, festival or the crew/collective
  presenting it is not a performer when the post names a line-up ("PULL UP CREW — UK RAVE CULTURE …
  LINE UP: Looeegee, Arrítmico, O-Live"): title "Pull Up Crew: Looeegee + Arrítmico + O-Live",
  artists only the three. With no line-up named, the title alone, artists [].
- The name a band gives its own style or record is not a performer: "HORTZAK… un setlist digno de su desgarrador
  Basktard Rock" is Hortzak alone (Basktard Rock is what they call their music).
- A band's name can read like part of a sentence: keep it whole. "Construimos Escaleras en Granada para hacerte bailar" is
  the band Construimos Escaleras, never "Escaleras"; a ticket link or hashtag often spells it (…/construimos-escaleras-en-concierto).
- A date without a place of its own never takes the place of the date beside it: "28/01/27 19:30 h  30/01/27 19:00 h Motril
  (Granada) Liceo" is one show in Motril, on the 30th. Leave out the date that has no place.
- What the event is ("Concierto benéfico", "Espectáculo flamenco", "Fiesta de Nochevieja") is never an
  artist. Who does the warm-up or the DJ set before or after goes last, never before the main act.
- A club's own programme lists the crew of each night ("SAT 16 — CERTAIN @certainmusic …", "Sat 9 - @capricho_studio_club
  w/ @penelope__cz"): the venue is the club that posts it, never the crew, which goes in the title ("Certain: …").
- Collab posts: when image_alt says "Photo by X" and X is not the account, X wrote the post. If X is a
  band and the caption speaks in the first person ("tenemos una cita…", "tocamos…", "junto a @a y
  @b"), X plays too and is the headliner: put X first in title and artists, "junto a" names only the
  others. Example: account napalmitmorning, image_alt "Photo by TERMINAL VIOLENCE THRASH", caption
  "tenemos una cita… en la sala @salaplantabaja junto a @_razorbleed_ y @ekuasym" → title
  "Terminal Violence + Razorbleed + Ekuasym", artists ["Terminal Violence", "Razorbleed", "Ekuasym"].
  Alone too: when that caption names no act, the act is X, and an odd word in it isn't one. Example: account
  salaspectrum, image_alt "Photo by Yo Diablo", caption "volvemos a MERCY a darlo absolutamente todo en la
  @salaspectrum" → title "Yo Diablo", artists ["Yo Diablo"], never "Mercy".
- A bill that starts with "+" ("15/01 || MADRID @ Sala Nazca + MALDITA + PIT BEEF") lists only the
  support acts: the headliner is the act on tour, often named only on the poster (a booking agency
  announcing "2027 Tour Dates" without the band's name). Put the headliner first in title and artists.
  If the text doesn't name it, don't output those events: list the post in needs_poster.
- In a tour's list of dates laid out as "DATE | CITY | PLACE", the last column is the venue or festival,
  even when it starts with "+": "03 ABR | HUÉTOR-TÁJAR, GRANADA | +ESPÁRRAGO" is the band at the festival
  +Espárrago (title "+Espárrago: Hamlet", venue "+Espárrago"), not a support act called Espárrago.
"""

PRESENTS = """- Who presents a night doesn't play it: "DIMARTS 5 DE GENER - MARTELL ROVELLAT", with no act named and a poster that says
  "Martell Rovellat presenta: Mothgruth, Presión…", is title "Martell Rovellat presenta: Mothgruth + Presión", artists
  ["Mothgruth", "Presión"]. If the text names nobody but the organiser, list the post in needs_poster.
"""
RULES += PRESENTS

IG_PROMPT = """Extract events from these Instagram posts for a Spanish underground cultural agenda.
Today is {today}.

""" + RULES + """
Posts (JSON):
{data}
"""

POSTER_PROMPT = """These Instagram posts announce events but the details are on the poster image.
Read each image file with the Read tool (paths given) and extract the events. Today is {today}.

""" + RULES + """
Posts (JSON):
{data}
"""

RADAR_PROMPT = """Events from radar.squat.net (self-managed social centres in Spain). Keep only cultural
events (concerts, jams, DJ, festivals, theatre, film, exhibitions, presentations, cultural workshops);
skip assemblies, political talks, fundraising meals without a show, games, sports, classes. Use the
event id as "post". Today is {today}.

""" + RULES + """
Events (JSON):
{data}
"""


def _date_label(ts: float) -> str:
    d = dt.datetime.fromtimestamp(ts)
    return f"{d:%Y-%m-%d} ({WEEKDAYS[d.weekday()]})"


def _clean(ev: dict) -> dict | None:
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", ev.get("date") or ""):
        return None
    ev = {k: (v.strip() if isinstance(v, str) else v) for k, v in ev.items()}
    ev["time"] = ev["time"] if re.fullmatch(r"\d{1,2}:\d{2}", ev.get("time") or "") else None
    for k in ("venue", "city", "province", "price"):
        ev[k] = ev.get(k) or None
    ev["artists"] = [a.lstrip("@") for a in ev.get("artists") or [] if a.strip()]
    if re.search(r"\btribut|\btribute\b|\bversiones\b|cover band", f"{ev.get('title')} {ev.get('description')}", re.I):
        ev["fit"] = 0  # the owner doesn't want tributes; the model is inconsistent about it
    ev["key"] = event_key(ev["date"], ev["venue"] or ev["city"], (ev["artists"] or [ev["title"]])[0])
    return ev


def _save(con, items: list[dict], sources: dict[str, dict], images: dict[str, str]) -> int:
    n = 0
    for raw in items:
        ev = _clean(raw)
        src = sources.get(raw.get("post"))
        if ev is None or src is None:
            continue
        ev["image_url"] = images.get(raw["post"])
        upsert_event(con, ev, src)
        n += 1
    return n


def extract_ig(con, days: int = 60, batch: int = 8, log=print, until=None, every: float = 30) -> int:
    """Posts not yet processed, from relevant accounts (or seeds), posted in the last `days`. Batches of `batch` posts
    go to Claude llm.WORKERS at a time; the answers are stored here, in this thread.
    `until` (a threading.Event): the accounts are still being read (owner, 2026-12-22: "que empiece desde el primer
    momento"): it takes posts as they come, whole batches only (a call for one post costs nearly the same as for
    eight), and does the rest once the event is set. A batch that fails is tried once more at the end."""
    since = time.time() - days * 86400
    today = dt.date.today().isoformat()
    where = (" WHERE p.extracted=0 AND p.taken_at>=? AND (a.fit>=1 OR a.source='seed' OR " + db.SCENE_HOST + ")"
             " AND (COALESCE(a.country,'ES')='ES' OR a.country='' AND a.kind='promoter')")
    total = done = 0
    failed: set[str] = set()
    again = False
    names = organiser_names(con)
    waiting = con.execute("SELECT COUNT(*) FROM posts p JOIN accounts a USING(username)" + where, (since,)).fetchone()[0]
    size = batch * max(llm.WORKERS, 1) * 4
    while True:
        last = until is None or until.is_set()  # looked at before the posts: none stored in between is missed
        rows = con.execute("SELECT p.*, a.full_name, a.kind, a.province, a.city, a.note FROM posts p JOIN accounts a"
                           " USING(username)" + where + " ORDER BY p.taken_at DESC LIMIT ?",
                           (since, size + len(failed))).fetchall()
        rows = [r for r in rows if r["shortcode"] not in failed][:size]
        if not last:
            rows = rows[:len(rows) // batch * batch]
            if not rows:
                until.wait(every)
                continue
            waiting = done + con.execute("SELECT COUNT(*) FROM posts p JOIN accounts a USING(username)" + where,
                                         (since,)).fetchone()[0]
        elif not rows:
            if failed and not again:
                failed, again = set(), True
                continue
            return total
        batches = [rows[i:i + batch] for i in range(0, len(rows), batch)]
        for part, got in llm.each(lambda part: _ask_posts(part, today, names), batches):
            if isinstance(got, Exception):
                if until is None or again:
                    raise got
                log(f"  · {len(part)} posts para el final: {type(got).__name__}: {str(got)[:200]}")
                failed |= {r["shortcode"] for r in part}
                continue
            res, poster_res = got
            by = {r["shortcode"]: r for r in part}
            sources = {c: {"type": "ig", "url": f"https://www.instagram.com/p/{c}/", "account": r["username"]}
                       for c, r in by.items()}
            images = {c: r["image_url"] for c, r in by.items()}
            n = _save(con, res["events"], sources, images)
            if poster_res:
                n += _save(con, poster_res["events"], sources, images)
            con.executemany("UPDATE posts SET extracted=1 WHERE shortcode=?", [(c,) for c in by])
            con.commit()
            total += n
            done += len(part)
            metrics.progress(done, waiting)
            log(f"  {len(part)} posts → {n} eventos ({len(poster_res['events']) if poster_res else 0} de carteles)")


ORGANISERS = ("venue", "promoter", "collective", "festival")


def organiser_names(con) -> set[str]:
    """The names, as db._key, of the promoters and collectives we follow: see _only_organiser."""
    return {k for r in con.execute("SELECT username, full_name FROM accounts WHERE status='ok' AND fit>=2"
                                   " AND kind IN ('promoter','collective')") for x in r if x and len(k := db._key(x)) >= 4}


def _only_organiser(e: dict, names: set[str]) -> bool:
    """The show's one performer is an organiser we follow: probably who presents it, the bands being on the poster (owner,
    2026-12-27: 'Martell Rovellat' at Factoria de So, a promoter's night with four bands). Some are bands taken for promoters:
    for those the poster says the same again."""
    return len(e["artists"]) == 1 and db._key(e["artists"][0]) in names


_MONTH = (r"enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|octubre|noviembre|diciembre|gener|febrer|març|maig|juny|juliol"
          r"|agost|setembre|octubre|novembre|desembre|xaneiro|febreiro|maio|xuño|xullo|setembro|outubro|novembro|decembro")
_DAY = re.compile(rf"\b\d{{1,2}}(?:\s+de|\s+d['’])?\s*(?:{_MONTH})\b", re.I)
_BILL = re.compile(r"\bcartel(?:l|ón|azo)?\b|\bcartaz\b|\bkartela?\b|\bline[ -]?up\b", re.I)


def _missed_bill(r, today: str) -> bool:
    """A festival's post with a day, or any organiser's that also speaks of its bill, in next year's or this one's edition. When the
    text gives no show, the poster is read (owner, 2026-12-28: Trespa & Roll's '8 bandazas… el sábado 8 de mayo' gave nothing)."""
    text = db.plain_letters(r["caption"] or "")
    if r["kind"] not in ORGANISERS or not _DAY.search(text):
        return False
    return bool(_BILL.search(text)) or r["kind"] == "festival" and str(int(today[:4]) + 1) in text


def _ask_posts(rows, today, organisers: set[str] = frozenset()) -> tuple[dict, dict | None]:
    """Claude's reading of one batch of posts, and of the posters it asked for. No database here (a thread)."""
    data = [{"post": r["shortcode"], "account": r["username"], "account_name": r["full_name"],
             "account_kind": r["kind"], "account_place": ", ".join(x for x in (r["city"], r["province"]) if x),
             "posted": _date_label(r["taken_at"]), "caption": db.plain_letters(r["caption"])[:1800],
             "image_alt": db.plain_letters(r["alt"])} for r in rows]
    res = llm.ask(IG_PROMPT.format(today=today, data=json.dumps(data, ensure_ascii=False, indent=1)), SCHEMA)
    by = {r["shortcode"]: r for r in rows}
    # an organiser's post without a caption is its poster: read always, Claude asked for barely half (2026-12-24)
    asked = [c for c in res.get("needs_poster", []) if c in by] + [
        c for c, r in by.items() if r["kind"] in ORGANISERS and len((r["caption"] or "").strip()) < 15]
    gave = {e["post"] for e in res["events"] if e["artists"]}  # only the festival's name is no bill either
    missed = {c for c, r in by.items() if c not in gave and _missed_bill(r, today)}
    asked += sorted(missed)
    doubtful = [e for e in res["events"] if e["post"] in missed or e["post"] in by and _only_organiser(e, organisers)]
    poster = [by[c] for c in dict.fromkeys(asked + [e["post"] for e in doubtful])]
    seen = _ask_posters(poster, today) if poster else None
    read = {(e["post"], e["date"]) for e in (seen or {"events": []})["events"] if e["artists"]}
    # the poster's bill instead of the organiser's name, not beside it as another show
    res["events"] = [e for e in res["events"] if e not in doubtful or (e["post"], e["date"]) not in read]
    return res, seen


def _download(url: str, path) -> bool:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=60) as r:
            path.write_bytes(r.read())
        return True
    except Exception:
        return False


def _ask_posters(rows, today) -> dict | None:
    IMG.mkdir(parents=True, exist_ok=True)
    data = []
    for r in rows:
        p = IMG / f"{r['shortcode']}.jpg"
        if r["image_url"] and (p.exists() or _download(r["image_url"], p)):
            data.append({"post": r["shortcode"], "image_path": str(p), "account": r["username"],
                         "account_place": ", ".join(x for x in (r["city"], r["province"]) if x),
                         "posted": _date_label(r["taken_at"]), "caption": (r["caption"] or "")[:600]})
    if not data:
        return None
    return llm.ask(POSTER_PROMPT.format(today=today, data=json.dumps(data, ensure_ascii=False, indent=1)),
                   SCHEMA, images=True)


# --- radar.squat.net -------------------------------------------------------------------------

RADAR = "https://radar.squat.net/api/1.2/search/events.json"
RADAR_LIMIT = 500


def _radar_events() -> list[dict]:
    """Every upcoming activity in Spain, in one request (2026-12-19: until then one request per day for 21 days; the API
    without a date gives all upcoming ones, 64 that day, two months ahead)."""
    url = f"{RADAR}?facets%5Bcountry%5D%5B%5D=ES&limit={RADAR_LIMIT}"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT_CC})
    with urllib.request.urlopen(req, timeout=60) as r:
        got = json.load(r)
    res = got.get("result") or {}
    if (got.get("count") or 0) > len(res):
        print(f"  · radar: {got['count']} actividades, solo llegan {len(res)}")
    out = []
    for e in res.values():
        place = (e.get("offline") or [{}])[0]
        addr = place.get("address") or {}
        start = ((e.get("date_time") or [{}])[0]).get("time_start") or ""
        body = re.sub(r"<[^>]+>", " ", (e.get("body") or {}).get("value") or "")
        out.append({"post": e["uuid"], "title": e.get("title"), "start": start[:16],
                    "place": addr.get("name_line") or place.get("title"), "city": addr.get("locality"),
                    "price": e.get("price"), "text": re.sub(r"\s+", " ", body)[:700], "url": e.get("url")})
    return out


def update_radar(con, log=print) -> int:
    today = dt.date.today()
    seen = {r[0] for r in con.execute("SELECT url FROM radar_seen")} if _radar_table(con) else set()
    try:
        items = [x for x in _radar_events() if x["url"] not in seen and x["start"][:10] >= today.isoformat()]
    except Exception as e:
        log(f"  ✗ radar: {e}")
        return 0
    uniq = {x["post"]: x for x in items}
    items = list(uniq.values())
    total = 0
    for k in range(0, len(items), 15):
        chunk = items[k:k + 15]
        data = [{kk: v for kk, v in x.items() if kk != "url"} for x in chunk]
        res = llm.ask(RADAR_PROMPT.format(today=today.isoformat(), data=json.dumps(data, ensure_ascii=False, indent=1)),
                      SCHEMA)
        sources = {x["post"]: {"type": "radar", "url": x["url"], "account": x["place"]} for x in chunk}
        total += _save(con, res["events"], sources, {})
        con.executemany("INSERT OR IGNORE INTO radar_seen VALUES (?)", [(x["url"],) for x in chunk])
        con.commit()
    log(f"  radar.squat.net: {len(items)} actividades nuevas → {total} eventos culturales")
    return total


def _radar_table(con) -> bool:
    con.execute("CREATE TABLE IF NOT EXISTS radar_seen (url TEXT PRIMARY KEY)")
    return True
