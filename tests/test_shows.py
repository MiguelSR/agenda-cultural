"""One show, several sources: when two events are the same show (CLAUDE.md, "Events: one show, several
sources" and the cases the owner reported)."""
import json

from agenda import db


def ev(**kw):
    base = dict(date="2026-12-06", time=None, title=None, artists=[], venue=None, city=None, province=None,
                genres=[])
    base.update(kw)
    base["key"] = f"{base['date']}|{base['venue']}|{base['title']}"
    return base


def test_same_show_ignores_spelling_of_band_and_venue():
    # 'Mea Culpa + Lluvia' twice (owner, 2026-11-30)
    a = ev(title="Mea Culpa + Lluvia", artists=["Mea Culpa", "Lluvia"], venue="Rocknrolla", city="Granada",
           province="Granada")
    b = ev(title="Meaculpa + Lluvia", artists=["Meaculpa", "Lluvia"], venue="Rocknrollagranada", city="Granada",
           province="Granada")
    assert db.same_show(a, b)


def test_two_shows_same_night_same_venue_stay_apart():
    # 'Fuet!' and 'HERDOIL' the same night at Sala Totem
    a = ev(title="Fuet!", artists=["Fuet!"], venue="Sala Totem", province="Navarra")
    b = ev(title="HERDOIL + Chulería Joder!", artists=["HERDOIL", "Chulería Joder!"], venue="Sala Totem",
           province="Navarra")
    assert not db.same_show(a, b)


def test_nameless_post_joins_only_if_styles_and_times_agree():
    # Saratoga at El Tren showed "Fiesta techno y acid…" (owner, 2026-12-06)
    saratoga = ev(title="Saratoga", artists=["Saratoga"], venue="El Tren", province="Granada", genres=["metal"],
                  time="21:00")
    techno = ev(title="SSF", venue="El Tren", province="Granada", genres=["electronica"], time="23:59")
    assert not db.same_show(saratoga, techno)
    far = ev(title="SSF", venue="El Tren", province="Granada", time="23:59")
    assert not db.same_show(saratoga, far)  # 3 h apart
    near = ev(title="SSF", venue="El Tren", province="Granada", genres=["metal"], time="21:30")
    assert db.same_show(saratoga, near)


def test_show_moved_to_another_room_is_the_same_bill_in_town():
    # Bloodhunter + Death & Legacy: Sala Nazca in one listing, Sala Uni in another (owner, 2026-12-02)
    a = ev(title="Bloodhunter", artists=["Bloodhunter", "Death & Legacy"], venue="Sala Nazca", city="Madrid",
           province="Madrid")
    b = ev(title="Bloodhunter + Death & Legacy", artists=["Bloodhunter"], venue="Sala Uni", city="Madrid",
           province="Madrid")
    assert db.same_show(a, b)


def test_different_provinces_never_the_same_venue():
    assert not db.same_venue({"venue": "Sala X", "city": None, "province": "Madrid"},
                             {"venue": "Sala X", "city": None, "province": "Sevilla"})


def _sources(con, key):
    return [s["type"] for s in json.loads(con.execute("SELECT sources FROM events WHERE key=?", (key,)).fetchone()[0])]


def test_upsert_joins_sources_and_prefers_instagram_text(con):
    a = ev(title="Avulsed", artists=["Avulsed"], venue="Sala El Tren", city="Granada", province="Granada",
           description="Listado")
    db.upsert_event(con, a, {"type": "cc", "url": "https://conciertos.club/x"})
    b = ev(title="Avulsed + Carnation", artists=["Avulsed", "Carnation"], venue="El Tren", city="Granada",
           province="Granada", description="Texto del post")
    db.upsert_event(con, b, {"type": "ig", "url": "https://www.instagram.com/p/X/", "account": "salatren"})
    rows = con.execute("SELECT key, description FROM events").fetchall()
    assert len(rows) == 1
    assert rows[0]["description"] == "Texto del post"
    assert _sources(con, rows[0]["key"]) == ["cc", "ig"]


def test_two_conciertos_club_listings_are_never_joined(con):
    # tablaos: several shows a night at one venue, all from conciertos.club
    for n, t in enumerate(["Tablao 1", "Tablao 2"]):
        db.upsert_event(con, ev(title=t, venue="Tablao Flamenco", province="Sevilla"),
                        {"type": "cc", "url": f"https://conciertos.club/{n}"})
    assert con.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 2


def test_no_conciertos_club_image_over_another(con):
    # owner, 2026-12-06: conciertos.club images always give way
    a = ev(title="Banda", artists=["Banda"], venue="Sala", province="Madrid",
           image_url="https://conciertos.club/img/1.jpg")
    db.upsert_event(con, a, {"type": "cc", "url": "https://conciertos.club/1"})
    b = dict(a, image_url="https://scontent.cdninstagram.com/p.jpg")
    db.upsert_event(con, b, {"type": "ig", "url": "https://www.instagram.com/p/Y/"})
    assert con.execute("SELECT image_url FROM events").fetchone()[0].startswith("https://scontent")


def test_dedupe_joins_what_arrived_apart(con):
    import datetime as dt
    d = (dt.date.today() + dt.timedelta(days=2)).isoformat()
    con.execute("INSERT INTO events(key, date, title, artists, venue, city, province, genres, sources) VALUES"
                " (?,?,?,?,?,?,?,?,?), (?,?,?,?,?,?,?,?,?)",
                (f"{d}|a|x", d, "Mea Culpa", '["Mea Culpa"]', "Planta Baja", "Granada", "Granada", "[]",
                 '[{"type": "ig", "url": "u1"}]',
                 f"{d}|b|y", d, "Meaculpa", '["Meaculpa"]', "Sala Planta Baja", "Granada", "Granada", "[]",
                 '[{"type": "cc", "url": "u2"}]'))
    assert db.dedupe_events(con) == 1
    assert con.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 1


def test_dedupe_keeps_apart_a_pair_judged_two_shows(con):
    # 2026-12-18: La Gata y El Drago (20:00) split by hand from Andrés Duende (22:30) at the Rincón del Arte Nuevo
    import datetime as dt
    from agenda import dupes
    d = (dt.date.today() + dt.timedelta(days=2)).isoformat()
    con.execute("INSERT INTO events(key, date, title, artists, venue, city, province, genres, sources) VALUES"
                " (?,?,?,?,?,?,?,?,?), (?,?,?,?,?,?,?,?,?)",
                (f"{d}|a|x", d, "Mea Culpa", '["Mea Culpa"]', "Planta Baja", "Granada", "Granada", "[]",
                 '[{"type": "ig", "url": "u1"}]',
                 f"{d}|b|y", d, "Meaculpa", '["Meaculpa"]', "Sala Planta Baja", "Granada", "Granada", "[]",
                 '[{"type": "web", "url": "u2"}]'))
    dupes.ensure_schema(con)
    con.execute("INSERT INTO dupe_pairs(a, b, same, at) VALUES (?, ?, 0, 0)", (f"{d}|b|y", f"{d}|a|x"))
    assert db.dedupe_events(con) == 0
    assert con.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 2


def test_vetoed_events_are_never_shown(con):
    # owner, 2026-12-06: no Candlelight concerts on the site (veto.txt)
    assert db.vetoed("Tributo a Queen", ["Candlelight"]) and db.vetoed("Candlelight: Vivaldi", [])
    assert not db.vetoed("Avulsed + Carnation", '["Avulsed", "Carnation"]')
    # owner, 2026-12-07: The Jazz Room and tributes, whatever the source
    assert db.vetoed("Un viaje al corazón de CubaThe Jazz Room", [])
    assert db.vetoed("Red Zeppelin. Tributo a Led Zeppelin", []) and db.vetoed("Bublé Christmas Tribute", []) and db.vetoed("Porn_tributo_korn", [])
    assert db.vetoed("LLAS BAND (versiones)", []) and not db.vetoed("Contribución sonora", ["Atributos"])
    db.upsert_event(con, ev(title="Candlelight: Coldplay", venue="Iglesia", fit=1), {"type": "cc", "url": "u1"})
    assert con.execute("SELECT fit FROM events").fetchone()["fit"] == 0
    con.execute("INSERT INTO events(key, date, title, artists, fit, sources) VALUES"
                " ('k2', '2026-12-07', 'Clásicos de Navidad', '[\"Candlelight\"]', 2, '[]')")
    assert db.apply_veto(con) == 1
    assert con.execute("SELECT fit FROM events WHERE key='k2'").fetchone()["fit"] == 0


