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
