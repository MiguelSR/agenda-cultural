"""owner, 2026-12-20: "paralelizar entre ellas" — venue websites are read several at once, but one host still gets
one request at a time, HOST_DELAY apart."""
from __future__ import annotations

import threading
import time

from tests.conftest import fresh_db

from agenda import venues


def test_sites_of_different_hosts_are_read_at_once_and_one_host_in_turn(tmp_path, monkeypatch):
    con = fresh_db(tmp_path / "agenda.db")
    venues.ensure_schema(con)
    for name, site in [("A1", "https://a.es/agenda"), ("A2", "https://a.es/otra"), ("B", "https://b.es/"),
                       ("C", "https://c.es/"), ("D", "https://d.es/")]:
        con.execute("INSERT INTO venue_sites (name, province, site, last_crawled, auto) VALUES (?,?,?,?,0)",
                    (name, "Granada", site, 1.0))
    con.commit()
    monkeypatch.setattr(venues, "load", lambda c: None)
    spans, lock = {}, threading.Lock()

    def one(c, v, today, log):
        start = time.time()
        time.sleep(0.3)
        with lock:
            spans[v["name"]] = (start, time.time())
        return {"venues": 1, "pages": 0, "events": 2, "promoters": 0, "new_accounts": 0}

    monkeypatch.setattr(venues, "_crawl_one", one)
    t0 = time.time()
    stats = venues.crawl(con, log=lambda *a: None)
    assert stats["venues"] == 5 and stats["events"] == 10
    assert time.time() - t0 < 1.2  # 5 × 0.3 s one after another would be 1.5 s
    overlap = lambda x, y: spans[x][0] < spans[y][1] and spans[y][0] < spans[x][1]
    assert overlap("B", "C")
    assert not overlap("A1", "A2")  # the same host, never at once


