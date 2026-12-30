"""Duplicates, broken titles and our own notes in descriptions (owner, 2026-12-15)."""
import json

from agenda import db, dupes


def add(con, date, title, arts, venue, url, time=None, typ="web", prov="Barcelona", **kw):
    ev = {"key": f"{date}|{db._key(venue)}|{db._key(arts[0] if arts else title)}", "date": date, "time": time,
          "title": title, "artists": arts, "venue": venue, "city": prov, "province": prov, "fit": 1,
          "genres": kw.pop("genres", ["otros"]), **kw}
    return db.upsert_event(con, ev, {"type": typ, "url": url})


def titles(con):
    return [r[0] for r in con.execute("SELECT title FROM events ORDER BY date, title")]


def test_ampersand_and_and_are_one_band(con):
    add(con, "2099-12-15", "Hercules and Love Affair", ["Hercules and Love Affair"], "Apolo", "https://a.es/1", "20:30")
    add(con, "2099-12-15", "Hercules & Love Affair (live)", ["Hercules & Love Affair"], None, "https://i.es/2")
    assert len(titles(con)) == 1


def test_a_jams_name_joins_who_plays_it(con):
    add(con, "2099-12-17", "Hit Me! Funk Jam Session", [], "Marula Café", "https://instagram.com/p/x/", typ="ig")
    add(con, "2099-12-17", "Arty Party: Jeffe Otto + Al Pachyno", ["Jeffe Otto", "Al Pachyno"], "Marula Café",
        "https://marulacafe.com/evento/hit-me-funk-jam-session-3/", "22:30")
    add(con, "2099-12-17", "Darkomedia", ["Darkomedia"], "Marula Café", "https://marulacafe.com/evento/darkomedia-2/", "01:00")
    db.dedupe_events(con)
    assert len(titles(con)) == 2 and "Darkomedia" in titles(con)


def test_titles_that_repeat_the_bill():
    t = db.tidy_title
    bill = ["Abraham Mateo", "Antoñito Molina", "Álvaro de Luna", "Niña Pastori"]
    assert t("Starlite Festival Billboard Nº1Abraham Mateo + Antoñito Molina + Álvaro de Luna: " + " + ".join(bill), bill) \
        == "Starlite Festival Billboard Nº1: " + " + ".join(bill)
    assert t("SARRIA [Inverfest]: Sarria", ["Sarria"]) == "Inverfest: Sarria"
    assert t("Drugos (Inverfest): Drugos", ["Drugos"]) == "Inverfest: Drugos"
    assert t("Inverfest. Poster Boy: Poster Boy", ["Poster Boy"]) == "Inverfest: Poster Boy"
    for same, arts in (("Festival Llamando a Julia XV Aniversario: LLAMANDO A JULIA + PRIMO", ["LLAMANDO A JULIA", "PRIMO"]),
                       ("Wicked: El Musical", ["Wicked"]), ("Avulsed + Carnation", ["Avulsed", "Carnation"]),
                       ("Penalba & Gené: D'un temps, d'un país", ["Penalba", "Gené"]),
                       ("Z! Live Rock Fest 2027 (K-ØS): Edguy + K-ØS", ["Edguy", "K-ØS"])):
        assert t(same, arts) == same


def test_a_festivals_day_is_not_a_band():
    t, a = db.event_name("Uno + Dos + Descubre la escena de tu Ciudad (Día 2/2)",
                         ["Uno", "Dos", "Descubre la escena de tu Ciudad (Día 2/2)"])
    assert a == ["Uno", "Dos"] and t == "Descubre la escena de tu Ciudad (Día 2/2): Uno + Dos"
    t, a = db.event_name("x", ["Mocedades", "Los Panchos", "60 ANIVERSARIO - MOCEDADES Y LOS PANCHOS"])
    assert a == ["Mocedades", "Los Panchos"]
    assert db.event_name("x", ["Micky & The Buzz", "Rubia", "The Bandits"])[1] == ["Micky & The Buzz", "Rubia", "The Bandits"]


