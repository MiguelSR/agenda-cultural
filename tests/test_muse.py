"""The shows the owner's Muse agent writes in a sheet (agenda/muse.py; owner, 2027-01-02)."""
import datetime as dt
import json
import time

from agenda import ig, muse

DAY = (dt.date.today() + dt.timedelta(days=20)).isoformat()
BEFORE = (dt.date.today() + dt.timedelta(days=19)).isoformat()


def code(at: float) -> str:
    n, out = (int(at * 1000) - ig.IG_EPOCH_MS) << 23, ""
    while n:
        n, r = divmod(n, 64)
        out = muse.ALPHABET[r] + out
    return out


CODE = code(time.time() - 86400)


def row(**k):
    return {"detectado": "", "cuenta": "@pubx", "enlace": f"https://www.instagram.com/p/{CODE}/", "fecha": DAY, "hora": "22:00",
            "artistas": "Los Nuevos", "sala": "Pub X", "ciudad": "Granada", "precio": "5 €", "estado": "nuevo", **k}


def sheet(con, monkeypatch, *rows, skip=()):
    con.execute("INSERT OR IGNORE INTO accounts (username, source, kind, status, city, province, fit) VALUES"
                " ('pubx','seed','venue','ok','Granada','Granada',3)")
    asked = []
    monkeypatch.setenv("MUSE_SHEET", "https://docs.test/secret")
    monkeypatch.setattr(muse, "fetch", lambda url: list(rows))
    monkeypatch.setattr(muse, "_judge", lambda facts, today: asked.extend(facts) or {
        str(i): {"id": str(i), "skip": f["title"] in skip, "artists": f["title"].split(", "), "genres": ["rock"], "fit": 2,
                 "description": "Concierto."} for i, f in enumerate(facts)})
    muse.update(con, log=lambda *a: None)
    return asked


def shows(con):
    return [tuple(r) for r in con.execute("SELECT date, title, venue, province, price FROM events ORDER BY date, title")]


def test_the_shortcode_tells_when_the_post_was_published():
    # Sala Fantástica's post of 30 December 2026, read by us with its time
    assert dt.datetime.fromtimestamp(muse.posted("DhlfYB9CFET"), dt.UTC).strftime("%Y-%m-%d %H:%M") == "2026-12-30 20:16"


def test_a_new_row_is_a_show_once(con, monkeypatch):
    assert len(sheet(con, monkeypatch, row(artistas="Los Nuevos, Otros"))) == 1
    assert shows(con) == [(DAY, "Los Nuevos + Otros", "Pub X", "Granada", "5 €")]
    assert sheet(con, monkeypatch, row(artistas="Los Nuevos, Otros")) == []  # Claude isn't asked again


def test_rows_that_prove_nothing_are_left_out(con, monkeypatch):
    bad = [row(enlace="https://www.instagram.com/pubx/"), row(enlace="https://www.instagram.com/p/AAAAAAAAAAA/"),
           row(enlace="https://www.instagram.com/p/zzzzzzzzzzz/"), row(cuenta="@nadie"), row(fecha="8 de enero"),
           row(fecha="2020-01-01"), row(artistas=""), row(estado="por confirmar")]
    assert sheet(con, monkeypatch, *bad) == [] and shows(con) == []


def test_what_isnt_a_concert_isnt_added(con, monkeypatch):
    sheet(con, monkeypatch, row(artistas="Clases de salsa"), skip=("Clases de salsa",))
    assert shows(con) == []


def _ours(con, day=DAY, fit=2):
    con.execute("INSERT INTO events (key, date, time, title, artists, venue, province, fit, genres, sources) VALUES"
                " ('k', ?, '00:00', 'Rebel4o', '[\"Rebel4o\"]', 'Pub X', 'Granada', ?, '[]', ?)",
                (day, fit, json.dumps([{"type": "ig", "url": f"https://www.instagram.com/p/{CODE}/", "account": "pubx"}])))


def test_a_night_we_read_ourselves_isnt_repeated_the_day_after(con, monkeypatch):
    # its first rows gave Friday's 24:00 as Saturday at 00:00, and 'Rebel40' for Rebel4o
    _ours(con, BEFORE)
    assert sheet(con, monkeypatch, row(artistas="Rebel40", hora="00:00")) == []
    assert len(shows(con)) == 1


def test_another_night_of_the_same_programme_is_a_show(con, monkeypatch):
    # Entresuelo's January poster: Amacarú on Thursday 21 and a DJ on Friday 22 come from one post
    _ours(con, BEFORE)
    sheet(con, monkeypatch, row(artistas="Amacarú"), row(artistas="Jam de hip hop", fecha=BEFORE, hora="20:00"))
    assert [s[1] for s in shows(con)] == ["Jam de hip hop", "Rebel4o", "Amacarú"]


def test_a_cancellation_is_a_doubt_and_changes_nothing(con, monkeypatch):
    from agenda import review
    _ours(con)
    sheet(con, monkeypatch, row(artistas="Rebel4o", estado="cancelado"))
    [f] = [f for f in review.open_flags(con) if f["key"] == "k"]
    assert "cancelación" in f["doubt"] and CODE in f["doubt"]
    assert con.execute("SELECT fit FROM events").fetchone()[0] == 2


def test_a_promoters_show_is_where_its_town_is(con, monkeypatch):
    con.execute("INSERT INTO accounts (username, source, kind, status, city, province) VALUES"
                " ('promo','seed','promoter','ok','Madrid','Madrid')")
    con.execute("INSERT INTO events (key, date, title, city, province, sources) VALUES ('a','2020-01-01','x','Vigo','Pontevedra','[]')")
    sheet(con, monkeypatch, row(cuenta="@promo", ciudad="Vigo", sala="Sala Y"))
    assert con.execute("SELECT province FROM events WHERE date=?", (DAY,)).fetchone()[0] == "Pontevedra"


def test_the_address_is_never_logged_and_a_silent_sheet_is_told_once(con, monkeypatch):
    from agenda import telegram
    told, said = [], []
    monkeypatch.setattr(telegram, "notify", lambda t: told.append(t) or True)
    sheet(con, monkeypatch, row())
    con.execute("UPDATE muse_rows SET at=at-11*86400")
    def broken(url):
        raise OSError(url)
    monkeypatch.setattr(muse, "fetch", broken)
    for _ in range(2):
        muse.update(con, log=said.append)
    assert len(told) == 1 and "11 días" in told[0]
    assert "docs.test" not in " ".join(said + told)
