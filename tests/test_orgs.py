"""The network of organisations: matching names, other names, merging, linking shows to them."""
import json
import time

from agenda import db, orgs


def add_org(con, name, province, kind="venue", channels=()):
    return orgs.upsert(con, name, province, kind, list(channels), "test")


def test_by_name_matches_prefixes_and_suffixes_in_one_province(con):
    nazca = add_org(con, "Sala Nazca", "Madrid")
    wagon = add_org(con, "Sala Lab Wagon", "Madrid")
    assert orgs.by_name(con, orgs.norm("Nazca Music Live"), "Madrid") == nazca
    assert orgs.by_name(con, orgs.norm("Wagon Madrid"), "Madrid") == wagon
    assert orgs.by_name(con, orgs.norm("Nazca Music Live"), "Granada") is None


def test_institutions_never_match_fuzzily(con):
    adra = add_org(con, "Auditorio de Adra", "Almería")
    assert orgs.by_name(con, orgs.norm("Auditorio de Vera"), "Almería") != adra


def test_handle_that_is_the_name(con):
    oid = add_org(con, "Slowly We Promote", "Granada", "promoter", [("instagram", "slowlywepromote")])
    assert orgs.by_name(con, orgs.norm("slowlywepromote"), "Granada") == oid


def test_other_name_matches(con):
    oid = add_org(con, "Sopa Jervía", "Málaga", "collective", [("instagram", "sopajervia")])
    con.execute("INSERT INTO channels VALUES ('name', 'csalasvegas', ?)", (oid,))
    assert orgs.by_name(con, orgs.norm("CSA Las Vegas"), "Málaga") == oid


def _event(con, key, venue, province, fit=3, sources=None):
    con.execute("INSERT INTO events(key, date, title, artists, venue, city, province, genres, fit, sources)"
                " VALUES (?,?,?,?,?,?,?,?,?,?)",
                (key, key[:10], "Show", '["Banda"]', venue, province, province, '["punk"]', fit,
                 json.dumps(sources or [{"type": "web", "url": "https://x/" + key}])))


def test_other_name_is_a_venue_name_whatever_the_kind(con):
    # CSA Las Vegas twice in the directory (owner, 2026-12-06): its shows must link to Sopa Jervía as venue
    oid = add_org(con, "Sopa Jervía", "Málaga", "collective", [("instagram", "sopajervia")])
    con.execute("INSERT INTO channels VALUES ('name', 'csalasvegas', ?)", (oid,))
    _event(con, "2030-01-01|csalasvegas|a", "CSA Las Vegas", "Málaga")
    orgs.link_events(con)
    assert [tuple(r) for r in con.execute("SELECT org_id, role FROM org_events")] == [(oid, "venue")]


def test_sync_makes_no_second_org_for_another_name(con):
    con.execute("INSERT INTO accounts(username, full_name, status, kind, country, province, city, fit, genres,"
                " classified_at) VALUES ('sopajervia', 'Sopa Jervía', 'ok', 'collective', 'ES', 'Málaga', 'Málaga',"
                " 3, '[\"punk\"]', ?)", (time.time(),))
    orgs.sync(con, log=lambda *a: None)
    oid = con.execute("SELECT org_id FROM accounts").fetchone()[0]
    con.execute("INSERT INTO channels VALUES ('name', 'csalasvegas', ?)", (oid,))
    _event(con, "2030-01-01|csalasvegas|a", "CSA Las Vegas", "Málaga")
    _event(con, "2030-01-02|csalasvegas|b", "CSA Las Vegas", "Málaga")
    orgs.sync(con, log=lambda *a: None)
    assert con.execute("SELECT COUNT(*) FROM orgs").fetchone()[0] == 1


def test_merge_joins_duplicates_but_never_two_instagram_accounts(con):
    a = add_org(con, "Groove", "Bizkaia", "venue", [("instagram", "estudiosgroove")])
    con.execute("UPDATE orgs SET class_src='ig' WHERE id=?", (a,))
    con.execute("INSERT INTO orgs(name, key, kind, province, created) VALUES ('Groove Estudios y Ensayos',"
                " 'grooveestudiosyensayos', 'venue', 'Bizkaia', ?)", (time.time(),))
    s1 = add_org(con, "Salamandra", "Barcelona", "venue", [("instagram", "salamandra")])
    con.execute("INSERT INTO orgs(name, key, kind, province, created) VALUES ('Salamandra Club', 'salamandraclub',"
                " 'venue', 'Barcelona', ?)", (time.time(),))
    s2 = con.execute("SELECT id FROM orgs WHERE name='Salamandra Club'").fetchone()[0]
    con.execute("INSERT INTO channels VALUES ('instagram', 'zococlub', ?)", (s2,))
    assert orgs.merge(con, apply=True, log=lambda *a: None) == 1
    names = {r[0] for r in con.execute("SELECT name FROM orgs")}
    assert names == {"Groove", "Salamandra", "Salamandra Club"}
    assert s1 in {r[0] for r in con.execute("SELECT id FROM orgs")}


def test_promoter_named_on_a_venue_site_takes_the_site_province(con):
    # Holländer (Sevilla) was entered as Madrid; its organisers inherited it. The province comes from
    # the venue's site, so fixing the site fixes them (owner, 2026-12-06).
    con.execute("INSERT INTO promoters(key, name, province, venues, n) VALUES ('dubstoned', 'Dubstoned', 'Sevilla',"
                " '[\"Sala Holländer\"]', 1)")
    orgs.sync(con, log=lambda *a: None)
    assert con.execute("SELECT province FROM orgs WHERE name='Dubstoned'").fetchone()[0] == "Sevilla"