def test_estado_metal_fest_three_times_is_one_show(con):
    # owner, 2026-12-07: Estado Metal Fest (Sala Riff) shown three times
    import datetime as dt
    d = (dt.date.today() + dt.timedelta(days=5)).isoformat()
    rows = [
        ("Estado Metal Fest", ["Estado Metal Fest"], "Sala Riff", "Armilla", "20:30", "cc"),
        ("Estado Metal Fest: Eshtadur + King Band", ["Eshtadur", "King Band"], "Estado Metal Fest", "Granada", None, "ig"),
        ("Los Cuervos + Fabulae Dramatis", ["Los Cuervos", "Fabulae Dramatis"], None, "Granada", None, "ig"),
        ("Eshtadur + King + Fabulæ Dramatis + Aeon Cult", ["Eshtadur", "King", "Fabulæ Dramatis", "Aeon Cult"],
         "Sala Riff", "Armilla", "20:30", "ig"),
    ]
    for n, (t, arts, venue, city, hour, kind) in enumerate(rows):
        con.execute("INSERT INTO events(key, date, time, title, artists, venue, city, province, genres, fit, sources)"
                    " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (f"{d}|{n}", d, hour, t, json.dumps(arts), venue, city, "Granada", '["metal"]', 3,
                     json.dumps([{"type": kind, "url": f"u{n}"}])))
    db.dedupe_events(con)
    left = con.execute("SELECT title, venue FROM events").fetchall()
    assert len(left) == 1
    assert left[0]["venue"] == "Sala Riff" and left[0]["title"].startswith("Estado Metal Fest: Eshtadur")


def test_festival_named_by_its_full_title_joins_its_bill():
    # owner, 2026-12-12: Buio Omega Fest twice at Sala Riff (union25 gave the whole title as its one artist)
    fest = ev(title="Buio Omega Fest: A Night of Gore", artists=["Buio Omega Fest: A Night of Gore"],
              venue="Sala Riff", city="Armilla", province="Granada", time="20:30", genres=["metal"])
    bill = ev(title="Gruesome Stuff Relish + Cannibal Ferox + Immune to Them",
              artists=["Gruesome Stuff Relish", "Cannibal Ferox", "Immune to Them"],
              venue="Sala Riff", city="Granada", province="Granada", time=None, genres=["metal", "hardcore"])
    assert db.same_show(fest, bill)
    other = ev(title="Avulsed", artists=["Avulsed"], venue="Sala Riff", city="Armilla", province="Granada",
               time="20:30", genres=["metal"])
    assert db.same_show(fest, other)  # name-less: venue, styles and times agree
    assert not db.same_show(ev(**{**fest, "genres": ["techno"]}), bill)


def test_band_posting_in_first_person_is_the_headliner():
    # owner, 2026-12-12: 'Razorbleed + Ekuasym' (14 Feb, Planta Baja) lacked Terminal Violence and Radity:
    # their collab post on Napalm in the Morning's grid said "junto a @_razorbleed_ y @ekuasym"
    from agenda import events
    assert "first person" in events.RULES and "Photo by X" in events.RULES
    assert 'never "Mercy"' in events.RULES  # owner, 2026-12-26: Yo Diablo's own post, "volvemos a MERCY", shown as a band Mercy


def test_tour_list_place_starting_with_plus_is_not_a_support_act():
    # owner, 2026-12-12: Hamlet at the +Espárrago festival (Huétor-Tájar, 3 Apr) was shown as 'Hamlet + Espárrago'
    from agenda import events
    assert "+ESPÁRRAGO" in events.RULES and "not a support act" in events.RULES


def test_same_lineup_spellings_and_places():
    a = ev(title="De La Cueva", artists=["De La Cueva"], venue="Sala López", province="Zaragoza")
    b = ev(title="Delacueva", artists=["Delacueva"], venue="Sala López", province="Zaragoza")
    assert db.same_show(a, b)
    # no venue on one side: one band in common is enough
    riff = ev(title="Nurcry + Descent to Hell + Arghost", artists=["Nurcry", "Descent to Hell", "Arghost"],
              venue="Sala Riff", city="Armilla", province="Granada")
    assert db.same_show(riff, ev(title="Arghost", artists=["ARGHOST"], city="Granada", province="Granada"))
    # one band at two named places the same day can be two shows
    x = ev(title="Son de Camagüey", artists=["Son de Camagüey"], venue="A Reixa", city="Santiago",
           province="A Coruña")
    y = ev(title="Son de Camagüey", artists=["Son de Camagüey"], venue="Riquela Club", city="A Coruña",
           province="A Coruña")
    assert not db.same_show(x, y)
    # two in common at different places: the same bill with a wrong room
    assert db.same_show(ev(title="Avulsed + Fleshcrawl", artists=["Avulsed", "Fleshcrawl"], venue="Revi Live",
                           province="Madrid"),
                        ev(title="Fleshcrawl + Avulsed", artists=["Fleshcrawl", "Avulsed"], venue="Barracudas",
                           province="Madrid"))
    # a series under one name is not a performer
    assert not db.same_show(ev(title="Tributo a Queen", artists=["Candlelight"], venue="Iglesia", province="Madrid"),
                            ev(title="Vivaldi", artists=["Candlelight"], venue="Ateneo", province="Madrid"))


def test_same_festival_under_two_names():
    a = ev(title="Bad Enemies Part II", artists=["Bad Enemies"], venue="Sala Riff", province="Granada")
    b = ev(title="Bad Enemies Fest 2027", city="Granada", province="Granada")
    assert db.same_show(a, b)
    # a festival day with a band named is not name-less
    doc = ev(title="12 Festival Andalucía Über Alles: Doctrina", artists=["Doctrina"], venue="Sala Hollander",
             province="Sevilla", time="20:00")
    assert db._words(doc)
    assert not db.same_show(doc, ev(title="Orsini", artists=["ORSINI"], venue="Sala Hollander", province="Sevilla",
                                    time="21:00"))


def test_a_festival_with_its_town_in_one_name_only():
    # TesayRo Málaga Metal Fest twice on 30 January (owner, 2026-12-26)
    a = ev(date="2027-01-30", title="Tesayrometalfest: Discerptus + Omission", artists=["Discerptus", "Omission"], time="16:00",
           venue="Eddy's Factory", city="Málaga", province="Málaga")
    b = ev(date="2027-01-30", title="TesayRo Málaga Metal Fest", artists=[], city="Málaga", province="Málaga")
    assert db.same_show(a, b)
    assert not db.same_show(a, ev(date="2027-01-30", title="Málaga Metal Fest", artists=[], city="Málaga", province="Málaga"))


def test_a_numbered_festival_under_two_numbers():
    # Skulls of Metal's two confirmations were two shows (owner, 2026-12-26)
    a = ev(date="2027-10-09", title="25° Skulls of Metal: Leize", artists=["Leize"], city="Begíjar", province="Jaén")
    b = ev(date="2027-10-09", title="Skulls of Metal XXV: Neurosis", artists=["Neurosis"], venue="Recinto Ferial",
           city="Begíjar", province="Jaén")
    assert db.same_show(a, b)
    assert not db.same_show(a, {**b, "title": "Noche de Metal XXV: Neurosis"})
    assert not db.same_show({**a, "title": "Skulls of Metal: Leize"}, {**b, "title": "Skulls of Metal Club: Neurosis"})
    assert not db.EDITION.search("Duro XXL") and db.EDITION.search("II Kucharock Festival")


