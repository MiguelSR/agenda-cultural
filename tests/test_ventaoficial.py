"""ventaoficial.es (owner, 2026-12-19): a page per show, read with code; facts only."""
import json

from agenda import llm, tickets, ventaoficial as vo


def page(kind="MusicEvent", town="Marinaleda", genre="", venue="Sala Palo Palo"):
    ld = {"@context": "https://schema.org", "@graph": [{"@type": "WebPage"}, {
        "@type": kind, "name": f"sprgrs + Tzetze + SecoSecoSeco en {town}", "startDate": "2099-01-22T21:00:00+01:00",
        "location": {"@type": "Place", "name": venue, "address": {"@type": "PostalAddress", "addressLocality": town}},
        "performer": {"@type": "MusicGroup", "name": "sprgrs + Tzetze + SecoSecoSeco"},
        "image": "https://ventaoficial.es/wp-content/uploads/vo-fotos/x.webp", "description": "Su texto, que no es nuestro.",
        "offers": {"@type": "Offer", "price": 11.72,
                   "url": "https://entrance.es/events/sprgrs-22-enero?utm_source=ventaoficial&utm_medium=referral"}}]}
    g = f'<a href="https://ventaoficial.es/genero/{genre}/">x</a>' if genre else ""
    return f'<html><script type="application/ld+json">{json.dumps(ld)}</script>{g}</html>'


URL = "https://ventaoficial.es/c/sprgrs-tzetze-secosecoseco-marinaleda-enero-2099/"


def test_a_show_page_gives_facts_only():
    ev = vo.parse(page(), URL)
    assert (ev["date"], ev["time"], ev["title"], ev["venue"], ev["city"]) == \
        ("2099-01-22", "21:00", "sprgrs + Tzetze + SecoSecoSeco", "Sala Palo Palo", "Marinaleda")
    assert ev["artists"] == ["sprgrs", "Tzetze", "SecoSecoSeco"] and ev["price"] == "Desde 11,72 €"
    assert ev["image_url"] is None and ev["description"] is None  # its legal notice: no pictures, no texts
    assert ev["tickets"] == "https://entrance.es/events/sprgrs-22-enero"  # the shop, without its referral
    assert vo.parse(page(venue="Teatro Calderón."), URL)["venue"] == "Teatro Calderón"


def test_theatre_and_comedy_are_left_out():
    assert vo.parse(page("ComedyEvent"), URL) is None and vo.parse(page("TheaterEvent"), URL) is None


def test_its_catch_all_genre_is_left_to_the_styles_step():
    assert vo.parse(page(genre="rock-indie"), URL)["genres"] == ["otros"]
    assert vo.parse(page(genre="metal"), URL)["genres"] == ["metal"]


def test_dates_in_its_addresses():
    assert vo.url_date("https://ventaoficial.es/c/yo-solita-madrid-20-diciembre-2026/") == "2026-12-20"
    assert vo.url_date("https://ventaoficial.es/c/basht-madrid-agosto-2027/") == "2027-08-01"
    assert vo.url_date("https://ventaoficial.es/c/king-sapo-en-madrid/") is None


def test_crawl_places_towns_and_reads_each_page_once(con, monkeypatch):
    madrid = URL.replace("marinaleda", "madrid")
    pages = {vo.SITEMAP: "<loc>https://ventaoficial.es/conciertos-sitemap1.xml</loc>",
             "https://ventaoficial.es/conciertos-sitemap1.xml":
                 f"<loc>{URL}</loc><loc>{madrid}</loc><loc>https://ventaoficial.es/c/x-madrid-1-enero-2000/</loc>",
             URL: page(), madrid: page(town="Madrid", venue="Sala Nazca").replace("sprgrs + Tzetze + SecoSecoSeco", "King Sapo")}
    fake = lambda u: (pages[u], u) if u in pages else None
    asked = []
    monkeypatch.setattr(llm, "ask", lambda prompt, schema, **k: asked.append(prompt) or
                        {"towns": [{"town": "Marinaleda", "province": "Sevilla"}]})
    assert vo.crawl(con, log=lambda *a: None, fetch=fake)["events"] == 2
    assert len(asked) == 1 and "Madrid" not in asked[0]  # a province's own town needs no question
    assert dict(con.execute("SELECT venue, province FROM events").fetchall()) == \
        {"Sala Palo Palo": "Sevilla", "Sala Nazca": "Madrid"}
    assert vo.crawl(con, log=lambda *a: None, fetch=fake)["pages"] == 0
    src = json.loads(con.execute("SELECT sources FROM events WHERE venue='Sala Nazca'").fetchone()[0])[0]
    assert src["account"] == "Venta Oficial" and tickets.clean(src["tickets"]) == src["tickets"]
