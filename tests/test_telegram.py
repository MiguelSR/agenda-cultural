"""The owner's Telegram inbox (owner, 2026-12-11): only the owner's private chat is read; additions become
shows, followed accounts and websites; the rest is noted for the next session. No network, no Claude."""
import json

import pytest

from agenda import db, events, llm, telegram, venues

OWNER, CHAT = 111, 111


@pytest.fixture
def tg(tmp_path, monkeypatch):
    d = tmp_path / "telegram"
    for name, f in (("DIR", d), ("CONF", d / "config.json"), ("INBOX", d / "inbox.jsonl"),
                    ("DONE", d / "done.jsonl"), ("NOTES", d / "notas.md"),
                    ("QUEUE", d / "para-claude.jsonl")):
        monkeypatch.setattr(telegram, name, f)
    monkeypatch.setenv("AGENDA_TELEGRAM_HERE", "1")  # polled here, as the Mac did until 2026-12-18
    monkeypatch.setattr(telegram, "CLOUD", False)  # the tests run on GitHub too
    from agenda import gh  # no release on GitHub: only this folder's queue
    monkeypatch.setattr(gh, "assets", lambda r, prefix="": [])
    monkeypatch.setattr(gh, "upload", lambda *a: None)
    monkeypatch.setattr(gh, "delete", lambda *a: None)
    monkeypatch.setattr(gh, "run", lambda *a, **k: "")  # never GitHub's: no run started, no daily run on
    telegram._save_conf({"token": "T", "owner": OWNER, "chat": CHAT, "offset": 0})
    sent, updates = [], []

    def api(token, method, **p):
        if method == "getUpdates":
            out = [u for u in updates if u["update_id"] >= p.get("offset", 0)]
            return out
        if method == "sendMessage":
            sent.append((p["chat_id"], p["text"]))
            return {}
        raise AssertionError(method)
    monkeypatch.setattr(telegram, "_api", api)
    return {"sent": sent, "updates": updates}


def msg(uid, text, user=OWNER, chat=CHAT, kind="private"):
    return {"update_id": uid, "message": {"message_id": uid, "date": 1797000000, "text": text,
                                          "from": {"id": user, "is_bot": False, "first_name": "x"},
                                          "chat": {"id": chat, "type": kind}}}


def test_only_the_owner_private_chat_is_read(tg):
    tg["updates"] += [msg(1, "Ósserp en La Boîte el 12"), msg(2, "hola bot", user=999, chat=999),
                      msg(3, "en un grupo", chat=-5, kind="group"), msg(4, "suplantando", user=999)]
    assert telegram.poll(log=lambda *a: None) == 1
    items = [json.loads(l) for l in telegram.INBOX.read_text().splitlines()]
    assert [i["text"] for i in items] == ["Ósserp en La Boîte el 12"]
    assert telegram._conf()["offset"] == 5  # the others are dropped, not kept for later
    assert tg["sent"] == [(CHAT, "✓ Recibido (1). Lo leo ahora y te cuento.")]  # strangers get nothing
    assert telegram.poll(log=lambda *a: None) == 0


def test_no_bot_configured_does_nothing(tg, con):
    telegram.CONF.unlink()
    assert telegram.poll(log=lambda *a: None) == 0 and telegram.process(con, log=lambda *a: None) == 0


