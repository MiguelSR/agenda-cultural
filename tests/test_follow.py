"""Following a search on Telegram (agenda/follow.py; owner, 2026-12-18)."""
import datetime as dt
import json
import re

import pytest

from agenda import follow
from agenda.config import PROVINCES, ROOT, STYLES
from tests import fixture as F
from tests.test_web import home

BOT = """Object.defineProperty(window, 'AGENDA', {configurable: true,
  set(v) { v.bot = 'agendatestbot'; this._a = v; }, get() { return this._a; }});"""
NOBOT = BOT.replace("v.bot = 'agendatestbot'", "delete v.bot")


REAL_AWAKE = follow.awake


@pytest.fixture(autouse=True)
def _daytime(monkeypatch):
    """The sends below are tried at whatever hour the tests run."""
    monkeypatch.setattr(follow, "awake", lambda now=None: True)


def test_a_search_goes_into_the_bot_link_and_back():
    code = follow.encode(["Granada", "Almería"], ["punk", "metal"], "Kraanium  Ñu-Pórtico")
    assert len(code) <= 64 and follow.CODE_RE.match(code)
    f = follow.decode(code)
    assert f == {"p": {"Granada", "Almería"}, "s": {"punk", "metal"}, "q": "kraanium nu portico"}
    assert follow.label(f) == "«kraanium nu portico», Metal, Punk / Hardcore en Almería y Granada"
    assert follow.encode() == "t" and follow.label(follow.decode("t")) == "todos los conciertos en toda España"
    assert follow.decode("x1") is None and follow.decode("p~") is None and follow.decode("p" + "Z") is None
    # the lists are in the codes given out: new provinces or styles only at the end
    assert list(PROVINCES)[:3] == ["A Coruña", "Álava", "Albacete"] and list(STYLES)[:2] == ["metal", "punk"]


def test_matches_province_style_and_words():
    e = {"p": "Almería", "g": {"metal"}, "h": " kraanium stercore the time club el ejido "}
    assert follow.matches(e, follow.decode(follow.encode(["Almería"], ["metal"], "kraanium")))
    assert follow.matches(e, follow.decode(follow.encode(q="time club")))
    assert not follow.matches(e, follow.decode(follow.encode(["Granada"])))
    assert not follow.matches(e, follow.decode(follow.encode(styles=["punk"])))
    assert not follow.matches(e, follow.decode(follow.encode(q="raanium")))  # words start where words start