def test_junk_places_are_not_venues():
    for name in ("Varias ubicaciones", "Online", "Granada"):
        assert not orgs.usable_venue(name, "Granada")
    assert orgs.usable_venue("Sala El Tren", "Granada")


def test_add_account_once(con):
    assert db.add_account(con, "nuevacuenta", "mention", "salatren")
    assert not db.add_account(con, "nuevacuenta", "mention", "otra")


def test_owner_seed_is_in_the_directory_and_tributes_are_not_evidence(con):
    # La Casa del Loco (owner, 2026-12-08): fit 1 from its tribute nights, "hace también conciertos normales"
    con.execute("INSERT INTO accounts(username, full_name, status, source, kind, country, province, city, fit,"
                " genres, classified_at) VALUES ('lacasadelloco', 'La Casa del Loco', 'ok', 'seed', 'venue', 'ES',"
                " 'Zaragoza', 'Zaragoza', 1, '[\"rock\"]', ?)", (time.time(),))
    orgs.sync(con, log=lambda *a: None)
    oid = con.execute("SELECT org_id FROM accounts").fetchone()[0]
    assert con.execute("SELECT fit FROM orgs WHERE id=?", (oid,)).fetchone()[0] == 2
    for key, title in (("2030-01-01|loco|a", "Pedrá! Tributo a Extremoduro"), ("2030-01-02|loco|b", "Bloodorn")):
        con.execute("INSERT INTO events(key, date, title, artists, venue, province, fit, sources) VALUES"
                    " (?,?,?,?,?,?,?,?)", (key, key[:10], title, json.dumps([title]), "La Casa del Loco",
                                           "Zaragoza", 1, "[]"))
        con.execute("INSERT INTO org_events VALUES (?,?,'venue')", (oid, key))
    assert [e["title"] for e in orgs._evidence(con, oid)] == ["Bloodorn"]


def test_bio_link_to_a_show_elsewhere_is_not_the_accounts_website():
    """Owner, 2026-12-13: Al-Andalus Dub Culture's bio linked its date at El Tren and became El Tren's org."""
    assert orgs.bio_site("https://salaeltren.com/events/al-andulus-dub-agobun/") is None
    assert orgs.bio_site("https://salavol.com/agenda/catarro-fest-roko-banana/") is None
    assert orgs.bio_site("https://es.ra.co/events/2589842") is None
    assert orgs.bio_site("https://salaeltren.com/") == "https://salaeltren.com"
    assert orgs.bio_site("https://lacapsa.cat/agenda") == "https://lacapsa.cat"


def test_organisations_without_new_shows_go_in_a_monthly_report(con, monkeypatch):
    """Owner, 2026-12-14: remember each org's last new show; once a month, the quiet ones to Telegram."""
    import time
    from agenda import orgs, telegram
    orgs.ensure_schema(con)
    old = time.time() - 40 * 86400
    for i, name in ((1, "Sala Dormida"), (2, "Sala Viva")):
        con.execute("INSERT INTO orgs(id, name, key, kind, province, fit, created, found_at)"
                    " VALUES (?,?,?,'venue','Granada',2,?,?)", (i, name, name.lower(), old, old))
    con.execute("INSERT INTO org_events VALUES (1, '2026-10-01|dormida|x', 'venue')")
    orgs._seen(con)  # first time: dates estimated from the sources (none here: now)
    con.execute("UPDATE org_seen SET first_seen=?", (old,))
    con.execute("INSERT INTO org_events VALUES (2, '2027-01-10|viva|y', 'venue')")
    orgs._seen(con)
    text = orgs.stale_report(con)
    assert "Sala Dormida" in text and "Sala Viva" not in text and text.startswith("🍂 1 de 2")
    sent = []
    monkeypatch.setattr(telegram, "notify", lambda t: sent.append(t) or True)
    assert orgs.monthly_stale(con, log=lambda *a: None) and len(sent) == 1
    assert not orgs.monthly_stale(con, log=lambda *a: None) and len(sent) == 1  # not again within the month


def test_a_venues_labelled_town_wins_over_the_guess_from_its_bio(con):
    # 2026-12-16: Fun House (Madrid) classified in Zaragoza
    from agenda import union25
    con.executescript(union25.VENUES_SQL)
    con.execute("INSERT INTO u25_venues(url, name, city, province, instagram) VALUES ('u', 'Fun House', 'Madrid', 'Madrid', 'funhousemusicbar')")
    con.execute("INSERT INTO accounts(username, full_name, status, source, kind, fit, country, province, city)"
                " VALUES ('funhousemusicbar', 'FUN HOUSE', 'ok', 'mention', 'venue', 2, 'ES', 'Zaragoza', 'Zaragoza')")
    for k, venue in (("a", "FUN HOUSE"), ("b", "Sala Otra")):  # the second: announced by it, elsewhere
        con.execute("INSERT INTO events(key, date, title, artists, venue, city, province, fit, sources) VALUES"
                    " (?, date('now', '+3 day'), 'Doom', '[]', ?, 'Zaragoza', 'Zaragoza', 1, ?)",
                    (k, venue, '[{"type": "ig", "url": "x", "account": "funhousemusicbar"}]'))
    orgs.sync(con, log=lambda *a: None)
    assert dict(con.execute("SELECT key, province FROM events").fetchall()) == {"a": "Madrid", "b": "Zaragoza"}
    assert con.execute("SELECT province FROM orgs WHERE name LIKE 'fun%'").fetchone()[0] == "Madrid"


