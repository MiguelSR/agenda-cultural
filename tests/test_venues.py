"""Reading venue websites: event pages beyond what an infinite-scroll agenda shows, from the sitemap."""
import urllib.robotparser

from agenda import venues

INDEX = """<?xml version="1.0"?><sitemapindex>
<sitemap><loc>https://sala.test/post-sitemap1.xml</loc></sitemap>
<sitemap><loc>https://sala.test/tribe_events-sitemap1.xml</loc></sitemap>
</sitemapindex>"""
EVENTS = """<?xml version="1.0"?><urlset>
<url><loc>https://sala.test/evento/jam/2026-12-01/</loc><lastmod>2025-08-23</lastmod></url>
<url><loc>https://sala.test/evento/jam/2026-12-20/</loc><lastmod>2025-08-23</lastmod></url>
<url><loc>https://sala.test/evento/love-of-lesbian/2026-12-28/</loc></url>
<url><loc>https://sala.test/evento/brighton-64/2026-12-12/</loc></url>
<url><loc>https://sala.test/evento/sin-fecha/</loc><lastmod>2026-11-30</lastmod></url>
<url><loc>https://sala.test/evento/viejo-sin-fecha/</loc><lastmod>2024-01-01</lastmod></url>
<url><loc>https://sala.test/noticias/algo/</loc><lastmod>2026-12-01</lastmod></url>
</urlset>"""


def fake_site(monkeypatch, files):
    rp = urllib.robotparser.RobotFileParser()
    rp.parse([])
    monkeypatch.setitem(venues._robots, "https://sala.test", rp)
    fetched = []

    def fetch(url):
        fetched.append(url)
        return (files[url], url) if url in files else None
    monkeypatch.setattr(venues, "fetch", fetch)
    return fetched


def test_sitemap_gives_upcoming_event_pages_soonest_first(monkeypatch):
    # owner, 2026-12-06: Apolo's agenda scrolls forever (its /load-events is disallowed); its sitemap lists them all
    fetched = fake_site(monkeypatch, {"https://sala.test/sitemap.xml": INDEX,
                                      "https://sala.test/tribe_events-sitemap1.xml": EVENTS})
    got = venues.sitemap_events("https://sala.test/", ["https://sala.test/evento/jam/2026-12-09/"], "2026-12-06")
    assert got == ["https://sala.test/evento/brighton-64/2026-12-12/",
                   "https://sala.test/evento/jam/2026-12-20/",
                   "https://sala.test/evento/love-of-lesbian/2026-12-28/",
                   "https://sala.test/evento/sin-fecha/"]          # past, old undated and news left out
    assert "https://sala.test/post-sitemap1.xml" not in fetched     # only sitemaps named like events


def test_sitemap_only_in_the_agendas_event_folder(monkeypatch):
    fake_site(monkeypatch, {"https://sala.test/sitemap.xml": EVENTS})
    assert venues.sitemap_events("https://sala.test/", [], "2026-12-06") == []   # nothing to compare with
    apolo = "https://www.sala-apolo.com/es/evento/brighton-64-20261212-7248"
    assert venues._parent(apolo) == "sala-apolo.com/es/evento/"
    assert venues._parent("https://sala.test/evento/jam/2026-12-09/") == "sala.test/evento/"
    assert venues.DATE_IN_URL.search(apolo).groups() == ("2026", "12", "12")
