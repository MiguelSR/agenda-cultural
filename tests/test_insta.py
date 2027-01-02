"""Recommending a show on Instagram (owner, 2026-12-19): both images from the database, published only on a yes."""
import json

import pytest
from PIL import Image

from agenda import insta


@pytest.fixture(autouse=True)
def _posters_on_disk(monkeypatch):
    """The fixture's poster is a file, which a real download refuses (test_net.py)."""
    import urllib.request
    from agenda import net
    real = net.urlopen
    monkeypatch.setattr(net, "urlopen", lambda req, timeout=60: (urllib.request.urlopen if getattr(req, "full_url", req).startswith("file:") else real)(req, timeout=timeout))


def show(con, tmp_path, artists=("Simón del Desierto", "Luciférnaga")):
    poster = tmp_path / "cartel.jpg"
    Image.new("RGB", (300, 400), (180, 140, 60)).save(poster)
    con.execute("INSERT INTO events (key, date, time, title, artists, venue, city, province, genres, tags, price, fit,"
                " image_url, sources) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                ("2099-01-16|juglar|simon", "2099-01-16", "21:00", " + ".join(artists), json.dumps(list(artists)),
                 "Sala Juglar", "Madrid", "Madrid", '["metal"]', '["doom", "stoner"]', "12 €", 3, poster.as_uri(), "[]"))
    for u, s in (("simon_del_desierto_doom", "pending"), ("casajuglar", "ok"), ("simonduson", "pending")):
        con.execute("INSERT INTO accounts (username, status) VALUES (?, ?)", (u, s))
    return "2099-01-16|juglar|simon"


def test_a_draft_fills_both_templates_from_the_show(con, tmp_path, monkeypatch):
    monkeypatch.setattr(insta, "DIR", tmp_path / "insta")
    monkeypatch.setattr(insta.posters, "expired", lambda u: False)
    d = insta.draft(con, show(con, tmp_path))
    for kind, h in (("story", 1920), ("post", 1350)):
        assert Image.open(d / f"{kind}.jpg").size == (1080, h)
    meta = json.loads((d / "meta.json").read_text())
    assert meta["genre"] == "Doom metal" and meta["band"] == "Simón del Desierto + Luciférnaga"
    assert meta["date_label"] == "Vie 16 ene" and meta["place"] == "Sala Juglar / Madrid"
    tagged = {t["username"] for t in meta["tags"]}
    assert tagged == {"simon_del_desierto_doom", "casajuglar"}  # not @simonduson
    assert "@simon_del_desierto_doom + Luciférnaga" in meta["caption"] and "📍 @casajuglar, Madrid" in meta["caption"]
    # the session corrects the accounts; the caption follows them
    insta.draft(con, "2099-01-16|juglar|simon", tags=["simon_del_desierto_doom", "lucifernaga_doom", "casajuglar"])
    meta = json.loads((d / "meta.json").read_text())
    assert [t["username"] for t in meta["tags"]] == ["simon_del_desierto_doom", "lucifernaga_doom", "casajuglar"]
    assert "@simon_del_desierto_doom + @lucifernaga_doom" in meta["caption"]
    # the owner's text opens the caption and stays on later drafts; the facts are written again
    insta.draft(con, "2099-01-16|juglar|simon", intro="Hoy recomendamos doom.")
    insta.draft(con, "2099-01-16|juglar|simon", genre_label="Doom")
    meta = json.loads((d / "meta.json").read_text())
    assert meta["caption"].startswith("Hoy recomendamos doom.\n\nDoom: @simon_del_desierto_doom")


def test_a_draft_made_before_the_town_was_known_gets_it(con, tmp_path, monkeypatch):
    # owner, 2027-01-01: Sala Fundición's image didn't say Logroño; a place written by hand stays
    monkeypatch.setattr(insta, "DIR", tmp_path / "insta")
    key = show(con, tmp_path)
    con.execute("UPDATE events SET city=''")
    place = lambda d: json.loads((d / "meta.json").read_text())["place"]
    assert place(insta.draft(con, key, later=True)) == "Sala Juglar"
    con.execute("UPDATE events SET city='Madrid'")
    assert place(insta.draft(con, key, later=True)) == "Sala Juglar / Madrid"
    assert place(insta.draft(con, key, place="Juglar, Lavapiés", later=True)) == "Juglar, Lavapiés"
    assert place(insta.draft(con, key, later=True)) == "Juglar, Lavapiés"


def test_a_handle_spells_a_band_with_letters_like_o_slash():
    assert insta._why("gascoiiigne", {"artists": ["Gascøiiigne"], "venue": "Ca Revolta"}) == "grupo: Gascøiiigne"


def test_every_band_is_named_on_the_image(tmp_path):
    """Owner, 2026-12-25: 'y 2 más' on the image was criticised."""
    from PIL import Image
    from playwright.sync_api import sync_playwright
    assert insta.bill(["ana_bel", "Cc", "Dd", "Ee", "Ff", "Gg"]) == "Ana Bel + Cc + Dd + Ee + Ff + Gg"
    Image.new("RGB", (600, 800), "red").save(tmp_path / "poster.jpg")
    names = [f"Banda Número {i}" for i in range(30)]
    insta.render(tmp_path, {"genre": "Punk", "band": insta.bill(names), "date_label": "Dom 27 dic", "place": "Sala / Oviedo"})

    def look(out):
        with sync_playwright() as p:
            b = p.chromium.launch()
            for kind, h in insta.SIZES.items():
                page = b.new_page(viewport={"width": 1080, "height": h})
                page.goto((tmp_path / f"{kind}.html").as_uri())
                page.wait_for_selector("body[data-ready]")
                out[kind] = page.evaluate("""() => { const r = q => document.querySelector(q).getBoundingClientRect();
                    return {text: document.querySelector(".band").textContent, url: r(".url").bottom, tag: r(".tag").top,
                            hole: r(".hole").height, band: r(".band").right,
                            wide: Math.max(...[...document.querySelectorAll(".band span")].map(e => e.getBoundingClientRect().right))} }""")
            b.close()
    import threading
    out = {}
    t = threading.Thread(target=look, args=(out,))
    t.start()
    t.join()
    for kind, bottom in (("story", 1790), ("post", 1300)):
        x = out[kind]
        assert x["text"] == " + ".join(names) and x["url"] < bottom and x["hole"] > 300 and x["wide"] <= x["band"] + 1


def test_a_draft_with_the_old_cut_bill_names_everybody():
    assert insta.CUT.search("Lukas + Macarrones + Bannanos y 3 más") and not insta.CUT.search("Uno más")


def test_publishing_both_once_with_collaborators(tmp_path, monkeypatch):
    monkeypatch.setattr(insta, "DIR", tmp_path)
    d = tmp_path / insta.slug("2099-01-16|juglar|simon")
    d.mkdir()
    (d / "meta.json").write_text(json.dumps({"caption": "Doom", "tags": [{"username": "a", "why": ""},
                                                                         {"username": "b", "why": ""}]}))
    sent = []
    monkeypatch.setattr(insta, "_upload", lambda path, name: f"https://x/{name}")
    monkeypatch.setattr(insta, "_publish_one", lambda p: sent.append(p) or {"permalink": "https://ig/" + str(len(sent))})
    insta.publish("2099-01-16|juglar|simon")
    post, story = sent
    assert json.loads(post["collaborators"]) == ["a", "b"] and post["caption"] == "Doom"
    assert story["media_type"] == "STORIES" and [t["username"] for t in json.loads(story["user_tags"])] == ["a", "b"]
    insta.publish("2099-01-16|juglar|simon")  # already done: nothing goes twice
    assert len(sent) == 2