def test_our_notes_never_reach_the_reader():
    r = db.reader_text
    assert r("Noche de club El Dirty en Razzmatazz. Fiesta de club, no de escena.") == "Noche de club El Dirty en Razzmatazz."
    assert r("Concierto de Donuts Hole en Granada, según el listado de The Metal Family. Sin hora ni lugar indicados.") \
        == "Concierto de Donuts Hole en Granada."
    assert r("Concierto de Jero Ramiro en León, sin sala indicada en el listado.") == "Concierto de Jero Ramiro en León."
    assert r("Sim en Mon Live, Madrid. Rock de formato generalista.") == "Sim en Mon Live, Madrid."
    assert r("Añadida por el autor") is None
    assert r("Gira europea (sold out según el cartel).") == "Gira europea (sold out)."
    for ok in ("Doble cartel de psicodelia en lumière.", "Pop, folk y canción de autor.",
               "Concierto de rap de dos artistas de la escena valenciana.", "Concierto sin amplificar"):
        assert r(ok) == ok


def test_descriptions_dont_say_that_tickets_are_on_sale():
    # owner, 2026-12-30: "no aporta nada y suena mucho a ai slop… si un evento no es gratis tendrá entradas a la venta"
    r = db.reader_text
    assert r("Concierto de Kamikaze Helmets dentro del ciclo Actual´27, con entradas a la venta.") \
        == "Concierto de Kamikaze Helmets dentro del ciclo Actual´27."
    assert r("Las Petunias en Planta Baja, entradas en crashmusic.es, tras su paso por Coachella.") \
        == "Las Petunias en Planta Baja, tras su paso por Coachella."
    assert r("Gira de Tregua. Entradas en Woutick. Año inferido del cartel.") == "Gira de Tregua."
    assert r("Entradas ya a la venta.") is None
    for ok in ("Concierto de Cero. Entradas agotadas.", "Jam semanal de blues con entrada libre.",
               "Concierto con cuatro grupos, con entradas desde 5 €.", "Fiesta con entradas que incluyen copas según el pack.",
               "Banda madrileña con su gira, con entrada gratuita en la plaza.", "Mercadillo con venta de libros y discos."):
        assert r(ok) == ok


def test_a_town_with_two_names(con):
    """'Santana 27' is also 'Santanazo', and Bilbao 'Bilbao-Bilbo'."""
    for v, c in (("Santana 27 / Discoteca Fever", "Bilbao-Bilbo"), ("Santanazo", "Bilbao")):
        db.upsert_event(con, {"key": f"2099-01-09|{v[:9]}|walls", "date": "2099-01-09", "title": "Walls", "artists": ["Walls"],
                              "venue": v, "city": c, "province": "Bizkaia", "fit": 1, "genres": []},
                        {"type": "web", "url": "https://x.es/" + v[:9]})
    assert len(titles(con)) == 1


def test_judged_pairs_are_joined_once_and_stay_joined(con, monkeypatch):
    """A misspelt band ('Larkin Poe', 'Lakin Poe'): no rule joins it, Claude says so once."""
    both = lambda: (add(con, "2099-01-09", "Larkin Poe", ["Larkin Poe"], "Wagon", "https://a.es/w", "20:30", prov="Madrid"),
                    add(con, "2099-01-09", "Lakin Poe", ["Lakin Poe"], None, "https://b.es/w", prov="Madrid"))
    both()
    add(con, "2099-01-09", "Otra Banda", ["Otra Banda"], "Wagon", "https://b.es/o", "20:30", prov="Madrid")
    asked = []

    def ask(prompt, schema, **kw):
        data = json.loads(prompt.split("Pairs (JSON):\n")[1])
        if "evidence" in json.dumps(schema):  # the second look
            return {"pairs": [{"id": p["id"], "evidence": "", "same": True} for p in data]}
        asked.append(len(data))
        return {"same": [p["id"] for p in data if "Otra" not in p["a"]["title"] + p["b"]["title"]]}
    monkeypatch.setattr(dupes.llm, "ask", ask)
    assert dupes.judge(con, log=lambda *a: None) == 1
    db.dedupe_events(con)
    assert len(titles(con)) == 2 and "Otra Banda" in titles(con)
    bill = [json.loads(r[0]) for r in con.execute("SELECT artists FROM events WHERE title NOT LIKE 'Otra%'")]
    assert bill == [["Larkin Poe"]]        # not both spellings
    both()                                 # the source is read again
    db.dedupe_events(con)
    assert len(titles(con)) == 2 and "Otra Banda" in titles(con)
    n = len(asked)
    dupes.judge(con, log=lambda *a: None)
    assert len(asked) <= n + 1 and dupes.pairs(con) == []  # a pair is asked once