def test_a_festival_is_where_its_shows_are_not_where_its_promoter_is(con):
    # owner, 2026-12-17: Okkult Session (Barcelona) in Madrid, because Madness Live!, whose site names it, is
    import json
    from agenda import orgs, venues
    venues.ensure_schema(con); orgs.ensure_schema(con)
    con.execute("INSERT INTO venue_sites(name, province, site, kind) VALUES ('Madness Live!','Madrid','https://m.example/','promoter')")
    con.execute("INSERT INTO venue_pages VALUES ('https://m.example/okkult','Madness Live!',1,1,'[\"Okkult Session\"]')")
    con.execute("INSERT INTO promoters(key, name, province, venues, urls, n) VALUES ('okkultsession','Okkult Session','Madrid','[]','[]',1)")
    con.execute("INSERT INTO events(key, date, title, artists, venue, city, province, genres, fit, sources) VALUES ('k','2099-09-17',"
                "'Okkult Session: Katatonia','[\"Katatonia\"]','La Carpa','Barcelona','Barcelona','[\"metal\"]',3,?)",
                (json.dumps([{"type": "web", "url": "https://m.example/okkult", "account": "Madness Live!"}]),))
    orgs.sync(con, log=lambda *a: None)
    con.execute("UPDATE orgs SET kind='festival', class_src='events' WHERE name='Okkult Session'")
    for _ in range(2):  # again: it isn't made anew in Madrid, nor loses its shows
        orgs.sync(con, log=lambda *a: None)
        (o,) = con.execute("SELECT * FROM orgs WHERE name='Okkult Session'").fetchall()
        assert (o["province"], o["city"]) == ("Barcelona", "Barcelona")
        assert con.execute("SELECT COUNT(*) FROM org_events WHERE org_id=?", (o["id"],)).fetchone()[0] == 1


def test_directory_notes_without_our_doubts():
    from agenda.db import reader_text
    assert reader_text("Festival de metal; sede en Poble Espanyol, verificar provincia.") == "Festival de metal; sede en Poble Espanyol."
    assert reader_text("Pub de metal desde 1996; ubicación no indicada en el perfil.") == "Pub de metal desde 1996."
    assert reader_text("Bar de rock en Granada; programación en directo poco clara.") == "Bar de rock en Granada."
    assert reader_text("Sala con sede en la ciudad vieja.") == "Sala con sede en la ciudad vieja."


def test_a_venue_with_de_or_del_is_one_but_another_room_is_not():
    from agenda.db import same_venue
    v = lambda n: {"venue": n, "city": "Barcelona", "province": "Barcelona"}
    assert same_venue(v("La Carpa de Poble Espanyol"), v("La Carpa del Poble Espanyol"))
    assert not same_venue(v("Movistar Arena"), v("La del Movistar Arena"))


def test_a_doubt_about_an_organisation_is_listed_once_and_its_correction_stays(con):
    # owner, 2026-12-17: "verificar provincia" was written in a public note and nobody read it
    from agenda import review
    con.execute("INSERT INTO accounts(username, full_name, status, kind, country, province, fit, genres, note, doubt, source)"
                " VALUES ('salax', 'Sala Equis', 'ok', 'venue', 'ES', 'Madrid', 2, '[]', 'Sala.', 'La bio no dice la ciudad.', 'mention'),"
                " ('fest', 'Fest Perdido', 'ok', 'festival', 'ES', NULL, 2, '[]', 'Festival.', NULL, 'mention'),"
                " ('booker', 'Booker', 'ok', 'promoter', 'ES', NULL, 2, '[]', 'Agencia.', NULL, 'mention')")
    quiet = lambda *a: None
    orgs.sync(con, quiet)
    orgs.sync(con, quiet)
    flags = {f["name"]: f for f in review.open_flags(con)}
    assert {n: f["doubt"] for n, f in flags.items()} == {"Sala Equis": "La bio no dice la ciudad.", "Fest Perdido": review.NO_PLACE}
    sala = flags["Sala Equis"]
    review.settle(con, [sala["id"]], asked=True)
    assert {f["name"]: f["asked"] for f in review.open_flags(con)}["Sala Equis"]
    review.fix(con, sala["key"], "province", "Murcia", "lo dice el dueño")
    review.settle(con, [sala["id"]])
    con.execute("UPDATE accounts SET province='Madrid' WHERE username='salax'")  # classified again
    orgs.sync(con, quiet)
    assert con.execute("SELECT province FROM orgs WHERE name='Sala Equis'").fetchone()[0] == "Murcia"
    assert con.execute("SELECT COUNT(*) FROM orgs WHERE name='Sala Equis'").fetchone()[0] == 1
    review.fix(con, flags["Fest Perdido"]["key"], "province", "Lugo", "su web")
    assert review.open_flags(con) == []


