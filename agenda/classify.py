"""LLM classification of fetched accounts: what they are, where, which styles, how relevant."""
from __future__ import annotations

import json
import time

from . import llm
from .config import PROVINCES, STYLES

KINDS = ["promoter", "venue", "collective", "festival", "band", "artist", "media", "label", "shop", "other"]

SCHEMA = {
    "type": "object",
    "properties": {"items": {"type": "array", "items": {
        "type": "object",
        "properties": {
            "username": {"type": "string"},
            "kind": {"type": "string", "enum": KINDS},
            "country": {"type": "string", "description": "ISO 3166-1 alpha-2, or '' if unknown"},
            "province": {"type": "string", "enum": [""] + list(PROVINCES)},
            "city": {"type": "string"},
            "genres": {"type": "array", "items": {"type": "string", "enum": list(STYLES)}},
            "fit": {"type": "integer", "minimum": 0, "maximum": 3},
            "note": {"type": "string", "description": "max 12 words, Spanish"},
            "doubt": {"type": "string", "description": "Spanish, '' if none"},
            "doubt_about": {"type": "string", "enum": ["none", "place", "deduced", "identity", "closed", "edition", "fit"]},
        },
        "required": ["username", "kind", "country", "province", "city", "genres", "fit", "note", "doubt", "doubt_about"]}}},
    "required": ["items"],
}

PROMPT = """Classify these Instagram accounts for an agenda of independent and underground concerts in Spain.

The site is about non-commercial, independent live music of any style: small venues, bars with live
music, social centres (CSA, okupas, ateneos), self-managed spaces, independent promoters and festivals.
Metal, hardcore, punk and DIY are its core, but jazz, pop, hip hop, flamenco, electronic and folk count
too. It leaves out tribute/cover bands and nightclub/party promoters.

For each account give:
- kind: promoter (organises concerts), venue (sala/bar/space with shows), collective (CSA, ateneo,
  asociación cultural that programmes events), festival, band, artist (solo musician/DJ), media
  (blog/radio/fanzine/agenda), label (only releases records or books its bands; a label that also puts on shows
  itself, 'organizamos', its own label night, series or festival, is a promoter), shop, other (poster designers, photographers, people...)
- country (ISO code), province (Spanish province from the list, '' if not in Spain or unknown), city
  A promoter or booking agency often works all over the country and names no town: if it puts on shows or tours in Spain,
  or writes in Spanish for a Spanish public, its country is ES, with province and city ''. '' only when nothing says it.
- genres: styles it is about (from the list), empty if none
- fit (the site is about non-commercial, independent live music of any style): 3 = core underground scene
  (metal, hardcore, punk, DIY/CSA); 2 = any small or independent venue, bar with live music, promoter,
  collective or festival putting on original live music, whatever the style (jazz, pop, hip hop, flamenco,
  electronic, folk) and even with mixed programming; 1 = big commercial or institutional infrastructure
  (arenas, auditoriums, big theatres, chains and franchises, big tour promoters); 0 = mostly tribute/cover
  bands, party or nightclub nights, not music/culture, personal account, unrelated business
- note: very short description in Spanish, read by the public: never your doubts or what is missing
- doubt: for the site's owner, never public: what you weren't sure of and would mislead a reader if wrong (the
  town or province, whether it is one place or another, whether it still exists), with what made you doubt, in
  one short Spanish sentence; '' if none. A promoter, label or media without a known town is not a doubt, nor is
  how much of the programme is DJs, parties or covers, how commercial or self-managed it is, or not seeing concerts
  in the posts: that is what fit is for
- doubt_about: what the doubt is about: place (its town or province: you can't tell between places, or something
  contradicts it), deduced (nothing contradicts the town you gave, it is only not stated outright: taken from its name,
  a tag, a venue, its shows), identity (whether it is one place or another, or what it is), closed (whether it still
  exists), edition (a festival's last edition has passed, or the next isn't announced), fit (its style, its programme, how
  commercial, municipal or self-managed it is, few or no concerts seen), none

Accounts (JSON):
{data}
"""


def doubt_of(item: dict) -> str | None:
    """The doubt worth the owner's time (2026-12-29: the prompt alone didn't keep out matters of fit nor promoters'
    towns, and 184 were waiting): Claude says what each is about and code drops those."""
    about = item.get("doubt_about")
    # a town that fits and a festival between two editions mislead nobody (owner, 2027-01-01: 202 were waiting, some 30
    # of them worth a look)
    if about in ("fit", "none", "deduced", "edition") or about == "place" and item["kind"] in ("promoter", "label", "media"):
        return None
    return item.get("doubt") or None


def _summary(con, row) -> dict:
    caps = [r["caption"][:280] for r in con.execute(
        "SELECT caption FROM posts WHERE username=? AND caption<>'' ORDER BY taken_at DESC LIMIT 4",
        (row["username"],))]
    return {"username": row["username"], "name": row["full_name"], "bio": (row["bio"] or "")[:400],
            "followers": row["followers"], "link": row["external_url"], "recent_posts": caps}


def _ask(con, rows: list) -> dict[str, dict]:
    data = [_summary(con, r) for r in rows]
    res = llm.ask(PROMPT.format(data=json.dumps(data, ensure_ascii=False, indent=1)), SCHEMA)
    return {i["username"].lower().lstrip("@"): i for i in res["items"]}


def classify_pending(con, batch: int = 12, limit: int | None = None) -> int:
    done = 0
    # the ones Claude skipped another day: nobody came back to them (8 on 2026-12-31, Vigo Metalheads and Visor Fest among them)
    con.execute("UPDATE accounts SET classified_at=NULL WHERE status='ok' AND kind IS NULL AND note='sin clasificar'"
                " AND classified_at<?", (time.time() - 6 * 3600,))
    while True:
        rows = con.execute("SELECT * FROM accounts WHERE status='ok' AND classified_at IS NULL "
                           "ORDER BY mentions DESC LIMIT ?", (batch,)).fetchall()
        if not rows or (limit is not None and done >= limit):
            return done
        got = _ask(con, rows)
        for r in [r for r in rows if r["username"] not in got] if len(rows) > 1 else []:
            got |= _ask(con, [r])  # skipped among the others: asked again alone
        now = time.time()
        for r in rows:
            i = got.get(r["username"])
            if i is None:  # skipped alone too: marked so we don't loop, asked again another day
                con.execute("UPDATE accounts SET classified_at=?, note='sin clasificar' WHERE username=?",
                            (now, r["username"]))
                continue
            con.execute("UPDATE accounts SET kind=?, country=?, province=?, city=?, genres=?, fit=?, note=?,"
                        " doubt=?, classified_at=? WHERE username=?",
                        (i["kind"], i["country"].upper(), i["province"] or None, i["city"] or None,
                         json.dumps(i["genres"]), i["fit"], i["note"], doubt_of(i), now, r["username"]))
        con.commit()
        done += len(rows)
