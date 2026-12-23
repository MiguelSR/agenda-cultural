"""conciertos.club listings: what their markup says."""
from agenda import cc, orgs


def test_two_line_names_are_not_glued():
    # 'Serpiente NegraLos Saxos del Averno' (owner, 2026-12-09): two lines glued without a space
    assert cc._title('<strong class="color2" title="Serpiente Negra">Serpiente Negra</strong><br />'
                     '<strong>Los Saxos del Averno</strong>') == "Serpiente Negra: Los Saxos del Averno"
    # the same markup names shows and tours, not only promoters: they stay
    assert cc._title('<strong class="color2" title="Tour Ritorno a Via Dalma">Tour Ritorno a Via Dalma</strong><br />'
                     '<strong>Sergio Dalma</strong>') == "Tour Ritorno a Via Dalma: Sergio Dalma"
    assert cc._title('<span class="nombre_nombre">Concierto Sacro de Duke Ellington:</span> ¡La Vin! Band</span>') \
        == "Concierto Sacro de Duke Ellington: ¡La Vin! Band"


def test_a_known_promoter_is_not_part_of_the_title(con):
    orgs.upsert(con, "Serpiente Negra Granada", "Granada", "promoter", [("instagram", "serpientenegrx")], "test")
    con.execute("UPDATE orgs SET kind='promoter'")
    assert cc._promoter_prefix(con, "Serpiente Negra: Los Saxos del Averno", "Granada") == "Los Saxos del Averno"
    assert cc._promoter_prefix(con, "Tour Ritorno a Via Dalma: Sergio Dalma", "Granada") \
        == "Tour Ritorno a Via Dalma: Sergio Dalma"


def test_the_maps_data_gives_the_shows_the_page_loads_later():
    # owner, 2026-12-24: Sylvania at Sala Riff ("tanto sala como género") was on the page's map, not in its first 39
    page = """<ul></ul><script>window.CONCIERTOS_DATA = [{"id":1,"url":"\\/conciertos\\/1-sylvania","artista":"Sylvania + La Dama Negra",
      "estilo":"Metal\\/Rock duro","evento":null,"fecha_dia":"2027-02-20","hora":"21:00","precio":null,"entradas":null,
      "local":{"nombre":"Sala Riff","ciudad":"Armilla","provincia":"Granada"}}];</script>"""
    events, venues = cc.parse(page, "Granada", "https://www.conciertosengranada.es")
    e = events[0]
    assert (e["venue"], e["city"], e["genres"], e["time"], e["artists"]) == \
        ("Sala Riff", "Armilla", ["metal"], "21:00", ["Sylvania", "La Dama Negra"])
    assert e["url"] == "https://www.conciertosengranada.es/conciertos/1-sylvania" and venues[0]["name"] == "Sala Riff"
    assert cc.parse("<script>window.CONCIERTOS_DATA = [oops];</script>", "Granada", "") == ([], [])