def test_a_scheduled_story_goes_out_at_its_hour_once_and_tells_the_owner(tmp_path, monkeypatch):
    """owner, 2026-12-20: the post one day, the story days later, without opening a session"""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    monkeypatch.setattr(insta, "DIR", tmp_path)
    key = "2099-12-25|alpujarrako|pintao"
    d = tmp_path / insta.slug(key)
    d.mkdir()
    (d / "meta.json").write_text(json.dumps({"caption": "Fiesta", "band": "Pintao", "today": True, "tags": [{"username": "a", "why": ""}]}))
    store, sent, told = [], [], []
    monkeypatch.setattr(insta, "schedule_get", lambda: json.loads(json.dumps(store)))
    monkeypatch.setattr(insta, "schedule_put", lambda items: store.__setitem__(slice(None), items))
    monkeypatch.setattr(insta, "_upload", lambda path, name: f"https://x/{name}")
    monkeypatch.setattr(insta, "_publish_one", lambda p: sent.append(p) or {"permalink": "https://ig/1"})
    insta.schedule(key, {"post": "2099-12-21 12:00", "story": "2099-12-25 12:00"})
    assert [i["params"]["image_url"] for i in store] == ["https://x/2099-12-25-alpujarrako-pintao.jpg",
                                                         "https://x/2099-12-25-alpujarrako-pintao-story.jpg"]
    at = lambda s: datetime.strptime(s, "%Y-%m-%d %H:%M").replace(tzinfo=ZoneInfo("Europe/Madrid"))
    assert insta.due(at("2099-12-21 11:59"), told.append) == 0 and not sent
    assert insta.due(at("2099-12-21 12:07"), told.append) == 1 and sent[0]["caption"] == "Fiesta"
    assert insta.due(at("2099-12-22 12:07"), told.append) == 0  # not twice
    assert insta.due(at("2099-12-25 12:07"), told.append) == 1 and sent[1]["media_type"] == "STORIES"
    assert len(told) == 2 and "story de Pintao" in told[1]


def test_a_paused_story_waits_until_it_is_resumed(tmp_path, monkeypatch):
    """owner, 2026-12-25: a show that may have been cancelled: its story waits, without taking it off the list"""
    import threading
    import urllib.parse
    import urllib.request
    from datetime import datetime
    from agenda import insta_ui
    from http.server import HTTPServer
    from zoneinfo import ZoneInfo
    monkeypatch.setattr(insta, "DIR", tmp_path)
    monkeypatch.setattr(insta, "_upload", lambda path, name: name)
    sent, told = [], []
    monkeypatch.setattr(insta, "_publish_one", lambda p: sent.append(p) or {"permalink": "https://ig/1"})
    at = lambda s: datetime.strptime(s, "%Y-%m-%d %H:%M").replace(tzinfo=ZoneInfo("Europe/Madrid"))
    key = "2099-12-25|a|b"
    d = tmp_path / insta.slug(key)
    d.mkdir()
    (d / "meta.json").write_text(json.dumps({"caption": "", "band": "Pintao", "today": True, "tags": []}))
    insta.schedule(key, {"post": "2099-12-22 12:00", "story": "2099-12-25 12:00"})
    srv = HTTPServer(("127.0.0.1", 0), insta_ui._Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{srv.server_port}/pause", urllib.parse.urlencode(
            {"key": key, "kind": "story"}).encode()))
    finally:
        srv.shutdown()
    assert [bool(i.get("paused")) for i in insta.schedule_get()] == [False, True]  # only the story
    insta.schedule(key, {"story": "2099-12-25 11:00"})  # edited: still paused
    assert insta.due(at("2099-12-22 12:07"), told.append) == 1
    for h in ("12:07", "13:07", "23:30"):  # nor dropped as late; told once
        assert insta.due(at(f"2099-12-25 {h}"), told.append) == 0
    assert len(sent) == 1 and len(told) == 2 and "en pausa" in told[1]
    html = insta_ui.page(insta.schedule_get(), datetime(2099, 12, 25, 13))
    assert "Reanudar</button>" in html and "Pausar</button>" not in html and "en pausa" in html
    insta.resume(key, "story", at("2099-12-25 18:00"))
    assert insta.due(at("2099-12-25 18:07"), told.append) == 1 and len(sent) == 2


def test_a_paused_story_of_a_past_show_is_not_resumed(monkeypatch):
    from agenda import insta_ui
    from datetime import datetime
    from zoneinfo import ZoneInfo
    insta.schedule_put([{"key": "2099-12-25|a|b", "kind": "story", "at": "2099-12-25 12:00", "title": "P", "params": {}, "paused": True}])
    with pytest.raises(SystemExit):
        insta.resume("2099-12-25|a|b", "story", datetime(2099, 12, 26, 9, tzinfo=ZoneInfo("Europe/Madrid")))
    assert "Reanudar</button>" not in insta_ui.page(insta.schedule_get(), datetime(2099, 12, 26))


def test_pausing_while_something_else_is_published_is_kept(monkeypatch):
    from datetime import datetime
    from zoneinfo import ZoneInfo
    item = lambda k, at: {"key": k, "kind": "story", "at": at, "title": k, "params": {}}
    insta.schedule_put([item("2099-12-25|a|a", "2099-12-25 12:00"), item("2099-12-26|b|b", "2099-12-26 12:00")])
    monkeypatch.setattr(insta, "_publish_one", lambda p: insta.pause("2099-12-26|b|b", "story") or {"permalink": "https://ig/1"})
    insta.due(datetime(2099, 12, 25, 12, 7, tzinfo=ZoneInfo("Europe/Madrid")), lambda t: None)
    a, b = insta.schedule_get()
    assert a["done"] and b["paused"]


def test_a_story_missed_by_hours_is_not_published(tmp_path, monkeypatch):
    from datetime import datetime
    from zoneinfo import ZoneInfo
    store = [{"key": "k", "kind": "story", "at": "2099-12-25 12:00", "title": "Pintao", "params": {}}]
    sent, told = [], []
    monkeypatch.setattr(insta, "schedule_get", lambda: store)
    monkeypatch.setattr(insta, "schedule_put", lambda items: None)
    monkeypatch.setattr(insta, "_publish_one", lambda p: sent.append(p))
    insta.due(datetime(2099, 12, 26, 9, tzinfo=ZoneInfo("Europe/Madrid")), told.append)
    assert not sent and store[0]["dropped"] and "ya no la publico" in told[0]


def test_the_local_page_lists_what_is_scheduled_by_day():
    """owner, 2026-12-20: "prepárame una UI para que entre en local" to see the scheduled stories and posts"""
    from datetime import datetime
    from agenda import insta_ui
    items = [{"key": "k1", "kind": "story", "at": "2099-12-24 12:00", "title": "Pintao",
              "params": {"image_url": "https://x/s.jpg", "user_tags": json.dumps([{"username": "alpujarrakofest"}])}},
             {"key": "k2", "kind": "post", "at": "2099-12-21 12:00", "title": "Varonas", "done": "https://ig/p/1",
              "params": {"image_url": "https://x/p.jpg", "caption": "Punk & rock", "user_tags": "[]",
                         "collaborators": json.dumps(["varonaspower"])}}]
    html = insta_ui.page(items, datetime(2099, 12, 20))
    assert html.index("Lunes 21 de diciembre") < html.index("Jueves 24 de diciembre")
    assert "@alpujarrakofest" in html and "Punk &amp; rock" in html and "https://ig/p/1" in html
    assert html.count("Quitar de la lista") == 1  # only what is still pending
    old = insta_ui.page([{**items[1], "at": "2099-12-19 12:00"}, items[0]], datetime(2099, 12, 20))
    assert old.index("Jueves 24 de diciembre") < old.index("Días pasados (1)") < old.index("Sábado 19 de diciembre")


