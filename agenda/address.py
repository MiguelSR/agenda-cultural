"""Where a venue is: street and number (owner, 2027-01-02: "mejoremos las fichas de las salas"; people look for a venue by its
name in Google, and what they want is where it is and what is on).

Code only, from what we already keep: its Instagram bio, its own website's pages, its posts' captions. A caption may give
another place's address, so there it has to be repeated; and a town named beside it must be the venue's.
"""
from __future__ import annotations

import html
import http.client
import json
import re
import time
import urllib.error
from collections import Counter
from urllib.parse import urlsplit

from .db import _key, plain_letters

_WAY = (r"(?:c/|c\.\s?/|c\.(?=\s?[A-ZÁÉÍÓÚÑ])|calle|carrer|cl\.|avda\.?|avd\.?|av\.|avenida|avinguda|avgda\.?|plaza|plaça|pza\.?|pl\.|praza|pº|paseo|passeig|"
        r"pg\.|r[úu]a|ronda|camino|cam[íi]|ctra\.?|carretera|traves[íi]a|trv\.?|pasaje|passatge|callej[óo]n|cuesta|costanilla|"
        r"pol[íi]gono|pol\. ?ind\.?|alameda|corredera|glorieta|rambla|muelle|moll|cam\.)")
_NAME = r"[^\n,;|·•()\[\]{}<>!?¡¿#@📍🕒⏰🎟📲☎📞➡👇🔗✉🎶🎸:=*/\d]{2,45}?"
_NUM = r"(?:\bn[oº°.]{1,2}\s?|\bn[úu]m(?:ero)?\.?\s?|,\s?)*(s/n\b|\d{1,4}(?!\d|[.,:]\d|[h€%]|\s?(?:h\b|€|euros?|años|de (?:ener|febr|marz|abri|may|juni|juli|agos|sept|octu|novi|dici)))(?:\s?(?:bis|dup))?(?:\s?-\s?\d{1,4})?)"
STREET = re.compile(rf"(?<![\w@./])({_WAY})(?<=[/.\s\w])(?:(?<=[/.º])\s*|\s+)({_NAME})[\s,]*{_NUM}", re.I)
# Basque: 'Ferrerias kalea 27', 'Nafarroa etorbidea, 5'
KALEA = re.compile(rf"(?<!\w)([A-ZÁÉÍÓÚÑ][\w.'-]+(?: [A-ZÁÉÍÓÚÑ][\w.'-]+){{0,3}} (?:kalea|k\.|etorbidea|plaza|hiribidea|bidea|industrialdea))[\s,]*{_NUM}")
# after the pin there may be no 'calle': '📍Montero Calvo, 2'
PIN = re.compile(rf"📍\s*(?:sala |bar |pub )?([A-ZÁÉÍÓÚÑ]{_NAME})[\s,]+{_NUM}")
SAY = {"c/": "C/", "c./": "C/", "c.": "C/", "cl.": "C/", "calle": "C/", "avda": "Avda.", "avd": "Avda.", "av.": "Avda.", "avenida": "Avda.",
       "pza": "Plaza", "pl.": "Plaza", "pº": "Paseo", "pg.": "Passeig", "ctra": "Ctra.", "carretera": "Ctra.", "avgda": "Avinguda"}


SMALL = {"de", "del", "la", "las", "los", "el", "y", "i", "d'en", "dels", "les", "da", "do", "das", "e", "en"}
YEAR = re.compile(r"(?:19|20)\d\d")
# a sentence, not a street: 'plaza para el concierto del 5'
STOP = re.compile(r"\b(?:con|por|para|que|se|es|no|un|una|al|a las|desde|hasta|este|nos|viernes|s[áa]bado|domingo|jueves|cada|entrada|entradas|conciertos?|autob[uú]s\w*|metro|sala|aforo|edici[óo]n|planta|libre)\b", re.I)


