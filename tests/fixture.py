"""A small, fixed world for the tests: a few venues and promoters, and shows around today.

Dates are relative to today so the site always has upcoming shows. Keys follow the real format
(date|venue|headliner); the page's id is the key with '|' → '_'."""
from __future__ import annotations

import datetime as dt
import json
import time

TODAY = dt.date.today()


def day(n: int) -> str:
    return (TODAY + dt.timedelta(days=n)).isoformat()


def key(n: int, venue: str, head: str) -> str:
    return f"{day(n)}|{venue}|{head}"


def eid(k: str) -> str:
    return k.replace("|", "_")


# Named shows the tests look for
AVULSED = key(0, "eltren", "avulsed")
MEACULPA = key(0, "planta", "meaculpa")
TECHNO = key(0, "eltren", "ssf")
HIPHOP = key(1, "cochera", "rapero")
JAZZ = key(1, "clamores", "trio")
HOLLANDER = key(3, "hollander", "dubstoned")
LASVEGAS = [key(2, "csalasvegas", "lluvia"), key(9, "csalasvegas", "noviembre")]
LATER = key(40, "eltren", "brianjonestown")   # beyond data.js (NEAR_DAYS): comes in data-more.js
NOSTYLE = key(4, "rocknrolla", "fedh")            # no style at all: it is in "Otros"
NIGHT = key(5, "eltren", "nightdj")            # 01:00: the small hours of the next day
PAST = key(-5, "eltren", "pasado")
TRIBUTE = key(0, "eltren", "tributo")          # fit 0: never shown nor shipped

ACCOUNTS = [
    # username, full name, kind, province, city, fit, genres
    ("salatren", "Sala El Tren", "venue", "Granada", "Granada", 3, ["metal", "punk"]),
    ("salaplantabaja", "Planta Baja", "venue", "Granada", "Granada", 3, ["punk"]),
    ("sopajervia", "CSA Las Vegas (Sopa Jervía)", "collective", "Málaga", "Málaga", 3, ["punk", "hardcore"]),
    ("osm_temple", "Order of the Satanis Music", "promoter", "Álava", "Vitoria-Gasteiz", 3, ["metal"]),
    ("salahollander", "Sala Holländer", "venue", "Sevilla", "Sevilla", 2, ["metal", "electronica"]),
    ("clamoresjazz", "Clamores", "venue", "Madrid", "Madrid", 2, ["jazz"]),
]


def _ev(k, t, title, artists, venue, city, prov, genres, fit, src, **kw):
    return dict(key=k, date=k[:10], time=t, title=title, artists=artists, venue=venue, city=city,
                province=prov, genres=genres, fit=fit, **kw), src


def ig(account: str, code: str) -> dict:
    return {"type": "ig", "url": f"https://www.instagram.com/p/{code}/", "account": account}


def web(url: str, account: str | None = None) -> dict:
    return {"type": "web", "url": url, **({"account": account} if account else {})}


def cc(n: int) -> dict:
    return {"type": "cc", "url": f"https://conciertos.club/granada/conciertos/{n}-show"}