def test_the_local_page_finds_a_show_by_its_link_or_post_and_edits_its_draft(con, tmp_path, monkeypatch):
    """owner, 2026-12-20: the page is also where new recommendations are made, with the owner's text"""
    from agenda import insta_ui
    monkeypatch.setattr(insta, "DIR", tmp_path / "insta")
    monkeypatch.setattr(insta.posters, "expired", lambda u: False)
    monkeypatch.setattr(insta, "render", lambda d, meta: None)  # the images are another test's
    key = show(con, tmp_path)
    assert insta_ui.find_key(con, f"https://agendaunderground.es/e/{key.replace('|', '_')}") == key
    assert insta_ui.find_key(con, key) == key and insta_ui.find_key(con, "https://agendaunderground.es/e/nada") is None
    insta.draft(con, key, intro="Doom & amigos")
    page = insta_ui.draft_page(key)
    assert "Doom &amp; amigos" in page and "Programar" in page and f"/img/{insta.slug(key)}/story.jpg" in page


def test_grafana_counts_the_shows_recommended_by_style_province_and_town(con):
    """owner, 2026-12-20: "en el Grafana de producto quiero info de géneros que pongo en Instagram, ciudades…" """
    from agenda import metrics
    con.execute("INSERT INTO events(key, date, title, genres, province, city, fit, sources) VALUES"
                " ('k1', '2099-01-01', 'A', '[\"metal\"]', 'Granada', 'Motril', 2, '[]'),"
                " ('k2', '2099-01-02', 'B', '[\"punk\", \"rock\"]', 'Madrid', 'Madrid', 2, '[]')")
    items = [{"key": "k1", "kind": "post", "at": "2099-01-01 12:00", "done": "x"},
             {"key": "k1", "kind": "story", "at": "2099-01-01 17:00", "done": "y"},
             {"key": "k2", "kind": "story", "at": "2099-01-02 17:00"},
             {"key": "k3", "kind": "story", "at": "2099-01-02 17:00", "dropped": True}]
    ig = metrics.instagram(con, items)
    assert ig["ig_recommended"] == 2
    assert {x["name"]: x["shows"] for x in ig["ig_cities"]} == {"Motril": 1, "Madrid": 1}
    assert {x["name"] for x in ig["ig_styles"]} == {"Metal", "Punk / Hardcore", "Rock / Garage"}
    assert ig["per_day"]["2099-01-01"] == {"ig_posts": 1, "ig_stories": 1}


def test_editing_a_scheduled_show_changes_what_is_scheduled(monkeypatch, tmp_path):
    """owner, 2026-12-20: "quiero poder editar las publicaciones y stories programadas" """
    import threading
    import urllib.parse
    import urllib.request
    from http.server import HTTPServer
    from agenda import insta_ui
    insta.schedule_put([{"key": "k|x|y", "kind": "post", "at": "2099-12-21 12:00", "title": "Pintao", "params": {}},
                        {"key": "k|x|y", "kind": "story", "at": "2099-12-24 12:00", "title": "Pintao", "params": {}}])
    assert 'href="/draft?ev=k%7Cx%7Cy">Editar' in insta_ui.page(insta.schedule_get())
    calls = []
    monkeypatch.setattr(insta_ui, "_db", lambda: None)
    monkeypatch.setattr(insta_ui, "find_key", lambda con, s: s)
    monkeypatch.setattr(insta, "draft", lambda *a: calls.append(("draft", a[7])))
    monkeypatch.setattr(insta, "schedule", lambda key, when: calls.append(("schedule", dict(when))))
    monkeypatch.setattr(insta, "cancel", lambda key, kinds: calls.append(("cancel", kinds)))
    srv = HTTPServer(("127.0.0.1", 0), insta_ui._Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    post = lambda path, form: urllib.request.urlopen(urllib.request.Request(
        f"http://127.0.0.1:{srv.server_port}{path}", urllib.parse.urlencode(form).encode()))
    try:
        post("/draft", {"key": "k|x|y", "intro": "Otro texto", "tags": ""})
        assert calls[:2] == [("draft", "Otro texto"), ("schedule", {"post": "2099-12-21 12:00", "story": "2099-12-24 12:00"})]
        calls.clear()
        post("/schedule", {"key": "k|x|y", "post_at": "2099-12-22T10:00", "story_at": ""})  # the story taken off
        assert calls == [("cancel", ("story",)), ("schedule", {"post": "2099-12-22 10:00"})]
    finally:
        srv.shutdown()


def test_the_local_page_has_stats_of_what_was_recommended(con):
    """owner, 2026-12-20: "una sección stats… qué provincias y qué géneros he programado más, también qué salas" """
    from agenda import insta_ui
    con.execute("INSERT INTO events(key, date, title, genres, province, city, venue, fit, sources) VALUES"
                " ('k1', '2099-01-01', 'A', '[\"metal\"]', 'Granada', 'Granada', 'El Tren', 2, '[]'),"
                " ('k2', '2099-01-02', 'B', '[\"metal\"]', 'Granada', 'Granada', 'El Tren', 2, '[]')")
    items = [{"key": "k1", "kind": "post", "at": "2099-01-01 12:00", "done": "x"},
             {"key": "k2", "kind": "story", "at": "2099-01-02 17:00"}]
    page = insta_ui.stats_page(con, items)
    assert "<b>2</b> conciertos recomendados" in page
    assert '<span class="n">El Tren</span>' in page and page.count("<b>2</b></li>") == 4  # style, province, town, venue


def test_a_link_completes_a_show_without_data(con, monkeypatch):
    """owner, 2026-12-20: a show we list with little data ('Antinadal' at Urania, no poster) completed from a post"""
    from agenda import enrich, llm, review
    review.ensure_schema(con)
    con.execute("INSERT INTO events(key, date, time, title, artists, venue, city, province, genres, fit, sources) VALUES"
                " ('2099-12-26|urania|x', '2099-12-26', '22:00', 'ANTINADAL: ROBOT HUMANO', '[\"ROBOT HUMANO\"]',"
                " 'Sala Urania', 'Ferrol', 'A Coruña', '[\"otros\"]', 1, '[]')")
    con.execute("INSERT INTO posts(shortcode, username, caption, image_url, taken_at, extracted) VALUES"
                " ('ABC', 'sala.urania', 'Antinadal: Robot Humano + Europeos Pálidos. 15 €', '', 1, 1)")
    src = enrich.read(con, "https://www.instagram.com/p/ABC/?img_index=1")
    assert src["account"] == "sala.urania" and "Europeos" in src["text"]
    monkeypatch.setattr(llm, "ask", lambda *a, **k: {
        "same_show": True, "title": "Antinadal: Robot Humano + Europeos Pálidos", "artists": ["Robot Humano", "Europeos Pálidos"],
        "time": "", "price": "15 €", "description": "Noche de post-punk.", "styles": ["postpunk"], "subgenres": ["post-punk"]})
    fix = enrich.judge({"date": "2099-12-26"}, src)
    changed = enrich.apply(con, "2099-12-26|urania|x", fix, src)
    r = con.execute("SELECT * FROM events WHERE key='2099-12-26|urania|x'").fetchone()
    assert json.loads(r["artists"]) == ["Robot Humano", "Europeos Pálidos"] and r["price"] == "15 €"
    assert json.loads(r["genres"]) == ["postpunk"] and r["time"] == "22:00"  # what the source didn't say stays
    assert json.loads(r["sources"])[0]["url"] == "https://www.instagram.com/p/ABC/"
    assert {"artists", "price", "genres"} <= set(changed)
    assert con.execute("SELECT COUNT(*) FROM review_log WHERE key='2099-12-26|urania|x'").fetchone()[0] >= 2  # kept on rebuilds
    from agenda import ig  # a post we don't keep: read from its own page, whose account it says
    monkeypatch.setattr(ig, "fetch_post", lambda code: {"shortcode": code, "username": "robothumano", "caption": "",
                                                        "alt": "", "image_url": "https://x/p.jpg", "taken_at": 1, "mentions": []})
    assert enrich.read(con, "https://www.instagram.com/p/NOTKEPT/")["account"] == "robothumano"
    # one we keep whose picture link expired before we copied it is asked again (owner, 2026-12-30: Sigilo + Sacra)
    con.execute("INSERT INTO posts(shortcode, username, caption, image_url, taken_at, extracted) VALUES"
                " ('OLD', 'sala', 'x', 'https://scontent.cdninstagram.com/v/1_2_n.heic?oe=6B16EAAA', 1, 1)")
    monkeypatch.setattr("agenda.posters.expired", lambda url: "oe=6B16EAAA" in url)
    assert enrich.read(con, "https://www.instagram.com/p/OLD/")["image"] == "https://x/p.jpg"


def test_a_draft_can_be_discarded_with_what_was_scheduled(monkeypatch, tmp_path):
    """owner, 2026-12-20: "en la edición de un borrador no puedo descartarlo" """
    import threading
    import urllib.parse
    import urllib.request
    from http.server import HTTPServer
    from agenda import insta_ui
    monkeypatch.setattr(insta, "DIR", tmp_path / "insta")
    d = insta.DIR / insta.slug("k|x|y")
    d.mkdir(parents=True)
    (d / "meta.json").write_text(json.dumps({"key": "k|x|y", "band": "Pintao"}))
    insta.schedule_put([{"key": "k|x|y", "kind": "story", "at": "2099-12-24 12:00", "title": "Pintao", "params": {}}])
    assert "Descartar borrador" in insta_ui.draft_page("k|x|y")
    srv = HTTPServer(("127.0.0.1", 0), insta_ui._Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setattr(insta, "cancel", lambda key, kinds=("post", "story"): insta.schedule_put([]))
    try:
        urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{srv.server_port}/discard",
                                                      urllib.parse.urlencode({"key": "k|x|y"}).encode()))
    finally:
        srv.shutdown()
    assert not d.exists() and insta.schedule_get() == []


