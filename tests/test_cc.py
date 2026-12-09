"""conciertos.club listings: what their markup says."""
from agenda import cc


def test_two_line_names_are_not_glued_and_promoters_left_out():
    # 'Serpiente NegraLos Saxos del Averno' (owner, 2026-12-09): a promoter's line over the band's
    assert cc._title('<strong class="color2" title="Serpiente Negra">Serpiente Negra</strong><br />'
                     '<strong>Los Saxos del Averno</strong>') == "Los Saxos del Averno"
    # a cycle or festival over the bands: 'Cycle: Bands'
    assert cc._title('<strong title="Cartagena Suena">Cartagena Suena</strong><br /><strong>La M.O.D.A.</strong>') \
        == "Cartagena Suena: La M.O.D.A."
    assert cc._title('<span class="nombre_nombre">Concierto Sacro de Duke Ellington:</span> ¡La Vin! Band</span>') \
        == "Concierto Sacro de Duke Ellington: ¡La Vin! Band"