def test_testarudes_article_venue_spelling_and_wrong_province():
    # 'Les Testarudes' and 'Testarudes' twice (owner, 2026-12-08)
    a = ev(date="2026-12-18", title="Les Testarudes", artists=["Les Testarudes"], venue="D8 Sorkuntza Faktoria",
           city="Bilbao-Bilbo", province="Bizkaia")
    b = ev(date="2026-12-18", title="Testarudes", artists=["Testarudes"], venue="D8 Sorkunza", city="Bilbao",
           province="Bizkaia")
    assert db.same_show(a, b)
    c = ev(date="2026-12-12", title="Les Testarudes", artists=["Les Testarudes"], city="Castelló de la Plana",
           province="Castellón")
    d = ev(date="2026-12-12", title="Testarudes", artists=["Testarudes"], venue="Aniversari de Les Normes",
           city="Castelló", province="Barcelona")
    assert db.same_show(c, d)
    # the whole bill in another province: one of them is wrong
    e = ev(title="Avulsed + Empire of Disease", artists=["Avulsed", "Empire of Disease"], venue="Estudios Groove",
           city="Madrid", province="Madrid")
    f = ev(title="AVULSED + EMPIRE OF DISEASE", artists=["AVULSED + EMPIRE OF DISEASE"], venue="Groove",
           province="Bizkaia")
    assert db.same_show(e, f)
    # one band alone in two towns, two festivals sharing a few bands: apart
    g = ev(title="Dani Nel·lo", artists=["Dani Nel·lo"], venue="Auditorio El Círculo", city="Burgos", province="Burgos")
    h = ev(title="Dani Nel·lo", artists=["Dani Nel·lo"], venue="Fundació Circuit", city="Borges", province="Barcelona")
    assert not db.same_show(g, h)
    i = ev(title="Extremúsika", artists=["Sôber", "Linaje", "Saratoga", "Laura DSK"], venue="Recinto Hípico",
           city="Cáceres", province="Cáceres")
    j = ev(title="Viña Rock", artists=["Mägo de Oz", "Sôber", "Porretas", "Laura DSK"], city="Villarrobledo",
           province="Albacete")
    assert not db.same_show(i, j)


def test_bill_in_one_string_is_split(con):
    db.upsert_event(con, ev(title="Restos + The Pink Stones", artists=["THE PINK STONES + RESTOS"],
                            venue="Factoría Cultural", city="Avilés", province="Asturias"),
                    {"type": "web", "url": "https://a.example/x"})
    row = con.execute("SELECT artists FROM events").fetchone()
    assert json.loads(row["artists"]) == ["THE PINK STONES", "RESTOS"]


def test_cineforum_three_times_is_one():
    # 'Cinefórum: Mr. Wain' at CSC La Nave, 'Cineforum: «Mr. Wain»' and 'Cine Fórum' at La Nave (owner, 2026-12-08)
    a = ev(title="Cinefórum: Mr. Wain", venue="CSC La Nave", city="Málaga", province="Málaga", time="19:00")
    b = ev(title="Cineforum: «Mr. Wain»", venue="La Nave", city="Málaga", province="Málaga", time="19:00")
    c = ev(title="Cine Fórum", venue="La Nave", city="Málaga", province="Málaga", time="19:00")
    assert db.same_show(a, b) and db.same_show(a, c) and db.same_show(b, c)
    # same heading, different bills: two shows
    d = ev(title="Jam session: Rata", venue="La Nave", province="Málaga")
    e = ev(title="Jam session: Medalla", venue="La Nave", province="Málaga")
    assert not db.same_show(d, e)


def test_one_letter_apart_at_one_venue_is_one_show():
    # 'Jon Doe' (conciertos.club) and 'John Doe' (Córdoba Rock) at La Lolaina, Nigüelas (owner, 2026-12-10)
    a = ev(title="Jon Doe", artists=["Jon Doe"], venue="La Lolaina", city="Nigüelas", province="Granada",
           time="21:30", genres=["rock", "indie"])
    b = ev(title="John Doe", artists=["John Doe"], venue="La Lolaina", city="Nigüelas", province="Granada",
           time="21:30", genres=["punk"])
    assert db.same_show(a, b)
    # other bands the same night there stay apart
    c = ev(title="Garnata", artists=["Garnata"], venue="La Lolaina", province="Granada", time="21:30")
    assert not db.same_show(a, c)


def test_performer_spelt_otherwise_same_venue_and_time():
    # owner, 2026-12-11: 'DJ Ruidosa' (Lemon Rock's website) and 'Ruidos S.A. (DJ set)' (its Instagram), both 23:45
    a = {"date": "2026-12-11", "time": "23:45", "title": "DJ Ruidosa", "artists": ["Ruidosa"], "venue": "Lemon Rock",
         "city": None, "province": "Granada", "genres": ["electronica", "indie"]}
    b = {"date": "2026-12-11", "time": "23:45", "title": "Ruidos S.A. (DJ set)", "artists": ["Ruidos S.A."],
         "venue": "Lemon Rock Granada", "city": "Granada", "province": "Granada", "genres": ["otros"]}
    assert db.same_show(a, b)
    assert not db.same_show(a, {**b, "time": "21:00"})  # different times: could be two sessions


def test_venue_words_in_another_order_and_a_cycle_without_bands():
    # owner, 2026-12-11: 'Navidad Flamenca' at JJ Taberna (website) = 'Ciclo de Flamenco' at Taberna JJ (Instagram), 17:00
    a = {"date": "2026-12-12", "time": "17:00", "title": "Navidad Flamenca", "artists": ["Navidad Flamenca"],
         "venue": "JJ Taberna", "city": "Granada", "province": "Granada", "genres": ["flamenco"]}
    b = {"date": "2026-12-12", "time": "17:00", "title": "Ciclo de Flamenco", "artists": [],
         "venue": "Taberna JJ", "city": "Granada", "province": "Granada", "genres": ["flamenco"]}
    assert db.same_venue(a, b) and db.same_show(a, b)
    # Radio Crooner the same night there, one without a time
    rc = {"date": "2026-12-25", "time": "20:30", "title": "Navijazz: Radio Crooner", "artists": ["Radio Crooner"],
          "venue": "JJ Taberna", "city": None, "province": "Granada", "genres": ["jazz"]}
    assert db.same_show(rc, {**rc, "time": None, "title": "Radio Crooner", "venue": "Taberna JJ"})
    # two club nights at Apolo at midnight, two rooms of Clasijazz at 18:00: apart
    n = {"date": "2026-12-16", "time": "00:00", "title": "NALGAS Club", "artists": [], "venue": "Apolo",
         "city": "Barcelona", "province": "Barcelona", "genres": ["electronica"]}
    assert not db.same_show(n, {**n, "title": "BRESH CLUB", "artists": ["Bresh"]})
    c = {"date": "2026-12-11", "time": "18:00", "title": "Tardes de Dixieland", "artists": [],
         "venue": "Clasijazz (Port of Spain)", "city": "Almería", "province": "Almería", "genres": ["jazz"]}
    assert not db.same_show(c, {**c, "title": "Mini Jam", "artists": ["Mini Jam"], "venue": "Clasijazz Café"})


