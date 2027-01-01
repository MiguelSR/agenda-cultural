"""Performers' real names for their Instagram handles (owner, 2026-12-22: '@los_putos_oddballs' was shown as
"Los Putos Oddballs"; the band is The Oddballs. "De nuevo has usado un handle").

A post names its bands as handles, and turning one into words (db.shown_name) gives a name nobody uses. Here Meta's API
is asked, once per handle, for the name the account gives itself ('Los Oddballs'); and if another source of ours
(a venue's website, a listing) names that same band, its spelling is the one used ('The Oddballs'). The account's name is
taken only if it has something of the handle in it: '@carcoma_lfo' calls itself 'Pablo Barros', its owner.
"""
from __future__ import annotations

import json
import re
import time
import unicodedata
from collections import Counter
from difflib import SequenceMatcher

from . import igapi
from .db import _key, _pkey

PER_DAY = 60          # shares Meta's 200 calls an hour with the reading of accounts
RETRY = 120 * 86400
# Meta's API gives captions without the @: '… nuestros amados los_putos_oddballs .'
BARE = re.compile(r"(?<![\w./@-])(?=[a-z0-9._]*[._][a-z0-9_])[a-z0-9_][a-z0-9._]*[a-z0-9_](?![\w/-])")
_TAIL = re.compile(r"\s+(?:oficial|official|band|banda|music|musica|música)\s*$", re.I)


# what a band adds to its name when the handle is taken: 'doctrinapunk', 'shinovaoficial', 'sidecarsrock', 'nul.punk',
# or a sound file's ending: 'fiasco.wav'
_ADDED = re.compile(r"^(.{3,}?)(?:[._]?(?:punk|hardcore|hc|hxc|metal|rock|band|banda|oficial|official|music|musica)"
                    r"|[._](?:wav|mp3|flac))$", re.I)


def handle_like(a: str) -> bool:
    return bool(re.fullmatch(r"@?[a-z0-9._]+", a)) and (bool(re.search(r"[._@\d]", a)) or len(a) > 8)


def clean(name: str | None) -> str:
    """'𝖜𝖎𝖙𝖍𝖗𝖊𝖉𝖉' → 'withredd'; 'Turboanx 🔥 | noise rock' → 'Turboanx'."""
    s = unicodedata.normalize("NFKC", name or "").replace("\ufe0f", "")
    if sum(unicodedata.category(ch) == "Mn" for ch in s) >= 3:  # letters buried in marks: 'p̱͓e̡͇n̸c͙a͜'
        s = "".join(ch for ch in unicodedata.normalize("NFD", s) if unicodedata.category(ch) != "Mn")
    if len((first := re.split(r"\s+[\u2600-\u27bf\U0001f000-\U0001faff]+\s+", s.strip())[0]).strip()) >= 3:
        s = first  # 'Demuja ♻ Dubmuja': two projects of one account, the first is it
    s = re.split(r"\s*[|•·/(\[]|\s+[-–—]\s+", s.strip())[0]
    s = "".join(ch for ch in s if not (ord(ch) > 0x7f and unicodedata.category(ch) in ("Ps", "Pe")) and unicodedata.category(ch) not in ("So", "Cs", "Co", "Cn", "Cf", "Sk"))
    s = _TAIL.sub("", " ".join(s.split())).strip(" .,:;-_")
    return " ".join(w.capitalize() for w in s.split()) if s.islower() and " " in s else s  # 'luna orleans'


def of_handle(name: str, handle: str) -> bool:
    """Is this the band's name, or its owner's? It shares a word with the handle, or is nearly the same."""
    h, k = _key(handle), _key(name)
    if len(k) < 3:
        return False
    return any(len(_key(w)) >= 4 and _key(w) in h for w in name.split()) or SequenceMatcher(None, h, k).ratio() >= 0.8


def handle_of(a: str, said: dict) -> str | None:
    """The post's handle behind a performer, also when Claude tidied its letters: 'Helen Helen Yeehaw' came from
    @helenhelenyeeehaw, with three e's (owner, 2027-01-01)."""
    k = _key(a)
    if k in said or len(k) <= 8:
        return said.get(k)
    near = max(said, key=lambda h: SequenceMatcher(None, h, k).ratio(), default="")
    return said[near] if SequenceMatcher(None, near, k).ratio() >= 0.93 else None


def ensure(con) -> None:
    con.execute("CREATE TABLE IF NOT EXISTS handle_names (username TEXT PRIMARY KEY, name TEXT, at REAL)")


