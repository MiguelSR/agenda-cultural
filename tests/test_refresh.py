"""Instagram refresh order (owner, 2026-12-11: Cavernal Producciones, an owner's seed, posted a new show; 272
accounts were due, 150 were read, most overdue first, and Cavernal, just due, waited)."""
import time

from agenda import __main__ as cli, ig


def test_seeds_and_promoters_first(con, monkeypatch):
    now = time.time()
    old = now - 30 * 86400  # weekly accounts long overdue
    rows = [("venue_a", "discovered", "venue", old), ("venue_b", "discovered", "venue", old),
            ("cavernal", "seed", "promoter", now - 3.1 * 86400), ("promo", "discovered", "promoter", now - 3.1 * 86400)]
    for u, src, kind, fetched in rows:
        con.execute("INSERT INTO accounts (username, status, source, kind, fit, country, last_fetched, last_post)"
                    " VALUES (?, 'ok', ?, ?, 3, 'ES', ?, ?)",
                    (u, src, kind, fetched if src == "seed" or kind == "promoter" else now - 60 * 86400,
                     now - 20 * 86400 if kind == "promoter" else now - 90 * 86400))
    seen = []

    def fetch(u):
        seen.append(u)
        raise ig.NotFound(u)
    monkeypatch.setattr(ig, "fetch", fetch)
    cli.refresh(con, 2)
    assert set(seen) == {"cavernal", "promo"}
