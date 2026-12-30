"""Shows whose venue took their page away (agenda/gone.py; owner, 2026-12-24: LaFarsa at RocknRolla)."""
import json
import urllib.error

import pytest

from agenda import gone, review


@pytest.fixture
def site(con, monkeypatch):
    """Three shows with a page each at one venue; `site.missing` are its 404s, and time passes with `site.days`."""
    class Site:
        missing, days, asked = set(), 0, []
    con.execute("INSERT INTO venue_sites(name, province, site) VALUES ('Rock','Granada','https://rock.example/')")
    for k, extra in (("a", []), ("b", [{"type": "cc", "url": "https://conciertos.club/b"}]), ("c", [])):
        u = f"https://rock.example/{k}"
        once = [{"type": "web", "url": f"https://union25.org/concierto/{k}"}]
        con.execute("INSERT INTO events(key, date, fit, title, artists, genres, sources) VALUES (?,'2099-01-01',2,?,'[]','[]',?)",
                    (k, k, json.dumps([{"type": "web", "url": u}] + once + extra)))
        con.execute("INSERT INTO venue_pages(url, venue, fetched, events) VALUES (?,'Rock',1,1)", (u,))

    def fetch(url):
        Site.asked.append(url)
        if url in Site.missing:
            raise urllib.error.HTTPError(url, 404, "Not Found", None, None)
        return "<html>", url

    real = gone.time.time
    Site.missing, Site.asked, Site.days = set(), [], 0
    monkeypatch.setattr(gone.time, "time", lambda: real() + Site.days * 86400)
    monkeypatch.setattr(gone.venues, "fetch", fetch)
    return Site


def fits(con):
    return {k: f for k, f in con.execute("SELECT key, fit FROM events")}


def run(con):
    return gone.crawl(con, log=lambda s: None)


def test_a_show_whose_page_is_gone_twice_is_hidden_and_comes_back_with_it(con, site):
    run(con)
    site.missing, site.days = {"https://rock.example/a", "https://rock.example/b"}, 11
    run(con)
    assert fits(con) == {"a": 2, "b": 2, "c": 2}  # once may be a slip
    site.days = 12
    assert run(con)["hidden"] == 1
    assert fits(con) == {"a": 0, "b": 2, "c": 2}
    assert [f["key"] for f in review.open_flags(con)] == ["b"]  # another source has it: a doubt, not a removal
    con.execute("UPDATE events SET fit=2 WHERE key='a'")  # a source read again
    review.reapply(con)
    assert fits(con)["a"] == 0
    site.missing, site.days = set(), 14
    assert run(con)["back"] == 1
    review.reapply(con)
    assert fits(con)["a"] == 2


def test_a_site_that_is_down_or_changed_its_addresses_removes_nothing(con, site):
    site.missing = {f"https://rock.example/{k}" for k in ("a", "b", "c", "")}
    run(con); site.days = 2; run(con); site.days = 4
    assert run(con)["hidden"] == 0 and set(fits(con).values()) == {2}
    assert gone.look_host([]) == {}


def test_pages_are_not_asked_for_every_day(con, site):
    run(con)
    n = len(site.asked)
    site.days = 1
    run(con)
    assert len(site.asked) == n == 3


def test_many_pages_gone_at_once_is_a_new_website(monkeypatch):
    monkeypatch.setattr(gone, "look", lambda u: "ok" if u.endswith("9") else "gone")
    assert gone.look_host([f"https://x.example/{i}" for i in range(10)]) == {"https://x.example/9": "ok"}


def test_a_page_with_several_prices_says_from(site, con, monkeypatch):
    """Owner, 2026-12-30: Independance's New Year's Eve said 25 €, the cheapest of four tickets, already sold out."""
    from agenda import db
    offer = lambda p: {"@type": "Product", "name": f"x {p}", "offers": {"@type": "Offer", "price": p}}
    ld = [{"@type": "Event", "name": "a", "offers": {"@type": "Offer", "price": 25.0}},
          {"@type": "ProductGroup", "name": "a", "hasVariant": [offer("25.00"), offer("50.00"), offer("250.00")]}]
    monkeypatch.setattr(gone.venues, "fetch", lambda u: (f'<script type="application/ld+json">{json.dumps(ld)}</script>'
                                                         if u.endswith("/a") else "<html>", u))
    con.execute("UPDATE events SET price='25 €'")
    gone.crawl(con, log=lambda *_: None)
    db.from_prices(con)
    assert dict(con.execute("SELECT key, price FROM events")) == {"a": "Desde 25 €", "b": "25 €", "c": "25 €"}