def test_a_venue_is_placed_only_by_its_own_shows_and_doubted_when_they_are_elsewhere(con):
    # 2026-12-17: Rainbow (Granada) went to Armilla for announcing a show at Sala Riff; La Bohemia (Castellón) was in Valencia
    from agenda import review
    con.execute("INSERT INTO accounts(username, full_name, status, kind, country, province, fit, genres, note, source) VALUES"
                " ('rainbowpub', 'Rainbow', 'ok', 'venue', 'ES', NULL, 3, '[]', 'Pub.', 'mention'),"
                " ('tronko', 'Tronkobar', 'ok', 'venue', 'ES', NULL, 3, '[]', 'Bar.', 'mention'),"
                " ('bohemia', 'La Bohemia', 'ok', 'venue', 'ES', 'Valencia', 2, '[]', 'Sala.', 'mention')")
    src = lambda who: [{"type": "ig", "url": "https://www.instagram.com/p/x/", "account": who}]
    _event(con, "r1", "Sala Riff", "Granada", sources=src("rainbowpub"))
    _event(con, "t1", "Tronkobar", "Pontevedra", sources=src("tronko"))
    for i in range(3):
        _event(con, f"b{i}", "La Bohemia", "Castellón", sources=src("bohemia"))
    orgs.sync(con, lambda *a: None)
    at = dict(con.execute("SELECT name, province FROM orgs WHERE name IN ('Rainbow', 'Tronkobar')").fetchall())
    assert at == {"Rainbow": None, "Tronkobar": "Pontevedra"}
    doubts = {f["name"]: f["doubt"] for f in review.open_flags(con) if f["key"].startswith("org:")}
    assert doubts["Rainbow"] == review.NO_PLACE and "Tronkobar" not in doubts
    assert doubts["La Bohemia"] == "Está en Valencia, pero todos sus conciertos son en Castellón."


def test_a_corrected_province_joins_the_entry_already_there(con):
    # La Bohemia, moved from Valencia to Castellón on 2026-12-17, was there twice
    add_org(con, "La Bohemia", "Castellón")
    con.execute("INSERT INTO accounts(username, full_name, status, kind, country, province, fit, genres, note, source) VALUES"
                " ('bohemia', 'La Bohemia', 'ok', 'venue', 'ES', 'Valencia', 2, '[]', 'Sala.', 'mention')")
    from agenda import review
    orgs.sync(con, lambda *a: None)
    i = con.execute("SELECT org_id FROM accounts WHERE username='bohemia'").fetchone()[0]
    review.fix(con, f"org:{i}", "province", "Castellón", "su dirección")
    orgs.sync(con, lambda *a: None)
    orgs.sync(con, lambda *a: None)
    assert [tuple(r) for r in con.execute("SELECT id, province FROM orgs WHERE name='La Bohemia'")] == [(i, "Castellón")]


def test_directory_notes_are_translated_once(con, monkeypatch):
    # owner, 2026-12-19: the page in English showed the directory's notes in Spanish
    from agenda import llm, orgs
    orgs.ensure_schema(con)
    for i, note in enumerate(["Espacio autónomo de Monte Alto.", "Sala de rock.", "Sala de rock.", ""]):
        con.execute("INSERT INTO orgs(name, key, kind, fit, note) VALUES (?, ?, 'venue', 2, ?)", (f"o{i}", f"o{i}", note))
    calls = []
    monkeypatch.setattr(llm, "ask", lambda prompt, schema, **k: calls.append(prompt) or
                        {"notes": [{"id": 0, "en": "EN 0"}, {"id": 1, "en": "EN 1"}]})
    assert orgs.translate_notes(con, log=lambda *a: None) == 2 and len(calls) == 1
    assert orgs.translate_notes(con, log=lambda *a: None) == 0 and len(calls) == 1  # once
    assert {d["no"]: d["ne"] for d in orgs.directory(con, "2000-01-01")}["Sala de rock."].startswith("EN")


def test_a_venue_without_a_town_takes_the_one_its_shows_name(con):
    # 2026-12-22, review's doubts: La Perrera and nine more "sin ciudad", though their shows said it; 'Dalías', a town, was a venue
    from agenda import review
    _event(con, "l1", "La Perrera", "Gipuzkoa")
    _event(con, "d1", "Dalías", "Almería")
    con.execute("UPDATE events SET city='Lezo' WHERE key='l1'")
    con.execute("UPDATE events SET city='Dalías' WHERE key='d1'")
    con.execute("INSERT INTO accounts(username, full_name, status, kind, country, province, fit, genres, note, doubt, source)"
                " VALUES ('zine', 'Un Zine', 'ok', 'media', 'ES', NULL, 2, '[]', 'Fanzine.', 'No consta la sede.', 'mention')")
    orgs.sync(con, lambda *a: None)
    (o,) = con.execute("SELECT * FROM orgs WHERE name='La Perrera'").fetchall()
    assert o["city"] == "Lezo" and orgs._evidence(con, o["id"])[0]["city"] == "Lezo"
    assert not con.execute("SELECT 1 FROM orgs WHERE name='Dalías'").fetchone()
    assert "Un Zine" not in {f["name"] for f in review.open_flags(con)}


def test_a_name_ending_inside_a_word_of_another_is_not_it(con):
    # 2026-12-22, review's doubts: AliveAsturias, a fan's account, was joined to Tribeca Live, a venue in Oviedo
    tribeca = add_org(con, "Tribeca Live", "Asturias")
    assert orgs.by_name(con, orgs.norm("AliveAsturias"), "Asturias", name="AliveAsturias") is None
    wagon = add_org(con, "Sala Lab Wagon", "Madrid")
    assert orgs.by_name(con, orgs.norm("Wagon"), "Madrid", name="Wagon") == wagon != tribeca


