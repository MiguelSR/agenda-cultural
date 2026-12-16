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


def test_new_shows_leave_out_the_first_look_past_and_hidden(con):
    event(con, "a", "2099-01-01")
    metrics.note_new(con, "2026-12-16")
    event(con, "b", "2099-01-02"); event(con, "c", "2099-01-03", fit=0); event(con, "d", "2020-01-01")
    metrics.note_new(con, "2026-12-17")
    metrics.note_new(con, "2026-12-18")
    days = {d["day"][:10]: d["new_events"] for d in metrics.export(con)["days"]}
    assert days == {"2026-12-17": 1}


def test_run_length_and_requests_from_the_log(con, tmp_path):
    (tmp_path / "daily-2026-12-15.log").write_text(
        "== en cola 2026-12-15 05:31:00\n== inicio 2026-12-15 05:32:01\n== 2026-12-15 05:32\n"
        "  ✓ una: 25 posts, 10 seguidores\n  ✓ dos: 12 posts, 10 seguidores\n  ✓ tres: 12 posts, 9 seguidores\n"
        "publicado 2026-12-15 11:02:58\n")
    metrics.from_logs(tmp_path)
    r = row(con, "2026-12-15")
    assert (r["run_hours"], r["ig_api"], r["ig_anon"]) == (5.5, 1, 2)


def test_coverage_and_sources(con):
    event(con, "a", "2099-01-01", sources='[{"type": "cc"}, {"type": "ig"}]')
    event(con, "b", "2099-01-01", sources='[{"type": "cc"}]')
    metrics.snapshot(con)
    r = row(con)
    assert (r["upcoming"], r["upcoming_cc"], r["upcoming_ig"], r["cc_coverage"]) == (2, 2, 1, 50)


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


def test_dashboard_file_is_the_tools_and_reads_known_figures():
    spec = importlib.util.spec_from_file_location("gd", ROOT / "tools" / "grafana-dashboard.py")
    gd = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gd)
    assert json.loads((ROOT / "grafana" / "dashboard.json").read_text()) == gd.build()
    main = (ROOT / "agenda" / "__main__.py").read_text()
    names = {metrics.unicodedata.normalize("NFKD", n).encode("ascii", "ignore").decode().replace(" ", "_").replace(".", "_")
             for n in metrics.re.findall(r'\("([^"]+)", lambda', main)}
    assert set(gd.STEPS) <= names
    # two series of a panel never share a colour (the first render: two greens in most of them)
    for p in gd.build()["panels"]:
        if p["type"] == "timeseries":
            colors = [o["properties"][0]["value"]["fixedColor"] for o in p["fieldConfig"]["overrides"]]
            assert len(set(colors)) == len(p["targets"][0]["columns"]) - 1, p["title"]