def test_a_cycle_without_bands_joins_the_show_that_names_the_cycle():
    # owner, 2026-12-14: 'NaviJaZZ JJ' (the cycle's page read again, no names) beside 'Le Gatto Swing Band' at
    # Taberna JJ, 20:30, and 'NAVIJAZZ' (20:30) beside 'Roda Samba Jazz' (no time), whose descriptions name the cycle
    bare = {"date": "2027-01-02", "time": "20:30", "title": "NaviJaZZ JJ", "artists": [], "venue": "JJ Taberna",
            "city": "Granada", "province": "Granada", "genres": ["jazz"],
            "description": "Ciclo de jazz de Navidad NaviJaZZ en JJ Taberna. Artistas no indicados en el texto."}
    named = {**bare, "title": "Le Gatto Swing Band", "artists": ["Le Gatto Swing Band"],
             "description": "Ciclo NAVIJAZZ, XI Ciclo de Jazz de Taberna JJ por su 50 aniversario."}
    assert db.same_show(bare, named) and db.same_show(named, {**bare, "title": "NAVIJAZZ", "time": None})
    assert not db.same_show(bare, {**named, "time": "23:00"})  # another hour: another show
    assert not db.same_show(bare, {**named, "description": "Swing para bailar."})  # the cycle isn't named


def test_event_name_is_not_a_performer():
    # owner, 2026-12-11: 'Pull Up Crew' (the night's name at Inferno, Jaén) shown as a band beside its line-up.
    # The extraction rules say so to Claude; code drops what reads plainly as a night's name.
    from agenda.events import RULES
    assert "Pull Up Crew: Looeegee + Arrítmico + O-Live" in RULES
    assert "Basktard Rock is what they call their music" in RULES  # owner, 2026-12-24: shown as a third band
    t, a = db.event_name("Alberta + Recreo + Noche Punk: Alberta, Recreo",
                         ["Alberta", "Recreo", "Noche Punk: Alberta, Recreo"])
    assert (t, a) == ("Noche Punk: Alberta + Recreo", ["Alberta", "Recreo"])
    t, a = db.event_name("x", ["Little Victor", "Spunyboys", "BIG DUCKTAIL'S PARTY WEEKEND"])
    assert (t, a) == ("BIG DUCKTAIL'S PARTY WEEKEND: Little Victor + Spunyboys", ["Little Victor", "Spunyboys"])
    t, a = db.event_name("Metal Orange Fest", ["Metal Orange Fest: Sworn, Balmog, Orthodoxy..."])
    assert a == ["Sworn", "Balmog", "Orthodoxy"] and t == "Metal Orange Fest: Sworn + Balmog + Orthodoxy"
    assert db.event_name("Mata + Kennah", ["Mata", "Kennah", "Welcome 2027: DJ Mata, DJ Kennah"])[1] == ["Mata", "Kennah"]
    # left alone: a show's subtitle, a band alone, a band with 'Noche'/'Night' inside its name
    for arts in (["Wicked: El Musical"], ["Charlotte Blues Band: Estrellas del Soul"], ["JUST A BLUES NIGHT"],
                 ["Nano y Los Clientes de la Noche", "Edguy"], ["The Night Flight Orchestra", "Amon Amarth"]):
        assert db.event_name("t", arts) == ("t", arts)


def test_taberna_j_and_j_is_jj_taberna_and_a_cycle_named_as_performer():
    # owner, 2026-12-14: union25 writes 'Taberna J&J'; Amparo Sánchez y Mane Ferret and the flamenco Saturdays were twice
    a = {"date": "2026-12-19", "time": "21:00", "title": "Amparo Sánchez y Mane Ferret",
         "artists": ["Amparo Sánchez y Mane Ferret"], "venue": "JJ Taberna", "city": "Granada", "province": "Granada",
         "genres": ["otros"]}
    b = {**a, "title": "Amparo Sánchez + Mané Ferrer", "artists": ["Amparo Sánchez", "Mané Ferrer"],
         "venue": "Taberna J&J", "genres": ["jazz"]}
    assert db.same_venue(a, b) and db.same_show(a, b)
    f = {"date": "2026-12-19", "time": "17:00", "title": "Navidad Flamenca", "artists": ["Navidad Flamenca"],
         "venue": "JJ Taberna", "city": "Granada", "province": "Granada", "genres": ["flamenco"]}
    g = {**f, "title": "XI Ciclo Flamenco: Silvia de Lolo", "artists": ["XI Ciclo Flamenco: Silvia de Lolo"],
         "venue": "Taberna J&J"}
    assert db.same_show(f, g) and not db.same_show(f, {**g, "time": "20:30"})



def test_a_tablao_with_and_without_flamenco_in_its_name():
    # owner, 2026-12-19: 'Zambomba flamenca en Torero' at Tablao Torero (Madrid en Vivo's Instagram) and 'Essential
    # Flamenco' at Tablao Flamenco Torero (its website), 23 Dec, 18:00: the zambomba is that week's show of its passes
    a = {"date": "2026-12-23", "time": "18:00", "title": "Zambomba flamenca en Torero", "artists": [],
         "venue": "Tablao Torero", "city": "Madrid", "province": "Madrid", "genres": ["flamenco"]}
    b = {**a, "title": "Essential Flamenco", "venue": "Tablao Flamenco Torero"}
    assert db.same_venue(a, b) and db.same_show(a, b)
    assert not db.same_show(a, {**b, "time": "21:00"})
    assert not db.same_venue(a, {**b, "venue": "Tablao Flamenco Cardamomo"})

def _palante(con, *shows):
    from agenda import db
    for i, (title, arts, venue, account) in enumerate(shows):
        db.upsert_event(con, {"key": f"2099-12-26|{i}|x", "date": "2099-12-26", "title": title, "artists": arts, "venue": venue,
                              "city": "Jerez de la Frontera", "province": "Cádiz", "genres": ["rock"] if i else ["indie"], "fit": 2},
                        {"type": "ig", "url": f"https://www.instagram.com/p/{i}/", "account": account})
    return [(r["title"], json.loads(r["artists"])) for r in con.execute("SELECT * FROM events WHERE date='2099-12-26'")]


def test_a_festivals_line_up_given_by_accounts_is_kept(con):
    # owner, 2026-12-17: Palante Fest stayed 'Parquesvr' alone, its other bands were '@maddeningflames'…
    bill = ["parquesvr", "maddeningflames", "zeroazucarband", "nomamutband"]
    (got,) = _palante(con, ("Palante Fest: Parquesvr", ["Parquesvr"], "La Bodega Skate Center", "labodegaskate"),
                      ("Palante Fest", bill, "La Bodega Skate", "palantefest"))
    assert got == ("Palante Fest: Parquesvr + maddeningflames + zeroazucarband + nomamutband", ["Parquesvr", *bill[1:]])


def test_names_replace_the_accounts_of_the_same_bill(con):
    # owner, 2026-12-20: Fun House's Instagram gave the bill as handles, its website and conciertos.club the names
    from agenda import db
    base = {"date": "2099-12-25", "time": "20:30", "venue": "Fun House", "city": "Madrid", "province": "Madrid",
            "genres": ["punk"], "fit": 3}
    db.upsert_event(con, {**base, "key": "2099-12-25|funhouse|a", "title": "grizzlygreasy + capitanentresijos + varonaspower",
                          "artists": ["grizzlygreasy", "capitanentresijos", "varonaspower"]},
                    {"type": "ig", "url": "https://www.instagram.com/p/fh/", "account": "funhousemusicbar"})
    db.upsert_event(con, {**base, "key": "2099-12-25|funhouse|b", "title": "Capitán Entresijos + Varonas + Greasy & Grizzly",
                          "artists": ["Capitán Entresijos", "Varonas", "Greasy & Grizzly"]},
                    {"type": "web", "url": "https://funhouse.example/c/", "account": "Fun House"})
    rows = [json.loads(r[0]) for r in con.execute("SELECT artists FROM events WHERE date='2099-12-25'")]
    assert rows == [["Capitán Entresijos", "Varonas", "Greasy & Grizzly"]]


def test_a_band_announced_alone_by_the_festival_plays_at_it(con):
    # owner, 2026-12-17: 'Maddening Flames' was a show apart from Palante Fest
    fest = ("Palante Fest: Parquesvr", ["Parquesvr"], "La Bodega Skate Center", "labodegaskate")
    (got,) = _palante(con, fest, ("Maddening Flames", ["Maddening Flames"], "La Bodega Skate", "palantefest"))
    assert got == ("Palante Fest: Parquesvr + Maddening Flames", ["Parquesvr", "Maddening Flames"])