def test_another_account_of_a_seeds_place_doesnt_hide_it(con):
    # 2026-12-23: 'Órbita // Püblic Club', a club night at fit 0, joined PUBLÏC CLUB's organisation and overwrote it
    for u, name, source, kind, fit in (("public_oviedo", "PUBLÏC CLUB", "seed", "venue", 0),
                                       ("orbita_indie", "Órbita // Püblic Club", "mention", "promoter", 0)):
        con.execute("INSERT INTO accounts(username, full_name, status, source, kind, country, province, city, fit, note,"
                    " genres, classified_at) VALUES (?,?,'ok',?,?,'ES','Asturias','Oviedo',?,'','[]',1)",
                    (u, name, source, kind, fit))
    orgs.sync(con, log=lambda *_: None)
    o = con.execute("SELECT o.* FROM orgs o JOIN accounts a ON a.org_id=o.id WHERE a.username='public_oviedo'").fetchone()
    both = con.execute("SELECT COUNT(DISTINCT org_id) FROM accounts WHERE username IN ('public_oviedo', 'orbita_indie')").fetchone()[0]
    assert both == 1 and (o["kind"], o["fit"]) == ("venue", 2)


def test_a_collab_post_is_also_its_author_s_announcement(con):
    # owner, 2026-12-23: Colilla Records signed the post read on @doctrinapunk's page, and its entry had no shows
    con.execute("INSERT INTO orgs (id, key, name, kind, province, fit) VALUES (91, 'colilla', 'Colilla Records', 'promoter', 'Sevilla', 3)")
    con.execute("INSERT INTO channels (org_id, type, value) VALUES (91, 'instagram', 'colilla_records')")
    con.execute("INSERT INTO accounts (username, full_name, status) VALUES ('colilla_records', 'Colilla Records', 'ok')")
    con.execute("INSERT INTO posts (shortcode, username, caption, alt, mentions) VALUES ('DhC', 'doctrinapunk', '',"
                " 'Photo by Colilla Records on December 17, 2026.', '[\"colilla_records\", \"mutante_sevilla\"]')")
    con.execute("INSERT INTO events (key, date, title, artists, venue, province, fit, sources) VALUES ('k91', '2099-01-02', 'x', '[]',"
                " 'Mutante', 'Sevilla', 3, '[{\"type\": \"ig\", \"url\": \"https://www.instagram.com/p/DhC/\", \"account\": \"doctrinapunk\"}]')")
    orgs.link_events(con)
    assert [tuple(r) for r in con.execute("SELECT org_id, role FROM org_events WHERE event_key='k91'")] == [(91, "announcer")]


def test_two_accounts_with_the_same_link_are_not_one_organisation(con):
    # 2026-12-23: Relapso Records was inside SQUALO CLUB (both link share.google), Stone Garden inside Sala Copérnico
    assert orgs.site_of("https://share.google/6cldF") is None and orgs.site_of("https://mtr.bio/x") is None
    ig = lambda u, site: [("instagram", u), ("web", site)]
    a = orgs.upsert(con, "Sala Copérnico Madrid", "Madrid", "venue", ig("sala_copernico_conciertos", "https://conciertoscopernico.com"))
    assert orgs.upsert(con, "Copérnico The Club", "Madrid", "venue", ig("copernicotheclub", "https://conciertoscopernico.com")) == a
    b = orgs.upsert(con, orgs.account_name("Conciertos Madrid.", "stonegardencompany"), "Madrid", "promoter", ig("stonegardencompany", "https://conciertoscopernico.com"))
    assert b != a
    assert orgs.upsert(con, orgs.account_name("Conciertos Madrid.", "stonegardencompany"), "Madrid", "promoter", ig("stonegardencompany", "https://conciertoscopernico.com")) == b


def test_a_venue_no_show_names_any_more_goes_and_a_collective_hosts_its_shows(con):
    # owner, 2026-12-23: the festival +Espárrago was a venue in the directory, from a venue name corrected long ago
    for i, name, kind in ((81, "+Espárrago", "venue"), (82, "La Casa Invisible", "collective"), (83, "Sala Viva", "venue")):
        con.execute("INSERT INTO orgs (id, key, name, kind, province, fit, origin) VALUES (?,?,?,?,'Málaga',3,'event')",
                    (i, orgs.norm(name), name, kind))
    for k, v in (("k1", "La Casa Invisible"), ("k2", "Sala Viva")):
        con.execute("INSERT INTO events (key, date, title, artists, venue, province, fit, sources) VALUES (?, '2020-01-02', 'x', '[]', ?,"
                    " 'Málaga', 3, '[]')", (k, v))
    orgs.link_events(con)
    assert orgs._drop_ghosts(con, log=lambda *a: None) == 1
    assert {r[0] for r in con.execute("SELECT id FROM orgs WHERE id IN (81, 82, 83)")} == {82, 83}
    assert con.execute("SELECT org_id FROM org_events WHERE event_key='k1' AND role='venue'").fetchone()[0] == 82


