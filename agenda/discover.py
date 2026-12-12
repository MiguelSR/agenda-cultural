"""Snowball discovery of the scene through @mentions in captions.

Instagram's "following" lists need a login, so the graph is built from mentions instead:
posters tag bands, bands tag promoters and venues, promoters tag each other. An account's
mentions are only followed when the account is a seed or was classified as relevant (fit ≥ 2)
and based in Spain, which keeps the crawl inside the scene.
"""
from __future__ import annotations

import json
import time

from . import budget, classify, ig, triage

EDGES = """CREATE TABLE IF NOT EXISTS edges (src TEXT NOT NULL, dst TEXT NOT NULL, PRIMARY KEY (src, dst))"""


def store_profile(con, prof: ig.Profile) -> None:
    last = max((p["taken_at"] or 0 for p in prof.posts), default=None)
    con.execute("UPDATE accounts SET full_name=?, bio=?, followers=?, external_url=?, fb_page=?, status='ok',"
                " pro=COALESCE(?, pro), last_fetched=?, last_post=COALESCE(?, last_post) WHERE username=?",
                (prof.full_name, prof.bio, prof.followers, prof.external_url, getattr(prof, "fb_page", ""),
                 None if getattr(prof, "pro", None) is None else int(prof.pro), time.time(), last, prof.username))
    for p in prof.posts:
        if not p["shortcode"]:
            continue
        con.execute("INSERT INTO posts(shortcode, username, taken_at, caption, alt, image_url, mentions)"
                    " VALUES (?,?,?,?,?,?,?) ON CONFLICT(shortcode) DO UPDATE SET caption=excluded.caption,"
                    " image_url=excluded.image_url",
                    (p["shortcode"], prof.username, p["taken_at"], p["caption"], p["alt"], p["image_url"],
                     json.dumps(p["mentions"])))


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
    collectives, then Spanish bands. Priority 0 (designers, brands, foreign acts…) is never fetched
    unless 3+ accounts mention it. The claim is committed at once, so a second discover running at the
    same time (e.g. the daily run) takes the next account instead of fetching the same one again."""
    now = time.time()
    row = con.execute(
        "UPDATE accounts SET claimed=? WHERE username=("
        " SELECT username FROM accounts WHERE status='pending' AND (claimed IS NULL OR claimed<?)"
        " AND (source<>'mention' OR priority>=? OR mentions>=3)"
        " ORDER BY CASE source WHEN 'seed' THEN 0 WHEN 'web' THEN 1 ELSE 2 END, COALESCE(priority, 1) DESC,"
        " mentions DESC, rowid LIMIT 1) RETURNING username",
        (now, now - CLAIM_TTL, min_priority)).fetchone()
    con.commit()
    return row


def run(con, max_fetch: int = 50, min_priority: int = 1, log=print) -> dict:
    """Fetch up to max_fetch pending accounts (paced), classifying and expanding as it goes."""
    stats = {"fetched": 0, "missing": 0, "private": 0, "walls": 0, "new": 0, "blocked": False}
    expand(con)
    triage.run(con, log=log)
    while stats["fetched"] < max_fetch:
        row = next_pending(con, min_priority)
        if row is None:
            break
        u = row["username"]
        try:
            prof = ig.fetch(u)
            store_profile(con, prof)
            stats["fetched"] += 1
            log(f"  ✓ {u}: {len(prof.posts)} posts, {prof.followers} seguidores")
        except ig.NotFound as e:
            con.execute("UPDATE accounts SET status='missing', last_fetched=?, note=? WHERE username=?",
                        (time.time(), str(e)[:200], u))
            stats["missing"] += 1
            log(f"  · {u}: no encontrada")
        except ig.Private:
            con.execute("UPDATE accounts SET status='private', last_fetched=? WHERE username=?", (time.time(), u))
            stats["private"] += 1
            log(f"  · {u}: privada")
        except ig.LoginWall:
            # stays pending; the claim (2 h) keeps this run from asking again
            stats["walls"] += 1
            log(f"  · {u}: Instagram pidió login, se reintentará")
        except (ig.Blocked, budget.Exhausted) as e:
            con.execute("UPDATE accounts SET claimed=NULL WHERE username=?", (u,))
            con.commit()
            stats["blocked"] = True
            log(f"  ✗ Instagram pide pausa: {e}")
            break
        con.commit()
        if stats["fetched"] and stats["fetched"] % 12 == 0:
            classify.classify_pending(con)
            stats["new"] += expand(con)
            triage.run(con, log=log)
    classify.classify_pending(con)
    stats["new"] += expand(con)
    triage.run(con, log=log)
    return stats
