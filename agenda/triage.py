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

from . import llm

GUESSES = ["promoter", "venue", "collective", "festival", "media", "label", "band_es", "artist_es",
           "band_foreign", "designer_photographer", "brand", "person", "other"]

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

priority: 3 = probably a Spanish promoter, venue, collective/CSA or festival (these are what we want);
2 = probably Spanish media/agenda/label/booking; 1 = probably a Spanish band or artist;
0 = poster designer, photographer, brand/sponsor, foreign band/artist, private person, unrelated.
Hints: "cartel por", "diseño", "foto" → designer/photographer; "organiza", "presenta", "en @", "📍",
"booking", "producciones", "sala", "fest", "csa", "ateneo" → promoter/venue/festival; bands are usually
listed with a genre or "desde <ciudad>" (foreign city → band_foreign).

Handles (JSON):
{data}
"""


def _context(con, handle: str) -> list[dict]:
    out = []
    pat = re.compile(rf"(?<![\w.])@{re.escape(handle)}(?![\w])", re.I)
    for r in con.execute("SELECT p.username, p.caption, a.kind, a.province FROM posts p JOIN accounts a USING(username)"
                         " WHERE p.mentions LIKE ? LIMIT 3", (f'%"{handle}"%',)):
        m = pat.search(r["caption"] or "")
        if m:
            snippet = (r["caption"][max(0, m.start() - 120): m.end() + 80]).replace("\n", " ")
            out.append({"by": r["username"], "by_kind": r["kind"], "by_province": r["province"], "text": snippet})
    bio = con.execute("SELECT username, bio FROM accounts WHERE bio LIKE ? LIMIT 2", (f"%@{handle}%",)).fetchall()
    out += [{"by": b["username"], "text": "bio: " + (b["bio"] or "")[:200]} for b in bio]
    return out


def run(con, batch: int = 40, log=print) -> int:
    done = 0
    while True:
        rows = con.execute("SELECT username, mentions FROM accounts WHERE status='pending' AND source='mention'"
                           " AND guess IS NULL ORDER BY mentions DESC LIMIT ?", (batch,)).fetchall()
        if not rows:
            break
        data = [{"username": r["username"], "times_mentioned": r["mentions"], "mentions": _context(con, r["username"])}
                for r in rows]
        res = llm.ask(PROMPT.format(data=json.dumps(data, ensure_ascii=False, indent=1)), SCHEMA)
        got = {i["username"].lower().lstrip("@"): i for i in res["items"]}
        for r in rows:
            i = got.get(r["username"], {"guess": "other", "priority": 1})
            con.execute("UPDATE accounts SET guess=?, priority=? WHERE username=?",
                        (i["guess"], i["priority"], r["username"]))
        con.commit()
        done += len(rows)
    if done:
        dist = dict(con.execute("SELECT priority, COUNT(*) FROM accounts WHERE status='pending' GROUP BY priority").fetchall())
        log(f"  triaje: {done} cuentas; pendientes por prioridad {dist}")
    return done