def test_a_common_word_or_a_guides_wrong_account_joins_nothing(con):
    # owner, 2026-12-25: JazzMadrid was inside Jazzville, the magazine El Cultural inside an "asociación cultural", and
    # union25 gave a dance school's Instagram as Sala Backstage's
    a = orgs.upsert(con, "Jazzville", "Madrid", "venue", [("instagram", "jazzville_live_music")])
    assert orgs.upsert(con, "JAZZMADRID", "Madrid", "festival", [("instagram", "festjazzmadrid")]) != a
    b = orgs.upsert(con, "ReviRadio", "Madrid", "collective", [("instagram", "reviradioasociacioncultural")])
    assert orgs.upsert(con, "El Cultural", "Madrid", "media", [("instagram", "el_cultural")]) != b
    v = orgs.upsert(con, "Sala Backstage Live Music", "Barcelona", "venue", [("instagram", "salabackstage")])
    from agenda.union25 import VENUES_SQL
    con.executescript(VENUES_SQL)
    con.execute("INSERT INTO accounts (username, full_name, status, kind) VALUES ('cbeballvalles', 'BALL VALLES', 'ok', 'other')")
    con.execute("INSERT INTO u25_venues (url, name, city, province, instagram) VALUES ('u', 'Sala Backstage', 'Terrassa', 'Barcelona', 'cbeballvalles')")
    orgs.sync(con, log=lambda *x: None)
    assert [r[0] for r in con.execute("SELECT value FROM channels WHERE org_id=? AND type='instagram'", (v,))] == ["salabackstage"]


def test_who_a_title_says_presents_the_show_is_its_organiser(con):
    # owner, 2026-12-27: 'Martell Rovellat presenta: …' wasn't among Martell Rovellat's shows
    for n, kind, prov in (("Martell Rovellat", "promoter", "Baleares"), ("Diabolical Mayhem", "festival", "Álava"), ("Hatesphere", "venue", "Álava")):
        con.execute("INSERT INTO orgs (name, key, kind, province, fit) VALUES (?,?,?,?,3)", (n, orgs.norm(n), kind, prov))
    for k, t, prov in (("a", "Martell Rovellat presenta: Mothgruth + Presión", "Baleares"), ("b", "Diabolical Mayhem: Sepulcre", "Álava"),
                       ("c", "Martell Rovellat: Presión", "Madrid"), ("d", "Hatesphere: gira", "Álava")):
        con.execute("INSERT INTO events (key, date, title, artists, province, genres, sources, fit) VALUES (?, '2099-01-05', ?, '[]', ?, '[]', '[]', 3)",
                    (k, t, prov))
    orgs.link_events(con)
    assert {tuple(r) for r in con.execute("SELECT o.name, x.event_key FROM org_events x JOIN orgs o ON o.id=x.org_id WHERE x.role='organiser'"
                                          " AND x.event_key IN ('a','b','c','d')")} == {("Martell Rovellat", "a"), ("Diabolical Mayhem", "b")}


def test_names_are_remembered_until_one_changes(con):
    # orgs.sync read them again after each write, whatever it was: 78 s (owner, 2026-12-27)
    from agenda import orgs
    orgs.ensure_schema(con)
    a = orgs.upsert(con, "Sala Zarzaparrilla", "Granada")
    con.commit()
    find = lambda name: orgs.by_name(con, orgs.norm(name), "Granada", name=name)
    assert find("Sala Zarzaparrilla") == a
    before = orgs._names(con)
    con.execute("UPDATE orgs SET note='x' WHERE id=?", (a,))
    assert orgs._names(con) is before
    con.execute("INSERT INTO channels(type, value, org_id) VALUES ('name', ?, ?)", (orgs.norm("Berenjenal"), a))
    assert find("Berenjenal") == a
    con.rollback()
    assert find("Berenjenal") is None
    con.execute("UPDATE orgs SET name='Otra', key=? WHERE id=?", (orgs.norm("Otra Cosa"), a))
    assert find("Sala Zarzaparrilla") is None and find("Otra Cosa") == a


def test_a_deduced_place_is_marked_until_somebody_checks_it(con):
    # owner, 2026-12-29: Humo Internacional (Oviedo) was in Barcelona, the town of the venue whose website named it
    from agenda import review
    orgs.ensure_schema(con)
    for i, name, kind in ((901, "Humo Internacional", "promoter"), (902, "Sala VOL", "venue"), (903, "Cavernal", "promoter")):
        con.execute("INSERT INTO orgs(id, key, name, kind, province, country, fit, origin) VALUES (?,?,?,?,'Barcelona','ES',2,'organiser')",
                    (i, name.lower(), name, kind))
    con.execute("INSERT INTO accounts(username, org_id, province, classified_at) VALUES ('cavernalx', 903, 'Barcelona', 1)")
    # a label's account isn't tied to the entry, only its channel is (Boomerang Discos)
    con.execute("INSERT INTO orgs(id, key, name, kind, province, country, fit, origin) VALUES (904,'boom','Boom','promoter','Madrid','ES',2,'organiser')")
    con.execute("INSERT INTO accounts(username, province, classified_at) VALUES ('boomx', 'Madrid', 1)")
    con.execute("INSERT INTO channels(org_id, type, value) VALUES (904, 'instagram', 'boomx')")
    con.commit()
    marked = lambda: orgs.mark_guessed(con) and [r[0] for r in con.execute("SELECT id FROM orgs WHERE place_guessed=1 AND id>900")]
    assert marked() == [901]
    review.fix(con, "org:901", "province", "Barcelona", "comprobado en su web")  # the same place, now checked
    assert 901 not in (marked() or [])


