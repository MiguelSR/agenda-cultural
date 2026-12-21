"""How today's run is going, for Grafana (agenda/live.py; owner, 2026-12-17)."""
import datetime as dt
import json
import re
from pathlib import Path

import pytest

from agenda import budget, live, metrics

DAY = "2026-12-17"
HEAD = f"== en cola {DAY} 05:31:05\n== inicio {DAY} 05:32:00\ncopia\n== {DAY} 05:32\n"
at = lambda t: dt.datetime.fromisoformat(f"{DAY} {t}")


@pytest.fixture(autouse=True)
def own_files(tmp_path, monkeypatch):
    for m in (metrics, live):
        monkeypatch.setattr(m, "DATA", tmp_path)
    monkeypatch.setattr(metrics, "FILE", tmp_path / "metrics.db")
    monkeypatch.setattr(budget, "FILE", tmp_path / "budget.json")


def rows(d):
    return {r["step_en"]: r for r in d["steps"]}


def history(minutes=10):
    for n in live.STEPS:
        metrics.step(n, minutes, "2026-12-16")


def test_the_steps_are_the_daily_runs():
    main = (Path(live.__file__).parent / "__main__.py").read_text()
    assert [*re.findall(r'\("([^"]+)", lambda', main), "publicar", "despliegue"] == list(live.STEPS)


def test_a_first_day_has_nothing_to_compare_with():
    metrics.step("avisos de Telegram", 2, DAY); metrics.step("conciertos.club", 6, DAY)
    log = HEAD + "-- avisos de Telegram\n-- conciertos.club\n  ✗ conciertos.club: HTTPError: secret-name\n-- radar\n"
    d = live.state(log, at("05:45:00"))
    h, r = d["now"][0], rows(d)
    assert (h["now"], h["now_en"], h["end"], h["start"]) == ("Radar (6 de 24)", "Radar (6 of 24)", "Aún no se sabe", "05:32")
    assert (r["Radar"]["state"], r["Radar"]["minutes"], r["Instagram"]["state"]) == ("en marcha", 5.0, "pendiente")
    assert r["conciertos.club"]["state"] == "falló" and r["Telegram tips"]["state_en"] == "done"
    assert "secret-name" not in json.dumps(d)  # the file is public


def test_the_end_comes_from_other_days_and_from_how_far_the_step_is(monkeypatch):
    history()
    metrics.step("avisos de Telegram", 10, DAY)
    log = HEAD + "-- avisos de Telegram\n-- conciertos.club\n"
    # 4 min into it: 6 left; its lane 8 more steps of 10, the other lane's 3 go meanwhile; then 11 steps of 10
    h = live.state(log, at("05:46:00"))["now"][0]
    assert (h["end"], h["percent"]) == ("09:02", 7)
    monkeypatch.setattr(metrics.time, "time", lambda: at("05:46:00").timestamp())
    metrics.progress(10, 60)  # 4 min for 10: 20 more for the other 50
    d = live.state(log, at("05:46:00"))
    assert d["now"][0]["end"] == "09:16" and rows(d)["conciertos.club"]["part"] == "10 / 60"


def test_publishing_deploying_and_finished():
    history()
    for n in list(live.STEPS)[:-2]:
        metrics.step(n, 10, DAY)
    log = HEAD + "".join(f"-- {n}\n" for n in list(live.STEPS)[:-2])
    assert live.state(log, at("09:14:00"))["now"][0]["now"].startswith("Publicar (23")
    log += f"publicado {DAY} 09:17:00\n"
    assert live.state(log, at("09:19:00"))["now"][0]["now"].startswith("Despliegue en GitHub (24")
    d = live.state(log + f"despliegue terminado {DAY} 09:22:00 --ok\n", at("11:00:00"))
    assert (d["now"][0]["now"], d["now"][0]["percent"], d["now"][0]["end"]) == ("Terminado", 100, "09:22")
    assert d["_took"] == {"publicar": 5.0, "despliegue": 5.0} and {r["state"] for r in d["steps"]} == {"hecho"}
    d = live.state(log + f"despliegue terminado {DAY} 09:22:00 con fallo\n", at("11:00:00"))
    assert (d["now"][0]["now"], rows(d)["Deploy on GitHub"]["state"]) == ("Terminado con fallos", "falló")