def test_the_wait_between_requests_to_one_host_holds_across_threads(monkeypatch):
    monkeypatch.setattr(venues, "HOST_DELAY", 0.2)
    hits = []
    ts = [threading.Thread(target=lambda: (venues._wait("x.test"), hits.append(time.time()))) for _ in range(3)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    hits.sort()
    assert all(b - a >= 0.19 for a, b in zip(hits, hits[1:]))


def test_posts_go_to_claude_several_batches_at_once_and_each_is_stored_once(con, monkeypatch):
    """owner, 2026-12-20: the extraction asks Claude 4 batches at a time (the same calls and tokens)"""
    from agenda import events, llm
    con.execute("INSERT INTO accounts(username, status, kind, fit, country, source) VALUES ('sala', 'ok', 'venue', 2, 'ES', 'seed')")
    for i in range(40):
        con.execute("INSERT INTO posts(shortcode, username, caption, taken_at, extracted) VALUES (?,?,?,?,0)",
                    (f"p{i}", "sala", "concierto", time.time() - i))
    con.commit()
    now, most, lock = [0], [0], threading.Lock()

    def ask(prompt, schema, **k):
        with lock:
            now[0] += 1; most[0] = max(most[0], now[0])
        time.sleep(0.1)
        with lock:
            now[0] -= 1
        return {"events": [], "needs_poster": []}

    monkeypatch.setattr(llm, "ask", ask)
    monkeypatch.setattr(llm, "WORKERS", 4)
    events.extract_ig(con, batch=8, log=lambda *a: None)
    assert most[0] == 4  # 5 batches, 4 at once
    assert con.execute("SELECT COUNT(*) FROM posts WHERE extracted=1").fetchone()[0] == 40


def test_each_stops_when_the_budget_is_spent(monkeypatch):
    import pytest
    from agenda import budget, llm
    monkeypatch.setattr(llm, "WORKERS", 3)

    def fn(i):
        if i == 2:
            raise budget.Exhausted("claude")
        return i

    with pytest.raises(budget.Exhausted):
        list(llm.each(fn, range(10)))


def _posts(con, names):
    con.execute("INSERT OR IGNORE INTO accounts(username, status, kind, fit, country, source) VALUES ('sala', 'ok', 'venue', 2, 'ES', 'seed')")
    con.executemany("INSERT INTO posts(shortcode, username, caption, taken_at, extracted) VALUES (?,?,?,?,0)",
                    [(n, "sala", "concierto", time.time()) for n in names])
    con.commit()


def test_extraction_takes_posts_while_the_accounts_are_being_read(tmp_path, monkeypatch):
    """owner, 2026-12-22: "que empiece desde el primer momento" and ends when the sources do"""
    from agenda import db, events
    con = fresh_db(tmp_path / "agenda.db")
    _posts(con, [f"a{i}" for i in range(10)])
    asked = []
    monkeypatch.setattr(events, "_ask_posts", lambda rows, today, names=(): (asked.append(len(rows)), ({"events": []}, None))[1])
    read = threading.Event()

    def lane():
        c = db.sqlite3.connect(tmp_path / "agenda.db", timeout=10)
        c.row_factory = db.sqlite3.Row
        events.extract_ig(c, log=lambda *a: None, until=read, every=0.02)
        c.close()

    t = threading.Thread(target=lane)
    t.start()
    time.sleep(0.3)
    assert asked == [8] and t.is_alive()  # a whole batch at once; the other two posts wait for company
    _posts(con, [f"b{i}" for i in range(7)])
    time.sleep(0.3)
    assert asked == [8, 8]
    read.set()
    t.join(5)
    assert asked == [8, 8, 1] and not t.is_alive()
    assert con.execute("SELECT COUNT(*) FROM posts WHERE extracted=0").fetchone()[0] == 0


def test_a_batch_that_fails_early_is_tried_again_at_the_end(con, monkeypatch):
    from agenda import events
    _posts(con, [f"a{i}" for i in range(8)])
    read, calls = threading.Event(), []

    def ask(rows, today, names=()):
        calls.append(len(rows))
        if len(calls) == 1:
            read.set()
            raise RuntimeError("Claude no responde")
        return {"events": []}, None

    monkeypatch.setattr(events, "_ask_posts", ask)
    events.extract_ig(con, log=lambda *a: None, until=read, every=0.01)
    assert calls == [8, 8]
    assert con.execute("SELECT COUNT(*) FROM posts WHERE extracted=0").fetchone()[0] == 0


def test_two_lanes_storing_the_same_show_at_once_store_it_once(tmp_path):
    from agenda import db
    fresh_db(tmp_path / "agenda.db").close()
    errors, start = [], threading.Barrier(4)

    def lane(n):
        c = db.sqlite3.connect(tmp_path / "agenda.db", timeout=20)
        c.row_factory = db.sqlite3.Row
        try:
            start.wait()
            for d in range(10, 25):
                day = f"2027-03-{d}"
                db.upsert_event(c, {"key": f"{day}|sala x|{n}", "date": day, "time": "21:00", "title": "Avulsed", "artists": ["Avulsed"],
                                    "venue": "Sala X", "city": "Granada", "province": "Granada", "genres": ["metal"], "fit": 3},
                                {"type": "web", "url": f"https://{n}.es/{d}", "account": str(n)})
                c.commit()
        except Exception as e:  # noqa: BLE001
            errors.append(e)
        c.close()

    ts = [threading.Thread(target=lane, args=(n,)) for n in range(4)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    c = db.sqlite3.connect(tmp_path / "agenda.db")
    assert not errors and c.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 15


def test_first_time_sites_go_by_the_scene_not_by_province_name(con, monkeypatch):
    # 2026-12-22: Sevilla, Valencia, Zaragoza waited behind every new site of A Coruña… ('Sala Palo Palo', never read)
    from agenda import budget
    venues.ensure_schema(con)
    for i, (name, prov, fit) in enumerate([("Auditorio", "A Coruña", 1), ("Bar", "Sevilla", 2), ("Sala", "Zaragoza", 3)], 1):
        con.execute("INSERT INTO orgs(id, key, name, kind, province, fit) VALUES (?,?,?,'venue',?,?)", (i, name.lower(), name, prov, fit))
        con.execute("INSERT INTO venue_sites (name, province, site, auto, org_id) VALUES (?,?,?,1,?)", (name, prov, f"https://{i}.es/", i))
    con.commit()
    left = [2]
    monkeypatch.setattr(venues, "load", lambda c: None)
    monkeypatch.setattr(budget, "try_take", lambda k: left.__setitem__(0, left[0] - 1) or left[0] >= 0)
    read = []
    monkeypatch.setattr(venues, "_crawl_one", lambda c, v, *a: read.append(v["name"]) or {})
    venues.crawl(con, log=lambda *a: None)
    assert sorted(read) == ["Bar", "Sala"]
