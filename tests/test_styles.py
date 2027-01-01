"""A style for the shows that came without one (agenda/styles.py; owner, 2026-12-16)."""
import json

from agenda import styles


def event(con, key, artists, genres, title=None):
    con.execute("INSERT INTO events(key, date, fit, title, artists, genres, sources) VALUES (?,'2099-01-01',2,?,?,?,'[]')",
                (key, title or " + ".join(artists), json.dumps(artists), json.dumps(genres)))


def genres(con, key):
    return json.loads(con.execute("SELECT genres FROM events WHERE key=?", (key,)).fetchone()[0])


def test_the_bands_other_shows_give_the_style_when_they_agree(con):
    for i in range(2):
        event(con, f"z{i}", ["Los Zigarros"], ["rock"])
    event(con, "z", ["Zigarros"], ["otros"])
    event(con, "m1", ["Malú"], ["indie"])  # one listing alone isn't enough
    event(con, "m", ["Malú"], [])
    event(con, "kept", ["Los Zigarros"], ["punk"])
    styles.apply(con)
    assert (genres(con, "z"), genres(con, "m"), genres(con, "kept")) == (["rock"], [], ["punk"])


def test_one_other_show_is_enough_when_its_sources_back_it(con):
    # owner, 2026-12-24: "el de sylvania tenemos info… ¿por qué no la sabemos?"
    web, cc = {"type": "web", "account": "Pub Utopía"}, {"type": "cc", "account": None}
    for key, arts, g, src in (("z", ["Sylvania", "La Dama Negra"], ["metal"], [web, cc]), ("a", ["Sylvania"], [], [web]),
                              ("m1", ["Malú"], ["indie"], [cc]), ("m", ["Malú"], [], [web]),
                              ("x1", ["MDA"], ["rock"], [web]), ("x2", ["MDA"], ["hiphop"], [web]), ("x", ["MDA"], [], [web]),
                              ("s", ["La Dama Negra"], [], [web]), ("n1", ["Caserza"], ["pop"], [web]), ("n", ["Caserza"], [], [web])):
        event(con, key, arts, g)
        con.execute("UPDATE events SET sources=? WHERE key=?", (json.dumps(src), key))
    styles.ensure_schema(con)
    con.execute("INSERT INTO bill_styles(bill, styles, other, basis, at) VALUES ('caserza','[]','no_concierto','text',0)")
    styles.apply(con)
    # not by one guide's category, nor when its shows disagree, nor a support act, nor a comedian
    assert [genres(con, k) for k in ("a", "m", "x", "s", "n")] == [["metal"], [], [], [], []]


def test_the_pages_of_a_show_without_style_are_read_once(con, monkeypatch):
    # owner, 2026-12-24: La Hora de Tomé's ticket page says what it is
    from agenda import venues
    event(con, "a", ["La Hora de Tomé"], [])
    con.execute("UPDATE events SET sources=? WHERE key='a'", (json.dumps([
        {"type": "web", "url": "https://ventaoficial.es/c/tome/", "account": "Venta Oficial", "tickets": "https://shop.example/events/tome"},
        {"type": "web", "url": "https://guia.example/agenda/", "account": "Una guía"}]),))
    asked = []
    pages = {"https://ventaoficial.es/c/tome/": "<p>Actualiza tu navegador</p>", "https://shop.example/events/tome": "<p>Monólogo de humor</p>"}
    monkeypatch.setattr(venues, "fetch", lambda u: asked.append(u) or (pages[u], u))
    styles.ensure_schema(con)
    shows = styles.pending(con)
    assert styles.read_pages(con, shows, log=lambda s: None) == 1
    styles.read_pages(con, shows, log=lambda s: None)
    assert sorted(asked) == sorted(pages)  # not a guide's whole agenda, and each once
    assert "Monólogo" in styles.announcement(con, shows[0])


def test_a_pages_categories_are_kept():
    from agenda import venues
    t = venues.page_text('<title>Grex</title><p>Grex</p><footer><a href="/c/" rel="tag">Canción de autor</a></footer>')
    assert "[categories] Canción de autor" in t