EVENTS = [
    _ev(AVULSED, "21:00", "Avulsed + Carnation", ["Avulsed", "Carnation"], "Sala El Tren", "Granada", "Granada",
        ["metal"], 3, ig("salatren", "AVU1"), price="15 €", image_url="https://img.test/avulsed.jpg",
        description="Death metal madrileño con Carnation de teloneros.", subgenres=["death metal"]),
    _ev(MEACULPA, "20:30", "Mea Culpa + Lluvia", ["Mea Culpa", "Lluvia"], "Planta Baja", "Granada", "Granada",
        ["punk", "hardcore"], 3,
        {**ig("salaplantabaja", "MEA1"), "tickets": "https://plantabaja.club/mea-culpa/"}, price="gratis", image_url="https://img.test/mea.jpg"),
    _ev(NIGHT, "01:00", "Noche larga: Night DJ", ["Night DJ"], "Sala El Tren", "Granada", "Granada", ["electronica"], 1,
        {**web("https://salaeltren.test/noche/", "El Tren"), "tickets": "https://www.eventbrite.com/e/entradas-noche-pase-gratuito-1"}, price="10 €"),
    _ev(TECHNO, "23:59", "SSF", [], "El Tren", "Granada", "Granada", ["electronica"], 1, ig("salatren", "SSF1"),
        description="Fiesta techno y acid"),
    _ev(TRIBUTE, "22:00", "Tributo a Queen", ["Queen Tribute"], "Sala El Tren", "Granada", "Granada", ["rock"], 0,
        cc(1)),
    _ev(HIPHOP, "22:00", "Rapero Local", ["Rapero Local"], "La Cochera Cabaret", "Málaga", "Málaga", ["hiphop"], 1,
        cc(2)),
    _ev(JAZZ, "21:00", "Trío de jazz", ["Trío Ejemplo"], "Clamores", "Madrid", "Madrid", ["jazz"], 2,
        web("https://clamores.es/evento/trio", "Clamores"), price="Agotadas"),
    _ev(HOLLANDER, "20:00", "Dub Christmas", ["Junior Dread", "Dubstoned"], "Sala Holländer", "Sevilla", "Sevilla",
        ["electronica"], 2, {**web("https://salahollander.es/event/dub-christmas/", "Sala Holländer"),
                       "tickets": "https://entradium.com/es/events/dub-christmas"}, price="13 €"),
    _ev(LASVEGAS[0], "19:00", "Lluvia + Ruido", ["Lluvia", "Ruido"], "CSA Las Vegas", "Málaga", "Málaga",
        ["punk"], 3, ig("sopajervia", "LV1")),
    _ev(LASVEGAS[1], "19:00", "Noviembre", ["Noviembre"], "CSA Las Vegas", "Málaga", "Málaga", ["hardcore"], 2,
        ig("sopajervia", "LV2")),
    _ev(LATER, "21:00", "The Brian Jonestown Massacre", ["The Brian Jonestown Massacre"], "Sala El Tren",
        "Granada", "Granada", ["rock"], 2, web("https://salatren.com/bjm")),
    _ev(NOSTYLE, "21:00", "FEDH", ["FEDH"], "RocknRolla", "Sevilla", "Sevilla", [], 1, web("https://rock.example/fedh")),
    _ev(PAST, "21:00", "Concierto pasado", ["Banda Pasada"], "Sala El Tren", "Granada", "Granada", ["metal"], 2,
        ig("salatren", "OLD1")),
]

# Filler: enough shows for the list to load in chunks as the reader scrolls (~60 per chunk)
FILLER_PROVINCES = ["Madrid", "Barcelona", "Valencia", "Bizkaia", "Granada"]
for i in range(150):
    n = 2 + i % 18
    p = FILLER_PROVINCES[i % len(FILLER_PROVINCES)]
    EVENTS.append(_ev(key(n, f"salafiller{i % 7}", f"banda{i}"), f"{18 + i % 5}:00", f"Banda {i}", [f"Banda {i}"],
                      f"Sala Filler {i % 7}", p, p, ["rock" if i % 2 else "indie"], 1 + i % 2, cc(100 + i)))


def load(con) -> None:
    from agenda import db, orgs
    now = time.time()
    for u, name, kind, prov, city, fit, genres in ACCOUNTS:
        con.execute("INSERT INTO accounts(username, full_name, status, source, kind, country, province, city,"
                    " genres, fit, classified_at, last_fetched, followers, note) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (u, name, "ok", "seed", kind, "ES", prov, city, json.dumps(genres), fit, now, now, 1000,
                     f"Nota de {name}"))
    con.execute("INSERT INTO edges VALUES ('salatren', 'salaplantabaja')")
    for ev, src in EVENTS:
        db.upsert_event(con, ev, src)
    con.commit()
    orgs.sync(con, log=lambda *a: None)
    # 'CSA Las Vegas' is another name of Sopa Jervía (owner, 2026-12-06): a `name` channel
    oid = con.execute("SELECT org_id FROM accounts WHERE username='sopajervia'").fetchone()[0]
    con.execute("INSERT OR IGNORE INTO channels VALUES ('name', 'csalasvegas', ?)", (oid,))
    orgs.ensure_schema(con)  # the directory's notes in English (orgs.translate_notes)
    con.execute("INSERT INTO note_en VALUES ('Nota de Sala El Tren', 'A note on Sala El Tren')")
    con.commit()
    orgs.sync(con, log=lambda *a: None)