def test_the_owners_corrections_on_a_draft_reach_the_site(con, monkeypatch, tmp_path):
    """owner, 2026-12-20: "¿Agenda Cultural luego se nutre de estas correcciones de carteles y bandas?" — "¡claro!" """
    import threading
    import urllib.parse
    import urllib.request
    from http.server import HTTPServer
    from agenda import enrich, insta_ui
    assert enrich.from_draft("Doom metal", "Simón del Desierto + Luciférnaga") == {
        "styles": ["metal"], "subgenres": ["doom"], "artists": ["Simón del Desierto", "Luciférnaga"]}
    assert "artists" not in enrich.from_draft("", "A + B + C y 3 más")  # a cut bill isn't the bill
    con.execute("INSERT INTO accounts(username, status, priority) VALUES ('ya', 'pending', 1)")
    assert enrich.add_tags(con, ["@nueva_banda", "ya", "no vale!"]) == 1
    assert dict(con.execute("SELECT username, priority FROM accounts WHERE username IN ('nueva_banda', 'ya')").fetchall()) == {
        "nueva_banda": 4, "ya": 4}
    monkeypatch.setattr(insta, "DIR", tmp_path / "insta")
    d = insta.DIR / insta.slug("k|x|y")
    d.mkdir(parents=True)
    (d / "meta.json").write_text(json.dumps({"key": "k|x|y", "band": "simondeldesierto", "genre": "Otros",
                                             "tags": [{"username": "salajuglar", "why": ""}]}))
    monkeypatch.setattr(insta_ui, "_db", lambda: None)
    monkeypatch.setattr(insta_ui, "find_key", lambda con, s: s)
    monkeypatch.setattr(insta, "draft", lambda *a: None)
    sent = []
    monkeypatch.setattr(insta_ui, "fix_site", lambda *a: sent.append(a))
    srv = HTTPServer(("127.0.0.1", 0), insta_ui._Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{srv.server_port}/draft", urllib.parse.urlencode(
            {"key": "k|x|y", "band": "Simón del Desierto", "genre": "Doom metal", "tags": "salajuglar simondeldesierto"}).encode()))
    finally:
        srv.shutdown()
    import time
    time.sleep(0.2)
    key, fix, src, tags, why = sent[0]
    assert fix["artists"] == ["Simón del Desierto"] and fix["styles"] == ["metal"] and src is None
    assert tags == ["simondeldesierto"]


def test_a_page_without_a_preview_image_gives_its_largest_picture():
    """owner, 2026-12-20: 16 Toneladas' page for Guadalupe Plata has no og:image; its poster is a Next.js <img>"""
    from agenda import enrich
    page = ('<img alt="Logo" width="300" height="100" src="/logo.png">'
            '<img alt="GUADALUPE PLATA" width="3508" height="4961" src="/_next/image?url=https%3A%2F%2Fcdn.example%2Fev.jpg&amp;w=3840">'
            '<img alt="Miniatura del vídeo" width="1280" height="720" src="https://i.ytimg.com/vi/x/hq.jpg">')
    assert enrich.page_poster(page, "https://www.16toneladas.com/events/x") == "https://cdn.example/ev.jpg"


def test_a_post_of_the_owners_own_image_without_a_show(con, monkeypatch, tmp_path):
    """owner, 2026-12-20: "mételo a mano en lo programado… ahora edito yo el texto en la app" (a poster for 28 December)"""
    from PIL import Image
    from agenda import insta_ui, metrics
    monkeypatch.setattr(insta, "DIR", tmp_path / "insta")
    Image.new("RGB", (1024, 1536), (40, 30, 20)).save(tmp_path / "egg.jpg")
    key = "2026-12-28|libre|deathpenalty"
    drawn = []
    monkeypatch.setattr(insta, "render", lambda d, meta: drawn.append(dict(meta)))  # our usual frame
    d = insta.free_draft(key, tmp_path / "egg.jpg", "Witchfinder General", genre_label="Doom metal", place="Movistar Arena / Madrid")
    assert drawn[0]["band"] == "Witchfinder General" and drawn[0]["date_label"] == insta.short_date("2026-12-28")
    insta.draft(None, key, tags=["witchfinder"], text="", intro="Inocentes")  # no database needed
    assert len(drawn) == 2 and drawn[1]["genre"] == "Doom metal"
    m = json.loads((d / "meta.json").read_text())
    assert m["caption"] == "Inocentes" and m["tags"][0]["username"] == "witchfinder"
    assert insta_ui.find_key(con, key) == key
    page = insta_ui.draft_page(key)
    assert "Completar con un enlace" not in page and "Grupos en la imagen" in page and "Datos del pie" not in page
    got = metrics.instagram(con, [{"key": key, "kind": "post", "at": "2026-12-28 12:00", "done": True}])
    assert got["ig_recommended"] == 0 and got["per_day"]["2026-12-28"]["ig_posts"] == 1


