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
        },
        "required": ["username", "kind", "country", "province", "city", "genres", "fit", "note"]}}},
    "required": ["items"],
}

PROMPT = """Classify these Instagram accounts for a personal agenda of UNDERGROUND cultural events in Spain.

The owner likes: metal, hardcore, punk, post-punk, noise, emo/post-hardcore, DIY and self-managed
spaces (CSA, okupas, ateneos), flamenco, and any niche or independent scene (jazz, experimental,
folk, small indie). The owner does NOT want big commercial pop, mainstream "música urbana"
(reggaeton/trap), tribute/cover bands or nightclub/party promoters.

For each account give:
- kind: promoter (organises concerts), venue (sala/bar/space with shows), collective (CSA, ateneo,
  asociación cultural that programmes events), festival, band, artist (solo musician/DJ), media
  (blog/radio/fanzine/agenda), label, shop, other (poster designers, photographers, people...)
- country (ISO code), province (Spanish province from the list, '' if not in Spain or unknown), city
- genres: styles it is about (from the list), empty if none
- fit: 3 = core underground scene the owner likes; 2 = relevant (independent, niche, alternative);
  1 = borderline (generalist venue, mixed programming); 0 = irrelevant (mainstream, not music/culture,
  personal account, unrelated business)
- note: very short description in Spanish

Accounts (JSON):
{data}
"""


def _summary(con, row) -> dict:
    caps = [r["caption"][:280] for r in con.execute(
        "SELECT caption FROM posts WHERE username=? AND caption<>'' ORDER BY taken_at DESC LIMIT 4",
        (row["username"],))]
    return {"username": row["username"], "name": row["full_name"], "bio": (row["bio"] or "")[:400],
            "followers": row["followers"], "link": row["external_url"], "recent_posts": caps}


def classify_pending(con, batch: int = 12, limit: int | None = None) -> int:
    done = 0
    while True:
        rows = con.execute("SELECT * FROM accounts WHERE status='ok' AND classified_at IS NULL "
                           "ORDER BY mentions DESC LIMIT ?", (batch,)).fetchall()
        if not rows or (limit is not None and done >= limit):
            return done
        data = [_summary(con, r) for r in rows]
        res = llm.ask(PROMPT.format(data=json.dumps(data, ensure_ascii=False, indent=1)), SCHEMA)
        got = {i["username"].lower().lstrip("@"): i for i in res["items"]}
        now = time.time()
        for r in rows:
            i = got.get(r["username"])
            if i is None:  # model skipped it; mark so we don't loop forever, retry later manually
                con.execute("UPDATE accounts SET classified_at=?, note='sin clasificar' WHERE username=?",
                            (now, r["username"]))
                continue
            con.execute("UPDATE accounts SET kind=?, country=?, province=?, city=?, genres=?, fit=?, note=?,"
                        " classified_at=? WHERE username=?",
                        (i["kind"], i["country"].upper(), i["province"] or None, i["city"] or None,
                         json.dumps(i["genres"]), i["fit"], i["note"], now, r["username"]))
        con.commit()
        done += len(rows)