def _shows(con):
    """Upcoming shows with an Instagram post: (row, performers, {key of a mentioned handle: handle})."""
    codes = re.compile(r"instagram\.com/(?:p|reel|tv)/([A-Za-z0-9_-]+)")
    for r in con.execute("SELECT key, title, artists, venue, province, sources FROM events WHERE date>=date('now')"
                         " AND COALESCE(fit, 1)>0 AND sources LIKE '%\"ig\"%' ORDER BY date").fetchall():
        said = {}
        for s in json.loads(r["sources"] or "[]"):
            if s.get("type") == "ig" and (m := codes.search(s.get("url") or "")):
                p = con.execute("SELECT mentions, caption FROM posts WHERE shortcode=?", (m[1],)).fetchone()
                said |= {_key(u): u for u in json.loads(p["mentions"] or "[]") + BARE.findall(p["caption"] or "")} if p else {}
        yield r, json.loads(r["artists"] or "[]"), said


def fill(con, limit: int = PER_DAY, log=print) -> int:
    """Ask Meta for the name of the handles that perform soon, soonest first: those shown as handles, and those
    that only Instagram names (nothing else would tell the right one)."""
    ensure(con)
    if not igapi.configured():
        return 0
    asked = {r[0] for r in con.execute("SELECT username FROM handle_names WHERE at>?", (time.time() - RETRY,))}
    todo = []
    for r, arts, said in _shows(con):
        only_ig = all(s.get("type") == "ig" for s in json.loads(r["sources"]))
        for a in arts:
            u = handle_of(a, said) or (a.lstrip("@") if handle_like(a) else None)
            if u and u not in asked and (only_ig or handle_like(a)):
                asked.add(u)
                todo.append(u)
    n = 0
    for u in todo[:limit]:
        try:
            name = igapi.name(u)
        except igapi.NotPro:
            name = None
        except igapi.Unavailable as e:  # the hour is spent, no network: the rest another day
            log(f"  nombres de grupos: {e}")
            break
        con.execute("INSERT OR REPLACE INTO handle_names VALUES (?,?,?)", (u, name, time.time()))
        con.commit()
        n += 1
    log(f"  nombres de grupos: {n} cuentas preguntadas, {max(0, len(todo) - n)} por preguntar")
    return n


def personal(con) -> list[str]:
    """Performers whose account is a personal one, which Meta's API can't read, soonest first: the Mac's lane asks their
    page for the name (home.py; owner, 2026-12-23: @desarrollos.esmeralda is Esmeralda, its account says so)."""
    left = {_key(r[0]): r[0] for r in con.execute("SELECT username FROM handle_names WHERE name IS NULL")}
    out = []
    for r, arts, said in _shows(con):
        for a in arts:
            if u := left.pop(_key(handle_of(a, said) or a), None):
                out.append(u)
    return out


def store(con, username: str, name: str | None, at: float) -> None:
    """What the account's page said; '' when there was no name to read (missing, private): not asked again for now."""
    ensure(con)
    con.execute("INSERT OR REPLACE INTO handle_names VALUES (?,?,?)", (username, name or "", at))


def only_handle(a: str, handle: str, name: str) -> bool:
    """The performer is just the handle written as words ('Laurine Slowlife', laurine_slowlife), so the name its account
    gives ('Laurine') is the better one; not when it only lacks a 'Band' (`clean` takes it away)."""
    parts = [_key(w) for w in re.split(r"[._]+", handle) if w]
    words = [_key(w) for w in a.split()]
    less = " ".join(w for w in a.split() if _key(w) not in {_key(x) for x in name.split()})
    return len(parts) > 1 and words == parts and not _TAIL.fullmatch(" " + less)


def _known(con) -> dict[str, str]:
    """How other sources (not Instagram) spell each performer: {_pkey: the most used spelling}."""
    seen: dict[str, Counter] = {}
    for r in con.execute("SELECT artists FROM events WHERE sources LIKE '%\"web\"%' OR sources LIKE '%\"cc\"%'"):
        for a in json.loads(r["artists"] or "[]"):
            if not handle_like(a):
                seen.setdefault(_pkey(a), Counter())[a] += 1
    return {k: max(v, key=lambda a: (v[a], a != a.upper(), a)) for k, v in seen.items()}


def _elsewhere(con) -> dict[str, list]:
    """Every performer as our shows spell it: {_pkey: [(spelling, province)]}."""
    seen: dict[str, list] = {}
    for r in con.execute("SELECT artists, province FROM events WHERE COALESCE(fit, 1)>0"):
        for a in json.loads(r["artists"] or "[]"):
            seen.setdefault(_pkey(a), []).append((a, r["province"]))
    return seen


