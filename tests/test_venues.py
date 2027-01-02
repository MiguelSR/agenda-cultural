"""Reading venue websites: event pages beyond what an infinite-scroll agenda shows, from the sitemap."""
import json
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
<url><loc>https://sala.test/evento/jam/2027-05-20/</loc></url>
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
                   "https://sala.test/evento/sin-fecha/",          # past, old undated and news left out
                   "https://sala.test/evento/jam/2027-05-20/"]     # after the undated: beyond SOON_DAYS
    assert "https://sala.test/post-sitemap1.xml" not in fetched     # only sitemaps named like events


def test_sitemap_only_in_the_agendas_event_folder(monkeypatch):
    fake_site(monkeypatch, {"https://sala.test/sitemap.xml": EVENTS})
    assert venues.sitemap_events("https://sala.test/", [], "2026-12-06") == []   # nothing to compare with
    apolo = "https://www.sala-apolo.com/es/evento/brighton-64-20261212-7248"
    assert venues._parent(apolo) == "sala-apolo.com/es/evento/"
    assert venues._parent("https://sala.test/evento/jam/2026-12-09/") == "sala.test/evento/"
    assert venues.DATE_IN_URL.search(apolo).groups() == ("2026", "12", "12")


def test_paginated_agenda_gives_the_next_pages_event_links(monkeypatch):
    # owner, 2026-12-06: Clamores' /livemusic lists 20 shows, then '?7638fa97_page=2'
    p2 = ('<a href="/eventos/tricoderma-punk">Tricoderma</a><a href="/contacto">c</a>'
          '<a href="/livemusic?7638fa97_page=3">3</a>')
    p3 = '<a href="/eventos/verbena-animal">Verbena Animal</a>'
    fetched = fake_site(monkeypatch, {"https://sala.test/livemusic?7638fa97_page=2": p2,
                                      "https://sala.test/livemusic?7638fa97_page=3": p3})
    first = '<a href="/eventos/degala">Degala</a><a href="?7638fa97_page=2">Siguiente</a>'
    v = {}
    got = venues._more_pages(v, first, "https://sala.test/livemusic", ["https://sala.test/eventos/degala"])
    assert got == ["https://sala.test/eventos/tricoderma-punk", "https://sala.test/eventos/verbena-animal"]
    assert v["listing"]["https://sala.test/eventos/tricoderma-punk"] == "Tricoderma"
    assert len(fetched) == 2


def test_home_with_featured_shows_still_leads_to_the_agenda(monkeypatch):
    # owner, 2026-12-06: Baluarte, Berlín, JJ Taberna were read from the few shows on their home page
    fake_site(monkeypatch, {
        "https://sala.test/": '<a href="/evento/destacado">Destacado</a><a href="/agenda">Agenda</a>',
        "https://sala.test/agenda": '<a href="/evento/destacado">D</a><a href="/evento/otro">Otro</a>'})
    answers = iter([{"event_urls": ["https://sala.test/evento/destacado"], "agenda_url": "https://sala.test/agenda",
                     "events_on_page": False},
                    {"event_urls": ["https://sala.test/evento/destacado", "https://sala.test/evento/otro"],
                     "agenda_url": "", "events_on_page": False}])
    monkeypatch.setattr(venues.llm, "ask", lambda *a, **k: next(answers))
    v = {"name": "Sala", "province": "Granada", "kind": "venue", "site": "https://sala.test/", "agenda_url": None}
    assert venues._event_links(v, "2026-12-06", print) == ["https://sala.test/evento/destacado",
                                                           "https://sala.test/evento/otro"]
    assert v["agenda_url"] == "https://sala.test/agenda"      # learnt: next time straight there


