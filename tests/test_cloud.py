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
    monkeypatch.setattr(ig, "FULL_WAIT", 0.01)
    calls = []

    def fetch(u):
        calls.append(u)
        if len(calls) < 3:
            raise igapi.Full("límite horario de Meta al 92%")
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
    monkeypatch.setattr(telegram, "_on_github", lambda: True)
    monkeypatch.setattr(telegram, "_poll", lambda log: pytest.fail("polled on the Mac"))
    assert telegram.poll(log=lambda *a: None) == 0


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


def test_the_daily_run_splits_in_two_at_extraction(monkeypatch, con):
    ran = []
    for mod, fn in [("telegram", "process"), ("cc", "update"), ("events", "update_radar"), ("home", "ingest"),
                    ("discover", "run"), ("events", "extract_ig")]:
        monkeypatch.setattr(getattr(cli, mod), fn, lambda *a, _n=fn, **k: ran.append(_n))
    monkeypatch.setattr(cli, "refresh", lambda *a: ran.append("refresh"))
    monkeypatch.setattr(cli.db, "connect", lambda: con)
    monkeypatch.setattr(cli.metrics, "step", lambda *a: None)
    cli.main(["daily", "--part", "1"])
    assert ran == ["process", "update", "update_radar", "ingest", "refresh", "run"]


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
    assert "refresh(con, REFRESH_API if ig.NO_ANON else a.max)" in src
