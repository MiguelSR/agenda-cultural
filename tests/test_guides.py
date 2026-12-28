"""Venues and festivals by province (guides.py; owner, 2026-12-28: "salas de conciertos de asturias")."""
import re
import json

import pytest

from agenda import guides, hubs, pages

TODAY = "2026-12-28"


def org(con, i, name, kind="venue", city="Oviedo", prov="Asturias", fit=2, note="Sala de rock.", ig="x", genres='["rock"]'):
    con.execute("INSERT INTO orgs(id, key, name, kind, city, province, country, fit, note, genres) VALUES (?,?,?,?,?,?,'ES',?,?,?)",
                (i, name.lower(), name, kind, city, prov, fit, note, genres))
    if ig:
        con.execute("INSERT INTO channels(org_id, type, value) VALUES (?, 'instagram', ?)", (i, f"{ig}{i}"))


@pytest.fixture
def built(con, tmp_path):
    def go(rows=()):
        H = hubs.Hubs(con, list(rows), TODAY)
        H.guides = guides.Guides(H)
        H.write(tmp_path, lambda *a: None)
        H.guides.write(tmp_path, lambda *a: None)
        return H, lambda p: (tmp_path / p / "index.html").read_text()
    return go


def test_five_venues_make_a_page_and_each_says_what_it_is(con, built):
    for i in range(1, 5):
        org(con, i, f"Sala {i}")
    org(con, 5, "Bola 8", city="Xixón", note="Club de rock <con> punk.", genres='["punk", "rock"]')
    org(con, 6, "Sin Nada", ig=None)                         # nothing to go by
    org(con, 7, "La Cerrada", note="Bar; ahora cerrado.")
    org(con, 8, "Mainstream Arena", fit=1)
    r = dict(key="2027-01-09|bola8|grupo", date="2027-01-09", time="21:00", title="Grupo Uno", artists='["Grupo Uno"]', venue="Bola 8",
             city="Gijón", province="Asturias", price=None, description=None, image_url=None, sources="[]", genres='["punk"]', fit=2, tags=None,
             updated_at=0)
    con.execute("INSERT INTO org_events(org_id, event_key, role) VALUES (5, ?, 'venue')", (r["key"],))
    H, page = built([r])
    html = page("asturias/salas/")
    assert "<title>Salas de conciertos en Asturias: dónde ver y dónde tocar" in html and "noindex" not in html
    assert "5 salas, bares" in html and "1 con conciertos próximos" in html
    assert "<h2>Gijón</h2>" in html and "<p>Club de rock &lt;con&gt; punk</p>" in html  # Xixón is Gijón
    assert 'Sala 1</a> <span class="m">sala de rock</span>' in html  # without shows ahead: a line, not a card
    assert '<span class="pic no" aria-hidden="true">B</span>' in html  # no poster: its initial
    assert re.search(r'<p class=l>.*<a href="https://www.instagram.com/[^"]+/"[^>]*>instagram</a></p>', html)  # a line of their own
    assert '<b>9 de enero</b> <a href="/e/2027-01-09_bola8_grupo">Grupo Uno</a>' in html
    assert not any(x in html for x in ("Sin Nada", "La Cerrada", "Mainstream Arena"))
    assert "asturias/salas/" in H.sitemap_paths()
    assert 'href="/asturias/salas/">Salas de conciertos en Asturias</a>' in page(H.org_path[5])
    assert 'href="/asturias/salas/"' in pages._province_page("Asturias", [r], [], {"Asturias": 1}, H)
    assert 'href="/asturias/salas/"' in H.guides.index() and "asturias/salas/): 5" in H.guides.llms()
    json.loads(html.split('ld+json">')[1].split("</script>")[0])


def test_four_are_too_few_but_a_page_that_was_stays_without_index(con, built):
    for i in range(1, 6):
        org(con, i, f"Sala {i}")
    for i in range(11, 15):
        org(con, i, f"Fest {i}", kind="festival")
    H, _ = built()
    assert ("Asturias", "festival") not in H.guides.pages and H.guides.url("Asturias", "venue")
    con.execute("DELETE FROM orgs WHERE id IN (1, 2)")
    assert "noindex" not in built()[1]("asturias/salas/")  # 3 stay
    con.execute("DELETE FROM orgs WHERE id<10")
    H, page = built()
    assert "noindex" in page("asturias/salas/") and H.guides.url("Asturias", "venue") is None


def test_festivals_say_their_year_and_those_with_a_date_go_first(con, built):
    for i in range(1, 6):
        org(con, i, f"Fest {i}", kind="festival", note="Festival de rock.")
    r = dict(key="2027-07-10|parque|z", date="2027-07-10", time=None, title="Fest 4: Z", artists='["Z"]', venue="Parque", city="Mieres",
             province="Asturias", price=None, description=None, image_url=None, sources="[]", genres='["rock"]', fit=2, tags=None, updated_at=0)
    con.execute("INSERT INTO org_events(org_id, event_key, role) VALUES (4, ?, 'organiser')", (r["key"],))
    html = built([r])[1]("asturias/festivales/")
    assert "<title>Festivales de música en Asturias 2027" in html and "1 con fecha en la agenda" in html
    html = html[html.index("<main>"):]
    assert html.index("Con fecha en la agenda</h2>") < html.index("Fest 4") < html.index("Sin fecha por ahora") < html.index("Fest 1<")


def test_titles_fit_in_search_results():
    for p in guides.PROVINCES:
        assert "…" not in pages.fit_title(f"Salas de conciertos en {p}: dónde ver y dónde tocar · Agenda underground")

def test_y_becomes_e_before_i():
    assert hubs._list(["punk", "indie"]) == "punk e indie" and hubs._list(["punk", "hip hop"]) == "punk y hip hop"
    assert hubs._list(["punk"]) == "punk" and hubs._list([]) == ""


def test_a_bar_is_called_a_bar():
    assert hubs.kind_es({"kind": "venue", "note": "Bar pequeño de punk rock."}) == "Bar"  # owner, 2026-12-28: Perro Andaluz
    assert hubs.kind_es({"kind": "venue", "note": "Sala de rock."}) == hubs.kind_es({"kind": "venue", "note": None}) == "Sala"
    assert hubs.kind_es({"kind": "promoter", "note": "Bar que organiza."}) == "Promotora"