def test_pagination_parameters():
    # owner, 2026-12-06: Kafe Antzokia pages its agenda with '?pno=5'
    for u in ("https://s.test/agenda/?pno=5", "https://s.test/livemusic?7638fa97_page=2", "https://s.test/eventos/page/2/",
              "https://s.test/agenda?page=3&lang=es", "https://s.test/agenda/?paged=2", "https://s.test/pagina/2"):
        assert venues.PAGED.search(u), u
    for u in ("https://s.test/evento/2026-12-09/", "https://s.test/?id=7", "https://s.test/top-10-pages/"):
        assert not venues.PAGED.search(u), u


def test_listing_follows_its_next_pages(monkeypatch):
    # owner, 2026-12-06: Córdoba Rock's agenda goes on in ?pag=2, ?pag=3…
    from agenda import listings
    pages = {"https://cr.test/conciertos/?pag=2": '<p>Los Barones + Caín, Motril</p><a href="/conciertos/?pag=3">3</a>',
             "https://cr.test/conciertos/?pag=3": '<p>Zhötal, Burjassot</p><a href="/conciertos/?pag=2">2</a>'}
    monkeypatch.setattr(listings, "fetch", lambda u: (pages[u], u) if u in pages else None)
    first = '<p>Avulsed, Granada</p><a href="/conciertos/?mes=2027-01">enero</a><a href="/conciertos/?pag=2">2</a>'
    text = listings.read_all("https://cr.test/conciertos/", first)
    assert "Avulsed" in text and "Los Barones" in text and "Zhötal" in text


def test_share_image_keeps_posters_with_default_in_the_path():
    # owner, 2026-12-07: many shows without image; Apolo's posters were dropped as logos
    page = lambda u: f'<meta property="og:image" content="{u}">'
    apolo = "https://www.sala-apolo.com/uploads/media/default/0001/12/thumb_11761_default_card.jpeg"
    assert venues.share_image(page(apolo), apolo) == apolo
    for bad in ("https://a.es/img/logo.png", "https://a.es/default.jpg", "https://a.es/u/no-image.png"):
        assert venues.share_image(page(bad), bad) is None


def test_json_listing_and_accented_pages():
    # owner, 2026-12-10: zgzenvivo.es builds its agenda from a JSON file; aragonenvivo.com pages as /página/2/
    import json
    from agenda import listings
    raw = json.dumps({"t": "x", "AG": [
        {"date": "2099-12-18", "time": "20:00", "band": "LÁGRIMAS DE MERMELADA", "support": "Los Furtivos",
         "venue": "La Casa del Loco", "city": "Zaragoza", "genre": "Garage Rock", "estilo": ""},
        {"date": "2000-01-01", "band": "Old", "venue": "X", "city": "Zaragoza"},
        {"date": "2099-12-19", "band": "Navidad", "venue": "Plaza", "city": "Zaragoza", "news": 1}]})
    assert listings.json_listing(raw) == \
        "2099-12-18 20:00 | LÁGRIMAS DE MERMELADA + Los Furtivos | La Casa del Loco, Zaragoza | Garage Rock"
    page = '<a href="https://aragonenvivo.com/eventos/lista/p%C3%A1gina/2/">Siguiente</a>'
    assert listings.next_page(page, "https://aragonenvivo.com/eventos/lista/") == \
        "https://aragonenvivo.com/eventos/lista/p%C3%A1gina/2/"


def test_elementor_page_links():
    # RocknRolla (Granada; owner, 2026-12-10): Elementor's '?e-page-c1a1d35=2' is its agenda's next page
    from agenda import venues
    assert venues.PAGED.search("https://rocknrollagranada.es/conciertos/?e-page-c1a1d35=2")[1] == "2"


def test_event_page_structured_data_goes_with_its_text():
    # El Tren's Non Servium page (owner, 2026-12-10): 'Ene 23 2027' and a tour's other cities in the text; the
    # date is in its JSON-LD, so Claude gets it too
    from agenda import venues
    page = ('<script type="application/ld+json">{"@context":"https://schema.org","@type":"Event","name":"NON SERVIUM",'
            '"startDate":"2027-01-23"}</script><p>Girona y Santurtzi</p>')
    assert "NON SERVIUM, 2027-01-23" in venues._listing({}, "https://x/events/non-servium/", page)


