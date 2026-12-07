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


def test_public_url_is_our_copy_else_a_working_original(tmp_path, monkeypatch):
    monkeypatch.setattr(posters, "POSTERS", tmp_path)
    live, dead = ig("1_2_3", 3), ig("4_5_6", -1)
    (tmp_path / posters.file_for(dead)).write_bytes(b"x")
    pub = posters.Public("https://agendaunderground.es/")
    assert pub(dead) == "https://agendaunderground.es/p/" + posters.file_for(dead)
    assert pub(live) == live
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
    assert img["k2"] is None  # only the month's agenda: no image rather than the wrong one