def _tidy(way: str, name: str, num: str) -> str | None:
    way = re.sub(r"\s", "", way.lower()) if "/" in way else way.lower()
    way = SAY.get(way) or SAY.get(way.rstrip(".")) or way.capitalize()
    name = re.sub(r"\s+", " ", name).strip(" .-–'\"")
    if (two := re.fullmatch(r"(\d+)\s?-\s?(\d+)", num)) and not 0 < int(two[2]) - int(two[1]) <= 20:  # '9-28005', '19-952 24…': a postal code, a telephone
        num = two[1]
    if way == "C/" and re.match(r"(?:costanilla|cuesta|plaza|paseo|avenida)\b|.* kalea$", name, re.I):  # 'Calle Costanilla de los Ángeles'
        way = ""
    name = re.sub(r" n$", "", name, flags=re.I)  # 'Juan de Austria N 33'
    words = name.split()
    if (not re.search(r"[^\W\d_]{3}", name) or len(words) > 7 or re.search(r"\w{4}\. \w|[^\w\s.,'’´`ºª·&-]", name)
            or len(words[0]) == 1 and words[0].islower() or YEAR.fullmatch(num) or STOP.search(name)):
        return None
    words = [w if w.lower() in SMALL else w.capitalize() if name.isupper() else w[:1].upper() + w[1:] for w in words]
    words = [w.lower() if w.lower() in SMALL or w.lower() == "dos" and way == "Rúa" else w for w in words]  # not 'C/ Dos de Mayo'
    name = " ".join(words)
    return f"{way} {name}".strip() + f", {re.sub(r'\s', '', num).lower()}"


def find(text: str | None, pin: bool = True) -> list[str]:
    """Every street and number in a text."""
    text = plain_letters(text or "")
    out = [a for m in STREET.finditer(text) if (a := _tidy(*m.groups()))]
    out += [f"{re.sub(r'\s+', ' ', m[1])}, {m[2]}" for m in KALEA.finditer(text)]
    if pin and not out:
        out = [a.split(" ", 1)[1] for m in PIN.finditer(text) if (a := _tidy("x", m[1], m[2]))]
    return out


def _same(a: str) -> str:
    """One address, spelt otherwise: 'C/ de Barceló, 11' and 'C/ Barceló, 11'."""
    return _key(re.sub(r"\b(?:de|del|d|la|las|los|el|en|C/|Avda\.|Plaza|Paseo|Ctra\.)\b|C/", " ", a))


def _most(found: list[str], least: int, share: float = .5) -> str | None:
    c = Counter(_same(a) for a in found)
    if not c:
        return None
    k, n = c.most_common(1)[0]
    return Counter(a for a in found if _same(a) == k).most_common(1)[0][0] if n >= least and n >= share * len(found) else None


