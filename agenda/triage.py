"""Guess what a pending account is before spending an Instagram request on it.

Mentions are mostly bands, poster designers, photographers and brands. Claude looks at the handle
and the caption text around each mention ("organiza @x", "en @sala", "cartel por @y") and gives a
priority: 3 likely Spanish promoter/venue/collective/festival, 2 likely Spanish media or label,
1 Spanish band/artist (useful only to discover more), 0 not worth a request (designers,
photographers, brands, foreign acts, people).
"""
from __future__ import annotations

import json
import re

from . import ig, llm

GUESSES = ["promoter", "venue", "collective", "festival", "media", "label", "band_es", "artist_es",
           "band_foreign", "designer_photographer", "brand", "person", "other", "word"]

SCHEMA = {
    "type": "object",
    "properties": {"items": {"type": "array", "items": {
        "type": "object",
        "properties": {"username": {"type": "string"},
                       "guess": {"type": "string", "enum": GUESSES},
                       "priority": {"type": "integer", "minimum": 0, "maximum": 3}},
        "required": ["username", "guess", "priority"]}}},
    "required": ["items"],
}

PROMPT = """We map the underground music/culture scene in Spain (concert promoters, venues, CSA /
self-managed spaces, festivals). Below are Instagram handles that other accounts mentioned, with the
text around each mention and who mentioned them. Guess what each handle is, without browsing.
Some texts lost their @, so a few of these aren't accounts but ordinary words (Basque, Galician, slang,
a typo, a genre): when the sentence uses it as a word, guess "word", priority 0. A name is not a word.

priority: 3 = probably a Spanish promoter, venue, collective/CSA or festival (these are what we want);
2 = probably Spanish media/agenda/label/booking; 1 = probably a Spanish band or artist;
0 = poster designer, photographer, brand/sponsor, foreign band/artist, private person, unrelated.
Hints: "cartel por", "diseño", "foto" → designer/photographer; "organiza", "presenta", "en @", "📍",
"booking", "producciones", "sala", "fest", "csa", "ateneo" → promoter/venue/festival; bands are usually
listed with a genre or "desde <ciudad>" (foreign city → band_foreign).

Handles (JSON):
{data}
"""


def _contexts(con, wanted: set[str]) -> dict[str, list[dict]]:
    """Up to three posts and two bios that name each handle, with the text around it."""
    out: dict[str, list[dict]] = {u: [] for u in wanted}
    for r in con.execute("SELECT p.username, p.caption, p.mentions, a.kind, a.province FROM posts p"
                         " JOIN accounts a USING(username) WHERE p.mentions<>'[]'"):
        for u in wanted.intersection(json.loads(r["mentions"] or "[]")):
            if len(out[u]) < 3 and (m := re.search(rf"(?<![\w.])@?{re.escape(u)}(?!\w)", r["caption"] or "", re.I)):
                snippet = (r["caption"][max(0, m.start() - 120): m.end() + 80]).replace("\n", " ")
                out[u].append({"by": r["username"], "by_kind": r["kind"], "by_province": r["province"], "text": snippet})
    bios: dict[str, int] = {}
    for b in con.execute("SELECT username, bio FROM accounts WHERE bio LIKE '%@%'"):
        for u in wanted.intersection(ig.mentions(b["bio"])):
            if bios.get(u, 0) < 2:
                bios[u] = bios.get(u, 0) + 1
                out[u].append({"by": b["username"], "text": "bio: " + (b["bio"] or "")[:200]})
    return out


def run(con, batch: int = 40, log=print) -> int:
    rows = con.execute("SELECT username, mentions FROM accounts WHERE status='pending' AND source='mention'"
                       " AND guess IS NULL ORDER BY mentions DESC").fetchall()
    if not rows:
        return 0
    said = _contexts(con, {r["username"] for r in rows})
    data = [{"username": r["username"], "times_mentioned": r["mentions"], "mentions": said[r["username"]]} for r in rows]
    done = words = 0
    for part, res in llm.each(lambda part: llm.ask(PROMPT.format(data=json.dumps(part, ensure_ascii=False, indent=1)), SCHEMA),
                              [data[i:i + batch] for i in range(0, len(data), batch)]):
        if isinstance(res, Exception):  # asked again on the next run
            log(f"  ! triaje: {type(res).__name__}: {str(res)[:120]}")
            continue
        got = {i["username"].lower().lstrip("@"): i for i in res["items"]}
        for d in part:
            i = got.get(d["username"], {"guess": "other", "priority": 1})
            word = i["guess"] == "word"
            con.execute("UPDATE accounts SET guess=?, priority=?, status=CASE WHEN ? THEN 'word' ELSE status END"
                        " WHERE username=? AND status='pending'",
                        (i["guess"], 0 if word else i["priority"], word, d["username"]))
            words += word
        con.commit()
        done += len(part)
    if done:
        dist = dict(con.execute("SELECT priority, COUNT(*) FROM accounts WHERE status='pending' GROUP BY priority").fetchall())
        log(f"  triaje: {done} cuentas ({words} eran palabras); pendientes por prioridad {dist}")
    return done
