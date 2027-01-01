"""The second reading by day and province (owner, 2026-12-16), with Claude's answers faked."""
import datetime as dt
import json

import pytest

from agenda import db, dupes, review

DAY = (dt.date.today() + dt.timedelta(days=3)).isoformat()


def add(con, title, arts, venue, code, caption="", **kw):
    con.execute("INSERT INTO posts(shortcode, username, caption) VALUES (?,?,?)", (code, "sala", caption))
    ev = {"key": f"{DAY}|{db._key(venue)}|{db._key(title)}", "date": DAY, "title": title, "artists": arts, "venue": venue,
          "city": "Madrid", "province": "Madrid", "fit": 2, "genres": ["punk"], **kw}
    return db.upsert_event(con, ev, {"type": "ig", "url": f"https://www.instagram.com/p/{code}/", "account": "sala"})[0]


@pytest.fixture
def claude(monkeypatch):
    """answers(changes(ids)) → what Claude returns; merges always pass the second look unless told."""
    state = {"calls": 0, "changes": lambda ids: [], "sure": True}

    def ask(prompt, schema, **kw):
        state["calls"] += 1
        data = json.loads(prompt[prompt.rindex("(JSON):") + 7:])
        if schema is dupes.CHECK_SCHEMA:
            return {"pairs": [{"id": p["id"], "evidence": "x", "same": state["sure"]} for p in data]}
        state["data"] = data
        return {"changes": state["changes"]({s["title"]: s["id"] for g in data for s in g["shows"] + g["context"]})}
    monkeypatch.setattr(review.llm, "ask", ask)
    return state


def get(con, key, col):
    return con.execute(f"SELECT {col} FROM events WHERE key=?", (key,)).fetchone()[0]


def test_a_change_needs_proof_in_the_texts(con, claude):
    k = add(con, "Doom", ["Doom"], "Sala Uno", "a", "Doom en concierto. Puertas 20:00, concierto 21:00. 10 €", time="20:00")
    ch = lambda **c: {"op": "set", "why": "x", **c}
    claude["changes"] = lambda ids: [
        ch(id=ids["Doom"], field="time", value="21:00", quote="concierto 21:00"),
        ch(id=ids["Doom"], field="price", value="12 €", quote="10 €"),                 # not what the quote says
        ch(id=ids["Doom"], field="venue", value="Sala Dos", quote="en la Sala Dos"),   # invented quote
        ch(id=ids["Doom"], field="description", value="Un gran concierto de doom", quote="Doom en concierto"),
        ch(id=ids["Doom"], field="artists", value="Doom | Candlemass", quote="Doom")]
    n = review.run(con, log=lambda *a: None)
    assert (n["applied"], n["refused"]) == (1, 4)
    assert get(con, k, "time") == "21:00" and get(con, k, "venue") == "Sala Uno" and get(con, k, "artists") == '["Doom"]'
    # a source read again brings the old hour back: build corrects it
    con.execute("UPDATE events SET time='20:00'")
    assert review.reapply(con) == 1 and get(con, k, "time") == "21:00"


def test_only_new_or_changed_shows_are_read_again(con, claude):
    add(con, "Doom", ["Doom"], "Sala Uno", "a")
    review.run(con, log=lambda *a: None)
    review.run(con, log=lambda *a: None)
    assert claude["calls"] == 1
    add(con, "Otra Banda", ["Otra Banda"], "Sala Dos", "b")
    review.run(con, log=lambda *a: None)
    assert claude["calls"] == 2
    assert [s["title"] for s in claude["data"][0]["shows"]] == ["Otra Banda"]
    assert [s["title"] for s in claude["data"][0]["context"]] == ["Doom"]