def of_venue(bios: list[str], pages: list[str], captions: list[str]) -> tuple[str, str] | None:
    """(address, where it was read)."""
    for bio in bios:
        if (a := find(bio)) and len({_same(x) for x in a}) == 1:
            return a[0], "bio"
    # its website's footer is on every page; an address on two pages of many may be another place's (Apolo)
    for src, texts, least in (("web", pages, max(2, len(pages) // 5)), ("posts", captions, 3)):
        # one vote a text: a footer repeats it
        if a := _most([x for t in texts for x in dict.fromkeys(find(t, pin=False))], least):
            return a, src
    return None


LD = re.compile(r'"streetAddress"\s*:\s*"((?:[^"\\]|\\.){5,90})"')
PAGES = ("/", "/contacto/", "/contacte/", "/contact/")  # not the legal notice: that is the company's (Villanos, Madrid, in Valencia)


def read_site(url: str, name: str) -> tuple[str, str] | None:
    """(address, the page that says it) on a venue's own website: what it tells search engines, else its front or contact page.
    The site must name it: Jazzville's was that of Madrid en Vivo, an association with an office of its own."""
    from .venues import fetch
    p = urlsplit(url if "://" in url else "https://" + url)
    for path in PAGES:
        try:
            got = fetch(f"{p.scheme}://{p.netloc}{path}")
        except (OSError, ValueError, http.client.HTTPException) as err:
            if isinstance(err, urllib.error.HTTPError):  # that page isn't there
                continue
            return None  # no answer: not a minute more for each page
        if not got:
            continue
        body = got[0]
        title = re.search(r"<title[^>]*>(.*?)</title>", body, re.S | re.I)
        own = _key((urlsplit(got[1]).hostname or "") + html.unescape(title[1] if title else ""))
        if not any(len(w) > 2 and _key(w) in own for w in re.findall(r"\w+", name) if _key(w) not in ("sala", "club", "bar", "the", "live", "cafe", "espacio")):
            return None
        told = []
        for m in LD.finditer(body):
            try:
                told += find(html.unescape(json.loads(f'"{m[1]}"')))[:1]
            except ValueError:
                pass
        text = html.unescape(re.sub(r"<(script|style)\b.*?</\1>", " ", body, flags=re.S | re.I))
        text = re.sub(r"<(?:br|/?p|/?div|/?li|/?h\d|/?td|/?span|/?a)\b[^>]*>", "\n", text, flags=re.I)
        for found in (told, find(re.sub(r"<[^>]+>", " ", text), pin=False)):
            if found and len({_same(a) for a in found}) == 1:  # several: an agenda of other places, or its list of rooms
                return found[0], got[1]
    return None


def ensure_schema(con) -> None:
    con.execute("CREATE TABLE IF NOT EXISTS addresses (org_id INTEGER PRIMARY KEY, address TEXT, src TEXT, at REAL)")
    con.execute("CREATE TABLE IF NOT EXISTS source_text (url TEXT PRIMARY KEY, text TEXT, at REAL)")
    con.execute("CREATE TABLE IF NOT EXISTS address_asked (org_id INTEGER PRIMARY KEY, at REAL)")


def update(con, limit: int = 40, log=print) -> int:
    """Every venue's address; one given by hand (src 'hand') stays. Then the websites of `limit` of those without one, each
    asked once in 60 days, the ones with most shows ahead first."""
    from concurrent.futures import ThreadPoolExecutor
    ensure_schema(con)
    host = lambda u: (urlsplit(u or "").hostname or "").removeprefix("www.")
    venues = {o["id"]: o["name"] for o in con.execute("SELECT id, name FROM orgs WHERE kind='venue' AND fit>=2")}
    bios, captions, pages, acc, site = {}, {}, {}, {}, {}
    for a in con.execute("SELECT username, bio, org_id FROM accounts WHERE org_id IS NOT NULL"):
        if a["org_id"] in venues:
            acc[a["username"]] = a["org_id"]
            bios.setdefault(a["org_id"], []).append(a["bio"] or "")
    for p in con.execute("SELECT username, caption FROM posts WHERE caption IS NOT NULL"):
        if p["username"] in acc:
            captions.setdefault(acc[p["username"]], []).append(p["caption"])
    for c in con.execute("SELECT org_id, value FROM channels WHERE type='web'"):
        if c["org_id"] in venues:
            site[c["org_id"]] = c["value"]
    by_host = {host(u): i for i, u in site.items()}
    for s in con.execute("SELECT url, text FROM source_text"):
        if (i := by_host.get(host(s["url"]))) is not None:
            pages.setdefault(i, []).append(s["text"] or "")
    have = {r["org_id"]: (r["address"], r["src"]) for r in con.execute("SELECT * FROM addresses")}
    new = {}
    for i in venues:
        if have.get(i, ("", ""))[1] != "hand" and (got := of_venue(bios.get(i, []), pages.get(i, []), captions.get(i, []))):
            new[i] = got
    asked = {r[0] for r in con.execute("SELECT org_id FROM address_asked WHERE at>?", (time.time() - 60 * 86400,))}
    up = Counter(r[0] for r in con.execute("SELECT oe.org_id FROM org_events oe JOIN events e ON e.key=oe.event_key"
                                           " WHERE oe.role='venue' AND e.date>=date('now') AND e.fit>0"))
    todo = sorted((i for i in site if i not in new and i not in have and i not in asked), key=lambda i: -up[i])[:limit]
    con.commit()
    with ThreadPoolExecutor(8) as pool:
        read = list(pool.map(lambda i: read_site(site[i], venues[i]), todo))  # all read before the first write: the other lanes write too
    for i, got in zip(todo, read):
        con.execute("INSERT OR REPLACE INTO address_asked VALUES (?, ?)", (i, time.time()))
        if got:
            new[i] = got
            log(f"  · {venues[i]}: {got[0]} ({got[1]})")
    for i, (a, src) in new.items():
        if have.get(i) != (a, src):
            con.execute("INSERT OR REPLACE INTO addresses VALUES (?,?,?,?)", (i, a, src, time.time()))
    con.commit()
    total = con.execute("SELECT COUNT(*) FROM addresses WHERE address!=''").fetchone()[0]
    log(f"  direcciones: {total} de {len(venues)} salas ({len(todo)} webs preguntadas)")
    return total