def test_a_night_after_midnight_has_the_day_it_is_announced_for():
    # PUBLÏC CLUB, Oviedo (2026-12-23): 'Noche de Reyes · 5 de enero', data 2027-01-06T00:00, was stored on the 6th
    from agenda import structured
    page = ('<title>{}</title><script type="application/ld+json">{{"@type":"MusicEvent","name":"X","startDate":"{}"}}</script>')
    read = lambda title, start: [(i["date"], i["time"]) for i in structured._jsonld(page.format(title, start))]
    assert read("X · 5 de enero de 2027", "2027-01-06T00:00:00+01:00") == [("2027-01-05", "00:00")]
    assert read("X · 31 de diciembre de 2026", "2027-01-01T01:00:00+01:00") == [("2026-12-31", "01:00")]
    assert read("X · 6 de enero de 2027", "2027-01-06T01:00:00+01:00") == [("2027-01-06", "01:00")]
    assert read("X", "2027-01-06T01:00:00+01:00") == [("2027-01-06", "01:00")]
    assert read("X · 5 de enero", "2027-01-06T21:00:00+01:00") == [("2027-01-06", "21:00")]
    # Siroco (2026-12-24): only under the heading, 'Sábado 26 de diciembre de 2026 … Inicio 00:30', data of the 27th
    body = lambda day: "Siroco</title><h1>Gusano Club</h1><p>" + day + " de 2026</p><p>Próximo: 27 de diciembre</p><title>"
    assert read(body("Sábado 26 de diciembre"), "2026-12-27T00:30:00+01:00") == [("2026-12-26", "00:30")]
    assert read(body("Domingo 27 de diciembre"), "2026-12-27T00:30:00+01:00") == [("2026-12-27", "00:30")]


def test_local_hour_labelled_as_utc():
    # Fórum Evolución, Burgos (2026-12-17): '18/12/26 - 19:30' on the page, 19:30+00:00 in its data, stored as 20:30
    from agenda import structured
    page = """<script type="application/ld+json">{"@type": "Event", "name": "Estrella Morente",
      "startDate": "2026-12-18T19:30:00+00:00"}</script><p>18/12/26 - %s</p>"""
    assert structured._jsonld(page % "19:30")[0]["time"] == "19:30"
    assert structured._jsonld(page % "20:30 h")[0]["time"] == "20:30"  # really UTC
    assert structured._jsonld(page % "")[0]["time"] == "20:30"  # nothing seen: what the data says


def test_promoter_tour_page_without_towns_gives_no_show(con, monkeypatch):
    # 2026-12-18: HFMN Crew's tour page for Ignite gave a show at venue 'Ignite' with no town, put in Barcelona
    # (the agency's), beside the real dates in Donostia and Oviedo; a venue's own page stays in its province
    venues.ensure_schema(con)
    ev = {"date": "2099-01-06", "time": None, "title": "IGNITE", "artists": ["Ignite"], "venue": "Ignite",
          "city": None, "province": None, "price": None, "genres": ["punk"], "fit": 3, "description": ""}
    answer = {"pages": [{"url": "https://p.test/ignite", "events": [ev], "promoters": []}]}
    monkeypatch.setattr(venues.llm, "ask", lambda *a, **k: answer)
    pages = [{"url": "https://p.test/ignite", "text": "IGNITE on tour"}]
    venues._extract(con, {"name": "HFMN CREW", "province": "Barcelona", "kind": "promoter", "ig": None}, pages, "2099-01-01")
    assert con.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 0
    venues._extract(con, {"name": "Sala X", "province": "Granada", "kind": "venue", "ig": None}, pages, "2099-01-01")
    assert con.execute("SELECT province FROM events").fetchone()[0] == "Granada"


