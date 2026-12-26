"""The figures for the owner's Grafana (agenda/metrics.py; owner, 2026-12-16)."""
import importlib.util
import json
from pathlib import Path

import pytest

from agenda import budget, metrics

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def own_files(tmp_path, monkeypatch):
    monkeypatch.setattr(metrics, "FILE", tmp_path / "metrics.db")
    monkeypatch.setattr(metrics, "DATA", tmp_path)


def row(con, day=None):
    day = day or metrics.today()
    return next(d for d in metrics.export(con)["days"] if d["day"].startswith(day))


def event(con, key, date, fit=2, sources='[{"type": "ig"}]'):
    con.execute("INSERT INTO events(key, date, fit, sources) VALUES (?,?,?,?)", (key, date, fit, sources))


def test_counts_add_up_and_replace_an_estimate(con):
    metrics.put("ig_api", 50, est=True)
    metrics.count("ig_api")
    metrics.count("ig_api", 2)
    metrics.put("ig_api", 99, est=True)  # an estimate never replaces the count
    assert row(con)["ig_api"] == 3


def test_a_broken_metrics_file_never_stops_the_crawler(tmp_path, monkeypatch):
    (tmp_path / "bad.db").write_text("not a database, only text" * 50)
    monkeypatch.setattr(metrics, "FILE", tmp_path / "bad.db")
    metrics.count("ig_anon")
    metrics.put("upcoming", 1)


def test_new_shows_by_what_brought_them(con):
    """Owner, 2026-12-16: how many shows the API, the reads without an account and the rest really give."""
    from agenda import db
    con.execute("INSERT INTO posts(shortcode, username, via) VALUES ('AAA','x','api'), ('BBB','y','anon'), ('OLD','z',NULL)")
    con.execute("INSERT INTO accounts(username, pro) VALUES ('z', 1)")
    new = lambda day, name, src: db.upsert_event(con, {"key": f"{day}|{name}", "date": day, "fit": 2, "artists": [name],
                                                       "venue": f"Sala {name}", "title": name, "province": "Granada"}, src)
    ig = lambda code, who: {"type": "ig", "url": f"https://www.instagram.com/p/{code}/", "account": who}
    new("2099-01-01", "Avulsed", ig("AAA", "x")); new("2099-01-02", "Saratoga", ig("BBB", "y"))
    new("2099-01-03", "Nurcry", ig("OLD", "z")); new("2099-01-04", "Haemorrhage", {"type": "cc", "url": "u"})
    new("2020-01-01", "Pasado", ig("AAA", "x"))  # past already: not a new show on the site
    new("2099-01-01", "Avulsed", {"type": "web", "url": "w"})  # a second source doesn't make it new again
    event(con, "before", "2099-01-05")
    r = row(con)
    assert (r["new_events"], r["new_ig_api"], r["new_ig_anon"], r["new_web"]) == (4, 2, 1, 1)


def test_a_joined_duplicate_is_as_old_as_the_first(con):
    from agenda import db
    for key, born, src in (("2099-01-01|a", "2026-12-10", "web"), ("2099-01-01|b", "2026-12-16", "ig")):
        con.execute("INSERT INTO events(key, date, title, artists, venue, province, genres, fit, sources, born, born_by) VALUES"
                    " (?,'2099-01-01','Avulsed','[\"Avulsed\"]','Sala X','Granada','[]',2,?,?,?)",
                    (key, json.dumps([{"type": src, "url": key}] * (2 if src == "ig" else 1)), born, src))
    assert db.dedupe_events(con) == 1
    assert [tuple(r) for r in con.execute("SELECT born, born_by FROM events")] == [("2026-12-10", "web")]


def test_run_length_and_requests_from_the_log(con, tmp_path):
    (tmp_path / "daily-2026-12-15.log").write_text(
        "== en cola 2026-12-15 05:31:00\n== inicio 2026-12-15 05:32:01\n== 2026-12-15 05:32\n"
        "  ✓ una: 25 posts, 10 seguidores\n  ✓ dos: 12 posts, 10 seguidores\n  ✓ tres: 12 posts, 9 seguidores\n"
        "publicado 2026-12-15 11:02:58\n")
    metrics.from_logs(tmp_path)
    r = row(con, "2026-12-15")
    assert (r["run_hours"], r["ig_api"], r["ig_anon"]) == (5.5, 1, 2)