def test_each_search_gets_only_its_new_shows_once(con, monkeypatch):
    import datetime as dt
    F.load(con)
    y = (dt.datetime.now(dt.timezone.utc).date() - dt.timedelta(days=1)).isoformat()
    con.execute("UPDATE events SET born='2000-01-01', born_at=NULL")
    con.execute("UPDATE events SET born=? WHERE key=?", (y, F.AVULSED))
    gr = follow.encode(["Granada"])
    subs = [{"chat_id": 1, "code": gr, "upto": "2000-01-02"}, {"chat_id": 2, "code": follow.encode(["Ceuta"]), "upto": "2000-01-02"},
            {"chat_id": 3, "code": gr, "upto": y}, {"chat_id": 4, "code": "t", "upto": None}, {"chat_id": 5, "code": gr, "upto": "2000-01-02"}]
    posted, msgs = [], []
    monkeypatch.setenv("FOLLOW_URL", "https://w.test"), monkeypatch.setenv("FOLLOW_KEY", "k"), monkeypatch.setenv("FOLLOW_BOT_TOKEN", "t")
    monkeypatch.setattr(follow, "_req", lambda url, data=None, key=None, **k: subs if url.endswith("/subs") else posted.append(data))
    monkeypatch.setattr(follow, "tg_send", lambda tok, chat, text: msgs.append((chat, text)) or ("gone" if chat == 5 else "ok"))
    monkeypatch.setattr(follow.time, "sleep", lambda s: None)
    follow.send(con, log=lambda *a: None)
    by = dict(msgs)
    assert set(by) == {1, 4, 5}  # Ceuta has nothing new; chat 3 had it already
    assert "Avulsed" in by[1] and f"e/{F.eid(F.AVULSED)}" in by[1] and "Granada" in by[1] and "/baja" in by[1]
    assert "Para empezar" in by[4]  # a new follower gets what there is
    assert "A partir de ahora" in by[4] and "A partir de ahora" not in by[1]
    done = {d["chat_id"]: d["upto"] for d in posted[-1]["done"]}
    assert set(done) == {1, 2, 3, 4} and posted[-1]["gone"] == [5]
    assert all(u.startswith(dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT")) for u in done.values())  # this moment


def test_a_show_found_in_today_s_run_goes_in_today_s_send(con, monkeypatch):
    """owner, 2026-12-21: the 9:00 send went before the day's update; now it goes right after it, with all it found"""
    import datetime as dt
    from agenda.db import stamp
    F.load(con)
    before = stamp(dt.datetime.now().timestamp() - 3600)
    con.execute("UPDATE events SET born='2000-01-01', born_at='2000-01-01T00:00:00'")
    con.execute("UPDATE events SET born=?, born_at=? WHERE key=?", (dt.date.today().isoformat(), stamp(), F.AVULSED))
    got = follow.shows(con, before, stamp())
    assert [x["k"] for x in got] == [F.AVULSED.replace("|", "_")]
    assert follow.shows(con, stamp(dt.datetime.now().timestamp() + 1), stamp(dt.datetime.now().timestamp() + 2)) == []


def test_the_agenda_links_its_search_to_the_bot(site, page):
    page.add_init_script(BOT)
    p = home(page, site[0], "?prov=granada&estilo=metal&q=Avulsed")
    a = p.locator("#follow")
    assert a.is_visible() and "Telegram" in a.inner_text()
    assert a.get_attribute("href") == "https://t.me/agendatestbot?start=" + follow.encode(["Granada"], ["metal"], "Avulsed")
    p.click("#styleBtn"), p.click('#styleList li[data-s="metal"]')
    assert a.get_attribute("href").endswith("?start=" + follow.encode(["Granada"], q="avulsed"))
    p.fill("#q", "/\\bavulsed\\b/")  # a regular expression can't be followed: the bot matches words
    p.wait_for_function("document.getElementById('follow').hidden")


def test_no_bot_no_button_and_the_about_page_says_what_is_kept(site, desktop):
    desktop.add_init_script(NOBOT)
    p = home(desktop, site[0])
    assert p.locator("#follow").is_hidden()
    p.goto(site[0] + "#acerca")
    p.reload()
    assert "Telegram" not in p.locator("#aboutText").inner_text()
    p = desktop.context.new_page()
    p.add_init_script(BOT)
    home(p, site[0], "#acerca")
    text = p.locator("#aboutText").inner_text()
    assert "@agendatestbot" in text and "/baja" in text and "número de tu chat" in text
    assert json.loads((site[1] / "seguir.json").read_text())["p"][:1] == ["A Coruña"]


def test_a_search_followed_by_many_is_made_once(con, monkeypatch):
    # owner, 2026-12-18: "si hay 1000 suscritos a «granada punk», no lo calculemos 1000 veces"
    F.load(con)
    con.execute("UPDATE events SET born=date('now', '-1 day')")
    gr, ce = follow.encode(["Granada"]), follow.encode(["Ceuta"])
    subs = [{"chat_id": i, "code": gr if i % 2 else ce, "upto": "2000-01-01"} for i in range(1000)]
    made, read, sent = [], [], []
    real_message, real_shows = follow.message, follow.shows
    monkeypatch.setattr(follow, "message", lambda *a: made.append(1) or real_message(*a))
    monkeypatch.setattr(follow, "shows", lambda *a: read.append(1) or real_shows(*a))
    monkeypatch.setenv("FOLLOW_URL", "https://w.test"), monkeypatch.setenv("FOLLOW_KEY", "k"), monkeypatch.setenv("FOLLOW_BOT_TOKEN", "t")
    monkeypatch.setattr(follow, "_req", lambda url, data=None, key=None, **k: subs if url.endswith("/subs") else None)
    monkeypatch.setattr(follow, "tg_send", lambda tok, chat, text: sent.append(text) or "ok")
    monkeypatch.setattr(follow.time, "sleep", lambda s: None)
    follow.send(con, log=lambda *a: None)
    assert len(sent) == 500 and len(set(sent)) == 1  # Granada's 500 followers; Ceuta has nothing
    assert len(made) == 1 and len(read) == 1


def test_the_metrics_count_followers_and_searches(tmp_path, monkeypatch):
    from agenda import metrics
    monkeypatch.setattr(metrics, "FILE", tmp_path / "m.db")
    monkeypatch.setattr(follow, "stats", lambda: {"users": 7, "searches": 3})
    from tests.conftest import fresh_db
    con = fresh_db(tmp_path / "a.db")
    metrics.snapshot(con)
    with metrics._open() as m:
        got = dict(m.execute("SELECT name, value FROM daily WHERE name LIKE 'tg_%'").fetchall())
    assert got == {"tg_users": 7, "tg_searches": 3}


def test_the_bot_sends_the_next_7_days_at_once(site):
    # owner, 2026-12-18: "cuando te suscribas… un primer mensaje con los eventos de los próximos 7 días"
    import shutil
    import subprocess
    import pytest
    if not shutil.which("node"):
        pytest.skip("node")
    from agenda.config import ROOT
    gr = follow.encode(["Granada"])
    out = subprocess.run(["node", str(ROOT / "tests" / "bot_harness.mjs"), str(site[1]), f"/start {gr}", f"/start {gr}",
                          "/lista", "/baja"], capture_output=True, text=True, check=True).stdout
    got = json.loads(out)
    texts = [m["text"] for m in got["sent"]]
    assert "Hecho" in texts[0] and "Granada" in texts[0] and "número de este chat" in texts[0]
    assert texts[1].startswith("<b>Para empezar: los próximos 7 días</b>") and got["sent"][1]["parse_mode"] == "HTML"
    assert f"e/{F.eid(F.AVULSED)}" in texts[1] and "?prov=granada" in texts[1]
    assert "próximos 7 días" in texts[0] and "\n<u>" in texts[1] and texts[1].split("\n<u>")[1][0].isupper()
    assert texts[1].endswith("\n\nA partir de ahora, te mandaré las novedades una vez al día.")
    assert "Ya seguías" in texts[2] and "1. todos los conciertos en Granada" in texts[3]
    assert "Borrado" in texts[4] and got["rows"] == []
    assert got["counts"] == {"welcome": 1}  # for the metrics: one welcome, the repeated /start sends none


def test_the_agenda_link_uses_the_page_slugs():
    assert follow.agenda_link(follow.decode(follow.encode(["Bizkaia", "A Coruña"], ["punk"], "Ñu"))) == \
        "https://agendaunderground.es/?prov=a-coruna,bizkaia&estilo=punk&q=nu"


def test_one_search_can_have_several_provinces(site):
    # owner, 2026-12-18: "piensa q puedes suscribirte a varias provincias"
    import shutil
    import subprocess
    import pytest
    if not shutil.which("node"):
        pytest.skip("node")
    from agenda.config import ROOT
    code = follow.encode(["Málaga", "Granada", "Almería"], ["metal"])
    got = json.loads(subprocess.run(["node", str(ROOT / "tests" / "bot_harness.mjs"), str(site[1]), f"/start {code}"],
                                    capture_output=True, text=True, check=True).stdout)
    assert "Metal en Almería, Granada y Málaga" in got["sent"][0]["text"]
    week = got["sent"][1]["text"]
    assert f"e/{F.eid(F.AVULSED)}" in week and "prov=almeria,granada,malaga" in week and "estilo=metal" in week


def test_python_and_the_worker_write_the_same_message(site):
    # one layout in two languages (follow.message, bot/worker.js): grouped by province and day, styles in bold
    import shutil
    import subprocess
    import pytest
    if not shutil.which("node"):
        pytest.skip("node")
    from agenda.config import ROOT
    week = json.loads((site[1] / "seguir-7d.json").read_text())
    for code in (follow.encode(["Granada", "Madrid"]), follow.encode(styles=["metal"]), "t", follow.encode(["Ceuta"])):
        f = follow.decode(code)
        evs = [x for x in ({**w, "g": set(w["g"])} for w in week) if follow.matches(x, f)]
        mine = follow.message([f], evs, True)
        got = json.loads(subprocess.run(["node", str(ROOT / "tests" / "bot_harness.mjs"), str(site[1]), f"/start {code}"],
                                        capture_output=True, text=True, check=True).stdout)
        assert got["sent"][1]["text"] == mine, code
    assert "<b>GRANADA</b>" in follow.message([follow.decode(follow.encode(["Granada"]))],
                                              [{**w, "g": set(w["g"])} for w in week if w["p"] == "Granada"], True)


def test_a_long_message_stays_within_telegram_s_limit():
    import datetime as dt
    d = dt.date.today().isoformat()
    evs = [{"k": f"k{i}", "d": d, "t": "21:00", "ti": "Un grupo con un nombre bastante largo + otro más", "v": "Sala de conciertos",
            "c": "Pueblo", "p": p, "g": {"metal", "punk"}, "h": ""} for p in follow.PROV for i in range(15)]
    m = follow.message([follow.decode("t")], evs, False)
    assert follow._visible(m) < 4096 and "más en otras provincias" in m and "<b>A CORUÑA</b>" in m and "<b>Metal, Punk / Hardcore</b>" in m


def test_the_scene_s_shows_are_named_when_not_all_fit(con, monkeypatch):
    # owner, 2027-01-01: Acid Mothers Temple and Guadalupe Plata (April) were left in "…y 10 más" behind sooner DJ sessions
    day = lambda n: (dt.date(2027, 1, 1) + dt.timedelta(days=n)).isoformat()
    evs = [{"k": f"dj{n}", "d": day(n), "t": "23:30", "ti": f"Sesión {n}", "v": "Sala", "c": "Granada", "p": "Granada",
            "g": {"rock"}, "h": "", "w": 1} for n in range(20)]
    evs += [{**evs[0], "k": "amt", "d": day(107), "ti": "Acid Mothers Temple", "w": 2}]
    m = follow.message([follow.decode(follow.encode(["Granada"]))], evs, False)
    assert "Acid Mothers Temple" in m and "…y 9 más en Granada" in m
    assert m.index("Sesión 0") < m.index("Sesión 10") < m.index("Acid Mothers Temple") and "Sesión 11<" not in m


def test_the_bot_picture_is_the_favicon_to_the_edges():
    # owner, 2026-12-18: "mantén en sync la foto del bot y la A del favicon de la web"
    import io
    import subprocess
    import sys
    from PIL import Image
    from agenda.config import ROOT
    # in a process of its own: the browser tests' Playwright already runs in this one
    jpg = subprocess.run([sys.executable, "-c", "import sys; from agenda import follow; sys.stdout.buffer.write(follow.photo_jpg())"],
                         cwd=ROOT, capture_output=True, check=True).stdout
    im = Image.open(io.BytesIO(jpg))
    assert im.format == "JPEG" and im.size == (640, 640)
    navy = (0x1c, 0x2b, 0x6e)
    for xy in ((2, 2), (637, 2), (2, 637), (637, 637), (320, 20)):  # corners too: no rounded ones in Telegram's circle
        assert all(abs(a - b) < 12 for a, b in zip(im.getpixel(xy), navy)), xy
    assert all(abs(a - b) < 20 for a, b in zip(im.getpixel((200, 200)), (0xff, 0x4a, 0xa5)))


def test_two_searches_come_in_one_message_without_repeats(con, monkeypatch):
    # owner, 2026-12-18: "qué pasa si me suscribo a 2 filtros?… Vale, un solo mensaje"
    import datetime as dt
    F.load(con)
    con.execute("UPDATE events SET born=date('now', '-1 day')")
    metal, granada = follow.encode(styles=["metal"]), follow.encode(["Granada"])
    subs = [{"chat_id": 1, "code": metal, "upto": "2000-01-01"}, {"chat_id": 1, "code": granada, "upto": "2000-01-01"},
            {"chat_id": 2, "code": granada, "upto": "2000-01-01"}, {"chat_id": 3, "code": metal, "upto": "2000-01-01"},
            {"chat_id": 3, "code": granada, "upto": "2000-01-01"}]
    msgs, posted, made = [], [], []
    real = follow.message
    monkeypatch.setattr(follow, "message", lambda *a: made.append(1) or real(*a))
    monkeypatch.setenv("FOLLOW_URL", "https://w.test"), monkeypatch.setenv("FOLLOW_KEY", "k"), monkeypatch.setenv("FOLLOW_BOT_TOKEN", "t")
    monkeypatch.setattr(follow, "_req", lambda url, data=None, key=None, **k: subs if url.endswith("/subs") else posted.append((url, data)))
    monkeypatch.setattr(follow, "tg_send", lambda tok, chat, text: msgs.append((chat, text)) or "ok")
    monkeypatch.setattr(follow.time, "sleep", lambda s: None)
    follow.send(con, log=lambda *a: None)
    by = dict(msgs)
    assert sorted(c for c, _ in msgs) == [1, 2, 3]  # one message a chat
    assert by[1].count(f"e/{F.eid(F.AVULSED)}") == 1  # metal in Granada: in both searches, shown once
    assert "Metal en toda España</a>" in by[1] and "todos los conciertos en Granada</a>" in by[1]
    assert by[1] == by[3] and len(made) == 2  # the same searches share one message
    assert posted[0][0].endswith("/hook")
    done = [(d["chat_id"], d["code"]) for d in posted[-1][1]["done"]]
    assert sorted(done) == sorted((s["chat_id"], s["code"]) for s in subs)


def test_the_bot_says_a_search_is_added_and_lists_them_with_buttons_to_remove(site):
    # owner, 2026-12-18: "que si el usuario mete filtros el bot… lo deje claro"; quitar filtros "dentro del propio bot"
    import shutil
    import subprocess
    import pytest
    if not shutil.which("node"):
        pytest.skip("node")
    from agenda.config import ROOT
    gr, metal = follow.encode(["Granada"]), follow.encode(styles=["metal"])
    got = json.loads(subprocess.run(["node", str(ROOT / "tests" / "bot_harness.mjs"), str(site[1]), f"/start {gr}",
                                     f"/start {metal}", "/lista", "button:1"], capture_output=True, text=True, check=True).stdout)
    texts = [m.get("text") for m in got["sent"]]
    added = texts[2]
    assert added.startswith("Añadida a tus búsquedas") and "1. todos los conciertos en Granada" in added and "2. Metal en toda España" in added
    assert "un solo mensaje" in added and texts[3].startswith("<b>Para empezar")
    lista = got["sent"][4]
    assert [b["text"] for row in lista["reply_markup"]["inline_keyboard"] for b in row] == ["✕ Quitar 1", "✕ Quitar 2"]
    assert got["sent"][5]["method"] == "answerCallbackQuery" and got["sent"][5]["text"] == "Quitada"
    edited = got["sent"][6]
    assert edited["method"] == "editMessageText" and "Granada" not in edited["text"] and "1. Metal en toda España" in edited["text"]
    assert [r["code"] for r in got["rows"]] == [metal]


def test_messages_sent_reach_the_metrics(tmp_path, monkeypatch):
    # owner, 2026-12-19: "¿podemos añadir al Grafana de producto cuántos mensajes de Telegram mandamos al día?"
    from agenda import metrics
    from tests.conftest import fresh_db
    monkeypatch.setattr(metrics, "FILE", tmp_path / "m.db")
    monkeypatch.setattr(follow, "stats", lambda: {"users": 2, "searches": 3, "sent": [
        {"day": "2026-12-18", "kind": "welcome", "n": 3},
        {"day": "2026-12-19", "kind": "daily", "n": 4}, {"day": "2026-12-19", "kind": "welcome", "n": 1}]})
    metrics.snapshot(fresh_db(tmp_path / "a.db"))
    with metrics._open() as m:
        got = {(d, n): v for d, n, v in m.execute("SELECT day, name, value FROM daily WHERE name LIKE 'tg_sent%'")}
    assert got == {("2026-12-18", "tg_sent_welcome"): 3, ("2026-12-19", "tg_sent_daily"): 4,
                   ("2026-12-19", "tg_sent_welcome"): 1}


def test_the_telegram_link_is_only_as_wide_as_its_words_on_a_phone(site, phone):
    """owner, 2026-12-21: it took the whole width and a thumb scrolling the page opened it"""
    phone.add_init_script(BOT)
    p = home(phone, site[0])
    w = p.evaluate("(() => { const a = document.getElementById('follow'); const r = document.createRange();"
                   " r.selectNodeContents(a); return [a.getBoundingClientRect().width, r.getBoundingClientRect().width,"
                   " a.parentElement.getBoundingClientRect().width] })()")
    assert w[0] <= w[1] + 2 and w[0] < w[2] - 20


def _hub(con, rows):
    from agenda import hubs
    base = dict(time="21:00", venue="Sala Uno", city="Vigo", province="Pontevedra", price=None, description=None, image_url=None,
                sources="[]", genres='["punk"]', fit=2, tags=None, updated_at=0)
    rows = [base | {"key": f"{r['date']}|{i}", "artists": json.dumps([r["title"]])} | r for i, r in enumerate(rows)]
    return hubs.Hubs(con, rows, "2027-01-13"), rows


def test_the_words_of_a_page_find_its_shows_and_not_others(con):
    H, rows = _hub(con, [dict(date="2027-02-01", title="Mar de Puces"), dict(date="2027-02-02", title="Ruido")]
                   + [dict(date=f"2027-02-{d}", title=f"Grupo {d}", description="Mucho ruido", venue="Moon") for d in range(10, 16)])
    assert H.words.find(["Mar de Puces"], rows[:1]) == "Mar de Puces"
    assert H.words.find(["Ruido"], rows[1:2]) is None  # it would bring six others
    assert H.words.find(["Sala Moon", "Moon"], rows[2:], "Pontevedra") == "Moon"  # as its shows write it
    assert H.words.find(["Sala Moon"], rows[2:]) is None and H.words.find(["Mar"], []) is None


def test_generated_pages_link_what_they_are_about_to_the_bot(site):
    """owner, 2026-12-29: people land on these pages from search engines and assistants; only the agenda had the button."""
    from agenda.config import FOLLOW_BOT
    out = site[1]
    link = lambda f: re.findall(r'<p class="follow" data-nosnippet><a href="https://t\.me/' + FOLLOW_BOT + r'\?start=([^"]+)"', f.read_text())
    assert link(out / "granada" / "index.html") == [follow.encode(["Granada"])]
    orgs, bands = [[f for f in out.glob(p) if link(f)] for p in ("org/*/index.html", "grupo/*/index.html")]
    assert orgs or bands
    for f in out.glob("*/*/index.html"):
        for code in link(f):
            assert len(code) <= 64 and follow.decode(code)


def test_the_button_is_not_a_change_of_the_page():
    from agenda import changes
    page = "<title>x</title><body><p>Uno</p>%s</body>"
    assert changes.fingerprint(page % "") == changes.fingerprint(page % follow.button("Avísame", "provincia", ["Granada"]))
    assert follow.button("x", "grupo", q="palabra " * 12) == "" and follow.button("x", "grupo") == ""  # too long; everything


def test_the_fallback_send_never_writes_at_night(tmp_path):
    # 2026-12-29: GitHub started the 14:00 fallback at 00:06, "today" hadn't run yet, and three people got a message
    import os
    import subprocess
    import textwrap
    from pathlib import Path
    wf = (Path(__file__).parent.parent / ".github/workflows/follow.yml").read_text()
    script = textwrap.dedent(wf.split("id: when", 1)[1].split("run: |\n", 1)[1].split("\n      - ", 1)[0])
    for hour, skipped in ((0, True), (9, True), (14, False), (15, False), (23, True)):
        for name, body in (("date", f"echo {hour}"), ("python3", "echo 0"), ("gh", "echo 0")):
            (tmp_path / name).write_text(f"#!/bin/sh\n{body}\n")
            (tmp_path / name).chmod(0o755)
        out = tmp_path / "out"
        out.write_text("")
        subprocess.run(["bash", "-e", "-c", script], check=True, capture_output=True,
                       env={"PATH": f"{tmp_path}:{os.environ['PATH']}", "GITHUB_OUTPUT": str(out), "GITHUB_REPOSITORY": "x/y"})
        assert ("skip=1" in out.read_text()) == skipped, hour


def test_nobody_is_written_to_at_night(con, monkeypatch):
    # owner, 2026-12-29: "no molestes a la gente de madrugada hombre"
    asked = []
    monkeypatch.setenv("FOLLOW_URL", "https://w.test"), monkeypatch.setenv("FOLLOW_KEY", "k"), monkeypatch.setenv("FOLLOW_BOT_TOKEN", "t")
    monkeypatch.setattr(follow, "_req", lambda url, *a, **k: asked.append(url))
    monkeypatch.setattr(follow, "awake", lambda: False)
    assert follow.send(con, log=lambda *a: None) == 0
    assert asked == []  # not even the last moment sent is touched: the next send takes those shows
    at = lambda h, m=0: REAL_AWAKE(dt.datetime(2026, 12, 29, h, m))
    assert [at(0, 6), at(8, 59), at(9), at(14), at(21, 59), at(22)] == [False, False, True, True, True, False]


def test_the_messages_links_say_where_the_visit_comes_from():
    # owner, 2026-12-30: one mark for everybody, never which message or who
    assert follow.marked("https://agendaunderground.es/").endswith("/?ref=telegram-avisos")
    assert follow.marked("https://agendaunderground.es/?prov=granada").endswith("?prov=granada&ref=telegram-avisos")
    js = (ROOT / "bot" / "worker.js").read_text()
    assert f'const REF = "{follow.REF}"' in js and "?${REF}" in js and "marked(agendaLink(f))" in js


def test_the_mornings_messages_wait_until_ten():
    """Owner, 2026-12-31: the run ends earlier now, "no quiero mandarle mensajes a la gente tan temprano"."""
    from agenda.config import ROOT
    wf = (ROOT / ".github/workflows/follow.yml").read_text()
    assert wf.index("date -d 10:00") < wf.index("release download data") < wf.index("follow send")
    assert "timeout-minutes: 330" in wf