def test_process_adds_shows_accounts_sites_and_notes(tg, con, monkeypatch):
    tg["updates"] += [msg(1, "El 19 de diciembre en La Boîte de Lleida tocan Ósserp, Bocc y Tort, 10 €. "
                             "Sigue a @laboitelleida y lee https://laboite.example/agenda"),
                      msg(2, "lo de Inferno del día 12 es un tributo, quítalo")]
    monkeypatch.setattr(venues, "allowed", lambda url: "laboite" in url)
    monkeypatch.setattr(telegram, "_page", lambda url: None)
    ev = {"post": "1", "title": "Ósserp + Bocc + Tort", "artists": ["Ósserp", "Bocc", "Tort"], "date": "2099-12-19",
          "time": "", "venue": "La Boite", "city": "Lleida", "province": "Lleida", "genres": ["metal"],
          "subgenres": [], "price": "10 €", "fit": 3, "description": "Metal extremo en La Boîte."}
    asked = []

    def ask(prompt, schema, **kw):
        asked.append(prompt)
        return {"events": [ev], "accounts": [{"post": "1", "handle": "@LaBoiteLleida", "kind": "venue", "province": "Lleida"},
                                             {"post": "1", "handle": "no vale!", "kind": "venue", "province": ""}],
                "sites": [{"post": "1", "url": "https://laboite.example/agenda", "name": "La Boite", "kind": "venue",
                           "province": "Lleida"},
                          {"post": "1", "url": "https://blocked.example", "name": "Otra", "kind": "venue", "province": "Lleida"}],
                "notes": [{"post": "2", "text": "Inferno del 12: es un tributo, quitarlo"}], "not_understood": []}
    monkeypatch.setattr(llm, "ask", ask)
    assert telegram.process(con, log=lambda *a: None) == 2
    assert len(asked) == 1  # one Claude call for the day's messages
    row = con.execute("SELECT title, venue, sources FROM events").fetchone()
    assert row["title"] == "Ósserp + Bocc + Tort" and json.loads(row["sources"])[0]["type"] == "aviso"
    assert con.execute("SELECT source FROM accounts WHERE username='laboitelleida'").fetchone()[0] == "seed"
    assert con.execute("SELECT COUNT(*) FROM accounts").fetchone()[0] == 1  # 'no vale!' isn't a handle
    assert [r[0] for r in con.execute("SELECT site FROM venue_sites")] == ["https://laboite.example/agenda"]
    assert "tributo" in telegram.NOTES.read_text()
    assert telegram.INBOX.read_text() == ""
    first, second = [t for _, t in tg["sent"][-2:]]  # one answer per message (owner, 2026-12-13)
    assert "Nuevo en la agenda: Ósserp + Bocc + Tort" in first and "agendaunderground.es/e/" in first
    assert "✓ @laboitelleida: la sigo" in first and "robots.txt" in first and "próxima publicación" in first
    assert "Se lo paso a Claude" in second and "Ósserp" not in second and "no lo puedo" not in second
    # the note waits for the daily Claude Code session, which answers the message itself (owner, 2026-12-15)
    [n] = telegram.pending()
    assert n["id"] == 2 and "tributo" in n["note"] and n["message"]
    telegram.answer(2, "Quitado: era un tributo.")
    assert tg["sent"][-1][1] == "🤖 Quitado: era un tributo." and telegram.pending() == []


def test_a_spent_budget_keeps_the_messages(tg, con, monkeypatch):
    from agenda import budget
    tg["updates"].append(msg(1, "concierto"))

    def ask(*a, **k):
        raise budget.Exhausted("claude")
    monkeypatch.setattr(llm, "ask", ask)
    with pytest.raises(budget.Exhausted):
        telegram.process(con, log=lambda *a: None)
    assert "concierto" in telegram.INBOX.read_text()  # read again on the next run


def test_deploy_notice_goes_to_the_owner_only_and_never_fails(tg, monkeypatch):
    # owner, 2026-12-12: a Telegram notice when the day's update is live on the site
    assert telegram.notify("✅ Web actualizada") and tg["sent"] == [(CHAT, "✅ Web actualizada")]

    def down(*a, **k):
        raise OSError("no network")
    monkeypatch.setattr(telegram, "_api", down)
    assert telegram.notify("x") is False  # publishing goes on
    telegram.CONF.unlink()
    assert telegram.notify("x") is False  # no bot paired: nothing sent


