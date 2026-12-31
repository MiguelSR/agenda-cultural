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
    monkeypatch.setattr(ig, "fetch_anon", fetch)
    cli.refresh(con, 2)
    assert set(seen) == {"cavernal", "promo"}


def test_discover_reads_pending_accounts_in_batches(con, monkeypatch):
    from agenda import classify, discover
    for i in range(15):
        con.execute("INSERT INTO accounts (username, status, source, priority) VALUES (?, 'pending', 'seed', 3)",
                    (f"acc{i}",))
    monkeypatch.setattr(discover, "expand", lambda con: 0)
    monkeypatch.setattr(discover.triage, "run", lambda con, log=None: None)
    monkeypatch.setattr(classify, "classify_pending", lambda con: None)

    def fetch(u):
        raise ig.NotFound(u)
    monkeypatch.setattr(ig, "fetch_anon", fetch)
    stats = discover.run(con, max_fetch=20, log=lambda *a: None)
    assert stats["missing"] == 15
    assert con.execute("SELECT COUNT(*) FROM accounts WHERE status='missing'").fetchone()[0] == 15


def test_a_quiet_promoter_of_the_scene_is_read_daily(con, monkeypatch, capsys):
    """Owner, 2026-12-31: Cavernal, 11 days without posting, announced a show three days before its turn."""
    import time
    from agenda import __main__ as cli, ig
    now, day = time.time(), 86400
    con.executemany("INSERT INTO accounts(username, status, source, kind, fit, country, last_fetched, last_post) VALUES (?,'ok',?,?,?,'ES',?,?)", [
        ("cavernal", "mention", "promoter", 3, now - day, now - 11 * day), ("semilla", "seed", "venue", 1, now - day, now - 30 * day),
        ("sala", "mention", "venue", 3, now - day, now - 11 * day), ("dormida", "mention", "promoter", 3, now - day, now - 60 * day)])
    asked = []
    monkeypatch.setattr(ig, "fetch_many", lambda users, *a: asked.extend(users) or [])
    cli.refresh(con, 50)
    assert {"cavernal", "semilla"} <= set(asked) and not {"sala", "dormida"} & set(asked)