def test_another_show_at_the_festivals_venue_stays_apart(con):
    fest = ("Palante Fest: Parquesvr", ["Parquesvr"], "La Bodega Skate Center", "palantefest")
    assert len(_palante(con, fest, ("Otra Banda", ["Otra Banda"], "La Bodega Skate", "labodegaskate"),
                        ("DJ Crocket", ["DJ Crocket"], "La Librería", "palantefest"))) == 3


def test_one_act_at_two_places_hours_apart_is_two_shows(con):
    # DJ Joaquín at Planta Baja in the afternoon and at Lemon Rock at night (2026-12-17)
    from agenda import dupes, review
    place = dict(city="Granada", province="Granada", sources='[{"type": "web", "url": "https://a.es"}]')
    a = ev(title="PLANTARDE con Joaquin2edicion", artists=["Joaquin2edicion"], venue="Planta Baja", time="16:30", **place)
    b = ev(title="Joaquin2edicion", artists=["Joaquin2edicion"], venue="Lemon Rock", time="22:45", **place)
    assert not db.same_show(a, b) and not dupes.suspicious(a, b)
    a["price"] = a["description"] = b["price"] = b["description"] = None
    assert "dos sitios" in (review.refuse(con, {"op": "merge"}, {**a, "artists": "[]"}, b) or "")
    moved = {**b, "time": "17:30"}
    assert db.same_show(a, moved) and dupes.suspicious(a, moved)
    assert not db.played_twice(a, {**b, "time": None})


def test_two_pages_of_one_site_at_different_hours_are_two_shows():
    # Tempo Audiophile Club (2026-12-20): 17:30 in the lounge, 23:00 another session; both titles say "Sala Lounge"
    page = lambda u: json.dumps([{"type": "web", "url": u}])
    a = ev(title="La Coctelera: Luca Bernascone - Sala Lounge", artists=["Luca Bernascone"], venue="Tempo Audiophile Club",
           province="Madrid", time="17:30", sources=page("https://tempoclub.es/evento/la-coctelera-luca-bernascone/"))
    b = ev(title="Roberto Tempo & Fabio Hurtado (Sala Lounge)", artists=["Roberto Tempo", "Fabio Hurtado"],
           venue="Tempo Audiophile Club", province="Madrid", time="23:00",
           sources=page("https://tempoclub.es/evento/roberto-tempo-fabio-hurtado/"))
    assert not db.same_show(a, b)
    # Marula: the concert at 22:00 and the club night after it, 'boogaloo' in both
    c = ev(title="Papa Orbe & Salsa Boogaloo Syndicate", artists=["Papa Orbe & Salsa Boogaloo Syndicate"],
           venue="Marula Café", province="Barcelona", time="22:00", sources=page("https://marulacafe.com/evento/papa-orbe/"))
    d = ev(title="Much Boogaloo + Blanquito dj", artists=["Much Boogaloo", "Blanquito dj"], venue="Marula Café",
           province="Barcelona", time="00:00", sources=page("https://marulacafe.com/evento/much-boogaloo-blanquito-dj/"))
    assert not db.same_show(c, d)
    # an agenda and the show's own page, a little apart, are still one show
    e = ev(title="Much Boogaloo", artists=["Much Boogaloo"], venue="Marula Café", province="Barcelona", time="23:30",
           sources=page("https://marulacafe.com/agenda/"))
    assert db.same_show(d, e)



def test_two_pages_of_one_site_without_a_performer_in_common_are_two_shows():
    # 2026-12-21, review's doubts: Auditorio Nacional's two rooms at 19:30 were joined on 'navidad'
    page = lambda u: json.dumps([{"type": "web", "url": u}])
    a = ev(title="Orquesta Sinfónica de Madrid: Concierto de Navidad", artists=["Orquesta Sinfónica de Madrid", "Miguel Romea"],
           venue="Auditorio Nacional", province="Madrid", time="19:30",
           sources=page("https://auditorionacional.inaem.gob.es/es/programacion/orquesta-sinfonica-de-madrid-juanjo-mena-6"))
    b = ev(title="Excelentia. Gala de Navidad", artists=["Ruth Terán", "Miguel Borrallo"], venue="Auditorio Nacional",
           province="Madrid", time="19:30",
           sources=page("https://auditorionacional.inaem.gob.es/es/programacion/excelentia-gala-de-navidad-3"))
    assert not db.same_show(a, b)
    # one show given on two pages of a site names the same performers
    c = {**b, "title": "Ara Malikian: Intruso", "artists": json.dumps(["Ara Malikian"]),
         "sources": page("https://www.teatroreal.es/es/espectaculo/ara-malikian-intruso")}
    d = {**c, "sources": page("https://www.teatroreal.es/es/espectaculo/ara-malikian-intruso-0")}
    assert db.same_show(c, d)

def test_a_listing_read_from_its_data_file_is_credited_with_its_site():
    """owner, 2026-12-20: a show's sources linked zgzenvivo.es/data/datos.json"""
    from agenda import listings
    assert listings.shown_url("https://zgzenvivo.es/data/datos.json") == "https://zgzenvivo.es/"
    assert listings.shown_url("https://zgzenvivo.es/rss.xml") == "https://zgzenvivo.es/"
    assert listings.shown_url("https://www.cordobarock.es/agenda/") == "https://www.cordobarock.es/agenda/"


def test_a_jam_is_an_event_not_a_band():
    """owner, 2026-12-20: "Cremita Jam no es un grupo, es un evento recurrente en Granada" """
    from agenda import db
    assert db.event_name("Navijazz: Rubem Dantas + Cremita Jam", ["Rubem Dantas", "Cremita Jam"]) == (
        "Cremita Jam: Rubem Dantas", ["Rubem Dantas"])
    assert db.event_name("Mini Jam", ["Mini Jam"]) == ("Mini Jam", [])
    assert db.event_name("Pearl Jam", ["Pearl Jam"])[1] == ["Pearl Jam"]
    assert db.event_name("Gumbo Jam Trio", ["Gumbo Jam Trio"])[1] == ["Gumbo Jam Trio"]


def test_visits_are_counted_by_goatcounter_from_our_own_script(monkeypatch):
    """owner, 2026-12-20: "Metamos GoatCounter en la página"; nothing else loads from other domains"""
    from agenda import config
    assert config.count_tag() == "" or "goatcounter" in config.count_tag()
    monkeypatch.setattr(config, "GOATCOUNTER", "agendaunderground")
    tag = config.count_tag()
    assert 'src="/count.js"' in tag and "https://agendaunderground.goatcounter.com/count" in tag
    assert (config.ROOT / "site" / "count.js").read_text().count("document.cookie") == 0


def test_a_bands_full_name_replaces_its_short_form(con):
    # owner, 2026-12-21: "Has puesto concierto de Loncha en Almería pero es Loncha Velasco" (its tour post said "los Loncha")
    from agenda import db
    base = {"date": "2099-12-24", "time": "21:00", "venue": "The Time Club", "city": "El Ejido", "province": "Almería",
            "genres": ["punk"], "fit": 3}
    db.upsert_event(con, {**base, "key": "2099-12-24|time|loncha", "title": "Loncha", "artists": ["Loncha"]},
                    {"type": "ig", "url": "https://www.instagram.com/p/lv/", "account": "elpurgatorioproducciones"})
    db.upsert_event(con, {**base, "key": "2099-12-24|time|lonchavelasco", "title": "Loncha Velasco",
                          "artists": ["Loncha Velasco"]},
                    {"type": "web", "url": "https://metalfamily.es/eventos/", "account": "The Metal Family"})
    rows = [(r[0], json.loads(r[1])) for r in con.execute("SELECT title, artists FROM events WHERE date='2099-12-24'")]
    assert rows == [("Loncha Velasco", ["Loncha Velasco"])]