def without_added(a: str, province: str | None, said: dict, seen: dict) -> str | None:
    """'Doctrinapunk' → 'Doctrina' (owner, 2026-12-23): the handle is the name plus 'punk', and another show of ours has the
    band by its name. Written like a name it must be a handle of the post and the band one of the same province:
    Peter Punk isn't Peter."""
    m = _ADDED.match(a.lstrip("@")) if " " not in a else None
    had = seen.get(_pkey(m[1]), []) if m else []
    if a != a.lower():
        had = [x for x in had if province and x[1] == province] if _key(a) in said else []
    n = Counter(x for x, _ in had if not (x == x.lower() and handle_like(x)))
    return max(n, key=lambda x: (x != x.upper(), n[x], x)) if n else None


def _counts(con) -> dict[str, list]:
    """In how many shows each performer is, and in how many of them somebody besides Instagram says so."""
    seen: dict[str, list] = {}
    for r in con.execute("SELECT artists, sources FROM events WHERE COALESCE(fit, 1)>0"):
        other = any(s.get("type") != "ig" for s in json.loads(r["sources"] or "[]"))
        for k in {_pkey(a) for a in json.loads(r["artists"] or "[]")}:
            n = seen.setdefault(k, [0, 0])
            n[0] += 1
            n[1] += other
    return seen


def known_start(a: str, said: dict, counts: dict, seen: dict) -> str | None:
    """'Helen Helen Yeehaw' → 'Helen Helen' (owner, 2027-01-01): the name is a handle of the post that no other source uses,
    and it begins with a band of ours, of two words or more, found in three shows at least and in more than the long one."""
    words, mine = a.split(), counts.get(_pkey(a), [0, 0])
    if len(words) < 3 or mine[1] or not handle_of(a, said):
        return None
    for i in range(len(words) - 1, 1, -1):
        k = _pkey(" ".join(words[:i]))
        if len(k) >= 8 and counts.get(k, [0])[0] >= max(3, mine[0] + 1):
            n = Counter(x for x, _ in seen[k])
            return max(n, key=lambda x: (x != x.upper(), n[x], x))
    return None


def apply(con) -> int:
    """Put the real names in the shows' bills and titles, and an organisation's name where its handle is the venue
    ('core.disco' → 'Sala Core'). Run by each build: a source read again brings the handle back."""
    ensure(con)
    names = {_key(u): (u, clean(n)) for u, n in con.execute("SELECT username, name FROM handle_names WHERE name<>''")}
    handles = {k: u for k, (u, _) in names.items()}
    names = {k: n for k, (u, n) in names.items() if of_handle(n, u)}
    known = _known(con) if names else {}
    seen, counts = _elsewhere(con), _counts(con)
    venues = {r["username"]: r["name"] for r in con.execute(
        "SELECT a.username, o.name FROM accounts a JOIN orgs o ON o.id=a.org_id WHERE o.kind='venue'")}
    n = 0
    for r, arts, said in _shows(con):
        new, short = [], {}  # short: what each changed name became
        prov = r["province"]
        for a in arts:
            k, b = _key(handle_of(a, said) or a), a
            if s := without_added(a, prov, said, seen) or known_start(a, said, counts, seen):
                b = s
            elif k in names and (k in said or handle_like(a)):
                b = known.get(_pkey(names[k]), names[k])
                # a name that already reads well isn't changed for a longer or merely restyled one
                if not handle_like(a) and (_pkey(b) == _pkey(a) or len(b.split()) > len(a.split())):
                    b = a
                # nor for another name: Marcelo Criminal's account says 'marcelo garcía', Elena Setién's 'Setien Elena'
                # (2026-12-28). Only another source's spelling, or a part of the handle written as words, is better
                elif not handle_like(a) and _pkey(b) not in known and _pkey(b) not in _key(a):
                    b = a
                elif _key(b) * 2 == _key(handles[k]):  # @pablopablo is pablopablo, not 'Pablo'
                    b = a
                # nor for a part of it that no other source uses ('Laurine Slowlife' → 'Laurine')
                elif not handle_like(a) and _pkey(b) in _key(a) and _pkey(b) not in known \
                        and not only_handle(a, handles[k], b):
                    b = a
            if b != a:
                short[a] = b
            if all(_pkey(b) != _pkey(x) for x in new):
                new.append(b)
        title, bill = r["title"] or "", " + ".join(arts)
        if new != arts:
            if bill and title.endswith(bill):
                title = title[:-len(bill)] + " + ".join(new)
            else:
                for a in arts:
                    title = title.replace(a, short.get(a, a))
        venue = r["venue"]
        if venue and handle_like(venue) and re.search(r"[._@]", venue):
            venue = venues.get(venue.lstrip("@"), venue)
        if new != arts or venue != r["venue"]:
            con.execute("UPDATE events SET artists=?, title=?, venue=?, updated_at=? WHERE key=?",
                        (json.dumps(new, ensure_ascii=False), title, venue, time.time(), r["key"]))
            n += 1
    con.commit()
    return n
