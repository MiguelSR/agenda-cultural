"""How today's run is going, for the owner's Grafana (owner, 2026-12-17: "métricas en tiempo real").

`agenda live --pid N` runs beside the daily run (run-daily.sh starts it) until that process ends. It only reads: the
run's log says which step it is at, data/metrics.db how long the others took and how far this one is
(`metrics.progress`). Every 5 minutes, or sooner when the step changes, live.json goes to the `live` branch, always one single commit. GitHub serves it
up to 5 minutes old. That file is public: step names and counts only, never names of accounts or error texts.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import sqlite3
import statistics
import time
from contextlib import closing
from pathlib import Path

from . import budget, metrics
from .config import DATA

BRANCH = "live"
EVERY = 300  # GitHub keeps serving the old file for 5 minutes anyway
USUAL_DAYS = 7
# the daily run's steps, in order (a test checks it against __main__), and publish.sh's two
STEPS = {"avisos de Telegram": "Telegram tips", "conciertos.club": "conciertos.club", "radar": "Radar",
         "cuentas personales": "Instagram: personal accounts", "instagram": "Instagram", "descubrimiento": "Discovery", "extracción": "Extraction", "red": "Network",
         "webs": "Websites", "imágenes de webs": "Website images", "entradas": "Tickets",
         "agendas de prensa": "Press listings", "union25": "union25", "venta oficial": "Venta Oficial", "guía del rock": "Guía del Rock",
         "estilos": "Styles", "duplicados": "Duplicates", "revisión": "Review", "carteles": "Posters",
         "clasificación": "Classification", "organizaciones sin actividad": "Quiet organisations",
         "web": "Building the site", "publicar": "Publishing", "despliegue": "Deploy on GitHub"}
SHOWN = {"avisos de Telegram": "Avisos de Telegram", "venta oficial": "Venta Oficial", "cuentas personales": "Instagram: cuentas personales", "web": "Generar la web", "despliegue": "Despliegue en GitHub"}
STATE_EN = {"hecho": "done", "en marcha": "running", "pendiente": "waiting", "falló": "failed", "a medias": "cut short"}


def _minutes(m, names: list[str], day: str) -> dict[str, float]:
    """What each finished step took: filed under the day it started, the next one after midnight."""
    nxt = (dt.date.fromisoformat(day) + dt.timedelta(days=1)).isoformat()
    got = dict(m.execute("SELECT name, value FROM daily WHERE day=? AND name LIKE 'step_%'", (nxt,)).fetchall())
    got |= dict(m.execute("SELECT name, value FROM daily WHERE day=? AND name LIKE 'step_%'", (day,)).fetchall())
    return {n: got[k] for n in names if (k := "step_" + metrics.plain(n)) in got}


def _usual(m, day: str) -> dict[str, float]:
    """The median of each step's last days before this run."""
    out = {}
    for n in STEPS:
        v = [r[0] for r in m.execute("SELECT value FROM daily WHERE name=? AND day<? ORDER BY day DESC LIMIT ?",
                                     ("step_" + metrics.plain(n), day, USUAL_DAYS))]
        if v:
            out[n] = statistics.median(v)
    return out


def _stamp(word: str, text: str) -> dt.datetime | None:
    m = re.search(rf"^{word} {metrics.STAMP}(:\d\d)?", text, re.M)
    return m and dt.datetime.fromisoformat(f"{m[1]} {m[2]}{m[3] or ''}")


