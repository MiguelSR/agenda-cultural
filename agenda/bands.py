"""What a band without a style says of itself on Instagram (owner, 2026-12-23: "reclasificar leyendo el instagram del grupo").

~700 upcoming shows are just a small band's name: no text of ours says what it plays, and neither the web nor MusicBrainz
knows it. Its own account often does ("Rock'n'Oi! con mucho sarcasmo"). Meta's API is asked once per band, for the handle
its show's post names, else for its name written as a handle: a try, marked as such, because @florida isn't the band
Florida. Claude decides in styles.py whether it is that band. Personal accounts can't be read this way.
"""
from __future__ import annotations

import json
import re
import time
import unicodedata

from . import igapi
from .db import _key, _pkey

PER_DAY = 100         # shares Meta's 200 calls an hour with the reading of accounts
RETRY = 60 * 86400
PER_SHOW = 2          # the first names of a bill are enough for its style
_WORD = re.compile(r"(?<![\w.])@?([a-z0-9_][a-z0-9_.]{2,28}[a-z0-9_])(?![\w])")
_EXTRA = re.compile(r"(?:oficial|official|band|banda|music|musica|punk|rock|hc|metal|\d+)+")


def ensure(con) -> None:
    con.execute("CREATE TABLE IF NOT EXISTS band_info (band TEXT PRIMARY KEY, username TEXT, tried INTEGER, text TEXT, at REAL)")


def as_handle(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKD", name.lower()).encode("ascii", "ignore").decode())


def handle_in(band: str, texts: list[str]) -> str | None:
    """The handle a post gives the band: its name, or its name with 'oficial', 'band'… Meta's captions lack the @."""
    k = _key(band)
    if len(k) < 3:
        return None
    for u in (m for t in texts for m in _WORD.findall(t)):
        h = _key(u)
        marked = re.search(r"[._\d]", u) or any("@" + u in t for t in texts)
        if marked and (h == k or h.startswith(k) and _EXTRA.fullmatch(h[len(k):])):
            return u
    return None


def _posts(con, r) -> list[str]:
    out = []
    for s in json.loads(r["sources"] or "[]"):
        if m := re.search(r"instagram\.com/(?:p|reel|tv)/([^/]+)", s.get("url") or ""):
            p = con.execute("SELECT caption, mentions FROM posts WHERE shortcode=?", (m[1],)).fetchone()
            if p:
                out.append((p["caption"] or "").lower() + " " + " ".join("@" + u for u in json.loads(p["mentions"] or "[]")))
    return out


def summary(p, r) -> str:
    """The profile in a few lines, first the posts that name the show's place: they tell whether it is the same band."""
    places = [x.lower() for x in (r["venue"], r["city"], r["province"]) if x and len(x) > 3]
    caps = [" ".join((x["caption"] or "").split()) for x in p.posts]
    caps = sorted((c for c in caps if c), key=lambda c: not any(x in c.lower() for x in places))[:4]
    return " | ".join(x for x in (f"@{p.username} ({p.full_name})", " ".join((p.bio or "").split())[:200], *(c[:170] for c in caps)) if x)


def fill(con, shows: list, limit: int = PER_DAY, log=print) -> int:
    """Read the accounts of the bands of `shows` (upcoming, without a style): those a post names first, then soonest."""
    ensure(con)
    if not igapi.configured():
        return 0
    had = {b: (tried, at) for b, tried, at in con.execute("SELECT band, tried, at FROM band_info")}
    todo: dict[str, tuple] = {}
    for r in shows:
        texts = _posts(con, r)
        for a in json.loads(r["artists"] or "[]")[:PER_SHOW]:
            b, u = _pkey(a), handle_in(a, texts)
            tried = u is None
            u = u or as_handle(a)
            old = had.get(b)
            if len(u) < 4 or old and old[1] > time.time() - RETRY and (tried or not old[0]):
                continue  # asked already, unless a post gives now the handle that was only a try
            if b not in todo or todo[b][0] and not tried:
                todo[b] = (tried, u, r)
    n = found = 0
    for b, (tried, u, r) in sorted(todo.items(), key=lambda x: (x[1][0], x[1][2]["date"]))[:limit]:
        try:
            text = summary(igapi.fetch(u), r)
        except igapi.NotPro:
            text = ""
        except igapi.Unavailable as e:  # the hour is spent, no network: the rest another day
            log(f"  cuentas de grupos: {e}")
            break
        con.execute("INSERT OR REPLACE INTO band_info VALUES (?,?,?,?,?)", (b, u, int(tried), text, time.time()))
        con.commit()
        n, found = n + 1, found + bool(text)
    log(f"  cuentas de grupos: {n} preguntadas, {found} leídas, {len(todo) - n} por preguntar")
    return n


def of_show(con, r) -> list[dict]:
    """What was read of the show's bands, for Claude."""
    out = []
    for a in json.loads(r["artists"] or "[]")[:PER_SHOW]:
        x = con.execute("SELECT tried, text FROM band_info WHERE band=? AND text<>''", (_pkey(a),)).fetchone()
        if x:
            out.append({"band": a, "profile": x[1][:900], "handle": "only the band's name tried as a handle" if x[0] else "named in the show's post"})
    return out