def test_claude_is_asked_once_per_bill_and_may_not_know(con, monkeypatch):
    event(con, "a1", ["Pothamus"], ["otros"]); event(con, "a2", ["Pothamus"], [])
    event(con, "b", ["Los Sexys"], ["otros"]); event(con, "c", [], ["otros"], "Concierto de órgano")
    asked = []

    def ask(prompt, schema, model):
        shows = json.loads(prompt[prompt.index("[{"):])
        asked.append(len(shows))
        say = {"Pothamus": ("known", ["metal"], "ninguno"), "Los Sexys": ("unknown", ["rock"], "ninguno"),
               "Concierto de órgano": ("text", [], "no_concierto")}
        return {"shows": [dict(zip(("basis", "styles", "other"), say[s["title"]]), id=s["id"]) for s in shows]}

    monkeypatch.setattr(styles.llm, "ask", ask)
    styles.fill(con, log=lambda s: None)
    styles.fill(con, log=lambda s: None)
    assert asked == [3]
    assert genres(con, "a1") == genres(con, "a2") == ["metal"]
    assert genres(con, "b") == ["otros"]  # a guess it says it can't back isn't taken
    assert dict(con.execute("SELECT bill, other FROM bill_styles"))["t:conciertodeorgano"] == "no_concierto"


def test_an_unknown_band_is_asked_again_when_there_is_something_new(con, monkeypatch):
    # owner, 2026-12-23: 718 shows "sin pistas"; Claude saw only our summary, and "unknown" lasted 60 days
    event(con, "h", ["Hetta"], [])
    seen = []

    def ask(prompt, schema, model):
        show = json.loads(prompt[prompt.index("[{"):])[0]
        seen.append(show)
        known = "screamo" in show.get("announcement", "")
        return {"shows": [{"id": 0, "basis": "text" if known else "unknown", "styles": ["punk"] if known else [], "other": "ninguno"}]}

    monkeypatch.setattr(styles.llm, "ask", ask)
    styles.fill(con, log=lambda s: None)
    styles.fill(con, log=lambda s: None)
    assert len(seen) == 1  # nothing new: not asked again
    con.execute("CREATE TABLE IF NOT EXISTS source_text (url TEXT PRIMARY KEY, text TEXT, at REAL)")
    con.execute("INSERT INTO source_text VALUES ('https://sala.example/hetta', ?, 0)",
                ("Otra cosa. " * 200 + "Hetta, screamo desde Portugal",))
    con.execute("UPDATE events SET sources=? WHERE key='h'", (json.dumps([{"type": "web", "url": "https://sala.example/hetta"}]),))
    styles.fill(con, log=lambda s: None)
    assert len(seen) == 2 and len(seen[1]["announcement"]) <= 900
    assert genres(con, "h") == ["punk"]


def test_a_bands_own_account_says_its_style(con, monkeypatch):
    # owner, 2026-12-23: "reclasificar leyendo el instagram del grupo"
    from agenda import bands, igapi
    from agenda.ig import Profile
    con.execute("INSERT INTO posts(shortcode, username, caption, mentions) VALUES ('X1','sala','Este sábado p.o.r.n.t.r.u.c.k y más','[]')")
    event(con, "a", ["Porntruck"], []); event(con, "b", ["Florida"], []); event(con, "c", ["Nadie Aquí"], [])
    con.execute("UPDATE events SET sources=? WHERE key='a'", (json.dumps([{"type": "ig", "url": "https://www.instagram.com/p/X1/"}]),))
    asked, briefs = [], []

    def fetch(u):
        asked.append(u)
        if u == "nadieaqui":
            raise igapi.NotPro(u)
        p = Profile(username=u, full_name=u, bio="Rock'n'Oi! Madrid" if "p.o" in u else "Official Florida", followers=1, external_url=None)
        p.posts = []
        return p

    def ask(prompt, schema, model):
        shows = json.loads(prompt[prompt.index("[{"):])
        briefs.append({s["title"]: s for s in shows})
        return {"shows": [{"id": s["id"], "other": "ninguno", **({"basis": "text", "styles": ["punk"]} if "Oi!" in str(s) else
                          {"basis": "unknown", "styles": []})} for s in shows]}

    monkeypatch.setattr(igapi, "configured", lambda: True)
    monkeypatch.setattr(igapi, "fetch", fetch)
    monkeypatch.setattr(styles.llm, "ask", ask)
    styles.fill(con, log=lambda s: None)
    styles.fill(con, log=lambda s: None)
    assert asked == ["p.o.r.n.t.r.u.c.k", "florida", "nadieaqui"]  # the one the post names first; each once
    assert genres(con, "a") == ["punk"] and genres(con, "b") == []
    assert "tried" in briefs[0]["Florida"]["instagram"][0]["handle"] and "instagram" not in briefs[0]["Nadie Aquí"]
    assert bands.handle_in("Verea", ["con @vereamusic y @vereanda"]) == "vereamusic"


