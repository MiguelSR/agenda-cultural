"""Snowball discovery of the scene through @mentions in captions.

Instagram's "following" lists need a login, so the graph is built from mentions instead:
posters tag bands, bands tag promoters and venues, promoters tag each other. An account's
mentions are only followed when the account is a seed or was classified as relevant (fit ≥ 2)
and based in Spain, which keeps the crawl inside the scene.
"""
from __future__ import annotations

import json
import time

from . import budget, classify, handles, ig, metrics, triage

EDGES = """CREATE TABLE IF NOT EXISTS edges (src TEXT NOT NULL, dst TEXT NOT NULL, PRIMARY KEY (src, dst))"""


# The order accounts are read in for the first time: seeds, then what triage thinks are organisers; among equals those the
# scene mentions. Media last of their kind (owner, 2026-12-31: 1 in 16 turned out an organiser, against 4 in 10 of the rest)
TURN = (" ORDER BY CASE source WHEN 'seed' THEN 0 WHEN 'web' THEN 1 ELSE 2 END, COALESCE(priority, 1) DESC, guess IS 'media',"
        " (SELECT COUNT(*) FROM edges e JOIN accounts b ON b.username=e.src WHERE e.dst=accounts.username"
        "  AND (b.source='seed' OR (b.fit>=3 AND b.country='ES'))) DESC,"
        " mentions DESC, rowid")
WORTH = " AND (source<>'mention' OR priority>=? OR mentions>=3)"


def store_profile(con, prof: ig.Profile) -> None:
    last = max((p["taken_at"] or 0 for p in prof.posts), default=None)
    con.execute("UPDATE accounts SET full_name=?, bio=?, followers=?, external_url=?, fb_page=?, status='ok',"
                " pro=COALESCE(?, pro), last_fetched=?, last_post=COALESCE(?, last_post) WHERE username=?",
                (prof.full_name, prof.bio, prof.followers, prof.external_url, getattr(prof, "fb_page", ""),
                 None if getattr(prof, "pro", None) is None else int(prof.pro), time.time(), last, prof.username))
    known = handles.usernames(con) if getattr(prof, "via", None) == "api" else None
    for p in prof.posts:
        if not p["shortcode"]:
            continue
        if known is not None and not p["mentions"]:  # Meta's API takes the @ away
            p["mentions"] = [u for u in handles.find(p["caption"], known) if u != prof.username]
        con.execute("INSERT INTO posts(shortcode, username, taken_at, caption, alt, image_url, mentions, via)"
                    " VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(shortcode) DO UPDATE SET caption=excluded.caption,"
                    " image_url=excluded.image_url",
                    (p["shortcode"], prof.username, p["taken_at"], p["caption"], p["alt"], p["image_url"],
                     json.dumps(p["mentions"]), getattr(prof, "via", None)))  # via: who brought it first


def expand(con) -> int:
    """Follow mentions of relevant accounts that haven't been expanded yet. Returns new accounts."""
    con.execute(EDGES)
    # Idempotent: edges already recorded are skipped, so refreshed accounts add only new mentions.
    rows = con.execute(
        "SELECT username, bio FROM accounts WHERE status='ok' AND (source IN ('seed','web') OR"
        " (fit >= 2 AND country='ES'))").fetchall()
    new = 0
    for src, bio in rows:
        seen = set(ig.mentions(bio or ""))  # "booking @x", "📍 @sala" — often the best leads
        for (m,) in con.execute("SELECT mentions FROM posts WHERE username=?", (src,)).fetchall():
            seen.update(json.loads(m or "[]"))
        seen.discard(src)
        for dst in seen:
            if con.execute("INSERT OR IGNORE INTO edges VALUES (?, ?)", (src, dst)).rowcount:
                new += _add_mention(con, dst, src)
    con.commit()
    return new


def _add_mention(con, dst: str, src: str) -> int:
    from .db import add_account
    is_new = add_account(con, dst, "mention", src)
    con.execute("UPDATE accounts SET mentions = mentions + 1 WHERE username=?", (dst,))
    return int(is_new)


CLAIM_TTL = 2 * 3600  # a claim left by a crashed or blocked run expires after this


