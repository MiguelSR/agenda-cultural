"""The daily run on GitHub and the Mac's anonymous lane (owner, 2026-12-18: "no quiero depender de mi ordenador…
dejemos por ahora solo las de instagram no profesionales"). No network: releases are faked in memory."""
import json
import time
from pathlib import Path

import pytest

from agenda import __main__ as cli, gh, home, ig, igapi, telegram
from tests.test_ig_profile import anon, api_on  # noqa: F401  (fixtures)


@pytest.fixture
def releases(monkeypatch, tmp_path):
    """GitHub's releases as {release: {asset: text}}."""
    rel: dict[str, dict[str, str]] = {}
    monkeypatch.setattr(gh, "assets", lambda r, prefix="": sorted(a for a in rel.get(r, {}) if a.startswith(prefix)))

    def download(r, name, dest):
        dest.mkdir(parents=True, exist_ok=True)
        (dest / name).write_text(rel[r][name])
        return dest / name
    monkeypatch.setattr(gh, "download", download)
    monkeypatch.setattr(gh, "upload", lambda r, path, notes: rel.setdefault(r, {}).__setitem__(path.name, path.read_text()))
    monkeypatch.setattr(gh, "delete", lambda r, name: rel.get(r, {}).pop(name, None))
    return rel


def test_on_github_a_personal_account_is_left_for_the_mac(anon, monkeypatch):  # noqa: F811
    monkeypatch.setattr(ig, "NO_ANON", True)
    api_on(monkeypatch, igapi.ApiError(110, 2207013, "Cannot find User"))
    (u, got), = list(ig.fetch_many(["sopajervia"]))
    assert isinstance(got, ig.Elsewhere) and got.pro is False
    assert not anon["calls"]  # the anonymous page is never asked from GitHub's IPs


def test_on_github_meta_s_hourly_limit_is_waited_for(anon, monkeypatch):  # noqa: F811
    # 2026-12-19: with the limit at 90%, discovery read 11 accounts and passed 157 on to the Mac
    monkeypatch.setattr(ig, "NO_ANON", True)
    calls = []
    full = igapi.Full("190 llamadas en la última hora")
    full.wait = 0.01

    def fetch(u):
        calls.append(u)
        if len(calls) < 3:
            raise full
        return ig.Profile(username=u)
    monkeypatch.setattr(igapi, "configured", lambda: True)
    monkeypatch.setattr(igapi, "fetch", fetch)
    (u, got), = list(ig.fetch_many(["salax"]))
    assert isinstance(got, ig.Profile) and calls == ["salax"] * 3 and not anon["calls"]
    monkeypatch.setattr(ig, "FULL_WAIT_MAX", -1)  # past the wait allowed: left for later, not marked personal
    calls.clear()
    (u, got), = list(ig.fetch_many(["salax"]))
    assert isinstance(got, ig.Elsewhere) and got.pro is None


def test_github_refresh_records_personal_accounts_and_skips_them_next_time(con, anon, monkeypatch):  # noqa: F811
    monkeypatch.setattr(ig, "NO_ANON", True)
    seen = api_on(monkeypatch, igapi.ApiError(110, 2207013, "Cannot find User"))
    con.execute("INSERT INTO accounts(username, status, source) VALUES ('sopajervia', 'ok', 'seed')")
    cli.refresh(con, 10)
    assert con.execute("SELECT pro FROM accounts").fetchone()[0] == 0
    n = len(seen)
    con.execute("UPDATE accounts SET last_fetched=0")
    cli.refresh(con, 10)
    assert len(seen) == n and not anon["calls"]  # the Mac's lane reads it now