def test_places_named_without_handle_go_to_the_directory_and_are_looked_up(tg, con, monkeypatch):
    """Owner, 2026-12-13: 'Mete en la guía salas de Úbeda: la tetería y el Café 31' went to the notes."""
    tg["updates"].append(msg(1, "Mete en la guía salas de Úbeda: la tetería y el Café 31"))
    monkeypatch.setattr(venues, "allowed", lambda url: True)
    web = []

    def ask(prompt, schema, web_search=False, **kw):
        if not web_search:
            return {"events": [], "accounts": [], "sites": [], "notes": [], "not_understood": [],
                    "places": [{"post": "1", "name": "La Tetería", "kind": "venue", "town": "Úbeda", "province": "Jaén"},
                               {"post": "1", "name": "Café Número 31", "kind": "venue", "town": "Úbeda", "province": "Jaén"}]}
        web.append(prompt)
        return ({"handle": "@lateteriaubeda", "website": "", "evidence_url": "x"} if "Tetería" in prompt
                else {"handle": "", "website": "", "evidence_url": ""})
    monkeypatch.setattr(llm, "ask", ask)
    telegram.process(con, log=lambda *a: None)
    assert len(web) == 2
    rows = {r["name"]: r for r in con.execute("SELECT * FROM orgs")}
    assert rows["La Tetería"]["fit"] == 2 and rows["La Tetería"]["city"] == "Úbeda" and rows["Café Número 31"]["fit"] == 2
    assert con.execute("SELECT source FROM accounts WHERE username='lateteriaubeda'").fetchone()[0] == "seed"
    assert not telegram.NOTES.exists() or "Úbeda" not in telegram.NOTES.read_text()
    assert "La Tetería (Úbeda) al directorio: @lateteriaubeda" in tg["sent"][-1][1]


def test_each_message_gets_its_own_reply(tg, con, monkeypatch):
    replies = []
    monkeypatch.setattr(telegram, "send", lambda c, text, reply_to=None: replies.append((reply_to, text)))
    tg["updates"] += [msg(5, "hola"), msg(6, "@salatren")]
    telegram.poll(log=lambda *a: None)
    monkeypatch.setattr(llm, "ask", lambda *a, **k: {
        "events": [], "sites": [], "places": [], "notes": [], "not_understood": [],
        "accounts": [{"post": "6", "handle": "salatren", "kind": "venue", "province": "Granada"}]})
    telegram.process(con, log=lambda *a: None)
    assert replies[-2][0] == 5 and "no saqué nada" in replies[-2][1]
    assert replies[-1][0] == 6 and "@salatren: la sigo" in replies[-1][1]


def test_a_poster_without_the_town_of_a_venue_we_know(tg, con, monkeypatch):
    # 2026-12-31: Serpiente Negra's poster said only 'Sala Plantabaja', and its town went to the notes
    ev = {"title": "Izaro", "artists": ["Izaro"], "date": "2099-03-05", "time": "21:00", "venue": "Planta Baja", "city": "Granada",
          "province": "Granada", "genres": ["indie"], "subgenres": [], "price": "", "fit": 2, "description": ""}
    db.upsert_event(con, events._clean(ev), {"type": "web", "url": "https://plantabaja.example/izaro", "account": None})
    tg["updates"] += [msg(7, "Foto")]
    asked = []
    monkeypatch.setattr(llm, "ask", lambda prompt, *a, **k: asked.append(prompt) or {
        "events": [{**ev, "post": "7", "title": "Guadalupe Plata", "artists": ["Guadalupe Plata"], "date": "2099-04-25",
                    "venue": "Sala Plantabaja", "city": "", "province": ""}],
        "accounts": [], "sites": [], "places": [], "notes": [], "not_understood": []})
    telegram.process(con, log=lambda *a: None)
    assert tuple(con.execute("SELECT city, province FROM events WHERE title='Guadalupe Plata'").fetchone()) == ("Granada", "Granada")
    assert "we know our venues" in asked[0]


def test_an_answer_to_the_bot_carries_the_question(tg):
    # owner, 2026-12-16: doubts of the review are asked on Telegram; 'la de 20:45' alone means nothing a day later
    m = msg(1, "la de 20:45")
    m["message"]["reply_to_message"] = {"text": "Chuck Ragan en La Deskomunal: ¿20:00 o 20:45?"}
    tg["updates"].append(m)
    telegram.poll(log=lambda *a: None)
    t = json.loads(telegram.INBOX.read_text().splitlines()[-1])["text"]
    assert "Chuck Ragan" in t and t.endswith("la de 20:45")


