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


def test_a_part_of_the_name_is_not_better_unless_the_name_was_only_the_handle(con):
    con.execute("INSERT INTO posts(shortcode, username, caption, mentions) VALUES ('AAA', 'x', 'con laurine_slowlife y golpe_degracia', '[]')")
    names.ensure(con)
    con.execute("INSERT INTO handle_names VALUES ('laurine_slowlife', 'Laurine', 9e9), ('golpe_degracia', 'GOLPE', 9e9)")
    show(con, "a", ["Laurine Slowlife", "Golpe de Gracia"])
    names.apply(con)
    assert bill(con, "a")[1] == ["Laurine", "Golpe de Gracia"]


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


def test_a_band_with_a_personal_account_has_its_page_read_by_the_mac(con, monkeypatch, tmp_path):
    # owner, 2026-12-23: @desarrollos.esmeralda, a personal account Meta's API can't read, calls itself Esmeralda
    from agenda import home, ig
    con.execute("INSERT INTO posts(shortcode, username, caption, mentions) VALUES ('AAA', 'x', 'con laurine_slowlife',"
                " '[\"desarrollos.esmeralda\", \"el.privado\"]')")
    show(con, "a", ["Doctrina", "Desarrollos Esmeralda"])
    show(con, "b", ["El Privado"], date="2099-12-29")
    monkeypatch.setattr(igapi, "configured", lambda: True)

    def personal(u):
        raise igapi.NotPro("110/2207013")
    monkeypatch.setattr(igapi, "name", personal)
    names.fill(con, log=lambda *a: None)
    con.commit()
    asked, sent = [], []

    def page(u):
        asked.append(u)
        if u == "el.privado":
            raise ig.Private(u)
        return ig.Profile(u, full_name="Esmeralda")

    class Kept:  # the lane closes its copy of the database
        execute = con.execute
        close = staticmethod(lambda: None)
    monkeypatch.setattr(home, "DIR", tmp_path)
    monkeypatch.setattr(home, "SENT", tmp_path / "sent.json")
    monkeypatch.setattr(home, "_published", lambda: Kept)
    monkeypatch.setattr(home, "_upload", sent.extend)
    monkeypatch.setattr(home.gh, "upload", lambda *a, **k: None)
    monkeypatch.setattr(ig, "fetch_anon", page)
    home.fetch(log=lambda *a: None)
    home.fetch(log=lambda *a: None)
    assert asked == ["desarrollos.esmeralda", "el.privado"]  # once each, soonest first
    for r in sent:
        home.apply(con, r)
    assert names.personal(con) == []
    names.apply(con)
    assert bill(con, "a")[:2] == ("Doctrina + Esmeralda", ["Doctrina", "Esmeralda"])
    assert bill(con, "b")[1] == ["El Privado"]


def test_only_handle():
    assert names.only_handle("Desarrollos Esmeralda", "desarrollos.esmeralda", "Esmeralda")
    assert not names.only_handle("Golpe de Gracia", "golpe_degracia", "GOLPE")  # written by hand: it says more
    assert not names.only_handle("Código Rock Band", "codigo_rock_band", "Código Rock")


def test_a_handle_that_is_the_name_plus_wav(con):
    # owner, 2026-12-24: fiasco.wav is Fiasco, as El Perro Club's own page names it
    show(con, "old", ["Fiasco", "Hard Fuse"], date="2020-12-18")
    show(con, "a", ["Barajas Banda", "fiasco.wav", "babyromeo.wav"], "Maqeta: Barajas Banda + fiasco.wav + babyromeo.wav")
    names.apply(con)
    assert bill(con, "a")[:2] == ("Maqeta: Barajas Banda + Fiasco + babyromeo.wav", ["Barajas Banda", "Fiasco", "babyromeo.wav"])


def test_a_good_name_is_not_changed_for_the_account_s_other_name(con):
    # 2026-12-28: a run over the whole queue made Marcelo Criminal 'marcelo garcía' and Elena Setién 'Setien Elena'
    con.execute("INSERT INTO posts(shortcode, username, caption, mentions) VALUES ('AAA', 'x', 'x',"
                " '[\"marcelocriminal\", \"elena_setien\", \"pablopablo\", \"ragebeat_hc\"]')")
    names.ensure(con)
    con.execute("INSERT INTO handle_names VALUES ('marcelocriminal', 'marcelo garcía', 9e9), ('pablopablo', 'Pablo', 9e9),"
                " ('elena_setien', 'Setien Elena', 9e9), ('ragebeat_hc', 'Ragebeat', 9e9)")
    show(con, "a", ["Marcelo Criminal", "Elena Setién", "pablopablo", "ragebeat_hc"])
    names.apply(con)
    assert bill(con, "a")[1] == ["Marcelo Criminal", "Elena Setién", "pablopablo", "Ragebeat"]
    assert names.clean("p\u0331\u0353e\u0321n\u0338c\u0319a\u0359") == "penca"
    assert names.clean("Demuja \u267b\ufe0f Dubmuja") == "Demuja"


def test_a_handle_that_only_looks_like_a_longer_name(con):
    # owner, 2027-01-01: @helenhelenyeeehaw (three e's) was shown as 'Helen Helen Yeehaw'; the band is Helen Helen
    con.execute("INSERT INTO posts(shortcode, username, caption, mentions) VALUES ('AAA', 'x', 'hoy',"
                " '[\"helenhelenyeeehaw\", \"quentingasylosz\", \"martagrandeslios\"]')")
    web = ({"type": "web", "url": "https://sala.es/x"},)
    for i in range(3):
        show(con, f"h{i}", ["Helen Helen", "Quentin Gas", "Marta Grandes"], date=f"2020-12-1{i}", sources=web)
    show(con, "q", ["Quentin Gas & Los Zíngaros"], date="2020-12-20", sources=web)
    show(con, "a", ["Helen Helen Yeehaw", "Quentin Gas & Los Zíngaros"], "Noche: Helen Helen Yeehaw")
    assert names.handle_of("Helen Helen Yeehaw", {"helenhelenyeeehaw": "helenhelenyeeehaw"})
    assert not names.handle_of("Marta", {"martha": "martha"})
    names.apply(con)
    assert bill(con, "a")[:2] == ("Noche: Helen Helen", ["Helen Helen", "Quentin Gas & Los Zíngaros"])


def test_a_tidied_handle_is_asked_too(con, monkeypatch):
    con.execute("INSERT INTO posts(shortcode, username, caption, mentions) VALUES ('AAA', 'x', 'hoy', '[\"helenhelenyeeehaw\"]')")
    show(con, "a", ["Helen Helen Yeehaw"])
    asked = []
    monkeypatch.setattr(igapi, "configured", lambda: True)
    monkeypatch.setattr(igapi, "name", lambda u: asked.append(u))
    names.fill(con, log=lambda *a: None)
    assert asked == ["helenhelenyeeehaw"] and names.personal(con) == ["helenhelenyeeehaw"]
