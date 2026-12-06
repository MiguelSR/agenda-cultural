"""Sanity check before publishing (owner, 2026-12-07: "si por error te cargases la base de datos…").
publish.sh overwrites the only copy outside the Mac, so a broken or emptied database must not go up:
it has to pass SQLite's integrity check and not have lost a large share of what the published one has.
"""
from __future__ import annotations

import sqlite3

# (what, query, share of the published count that must remain)
COUNTS = [
    ("eventos", "SELECT COUNT(*) FROM events", 0.9),
    ("eventos próximos", "SELECT COUNT(*) FROM events WHERE date>=date('now')", 0.8),
    ("organizaciones", "SELECT COUNT(*) FROM orgs", 0.9),
    ("cuentas", "SELECT COUNT(*) FROM accounts", 0.9),
]


def counts(path) -> dict[str, int]:
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        return {what: con.execute(q).fetchone()[0] for what, q, _ in COUNTS}
    finally:
        con.close()


def problems(path, published=None) -> list[str]:
    """What is wrong with the database at `path`, compared with the published one if given."""
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        ok = con.execute("PRAGMA integrity_check").fetchone()[0]
    except sqlite3.DatabaseError as e:
        return [f"no se puede leer: {e}"]
    finally:
        con.close()
    if ok != "ok":
        return [f"integridad: {ok}"]
    try:
        now = counts(path)
    except sqlite3.DatabaseError as e:
        return [f"faltan tablas: {e}"]
    if not published:
        return []
    before = counts(published)
    return [f"{what}: {now[what]} frente a {before[what]} publicados"
            for what, _, share in COUNTS if before[what] and now[what] < before[what] * share]
