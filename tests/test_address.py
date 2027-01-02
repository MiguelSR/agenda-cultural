"""Where a venue is, and its page (address.py, hubs._venue_page; owner, 2027-01-02: "mejoremos las fichas de las salas")."""
import json

import pytest

from agenda import address, hubs, pages, review
from tests.test_fests import show
from tests.test_guides import org

TODAY = "2027-01-02"


@pytest.mark.parametrize("text,found", [
    ("📍C/ San Leonardo 40.", ["C/ San Leonardo, 40"]), ("Calle Buen Suceso 8. / Xixón", ["C/ Buen Suceso, 8"]),
    ("Montero Calvo, 2, Valladolid", []), ("📍 Montero Calvo, 2, Valladolid", ["Montero Calvo, 2"]),
    ("📍Ferrerias kalea 27 - Arrasate", ["Ferrerias kalea, 27"]), ("Avda. Almanzora s/n, 18690 Almuñécar", ["Avda. Almanzora, s/n"]),
    ("C/Pedro Antonio de Alarcón nº 61", ["C/ Pedro Antonio de Alarcón, 61"]), ("📍Plaza Mariana Pineda, 18009.", []),
    ("Camiseta Razzmatazz, 27 €", []), ("calle 20:00", []), ("C/ Aguilón 9-28005 Madrid", ["C/ Aguilón, 9"]), ("Avda. de los Guindos 19-952 24 00 00", ["Avda. de los Guindos, 19"]),
    ("C/ Mayor 10-12", ["C/ Mayor, 10-12"]), ("Calle Costanilla de los Ángeles, 20", ["Costanilla de los Ángeles, 20"]), ("C/ Dos de Mayo, 6", ["C/ Dos de Mayo, 6"]), ("RÚA DOS LOUREIROS 16", ["Rúa dos Loureiros, 16"]), ("En la plaza a las 21:30h", []), ("Gran Vía de la Plaça de l'U d'Octubre de 2017", []),
    ("El blues de Chicago en los años 50", []), ("Calle del concierto 5 de enero", []),
])
def test_a_street_and_its_number(text, found):
    assert address.find(text) == found


def test_the_bio_goes_first_and_a_caption_needs_to_repeat_it():
    say = address.of_venue
    assert say(["Rock. C/ Toledo 3"], [], ["Calle Otra 5"] * 9) == ("C/ Toledo, 3", "bio")
    assert say([""], [], ["en C/ Sagasta 14", "Calle Sagasta, 14", "C/ de Sagasta 14, Castelló", "C/ Otra 1"]) == ("C/ Sagasta, 14", "posts")
    assert say([""], [], ["en C/ Sagasta 14"] * 2) is None
    assert say(["C/ Mayor 1 y C/ Feria 2"], [], []) is None  # two places: which one?


def test_a_site_must_name_the_venue_and_its_legal_notice_isnt_asked(monkeypatch):
    from agenda import venues
    asked = []
    html = '<title>{}</title><script type="application/ld+json">{{"streetAddress": "Calle Mayor, 10"}}</script>'
    monkeypatch.setattr(venues, "fetch", lambda u: asked.append(u) or (html.format("Sala Oxido"), u))
    assert address.read_site("https://x.es", "Sala Óxido") == ("C/ Mayor, 10", "https://x.es/")
    assert address.read_site("https://madridenvivo.com", "Jazzville") is None
    monkeypatch.setattr(venues, "fetch", lambda u: asked.append(u) and None)
    address.read_site("https://x.es", "Sala Óxido")
    assert not any("legal" in u for u in asked)


def test_a_venues_page_says_where_it_is_and_what_is_on_this_week(con, tmp_path):
    org(con, 5, "El Estallido", city="Burgos", prov="Burgos", note="Bar de rock y pizza.")
    rows = [show("2027-01-05", "Grupo Uno", ["Grupo Uno"], "El Estallido", "Burgos", "Burgos"),
            show("2027-02-20", "Grupo Dos", ["Grupo Dos"], "El Estallido", "Burgos", "Burgos")]
    for r in rows:
        con.execute("INSERT INTO org_events(org_id, event_key, role) VALUES (5, ?, 'venue')", (r["key"],))
    build = lambda: hubs.Hubs(con, rows, TODAY)
    H = build(); H.write(tmp_path, lambda *a: None)
    page = lambda: (tmp_path / H.org_path[5] / "index.html").read_text()
    assert "Cómo llegar" not in page() and "<title>El Estallido, Burgos: próximos conciertos" in page()
    review.fix(con, "org:5", "address", "C/ Toledo, 3", "su Instagram")
    address.update(con, limit=0, log=lambda *a: None)  # one given by hand stays
    H = build(); H.write(tmp_path, lambda *a: None)
    html = page()
    assert "<title>El Estallido, Burgos: próximos conciertos y dirección" in html
    assert 'C/ Toledo, 3, Burgos <a href="https://www.google.com/maps/search/?api=1&amp;query=El%20Estallido%2C%20C/%20Toledo%2C%203%2C%20Burgos"' in html
    assert 'content="Próximos conciertos: 5 de enero, Grupo Uno; 20 de febrero, Grupo Dos. Está en C/ Toledo, 3, Burgos.' in html
    assert html.index("Cómo llegar") < html.index("<h2>Esta semana</h2>") < html.index("<h2>Más adelante</h2>") < html.index("Conciertos en Burgos</a>")
    ld = json.loads(html.split('ld+json">')[1].split("</script>")[0])
    assert ld["address"]["streetAddress"] == "C/ Toledo, 3" and ld["event"][0]["location"]["address"]["streetAddress"] == "C/ Toledo, 3"
    day = pages._show_page(rows[0], [], TODAY, H)
    assert "C/ Toledo, 3 · <a" in day and "Cómo llegar ↗" in day
