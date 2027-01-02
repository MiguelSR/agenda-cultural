"""Shows a few accounts announce, from the sheet the owner's Muse agent keeps (owner, 2027-01-02).

Muse (Meta's own assistant) looks twice a week at a short list of public accounts Meta's API doesn't read (personal ones) and
writes a row per show in a Google sheet published as CSV. Its address is a secret: MUSE_SHEET, or data/muse.txt here.
The sheet is somebody else's text: every row is checked with code before it counts, Claude only judges it (styles, fit)."""
from __future__ import annotations

import csv
import datetime as dt
import hashlib
import io
import json
import os
import re
import time
import urllib.request
from difflib import SequenceMatcher

from . import ig, llm, net
from .config import DATA, USER_AGENT_CC
from .db import _pkey, upsert_event
from .events import _clean

SHORTCODE = re.compile(r"instagram\.com/(?:[\w.]+/)?(?:p|reels?)/([\w-]{5,20})")
ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
BATCH = 40
MAX_NEW = 200        # rows taken in a day: a sheet gone wild doesn't fill the agenda
STALE_DAYS = 10      # without a new row: the owner is told (Muse stopped, or the sheet isn't published any more)


def posted(code: str) -> float:
    """When a post was published, which its shortcode carries: a made-up link gives an impossible day."""
    n = 0
    for c in code:
        n = n * 64 + ALPHABET.index(c)
    return ig.post_time(n)


def _address() -> str:
    f = DATA / "muse.txt"
    return os.environ.get("MUSE_SHEET", "").strip() or (f.read_text().strip() if f.exists() else "")


def fetch(url: str) -> list[dict]:
    text = net.urlopen(urllib.request.Request(url, headers={"User-Agent": USER_AGENT_CC}), timeout=60).read().decode("utf-8-sig")
    rows = list(csv.DictReader(io.StringIO(text)))
    if rows and not {"cuenta", "enlace", "fecha", "artistas"} <= set(rows[0]):
        raise ValueError("la hoja no tiene las columnas que esperábamos")
    return [{k: (v or "").strip() for k, v in r.items() if isinstance(k, str) and (v is None or isinstance(v, str))} for r in rows]


def check(con, r: dict, today: str) -> tuple[dict | None, str]:
    """(the row's facts, "") or (None, why it doesn't count)."""
    m = SHORTCODE.search(r["enlace"])
    if not m:
        return None, "sin enlace a la publicación"
    when = posted(m[1])
    if not time.time() - 400 * 86400 < when < time.time() + 3600:
        return None, "el enlace no es de una publicación reciente"
    user = r["cuenta"].lstrip("@").lower()
    a = con.execute("SELECT username, kind, city, province FROM accounts WHERE username=?", (user,)).fetchone()
    if not a:
        return None, f"no conocemos la cuenta @{user}"
    try:
        day = dt.date.fromisoformat(r["fecha"]).isoformat()
    except ValueError:
        return None, "sin fecha clara"
    if not today <= day <= (dt.date.fromisoformat(today) + dt.timedelta(days=500)).isoformat():
        return None, "ya pasó o es demasiado lejos"
    if not r["artistas"]:
        return None, "sin artistas"
    price = r.get("precio", "")
    return {"code": m[1], "account": user, "kind": a["kind"], "date": day, "time": r.get("hora", ""), "title": r["artistas"],
            "venue": r.get("sala", ""), "city": r.get("ciudad", ""), "price": "" if "confirmar" in price.lower() else price,
            "province": _province(con, r.get("ciudad", ""), a), "state": r.get("estado", "").lower()}, ""


def _province(con, city: str, a) -> str:
    """The venue's own; else the one of our shows in that town (a promoter's or a band's shows may be anywhere)."""
    if a["province"] and (a["kind"] == "venue" or city and city == a["city"]):
        return a["province"]
    got = con.execute("SELECT province FROM events WHERE city=? AND COALESCE(province, '')!='' GROUP BY province"
                      " ORDER BY COUNT(*) DESC LIMIT 1", (city,)).fetchone() if city else None
    return got[0] if got else ""


def known(con, f: dict):
    """The show we already have from that very post: that night at about that time or with the same performer; the day beside
    it only for the same performer after midnight. A month's programme is one post: its other nights are other shows."""
    d = dt.date.fromisoformat(f["date"])
    near = [(d + dt.timedelta(days=i)).isoformat() for i in (0, -1, 1)]
    for e in con.execute("SELECT * FROM events WHERE date IN (?,?,?) AND sources LIKE ? ORDER BY date!=?",
                         (*near, f"%/{f['code']}/%", f["date"])):
        same = _shares(f["title"], e)
        if e["date"] == f["date"] and (same or _minutes(f["time"]) is None or _minutes(e["time"]) is None
                                       or abs(_minutes(f["time"]) - _minutes(e["time"])) <= 90):
            return e
        late = [m for t in (f["time"], e["time"]) if (m := _minutes(t)) is not None and m < 360]
        if e["date"] != f["date"] and same and late:
            return e
    return None


def _minutes(t: str | None) -> int | None:
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", t or "")
    return int(m[1]) * 60 + int(m[2]) if m else None


def _shares(said: str, e) -> bool:
    """A performer of ours in the row's words, or spelt almost alike ('Rebel40' and 'Rebel4o', 'Mme' and 'Madame Claude')."""
    whole, parts = _pkey(said), [_pkey(p) for p in re.split(r",|\+|:| [ey] ", said)]
    for k in filter(None, map(_pkey, json.loads(e["artists"] or "[]"))):
        if len(k) >= 4 and k in whole or any(SequenceMatcher(None, k, p).ratio() >= 0.85 for p in parts if p):
            return True
    return False