def test_merge_keeps_every_source_and_needs_the_second_look(con, claude):
    add(con, "El Dirty", [], "Razzmatazz", "a")
    add(con, "Setaquehabla", ["Setaquehabla"], "La 2", "b")
    claude["changes"] = lambda ids: [{"op": "merge", "id": ids["El Dirty"], "other": ids["Setaquehabla"], "quote": "El Dirty",
                                      "why": "x"}] if len(ids) > 1 else []
    claude["sure"] = False
    review.run(con, log=lambda *a: None)
    assert con.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 2
    con.execute("DELETE FROM reviewed")
    claude["sure"] = True
    review.run(con, log=lambda *a: None)
    rows = con.execute("SELECT sources FROM events").fetchall()
    assert len(rows) == 1 and len(json.loads(rows[0][0])) == 2


def test_a_batch_that_would_empty_the_day_is_not_applied(con, claude, monkeypatch):
    from agenda import telegram
    told = []
    monkeypatch.setattr(telegram, "notify", lambda t: told.append(t))
    names = ["Doom", "Saxon", "Accept", "Kreator", "Venom", "Exodus", "Death", "Sodom"]
    for i, t in enumerate(names):
        add(con, t, [t], f"Sitio {t}", f"c{i}", f"{t} cancelado")
    claude["changes"] = lambda ids: [{"op": "drop", "id": i, "quote": "cancelado", "why": "x"} for i in ids.values()]
    n = review.run(con, log=lambda *a: None)
    assert n["held"] == 8 and told
    assert con.execute("SELECT COUNT(*) FROM events WHERE fit>0").fetchone()[0] == 8


def test_hints_and_hours(con):
    assert review._times("Puertas 20h, concierto 21:30. 9 pm. 12.12.2026, 10,50 €") == {"20:00", "21:30", "21:00"}
    add(con, "Escuela Uno", ["Escuela Uno", "Uno"], "Sala Uno", "a", "FREE PASS de 22h a 23h", price="gratis", time="20:00")
    r = con.execute("SELECT * FROM events").fetchone()
    h = " ".join(review.hints(con, r, [r]))
    assert "isn't in the texts" in h and "a pass" in h


def test_a_genre_is_not_a_description():
    assert db.reader_text("Pop-rock/Indie") is None  # conciertos.club's category


def test_doubts_are_listed_until_settled_and_a_fix_stays(con, claude):
    k = add(con, "Doom", ["Doom"], "Sala Uno", "a", time="20:00")
    claude["changes"] = lambda ids: [{"op": "flag", "id": ids["Doom"], "quote": "", "why": "¿20:00 o 20:45?"}]
    review.run(con, log=lambda *a: None)
    (f,) = review.open_flags(con)
    assert f["doubt"] == "¿20:00 o 20:45?" and f["pages"] == ["https://www.instagram.com/p/a/"] and not f["asked"]
    review.settle(con, [f["id"]], asked=True)
    assert review.open_flags(con)[0]["asked"]
    review.fix(con, k, "time", "20:45", "web de la sala")
    con.execute("UPDATE events SET time='20:00'")
    review.reapply(con)
    assert get(con, k, "time") == "20:45"
    review.settle(con, [f["id"]])
    assert review.open_flags(con) == []


def test_a_show_without_a_town_is_a_doubt_once_per_venue(con, claude):
    # owner, 2027-01-01: "avísame al telegram cuando entre un concierto sin ciudad y te lo corrijo ahí como una duda más"
    claude["changes"] = lambda ids: []
    ks = [add(con, t, [t], "Sala Rara", t) for t in ("Alfa", "Beta")]
    known = add(con, "Gama", ["Gama"], "Sala Fija", "g")
    con.execute("UPDATE events SET city='' WHERE key!=?", (known,))
    con.execute("UPDATE events SET city='Granada' WHERE key=?", (known,))
    for _ in range(2):
        review.run(con, log=lambda *a: None)
        (f,) = review.open_flags(con)
        assert f["key"] in ks and f["doubt"].startswith("No sabemos en qué ciudad es")
    review.fix(con, f["key"], "city", "Motril", "lo dice el owner")
    review.run(con, log=lambda *a: None)
    assert review.open_flags(con) == [] and {get(con, k, "city") for k in ks} == {"Motril"}