def test_instagram_figures_ignore_accents(con):
    """owner, 2026-12-20: Valencia and València counted apart"""
    from agenda import metrics
    for k, city in (("a|x|1", "Valencia"), ("b|x|2", "València"), ("c|x|3", "Valencia")):
        con.execute("INSERT INTO events(key, date, title, city, province) VALUES (?, '2099-01-01', 't', ?, 'Valencia')", (k, city))
    got = metrics.instagram(con, [{"key": k, "kind": "post", "at": "2099-01-01 12:00"} for k in ("a|x|1", "b|x|2", "c|x|3")])
    assert got["ig_cities"] == [{"name": "Valencia", "name_en": "Valencia", "shows": 3}]


def test_a_new_draft_comes_with_the_usual_hours():
    # owner, 2026-12-21: post 3 days before at 12:00, story on the day at 12:00, filled in (not scheduled)
    from datetime import datetime
    from agenda import insta_ui
    now = datetime(2099, 12, 20, 9)
    assert insta_ui.default_times("2099-12-28|sala|x", now) == {"post": "2099-12-25 12:00", "story": "2099-12-28 12:00"}
    assert insta_ui.default_times("2099-12-22|sala|x", now) == {"story": "2099-12-22 12:00"}  # the post's hour is gone
    assert insta_ui.default_times("raro", now) == {}


def test_the_page_starts_again_with_new_code_only_when_it_is_safe(monkeypatch):
    # owner, 2026-12-22: started 3 minutes before the usual hours were added, it never showed them
    import threading
    import time as t
    from agenda import insta_ui
    monkeypatch.setattr(threading, "active_count", lambda: 1)
    changed = insta_ui._code()
    assert not insta_ui._stale(changed, t.time() + 60)            # nothing new
    assert insta_ui._stale(changed - 1, changed + 60)             # new code, settled
    assert not insta_ui._stale(changed - 1, changed + 1)          # still being written
    monkeypatch.setattr(threading, "active_count", lambda: 2)
    assert not insta_ui._stale(changed - 1, changed + 60)         # the site's record is being corrected


def test_who_signs_the_post_is_proposed(con):
    # owner, 2026-12-23: @colilla_records, still pending, signed the post; @doctrinapunk is the band, not the organiser;
    # @bar_mutante is the venue's old account; the poster's designer isn't tagged
    key = "2099-01-02|mutante|doctrinapunk"
    con.execute("INSERT INTO events (key, date, title, artists, venue, fit, sources) VALUES (?, '2099-01-02', 'x', '[]', 'Mutante', 3, ?)",
                (key, json.dumps([{"type": "ig", "url": "https://www.instagram.com/p/DhC/"}])))
    con.execute("INSERT INTO posts (shortcode, username, caption, alt, mentions) VALUES ('DhC', 'doctrinapunk', '',"
                " 'Photo by Colilla Records on December 17, 2026. May be an illustration of poster.', ?)",
                (json.dumps(["colilla_records", "doctrinapunk", "desarrollos.esmeralda", "mutante_sevilla", "ezequiel_barranco"]),))
    for u, st in (("colilla_records", "pending"), ("doctrinapunk", "ok"), ("desarrollos.esmeralda", "pending"),
                  ("esmeraldagrao", "ok"), ("mutante_sevilla", "ok"), ("bar_mutante", "ok"), ("ezequiel_barranco", "pending")):
        con.execute("INSERT INTO accounts (username, status) VALUES (?, ?)", (u, st))
    for i, name, kind, users in ((1, "Mutante", "venue", ["bar_mutante", "mutante_sevilla"]), (2, "Doctrinapunk", "promoter", ["doctrinapunk"])):
        con.execute("INSERT INTO orgs (id, key, name, kind, fit) VALUES (?,?,?,?,2)", (i, name, name, kind))
        con.execute("INSERT INTO org_events (org_id, event_key, role) VALUES (?,?,?)", (i, key, "venue" if i == 1 else "announcer"))
        for u in users:
            con.execute("INSERT INTO channels (org_id, type, value) VALUES (?, 'instagram', ?)", (i, u))
    ev = {"key": key, "artists": ["Doctrina", "Esmeralda"], "venue": "Mutante"}
    assert {t["username"]: t["why"] for t in insta.handles(con, ev)} == {
        "mutante_sevilla": "organización (venue)", "doctrinapunk": "grupo: Doctrina",
        "desarrollos.esmeralda": "grupo: Esmeralda", "colilla_records": "firma la publicación"}


def test_a_story_on_the_day_of_the_show_says_today(con, tmp_path, monkeypatch, page):
    # owner, 2026-12-25: "¡Hoy!" when the story goes out that very day; never on the post
    monkeypatch.setattr(insta, "DIR", tmp_path / "insta")
    monkeypatch.setattr(insta, "_upload", lambda path, name: name)
    monkeypatch.setattr(insta.posters, "expired", lambda u: False)
    key = show(con, tmp_path)
    day, d = key[:10], insta.DIR / insta.slug(key)
    insta.draft(con, key)
    on = lambda: 'data-on="1"' in (d / "story.html").read_text()
    assert on()                                              # the usual hour is that day's
    insta.schedule(key, {"story": "2099-01-01 12:00"})       # another day: made again without it
    assert day != "2099-01-01" and not on()
    insta.draft(con, key, intro="Otro texto")
    assert not on()
    insta.schedule(key, {"story": f"{day} 12:00"})
    assert on()
    for kind, seen in (("story", True), ("post", False)):
        page.goto((d / f"{kind}.html").as_uri())
        page.wait_for_selector("body[data-ready]")
        assert page.is_visible(".today") == seen


