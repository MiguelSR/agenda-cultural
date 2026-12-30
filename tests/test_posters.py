"""Our own copies of the posters (agenda/posters.py) and which poster a show gets (db.fix_images);
owner, 2026-12-07: Instagram links expired ('sin imagen'), a band photo or a month's agenda as poster."""
import datetime as dt
import json
import time

from agenda import db, posters

IG = "https://scontent-mad2-1.cdninstagram.com/v/t51.2885-15/{pic}_n.jpg?stp=x&oe={oe:X}&_nc_sid=1"


def ig(pic, days):
    return IG.format(pic=pic, oe=int(time.time() + days * 86400))


def test_one_file_per_picture_and_expired_links():
    a, b = ig("111_222_333", 3), ig("111_222_333", -1)
    assert posters.file_for(a) == posters.file_for(b)  # the same picture, two signed URLs
    assert posters.expired(b) and not posters.expired(a)
    assert not posters.expired("https://plantabaja.club/wp-content/uploads/cartel.png")


def test_addresses_with_accents_or_spaces_download(monkeypatch):
    """La Trinchera's 'MÁLAGA_2027-2.jpg' and Kulturaz's 'Mumbo Jumbo.png' never got a copy (2026-12-15)."""
    import io
    from agenda import venues
    asked = []
    monkeypatch.setattr(venues, "allowed", lambda u: True)
    monkeypatch.setattr(venues, "_wait", lambda h: None)
    monkeypatch.setattr(posters.urllib.request, "urlopen",
                        lambda req, timeout: asked.append(req.full_url) or io.BytesIO(b"img"))
    assert posters._get("https://s.es/up/MÁLAGA 1.jpg") == b"img"
    assert asked == ["https://s.es/up/M%C3%81LAGA%201.jpg"]


def test_public_url_is_our_copy_or_none(tmp_path, monkeypatch):
    monkeypatch.setattr(posters, "POSTERS", tmp_path)
    live, dead = ig("1_2_3", 3), ig("4_5_6", -1)
    (tmp_path / posters.file_for(dead)).write_bytes(b"x")
    pub = posters.Public("https://agendaunderground.es/")
    assert pub(dead) == "https://agendaunderground.es/p/" + posters.file_for(dead)
    assert pub(live) is None   # never another server's image: it would get the reader's IP (owner, 2026-12-15)
    assert pub(ig("7_8_9", -2)) is None                       # expired and no copy: no broken image
    assert pub("https://conciertos.club/img/x.jpg") is None   # never theirs


def test_pack_mark_and_repack(con, tmp_path, monkeypatch):
    monkeypatch.setattr(posters, "POSTERS", tmp_path)
    posters.ensure_schema(con)
    for f in ("a.webp", "b.webp"):
        (tmp_path / f).write_bytes(b"x")
        con.execute("INSERT INTO posters(file, src, fetched) VALUES (?, 'u', 0)", (f,))
    tar = tmp_path / "posters-1.tar"
    assert posters.pack(con, tar) == 2
    posters.mark(con, tar)
    assert posters.pack(con, tmp_path / "posters-2.tar") == 0   # only what isn't uploaded yet
    assert posters.repack(con, ["posters-1.tar"]) == 2          # the old tar goes: its posters again
    assert posters.pack(con, tmp_path / "posters-3.tar") == 2


def _show(con, key, image, sources):
    d = (dt.date.today() + dt.timedelta(days=5)).isoformat()
    con.execute("INSERT INTO events(key, date, title, artists, venue, province, fit, image_url, sources)"
                " VALUES (?,?,?,?,?,?,?,?,?)", (key, d, "Estado Metal Fest", '["Eshtadur"]', "Sala Riff",
                                                "Granada", 3, image, json.dumps(sources)))


def _post(con, sc, alt, caption, image):
    con.execute("INSERT INTO posts(shortcode, username, alt, caption, image_url) VALUES (?,?,?,?,?)",
                (sc, "x", alt, caption, image))


