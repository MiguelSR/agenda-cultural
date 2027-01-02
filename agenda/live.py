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
STEPS = {"avisos de Telegram": "Telegram tips",
         "cuentas personales": "Instagram: personal accounts", "instagram": "Instagram", "descubrimiento": "Discovery",
         "conciertos.club": "conciertos.club", "radar": "Radar",
         "webs": "Websites", "imágenes de webs": "Website images", "entradas": "Tickets", "páginas borradas": "Removed pages",
         "agendas de prensa": "Press listings", "union25": "union25", "venta oficial": "Venta Oficial", "guía del rock": "Guía del Rock",
         "extracción": "Extraction", "hoja de Muse": "Muse's sheet", "red": "Network",
         "estilos": "Styles", "duplicados": "Duplicates", "revisión": "Review", "carteles": "Posters",
         "clasificación": "Classification", "organizaciones sin actividad": "Quiet organisations",
         "citas en asistentes": "Cited by assistants",
         "web": "Building the site", "publicar": "Publishing", "despliegue": "Deploy on GitHub"}
# steps that go at once, a lane each (__main__.run_lanes; owner, 2026-12-21): Meta's API and the websites
LANES = (("cuentas personales", "instagram", "descubrimiento"),
         ("conciertos.club", "radar", "webs", "imágenes de webs", "entradas", "páginas borradas", "agendas de prensa", "union25",
          "venta oficial", "guía del rock"),
         ("extracción",))  # as the posts come, until the others end (owner, 2026-12-22)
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


def _marks(word: str, log: str) -> dict[str, dt.datetime]:
    """'-> instagram 2026-12-21 05:33:10': when each step started (->) or ended (<-), run_step's stamps."""
    return {m[1]: dt.datetime.fromisoformat(m[2]) for m in re.finditer(rf"^{word} (.+?) (\d{{4}}-\d\d-\d\d \d\d:\d\d:\d\d)$", log, re.M)
            if m[1] in STEPS}


def state(log: str, now: dt.datetime) -> dict | None:
    """The run in this log text, as Grafana shows it. None: it hasn't started."""
    log = "== inicio" + log.rpartition("== inicio")[2]  # `--force`: the day's last run
    start = _stamp("== inicio", log)
    if not start:
        return None
    day = start.date().isoformat()
    seen = [n for n in re.findall(r"^-- (.+)$", log, re.M) if n in STEPS]
    began_at, ended_at = _marks("->", log), _marks("<-", log)
    published, deployed = _stamp("publicado", log), _stamp("despliegue terminado", log)
    # publish.sh's own refusal only: the review's lines say "no se publica" of a tribute (2026-12-21: Grafana showed
    # the publishing step as failed though it had gone well)
    refused = bool(re.search(r"^publish: .*no se publica", log, re.M))
    with closing(metrics._open()) as m:
        took, usual = _minutes(m, seen, day), _usual(m, day)
        part = m.execute("SELECT done, total, at FROM progress").fetchone()
        parts = {r["name"]: r for r in m.execute("SELECT name, done, total, at FROM step_progress")}
        n = dict(m.execute("SELECT name, value FROM daily WHERE day=? AND name LIKE 'ig_%'", (day,)).fetchall())
    if began_at:  # stamped steps (2026-12-21 on): two may be running at once
        running = [s for s in STEPS if s in began_at and s not in ended_at]
        for s in running:
            took.pop(s, None)
        began = {s: began_at[s] for s in running}
        done = {s for s in STEPS if s in ended_at}
        after_web = ended_at.get("web")
    else:  # an older log: one step after another, only the last unfinished
        last = seen[-1] if seen else None
        running = [last] if last else []
        began = {last: start + dt.timedelta(minutes=sum(took.get(x, 0) for x in seen[:-1]))} if last else {}
        done = set(seen[:-1])
        after_web = None
        if last == "web" and took.get("web") is not None:
            running, done, after_web = [], done | {"web"}, began["web"] + dt.timedelta(minutes=took["web"])
        elif last:
            took.pop(last, None)
    # after the site is built: publish.sh's two steps
    if not running and after_web and not published:
        running, began = ["publicar"], {"publicar": after_web}
    if published:
        took["publicar"] = max(0, (published - after_web).total_seconds() / 60) if after_web else 0
        done |= {"publicar"}
        running, began = (["despliegue"], {"despliegue": published}) if not deployed else ([], {})
    if deployed:
        took["despliegue"] = (deployed - published).total_seconds() / 60 if published else 0
        done |= {"despliegue"}
    if deployed or refused:
        running = []
    elapsed = {s: max(0.0, (now - began[s]).total_seconds() / 60) for s in running}

    def done_of(s):
        r = parts.get(s) or (part if len(running) == 1 else None)
        return r if r and r["total"] and r["at"] >= began[s].timestamp() - 60 else None

    def left(step: str) -> float:
        if step in done or step in took:
            return 0
        if step not in running:
            return usual.get(step, 0)
        d = done_of(step)
        if d and d["done"] >= 5:
            return elapsed[step] * (d["total"] - d["done"]) / d["done"]
        return max(usual.get(step, 0) - elapsed[step], 0)

    over, names = not running and bool(deployed or refused), list(STEPS)
    # the lanes go at once: what is left of them is the longer lane's
    lanes = [sum(map(left, ln)) for ln in LANES]
    todo = 0 if over else sum(left(x) for x in names if not any(x in ln for ln in LANES)) + max(lanes)
    spent = sum(took.values()) + sum(elapsed.values())
    known = len(usual) > len(STEPS) // 2  # the first day there is nothing to compare with
    at = names.index(running[0]) if running else len(names) if over else 0
    percent = 100 if over else min(99, round(100 * spent / (spent + todo))) if known and spent else round(100 * at / len(names))
    rows = []
    for i, s in enumerate(names):
        bad = re.search(rf"^  ✗ {re.escape(s)}: ", log, re.M) or (s == "publicar" and refused) or \
            (s == "despliegue" and "con fallo" in log)
        cut = re.search(rf"^  · {re.escape(s)}: tope diario", log, re.M)
        finished = s in done
        st = "en marcha" if s in running else "falló" if bad else "a medias" if cut else "hecho" if finished else "pendiente"
        if over and refused and s == "despliegue":
            st = "pendiente"
        name = SHOWN.get(s, s[0].upper() + s[1:] if s not in ("conciertos.club", "union25") else s)
        d = done_of(s) if s in running else None
        rows.append({"n": i + 1, "step": name, "step_en": STEPS[s], "state": st, "state_en": STATE_EN[st],
                     "minutes": round(elapsed[s] if s in running else took[s], 1) if s in running or s in took else None,
                     "usual": round(usual[s], 1) if s in usual else None,
                     "part": f"{d['done']} / {d['total']}" if d else ""})
    if over:
        es, en = ("Terminado", "Finished") if deployed and "con fallo" not in log else ("Terminado con fallos", "Finished with failures")
        end = deployed or now
    else:
        rs = [rows[names.index(x)] for x in running] or [rows[at]]
        es = " + ".join(r["step"] for r in rs) + f" ({at + 1} de {len(names)})"
        en = " + ".join(r["step_en"] for r in rs) + f" ({at + 1} of {len(names)})"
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
