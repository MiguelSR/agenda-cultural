"""union25.org (owner, 2026-12-10): a page per show, read with code."""
from agenda import db, union25

PAGE = """<html><head><title>Segis + Kaos Urbano en Granada - Sala El Tren | Info y entradas</title></head><body>
<h1>Conciert de Segismundo Toxicómano + Kaos Urbano en Sala El Tren (Granada) · 19 de febrero, 2099</h1>
<p>27,5 €</p><h2>Segis + Kaos Urbano</h2><p>Punk/Ska/Post-punk</p>
<p>Sala/recinto: Sala El Tren</p><p>Población: Granada</p><p>Provincia: Granada (Andalucía)</p>
<p>Fecha: 19 de febrero, 2099</p><p>Hora: 8:00 pm</p>
<script type="application/ld+json">{"@type": "MusicEvent", "image": "https://ik.imagekit.io/union25/Music/x/cartel"}</script>
</body></html>"""
URL = "https://union25.org/concierto/segis-kaos-urbano-granada-19-febrero-2099/"


def test_parse_a_show_page():
    ev = union25.parse(PAGE, URL)
    assert ev["date"] == "2099-02-19" and ev["time"] == "20:00"
    assert ev["artists"] == ["Segismundo Toxicómano", "Kaos Urbano"]
    assert (ev["venue"], ev["city"], ev["province"]) == ("Sala El Tren", "Granada", "Granada")
    assert ev["genres"] == ["punk"] and ev["fit"] == 2 and ev["price"] == "27,5 €"
    # owner, 2026-12-10: its poster is taken (our own copy, like any venue's)
    assert ev["image_url"] == "https://ik.imagekit.io/union25/Music/x/cartel"


def test_styles_and_dates():
    # owner, 2026-12-10: urbana and hip hop show like any other concert; tributes don't
    assert union25.styles("Trap/Hip-hop/Rap/Reggaeton")[1] == 1
    assert union25.styles("Versiones/Tributos")[1] == 0
    assert union25.styles("Metal/Heavy/Hard-rock") == (["metal"], 2)
    assert union25.styles("Pop/rock/Indie/Alternativo")[1] == 1
    assert union25.url_date("https://union25.org/concierto/hard-gz-madrid-18-diciembre-2026/") == "2026-12-18"
    assert union25._time("12:30 am") == "00:30" and union25._time("9:00 pm") == "21:00"


def test_crawl_reads_each_page_once(con):
    pages = {union25.SITEMAP: '<loc>https://union25.org/concierto-sitemap1.xml</loc>',
             "https://union25.org/concierto-sitemap1.xml": f"<loc>{URL}</loc>"
                                                            "<loc>https://union25.org/concierto/x-granada-1-enero-2000/</loc>",
             URL: PAGE}
    fake = lambda u: (pages[u], u) if u in pages else None
    union25.fetch, old = fake, union25.fetch
    try:
        assert union25.upcoming("2026-01-01", fetch=fake) == [URL]
        import agenda.union25 as m
        m.upcoming, up = (lambda today, fetch=fake: [URL]), m.upcoming
        try:
            assert union25.crawl(con, log=lambda *a: None)["events"] == 1
            assert union25.crawl(con, log=lambda *a: None)["pages"] == 0
        finally:
            m.upcoming = up
    finally:
        union25.fetch = old
    assert con.execute("SELECT title FROM events").fetchone()[0] == "Segismundo Toxicómano + Kaos Urbano"


VENUE = """<html><head><title>Sala El Tren en Granada | Conciertos 2026 y Entradas</title></head><body>
<a href="https://www.instagram.com/union25brand/">union25</a>
<p>Salas</p><h1>Sala El Tren</h1><p>Población:</p><p>Granada</p><p>Provincia:</p><p>Granada (Andalucía)</p>
<p>Instagram:</p><a href="https://www.instagram.com/salatren">Instagram</a>
<p>Pagina web:</p><p>https://salaeltren.com/</p></body></html>"""


def test_venue_page_gives_its_website_and_instagram(con):
    """owner, 2026-12-10: union25's venue pages feed the network: website and Instagram of a venue it has."""
    from agenda import orgs
    v = union25.parse_venue(VENUE)
    assert v == {"name": "Sala El Tren", "city": "Granada", "province": "Granada",
                 "instagram": "salatren", "web": "https://salaeltren.com"}
    pages = {union25.VENUE_SITEMAP: "<loc>https://union25.org/sala/sala-el-tren/</loc>",
             "https://union25.org/sala/sala-el-tren/": VENUE}
    assert union25.crawl_venues(con, log=lambda *a: None, fetch=lambda u: (pages[u], u)) == 1
    orgs.ensure_schema(con)
    oid = orgs.upsert(con, "El Tren", "Granada", "venue", origin="event")
    orgs.sync(con, log=lambda *a: None)
    ch = {(t, v) for t, v in con.execute("SELECT type, value FROM channels WHERE org_id=?", (oid,))}
    assert ("web", "https://salaeltren.com") in ch and ("instagram", "salatren") in ch


def test_start_hour_from_the_text_not_the_doors():
    # 2026-12-18: union25's labelled 'Hora' is often when doors open; its text gives the start
    t = lambda body, hora: union25._start("Sala/recinto: X\nHora: …\n" + body + "\nBiografía El inicio a las 11:11", hora)
    assert t("La apertura de puertas tendrá lugar a las 20:00 h y el inicio del espectáculo será a las 21:00 h.", "20:00") == "21:00"
    assert t("el sábado 16 de enero a las 20:00 h (apertura de puertas a las 18:30 horas) en el Movistar Arena.", "18:30") == "20:00"
    assert t("El horario previsto del evento será a las 22:30 horas.", "10:30") == "22:30"
    assert t("a las 20:00 horas, con la apertura de puertas programada a las 19:30 horas.", "20:00") == "20:00"
    assert t("con dos pases exclusivos a las 19:00 h y a las 21:00 h.", "21:00") == "19:00"
    assert t("apertura de puertas a las 22:00 h y primer pase en directo a las 23:30 h.", "22:00") == "23:30"
    assert t("Una noche de rock.", "21:00") == "21:00"
    page = PAGE.replace("<p>Hora: 8:00 pm</p>", "<p>Hora: 8:00 pm</p><p>Apertura de puertas a las 20:00 h e inicio a las 21:00 h.</p>")
    assert union25.parse(page, URL)["time"] == "21:00"