def test_the_same_doubt_is_not_raised_twice(con, claude):
    add(con, "Hazas", ["Hazas"], "Zentral", "a", "28 de noviembre: Dinamita")
    doubt = {"quote": "28 de noviembre: Dinamita", "why": "¿es ese día?"}
    claude["changes"] = lambda ids: [{"op": "flag", "id": ids["Hazas"], **doubt}]
    review.run(con, log=lambda *a: None)
    (f,) = review.open_flags(con)
    for asked in (True, False):  # asked to the owner, then settled
        review.settle(con, [f["id"]], asked=asked)
        con.execute("DELETE FROM reviewed")  # a source read again
        assert review.run(con, log=lambda *a: None)["flag"] == 0
    assert review.open_flags(con) == []
    doubt["quote"] = "cancelado"  # other words: another doubt
    con.execute("DELETE FROM reviewed")
    assert review.run(con, log=lambda *a: None)["flag"] == 1


def test_a_doubt_in_almost_the_same_words_is_not_raised_again(con, claude):
    k = add(con, "Pata Negra", ["Pata Negra"], "Berlín", "a", "Va x Pata Negra. Va por Pata Negra. 19:00 / 20:00 / 21:00")
    review.ensure_schema(con)
    con.execute("INSERT INTO review_log(at, key, op, quote, why, status) VALUES (0, ?, 'flag', 'Va x Pata Negra',"
                " 'Parece un homenaje: ¿es un tributo?', 'settled')", (k,))
    con.execute("INSERT INTO review_log(at, key, op, quote, why, status) VALUES (0, ?, 'flag', '19:00 / 20:00', '¿hora?', 'settled')", (k,))
    asked = lambda quote, why: review._asked_before(con, k, quote, why)
    assert asked("Va por Pata Negra", "¿qué es?") and asked("otra cosa", "Comprobar si es un tributo o versiones")
    assert not asked("19:00 / 21:00", "¿hora?") and not asked("cancelado", "¿se hace?")


def test_the_scenes_mentions_are_explored_first(con):
    from agenda import discover
    con.execute(discover.EDGES)
    for u, fit in (("cso", 3), ("big1", 2), ("big2", 2)):
        con.execute("INSERT INTO accounts(username, status, source, fit, country) VALUES (?, 'ok', 'mention', ?, 'ES')", (u, fit))
    for u, n, by in (("hermano_festival", 2, ("big1", "big2")), ("otro_cso", 1, ("cso",))):
        con.execute("INSERT INTO accounts(username, status, source, priority, mentions) VALUES (?, 'pending', 'mention', 3, ?)", (u, n))
        con.executemany("INSERT INTO edges VALUES (?, ?)", [(b, u) for b in by])
    assert [discover.next_pending(con)[0] for _ in range(2)] == ["otro_cso", "hermano_festival"]


def test_the_refresh_reads_the_scene_first_and_starves_nobody():
    from agenda.__main__ import by_turn
    due = [((2, -900), "sala"), ((1, -5), "gran_festival"), ((0, -1), "cso"), ((0, -2), "semilla"), ((2, -3), "otra")]
    assert [u for _, u in by_turn(due, 3)] == ["semilla", "cso", "sala", "gran_festival", "otra"]


def test_our_own_description_proves_nothing(con, claude):
    k = add(con, "Gibones", ["Gibones"], "Fun House", "a", "Los Gibones, viernes 18", description="Noche punk en FUN HOUSE, Zaragoza.")
    claude["changes"] = lambda ids: [{"op": "drop", "id": ids["Gibones"], "quote": "FUN HOUSE, Zaragoza", "why": "x"}]
    assert review.run(con, log=lambda *a: None)["refused"] == 1 and get(con, k, "fit") == 2