def test_poster_not_a_band_photo_nor_a_month_agenda(con):
    photo, poster, month = ig("1_1_1", 5), ig("2_2_2", 5), ig("3_3_3", 5)
    _post(con, "A", "Video by ESTADO METAL. May be an image of one or more people, hair and text.",
          "ESTADO METAL FEST III EDICIÓN, Eshtadur", photo)
    _post(con, "B", "Photo by Rainbow. May be an image of poster and text.", "", poster)
    _post(con, "C", "Photo by Sala Riff. May be an image of poster, calendar and text.", "Agenda Completa DICIEMBRE", month)
    src = lambda sc: {"type": "ig", "url": f"https://www.instagram.com/p/{sc}/"}
    _show(con, "k1", photo, [src("A"), src("B"), src("C")])
    _show(con, "k2", month, [src("C")])
    db.fix_images(con)
    img = dict(con.execute("SELECT key, image_url FROM events").fetchall())
    assert img["k1"] == poster
    assert img["k2"] == month  # only the month's agenda: better than nothing (owner, 2026-12-07)


def test_the_poster_the_owner_chose_is_never_replaced(con, monkeypatch):
    """owner, 2026-12-30, on completing a show with a link as a way to give it a poster: "sí, que no cambie" """
    from agenda import enrich
    mine, other = ig("7_7_7", 5), ig("8_8_8", 5)
    _post(con, "P", "Photo by Riff. May be an image of poster and text.", "Estado Metal Fest, Eshtadur", other)
    _show(con, "k9", None, [{"type": "ig", "url": "https://www.instagram.com/p/P/"}])
    src = {"url": "https://www.instagram.com/p/M/", "kind": "ig", "account": "x", "text": "", "alt": "Video by X",
           "image": mine, "shortcode": "M", "taken_at": 1, "mentions": []}
    def no_network(*a, **k):
        raise OSError
    monkeypatch.setattr(enrich.urllib.request, "urlopen", no_network)
    enrich.apply(con, "k9", {}, src)
    img = lambda k: con.execute("SELECT image_url FROM events WHERE key=?", (k,)).fetchone()[0]
    db.fix_images(con)
    assert img("k9") == mine
    con.execute("UPDATE events SET image_url=? WHERE key='k9'", (other,))  # another source brought its own
    db.fix_images(con)
    assert img("k9") == mine
    # the same show from another source, richer: the two are joined, and the chosen poster goes with it
    _show(con, "k10", other, [{"type": "ig", "url": f"https://www.instagram.com/p/{c}/"} for c in "PQRS"])
    db.dedupe_events(con)
    db.fix_images(con)
    assert con.execute("SELECT key FROM events").fetchall()[0][0] == "k10" and img("k10") == mine


def test_poster_not_a_tour_and_expired_ideal_is_fetched_again(con):
    # owner, 2026-12-07: Estado Metal Fest showed Los Cuervos' European tour (23 dates)
    tour, fest = ig("4_4_4", 5), ig("5_5_5", -1)
    _post(con, "T", "Photo by Eshtadur. May be an image of text.", "Los Cuervos gira europea con Eshtadur "
          + " ".join(f"{d}/12" for d in range(1, 24)), tour)
    _post(con, "F", "Photo by Rainbow. May be an image of poster and text.", "", fest)
    con.execute("UPDATE posts SET username='rainbow_metal_pub' WHERE shortcode='F'")
    src = lambda sc: {"type": "ig", "url": f"https://www.instagram.com/p/{sc}/"}
    _show(con, "k3", None, [src("T"), src("F")])
    db.fix_images(con)
    # the festival's own poster is the ideal one, but its link expired: the tour's meanwhile, and
    # Rainbow's account is read again first
    assert con.execute("SELECT image_url FROM events WHERE key='k3'").fetchone()[0] == tour
    assert con.execute("SELECT username FROM poster_refetch").fetchall()[0][0] == "rainbow_metal_pub"
    con.execute("UPDATE posts SET image_url=? WHERE shortcode='F'", (ig("5_5_5", 5),))  # fetched again
    db.fix_images(con)
    assert db.ig_pic(con.execute("SELECT image_url FROM events WHERE key='k3'").fetchone()[0]) == "5_5_5"