def test_the_path_through_a_band_keeps_the_post_of_each_step(con, tmp_path, monkeypatch):
    """owner, 2026-12-30: "reconstruir el camino completo", from the seed, with what we already keep"""
    from agenda import network
    monkeypatch.setattr(network, "SITE", tmp_path)
    for u, kind, src, up in (("semillax", "venue", "seed", None), ("grupox", "band", "mention", "semillax"),
                             ("finalx", "venue", "mention", "grupox")):
        con.execute("INSERT INTO accounts(username, full_name, status, source, kind, country, province, fit, classified_at,"
                    " last_fetched, discovered_from) VALUES (?,?,'ok',?,?,'ES','Granada',3,1,1,?)", (u, u, src, kind, up))
    for a, b, code in (("semillax", "grupox", "P1"), ("grupox", "finalx", "P2")):
        con.execute("INSERT INTO edges VALUES (?, ?)", (a, b))
        con.execute("INSERT INTO posts(username, shortcode, taken_at, mentions) VALUES (?,?,1764000000,?)", (a, code, f'["{b}"]'))
    orgs.sync(con, log=lambda *a: None)
    out = network.build(con, log=lambda *a: None)
    n = next(n for n in out["nodes"] if n["ig"] == "finalx")
    assert n["via"] == ["grupox"] and [s["u"].split("/")[4] for s in n["st"]] == ["P1", "P2"] and n["st"][0]["ig"] == "grupox"


def test_who_one_show_of_an_agenda_names_doesnt_organise_them_all(con):
    # owner, 2026-12-30: "etiquetamos la web de la casa de la música como diversessions, que es solo una de sus facetas"
    from agenda import review
    orgs.ensure_schema(con)
    ids = {}
    for n, site in (("Neon Collective", None), ("Inverfest", None), ("Diversessions", "https://casadelamusica.cat/"), ("Bola Ocho", "https://bolaocho.es/")):
        ids[n] = con.execute("INSERT INTO orgs (name, key, kind, province, fit) VALUES (?,?,'promoter','Barcelona',2)", (n, orgs.norm(n))).lastrowid
        if site:
            con.execute("INSERT INTO venue_sites (name, province, site, kind, org_id, auto) VALUES (?,'Barcelona',?,'promoter',?,1)", (n, site, ids[n]))
    con.execute("INSERT INTO venue_sites (name, province, site, kind) VALUES ('Teatro X','Barcelona','https://teatrox.es/','venue')")
    pages = {"https://teatrox.es/agenda": ("Teatro X", ["Neon Collective"]), "https://teatrox.es/ciclos/inverfest-2027": ("Teatro X", ["Inverfest"]),
             "https://casadelamusica.cat/agenda": ("Diversessions", []), "https://bolaocho.es/agenda": ("Bola Ocho", [])}
    for u, (v, p) in pages.items():
        con.execute("INSERT INTO venue_pages (url, venue, fetched, promoters) VALUES (?,?,1,?)", (u, v, json.dumps(p)))
        for i, t in enumerate(("Abeto", "Bronce", "Cobalto", "Diversessions Vol.37 amb TURA")):
            con.execute("INSERT INTO events (key, date, title, artists, venue, province, genres, sources, fit) VALUES (?, '2099-01-05', ?, '[]', ?, 'Barcelona', '[]', ?, 2)",
                        (f"{u}{i}", t, f"Sala {i}", json.dumps([{"type": "web", "url": u}])))
    orgs.link_events(con)
    has = lambda n: con.execute("SELECT COUNT(*) FROM org_events WHERE org_id=? AND role='organiser'", (ids[n],)).fetchone()[0]
    assert has("Neon Collective") == 0 and has("Inverfest") == 4
    assert has("Diversessions") == 4 + 3  # its site's, and the ones named after it elsewhere
    assert [i for i, _ in review._others_sites(con)] == [ids["Diversessions"]]
    review.org_doubts(con)
    assert "casadelamusica" in con.execute("SELECT why FROM review_log WHERE key=?", (f"org:{ids['Diversessions']}",)).fetchone()[0]


def test_a_name_that_neither_the_handle_nor_the_email_has_is_a_doubt(con):
    # owner, 2026-12-31: 'Abierto por obras' is Espacio Seara's joke on its Instagram
    from agenda import review
    ids = {}
    for name, user, bio, url in (("Abierto por obras", "seara.espacio", "creación\nhola@espacioseara.com", None),
                                 ("Sala El Tren", "salatren", "info@salatren.com", None),
                                 ("Colectivo Raro", "otra_cosa", "otracosa1@gmail.com hola@gmail.com", None),
                                 ("Los de siempre", "pena_xyz", "escríbenos a unamigo@gmail.com", "https://linktr.ee/x")):
        ids[name] = con.execute("INSERT INTO orgs(name, key, kind, fit, country, province) VALUES (?,?,'venue',2,'ES','Madrid')",
                                (name, name.lower())).lastrowid
        con.execute("INSERT INTO accounts(username, status, bio, external_url, org_id) VALUES (?,'ok',?,?,?)", (user, bio, url, ids[name]))
    odd = {i for i, *_ in review._odd_names(con)}
    assert ids["Abierto por obras"] in odd and not {ids["Sala El Tren"], ids["Los de siempre"]} & odd
    review.org_doubts(con)
    why = con.execute("SELECT why FROM review_log WHERE key=?", (f"org:{ids['Abierto por obras']}",)).fetchone()[0]
    assert "@seara.espacio" in why and "espacioseara" in why


