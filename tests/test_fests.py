"""A festival of several days in one page (fests.py; owner, 2027-01-02)."""
import json

import pytest

from agenda import fests, guides, hubs, pages

TODAY = "2027-01-02"


def show(day, title, arts=(), venue="Recinto Ferial", city="Villarrobledo", prov="Albacete", **k):
    return {"key": f"{day}|{pages.slug(venue or '')}|{pages.slug(title)[:20]}", "date": day, "time": None, "title": title, "artists": json.dumps(list(arts)),
            "venue": venue, "city": city, "province": prov, "price": None, "description": None, "image_url": None, "sources": "[]",
            "genres": '["rock"]', "fit": 2, "tags": None, "updated_at": 0, **k}


@pytest.fixture
def built(con, tmp_path):
    def go(rows, today=TODAY):
        H = hubs.Hubs(con, list(rows), today)
        H.guides = guides.Guides(H)
        H.fests = fests.Fests(H)
        H.write(tmp_path, lambda *a: None)
        H.fests.write(tmp_path, lambda *a: None)
        return H, lambda p: (tmp_path / p / "index.html").read_text()
    return go


VINA = [show("2027-04-29", "Viña Rock 2027: Porretas + Sôber", ["Porretas", "Sôber"], price="90 €"),
        show("2027-04-30", "Viña Rock 2027: Narco", ["Narco"]), show("2027-05-01", "Viña Rock 2027", venue="Viña Rock")]


def test_its_days_are_one_page_and_each_leads_to_it(built):
    H, page = built(VINA)
    html = page("festival/vina-rock")
    assert "<title>Viña Rock 2027: fechas y cartel" in html and "noindex" not in html
    assert ("Viña Rock 2027 se celebra del 29 de abril al 1 de mayo de 2027 en Recinto Ferial, Villarrobledo (Albacete). "
            "Tocan Porretas, Sôber y Narco. Precio: 90 €.") in html
    assert html.count('<section class="d">') == 3 and "<li>Porretas</li><li>Sôber</li>" in html and "Grupos por confirmar" in html
    assert "festival/vina-rock/" in H.sitemap_paths() and "festival/vina-rock/" in H.fests.llms()
    ld = json.loads(html.split('ld+json">')[1].split("</script>")[0])
    assert (ld["@type"], ld["startDate"], ld["endDate"], len(ld["subEvent"])) == ("Festival", "2027-04-29", "2027-05-01", 3)
    day = pages._show_page(VINA[1], [], TODAY, H)
    assert '<a class="btn main" href="/festival/vina-rock/">Viña Rock 2027: todos los días y el cartel</a>' in day


def test_one_bill_for_every_day_is_told_once(built):
    html = built([show(d, "Pepinorock 2027: A Uno + B Dos", ["A Uno", "B Dos"]) for d in ("2027-04-29", "2027-04-30")])[1]("festival/pepinorock")
    assert "<h2>Artistas confirmados</h2>" in html and html.count(">A Uno</a>") == 1 and html.count('<a class="btn" href="/e/') == 2


def test_a_festival_of_the_directory_has_it_in_its_own_page(con, built):
    con.execute("INSERT INTO orgs(id, key, name, kind, city, province, country, fit, genres) VALUES (7,'v','Viña Rock Festival','festival',"
                "'Villarrobledo','Albacete','ES',3,'[]')")
    for r in VINA:
        con.execute("INSERT INTO org_events(org_id, event_key, role) VALUES (7, ?, 'organiser')", (r["key"],))
    H, page = built([*VINA, show("2027-03-01", "Fiesta de presentación", ["Otro"])])
    assert not H.fests.own and H.fests.url(VINA[0]) == "/" + H.org_path[7]
    html = page(H.org_path[7])
    assert "<title>Viña Rock 2027: fechas y cartel" in html and "Día a día" in html and "Próximos conciertos" not in html