def test_the_owner_chooses_who_is_invited_as_a_collaborator(con, tmp_path, monkeypatch, page):
    # owner, 2026-12-25: some accounts invited, the others only tagged; before, always the first five
    import threading
    import urllib.request
    from http.server import HTTPServer
    from agenda import insta_ui
    monkeypatch.setattr(insta, "DIR", tmp_path / "insta")
    monkeypatch.setattr(insta, "render", lambda d, meta: None)
    monkeypatch.setattr(insta, "_upload", lambda path, name: name)
    monkeypatch.setattr(insta.posters, "expired", lambda u: False)
    monkeypatch.setattr(insta_ui, "_db", lambda: con)
    monkeypatch.setattr(insta_ui, "fix_site", lambda *a: None)
    key = show(con, tmp_path)
    who = ["uno", "dos", "tres", "cuatro", "cinco", "seis"]
    insta.draft(con, key, tags=who)
    meta = lambda: json.loads((insta.DIR / insta.slug(key) / "meta.json").read_text())
    params = lambda kind="post": insta._params(meta(), kind, insta.DIR / insta.slug(key), key)
    assert json.loads(params()["collaborators"]) == who[:5]              # nobody chose: as always
    insta.draft(con, key, tags=who, collab=["dos", "seis"])
    assert json.loads(params()["collaborators"]) == ["dos", "seis"]
    assert [t["username"] for t in json.loads(params()["user_tags"])] == who  # all tagged
    assert len(json.loads(params("story")["user_tags"])) == 6
    insta.draft(con, key, intro="Otro texto")
    assert insta.collaborators(meta()["tags"]) == ["dos", "seis"]        # the choice stays
    monkeypatch.setattr(insta, "schedule", lambda k, when: None)
    srv = HTTPServer(("127.0.0.1", 0), insta_ui._Handler)
    html = insta_ui.draft_page(key)
    form = lambda path, body: urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{srv.server_port}{path}", body.encode()))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        form("/schedule", f"key={key.replace('|', '%7C')}&post_at=2099-12-22T10:00&collab_sent=1&collab=tres")
    finally:
        srv.shutdown()
    assert insta.collaborators(meta()["tags"]) == ["tres"]               # changed and scheduled without saving first
    insta.draft(con, key, tags=who, collab=[])
    assert "collaborators" not in params()
    p = page
    p.set_content(html)
    on = lambda: p.eval_on_selector_all("#collab input:checked", "xs => xs.map(x => x.value)")
    assert on() == ["dos", "seis"]
    p.fill("#tags", " ".join(who + ["@siete"]))
    p.dispatch_event("#tags", "change")
    assert on() == ["dos", "seis", "siete"]
    p.check("#collab input[value=uno]")
    p.check("#collab input[value=tres]")
    assert p.is_disabled("#collab input[value=cuatro]") and "5 de 5" in p.inner_text("#collabN")
    p.uncheck("#collab input[value=uno]")
    assert not p.is_disabled("#collab input[value=cuatro]")


def test_a_jam_that_links_the_venues_site_is_not_the_organiser(con):
    # owner, 2026-12-25: @newclassics.jam, a Tuesday jam at 16 Toneladas, was tagged on Guadalupe Plata's post
    con.execute("INSERT INTO events (key, date, title, artists, venue, fit, sources) VALUES ('gp', '2099-01-02', 'x', '[]', '16 Toneladas', 3, '[]')")
    con.execute("INSERT INTO orgs (id, key, name, kind, fit) VALUES (1, '16toneladas', '16 TONELADAS', 'venue', 2)")
    con.execute("INSERT INTO org_events (org_id, event_key, role) VALUES (1, 'gp', 'venue')")
    for u, n in (("16toneladas_rockclub", "16 TONELADAS | ROCK CLUB"), ("newclassics.jam", "The New Classics")):
        con.execute("INSERT INTO accounts (username, full_name, status) VALUES (?, ?, 'ok')", (u, n))
        con.execute("INSERT INTO channels (org_id, type, value) VALUES (1, 'instagram', ?)", (u,))
    ev = {"key": "gp", "artists": ["Guadalupe Plata"], "venue": "16 Toneladas"}
    assert [t["username"] for t in insta.handles(con, ev)] == ["16toneladas_rockclub"]


def test_a_band_is_not_any_handle_with_its_letters_inside(con):
    # 2026-12-23: @elmolinosi for Liños and @djlukas for Lukas were on scheduled posts; the shows' posts named the right ones
    con.execute("INSERT INTO events (key, date, title, artists, venue, fit, sources) VALUES ('k', '2099-01-02', 'x', '[]', '', 3, ?)",
                (json.dumps([{"type": "ig", "url": "https://www.instagram.com/p/DhB/"}]),))
    con.execute("INSERT INTO posts (shortcode, username, caption, mentions) VALUES ('DhB', 'kuivi', '', ?)",
                (json.dumps(["linhos12inch", "altrkaos.endeavour", "lukas_punk3"]),))
    for u in ("elmolinosi", "djlukas", "carlossobera", "losbannanos"):
        con.execute("INSERT INTO accounts (username, status) VALUES (?, 'ok')", (u,))
    ev = {"key": "k", "artists": ["Liños", "Altrakaos", "Lukas", "Sober", "Bannanos"], "venue": ""}
    assert {t["username"]: t["why"] for t in insta.handles(con, ev)} == {
        "linhos12inch": "grupo: Liños", "altrkaos.endeavour": "grupo: Altrakaos", "lukas_punk3": "grupo: Lukas",
        "losbannanos": "grupo: Bannanos"}


def test_the_place_is_the_venue_not_the_other_one_that_organises():
    ev = {"artists": [], "title": "x", "date": "2099-12-30", "time": "20:00", "venue": "Sala Clamores", "city": "Madrid"}
    tags = [{"username": u, "why": "organización (venue)"} for u in ("clamoreslive", "gruta_77")]
    assert "📍 @clamoreslive, Madrid" in insta.caption(ev, "Punk", tags)


def test_figures_of_stories_every_hour_and_of_posts_once_a_day(con, monkeypatch):
    """owner, 2026-12-24: likes, reach, shares… of what we publish, in Grafana; a story's are gone after 24 h"""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from agenda import ig_stats, igapi
    monkeypatch.setattr(igapi, "_conf", lambda: {"ig_user": "me", "token": "t"})
    reach, asked = {"p1": 10, "s1": 5}, []

    def get(path, **k):
        asked.append(path)
        if path == "me":
            return {"followers_count": 20}
        if path == "me/stories":
            return {"data": [{"id": i, "permalink": f"https://ig/stories/us/{i}", "timestamp": "2099-12-24T09:00:00+0000"}
                             for i in ("s1", "s2")]}
        if path == "me/media":
            return {"data": [{"id": "p1", "permalink": "https://ig/p/AbC/", "timestamp": "2099-12-23T23:30:00+0000",
                              "like_count": 3, "comments_count": 0},
                             {"id": "old", "permalink": "https://ig/p/old/", "timestamp": "2099-10-01T10:00:00+0000"}]}
        i, what = path.split("/")
        if what == "collaborators":
            return {"data": [{"username": "a", "invite_status": "Accepted"}, {"username": "b", "invite_status": "Pending"}]}
        if i == "s2":
            raise igapi.ApiError(10, None, "Not enough viewers")
        return {"data": [{"name": "reach", "values": [{"value": reach[i]}]},
                         {"name": "total_interactions", "values": [{"value": 4}]}]}

    at = lambda h: datetime(2099, 12, 24, h, tzinfo=ZoneInfo("Europe/Madrid"))
    data = {"media": {}, "followers": {}}
    assert ig_stats.update(data, at(12), get) == 3 and "old/insights" not in asked
    reach.update(p1=99, s1=50)
    assert ig_stats.update(data, at(13), get) == 2  # the stories again, the post not until tomorrow
    assert data["media"]["s1"]["reach"] == 50 and data["media"]["p1"]["reach"] == 10
    assert data["followers"] == {"2099-12-24": 20} and '"a"' not in json.dumps(data)
    rows = ig_stats.rows(con, data, [{"key": "none", "kind": "post", "title": "Pintao", "done": "https://ig/p/AbC/"}])
    post = next(r for r in rows if r["kind"] == "Publicación")
    assert post["title"] == "Pintao" and post["day"] == "2099-12-24" and (post["invited"], post["accepted"]) == (2, 1)
    assert next(r for r in rows if r["reach"] is None)["kind"] == "Story"