def test_a_room_with_several_accepted_shows_is_in_the_directory(con):
    """Owner, 2027-01-01, on Sala Vizzio, out of it as a nightclub: "cuando tenga varios conciertos q nosotros aceptamos la metemos"."""
    import datetime as dt
    day = lambda n: (dt.date.today() + dt.timedelta(n)).isoformat()
    rooms = {"Sala Vizzio": (3, 1, "Sala con discoteca"), "Sala Dos": (2, 1, "Discoteca"), "Sala Versiones": (4, 0, "Tributos"),
             "Teatro Mayor": (5, 1, "Teatro"), "Sala Enorme": (5, 1, "Recinto de grandes giras")}
    ids = {}
    for name, (n, fit, note) in rooms.items():
        ids[name] = add_org(con, name, "Madrid")
        con.execute("UPDATE orgs SET fit=0, note=? WHERE id=?", (note, ids[name]))
        for i in range(n):
            _event(con, f"{day(i + 1)}|{orgs.norm(name)}|b{i}", name, "Madrid", fit=fit)
    orgs.link_events(con)
    orgs.by_its_shows(con, log=lambda *a: None)
    got = {n: tuple(con.execute("SELECT fit, note FROM orgs WHERE id=?", (i,)).fetchone()) for n, i in ids.items()}
    assert got["Sala Vizzio"] == (2, "")  # the note said why it was out
    assert [n for n, (f, _) in got.items() if f >= 2] == ["Sala Vizzio"]


def test_a_corrected_name_links_the_shows_that_give_it(con):
    from agenda import review
    oid = add_org(con, "salavizzioalcorcon", "Madrid")
    _event(con, "2027-02-27|vizzio|arsen", "Sala Vizzio", "Madrid")
    review.fix(con, f"org:{oid}", "name", "Sala Vizzio", "owner")
    orgs.link_events(con)
    assert con.execute("SELECT COUNT(*) FROM org_events WHERE org_id=?", (oid,)).fetchone()[0] == 1


def test_an_organisation_without_province_takes_its_legal_notices(con, monkeypatch):
    """owner, 2027-01-02: "muchas organizaciones sin ciudad en la sección red": the postal code says the province"""
    from agenda import orgs, review, venues
    at = lambda t: (orgs.address_in(t) or [None])[0]
    assert at("Giradiscos SL Ronda de Atocha 10, 5-J 28012 Madrid info@x.org") == "Madrid"
    assert at("Domicilio: Barrio Requejada, 14. 1º D, 39312 Polanco. El fichero se almacenará en OVH, con domicilio en 2 Rue Kellermann, 59100 Roubaix") == "Cantabria"
    assert at("Hosting: los datos están alojados en los servidores de Raiola, domicilio Avda. X 27003 Lugo") is None
    assert at("Teléfono de contacto 28012 455") == at("Llevamos 15000 conciertos") == at("Contacto: 28012/2026") == None
    assert at("Domicilio social: datos registrales, Rexistro 15986 de 27 de xullo de 2006") is None  # Clubtura, a register's number
    orgs.ensure_schema(con)
    for i, name, kind in ((801, "Agencia", "promoter"), (802, "Un Fest", "festival"), (803, "Otra", "promoter")):
        con.execute("INSERT INTO orgs(id, key, name, kind, country, fit) VALUES (?,?,?,?,'ES',2)", (i, name.lower(), name, kind))
        con.execute("INSERT INTO channels(org_id, type, value) VALUES (?, 'web', ?)", (i, f"https://s{i}.es"))
    page = "<p>Domicilio: C/ Mayor 1, 48200 Durango</p>"
    monkeypatch.setattr(venues, "fetch", lambda u: (page, u if "s801" in u or "s802" in u else "https://elsewhere.es/contacto/"))
    assert orgs.place_by_site(con, log=lambda *a: None) == 1
    assert [tuple(r) for r in con.execute("SELECT id, province FROM orgs WHERE id>800 ORDER BY id")] == [(801, "Bizkaia"), (802, None), (803, None)]
    assert orgs.place_by_site(con, log=lambda *a: None) == 0  # asked once in 60 days
    review.fix(con, "org:803", "province", "Granada", "deducida: todas sus noches son allí")
    orgs.mark_guessed(con)
    assert {r[0]: r[1] for r in con.execute("SELECT id, place_guessed FROM orgs WHERE id>800")} == {801: 0, 802: 0, 803: 1}


def test_our_own_account_is_nobodys_path(con, tmp_path, monkeypatch):
    """owner, 2027-01-01: "no entiendo cómo llego a la plaza del sexi": Simón del Desierto mentioned us, and accounts given
    by hand are stored as discovered from ours"""
    from agenda import config, network
    monkeypatch.setattr(network, "SITE", tmp_path)
    for u, kind, src, up in (("semillax", "venue", "seed", None), (config.OWN_INSTAGRAM, "media", "mention", "semillax"),
                             ("plazax", "venue", "mention", config.OWN_INSTAGRAM)):
        con.execute("INSERT OR REPLACE INTO accounts(username, full_name, status, source, kind, country, province, fit, classified_at,"
                    " last_fetched, discovered_from) VALUES (?,?,'ok',?,?,'ES','Granada',3,1,1,?)", (u, u, src, kind, up))
    orgs.sync(con, log=lambda *a: None)
    n = next(n for n in network.build(con, log=lambda *a: None)["nodes"] if n["ig"] == "plazax")
    assert n["hand"] == 1 and "par" not in n and "via" not in n