def test_utc_with_milliseconds_is_madrid_time():
    # 2026-12-21, review's doubts: Mardi Gras's 'Punk Para Perretes' (page 22:30) was stored at 21:30
    from agenda import structured
    assert structured._when("2026-12-26T21:30:00.000Z") == ("2026-12-26", "22:30")
    assert structured._when("2026-07-26T19:30:00.5+00:00") == ("2026-07-26", "21:30")


def test_a_listing_is_read_and_its_shows_stored(con, monkeypatch):
    # 2026-12-22: the whole step failed on a wrong variable name, and no test read a listing to the end
    from agenda import listings, llm
    monkeypatch.setattr(listings, "load", lambda: [{"name": "Metal Web", "url": "https://mw.test/agenda"}])
    monkeypatch.setattr(listings, "fetch", lambda u: ("<p>14/03/2027 Avulsed, Sala X, Granada</p>", u))
    ev = {"date": "2027-03-14", "time": "21:00", "title": "Avulsed", "artists": ["Avulsed"], "venue": "Sala X", "city": "Granada",
          "province": "Granada", "genres": ["metal"], "subgenres": [], "price": None, "fit": 3, "description": None}
    monkeypatch.setattr(llm, "ask", lambda *a, **k: {"events": [ev]})
    said = []
    stats = listings.crawl(con, log=said.append)
    assert (stats["listings"], stats["events"]) == (1, 1), said
    assert con.execute("SELECT title FROM events").fetchone()[0] == "Avulsed"
    assert listings.crawl(con, log=said.append, force=True)["chunks"] == 0  # the same text isn't asked again


def test_an_agencys_tours_keep_their_band_and_only_spain():
    # Swamp Booking (owner, 2026-12-26)
    from agenda import listings
    row = lambda d, c, v, k: (f'<tr class="gigpress-row active"><td class="gigpress-date">{d}\t</td><td class="gigpress-city">{c}</td>'
                              f'<td class="gigpress-venue">{v}</td><td class="gigpress-country">{k}</td></tr>')
    head = lambda n: f'<h3 class="gigpress-artist-heading" id="a">{n}\t<span class="x"><a>RSS</a></span></h3><table>'
    page = (head("Adult.") + row("10/03/99", "Belgrade", "Klub", "Serbia") + "</table>" + head("Ak&#8217;Chamel")
            + row("17/03/99", "Bilbao", "Kafe Antzokia", "Spain") + row("17/03/20", "Vigo", "La Fábrica", "Spain") + "</table>")
    assert listings.tour_listing(page) == "2099-03-17 | Ak’Chamel | Kafe Antzokia | Bilbao"