def test_poster_found_in_a_stored_post(con):
    # owner, 2026-12-07: Saratoga at El Tren came only from listings; @salatren had posted its poster
    d = dt.date.today() + dt.timedelta(days=5)
    mes = db.MONTHS[d.month - 1]
    con.execute("INSERT INTO events(key, date, title, artists, venue, province, fit, sources) VALUES"
                " ('s', ?, 'Saratoga', '[\"Saratoga\"]', 'El Tren', 'Granada', 2, '[]')", (d.isoformat(),))
    con.execute("INSERT INTO accounts(username, status, province) VALUES ('salatren', 'ok', 'Granada'),"
                " ('otra', 'ok', 'Valencia')")
    poster = ig("9_9_9", 5)
    con.execute("INSERT INTO posts(shortcode, username, caption, alt, image_url, taken_at) VALUES"
                " ('S', 'salatren', ?, 'Photo. May be an image of poster and text.', ?, ?),"
                " ('X', 'otra', ?, 'poster', ?, ?)",
                (f"SARATOGA EN GRANADA el sábado {d.day} de {mes}", poster, time.time(),
                 f"Saratoga {d.day} de {mes} en Valencia", ig("8_8_8", 5), time.time()))
    assert db.posters_from_posts(con, log=lambda *a: None) == 1
    r = con.execute("SELECT image_url, sources FROM events").fetchone()
    assert r[0] == poster and "instagram.com/p/S/" in r[1]


def test_a_poster_from_an_account_of_unknown_province_must_name_the_place(con):
    # owner, 2026-12-17: Luz Casal in Pamplona had the picture of Palante Fest (Jerez, same day), which joked about her
    import datetime as dt
    from agenda import db
    d = dt.date.today() + dt.timedelta(days=9)
    when = f"{d.day} de {db.MONTHS[d.month - 1]}"
    con.execute("INSERT INTO accounts(username, status) VALUES ('palantefest','ok'), ('gira','ok')")
    post = lambda code, who, text: con.execute("INSERT INTO posts(shortcode, username, caption, image_url, taken_at) VALUES (?,?,?,?,?)",
                                               (code, who, text, f"https://x/{code}.jpg", dt.datetime.now().timestamp()))
    con.execute("INSERT INTO events(key, date, title, artists, venue, city, province, fit, sources) VALUES ('luz',?,'Luz Casal',"
                "'[\"Luz Casal\"]','Auditorio Baluarte','Pamplona-Iruña','Navarra',1,'[]')", (d.isoformat(),))
    post("JOKE", "palantefest", f"Le robarían un temazo a Luz Casal. {when}, La Bodega Skate, Jerez")
    assert db.posters_from_posts(con, log=lambda *a: None) == 0
    post("REAL", "gira", f"Luz Casal, {when}, Pamplona")
    assert db.posters_from_posts(con, log=lambda *a: None) == 1
    assert "REAL" in con.execute("SELECT image_url FROM events WHERE key='luz'").fetchone()[0]


def test_looking_for_posters_doesnt_read_every_post_for_every_show(con):
    # owner, 2026-12-26 ("algo te pasa con los carteles"): 9 minutes here, 5 seconds with an index of words
    import datetime as dt
    from agenda import db
    d = dt.date.today() + dt.timedelta(days=9)
    when, now = f"{d.day} de {db.MONTHS[d.month - 1]}", time.time()
    con.execute("DELETE FROM events")
    con.executemany("INSERT INTO posts(shortcode, username, caption, image_url, taken_at) VALUES (?,'x',?,?,?)",
                    [(f"P{i}", f"Banda{i} Ruidosa, {when}, Motril. " + "bla bla " * 60, f"https://x/{i}.jpg", now) for i in range(4000)])
    con.executemany("INSERT INTO events(key, date, title, artists, city, fit, sources) VALUES (?,?,?,?,'Motril',1,'[]')",
                    [(f"k{i}", d.isoformat(), f"Banda{i} Ruidosa", json.dumps([f"Banda{i} Ruidosa"])) for i in range(600)])
    t = time.time()
    assert db.posters_from_posts(con, log=lambda *a: None) == 600
    assert time.time() - t < 8  # the old way: over 20 s
    assert con.execute("SELECT image_url FROM events WHERE key='k7'").fetchone()[0] == "https://x/7.jpg"


