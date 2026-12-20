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