def _announced(con, f: dict):
    """The show a row says changed or was cancelled: that account's, with a performer in common."""
    for e in con.execute("SELECT * FROM events WHERE date>=date('now','localtime') AND COALESCE(fit, 1)>0 AND sources LIKE ?"
                         " ORDER BY ABS(julianday(date)-julianday(?))", (f'%"{f["account"]}"%', f["date"])):
        if _shares(f["title"], e):
            return e
    return None


def _doubt(con, e, f: dict) -> None:
    from . import review
    review.ensure_schema(con)
    why = (f"Muse dice que @{f['account']} anuncia {'su cancelación' if f['state'].startswith('cancel') else 'un cambio'}:"
           f" {f['date']} {f['time']} {f['title']}, {f['venue']}, {f['city']}. Mirar https://www.instagram.com/p/{f['code']}/")
    con.execute("INSERT INTO review_log VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (time.time(), e["key"], "flag", None, None, None, None, "", why, "flag", e["title"]))


def _judge(facts: list[dict], today: str) -> dict:
    from .structured import PROMPT, SCHEMA
    data = [{"id": str(i), "title": f["title"], "date": f["date"], "place": f"{f['venue']}, {f['city']}", "text": ""}
            for i, f in enumerate(facts)]
    res = llm.ask(PROMPT.format(what="several venues and collectives in Spain", today=today,
                                data=json.dumps(data, ensure_ascii=False)), SCHEMA)
    return {x["id"]: x for x in res["items"]}


def update(con, log=print) -> int:
    """The daily step: the sheet's rows not seen before. What they say of a show we have isn't taken, but a change or a
    cancellation is a doubt for the daily session, which opens the post."""
    url = _address()
    if not url:
        log("  sin hoja de Muse")
        return 0
    con.execute("CREATE TABLE IF NOT EXISTS muse_rows (id TEXT PRIMARY KEY, at REAL, result TEXT)")
    con.execute("CREATE TABLE IF NOT EXISTS runs (name TEXT PRIMARY KEY, at REAL)")
    try:
        rows = fetch(url)
    except Exception as e:  # noqa: BLE001 - told without the address, which is a secret and the log is public
        log(f"  la hoja de Muse no se ha podido leer: {type(e).__name__}")
        _stale(con, None, log)
        return 0
    today, new, seen = dt.date.today().isoformat(), [], 0
    done = lambda i, what: con.execute("INSERT OR REPLACE INTO muse_rows VALUES (?,?,?)", (i, time.time(), what))
    for r in rows:
        i = hashlib.sha1("|".join(r.get(k, "") for k in ("enlace", "fecha", "hora", "artistas", "estado")).encode()).hexdigest()
        if con.execute("SELECT 1 FROM muse_rows WHERE id=?", (i,)).fetchone():
            continue
        seen += 1
        f, why = check(con, r, today)
        if not f or "confirmar" in f["state"]:
            done(i, why or "por confirmar")
            log(f"    · fuera: {r['fecha']} {r['artistas'][:60]} ({why or 'por confirmar'})")
        elif f["state"].startswith(("cambio", "cancel")) and (e := _announced(con, f)):
            _doubt(con, e, f)
            done(i, "duda")
        elif f["state"].startswith("cancel"):
            done(i, "cancelado, no lo teníamos")
        elif known(con, f):
            done(i, "ya lo teníamos")
        elif len(new) < MAX_NEW:
            new.append((i, f))
    con.commit()
    n = 0
    for k in range(0, len(new), BATCH):
        part = new[k:k + BATCH]
        got = _judge([f for _, f in part], today)
        for j, (i, f) in enumerate(part):
            x = got.get(str(j))
            if x is None:
                continue  # left out of the answer: another day
            ev = None if x["skip"] else _clean({**f, "artists": x["artists"], "genres": x["genres"], "fit": x["fit"],
                                                "subgenres": x.get("subgenres") or [], "description": x["description"],
                                                "title": f["title"] if ":" in f["title"] else " + ".join(x["artists"]) or f["title"]})
            if ev:
                ev = {c: v for c, v in ev.items() if c not in ("code", "account", "kind", "state")}
                upsert_event(con, ev, {"type": "ig", "url": f"https://www.instagram.com/p/{f['code']}/", "account": f["account"]})
                log(f"    {f['date']} {ev['title'][:70]} · {f['venue']}, {f['city']} (@{f['account']})")
                n += 1
            done(i, "nuevo" if ev else "no es un concierto")
        con.commit()
    log(f"  hoja de Muse: {len(rows)} filas, {seen} sin mirar antes → {n} conciertos nuevos")
    _stale(con, rows, log)
    return n


def _stale(con, rows: list[dict] | None, log=print) -> None:
    """Tells the owner, at most every STALE_DAYS, when no row has come in for that long or the sheet can't be read."""
    from . import telegram
    get = lambda name: (con.execute("SELECT at FROM runs WHERE name=?", (name,)).fetchone() or [0])[0]
    put = lambda name: con.execute("INSERT OR REPLACE INTO runs VALUES (?,?)", (name, time.time()))
    last = con.execute("SELECT MAX(at) FROM muse_rows").fetchone()[0] or get("muse_first")
    if not last:
        put("muse_first")  # counted from the first day
    elif time.time() - last > STALE_DAYS * 86400 and time.time() - get("muse_told") > STALE_DAYS * 86400:
        if telegram.notify(f"La hoja de Muse lleva {int((time.time() - last) / 86400)} días sin conciertos nuevos"
                           + ("" if rows else " y hoy no la he podido leer") + ". Pregúntale si sigue haciendo la revisión."):
            put("muse_told")
            log("  hoja de Muse parada: avisado")
    con.commit()