def test_a_poster_already_in_the_release_isnt_downloaded_again(con, monkeypatch, tmp_path):
    # 2026-12-23: on the Mac, without the posters GitHub's run had kept, a fetch began to download them all again
    monkeypatch.setattr(posters, "POSTERS", tmp_path)
    posters.ensure_schema(con)
    con.execute("DELETE FROM events")
    day = __import__("datetime").date.today().isoformat()
    for u in ("https://s.es/kept.jpg", "https://s.es/new.jpg"):
        con.execute("INSERT INTO events(key, date, title, fit, image_url, sources) VALUES (?,?,?,2,?,'[]')", (u, day, u, u))
    con.execute("INSERT INTO posters(file, src, fetched, uploaded) VALUES (?,?,1,1)",
                (posters.file_for("https://s.es/kept.jpg"), "https://s.es/kept.jpg"))
    asked = []
    monkeypatch.setattr(posters, "_get", lambda u: asked.append(u))
    posters.fetch(con, log=lambda *_: None)
    assert asked == ["https://s.es/new.jpg"]


def test_a_poster_that_failed_waits_and_a_silent_site_is_left(con, tmp_path, monkeypatch):
    """owner, 2026-12-26 ("¿qué está tardando tanto?"): every run asked again for all the pictures that had failed."""
    monkeypatch.setattr(posters, "POSTERS", tmp_path / "p")
    monkeypatch.setattr(posters, "_webp", lambda raw, dest: bool(dest.write_bytes(raw)))
    day = (dt.date.today() + dt.timedelta(days=5)).isoformat()
    for i, u in enumerate([f"https://mute.test/{n}.jpg" for n in range(5)] + ["https://fine.test/a.jpg"]):
        con.execute("INSERT INTO events(key, date, title, fit, image_url, sources) VALUES (?,?,?,2,?,'[]')", (str(i), day, "X", u))
    asked = []
    monkeypatch.setattr(posters, "_get", lambda u: asked.append(u) or (b"img" if "fine" in u else None))
    assert posters.fetch(con, log=lambda *_: None) == 1
    assert len(asked) == posters.SILENCES + 1  # two of the mute site's five, and the good one
    first = set(asked); asked.clear()
    posters.fetch(con, log=lambda *_: None)
    assert asked and not first & set(asked)    # the ones that failed wait
    con.execute("UPDATE poster_misses SET at=at-?", (posters.RETRY_DAYS * 86400 + 1,)); asked.clear()
    posters.fetch(con, log=lambda *_: None)
    assert first & set(asked)                  # and are asked again later


def test_a_poster_on_the_disk_the_database_doesnt_know_is_uploaded(con, tmp_path, monkeypatch):
    """2026-12-30: Claudia Arenas's poster was on the Mac, its row lost with a later copy of the database: never uploaded"""
    posters.ensure_schema(con)
    monkeypatch.setattr(posters, "POSTERS", tmp_path)
    url = "https://scontent.cdninstagram.com/v/7_8_9_n.jpg?oe=60000000"
    con.execute("INSERT INTO events(key, date, title, artists, genres, fit, image_url, sources) VALUES"
                " ('2099-05-02|x|y', '2099-05-02', 'Y', '[]', '[]', 2, ?, '[]')", (url,))
    (tmp_path / posters.file_for(url)).write_bytes(b"x")
    monkeypatch.setattr(posters, "_get", lambda url: None)
    posters.fetch(con, log=lambda *a: None)
    assert posters.pack(con, tmp_path / "p.tar") == 1