def test_the_mac_reads_personal_accounts_due_and_pending(con):
    now = time.time()
    con.executemany("INSERT INTO accounts(username, status, source, pro, last_fetched, last_post) VALUES (?,?,?,?,?,?)", [
        ("sopajervia", "ok", "seed", 0, now - 2 * 86400, now - 86400),   # posts often, read 2 days ago: due
        ("salatren", "ok", "seed", 1, now - 2 * 86400, now - 86400),     # professional: GitHub's
        ("csolarosa", "ok", "seed", 0, now - 3600, now - 86400),         # read an hour ago
        ("nuevocsa", "pending", "seed", 0, None, None),                  # the API said personal
        ("otro", "pending", "seed", None, None, None),                   # not asked yet: GitHub's
    ])
    assert home.due(con, {}) == ["sopajervia", "nuevocsa"]
    assert home.due(con, {"sopajervia": now - 60}) == ["nuevocsa"]  # read here, not yet stored on GitHub


def test_github_stores_what_the_mac_read(con, releases, monkeypatch):
    import agenda.classify, agenda.triage
    monkeypatch.setattr(agenda.classify, "classify_pending", lambda con: 0)
    monkeypatch.setattr(agenda.triage, "run", lambda con, log=print: 0)
    now = time.time()
    con.executemany("INSERT INTO accounts(username, status, source, pro, last_fetched) VALUES (?,?,?,?,?)", [
        ("sopajervia", "ok", "seed", 0, now - 86400), ("nuevocsa", "pending", "seed", 0, None),
        ("cerrado", "ok", "seed", 0, now - 86400), ("viejo", "ok", "seed", 0, now)])
    prof = ig.Profile("sopajervia", full_name="Sopa Jervía", posts=[
        {"shortcode": "X1", "taken_at": now - 100, "caption": "Concierto el sábado\u2028Entradas", "alt": "", "image_url": None,
         "mentions": []}])
    lines = [home._result("sopajervia", prof), home._result("nuevocsa", ig.Private("nuevocsa")),
             home._result("cerrado", ig.NotFound("cerrado")), {**home._result("viejo", ig.Profile("viejo")), "at": now - 999}]
    # 2026-12-19: a caption's U+2028, written as is, cut the line in two and the whole step failed; a broken line is skipped
    releases["home"] = {"anon-1.jsonl": "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in lines) + '{"u": "roto\n'}
    assert home.ingest(con, log=lambda *a: None) == 1
    st = dict(con.execute("SELECT username, status FROM accounts"))
    assert st == {"sopajervia": "ok", "nuevocsa": "private", "cerrado": "ok", "viejo": "ok"}  # a tracked one isn't dropped
    assert con.execute("SELECT caption FROM posts WHERE shortcode='X1'").fetchone()[0] == "Concierto el sábado\u2028Entradas"
    assert con.execute("SELECT pro FROM accounts WHERE username='sopajervia'").fetchone()[0] == 0
    assert releases["home"] == {}  # stored: the files go


def test_the_mac_no_longer_polls_telegram(monkeypatch):
    monkeypatch.setattr(telegram, "CLOUD", False)
    monkeypatch.delenv("AGENDA_TELEGRAM_HERE", raising=False)
    monkeypatch.setattr(telegram, "_on_github", lambda: False)  # gh unreachable on waking up (2026-12-21): still not
    monkeypatch.setattr(telegram, "_poll", lambda log: pytest.fail("polled on the Mac"))
    assert telegram.poll(log=lambda *a: None) == 0


def test_two_pollers_at_once_is_no_failure(monkeypatch):
    """2026-12-21: 409 Conflict failed the hourly "poll" run; the messages simply wait for the next hour"""
    import urllib.error
    monkeypatch.setattr(telegram, "_conf", lambda: {"token": "T", "offset": 3})
    def conflict(*a, **k):
        raise urllib.error.HTTPError("u", 409, "Conflict", {}, None)
    monkeypatch.setattr(telegram, "_api", conflict)
    assert telegram._poll(lambda *a: None) == 0


def test_notes_for_claude_travel_through_the_release(releases, monkeypatch, tmp_path):
    monkeypatch.setattr(telegram, "DIR", tmp_path)
    monkeypatch.setattr(telegram, "QUEUE", tmp_path / "para-claude.jsonl")
    monkeypatch.setattr(telegram, "_conf", lambda: {"token": "T", "chat": 1})
    sent = []
    monkeypatch.setattr(telegram, "send", lambda c, text, reply_to=None: sent.append((reply_to, text)))
    releases["telegram"] = {"queue-1.jsonl": json.dumps({"id": 5, "note": "está duplicado"}) + "\n" +
                            json.dumps({"id": 6, "note": "es un tributo"}) + "\n"}
    assert [n["id"] for n in telegram.pending()] == [5, 6]
    telegram.answer(5, "Hecho")
    assert sent == [(5, "🤖 Hecho")] and [n["id"] for n in telegram.pending()] == [6]
    telegram.answer(6, "Quitado")
    assert telegram.pending() == [] and releases["telegram"] == {}  # all answered: nothing left behind


def test_a_new_api_token_works_at_once_after_a_broken_one(monkeypatch, tmp_path):
    monkeypatch.setattr(igapi, "DIR", tmp_path)
    monkeypatch.setattr(igapi, "CONF", tmp_path / "config.json")
    monkeypatch.setattr(igapi, "BROKEN", tmp_path / "broken.json")
    monkeypatch.setattr(telegram, "notify", lambda text: True)
    igapi.CONF.write_text(json.dumps({"token": "A", "ig_user": "1"}))
    igapi._broken("190")
    assert not igapi.configured()
    igapi.CONF.write_text(json.dumps({"token": "B", "ig_user": "1"}))  # `igapi setup`, or a new GitHub secret
    assert igapi.configured()


def test_the_daily_run_splits_in_two_at_the_network(monkeypatch, con):
    ran = []
    for mod, fn in [("telegram", "process"), ("cc", "update"), ("events", "update_radar"), ("home", "ingest"),
                    ("discover", "run"), ("events", "extract_ig"), ("venues", "crawl"), ("venues", "resolve"),
                    ("venues", "page_images"), ("tickets", "fill"), ("listings", "crawl"), ("union25", "crawl"),
                    ("union25", "crawl_venues"), ("ventaoficial", "crawl"), ("guide", "crawl")]:
        monkeypatch.setattr(getattr(cli, mod), fn, lambda *a, _n=f"{mod}.{fn}", **k: ran.append(_n))
    monkeypatch.setattr(cli, "refresh", lambda *a: ran.append("refresh"))
    monkeypatch.setattr(cli.metrics, "step", lambda *a: None)
    cli.main(["daily", "--part", "1"])  # each lane opens its own connection to the test's database
    assert ran[0] == "telegram.process" and "events.extract_ig" in ran  # its own lane (2026-12-22)
    lane_a, lane_b = ["home.ingest", "refresh", "discover.run"], ["cc.update", "events.update_radar", "venues.crawl"]
    assert [x for x in ran if x in lane_a] == lane_a and [x for x in ran if x in lane_b] == lane_b  # each lane in order
    assert len(ran) == 16


def test_the_mac_lane_figures_reach_the_metrics(con, releases, monkeypatch):
    # owner, 2026-12-18: "mete también en grafana lo de local, quiero seguir monitorizándolo"
    from agenda import metrics
    import agenda.classify, agenda.triage
    monkeypatch.setattr(agenda.classify, "classify_pending", lambda con: 0)
    monkeypatch.setattr(agenda.triage, "run", lambda con, log=print: 0)
    releases["home"] = {
        "stats-1.json": json.dumps({"day": "2026-12-19", "home_due": 85, "ig_anon": 60, "ig_walls": 1, "home_read": 58,
                                    "home_blocked": 0, "home_minutes": 100}),
        "stats-2.json": json.dumps({"day": "2026-12-19", "home_due": 27, "ig_anon": 25, "ig_walls": 0, "home_read": 25,
                                    "home_blocked": 1, "home_minutes": 40})}
    home.ingest(con, log=lambda *a: None)
    with metrics._open() as m:
        got = dict(m.execute("SELECT name, value FROM daily WHERE day='2026-12-19' AND (name LIKE 'home_%' "
                             "OR name IN ('ig_anon', 'ig_walls'))").fetchall())  # other tests count today's API calls
    assert got == {"home_due": 112, "ig_anon": 85, "ig_walls": 1, "home_read": 83, "home_blocked": 1, "home_minutes": 140}
    assert releases["home"] == {}


def test_the_github_log_starts_as_live_expects():
    # 2026-12-18: the first run on GitHub wrote "== <date>" and Grafana's live row stayed on the morning's run
    import datetime as dt
    import re
    from agenda import live
    from agenda.config import ROOT
    wf = (ROOT / ".github/workflows/daily-run.yml").read_text()
    head = re.search(r'echo "(== inicio) \$\(date', wf)
    assert head
    log = f"{head[1]} 2026-12-18 17:24:01\n== 2026-12-18 17:24\n-- avisos de Telegram\n"
    assert live.state(log, dt.datetime(2026, 12, 18, 17, 40)) is not None


def test_cloudflare_starts_the_workflows_on_their_hours():
    # 2026-12-19: GitHub's schedule didn't fire (no daily run, no 9:00 send); the Worker's crons start them
    import re
    from agenda.config import ROOT
    js = (ROOT / "bot/worker.js").read_text()
    crons = dict(re.findall(r'"([\d*/ ,-]+)": "([\w-]+\.yml)"', js.split("export const CRONS")[1].split(";")[0]))
    toml = (ROOT / "bot/wrangler.toml").read_text()
    assert sorted(re.findall(r'"([\d*/ ,-]+)"', toml.split("crons")[1])) == sorted(crons)
    for cron, wf in crons.items():
        text = (ROOT / ".github/workflows" / wf).read_text()
        assert "workflow_dispatch" in text
        assert f'cron: "{cron}"' in text  # the same hour as GitHub's own (late) schedule


def test_the_daily_run_runs_once_a_day():
    from agenda.config import ROOT
    wf = (ROOT / ".github/workflows/daily-run.yml").read_text()
    assert "needs.today.outputs.go == '1'" in wf and "name='daily'" in wf


def test_on_github_the_api_reads_more_accounts_a_day(monkeypatch):
    # owner, 2026-12-19: 944 of 1,310 accounts were due; Meta's API reads ~200 an hour, not one every 90 s
    from agenda import __main__ as m
    assert m.REFRESH_API >= 400
    src = (Path(m.__file__)).read_text()
    assert "refresh(c, REFRESH_API if ig.NO_ANON else a.max)" in src


def test_a_token_about_to_expire_is_told_on_telegram(monkeypatch):
    # owner, 2026-12-19: "avisos cuando un token esté por caducar (<1 semana)"
    import datetime as dt
    from agenda import follow, telegram, tokens
    today = dt.date(2027, 12, 12)
    monkeypatch.setattr(follow, "stats", lambda: {"clock": {"expires": "2027-12-18 12:00:00 +0100", "status": 204}})
    monkeypatch.setattr(tokens, "_meta", lambda: dt.date(2028, 3, 1))
    monkeypatch.setenv("CLAUDE_TOKEN_SET", "2026-12-13")
    told = []
    monkeypatch.setattr(telegram, "notify", told.append)
    text = tokens.check(log=lambda *a: None, today=today)
    assert told == [text] and "reloj de Cloudflare" in text and "en 6 días" in text and "python -m agenda reloj" in text
    assert "Claude en GitHub: caduca el 13/12 (mañana)" in text and "Meta" not in text
    monkeypatch.setattr(follow, "stats", lambda: {"clock": {"expires": None, "status": 401}})
    monkeypatch.delenv("CLAUDE_TOKEN_SET")
    assert "reloj de Cloudflare (token de GitHub): ya no vale" in tokens.check(log=lambda *a: None, today=today)
    monkeypatch.setattr(follow, "stats", lambda: None)
    assert tokens.check(log=lambda *a: None, today=today) is None and len(told) == 2


def test_the_clock_keeps_when_its_token_expires(tmp_path):
    import subprocess
    from tests.conftest import ROOT
    js = tmp_path / "t.mjs"
    js.write_text(f"""
const kept = [];
globalThis.fetch = async () => ({{ ok: true, status: 204, headers: new Headers({{"github-authentication-token-expiration": "2027-12-18 12:00:00 +0100"}}) }});
const env = {{ GH_DISPATCH: "t", DB: {{ prepare: (sql) => ({{ bind: (...a) => ({{ run: async () => kept.push([sql, ...a]) }}),
  first: async () => kept.length ? {{ value: kept[0][1] }} : null, all: async () => ({{ results: [] }}) }}) }} }};
const {{ default: w }} = await import({json.dumps((ROOT / "bot" / "worker.js").as_uri())});
await w.scheduled({{ cron: "30 4 * * *" }}, env);
const r = await w.fetch(new Request("https://w.test/stats"), env);
console.log(JSON.stringify((await r.json()).clock));
""")
    got = json.loads(subprocess.run(["node", str(js)], capture_output=True, text=True, check=True).stdout)
    assert got["expires"] == "2027-12-18 12:00:00 +0100" and got["status"] == 204


def test_radar_is_one_request_a_day(con, monkeypatch):
    # 2026-12-19: one request per day for 21 days; the API without a date gives every upcoming activity
    import io
    import urllib.request
    from agenda import events, llm
    asked = []
    api = {"count": 2, "result": {
        "a": {"uuid": "a", "title": "Concierto", "url": "https://radar.squat.net/es/event/a",
              "date_time": [{"time_start": "2099-02-01T21:00:00+01:00"}], "offline": [{"title": "CSO"}]},
        "b": {"uuid": "b", "title": "Pasado", "url": "https://radar.squat.net/es/event/b",
              "date_time": [{"time_start": "2000-01-01T21:00:00+01:00"}]}}}
    monkeypatch.setattr(urllib.request, "urlopen", lambda req, timeout=0: asked.append(req.full_url) or
                        io.BytesIO(json.dumps(api).encode()))
    monkeypatch.setattr(llm, "ask", lambda prompt, schema, **k: {"events": []})
    events.update_radar(con, log=lambda *a: None)
    assert len(asked) == 1 and "facets%5Bdate%5D" not in asked[0] and "country%5D%5B%5D=ES" in asked[0]
    assert [r[0] for r in con.execute("SELECT url FROM radar_seen")] == ["https://radar.squat.net/es/event/a"]


def test_venues_that_live_off_collab_posts_are_read_by_the_mac_too(con):
    # owner, 2026-12-24: "este no lo tenemos a pesar de seguir la riff": Meta's API leaves collab posts out
    con.execute("DELETE FROM accounts")
    con.executemany("INSERT INTO accounts(username, full_name, status, source, kind, country, fit, pro) VALUES (?,?,'ok','mention',?,'ES',?,?)",
                    [("sala_riff", "Sala Riff", "venue", 3, 1), ("propia", "La Propia", "venue", 3, 1), ("sinleer", "Sin Leer", "venue", 2, 1),
                     ("personal", "Personal", "venue", 3, 0), ("banda", "Banda", "artist", 3, 1)])
    for u, who in (("sala_riff", "A Band"), ("propia", "La Propia")):
        con.executemany("INSERT INTO posts(shortcode, username, taken_at, alt) VALUES (?,?,0,?)",
                        [(f"{u}{i}", u, f"Photo by {who} on December 0{i + 1}, 2026. May be a poster.") for i in range(7)])
    now = time.time()
    assert home.collabs(con, {}) == ["sala_riff", "sinleer"]
    assert home.collabs(con, {"collab:sala_riff": now - 86400}) == ["sinleer"]
    # owner, 2026-12-29: New Fizz's collab posts were 729th in the queue; those with shows ahead that only others tell go first
    con.execute("INSERT INTO accounts(username, full_name, status, source, kind, country, fit, pro, org_id)"
                " VALUES ('zfizz','New Fizz','ok','mention','venue','ES',2,1,9001)")
    con.execute("INSERT INTO events(key, date, title, fit, sources) VALUES ('2099-01-01|fizz|x','2099-01-01','X',2,'[{\"type\": \"cc\", \"account\": null}]')")
    con.execute("INSERT INTO org_events(org_id, event_key, role) VALUES (9001,'2099-01-01|fizz|x','venue')")
    assert home.collabs(con, {"collab:sala_riff": now - 86400}) == ["zfizz", "sinleer"]


def test_a_promoter_without_a_town_or_country_is_read(con):
    # Toxic Waste, Skullswar (owner, 2026-12-27): promoters work all over the country and name no town
    from agenda import db
    for u, kind, country in (("sinpais", "promoter", ""), ("deaqui", "promoter", "ES"), ("defuera", "promoter", "DE"),
                             ("salasinpais", "venue", "")):
        con.execute("INSERT INTO accounts(username, source, status, kind, fit, country) VALUES (?, 'mention', 'ok', ?, 2, ?)",
                    (u, kind, country))
    got = {r[0] for r in con.execute("SELECT username FROM accounts WHERE " + db.READ_ORGANISER)}
    assert {"sinpais", "deaqui"} <= got and not {"defuera", "salasinpais"} & got


def test_every_publish_waits_for_the_tests():
    # owner, 2026-12-27: a publish right after a push cancelled its tests and went out without them
    from agenda.config import ROOT
    daily = (ROOT / ".github/workflows/daily.yml").read_text()
    test, deploy = daily.split("\n  test:\n")[1].split("\n  deploy:\n")
    assert "pytest" in test and "event_name" not in test
    assert "needs: [build, test]" in deploy and "if:" not in deploy.split("steps:")[0]


def test_a_poster_whose_link_expired_is_read_again_from_its_post(con, monkeypatch):
    """owner, 2026-12-30: "¿volverá a pasar esto más adelante?" A show that comes in late finds its poster in a post whose
    signed link is already dead, too old for the API's latest posts: the Mac reads that post's own page."""
    from agenda import db, posters
    posters.ensure_schema(con)
    old = "https://scontent.cdninstagram.com/v/11_22_33_n.heic?oe=60000000"
    new = "https://scontent.cdninstagram.com/v/11_22_33_n.webp?oe=FF000000"
    con.execute("INSERT INTO posts(shortcode, username, caption, alt, image_url, taken_at, extracted) VALUES"
                " ('LOST', 'sala', 'Bandaza', '', ?, 1, 1)", (old,))
    con.execute("INSERT INTO events(key, date, title, artists, venue, province, genres, fit, image_url, sources) VALUES"
                " ('2099-05-01|x|bandaza', '2099-05-01', 'Bandaza', '[\"Bandaza\"]', 'X', 'Madrid', '[]', 2, ?, ?)",
                (old, json.dumps([{"type": "ig", "url": "https://www.instagram.com/p/LOST/", "account": "sala"}])))
    assert "LOST" in home.lost_posters(con, {})
    assert "LOST" not in home.lost_posters(con, {"poster:LOST": time.time()})
    monkeypatch.setattr(ig, "fetch_post", lambda code: {"image_url": new})
    sent, st = {}, {"ig_anon": 0, "ig_walls": 0, "home_blocked": 0}
    lines = home._read_posters(["LOST"], sent, st, log=lambda *a: None)
    assert "poster:LOST" in sent and st["ig_anon"] == 1
    home.apply(con, lines[0])
    db.fix_images(con)
    assert con.execute("SELECT image_url FROM events WHERE key='2099-05-01|x|bandaza'").fetchone()[0] == new
    con.execute("INSERT INTO posters(file, src, fetched) VALUES (?, ?, 1)", (posters.file_for(old), old))
    con.execute("UPDATE events SET image_url=? WHERE key='2099-05-01|x|bandaza'", (old,))
    assert "LOST" not in home.lost_posters(con, {})  # we have our copy


def test_new_accounts_are_read_apart_from_the_daily_run(con, releases, monkeypatch, tmp_path):
    """Owner, 2026-12-31: "tiene q ser realmente esto algo acoplado a la publicación de cada día por cierto?"."""
    from types import SimpleNamespace as NS
    from agenda import metrics
    monkeypatch.setattr(home, "DIR", tmp_path)
    con.executemany("INSERT INTO accounts(username, status, source, pro, priority, guess, mentions) VALUES (?,?,?,?,?,?,1)", [
        ("revista", "pending", "mention", None, 2, "media"), ("sello", "pending", "mention", None, 2, "label"),
        ("sala", "pending", "mention", None, 3, "venue"), ("cso", "pending", "mention", None, 3, "collective"),
        ("casera", "pending", "mention", 0, 3, "collective"), ("diseno", "pending", "mention", None, 0, "brand"),
        ("leida", "pending", "mention", None, 3, "venue")])
    assert metrics.queues(con) == {"queue": 3, "queue_personal": 1, "queue_rest": 2}
    monkeypatch.setattr(home, "_published", lambda: NS(execute=con.execute, close=lambda: None))
    releases["home"] = {"anon-api-0.jsonl": json.dumps({"u": "leida", "kind": "personal", "at": 1}) + "\n"}
    asked = []

    def many(users):
        asked.extend(users)
        for u in users:
            yield u, ig.Elsewhere(u, False) if u == "cso" else ig.Profile(username=u, via="api")
    monkeypatch.setattr(ig, "fetch_many", many)
    before = con.total_changes
    assert home.scout(log=lambda *a: None) == 3
    assert con.total_changes == before  # nobody's turn to write is needed
    assert asked == ["sala", "cso", "sello", "revista"]  # media last; neither the personal nor the one waiting to be stored

    # stored and published that same day (store.yml): the files only go once the database is out
    assert not home.scouted(con)
    files = dict(releases["home"])
    assert home.ingest(con, log=lambda *a: None, keep=True) == 3 and home.scouted(con)
    assert releases["home"] == files
    assert home.clear(log=lambda *a: None) == len(files)
    got = {r[0]: (r[1], r[2]) for r in con.execute("SELECT username, status, pro FROM accounts")}
    assert got["sala"] == ("ok", 1) and got["cso"] == ("pending", 0) and got["leida"] == ("pending", 0)
    assert releases["home"] == {}


def test_the_daily_run_starts_the_reading_of_new_accounts():
    from agenda.config import ROOT
    daily, scout = ((ROOT / ".github/workflows" / f).read_text() for f in ("daily-run.yml", "scout.yml"))
    assert daily.index("publish.sh") < daily.index("workflow run scout.yml")
    assert "group: writer" not in scout and "publish.sh" not in scout


def test_new_accounts_are_stored_the_same_day_when_nobody_else_writes(releases, monkeypatch, tmp_path):
    """Owner, 2026-12-31: "por qué esperamos al día siguiente?"."""
    from agenda.config import ROOT
    on, by_hand = set(), [False]
    monkeypatch.setattr(home, "_running", lambda w: w in on)
    monkeypatch.setattr(telegram, "busy", lambda: "daily" in on)
    monkeypatch.setattr(telegram, "_edited_by_hand", lambda: by_hand[0])
    monkeypatch.setattr(home, "DATA", tmp_path)
    monkeypatch.setattr(home, "published_stamp", lambda: "hoy")
    quiet = lambda *a: None  # noqa: E731
    releases["home"] = {"anon-1.jsonl": "", "stats-1.json": ""}
    assert not home.ready(quiet)  # only the Mac's: they wait for the day's new accounts
    releases["home"]["anon-api-1.jsonl"] = ""
    assert home.ready(quiet)
    for w in ("scout.yml", "store.yml", "daily"):
        on.add(w)
        assert not home.ready(quiet)
        on.clear()
    (tmp_path / "pulled.txt").write_text("hoy\n")
    assert home.ours(quiet)
    by_hand[0] = True  # ./pull.sh on the Mac: that change goes first
    assert not home.ready(quiet) and not home.ours(quiet)
    by_hand[0] = False
    (tmp_path / "pulled.txt").write_text("ayer\n")  # somebody published meanwhile
    assert not home.ours(quiet)
    store, poll = ((ROOT / ".github/workflows" / f).read_text() for f in ("store.yml", "telegram.yml"))
    assert "group: writer" in store and "workflow run store.yml" in poll
    assert store.index("home store") < store.index("home ours || exit 0") < store.index("./publish.sh") < store.index("home clear")
    pull = (ROOT / "pull.sh").read_text()
    assert pull.index("editing.txt") < pull.index('.name=="Publish"') < pull.index("release download data") and "name: Publish" in store


def test_the_checks_keep_claude_calls_of_their_own(con, monkeypatch):
    """31 December 2026, the first day: the new accounts' posts spent all the calls, and duplicates and review didn't run."""
    from agenda import budget
    monkeypatch.setenv("AGENDA_BUDGET_CLAUDE", "300")
    monkeypatch.setitem(budget.LIMITS, "claude", 800)
    seen = {}
    for mod, fn, name in ((cli.home, "ingest", None), (cli.discover, "run", "descubrimiento"), (cli.events, "extract_ig", "extracción"),
                          (cli.orgs, "sync", None), (cli.orgs, "classify", None), (cli.orgs, "translate_notes", None),
                          (cli.styles, "fill", "estilos"), (cli.dupes, "judge", "duplicados"), (cli.review, "run", "revisión"),
                          (cli.db, "posters_from_posts", None), (cli.db, "fix_images", None), (cli.posters, "fetch", None)):
        monkeypatch.setattr(mod, fn, lambda *a, name=name, **k: seen.__setitem__(name, budget.limit("claude")))
    cli.store(con, log=lambda *a: None)
    assert seen["extracción"] == 300 and seen["duplicados"] == seen["revisión"] == 300 + cli.CHECKS


def test_an_account_claude_skips_is_asked_again(con, monkeypatch):
    """31 December 2026: 8 accounts Claude had left out of its answers (Vigo Metalheads, Visor Fest) were never judged again."""
    from agenda import classify
    con.execute("DELETE FROM accounts")
    old = time.time() - 86400
    con.executemany("INSERT INTO accounts(username, source, status, note, classified_at) VALUES (?,'mention','ok',?,?)",
                    [("sala", None, None), ("saltada", None, None), ("vieja", "sin clasificar", old), ("muda", None, None)])
    asked = []

    def ask(prompt, schema, **k):
        users = [u for u in ("sala", "saltada", "vieja", "muda") if f'"username": "{u}"' in prompt]
        asked.append(users)
        return {"items": [{"username": u, "kind": "venue", "country": "ES", "province": "Madrid", "city": "", "genres": [], "fit": 2,
                           "note": "", "doubt": "", "doubt_about": "none"}
                          for u in users if u != "muda" and (u != "saltada" or len(users) == 1)]}
    monkeypatch.setattr(classify.llm, "ask", ask)
    classify.classify_pending(con)
    got = dict(con.execute("SELECT username, kind FROM accounts").fetchall())
    assert got == {"sala": "venue", "saltada": "venue", "vieja": "venue", "muda": None}
    assert len(asked) == 3  # the batch, and each skipped one alone
    classify.classify_pending(con)
    assert len(asked) == 3  # not again until another day


def test_the_mac_keeps_places_for_accounts_never_read(con, monkeypatch):
    """Owner, 2026-12-31: "reserva 40 para cuentas nuevas"."""
    monkeypatch.setattr(home, "NEW", 2)
    con.executemany("INSERT INTO accounts(username, status, source, pro, kind, fit, country, last_fetched) VALUES (?,'ok','seed',0,'venue',2,'ES',?)",
                    [(f"seguida{i}", i) for i in range(6)])
    con.executemany("INSERT INTO accounts(username, status, source, pro, priority, guess) VALUES (?,'pending','mention',0,3,'collective')",
                    [(f"nueva{i}",) for i in range(3)])
    got = home.due(con, {}, room=5)
    assert [u[:-1] for u in got] == ["seguida"] * 3 + ["nueva"] * 2
    assert len(home.due(con, {}, room=20)) == 9 and home.due(con, {}, room=0) == []
    con.execute("DELETE FROM accounts WHERE username LIKE 'nueva%'")
    assert len(home.due(con, {}, room=5)) == 5  # places nobody new needs go to the followed ones