def test_a_past_show_a_listing_still_shows_isnt_moved_to_next_year():
    # 2026-12-21: MariskalRock's guide listed 091 at Tótem on 11 Dec without a year; it came as 2027
    from agenda.listings import gone_by
    assert gone_by("2027-12-11", "11 Diciembre - Villava - Tótem: 091", "2026-12-21")
    assert not gone_by("2027-12-11", "11/12/2027 - Villava - Tótem: 091", "2026-12-21")  # the year is written
    assert not gone_by("2027-03-11", "11 Marzo - Villava", "2026-12-21")  # an ordinary date ahead
    assert not gone_by("2027-06-19", "19 Junio", "2026-12-21")  # its day a year back is long gone
    # 2026-12-23: another show's 2027 in the same text isn't this one's; a heading's is
    guide = "TINDERSTICKS\n2 Diciembre 2027 - Madrid - But\nTOUNDRA\n12 Diciembre - Murcia - Garaje Beat"
    assert gone_by("2027-12-12", guide, "2026-12-14") and not gone_by("2027-12-02", guide, "2026-12-14")
    assert not gone_by("2027-12-12", "DICIEMBRE 2027\n12 Diciembre - Murcia - Garaje Beat", "2026-12-14")


def test_a_band_is_not_named_twice_in_one_bill(con):
    # owner, 2026-12-23: 'Los Loncha + Bihotza + Loncha Velasco'
    n = lambda *arts: db.named_twice(" + ".join(arts), list(arts))
    assert n("Los Loncha", "Bihotza", "Loncha Velasco") == ("Loncha Velasco + Bihotza", ["Loncha Velasco", "Bihotza"])
    assert n("Merino", "Sandra Merino")[1] == ["Sandra Merino"]
    assert n("Nat Su & Enrique Oliver 4tet", "Enrique Oliver", "Bori")[1] == ["Nat Su & Enrique Oliver 4tet", "Bori"]
    assert n("Ruido", "Concierto de Sr Ruido")[1] == ["Ruido"]
    for two in (("Ruido", "Ruido Blanco"), ("Los Narcos", "Narco"), ("Toundra", "Los Punsetes")):
        assert n(*two)[1] == list(two)
    # and joined sources don't make it: the short form gives way to the full name
    base = {"date": "2099-02-12", "time": None, "venue": "Azkena", "city": "Bilbao", "province": "Bizkaia", "genres": ["punk"], "fit": 3}
    db.upsert_event(con, {**base, "key": "2099-02-12|azkena|losloncha", "title": "Los Loncha + Bihotza", "artists": ["Los Loncha", "Bihotza"]},
                    {"type": "ig", "url": "https://www.instagram.com/p/L1/", "account": "x"})
    db.upsert_event(con, {**base, "key": "2099-02-12|azkena|lonchavelasco", "title": "Loncha Velasco", "artists": ["Loncha Velasco"]},
                    {"type": "web", "url": "https://metalfamily.es/eventos/", "account": "The Metal Family"})
    db.dedupe_events(con)
    rows = [json.loads(r[0]) for r in con.execute("SELECT artists FROM events WHERE date='2099-02-12'")]
    assert rows == [["Loncha Velasco", "Bihotza"]]


def test_an_organisers_post_without_a_caption_has_its_poster_read(monkeypatch):
    # 2026-12-24: The Hall (Málaga) posts only posters; 270 of 620 such posts were never looked at
    from agenda import events
    monkeypatch.setattr(events.llm, "ask", lambda *a, **k: {"events": [], "needs_poster": ["C"]})
    monkeypatch.setattr(events, "_ask_posters", lambda rows, today: {"asked": [r["shortcode"] for r in rows], "events": []})
    def post(code, kind, caption):
        return {"shortcode": code, "kind": kind, "caption": caption, "username": "u", "full_name": "", "city": "", "province": "",
                "taken_at": 1797896126, "alt": None}
    rows = [post("A", "venue", ""), post("B", "shop", ""), post("C", "venue", "Este sábado, concierto en la sala"), post("D", "promoter", None),
            post("E", "venue", "Gracias a todos por venir anoche")]
    assert events._ask_posts(rows, "2026-12-24")[1]["asked"] == ["C", "A", "D"]


def test_who_presents_a_night_is_not_its_band(con, monkeypatch):
    # owner, 2026-12-27: 'Martell Rovellat' at Factoria de So is the promoter; the four bands were only on the poster
    from agenda import events
    con.execute("INSERT INTO accounts (username, full_name, status, kind, fit) VALUES ('martell.rovellat', 'martell rovellat', 'ok', 'promoter', 3)")
    ev = lambda post, *artists: {"post": post, "date": "2027-01-05", "title": " + ".join(artists), "artists": list(artists)}
    monkeypatch.setattr(events.llm, "ask", lambda *a, **k: {"events": [ev("A", "Martell Rovellat"), ev("B", "Presión"), ev("C", "Martell Rovellat")],
                                                            "needs_poster": []})
    monkeypatch.setattr(events, "_ask_posters", lambda rows, today: {"events": [ev("A", "Mothgruth", "Presión")]})
    rows = [{"shortcode": c, "kind": "venue", "caption": "Dimarts 5 de gener, bon punk local", "username": "factdso", "full_name": "", "city": "",
             "province": "", "taken_at": 1797896126, "alt": None} for c in "ABC"]
    res, seen = events._ask_posts(rows, "2026-12-27", events.organiser_names(con))
    assert [e["post"] for e in res["events"]] == ["B", "C"]  # A's bill comes from the poster; C's poster said nothing: kept
    assert seen["events"][0]["artists"] == ["Mothgruth", "Presión"]


def _night(date, time, title="Nochevieja: DJ X", url="https://sala.es/x", **kw):
    return {"key": f"{date}|sala|x", "date": date, "time": time, "title": title, "artists": ["DJ X"], "venue": "Sala", "city": "Oviedo",
            "province": "Asturias", "genres": ["electronica"], "fit": 1, "sources": json.dumps([{"type": "web", "url": url}]), **kw}


def test_a_night_after_midnight_says_which_day_it_really_is():
    # PUBLÏC CLUB's corrections (owner, 2026-12-24): '31 December, 01:00' opens in the small hours of 1 January
    from agenda import db, pages
    r = _night("2026-12-31", "01:00", price="15 €", description=None, tags=None, image_url=None, updated_at=0)
    r = {**r, "artists": json.dumps(r["artists"]), "genres": "[]"}
    assert db.next_day(r) == "2027-01-01" and db.next_day({**r, "time": "23:59"}) is None and db.next_day({**r, "time": None}) is None
    assert db.next_day({**r, "sources": '[{"type": "web", "url": "https://union25.org/concierto/x/"}]'}) is None  # may mean either day
    assert pages.when(r) == "jueves 31 de diciembre de 2026, 01:00 (madrugada del viernes 1)"
    ld = pages.event_ld(r)
    assert ld["startDate"] == "2027-01-01T01:00+01:00" and ld["endDate"] == "2027-01-01T04:00+01:00"
    google, ics = pages.calendar(r, "X", "https://x")
    assert "20270101T000000Z" in google and "DTSTART:20270101T000000Z" in ics
    assert sorted([r, {**r, "time": "23:00"}, {**r, "time": None}], key=pages.night_order)[1]["time"] == "01:00"


