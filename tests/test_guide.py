"""Córdoba Rock's Guía del Rock: associations and venues enter the network, read with code."""
from agenda import guide, orgs

FICHA = """<html><head><title>Asociación Acero | Mérida (Badajoz) - Córdoba Rock</title></head><body>
<header><a href="https://www.instagram.com/cordobarock">CR</a></header>
<h1>Asociación Acero</h1><a href="https://www.instagram.com/asociacion_acero.merida/">Instagram ↗</a>
<a href="https://www.facebook.com/acero">Facebook ↗</a><a href="https://acero-merida.es/eventos">Web</a>
<a href="https://www.manolohidalgo.com">diseño</a>
<div>Ficha</div><div>Tipo</div><div>Asociación</div><div>Localidad</div><div>Mérida</div>
<div>Provincia</div><div>Badajoz</div></body></html>"""
SITEWIDE = {"https://www.instagram.com/cordobarock", "https://www.manolohidalgo.com"}


def test_parse_an_entry():
    e = guide.parse(FICHA, SITEWIDE)
    assert e == {"name": "Asociación Acero", "type": "Asociación", "city": "Mérida", "province": "Badajoz",
                 "instagram": "asociacion_acero.merida", "web": "https://acero-merida.es/"}


def test_venue_entry_fields_with_colons():
    page = ("<title>Anden 56 | Burgos - Córdoba Rock</title><p>Ciudad:</p><p>Burgos</p><p>Provincia:</p>"
            "<p>Burgos</p><p>Tipo de local:</p><p>Sala de conciertos</p><p>Aforo:</p><p>Estilos:</p>")
    e = guide.parse(page, set())
    assert (e["name"], e["city"], e["province"], e["type"]) == ("Anden 56", "Burgos", "Burgos", "Sala de conciertos")
    assert guide.province("Araba") == "Álava" and guide.province("Illes Balears") == "Baleares"
    assert guide.province("Balears, Illes") == "Baleares" and guide.province("Coruña, A") == "A Coruña"


def test_associations_join_the_network_as_scene_organisers(con):
    guide.ensure_schema(con)
    con.execute("INSERT INTO guide VALUES ('u1', 'Asociación Acero', 'collective', 'Asociación', 'Mérida',"
                " 'Badajoz', 'asociacion_acero.merida', NULL, 0)")
    con.execute("INSERT INTO guide VALUES ('u2', 'Anden 56', 'venue', 'Sala de conciertos', 'Burgos',"
                " 'Burgos', NULL, NULL, 0)")
    orgs.sync(con, log=lambda *a: None)
    acero = con.execute("SELECT * FROM orgs WHERE name='Asociación Acero'").fetchone()
    assert (acero["kind"], acero["fit"], acero["origin"], acero["city"]) == ("collective", 2, "guide", "Mérida")
    assert orgs.by_channel(con, "instagram", "asociacion_acero.merida") == acero["id"]
    anden = con.execute("SELECT * FROM orgs WHERE name='Anden 56'").fetchone()
    assert anden["kind"] == "venue" and anden["fit"] is None    # venues: classified from events or Instagram