def test_a_link_in_our_question_isnt_a_post_the_owner_shares(tg, con, monkeypatch):
    # 2026-12-31: the answer about Coro do Beco had its post read again, and the show added twice, on the 16th and the 17th
    from agenda import feed
    asked = []
    monkeypatch.setattr(feed, "study", lambda *a: pytest.fail("the post is ours, not shared"))
    monkeypatch.setattr(telegram, "_page", lambda u: pytest.fail("nor the page"))
    monkeypatch.setattr(llm, "ask", lambda prompt, *a, **k: asked.append(prompt) or {
        "events": [], "accounts": [], "sites": [], "places": [], "not_understood": [],
        "notes": [{"post": "1", "text": "Coro do Beco es el domingo 17"}]})
    m = msg(1, "Tiene pinta de ser domingo 17")
    m["message"]["reply_to_message"] = {"text": "• Coro do Beco (https://www.instagram.com/p/DhkSZ4uuVph/)\n"
                                                "• Va por Pata Negra (https://berlincafe.es/programa/va-x-pata-negra/) de @sala"}
    tg["updates"].append(m)
    con.execute("INSERT INTO posts(shortcode, username, taken_at, caption, mentions) VALUES ('DhkSZ4uuVph','sala',1,'Hoy','[]')")
    try:
        telegram.process(con, log=lambda *a: None)
    finally:
        con.execute("DELETE FROM posts WHERE shortcode='DhkSZ4uuVph'")
        con.commit()
    assert len(asked) == 1 and "Coro do Beco" in asked[0]  # Claude still reads the question
    assert telegram.pending()[0]["note"].endswith("domingo 17")
    said = "[Responde a este mensaje del bot: «mira https://www.instagram.com/p/NUESTRO1/»] "
    assert telegram._codes(said + "https://www.instagram.com/p/SUYO1/") == ["SUYO1"]
    assert telegram._named(said + "@salariff") == ["salariff"]


def test_the_owners_messages_never_reach_the_public_release_in_clear(tg, monkeypatch, tmp_path):
    # owner, 2026-12-23: "los mensajes que yo le mando a telegram los puede ver alguien en el repo no?"
    from agenda import gh
    from agenda.config import ROOT
    release = {}
    monkeypatch.setattr(telegram, "CLOUD", True)
    monkeypatch.setattr(gh, "assets", lambda r, prefix="": sorted(a for a in release if a.startswith(prefix)))
    monkeypatch.setattr(gh, "upload", lambda r, f, notes: release.update({f.name: f.read_bytes()}))

    def download(r, name, dest):
        (dest / name).write_bytes(release[name])
        return dest / name
    monkeypatch.setattr(gh, "download", download)
    tg["updates"].append(msg(7, "Concierto secreto en Motril"))
    assert telegram.poll(log=lambda *a: None) == 1
    (name, raw), = release.items()
    assert name.startswith("inbox-") and b"secreto" not in raw and b"text" not in raw
    assert not list(telegram.DIR.glob("inbox-*"))
    assert "Concierto secreto en Motril" in telegram._download_private(name, tmp_path)
    # a note for Claude: the same, and read back on the Mac
    q = telegram.DIR / "queue-1.jsonl"
    q.write_text(json.dumps({"id": 7, "note": "quita el secreto"}) + "\n")
    telegram._upload_private(q)
    assert b"secreto" not in release["queue-1.jsonl"]
    assert [n["note"] for n in telegram.pending()] == ["quita el secreto"]
    # another token can't open them: they stay, nothing breaks
    telegram._save_conf({**telegram._conf(), "token": "OTRO"})
    assert telegram.pending() == []
    # and the published state and the run's artifact carry nothing of data/telegram
    assert "data/telegram/" not in "".join(l for l in (ROOT / "publish.sh").read_text().splitlines() if not l.startswith("#"))
    assert "!data/telegram/\n" in (ROOT / ".github/workflows/daily-run.yml").read_text()