def test_new_years_eve_is_the_31st(con):
    # 17 parties were given on 1 January at 01:00 and some showed twice; Marula's of the 1st at 00:00 is really that night's
    from agenda import db
    src = {"type": "web", "url": "https://sala.es/x"}
    key, _ = db.upsert_event(con, _night("2099-01-01", "01:00"), src)
    assert key.startswith("2098-12-31|")
    assert db.upsert_event(con, _night("2099-01-01", "00:00", "Miguelito Superstar + Rodríguez"), src)[0].startswith("2099-01-01|")
    assert db.upsert_event(con, _night("2098-01-01", "20:00", "Concierto de Año Nuevo"), src)[0].startswith("2098-01-01|")
    for t in ("Cap d’Any 2027", "Fin de Año", "Festa de fin de ano", "NYE w/ Túmbala", "New Year's Eve", "Revetlla", "Noche Vieja"):
        assert db.new_years_eve({"date": "2099-01-01", "time": "01:00", "title": t}) == "2098-12-31", t
    con.execute("UPDATE events SET key='2099-01-01|sala|x2', date='2099-01-01' WHERE date='2098-12-31'")  # stored before the rule
    assert db.new_years_nights(con) == 1 and con.execute("SELECT date FROM events WHERE key='2098-12-31|sala|x2'").fetchone()


def test_a_festivals_dated_post_that_gave_no_show_has_its_poster_read(monkeypatch):
    # owner, 2026-12-28: Trespa & Roll's line-up post was read, gave nothing, and its poster had the eight bands
    from agenda import events
    row = lambda c, kind, text: {"shortcode": c, "username": "x", "full_name": "", "kind": kind, "city": "", "province": "", "taken_at": 1797182959.0,
                                 "caption": text, "alt": "", "image_url": "u"}
    rows = [row("A", "festival", "Os presentamos el cartelón del Trespa&Roll 2027!!! 8 bandazas, el sábado 8 de mayo en Trespaderne"),
            row("B", "festival", "El Sabika ya tiene fecha: sábado 23 de octubre de 2027 en Padul"),
            row("C", "venue", "Las entradas salen el 6 de diciembre a las 12"),
            row("D", "venue", "Cartel completo del 12 de febrero"),
            row("E", "festival", "Gracias por venir a la edición de 2026")]
    monkeypatch.setattr(events.llm, "ask", lambda *a, **k: {"events": [{"post": "D", "artists": ["Uno"], "date": "2027-02-12"},
                                                                      {"post": "A", "artists": [], "date": "2027-05-08"}], "needs_poster": []})
    monkeypatch.setattr(events, "_ask_posters", lambda rows, today: {"events": [], "asked": [r["shortcode"] for r in rows]})
    assert events._ask_posts(rows, "2026-12-28")[1]["asked"] == ["A", "B"]


def test_a_date_misread_off_a_poster_goes_to_the_accounts_own(con):
    """owner, 2026-12-24: Akeron in Murcia twice, on the 8th and on the 5th (the poster's broken 8)"""
    import json
    ig = lambda c: {"type": "ig", "url": f"https://www.instagram.com/p/{c}/", "account": "highvoltagefest"}
    def show(key, title, arts, venue, src):
        con.execute("INSERT INTO events(key,date,fit,title,artists,venue,city,province,genres,sources) VALUES (?,?,3,?,?,?,'Murcia',"
                    "'Murcia','[\"metal\"]',?)", (key, key[:10], title, json.dumps(arts), venue, json.dumps(src)))
    for code, cap in (("A", "AKERON vuelve. Entradas en bio"), ("B", "8 DE ENERO EN @salaspectrum"), ("C", "Akeron, el 5 de enero")):
        con.execute("INSERT INTO posts(shortcode, username, caption) VALUES (?,'highvoltagefest',?)", (code, cap))
    show("2099-01-08|spectrum|akeron", "Hi Voltage II", ["Akeron", "Suburb Boyz"], "Sala Spectrum", [ig("B"), {"type": "web", "url": "u"}])
    show("2099-01-05|murcia|akeron", "High Voltage 2: Akeron", ["Akeron"], None, [ig("A")])
    show("2099-01-05|murcia|suburbboyz", "Suburb Boyz", ["Suburb Boyz"], None, [ig("C")])  # its caption says the 5th
    for d in ("04", "06"):  # one post, several days: a festival
        show(f"2099-01-{d}|murcia|crimson", "Crimson Fest", ["Crimson"], None, [ig("D")])
    con.execute("INSERT INTO posts(shortcode, username, caption) VALUES ('D','highvoltagefest','Crimson Fest')")
    show("2099-01-07|spectrum|crimson", "Crimson Fest", ["Crimson"], "Sala Spectrum", [ig("E"), {"type": "web", "url": "v"}])
    assert db.misread_dates(con) == 1
    db.dedupe_events(con)
    assert [r[0] for r in con.execute("SELECT date FROM events WHERE title LIKE '%Voltage%'")] == ["2099-01-08"]
    assert con.execute("SELECT 1 FROM events WHERE date='2099-01-05' AND title='Suburb Boyz'").fetchone()


def test_the_venues_own_hour_wins_over_a_guides_doors(con):
    """2026-12-25, the review's doubts: Sala Impala's 'Puertas 20:00 · 20:45h' was shown at conciertos.club's 20:00"""
    import json
    from agenda import review
    review.ensure_schema(con)
    cc = lambda t: {"type": "cc", "url": "c", "account": None, "says": {"time": t}}
    web = lambda t, who="Sala Impala": {"type": "web", "url": "w", "account": who, "says": {"time": t}}
    def show(name, time, *src):
        con.execute("INSERT INTO events(key,date,time,fit,title,artists,venue,sources) VALUES (?,'2099-01-23',?,1,?,'[]','Sala Impala',?)",
                    (name, time, name, json.dumps(src)))
    show("doors", "20:00", cc("20:00"), web("20:45"))
    show("union", "19:00", web("19:00", "Union 25"), web("21:30"))
    show("earlier", "21:00", cc("21:00"), web("20:30"))        # the venue's may be the doors
    show("passes", "17:00", cc("17:00"), web("22:00"))         # another pass
    show("elsewhere", "20:00", cc("20:00"), web("21:00", "Ticketera"))
    show("byhand", "20:00", cc("20:00"), web("21:00"))
    con.execute("INSERT INTO review_log(key, op, field, new, status) VALUES ('byhand','set','time','20:00','applied')")
    assert db.venue_hours(con) == 2
    assert dict(con.execute("SELECT key, time FROM events WHERE venue='Sala Impala' AND date='2099-01-23'").fetchall()) == {
        "doors": "20:45", "union": "21:30", "earlier": "21:00", "passes": "17:00", "elsewhere": "20:00", "byhand": "20:00"}


def test_a_festivals_confirmations_are_one_show(con):
    # Rock Am Sherry, Jerez (owner, 2026-12-27): "Killdozer en Jerez este 16 de enero", a post per band on the venue's grid,
    # all signed by the festival, were six shows
    import datetime as dt
    day = (dt.date.today() + dt.timedelta(days=20)).isoformat()
    fest = "Photo by ℝ𝕆ℂ𝕂 𝔸𝕄 𝕊ℍ𝔼ℝℝ𝕐 🅼🅴🆃🅰🅻 🅵🅴🆂🆃 on December 15, 2026. May be an image of poster and text."
    room = "Photo by Sala La Bodega Skate on December 15, 2026. May be an image of poster and text."
    acts = [("AAA1", "Killdozer", fest), ("AAA2", "Codetalker", fest), ("AAA3", "Hellmeth", fest),
            ("AAA4", "Otra Banda", room), ("AAA5", "Una Más", room)]
    for code, act, alt in acts:
        con.execute("INSERT INTO posts(shortcode, username, caption, alt) VALUES (?, 'salalabodegaskate', ?, ?)",
                    (code, f"{act} en Jerez", alt))
        db.upsert_event(con, dict(ev(date=day, title=act, artists=[act], venue="Sala La Bodega Skate",
                                     city="Jerez de la Frontera", province="Cádiz"), fit=2),
                        {"type": "ig", "url": f"https://www.instagram.com/p/{code}/", "account": "salalabodegaskate"})
    db.dedupe_events(con)
    bills = sorted(sorted(json.loads(r["artists"])) for r in con.execute("SELECT artists FROM events WHERE date=?", (day,)))
    assert bills == [["Codetalker", "Hellmeth", "Killdozer"], ["Otra Banda"], ["Una Más"]]  # a room signs different shows