def test_zgz_en_vivos_rss_gives_each_show_its_page(con, monkeypatch):
    # owner, 2026-12-26: "sisi pon RSS así tenemos enlaces a las fichas"
    from agenda import listings, llm
    base = "https://zgzenvivo.es/concierto/"
    item = lambda name, slug, facts: (f"<item><title>{name} · Sala López · 9/1</title><link>{base}{slug}/</link>"
                                      f"<description>{facts} — Agenda completa en ZGZ en vivo: {base}{slug}/</description></item>")
    raw = "<rss><channel><title>ZGZ</title>" + item("Drugos · Inverfest", "drugos-2099-01-09", "viernes 9 de enero de 2099, 20:00 · "
          "Sala López (Zaragoza) · Desde 17,50 € · Rock, Pop") + item("Uno &amp; Dos", "uno-2099-01-10", "sábado 10 de enero de 2099 · "
          "Sala López (Zaragoza)") + item("Viejo", "viejo-2000-01-10", "lunes 10 de enero de 2000 · Sala López (Zaragoza)") + "</channel></rss>"
    assert listings.rss_listing(raw).split("\n") == [
        f"2099-01-09 20:00 | Drugos · Inverfest | Sala López (Zaragoza) | Desde 17,50 € | Rock, Pop | {base}drugos-2099-01-09/",
        f"2099-01-10 | Uno & Dos | Sala López (Zaragoza) | {base}uno-2099-01-10/"]
    ev = lambda name, slug, day: {"post": slug, "date": day, "time": None, "title": name, "artists": [name], "venue": "Sala López",
                                  "city": "Zaragoza", "province": "Zaragoza", "genres": ["rock"], "subgenres": [], "price": None, "fit": 2,
                                  "description": None}
    monkeypatch.setattr(listings, "load", lambda: [{"name": "ZGZ en vivo", "url": "https://zgzenvivo.es/rss.xml"}])
    monkeypatch.setattr(listings, "fetch", lambda u: (raw, u))
    # it was stored from their data file, with their home page; the wrong day isn't believed, nor a page that isn't in the text
    from agenda.db import upsert_event
    upsert_event(con, listings._clean(ev("Drugos", "", "2099-01-09")), {"type": "web", "url": "https://zgzenvivo.es/", "account": "ZGZ en vivo"})
    monkeypatch.setattr(llm, "ask", lambda *a, **k: {"events": [
        ev("Drugos", base + "drugos-2099-01-09/", "2099-01-08"), ev("Inventado", base + "otro-2099-01-11/", "2099-01-11")]})
    asked = []
    first = llm.ask
    monkeypatch.setattr(llm, "ask", lambda p, *a, **k: asked.append(p) or (first(p) if len(asked) == 1 else {"events": []}))
    listings.crawl(con, log=lambda *a: None)
    assert len(asked) == 2 and "uno-2099" in asked[1] and "drugos-2099" not in asked[1]  # the one left out, asked again
    (r,) = con.execute("SELECT date, time, sources FROM events").fetchall()
    assert r["date"] == "2099-01-09"
    assert [s["url"] for s in json.loads(r["sources"])] == [base + "drugos-2099-01-09/"]


def test_a_show_cut_between_two_parts_is_read_whole(con, monkeypatch):
    # owner, 2026-12-25: Meshuggah at El Tren: a part began with the place of the show before, and each took its neighbour's
    from agenda import listings, llm
    shows = [f"{d}\nmarzo\n2099\nBANDA {d}\nCIUDAD {d} - SALA {d}" for d in range(1, 29)]
    monkeypatch.setattr(listings, "CHUNK_MIN", 200)
    monkeypatch.setattr(listings, "CHUNK_MAX", 230)
    monkeypatch.setattr(listings, "load", lambda: [{"name": "Metal Web", "url": "https://mw.test/agenda"}])
    monkeypatch.setattr(listings, "fetch", lambda u: ("<br>".join("\n".join(shows).split("\n")), u))
    asked = []
    monkeypatch.setattr(llm, "ask", lambda p, *a, **k: asked.append(p) or {"events": []})
    listings.crawl(con, log=lambda *a: None)
    text = [json.loads(p[p.index('{"before"'):p.rindex("}") + 1]) for p in asked]
    assert len(text) > 2
    for show in shows:
        assert any(show in "\n".join(x for x in t.values() if x) for t in text), show