def test_the_bands_other_bills_are_a_hint(con):
    event(con, "a", ["Hora Zulu", "Def Con Dos"], ["punk", "rock"])
    event(con, "b", ["Hora Zulu", "XpresidentX"], [])
    styles.ensure_schema(con)
    r = con.execute("SELECT * FROM events WHERE key='b'").fetchone()
    assert styles._brief(con, r, styles._elsewhere(con))["elsewhere"] == ["punk", "rock"]


def test_answers_from_before_the_new_styles_are_used(con):
    # owner, 2026-12-16: classical, pop, reggae/ska and latin, out of "Otros"; urbana with hip-hop
    for key, other in (("Coral", "clasica"), ("Skatalà", "reggae_ska"), ("Trapero", "urbana"), ("Humorista", "no_concierto")):
        event(con, key, [key], ["otros"])
        styles.ensure_schema(con)
        con.execute("INSERT INTO bill_styles(bill, styles, other, basis, at) VALUES (?,'[]',?,'text',0)", (styles.db._pkey(key), other))
    styles.apply(con)
    assert [genres(con, k) for k in ("Coral", "Skatalà", "Trapero", "Humorista")] == [
        ["clasica"], ["reggae"], ["hiphop"], ["otros"]]


def test_listing_categories_reach_the_new_styles():
    from agenda import config, union25
    assert [config.CC_STYLE[c][0] for c in ("Reggae/Ska", "Pop", "Música Latina", "Clásica")] == [
        ["reggae"], ["pop"], ["latina"], ["clasica"]]
    got = [union25.styles(c)[0] for c in ("Reggae", "Reggaeton", "Ska", "Latina", "Ópera", "Pop", "Pop-Rock", "Punk")]
    assert got == [["reggae"], ["hiphop"], ["reggae"], ["latina"], ["clasica"], ["pop"], ["indie", "rock"], ["punk"]]


def test_every_style_has_its_page_names():
    from agenda import config, hubs
    ours = set(config.STYLES) - {"otros"}
    assert ours == set(hubs.STYLE_SLUG) == set(hubs.STYLE_TITLE) == set(hubs.STYLE_SHORT)


def test_hardcore_goes_into_punk_and_stays_as_a_subgenre(con):
    from agenda import db, subgenres
    event(con, "a", ["Noviembre"], ["hardcore", "punk"]); event(con, "b", ["Otro"], ["metal"])
    db.merge_styles(con); db.merge_styles(con)
    r = con.execute("SELECT * FROM events WHERE key='a'").fetchone()
    assert (genres(con, "a"), genres(con, "b")) == (["punk"], ["metal"])
    assert json.loads(r["tags"]) == ["hardcore"] and "hardcore" in subgenres.of_event(r)
    event(con, "c", ["Otra"], ["emo"])  # emo too, later that day
    db.merge_styles(con)
    assert genres(con, "c") == ["punk"]
    assert "emo" in subgenres.of_event(con.execute("SELECT * FROM events WHERE key='c'").fetchone())
    assert "hardcore" not in subgenres.find("post-hardcore, melodic hardcore y hardcore punk")


def test_an_old_style_page_sends_to_the_new_one():
    from agenda import hubs
    page = hubs.moved("granada/punk/")
    assert 'url=/granada/punk/"' in page and 'rel="canonical" href="https://agendaunderground.es/granada/punk/"' in page