def test_run_length_from_githubs_log(con, tmp_path):
    # owner, 2026-12-26: the panel was empty since the run moved to GitHub, whose log starts otherwise
    (tmp_path / "daily-2026-12-25.log").write_text(
        "== inicio 2026-12-25 05:32:10\n-> radar 2026-12-25 05:33:00\nTerminado\npublicado 2026-12-25 10:02:58\n")
    metrics.from_logs(tmp_path)
    assert row(con, "2026-12-25")["run_hours"] == 4.5


def test_upcoming_by_source(con):
    # owner, 2026-12-16: conciertos.club counts as one more website
    event(con, "a", "2099-01-01", sources='[{"type": "cc"}, {"type": "ig"}]')
    event(con, "b", "2099-01-01", sources='[{"type": "cc"}]')
    event(con, "c", "2099-01-01", sources='[{"type": "cc"}, {"type": "web"}]')  # once, not twice
    metrics.snapshot(con)
    r = row(con)
    assert (r["upcoming"], r["upcoming_web"], r["upcoming_ig"], "upcoming_cc" in r) == (3, 3, 1, False)


def test_deploys_skip_the_cancelled_ones(con):
    run = {"databaseId": 1, "event": "push", "startedAt": "2026-12-16T08:47:00Z", "updatedAt": "2026-12-16T08:48:30Z",
           "conclusion": "success"}
    metrics.note_deploys([run, {**run, "databaseId": 2, "conclusion": "cancelled"}])
    metrics.note_deploys([run])
    (d,) = metrics.export(con)["deploys"]
    assert (d["minutes"], d["min_push"], d["event"]) == (1.5, 1.5, "código")


def test_budget_counts_searches(con, tmp_path, monkeypatch):
    monkeypatch.setattr(budget, "FILE", tmp_path / "budget.json")
    budget.take("websearch")
    assert row(con)["websearch"] == 1


def test_steps_have_plain_names(con):
    metrics.step("guía del rock", 2.04, metrics.today())
    assert row(con)["step_guia_del_rock"] == 2.0


def test_shows_by_style_and_province_all_and_new(con):
    event(con, "old", "2099-01-01")
    event(con, "new", "2099-01-02"); event(con, "hidden", "2099-01-02", fit=0)
    con.execute("UPDATE events SET genres='[\"metal\", \"punk\", \"hardcore\"]', province='Granada' WHERE key='new'")
    con.execute("UPDATE events SET genres='[\"metal\"]', province='Granada' WHERE key='old'")
    con.execute("UPDATE events SET born=?, born_by='web' WHERE key IN ('new','hidden')", (metrics.today(),))
    event(con, "bare", "2099-01-03")
    d = metrics.export(con)
    assert d["styles"][-1]["name_en"] == "No style"
    for x in [x for k in ("styles", "provinces") for x in d[k]]:
        x.pop("name_en")
    assert d["styles"] == [{"name": "Metal", "shows": 2}, {"name": "Punk / Hardcore", "shows": 1}, {"name": "Sin estilo", "shows": 1}]
    *before, today = d["new_by_day"]  # only "new" came in since we note it
    assert len(before) == 6 and not any(v for x in before for k, v in x.items() if k != "day")
    assert {k for k, v in today.items() if v == 1} == {"prov_granada", "style_metal", "style_punk"}
    assert d["provinces"] == [{"name": "Granada", "shows": 2}, {"name": "Sin provincia", "shows": 1}]


def test_dashboard_file_is_the_tools_and_reads_known_figures():
    spec = importlib.util.spec_from_file_location("gd", ROOT / "tools" / "grafana-dashboard.py")
    gd = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gd)
    for name in gd.BOARDS:
        assert json.loads((ROOT / "grafana" / f"{name}.json").read_text()) == gd.build(name)
    assert list(gd.DAY_STYLES) == [*metrics.DAY_STYLES, "rest", "none"]
    assert list(gd.DAY_PROVINCES) == [*map(metrics.plain, metrics.DAY_PROVINCES), "rest"]
    main = (ROOT / "agenda" / "__main__.py").read_text()
    names = {metrics.unicodedata.normalize("NFKD", n).encode("ascii", "ignore").decode().replace(" ", "_").replace(".", "_")
             for n in metrics.re.findall(r'\("([^"]+)", lambda', main)}
    assert set(gd.STEPS) <= names
    # two series of a panel never share a colour (the first render: two greens in most of them)
    for p in [p for name in gd.BOARDS for p in gd.build(name)["panels"]]:
        if p["type"] not in ("row", "table") and p["fieldConfig"]["overrides"]:
            colors = [o["properties"][0]["value"]["fixedColor"] for o in p["fieldConfig"]["overrides"]]
            assert len(set(colors)) == len(p["targets"][0]["columns"]) - 1, p["title"]