def test_a_shared_instagram_post_is_read_by_the_mac_and_added(tg, con, monkeypatch, tmp_path):
    """Owner, 2026-12-24: "prepara el bot para q yo le pueda compartir publicaciones de instagram"."""
    from agenda import feed, gh, ig
    rel, codes = {}, []
    monkeypatch.setattr(gh, "assets", lambda r, prefix="": sorted(a for a in rel if a.startswith(prefix)))
    monkeypatch.setattr(gh, "upload", lambda r, f, notes: rel.__setitem__(f.name, f.read_bytes()))
    monkeypatch.setattr(gh, "delete", lambda r, name: rel.pop(name, None))

    def down(r, name, dest):
        (dest / name).write_bytes(rel[name])
        return dest / name
    monkeypatch.setattr(gh, "download", down)
    quiet = lambda *a: None

    def fetch(code):
        codes.append(code)
        if code == "BORRADO1":
            raise ig.NotFound(code)
        return {"shortcode": code, "username": code.lower(), "taken_at": 1797000000, "caption": "Concierto " + code,
                "alt": "", "image_url": None, "mentions": []}
    monkeypatch.setattr(ig, "fetch_post", fetch)
    monkeypatch.setattr(feed, "where", lambda rows: {r["shortcode"]: {
        "country": "other" if r["shortcode"] == "CHILENO1" else "spain", "kind": "festival", "province": "Burgos"} for r in rows})
    monkeypatch.setattr(feed, "_events", lambda part, today, names=(): [
        {"post": r["shortcode"], "title": "Compartido Fest", "artists": [], "date": "2099-07-24", "time": "", "venue": "",
         "city": "Hacinas", "province": "Burgos", "genres": ["punk"], "price": "", "fit": 2, "description": ""} for r in part])
    monkeypatch.setattr(telegram, "CLOUD", True)
    monkeypatch.setattr(llm, "ask", lambda *a, **k: pytest.fail("a bare link needs no other reading"))
    tg["updates"] += [msg(1, "https://www.instagram.com/p/ESPANOL1/?igsh=abc"), msg(2, "https://www.instagram.com/reel/CHILENO1/"),
                      msg(3, "https://www.instagram.com/alguien/p/BORRADO1/")]
    from time import time
    for u in tg["updates"]:
        u["message"]["date"] = int(time()) - 3 * 3600  # the Mac looks every hour: not told before two
    try:
        telegram.process(con, log=quiet)  # the Mac hasn't read them: they wait, and the owner is told once
        assert sum("⏳" in t for _, t in tg["sent"]) == 3
        telegram.process(con, log=quiet)
        assert sum("⏳" in t for _, t in tg["sent"]) == 3 and len(rel) == 1
        assert not any(b"ESPANOL1" in v for v in rel.values())  # the release is public

        monkeypatch.setattr(telegram, "CLOUD", False)
        monkeypatch.delenv("AGENDA_TELEGRAM_HERE")
        telegram.poll(log=quiet)
        telegram.poll(log=quiet)  # each post is asked once
        assert codes == ["ESPANOL1", "CHILENO1", "BORRADO1"]

        monkeypatch.setattr(telegram, "CLOUD", True)
        tg["sent"].clear()
        telegram.process(con, log=quiet)
        said = "\n".join(t for _, t in tg["sent"])
        assert "Nuevo en la agenda: Compartido Fest" in said and "@espanol1: la sigo desde ahora" in said
        assert "@chileno1: no es en España" in said and "ya no existe" in said
        assert rel == {}
        assert con.execute("SELECT COUNT(*) FROM events WHERE title='Compartido Fest'").fetchone()[0] == 1
    finally:
        con.execute("DELETE FROM events WHERE title='Compartido Fest'")
        con.execute("DELETE FROM posts WHERE shortcode='ESPANOL1'")
        con.execute("DELETE FROM accounts WHERE username='espanol1'")
        con.commit()