@pytest.mark.parametrize("rows", [
    [show(d, f"Inverfest: {a}", [a], venue=v) for d, a, v in (("2027-01-10", "A1", "El Sol"), ("2027-01-11", "B2", "Siroco"), ("2027-01-12", "C3", "Moby Dick"))],
    [show(d, "Inverfest: Uno", ["Uno"]) for d in ("2027-01-10", "2027-01-30")],          # a cycle
    [show(d, "Arde Bogotá", ["Arde Bogotá"]) for d in ("2027-05-07", "2027-05-08")],      # a band, two nights
    [show(d, "Lapsus Tour 2027", ["Ultraligera"]) for d in ("2027-05-07", "2027-05-08")],
    [show(d, "Festival de Jazz de Barcelona: Snarky Puppy", ["Snarky Puppy"]) for d in ("2027-04-02", "2027-04-03")],
    [show("2027-05-07", "Un Fest de un día")],
])
def test_a_cycle_a_tour_or_one_day_have_no_page(built, rows):
    H, _ = built(rows)
    assert not H.fests.of


def test_once_it_has_passed_its_page_leads_to_the_province_until_next_year(built):
    built(VINA)
    H, page = built(VINA, today="2027-06-01")
    assert 'url=/albacete/"' in page("festival/vina-rock") and "festival/vina-rock/" not in H.sitemap_paths()
    later = [{**r, "date": r["date"].replace("2027", "2028"), "title": r["title"].replace("2027", "2028")} for r in VINA]
    H, page = built(later, today="2028-01-01")
    assert "Viña Rock 2028: fechas" in page("festival/vina-rock") and "festival/vina-rock/" in H.sitemap_paths()


@pytest.mark.parametrize("title,name", [("Surforama R'n'R Fest vol. 22: The Toy Dolls", "Surforama R'n'R Fest"), ("Frenètic Fest V: Nadsat", "Frenètic Fest"),
    ("VIII Volcano Fest: Ajeeb", "Volcano Fest"), ("Juergas Rock Festival 2027 (día 1): SFDK", "Juergas Rock Festival"), ("Òrbita Paral·lel 2027", "Òrbita Paral·lel")])
def test_its_name_without_year_nor_edition(title, name):
    assert fests._name(title) == name


def test_a_line_up_corrected_as_json_is_a_list():
    from agenda import review
    assert review._list('["Dismember", "Nile"]') == review._list("Dismember|Nile") == ["Dismember", "Nile"]


def test_a_bill_not_divided_by_days_is_all_together(built):
    # owner, 2027-01-02, on Drums of War: every band on every day; then "«Artistas confirmados» queda mucho más orgánico"
    all_ = ["A Uno", "B Dos", "C Tres", "D Cuatro"]
    rows = [show("2027-08-25", "Drums of War 2027: Death SS + Atheist", ["Death SS", "Atheist"]), show("2027-08-26", "Drums of War 2027", all_),
            show("2027-08-27", "Drums of War 2027", all_[:3])]
    H, page = built(rows)
    html = page("festival/drums-of-war")
    assert html.count(">B Dos</a>") == 1 and "<li>Atheist</li>" in html and "Falta saber qué día toca cada uno" in html
    assert "Jueves 26 de agosto</a>" in html and "Día a día" not in html and "Cartel de los" not in html
    assert "falta saber cuál toca" in pages._show_page(rows[1], [], TODAY, H)
    assert "falta saber cuál toca" not in pages._show_page(rows[0], [], TODAY, H)


def test_a_long_bill_isnt_in_the_shows_heading(con):
    # owner, 2027-01-02, on a day of Drums of War: 23 bands in giant letters, "es infernal… moverlos a otro bloque"
    bands = ["A Uno", "B Dos", "C Tres", "D Cuatro", "E Cinco"]
    full = "Noche Ruido: " + " + ".join(bands)
    html = pages._show_page(show("2027-08-26", full, bands), [], TODAY)
    assert "<h1>Noche Ruido</h1>" in html and "<h2>Artistas</h2>" in html and "<li>E Cinco</li>" in html
    assert f'og:title" content="{full}"' in html
    html = pages._show_page(show("2027-08-26", " + ".join(bands), bands), [], TODAY)
    assert "<h1>A Uno + B Dos + C Tres y más</h1>" in html and "<li>D Cuatro</li>" in html
    html = pages._show_page(show("2027-08-26", "La bohème", bands), [], TODAY)
    assert "<h1>La bohème</h1>" in html and "<li>A Uno</li>" in html
    html = pages._show_page(show("2027-08-26", "Noche Ruido: A Uno + B Dos", bands[:2]), [], TODAY)
    assert "<h1>Noche Ruido: A Uno + B Dos</h1>" in html and "<h2>Artistas" not in html