def test_a_title_that_was_the_bill_follows_it():
    row = lambda t, *a: {"title": t, "artists": json.dumps(a)}
    assert review._new_title(row("Martin Kohlstedt + Kohlstedt", "Martin Kohlstedt", "Kohlstedt"), ["Martin Kohlstedt"]) == "Martin Kohlstedt"
    assert review._new_title(row("Fest: A + B + Fest", "A", "B", "Fest"), ["A", "B"]) == "Fest: A + B"
    assert review._new_title(row("Mutual Trust", "Mutual Trust"), ["Rumbler", "Lowprofile"]) is None
    assert review._new_title(row("TANO!FEST: ZA! + NÖIA", "TANO!FEST: ZA!", "NÖIA"), ["ZA!", "NÖIA"]) == "TANO!FEST: ZA! + NÖIA"


def test_a_venue_judged_off_scene_that_hosts_scene_shows_is_still_read(con, monkeypatch):
    # owner, 2026-12-18: Kraanium at The Time (El Ejido), a venue at fit 0 for its tribute nights, was missed
    import time
    from agenda import __main__ as cli, events, ig, llm
    con.execute("INSERT INTO orgs(id, name, key, kind) VALUES (77, 'The Time', 'the time', 'venue')")
    con.execute("INSERT INTO accounts(username, status, kind, fit, country, org_id, last_fetched) VALUES"
                " ('thetime', 'ok', 'venue', 0, 'ES', 77, 0), ('copas', 'ok', 'venue', 0, 'ES', NULL, 0)")
    con.execute("INSERT INTO events(key, date, title, venue, fit, sources) VALUES ('2027-05-21|time|loncha', date('now', '+30 days'),"
                " 'Loncha', 'The Time', 3, '[]')")
    con.execute("INSERT INTO org_events(org_id, event_key, role) VALUES (77, '2027-05-21|time|loncha', 'venue')")
    for u in ("thetime", "copas"):
        con.execute("INSERT INTO posts(shortcode, username, caption, taken_at, extracted) VALUES (?,?,?,?,0)",
                    (u + "1", u, "KRAANIUM en directo", time.time()))
    asked = []
    monkeypatch.setattr(ig, "fetch_many", lambda users, personal: asked.extend(users) or [])
    cli.refresh(con, 10)
    assert asked == ["thetime"]
    seen = []
    monkeypatch.setattr(llm, "ask", lambda prompt, schema, **k: seen.append(prompt) or {"items": [], "events": [], "needs_poster": []})
    events.extract_ig(con)
    assert "thetime1" in seen[0] and "copas1" not in "".join(seen)


def test_a_weekday_that_does_not_match_the_date_is_a_doubt():
    # owner's link, 2026-12-22: a farewell of 28 November was on the agenda on 28 December
    assert review.weekday_clash("Mañana sábado 28.12.26 se despiden", "2026-12-28") == "sabado"
    assert review.weekday_clash("Lunes 28 de diciembre", "2026-12-28") is None
    assert review.weekday_clash("Sábado 26 y lunes 28", "2026-12-28") is None
    assert review.weekday_clash("El 28 en la sala", "2026-12-28") is None


def test_a_matter_of_fit_is_not_a_doubt_about_an_organisation():
    """2026-12-24: half of the directory's doubts were "mixes concerts with DJ nights", which misleads no reader."""
    from agenda import classify, orgs
    for prompt in (classify.PROMPT, orgs.PROMPT):
        assert "that is what fit is for" in prompt


def test_code_drops_doubts_that_are_about_fit_or_a_promoters_town():
    """2026-12-29: 184 doubts waiting, most of them what the prompt already said not to list."""
    from agenda.classify import doubt_of
    item = lambda kind, about: {"kind": kind, "doubt": "No sé…", "doubt_about": about}
    assert doubt_of(item("venue", "fit")) is None and doubt_of(item("venue", "none")) is None
    assert doubt_of(item("promoter", "place")) is None
    # owner, 2027-01-01: a town that fits, or a festival between two editions, mislead nobody
    assert doubt_of(item("venue", "deduced")) is None and doubt_of(item("festival", "edition")) is None
    assert doubt_of(item("venue", "place")) and doubt_of(item("promoter", "closed")) and doubt_of(item("festival", "identity"))
