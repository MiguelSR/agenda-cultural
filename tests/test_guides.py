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
    assert "<img" not in html.split("<main>")[1]  # owner: "las imágenes también saturan"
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


def test_a_style_page_says_where_it_is_played_most(con, built):
    """Owner, 2026-12-29 (instead of /madrid/salas/punk/): recent and coming shows, 2+ each, at least 3 places."""
    rows = []

    def shows(oid, name, n, genre="punk", role="venue", start=1):
        for i in range(n):
            d = f"2027-01-{start + i:02d}" if i else "2026-12-12"
            rows.append(dict(key=f"{d}|{name}|g{i}", date=d, time="21:00", title=f"Grupo {name} {i}", artists="[]", venue=name, city="Oviedo",
                             province="Asturias", price=None, description=None, image_url=None, sources="[]", genres=json.dumps([genre]),
                             fit=2, tags=None, updated_at=0))
            con.execute("INSERT INTO org_events(org_id, event_key, role) VALUES (?,?,?)", (oid, rows[-1]["key"], role))
    org(con, 1, "Sala Mucha"); shows(1, "Sala Mucha", 5)
    org(con, 2, "Sala Poca Asturias"); shows(2, "Sala Poca", 2, role="announcer")
    org(con, 3, "CSO Uno", kind="collective"); shows(3, "CSO Uno", 3)
    con.execute("UPDATE org_events SET role='announcer' WHERE org_id=3")  # announced by its own account and held there
    con.execute("INSERT INTO org_events SELECT org_id, event_key, 'venue' FROM org_events WHERE org_id=3")
    org(con, 4, "Sala Jazz"); shows(4, "Sala Jazz", 6, "jazz")
    org(con, 5, "Promotora Tal", kind="promoter"); shows(5, "otra", 4, role="organiser")
    page = built(rows)[1]("asturias/punk")
    where, rest = page.split('id="salas"')[1].split("Otras salas y promotoras")
    assert [where.index(x) for x in ("Sala Mucha", "CSO Uno", "Sala Poca")] == sorted(where.index(x) for x in ("Sala Mucha", "CSO Uno", "Sala Poca"))
    assert "· 5<" in where and "Sala Jazz" not in where and "Promotora Tal" not in where and "Promotora Tal" in rest
    assert 'href="#salas"' in page and "Sala Mucha" not in rest
    assert re.search(r"<title>Conciertos y salas de punk[^<]* en Asturias", page) and re.search(r">Salas de punk[^<]* en Asturias</h2>", page)
    assert 'id="salas"' not in built(rows)[1]("asturias/jazz")   # one place alone isn't a list


def test_a_venues_page_keeps_apart_what_it_announces_elsewhere(con, built):
    """Owner, 2026-12-29: Loop, a small bar in Granada, had shows of other places listed as its own."""
    org(con, 1, "Sala Copérnico Asturias")
    H = hubs.Hubs(con, [], TODAY)
    laut = {"id": 7, "name": "LAUT Concert", "province": "Asturias"}
    assert H.is_at(laut, {"key": "x", "venue": "Laut", "province": "Asturias"}) and not H.is_at(laut, {"key": "x", "venue": "Loco Club", "province": "Asturias"})

    def show(key, venue, prov="Asturias"):
        con.execute("INSERT INTO org_events(org_id, event_key, role) VALUES (1, ?, 'announcer')", (key,))
        return dict(key=key, date="2027-01-09", time="21:00", title=key.split("|")[2], artists="[]", venue=venue, city=None, province=prov,
                    price=None, description=None, image_url=None, sources="[]", genres='["punk"]', fit=2, tags=None, updated_at=0)
    H, page = built([show("2027-01-09|a|encasa", "Sala Copérnico"), show("2027-01-09|b|sindecir", None),
                     show("2027-01-09|c|fuera", "Apolo", "Barcelona")])
    mine, others = page(H.org_path[1]).split("También anuncia, en otros sitios")
    assert "encasa" in mine and "sindecir" in mine and "Apolo" not in mine and "2 conciertos próximos" in mine
    assert "fuera" in others and "Apolo" in others


def test_a_show_without_a_venue_is_no_venues(con):
    from agenda import orgs
    con.execute("INSERT INTO orgs(id, name, key, kind, province, fit) VALUES (9001, 'Loopbar', '', 'venue', 'Granada', 2)")
    con.execute("INSERT INTO events(key, date, title, artists, venue, province, sources, genres, fit) VALUES"
                " ('2027-02-02||x', '2027-02-02', 'X', '[]', NULL, 'Granada', '[]', '[]', 2)")
    orgs.link_events(con)
    assert not con.execute("SELECT 1 FROM org_events WHERE org_id=9001").fetchone()
    assert con.execute("SELECT key FROM orgs WHERE id=?", (orgs.upsert(con, "La Bar", "Granada", "venue"),)).fetchone()[0]