def test_one_source_alone_doesnt_change_a_bands_style(con):
    # owner, 2026-12-24: "Yodiablo no parece muy metal": a month's poster of a metal venue against its other dates
    for i in range(4):
        event(con, f"y{i}", ["Yo Diablo"], ["rock"])
    for key, arts, src in (("y", ["Yodiablo"], 1), ("two", ["Yo Diablo"], 2), ("bill", ["Yo Diablo", "Otros"], 1)):
        event(con, key, arts, ["metal"])
        con.execute("UPDATE events SET sources=? WHERE key=?", (json.dumps([{"type": "ig"}] * src), key))
    con.execute("DELETE FROM events WHERE key='two'")
    assert styles.outvoted(con) == 1
    assert genres(con, "y") == ["rock"] and genres(con, "bill") == ["metal"]
    event(con, "q0", ["Nuevo"], ["rock"]); event(con, "q1", ["Nuevo"], ["metal"])
    assert styles.outvoted(con) == 0  # too few to say


def test_a_band_has_one_style_on_all_its_shows(con, monkeypatch):
    # owner, 2027-01-01: Guadalupe Plata was jazz, indie or rock depending on the date
    for key, arts, g in (("g1", ["Guadalupe Plata"], ["jazz"]), ("g2", ["Guadalupe Plata"], ["indie", "rock"]),
                         ("g3", ["Guadalupe Plata", "Telonero"], ["punk"]), ("g4", ["Guadalupe Plata"], []),
                         ("fest", ["Guadalupe Plata", "B", "C", "D", "E"], ["metal"]), ("o", ["Otra"], ["indie"]),
                         ("r1", ["Ruido"], ["metal"]), ("r2", ["Ruido"], ["folk"])):
        event(con, key, arts, g)
    asked = []

    def ask(prompt, schema, **kw):
        data = json.loads(prompt.split("Acts (JSON):")[1])
        asked.append([d["name"] for d in data])
        return {"acts": [{"id": d["id"], "kind": "act", "styles": ["rock", "jazz"]} if d["name"] == "Guadalupe Plata"
                         else {"id": d["id"], "kind": "several", "styles": []} for d in data]}
    monkeypatch.setattr(styles.llm, "ask", ask)
    styles.judge_bands(con, log=lambda *_: None)
    assert sorted(asked[0]) == ["Guadalupe Plata", "Ruido"]  # only the ones whose shows disagree
    assert [genres(con, k) for k in ("g1", "g2", "g4")] == [["rock", "jazz"]] * 3
    assert genres(con, "g3") == ["rock", "jazz", "punk"]  # the headliner's, and the support act's
    assert [genres(con, k) for k in ("fest", "o", "r1", "r2")] == [["metal"], ["indie"], ["metal"], ["folk"]]
    event(con, "new", ["Guadalupe Plata"], ["pop"])  # a later source says something else
    styles.apply(con)
    assert genres(con, "new") == ["rock", "jazz"]
    styles.judge_bands(con, log=lambda *_: None)
    assert len(asked) == 1  # once


def test_the_owners_style_is_the_bands(con):
    from agenda import enrich
    event(con, "a", ["Banda"], ["indie"])
    event(con, "b", ["Banda"], ["jazz"])
    con.execute("UPDATE events SET fit=2")
    enrich.apply(con, "a", {"styles": ["metal"]}, None, "x")
    styles.apply(con)
    assert genres(con, "a") == genres(con, "b") == ["metal"]


def test_the_count_of_what_sources_say_gives_the_second_style():
    # owner, 2027-01-01: a counter per band; only as a help, and without the guides' repeated categories
    row = lambda g, src: {"genres": json.dumps(g), "sources": json.dumps(src)}
    web, cc = [{"type": "web", "account": "Sala"}], [{"type": "cc"}]
    n = styles.told([row(["rock"], web)] * 4 + [row(["indie"], web)] + [row(["pop"], cc)] * 3)
    assert n == {"rock": 4, "indie": 1}
    assert styles.with_count(["pop"], n, 7) == ["pop", "rock"]
    assert styles.with_count(["pop"], n, 12) == ["pop"]  # not most of its shows
    assert styles.with_count(["pop", "flamenco"], n, 5) == ["pop", "flamenco"]
    assert styles.with_count([], n, 5) == []