def test_a_second_run_of_the_day_starts_again():
    for n in live.STEPS:
        metrics.step(n, 10, DAY)
    log = HEAD + "-- radar\n-- web\n" + f"publicado {DAY} 08:57:00\n== inicio {DAY} 12:00:00\n-- avisos de Telegram\n"
    d = live.state(log, at("12:03:00"))
    assert d["now"][0]["now"].startswith("Avisos de Telegram (1 ") and rows(d)["Radar"]["minutes"] is None


def test_following_ends_with_the_run_and_survives_no_network(monkeypatch):
    said = []
    monkeypatch.setattr(live, "alive", lambda pid: len(said) < 2)
    monkeypatch.setattr(live, "current", lambda: {"now": [{"now": str(len(said))}]})
    monkeypatch.setattr(live, "upload", lambda d: said.append(d) or (_ for _ in ()).throw(RuntimeError("red")))
    monkeypatch.setattr(live.time, "sleep", lambda s: None)
    live.follow(1)
    assert len(said) == 3


def test_two_lanes_at_once(monkeypatch):
    """owner, 2026-12-21: Instagram and the websites go at once; Grafana shows both"""
    history()
    metrics.step("avisos de Telegram", 1, DAY)
    log = (HEAD + f"-- avisos de Telegram\n-> avisos de Telegram {DAY} 05:32:00\n<- avisos de Telegram {DAY} 05:33:00\n"
           f"-- cuentas personales\n-> cuentas personales {DAY} 05:33:00\n-- conciertos.club\n-> conciertos.club {DAY} 05:33:00\n"
           f"<- cuentas personales {DAY} 05:34:00\n-- instagram\n-> instagram {DAY} 05:34:00\n")
    metrics.step("cuentas personales", 1, DAY)
    monkeypatch.setattr(metrics.time, "time", lambda: at("05:44:00").timestamp())
    metrics.CURRENT.step = "instagram"
    metrics.progress(50, 450)
    metrics.CURRENT.step = None
    d = live.state(log, at("05:44:00"))
    r = rows(d)
    assert d["now"][0]["now"] == "Instagram + conciertos.club (3 de 24)"
    assert (r["Instagram"]["state"], r["conciertos.club"]["state"], r["Radar"]["state"]) == ("en marcha", "en marcha", "pendiente")
    assert r["Instagram"]["part"] == "50 / 450" and r["conciertos.club"]["part"] == ""
    assert r["Instagram: personal accounts"]["state"] == "hecho" and r["Instagram"]["minutes"] == 10.0


def test_a_review_line_is_not_a_refused_publish():
    # 2026-12-21: "✓ … | fuera | Es un tributo/versiones, no se publica." made Grafana show "Publicar" as failed
    history()
    for n in list(live.STEPS)[:-2]:
        metrics.step(n, 10, DAY)
    log = HEAD + "".join(f"-- {n}\n" for n in list(live.STEPS)[:-2])
    log += "  ✓ 2027-01-16 Segunda Ronda (Cadillac Solitario) | fuera | Es un tributo/versiones, no se publica.\n"
    log += f"publicado {DAY} 09:17:00\ndespliegue terminado {DAY} 09:22:00 --ok\n"
    d = live.state(log, at("11:00:00"))
    assert d["now"][0]["now"] == "Terminado" and rows(d)["Publishing"]["state"] == "hecho"
    bad = HEAD + "publish: la base de datos no pasa la comprobación; no se publica (copias en el release backups)\n"
    assert rows(live.state(bad, at("06:00:00")))["Publishing"]["state"] == "falló"
