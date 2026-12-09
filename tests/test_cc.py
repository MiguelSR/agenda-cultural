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
