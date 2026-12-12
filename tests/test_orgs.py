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