def test_decorated_letters_are_read_as_letters():
    assert db.plain_letters("ℝ𝕆ℂ𝕂 𝔸𝕄 𝕊ℍ𝔼ℝℝ𝕐 🅼🅴🆃🅰🅻 🅵🅴🆂🆃") == "ROCK AM SHERRY METAL FEST"
    assert db.plain_letters("Garaje Beat Club 🔥 niño") == "Garaje Beat Club 🔥 niño"


def test_a_concert_at_committee_is_at_sala_moon(con):
    # Salamandra's website names the nightclub of the building (owner, 2026-12-27: Muchachito in Valencia)
    import datetime as dt
    day = (dt.date.today() + dt.timedelta(days=20)).isoformat()
    show = lambda venue, prov: dict(ev(date=day, title="DIIV", artists=["DIIV"], venue=venue, city=prov, province=prov), fit=2)
    db.upsert_event(con, show("Committee", "Valencia"), {"type": "web", "url": "https://a.es/1", "account": "x"})
    db.upsert_event(con, show("Sala Moon", "Valencia"), {"type": "web", "url": "https://b.es/1", "account": "y"})
    assert [r["venue"] for r in con.execute("SELECT venue FROM events WHERE date=?", (day,))] == ["Sala Moon"]
    con.execute("UPDATE events SET venue='Committee' WHERE date=?", (day,))  # one stored before the rule
    db.dedupe_events(con)
    assert con.execute("SELECT venue FROM events WHERE date=?", (day,)).fetchone()["venue"] == "Sala Moon"
    assert db.venue_name("Committee", "Madrid") == "Committee"
    assert db.venue_name("Sala Revi Vizzio", "Madrid") == "Sala Vizzio"  # a slip of who posted it (owner, 2027-01-01)
    assert db.venue_name("Rocknrollagranada", "Granada") == db.venue_name("RocknRolla Underground Club", "Granada") == "RocknRolla"


def test_two_prices_of_two_sources_say_from_the_lower(con):
    from agenda import db
    says = lambda *ps: json.dumps([{"type": "web", "url": f"https://x{i}.example/", "says": {"price": p}} for i, p in enumerate(ps)])
    vo = json.dumps([{"type": "web", "url": "https://ventaoficial.es/c/x/", "says": {"price": "20 €"}}])
    for k, price, src in (("two", "20 €", says("18 €", "20 €")), ("one", "20 €", says("20 €", "20.00 €")), ("fee", "20 €", says("5 €")),
                          ("both", "10 € / 12 €", says("10 €", "12 €")), ("vo", "20 €", vo)):
        con.execute("INSERT INTO events(key, date, title, artists, genres, price, sources) VALUES (?,'2099-01-01',?,'[]','[]',?,?)", (k, k, price, src))
    db.from_prices(con)
    got = dict(con.execute("SELECT key, price FROM events WHERE key IN ('two','one','fee','both','vo')"))
    assert got == {"two": "Desde 18 €", "one": "20 €", "fee": "20 €", "both": "10 € / 12 €", "vo": "Desde 20 €"}


def test_a_name_like_a_sentence_and_a_date_without_a_place():
    """Owner, 2026-12-29: Construimos Escaleras was shown as 'Escaleras', and Pablo García Valles in Motril on the 28th too,
    a row the website leaves without a place."""
    from agenda import events, venues
    for prompt in (events.IG_PROMPT, venues.PAGES_PROMPT):
        assert 'never "Escaleras"' in prompt
        assert "Leave out the date that has no place" in prompt


def test_a_festival_whatever_its_name_is_made_of():
    # Valparock was four shows, Festivalino and Viña Rock two a day (owner, 2027-01-02)
    at = lambda t, arts=(), **k: ev(date="2027-08-21", title=t, artists=list(arts), **{"city": "Valparaíso", "province": "Zamora", **k})
    assert db.same_show(at("Valparock: Preso", ["Preso"], venue="Valparock"), at("Valparock 2027: Porretas", ["Porretas"]))
    assert db.same_show(at("Valparock: Preso", ["Preso"], venue="Valparock"), at("Valparock: Sota", ["Sota"], venue="Valparock"))
    assert db.same_show(at("Festivalino 2027"), at("El Festivalino"))
    vina = at("Viña Rock 2027: Sôber + Porretas + Poncho K", ["Sôber", "Porretas", "Poncho K"], venue="Recinto Ferial")
    assert db.same_show(vina, at("Trastienda RC", ["Trastienda RC"], venue="Viña Rock"))
    assert db.same_show(vina, at("Viña Rock"))
    assert not db.same_show(vina, at("Viña Rock", city="Zamora"))
    # a cycle around town isn't one show, nor two nights under a common name, nor a hidden tribute of the festival
    assert not db.same_show(at("Festival Santas Pascuas: Rodrigo Cuevas", ["Rodrigo Cuevas"], venue="Baluarte"),
                            at("Hoss Swet", ["Hoss Swet"], venue="Festival Santas Pascuas"))
    assert not db.same_show(at("Inverfest: Bulo", ["Bulo"], venue="El Sol"), at("Inverfest: Cariño", ["Cariño"], venue="La Riviera"))
    assert not db.same_show(at("Concierto: Uno", ["Uno"], venue="Bar Pepe"), at("Concierto: Dos", ["Dos"]))
    assert not db.same_named_festival(at("Valparock: Preso", ["Preso"], fit=3), at("Valparock: Barrigada", ["Barrigada"], fit=0))


def _store(con, *rows):
    for key, title, arts, venue in rows:
        con.execute("INSERT INTO events(key, date, title, artists, venue, city, province, genres, fit, sources)"
                    " VALUES (?,?,?,?,?,'Villamalea','Albacete','[]',3,?)",
                    (key, key[:10], title, json.dumps(arts), venue, json.dumps([{"type": "web", "url": "u" + key}])))


def test_a_name_with_dots_is_kept_when_a_festivals_posts_join(con):
    import datetime as dt
    d = (dt.date.today() + dt.timedelta(days=60)).isoformat()
    _store(con, (f"{d}|x|asm", "V Sagato Rock: A.S.M.", ["A.S.M."], None),
           (f"{d}|x|otro", "V Sagato Rock: Otro Grupo", ["Otro Grupo"], "Sagato Rock"))
    assert db.dedupe_events(con) == 1
    left = con.execute("SELECT * FROM events").fetchone()
    assert sorted(json.loads(left["artists"])) == ["A.S.M.", "Otro Grupo"] and left["title"].startswith("V Sagato Rock: ")


def test_a_joined_shows_page_leads_to_the_one_left(con, tmp_path):
    # Bing: a 404 at O Pepotazo's page, joined into another (owner, 2027-01-02)
    import datetime as dt
    from agenda import pages
    d = (dt.date.today() + dt.timedelta(days=60)).isoformat()
    _store(con, (f"{d}|a|uno", "Valparock 2027", [], None), (f"{d}|b|dos", "Valparock", [], None))
    db.dedupe_events(con)
    left = con.execute("SELECT key FROM events").fetchone()[0]
    gone = next(k for k in (f"{d}|a|uno", f"{d}|b|dos") if k != left)
    (tmp_path / f"{pages.page_id(left)}.html").write_text("x")
    assert pages.moved(con, tmp_path) == [f"e/{pages.page_id(gone)}"]
    html = (tmp_path / f"{pages.page_id(gone)}.html").read_text()
    assert f'content="0; url={pages.SITE_URL}e/{pages.page_id(left)}"' in html and 'rel="canonical"' in html
    # joined again later: both lead to the last one; and one that is a show again leads nowhere
    db.note_move(con, left, "final")
    assert {r[0] for r in con.execute("SELECT to_key FROM moved")} == {"final"}
    db.note_move(con, "final", left)
    assert con.execute("SELECT 1 FROM moved WHERE key=?", (left,)).fetchone() is None