def test_a_yes_without_evidence_is_not_joined(con, monkeypatch):
    """Two shows at Apolo the same night were called one because of the venue and the day."""
    add(con, "2099-12-19", "Gran Bola de Neu", ["Grup de ties"], "Apolo", "https://a.es/1")
    add(con, "2099-12-19", "Sho-Hai", ["Sho-Hai"], "Apolo", "https://a.es/2")
    monkeypatch.setattr(dupes.llm, "ask", lambda p, schema, **kw: {"same": [0]} if "same" in schema["properties"] else
                        {"pairs": [{"id": 0, "evidence": "same venue", "same": False}]})
    assert dupes.judge(con, log=lambda *a: None) == 0 and len(titles(con)) == 2


def test_what_it_is_is_not_who_plays():
    # owner, 2026-12-16
    n = db.event_name
    assert n("Concierto benéfico + Alfredo Piedrafita + Barrena", ["Concierto benéfico", "Alfredo Piedrafita", "Barrena"]) \
        == ("Concierto benéfico: Alfredo Piedrafita + Barrena", ["Alfredo Piedrafita", "Barrena"])
    assert n("Espectáculo Flamenco", ["Espectáculo Flamenco"]) == ("Espectáculo Flamenco", [])
    assert n("Escuela ESMUVA + ESMUVA", ["Escuela ESMUVA", "ESMUVA"]) == ("Escuela ESMUVA", ["Escuela ESMUVA"])
    assert n("Bambi + Gala", ["Bambi", "Gala"]) == ("Bambi + Gala", ["Bambi", "Gala"])


def test_handles_are_shown_as_names():
    s = db.shown_name
    assert s("uni.bertsolariak") == "Uni Bertsolariak" and s("pinchadiscos_djs") == "Pinchadiscos DJs"
    assert all(s(x) == x for x in ("t.r.o.y.a", "spur.71.hc", "aguila.wav", "ofmindmusic", "Mr. Wain", "A.C.A.B."))
    r = db.shown_row({"title": "Macy Gray + pinchadiscos_djs", "artists": '["Macy Gray", "pinchadiscos_djs"]'})
    assert r["title"] == "Macy Gray + Pinchadiscos DJs"


def test_the_warm_up_is_not_the_headliner(con):
    add(con, "2099-12-16", "Macy Gray", ["Macy Gray"], "Paral·lel 62", "https://a.es/1", "20:30")
    add(con, "2099-12-16", "pinchadiscos_djs + Macy Gray", ["pinchadiscos_djs", "Macy Gray"], "Paral·lel 62", "https://i.es/2")
    assert titles(con) == ["Macy Gray + pinchadiscos_djs"]


def ig(con, title, arts, venue, account, code, time=None):
    ev = {"key": f"2099-12-16|{db._key(venue) or 'bcn'}|{db._key(title)}", "date": "2099-12-16", "time": time, "title": title,
          "artists": arts, "venue": venue, "city": "Barcelona", "province": "Barcelona", "fit": 1, "genres": ["otros"]}
    db.upsert_event(con, ev, {"type": "ig", "url": f"https://www.instagram.com/p/{code}/", "account": account})


def test_the_nights_own_account_without_the_room(con):
    add(con, "2099-12-16", "World Groove Session", [], "Marula Café", "https://m.es/w", "22:30")
    ig(con, "ofmindmusic + Rey Ponce", ["ofmindmusic", "Rey Ponce"], None, "worldgroovesession", "a")
    ig(con, "Circuito Open Mic: Reitze + Nilus", ["Reitze", "Nilus"], "Cadavra", "circuito_openmic", "b", "20:30")
    ig(con, "CIRCUITO Open Mic", [], None, "circuito_openmic", "c", "20:30")
    ig(con, "Otra cosa", ["Alguien Más"], None, "circuito_openmic", "d", "20:30")
    db.dedupe_events(con)
    assert len(titles(con)) == 3
    w = con.execute("SELECT venue, artists FROM events WHERE sources LIKE '%worldgroove%'").fetchone()
    assert w[0] == "Marula Café" and "Rey Ponce" in w[1]
