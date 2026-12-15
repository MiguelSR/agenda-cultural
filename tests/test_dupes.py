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