def test_page_images_leaves_a_silent_site_and_does_not_ask_every_day(con, monkeypatch):
    # 2026-12-22: 101 minutes for no image, waiting for a site that didn't answer
    import datetime as dt
    import json
    import urllib.error
    venues.ensure_schema(con)
    day = (dt.date.today() + dt.timedelta(days=5)).isoformat()
    urls = [f"https://mudo.es/{i}" for i in range(5)] + ["https://sala.es/a", "https://sala.es/b", "https://ventaoficial.es/c/x"]
    for i, u in enumerate(urls):
        con.execute("INSERT INTO events(key, date, title, fit, sources) VALUES (?,?,?,2,?)", (f"k{i}", day, u, json.dumps([{"type": "web", "url": u}])))
        con.execute("INSERT INTO venue_pages VALUES (?,?,?,1,'[]')", (u, "v", 1.0))
    asked = []

    def fetch(u):
        asked.append(u)
        if "mudo" in u:
            raise urllib.error.URLError("timed out")
        return ('<meta property="og:image" content="https://sala.es/cartel-a.jpg">' if u.endswith("/a") else ""), u

    monkeypatch.setattr(venues, "fetch", fetch)
    assert venues.page_images(con, log=lambda *a: None) == 1
    assert sum("mudo" in u for u in asked) == 2 and not any("ventaoficial" in u for u in asked)
    asked.clear()
    venues.page_images(con, log=lambda *a: None)
    assert "https://sala.es/b" not in asked  # looked at today, nothing there


def test_venta_oficial_pictures_are_dropped(con):
    from agenda import db
    con.execute("INSERT INTO events(key, date, title, fit, sources, image_url) VALUES ('k', '2099-01-01', 'X', 2, '[]',"
                " 'https://ventaoficial.es/wp-content/uploads/vo-fotos/x.webp')")
    db.fix_images(con)
    assert con.execute("SELECT image_url FROM events").fetchone()[0] is None


def test_more_claude_calls_only_while_the_queue_of_websites_lasts(con, monkeypatch, tmp_path):
    # owner, 2026-12-23: "cuando vaciemos la cola vuelves a bajar el tope de llamadas"
    from agenda import budget
    monkeypatch.setattr(budget, "LIMITS", dict(budget.LIMITS))
    monkeypatch.setattr(budget, "FILE", tmp_path / "budget.json")
    monkeypatch.delenv("AGENDA_BUDGET_CLAUDE", raising=False)
    con.execute("DELETE FROM venue_sites")
    assert budget.for_the_queue(con, "2026-12-24") == 800
    con.executemany("INSERT INTO venue_sites (name, province, site) VALUES (?, 'Madrid', ?)",
                    [(f"Sala {i}", f"https://s{i}.es/") for i in range(30)])
    assert budget.for_the_queue(con, "2027-01-01") == 800
    assert budget.for_the_queue(con, "2026-12-24") == 1000
    # the same day's second part keeps it, though the first has emptied the queue; the next day doesn't
    con.execute("DELETE FROM venue_sites")
    assert budget.for_the_queue(con, "2026-12-24") == 1000
    budget.FILE.unlink()
    budget.LIMITS["claude"] = 800
    assert budget.for_the_queue(con, "2026-12-25") == 800


def test_a_sites_front_page_is_not_a_show(monkeypatch):
    # 2027-01-02: Jimmy Jazz Gasteiz's '/' and '/eu/' were read as event pages, each show with the date of the one before
    for u in ("https://jj.test/", "https://jj.test", "https://jj.test/eu/", "https://jj.test/es"):
        assert venues.HOME.search(u), u
    for u in ("https://jj.test/kop/", "https://jj.test/es/kop", "https://jj.test/?evento=7", "https://jj.test/agenda/"):
        assert not venues.HOME.search(u), u
    monkeypatch.setattr(venues, "fetch", lambda u: ('<a href="/">Inicio</a><a href="/eu/">Euskara</a><a href="/kop/">Kop</a>', u))
    monkeypatch.setattr(venues.llm, "ask", lambda *a, **k: {"event_urls": ["https://jj.test/", "https://jj.test/eu/", "https://jj.test/kop/"],
                                                            "agenda_url": "", "events_on_page": False})
    v = {"name": "JJ", "kind": "venue", "province": "Álava", "site": "https://jj.test/", "agenda_url": "https://jj.test/agenda/"}
    assert venues._event_links(v, "2027-01-02", print) == ["https://jj.test/kop/"]
    assert "never give a show the date of the one before it" in venues.PAGES_PROMPT
