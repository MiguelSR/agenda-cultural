"""Bands by their names, not their Instagram handles (agenda/names.py; owner, 2026-12-22: The Oddballs)."""
import json

from agenda import igapi, names

IG = {"type": "ig", "url": "https://www.instagram.com/p/AAA/", "account": "core.disco"}


def show(con, key, artists, title=None, sources=(IG,), venue="core.disco", date="2099-12-28"):
    con.execute("INSERT INTO events(key, date, title, artists, venue, fit, sources) VALUES (?,?,?,?,?,2,?)",
                (key, date, title or " + ".join(artists), json.dumps(artists), venue, json.dumps(list(sources))))


def bill(con, key):
    r = con.execute("SELECT title, artists, venue FROM events WHERE key=?", (key,)).fetchone()
    return r["title"], json.loads(r["artists"]), r["venue"]


def test_the_oddballs(con, monkeypatch):
    con.execute("INSERT INTO posts(shortcode, username, caption, mentions) VALUES ('AAA', 'core.disco',"
                " 'se despiden nuestros amados los_putos_oddballs . Con carcoma_lfo, entradas en www.sala.com/x_y', '[]')")
    con.execute("INSERT INTO orgs(id, key, name, kind, fit) VALUES (1, 'core', 'Sala Core', 'venue', 2)")
    con.execute("INSERT INTO accounts(username, status, org_id) VALUES ('core.disco', 'ok', 1)")
    show(con, "a", ["Los Putos Oddballs"], "Los Putos Oddballs: concierto de despedida")
    show(con, "b", ["Los Chicos", "The Oddballs", "Los Putos Oddballs"], venue="Sala El Sol",
         sources=(IG, {"type": "web", "url": "https://salaelsol.com/x"}))
    show(con, "c", ["Carcoma LFO"])
    says = {"los_putos_oddballs": "Los Oddballs", "carcoma_lfo": "Pablo Barros"}
    asked = []
    monkeypatch.setattr(igapi, "configured", lambda: True)
    monkeypatch.setattr(igapi, "name", lambda u: (asked.append(u), says[u])[1])
    names.fill(con, log=lambda *a: None)
    names.fill(con, log=lambda *a: None)
    assert sorted(asked) == ["carcoma_lfo", "los_putos_oddballs"]  # once each
    names.apply(con)
    assert bill(con, "a") == ("The Oddballs: concierto de despedida", ["The Oddballs"], "Sala Core")
    assert bill(con, "b") == ("Los Chicos + The Oddballs", ["Los Chicos", "The Oddballs"], "Sala El Sol")
    assert bill(con, "c")[1] == ["Carcoma LFO"]  # the account's owner isn't the band
    assert names.apply(con) == 0


def test_clean_and_of_handle():
    assert names.clean("𝖜𝖎𝖙𝖍𝖗𝖊𝖉𝖉") == "withredd" and names.clean("Turboanx 🔥 | noise rock") == "Turboanx"
    assert names.clean("Avulsed Official") == "Avulsed" and names.clean("༺i.rat.i༻") == "i.rat.i"
    assert names.of_handle("PD Zorras", "pdz0rras") and not names.of_handle("Guillerme", "babyromeo.wav")


def test_meta_s_limit_leaves_the_rest_for_another_day(con, monkeypatch):
    show(con, "a", ["uno_banda"]); show(con, "b", ["dos_banda"])
    monkeypatch.setattr(igapi, "configured", lambda: True)

    def full(u):
        raise igapi.Full("190 llamadas en la última hora")
    monkeypatch.setattr(igapi, "name", full)
    assert names.fill(con, log=lambda *a: None) == 0
    assert con.execute("SELECT COUNT(*) FROM handle_names").fetchone()[0] == 0


def test_a_part_of_the_name_is_not_better(con):
    con.execute("INSERT INTO posts(shortcode, username, caption, mentions) VALUES ('AAA', 'x', 'con laurine_slowlife', '[]')")
    names.ensure(con)
    con.execute("INSERT INTO handle_names VALUES ('laurine_slowlife', 'Laurine', 9e9)")
    show(con, "a", ["Laurine Slowlife"])
    names.apply(con)
    assert bill(con, "a")[1] == ["Laurine Slowlife"]


def test_a_handle_that_is_the_name_plus_punk_or_oficial(con):
    # owner, 2026-12-23: @doctrinapunk, whose account also calls itself 'Doctrinapunk', is Doctrina
    con.execute("INSERT INTO posts(shortcode, username, caption, mentions) VALUES ('AAA', 'doctrinapunk', 'x', '[\"doctrinapunk\", \"peterpunk\"]')")
    names.ensure(con)
    con.execute("INSERT INTO handle_names VALUES ('doctrinapunk', 'Doctrinapunk', 9e9)")
    show(con, "old", ["Doctrina"], date="2020-12-12")
    show(con, "far", ["Peter", "Shinova"], date="2020-12-12")
    show(con, "a", ["Doctrinapunk", "Desarrollos Esmeralda"])
    show(con, "b", ["Peterpunk", "shinovaoficial"], "Festi: Peterpunk + shinovaoficial")
    con.execute("UPDATE events SET province='Sevilla' WHERE key IN ('old', 'a', 'b')")
    names.apply(con)
    assert bill(con, "a")[:2] == ("Doctrina + Desarrollos Esmeralda", ["Doctrina", "Desarrollos Esmeralda"])
    assert bill(con, "b")[:2] == ("Festi: Peterpunk + Shinova", ["Peterpunk", "Shinova"])  # Peter Punk isn't Peter