def state(log: str, now: dt.datetime) -> dict | None:
    """The run in this log text, as Grafana shows it. None: it hasn't started."""
    log = "== inicio" + log.rpartition("== inicio")[2]  # `--force`: the day's last run
    start = _stamp("== inicio", log)
    if not start:
        return None
    day = start.date().isoformat()
    seen = [n for n in re.findall(r"^-- (.+)$", log, re.M) if n in STEPS]
    published, deployed = _stamp("publicado", log), _stamp("despliegue terminado", log)
    refused = "no se publica" in log
    with closing(metrics._open()) as m:
        took, usual = _minutes(m, seen, day), _usual(m, day)
        part = m.execute("SELECT done, total, at FROM progress").fetchone()
        n = dict(m.execute("SELECT name, value FROM daily WHERE day=?", (day,)).fetchall())
    # only the last step can be unfinished: yesterday's or an earlier run's figure for it doesn't count until the
    # run is past it, i.e. until publish.sh has spoken
    current = seen[-1] if seen else None
    began = start + dt.timedelta(minutes=sum(took.get(s, 0) for s in seen[:-1]))
    if current == "web" and took.get("web") is not None:
        current, began = "publicar", began + dt.timedelta(minutes=took["web"])
    elif current:
        took.pop(current, None)
    if published:
        took["publicar"] = max(0, (published - began).total_seconds() / 60) if current == "publicar" else 0
        current, began = "despliegue", published
    if deployed:
        took["despliegue"] = (deployed - published).total_seconds() / 60 if published else 0
    if deployed or refused:
        current = None
    elapsed = max(0.0, (now - began).total_seconds() / 60)
    done_of = part if part and current and part["total"] and part["at"] >= began.timestamp() - 60 else None

    def left(step: str) -> float:
        if step in took:
            return 0
        if step != current:
            return usual.get(step, 0)
        if done_of and done_of["done"] >= 5:
            return elapsed * (done_of["total"] - done_of["done"]) / done_of["done"]
        return max(usual.get(step, 0) - elapsed, 0)

    over, names = not current and bool(deployed or refused), list(STEPS)
    todo = 0 if over else sum(map(left, names))
    spent = sum(took.values()) + (elapsed if current else 0)
    known = len(usual) > len(STEPS) // 2  # the first day there is nothing to compare with
    at = names.index(current) if current else len(names) if over else 0
    percent = 100 if over else min(99, round(100 * spent / (spent + todo))) if known and spent else round(100 * at / len(names))
    rows = []
    for i, s in enumerate(names):
        bad = re.search(rf"^  ✗ {re.escape(s)}: ", log, re.M) or (s == "publicar" and refused) or \
            (s == "despliegue" and "con fallo" in log)
        cut = re.search(rf"^  · {re.escape(s)}: tope diario", log, re.M)
        st = "en marcha" if s == current else "falló" if bad else "a medias" if cut else "hecho" if i < at else "pendiente"
        if over and refused and s == "despliegue":
            st = "pendiente"
        name = SHOWN.get(s, s[0].upper() + s[1:] if s not in ("conciertos.club", "union25") else s)
        rows.append({"n": i + 1, "step": name, "step_en": STEPS[s], "state": st, "state_en": STATE_EN[st],
                     "minutes": round(elapsed if s == current else took[s], 1) if s == current or s in took else None,
                     "usual": round(usual[s], 1) if s in usual else None,
                     "part": f"{done_of['done']} / {done_of['total']}" if s == current and done_of else ""})
    if over:
        es, en = ("Terminado", "Finished") if deployed and "con fallo" not in log else ("Terminado con fallos", "Finished with failures")
        end = deployed or now
    else:
        r = rows[at]
        es, en = f"{r['step']} ({at + 1} de {len(names)})", f"{r['step_en']} ({at + 1} of {len(names)})"
        end = now + dt.timedelta(minutes=todo) if known else None
    used = budget._read()
    head = {"now": es, "now_en": en, "percent": percent, "day": f"{start.day}/{start.month}", "start": f"{start:%H:%M}",
            "end": f"{end:%H:%M}" if end else "Aún no se sabe", "end_en": f"{end:%H:%M}" if end else "Not known yet",
            "updated": f"{now:%d/%m %H:%M}", "ig": round(n.get("ig_api", 0) + n.get("ig_anon", 0)),
            "claude": used["used"].get("claude", 0) if used["day"] == day else None}
    return {"now": [head], "steps": rows, "_took": {k: took[k] for k in ("publicar", "despliegue") if k in took and over},
            "_day": day}


def new_shows(day: str) -> int | None:
    """Shows that came in since the run's day began, read without ever writing to the agenda's database."""
    try:
        with closing(sqlite3.connect(f"file:{DATA / 'agenda.db'}?mode=ro", uri=True, timeout=10)) as con:
            return con.execute(f"SELECT COUNT(*) {metrics.NEW} AND born>=?", (day,)).fetchone()[0]
    except sqlite3.Error:
        return None


def current(now: dt.datetime | None = None) -> dict | None:
    logs = sorted(metrics.LOGS.glob("daily-*.log"))
    data = state(logs[-1].read_text(errors="replace"), now or dt.datetime.now()) if logs else None
    if not data:
        return None
    day = data.pop("_day")
    for k, v in data.pop("_took").items():  # kept, to know how long they usually take
        metrics.step(k, v, day)
    data["now"][0]["new_events"] = new_shows(day)
    return data


def upload(data: dict) -> None:
    """One commit without history, replaced each time: a hundred a day would only be noise."""
    api = f"repos/{metrics.REPO}"
    tree = metrics._gh("api", f"{api}/git/trees", body={"tree": [
        {"path": "live.json", "mode": "100644", "type": "blob", "content": json.dumps(data, ensure_ascii=False)}]})
    sha = metrics._gh("api", f"{api}/git/commits", body={"message": "Live", "tree": tree["sha"], "parents": []})["sha"]
    try:
        metrics._gh("api", "-X", "PATCH", f"{api}/git/refs/heads/{BRANCH}", body={"sha": sha, "force": True})
    except RuntimeError as e:
        if "422" not in str(e) and "404" not in str(e):
            raise
        metrics._gh("api", f"{api}/git/refs", body={"ref": f"refs/heads/{BRANCH}", "sha": sha})


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def once() -> str | None:
    """Publish how it is going; the step it is at. Never breaks anything: the next try is minutes away."""
    try:
        data = current()
        if data:
            upload(data)
            return data["now"][0]["now"]
    except Exception as e:  # noqa: BLE001 - no network, GitHub down…
        print(f"  progreso: {type(e).__name__}: {str(e)[:120]}")
    return None


def follow(pid: int) -> None:
    last, at = None, 0.0
    while alive(pid):
        try:
            data = current()
            step = data and data["now"][0]["now"]
        except Exception:  # noqa: BLE001
            step = last
        if step != last or time.time() - at >= EVERY:
            once()
            last, at = step, time.time()
        time.sleep(30)
    once()