def test_a_failed_download_never_empties_the_kept_figures(monkeypatch):
    """a story's figures can't be read again: saving over a history we couldn't read would lose them"""
    import importlib
    import subprocess
    import types
    from agenda import ig_stats
    real = importlib.reload(ig_stats)  # conftest's stand-in out
    monkeypatch.setattr(real, "save", lambda d: pytest.fail("saved"))
    for fails in ("view", "download"):
        monkeypatch.setattr(subprocess, "run", lambda a, **k: types.SimpleNamespace(
            returncode=int(fails in a), stdout="insights.json\n", stderr="HTTP 502"))
        with pytest.raises(RuntimeError):
            real.run()


def test_a_promoter_given_by_hand_is_named_in_the_caption(con, tmp_path, monkeypatch):
    # owner, 2026-12-27: @ferrorrecords was tagged and collaborator, but the text didn't say it organised the festival
    monkeypatch.setattr(insta, "DIR", tmp_path / "insta")
    monkeypatch.setattr(insta, "render", lambda d, m: None)
    key = show(con, tmp_path)
    con.execute("INSERT INTO accounts (username, status, kind) VALUES ('ferrorrecords', 'ok', 'promoter'), ('unaradio', 'ok', 'media')")
    d = insta.draft(con, key, tags=["ferrorrecords", "unaradio", "simon_del_desierto_doom"])
    text = json.loads((d / "meta.json").read_text())["caption"]
    assert "Organiza @ferrorrecords\n@unaradio\n" in text and text.count("simon_del_desierto_doom") == 1


def test_every_account_added_by_hand_is_in_the_caption(con, tmp_path, monkeypatch):
    # owner, 2026-12-27: added Roger & Bernard's two accounts and the text stayed the same
    ev = {"title": "Roger & Bernard", "artists": ["Roger & Bernard"], "venue": "La Conservera", "city": "Lugo",
          "date": "2027-01-03", "time": "14:00", "price": "gratis"}
    tags = [{"username": u, "why": insta._why(u, ev)} for u in ("rogerdeflormusic", "bernardtaylormusic", "una.foto")]
    text = insta.caption(ev, "Folk", tags)
    assert "Folk: Roger & Bernard (@rogerdeflormusic, @bernardtaylormusic)\n" in text and "\n@una.foto\n" in text
    # not twice when the owner's own words name them; a longer handle is another account
    text = insta.caption(ev, "Folk", tags, "Con @rogerdeflormusic, @una.foto. y @bernardtaylormusic2")
    assert "Roger & Bernard (@bernardtaylormusic)\n" in text and "una.foto" not in text


def test_a_corrected_show_corrects_its_draft(con, tmp_path, monkeypatch):
    # owner, 2026-12-27: Martell Rovellat, a promoter, was still the band on the draft after the show was corrected
    from agenda import insta_ui
    monkeypatch.setattr(insta, "DIR", tmp_path / "insta")
    monkeypatch.setattr(insta, "render", lambda d, m: None)
    monkeypatch.setattr(insta_ui, "_db", lambda: con)
    monkeypatch.setattr(insta_ui, "pending", lambda key: {})
    key = show(con, tmp_path)
    band = lambda: insta_ui._meta(key)["band"]
    insta.draft(con, key)
    before = band()
    assert "La ficha de la web ha cambiado" not in insta_ui.draft_page(key)
    con.execute("UPDATE events SET artists='[\"Mothgruth\", \"Presión\"]' WHERE key=?", (key,))
    assert "ahora tocan Mothgruth + Presión" in insta_ui.draft_page(key)
    insta.draft(con, key, band=before)  # the page sends the field as it was
    assert band() == "Mothgruth + Presión" and "La ficha de la web ha cambiado" not in insta_ui.draft_page(key)
    insta.draft(con, key, band="Mothgruth y amigos")  # by hand: kept whatever the record says
    con.execute("UPDATE events SET artists='[\"Otro\"]' WHERE key=?", (key,))
    insta.draft(con, key)
    assert band() == "Mothgruth y amigos"


def _copy(f, title):
    import sqlite3
    f.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(f)
    c.execute("CREATE TABLE t(x)")
    c.execute("INSERT INTO t VALUES(?)", (title,))
    c.commit()
    c.close()
    return f


def test_the_page_never_waits_for_a_newer_database(tmp_path, monkeypatch):
    """owner, 2026-12-30: "cuando hago click a un enlace es muyyyy lento": 15 s every half an hour, downloading it again"""
    import os
    import threading
    import time
    from agenda import config, home, insta_ui
    monkeypatch.setattr(config, "DATA", tmp_path)
    monkeypatch.setattr(insta_ui, "_con", {"at": 0.0, "con": None, "file": None, "stamp": "", "next": None, "thread": None})
    stamp, go, n = ["uno"], threading.Event(), []
    go.set()

    def download():
        go.wait(10)
        n.append(1)
        return _copy(tmp_path / f"copia{len(n)}" / "agenda.db", f"publicada {len(n)}")
    monkeypatch.setattr(home, "published_stamp", lambda: stamp[0])
    monkeypatch.setattr(home, "published_file", download)
    x = lambda **k: insta_ui._db(**k).execute("SELECT x FROM t").fetchone()[0]
    assert x() == "publicada 1"  # the first time there is nothing else to show
    go.clear()
    stamp[0], insta_ui._con["looked"] = "dos", 0
    assert x() == "publicada 1"  # the other one is on its way: this click doesn't wait
    go.set()
    insta_ui._con["thread"].join()
    assert x() == "publicada 2" and not (tmp_path / "copia1").exists()
    assert x(fresh=True) == "publicada 2" and len(n) == 2  # the same one isn't downloaded again
    # this Mac has just published: its own copy at once, without a download (owner, 2026-12-27)
    _copy(tmp_path / "agenda.db", "la del Mac")
    (tmp_path / "pulled.txt").write_text("tres")
    os.utime(tmp_path / "pulled.txt", (time.time() + 1,) * 2)
    assert x() == "la del Mac" and len(n) == 2 and (tmp_path / "agenda.db").exists()


def test_a_correction_cut_half_way_is_taken_up_again(monkeypatch, tmp_path):
    # Cremita Jam (owner, 2026-12-27): the new poster went out on Instagram and never reached the site
    from agenda import insta, insta_ui
    monkeypatch.setattr(insta, "DIR", tmp_path)
    for name, st in {"a": {"state": "running", "job": {"fix": {"price": "15 €"}, "src": None, "tags": [], "why": "w"}},
                     "b": {"state": "running"}, "c": {"state": "done"}}.items():
        d = tmp_path / insta.slug(f"2027-01-01|x|{name}")
        d.mkdir()
        (d / "meta.json").write_text(json.dumps({"key": f"2027-01-01|x|{name}"}))
        (d / "site.json").write_text(json.dumps(st))
    ran = []

    def fake(key, *job):
        ran.append((key, *job))
        insta_ui._set_site(key, state="error" if len(ran) == 1 else "done", text="")
    monkeypatch.setattr(insta_ui, "fix_site", fake)
    monkeypatch.setattr(insta_ui.time, "sleep", lambda s: None)
    monkeypatch.setattr(insta_ui.threading, "Thread", lambda target, args, daemon: type("T", (), {"start": lambda self: target(*args)})())
    assert insta_ui.resume() == ["2027-01-01|x|a"]
    assert ran == [("2027-01-01|x|a", {"price": "15 €"}, None, [], "w")] * 2  # refused once, tried again
    assert insta_ui._site_state("2027-01-01|x|a")["state"] == "done"
    assert insta_ui._site_state("2027-01-01|x|b")["state"] == "error"  # told, not "Publicando…" for ever