def test_messages_are_read_within_the_hour_when_nobody_else_writes(tg, monkeypatch, tmp_path):
    """Owner, 2026-12-31: "desde q te mando el mensaje a telegram hasta q me haces caso pueden pasar 24horas"."""
    from time import gmtime, strftime, time
    from agenda import gh
    rel, runs, mark = {}, ["completed"], [""]
    monkeypatch.setattr(telegram, "CLOUD", True)
    monkeypatch.setattr(gh, "assets", lambda r, prefix="": sorted(a for a in rel if a.startswith(prefix)))
    monkeypatch.setattr(gh, "upload", lambda r, f, notes: rel.__setitem__(f.name, f.read_bytes()))

    def down(r, name, dest):
        (dest / name).write_bytes(rel[name])
        return dest / name
    monkeypatch.setattr(gh, "download", down)
    monkeypatch.setattr(gh, "run", lambda *a, **k: "\n".join(runs) if a[0] == "run" else mark[0])
    out = tmp_path / "out"
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    quiet = lambda *a: None
    assert not telegram.ready(quiet) and out.read_text() == "go=0\n"  # nothing: Claude isn't called

    def put(name, *items):
        f = telegram.DIR / name
        f.write_text("".join(json.dumps(i) + "\n" for i in items))
        telegram._upload_private(f)
    monkeypatch.setattr(telegram, "_read_without_mac", lambda items, log: set())
    link = {"id": 1, "date": time(), "text": "https://www.instagram.com/p/ESPANOL1/"}
    put("inbox-1.jsonl", link)
    assert not telegram.ready(quiet)  # the Mac hasn't opened that post yet
    put("post-1.jsonl", {"shortcode": "ESPANOL1"})
    assert telegram.ready(quiet) and out.read_text().endswith("go=1\n")
    runs[:] = ["in_progress", "completed"]  # the daily run is the only writer
    assert not telegram.ready(quiet)
    runs[:] = ["completed"]
    ago = lambda minutes: strftime("%Y-%m-%dT%H:%M:%SZ", gmtime(time() - minutes * 60))
    mark[0] = ago(5)  # somebody is changing the database on the Mac
    assert not telegram.ready(quiet)
    mark[0] = ago(90)  # pulled only to look at it
    assert telegram.ready(quiet)


def test_received_says_when_it_will_be_read(tg, monkeypatch):
    monkeypatch.setattr(telegram, "busy", lambda: False)
    tg["updates"].append(msg(1, "hola"))
    telegram.poll(log=lambda *a: None)
    assert "Lo leo ahora" in tg["sent"][-1][1]
    monkeypatch.setattr(telegram, "busy", lambda: True)
    tg["updates"].append(msg(2, "hola"))
    telegram.poll(log=lambda *a: None)
    assert "cuando acabe" in tg["sent"][-1][1]


def test_messages_go_back_to_the_queue_when_the_publish_fails(tg, monkeypatch, tmp_path):
    from agenda import gh
    rel = {}
    monkeypatch.setattr(gh, "upload", lambda r, f, notes: rel.__setitem__(f.name, f.read_bytes()))
    telegram.DONE.write_text(json.dumps({"id": 5, "date": 1, "text": "Concierto en Motril", "processed": 2}) + "\n")
    assert telegram.requeue(lambda *a: None) == 0 and not rel  # on the Mac that file is the whole history
    monkeypatch.setattr(telegram, "CLOUD", True)
    assert telegram.requeue(lambda *a: None) == 1
    (name, raw), = rel.items()
    assert name.startswith("inbox-") and b"Motril" not in raw


def test_the_mac_and_github_dont_write_over_each_other():
    from agenda.config import ROOT
    wf = (ROOT / ".github/workflows/telegram.yml").read_text()
    assert "group: writer" in wf and "AGENDA_CLOUD" not in wf  # with it publish.sh skips its check of who published last
    pull, publish = (ROOT / "pull.sh").read_text(), (ROOT / "publish.sh").read_text()
    assert pull.index("editing.txt") < pull.index("telegram.yml -s in_progress") < pull.index("release download data")
    assert "delete-asset data editing.txt" in publish