def next_pending(con, min_priority: int = 1):
    """Claim the next account to fetch: seeds first, then what triage thinks are promoters/venues/
    collectives, then Spanish bands; among equals, those the scene mentions (seeds, fit 3) before those only
    generalists do, however often (owner, 2026-12-16: an hour spent on a big festival's siblings is an hour
    less for the CSO nobody else finds). It only changes the order. Priority 0 (designers, brands, foreign acts…) is never fetched
    unless 3+ accounts mention it. The claim is committed at once, so a second discover running at the
    same time (e.g. the daily run) takes the next account instead of fetching the same one again."""
    now = time.time()
    con.execute(EDGES)
    con.execute("CREATE INDEX IF NOT EXISTS edges_dst ON edges(dst)")
    row = con.execute(
        "UPDATE accounts SET claimed=? WHERE username=("
        " SELECT username FROM accounts WHERE status='pending' AND (claimed IS NULL OR claimed<?)"
        + (" AND pro IS NOT 0" if ig.NO_ANON else "") +  # personal ones: the Mac's lane (home.py)
        WORTH + TURN + " LIMIT 1) RETURNING username",
        (now, now - CLAIM_TTL, min_priority)).fetchone()
    con.commit()
    return row


def run(con, max_fetch: int = 50, min_priority: int = 1, log=print) -> dict:
    """Fetch up to max_fetch pending accounts (paced), classifying and expanding as it goes."""
    stats = {"fetched": 0, "missing": 0, "private": 0, "walls": 0, "new": 0, "blocked": False, "elsewhere": 0}
    expand(con)
    triage.run(con, log=log)
    personal = {r[0] for r in con.execute("SELECT username FROM accounts WHERE pro=0")}
    # personal accounts found on GitHub don't count as read: at most as many again are tried
    while stats["fetched"] < max_fetch and stats["elsewhere"] < max_fetch and not stats["blocked"]:
        # a batch of 12, read by both lanes at once (ig.fetch_many), then classified and expanded
        metrics.progress(stats["fetched"], max_fetch)
        batch = []
        while len(batch) < min(12, max_fetch - stats["fetched"]) and (row := next_pending(con, min_priority)):
            batch.append(row["username"])
        if not batch:
            break
        for u, got in ig.fetch_many(batch, personal):
            if isinstance(got, ig.Profile):
                store_profile(con, got)
                stats["fetched"] += 1
                log(f"  ✓ {u}: {len(got.posts)} posts, {got.followers} seguidores")
            elif isinstance(got, ig.NotFound):
                con.execute("UPDATE accounts SET status='missing', last_fetched=?, note=? WHERE username=?",
                            (time.time(), str(got)[:200], u))
                stats["missing"] += 1
                log(f"  · {u}: no encontrada")
            elif isinstance(got, ig.Private):
                con.execute("UPDATE accounts SET status='private', last_fetched=? WHERE username=?", (time.time(), u))
                stats["private"] += 1
                log(f"  · {u}: privada")
            elif isinstance(got, ig.Elsewhere):  # personal: stays pending for the Mac's lane (home.py)
                if got.pro is False:
                    con.execute("UPDATE accounts SET pro=0 WHERE username=?", (u,))
                stats["elsewhere"] += 1
            elif isinstance(got, ig.Unreachable):  # stays pending and claimed (2 h): asked again later
                log(f"  · {u}: Instagram no respondió, se reintentará")
            elif isinstance(got, ig.LoginWall):
                # stays pending; the claim (2 h) keeps this run from asking again
                stats["walls"] += 1
                log(f"  · {u}: Instagram pidió login, se reintentará")
            elif isinstance(got, (ig.Blocked, budget.Exhausted)):
                con.execute("UPDATE accounts SET claimed=NULL WHERE username=?", (u,))
                if not stats["blocked"]:
                    log(f"  ✗ Instagram pide pausa: {got}")
                stats["blocked"] = True
            else:  # stays claimed (2 h), so this run doesn't pick it again
                log(f"  ✗ {u}: {type(got).__name__}: {got}")
            con.commit()
        classify.classify_pending(con)
        stats["new"] += expand(con)
        triage.run(con, log=log)
    classify.classify_pending(con)
    stats["new"] += expand(con)
    triage.run(con, log=log)
    return stats