def test_an_account_meta_refuses_does_not_stop_the_post(monkeypatch):
    """Owner, 2026-12-29: 'User not visible' for a private DJ and a band that can't be invited; nothing was published."""
    import json
    from agenda import igapi, insta
    monkeypatch.setattr(igapi, "_conf", lambda: {"ig_user": "me", "token": "t", "version": "v"})
    sent, published = {}, []

    def graph(path, data=None):
        if path == "me/media":
            tags = [t["username"] for t in json.loads(data.get("user_tags", "[]"))]
            if "privada" in tags:
                raise SystemExit("Meta: Invalid user id")
            if "sin_invitar" in json.loads(data.get("collaborators", "[]")):
                raise SystemExit("Meta: User not visible")
            sent[str(len(sent))] = data
            return {"id": str(len(sent) - 1)}
        if path == "me/media_publish":
            published.append(sent[data["creation_id"]])
            return {"id": "p"}
        return {"permalink": "https://instagram.com/p/x", "status_code": "FINISHED"}
    monkeypatch.setattr(insta, "_graph", graph)
    tags = [{"username": u, "x": .5, "y": .5} for u in ("sala", "sin_invitar", "privada")]
    r = insta._publish_one({"image_url": "i", "caption": "c", "user_tags": json.dumps(tags),
                            "collaborators": json.dumps(["sala", "sin_invitar", "privada"])})
    assert len(published) == 1 and published[0]["caption"] == "c"
    assert [t["username"] for t in json.loads(published[0]["user_tags"])] == ["sala", "sin_invitar"]
    assert json.loads(published[0]["collaborators"]) == ["sala"]
    assert r["refused"] == {"tags": ["privada"], "collaborators": ["sin_invitar"]}
    assert "@privada" in insta._refused_text(r) and "@sin_invitar" in insta._refused_text(r)


def test_a_new_draft_opens_before_its_images_are_made(con, tmp_path, monkeypatch, page):
    """owner, 2026-12-30: "que no me bloquee el proceso, si no q la imagen se vaya generando en background", and nothing can be
    scheduled until they are there; the link that completes a show, minutes sometimes, neither stops the page"""
    import threading
    from http.server import HTTPServer
    import pytest
    from agenda import enrich, home, insta_ui
    monkeypatch.setattr(insta, "DIR", tmp_path / "insta")
    monkeypatch.setattr(insta.posters, "expired", lambda u: False)
    key = show(con, tmp_path)
    con.commit()
    file = con.execute("PRAGMA database_list").fetchone()[2]
    monkeypatch.setattr(insta_ui, "_db", lambda fresh=False: home.open_copy(file))  # one per thread
    monkeypatch.setattr(insta_ui, "find_key", lambda c, s: s)
    go = threading.Event()

    def render(d, meta):
        go.wait(20)
        for k in ("post", "story"):
            (d / f"{k}.jpg").write_bytes((d / "poster.jpg").read_bytes())
    monkeypatch.setattr(insta, "render", render)
    srv = HTTPServer(("127.0.0.1", 0), insta_ui._Handler)
    url = f"http://127.0.0.1:{srv.server_port}"
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        page.goto(f"{url}/draft?ev={key.replace('|', '%7C')}")
        assert "Generando las imágenes" in page.inner_text("#busy")
        assert page.locator("form.edit button:not([disabled])").count() == 0
        page.fill("#intro", "Mi texto")
        with pytest.raises(SystemExit, match="haciendo"):
            insta.schedule(key, {"post": "2099-12-21 12:00"})
        go.set()
        page.wait_for_selector("#busy", state="detached")
        assert page.input_value("#intro") == "Mi texto"  # what was typed meanwhile stays
        page.wait_for_function("[...document.querySelectorAll('.imgs img')].every(i => i.naturalWidth > 0 && !i.hidden)")
        assert page.locator("form.edit button[disabled]").count() == 0
        assert "making" not in insta_ui._meta(key)
        # the link: read in a thread; what fails is told there
        go2 = threading.Event()
        monkeypatch.setattr(enrich, "read", lambda *a: go2.wait(20) and (_ for _ in ()).throw(RuntimeError("no carga")))
        monkeypatch.setitem(insta_ui._con, "file", file)
        page.fill("#link", "https://sala.test/x")
        page.click('form[action="/enrich"] button')
        assert "Leyendo el enlace" in page.inner_text("#busy")
        go2.set()
        page.wait_for_selector("#busy.err")
    finally:
        go.set()
        srv.shutdown()


def test_the_schedule_shown_on_a_draft_is_not_waited_for(monkeypatch):
    """owner, 2026-12-30: opening a draft waited a second for GitHub; after a change it is read before showing it"""
    import threading
    import time
    from agenda import insta_ui
    go, said = threading.Event(), [["viejo"]]
    monkeypatch.setattr(insta_ui, "_sched", {"at": 0.0, "items": []})
    monkeypatch.setattr(insta, "schedule_get", lambda: go.wait(10) and said[0])
    go.set()
    assert insta_ui._scheduled() == ["viejo"]
    go.clear()
    insta_ui._sched["at"], said[0] = time.time() - 100, ["nuevo"]
    assert insta_ui._scheduled() == ["viejo"]
    go.set()
    for _ in range(100):
        if insta_ui._scheduled() == ["nuevo"]:
            break
        time.sleep(0.02)
    assert insta_ui._scheduled() == ["nuevo"]
    insta_ui._sched["at"], said[0] = 0, ["cambiado"]
    assert insta_ui._scheduled() == ["cambiado"]


def test_the_page_says_which_posts_lack_the_owners_words():
    """owner, 2026-12-30: "un aviso visual… para q yo vea cuando falta escribir el texto de algunas de las programadas" """
    from datetime import datetime
    from agenda import insta_ui
    ev = {"artists": ["Willy Tornado"], "title": "", "date": "2027-04-09", "time": "21:00", "venue": "New Fizz", "city": "Valladolid"}
    facts = insta.caption(ev, "Rock", [])
    it = lambda key, title, at, cap, kind="post", **k: {"key": key, "kind": kind, "at": at, "title": title,
                                                        "params": {"caption": cap} if kind == "post" else {}, **k}
    items = [it("2027-04-09|newfizz|w", "Willy Tornado", "2027-04-06 12:00", facts),
             it("2027-04-09|newfizz|w", "Willy Tornado", "2027-04-09 12:00", "", "story"),
             it("2027-01-04|rambleta|l", "LCDD", "2027-01-01 12:00", "Vivir en un pueblo tiene lo suyo.\n\n" + facts),
             it("2026-12-29|x|y", "Los Bengala", "2026-12-27 12:00", facts, done="https://x/"),
             it("2027-01-03|libre|z", "Una mía", "2026-12-31 12:00", "")]
    assert [insta_ui.no_words(i) for i in items] == [True, False, False, False, True]
    h = insta_ui.page(items, datetime(2026, 12, 30, 20, 0))
    assert h.count("Falta tu texto") == 2 and h.count("#intro") == 2  # on the cards themselves, nothing at the top (owner)
    assert h.index("Falta tu texto") > h.index('class="new"')
    assert "Falta tu texto" not in insta_ui.page(items[1:4], datetime(2026, 12, 30, 20, 0))