def test_a_shared_post_doesnt_wait_for_the_mac_when_github_can_have_it(tg, con, monkeypatch):
    """Owner, 2026-12-31: "si mando post de instagram y es cuenta business tb necesitas el mac encendido?"."""
    from types import SimpleNamespace as NS
    from agenda import gh, home, igapi
    up, asked = [], []
    monkeypatch.setattr(gh, "upload", lambda r, f, notes: up.append(f.name))
    con.execute("INSERT INTO posts(shortcode, username, taken_at, caption, mentions) VALUES ('GUARDADO1','sala',1,'Hoy','[]')")
    monkeypatch.setattr(home, "_published", lambda: NS(execute=con.execute, close=lambda: None))

    def fetch(h):
        asked.append(h)
        if h == "personal":
            raise igapi.NotPro(h)
        return NS(posts=[{"shortcode": "DESALA1", "caption": "x"}, {"shortcode": "OTRO1", "caption": "y"}])
    monkeypatch.setattr(igapi, "fetch", fetch)
    it = lambda t: {"id": 1, "text": t}
    url = "https://www.instagram.com/p/%s/?igsh=a"
    try:
        got = telegram._read_without_mac([it(url % "GUARDADO1" + " @nadie"), it("@SalaRiff. " + url % "DESALA1"),
                                          it("@personal " + url % "SUYO1"), it(url % "SINARROBA1")], lambda *a: None)
        assert got == {"GUARDADO1", "DESALA1"} and asked == ["salariff", "personal"]
        assert len(up) == 1 and up[0].startswith("post-")
        assert telegram._named("https://www.instagram.com/salariff/p/ABCDE1/") == ["salariff"]
        assert telegram._named("escribe a hola@sala.com " + url % "ABCDE1") == []
    finally:
        con.execute("DELETE FROM posts WHERE shortcode='GUARDADO1'")
        con.commit()


def test_the_owner_isnt_woken_up(tg, monkeypatch):
    # 2026-12-31: the day's run publishes about 8:30 now, and its notice with it; "de 5.30 a 10 estoy sobando"
    import datetime as dt
    assert telegram._asleep(dt.datetime(2026, 12, 31, 8, 30)) and not telegram._asleep(dt.datetime(2026, 12, 31, 10, 0))
    got = []
    monkeypatch.setattr(telegram, "_api", lambda token, method, **p: got.append(p.get("disable_notification")))
    for asleep in (True, False):
        monkeypatch.setattr(telegram, "_asleep", lambda: asleep)
        telegram.send({"token": "T", "chat": 1}, "Publicado")
    assert got == [True, None]


def test_a_photo_read_on_github_reaches_claude_and_stays_as_the_shows_poster(tg, con, monkeypatch, tmp_path):
    # 2027-01-02: XVI Metalmeria Fest's poster, three logos unread, was left on GitHub's runner for the session that had to
    # read it, and the show kept the "save the date" picture it had
    from PIL import Image
    from agenda import posters
    monkeypatch.setattr(telegram, "IMG", tmp_path / "img")
    monkeypatch.setattr(posters, "POSTERS", tmp_path / "posters")
    downloads = []

    def photo(c, fid, name):
        downloads.append(fid)
        f = tmp_path / "img" / f"tg_{name}.jpg"
        f.parent.mkdir(exist_ok=True)
        Image.new("RGB", (60, 90), "red").save(f)
        return str(f)
    monkeypatch.setattr(telegram, "_download_photo", photo)
    ev = {"title": "XVI Metalmeria Fest", "artists": [], "date": "2099-04-03", "time": "", "venue": "Berlin Social Club",
          "city": "Almería", "province": "Almería", "genres": ["metal"], "subgenres": [], "price": "", "fit": 3, "description": ""}
    db.upsert_event(con, {**events._clean(ev), "image_url": "https://cdn.example/fecha.jpg"},
                    {"type": "ig", "url": "https://www.instagram.com/p/x/", "account": "metalmeria"})
    u = msg(9, "")
    u["message"]["photo"] = [{"file_id": "small"}, {"file_id": "FID"}]
    tg["updates"].append(u)
    monkeypatch.setattr(llm, "ask", lambda *a, **k: {
        "events": [{**ev, "post": "9", "title": "XVI Metalmeria Fest: Living Death", "artists": ["Living Death"]}],
        "accounts": [], "sites": [], "places": [], "notes": [{"post": "9", "text": "tres logos sin leer"}], "not_understood": []})
    telegram.process(con, log=lambda *a: None)
    [row] = con.execute("SELECT key, image_url FROM events").fetchall()
    assert row["image_url"] == "https://agendaunderground.es/aviso/9"
    assert tuple(con.execute("SELECT key, image_url FROM hand_posters").fetchone()) == (row["key"], row["image_url"])
    (tmp_path / "img" / "tg_9.jpg").unlink()  # the Mac, not the machine that read it
    [n] = telegram.pending()
    assert downloads[-1] == "FID" and n["image"] == str(tmp_path / "img" / "tg_9.jpg") and "image_id" not in n
