"""Figures about how the project runs, one row per day, for the owner's Grafana (owner, 2026-12-16).

Grafana Cloud's free plan keeps metrics 14 days only, so nothing is sent to it: the history lives here
(data/metrics.db, apart from agenda.db so counting never waits for its writer) and every publish uploads it
whole as metrics.json to the repo's `metrics` branch, which Grafana's Infinity data source reads. That file
is public: counts only, never names, messages or error texts.

`count` and `put` are called from the crawlers and must never break them.
"""
from __future__ import annotations

import base64
import datetime as dt
import json
import re
import sqlite3
import threading
import subprocess
import time
import unicodedata
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path

from .config import DATA, MERGED_STYLES, ROOT, STYLES

FILE = DATA / "metrics.db"
LOGS = ROOT / "logs"
REPO, BRANCH = "MiguelSR/agenda-cultural", "metrics"
SCHEMA = """
CREATE TABLE IF NOT EXISTS daily (day TEXT, name TEXT, value REAL, est INTEGER DEFAULT 0, PRIMARY KEY (day, name));
CREATE TABLE IF NOT EXISTS deploys (id INTEGER PRIMARY KEY, at TEXT, event TEXT, minutes REAL, ok INTEGER);
CREATE TABLE IF NOT EXISTS progress (id INTEGER PRIMARY KEY CHECK (id=1), done INTEGER, total INTEGER, at REAL);
CREATE TABLE IF NOT EXISTS step_progress (name TEXT PRIMARY KEY, done INTEGER, total INTEGER, at REAL);
"""
EVENT_ES = {"push": "código", "workflow_dispatch": "datos", "schedule": "madrugada"}


def _open():
    FILE.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(FILE, timeout=10)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con


def today() -> str:
    return dt.date.today().isoformat()


def count(name: str, n: float = 1) -> None:
    """Add n to today's figure (a figure estimated from the logs gives way to the real count)."""
    try:
        with closing(_open()) as con, con:
            con.execute("INSERT INTO daily VALUES (?,?,?,0) ON CONFLICT(day, name) DO UPDATE SET"
                        " value=CASE est WHEN 1 THEN 0 ELSE value END + excluded.value, est=0", (today(), name, n))
    except (sqlite3.Error, OSError):
        pass


def put(name: str, value: float, day: str | None = None, est: bool = False) -> None:
    """Set a day's figure. An estimate never replaces a real one."""
    try:
        with closing(_open()) as con, con:
            con.execute("INSERT INTO daily VALUES (?,?,?,?) ON CONFLICT(day, name) DO UPDATE SET"
                        " value=excluded.value, est=excluded.est WHERE est=1 OR excluded.est=0",
                        (day or today(), name, value, int(est)))
    except (sqlite3.Error, OSError):
        pass


def step(name: str, minutes: float, day: str) -> None:
    """How long a step of the daily run took ('agendas de prensa' → step_agendas_de_prensa)."""
    put("step_" + plain(name), round(minutes, 1), day)


# the daily run's step this thread is doing: two go at once since 2026-12-21 (__main__.daily's lanes)
CURRENT = threading.local()


def progress(done: int, total: int) -> None:
    """How far the step under way is (live.py). 0 of 0: a step that doesn't say."""
    try:
        with closing(_open()) as con, con:
            con.execute("INSERT OR REPLACE INTO progress VALUES (1,?,?,?)", (done, total, time.time()))
            if name := getattr(CURRENT, "step", None):
                con.execute("INSERT OR REPLACE INTO step_progress VALUES (?,?,?,?)", (name, done, total, time.time()))
    except (sqlite3.Error, OSError):
        pass


def source(kind: str | None) -> str:
    """conciertos.club is one more website, not a source apart (owner, 2026-12-16)."""
    return "web" if kind in (None, "", "cc") else kind


# --- gathered when publishing ---------------------------------------------------------------------------------

STAMP = r"(\d{4}-\d\d-\d\d) (\d\d:\d\d)"


def from_logs(folder: Path | None = None) -> None:
    """The daily run's length, from its log; and Instagram's requests for the days before they were counted
    (estimated: the API gives up to 25 posts, the anonymous page up to 12). On GitHub the log only has '== inicio …'
    (the Mac's also a line with the bare time): not read until 2026-12-26, a week without the figure."""
    for f in sorted((folder or LOGS).glob("daily-*.log")):
        day, text = f.stem.removeprefix("daily-"), f.read_text(errors="replace")
        start, end = re.search(rf"^== (?:inicio )?{STAMP}", text, re.M), re.search(rf"^publicado {STAMP}", text, re.M)
        if start and end:
            a, b = (dt.datetime.fromisoformat(f"{m[1]} {m[2]}") for m in (start, end))
            put("run_hours", round((b - a).total_seconds() / 3600, 2), day)
        posts = [int(n) for n in re.findall(r"^  ✓ \S+: (\d+) posts", text, re.M)]
        if posts:
            api = sum(n > 12 for n in posts)
            put("ig_api", api, day, est=True)
            put("ig_anon", len(posts) - api, day, est=True)


def note_deploys(runs: list[dict]) -> None:
    """GitHub's finished deploys (`gh run list`): when, why and how long."""
    with closing(_open()) as m, m:
        for r in runs:
            if r.get("conclusion") not in ("success", "failure"):
                continue
            a, b = (dt.datetime.fromisoformat(r[k].replace("Z", "+00:00")) for k in ("startedAt", "updatedAt"))
            m.execute("INSERT OR REPLACE INTO deploys VALUES (?,?,?,?,?)",
                      (r["databaseId"], r["startedAt"], EVENT_ES.get(r["event"], r["event"]),
                       round((b - a).total_seconds() / 60, 1), int(r["conclusion"] == "success")))


def queues(con) -> dict[str, int]:
    """Accounts waiting for their first read, by turn (owner, 2026-12-31, on the one line that never fell: "esto no baja ni a tiros"):
    those that look like organisers, the personal ones only the Mac can read, and the doubtful ones and media, last."""
    got = dict.fromkeys(("queue", "queue_personal", "queue_rest"), 0)
    for name, n in con.execute("SELECT CASE WHEN pro=0 THEN 'queue_personal' WHEN priority>=3 THEN 'queue' ELSE 'queue_rest' END,"
                               " COUNT(*) FROM accounts WHERE status='pending' AND priority>=2 GROUP BY 1").fetchall():
        got[name] = n
    return got


def snapshot(con, day: str | None = None, est: bool = False) -> None:
    """The state of the agenda and the network at the end of a day."""
    day = day or today()
    q = lambda sql, *a: con.execute(sql, a).fetchone()[0] or 0
    save = lambda name, value: put(name, value, day, est)
    up = "FROM events WHERE date>=? AND COALESCE(fit,1)>=1"
    save("upcoming", q(f"SELECT COUNT(*) {up}", day))
    save("with_image", q(f"SELECT COUNT(*) {up} AND COALESCE(image_url,'')<>''", day))
    save("core", q(f"SELECT COUNT(*) {up} AND fit=3", day))
    by = Counter()
    for (sources,) in con.execute(f"SELECT sources {up}", (day,)):
        by.update({source(x.get("type")) for x in json.loads(sources or "[]")})
    for src, n in by.items():
        save(f"upcoming_{src}", n)
    for status, n in con.execute("SELECT status, COUNT(*) FROM accounts GROUP BY 1").fetchall():
        save(f"accounts_{status}", n)
    for name, n in queues(con).items():
        save(name, n)
    if day == today():  # people following a search on Telegram (follow.py): the Worker's count, today only
        from . import follow
        if (tg := follow.stats()):
            save("tg_users", tg.get("users") or 0)
            save("tg_searches", tg.get("searches") or 0)
            for r in tg.get("sent") or []:  # messages sent, every day the Worker still counts (a day's figure grows)
                put(f"tg_sent_{r['kind']}", r["n"], r["day"])
    save("db_mb", round(q("SELECT page_count*page_size FROM pragma_page_count(), pragma_page_size()") / 1e6, 1))


def _by_day(con, sql: str) -> dict:
    try:
        return {r[0]: r[1] for r in con.execute(sql) if r[0]}
    except sqlite3.OperationalError:  # a table that isn't there yet
        return {}


NEW_DAYS = 7
# The shows that came in (db.upsert_event writes the day and what brought them), shown and not past already. A duplicate
# joined later goes; a venue or name corrected doesn't make a show new again. Without `born`: there before 2026-12-07.
NEW = "FROM events WHERE born<>'' AND date>=born AND COALESCE(fit,1)>=1"
# as the site's English version (STYLE_EN in the template); provinces keep their names
STYLE_EN = {"Indie / Alternativo": "Indie / Alternative", "Electrónica / Experimental": "Electronic / Experimental",
            "Folk / Cantautor": "Folk / Singer-songwriter", "Otros": "Other", "Latina": "Latin", "Clásica": "Classical", "Sin estilo": "No style",
            "Sin provincia": "No province"}


# The series of the stacked bars: always the same ones, so that each keeps its colour; the others go in "rest".
DAY_PROVINCES = ["Madrid", "Barcelona", "Zaragoza", "Valencia", "Bizkaia", "Granada", "Málaga", "Sevilla", "A Coruña",
                 "Asturias"]
DAY_STYLES = ["metal", "punk", "rock", "indie", "electronica", "jazz", "folk", "hiphop", "flamenco", "clasica"]



def styles_of(genres: str | None) -> set[str]:
    """A show's styles as the dashboards count them: punk and hardcore are one (owner, 2026-12-16), also before the
    stored ones are joined (db.merge_styles)."""
    return {MERGED_STYLES.get(g, g) for g in json.loads(genres or "[]")}


def _same_name(c: Counter) -> Counter:
    """'Valencia' and 'València' are one (owner, 2026-12-20: "no te fijes en las tildes"), shown as the commonest spelling."""
    groups: dict[str, Counter] = defaultdict(Counter)
    for name, k in c.items():
        groups[plain(name)][name] += k
    return Counter({g.most_common(1)[0][0]: sum(g.values()) for g in groups.values()})


def plain(name: str) -> str:
    """'A Coruña' → a_coruna: the figures' keys."""
    return re.sub(r"\W+", "_", unicodedata.normalize("NFKD", name.lower()).encode("ascii", "ignore").decode())


def spread(con) -> dict[str, list]:
    """Upcoming shown shows by style and by province, the most first. A show of two styles counts in both."""
    n = {"styles": Counter(), "provinces": Counter()}
    for genres, province in con.execute("SELECT genres, province FROM events WHERE date>=? AND COALESCE(fit,1)>=1",
                                        (today(),)):
        n["styles"].update({STYLES.get(g, g) for g in styles_of(genres)} or {"Sin estilo"})
        n["provinces"][province or "Sin provincia"] += 1
    return {k: [{"name": a, "name_en": STYLE_EN.get(a, a), "shows": b}
                for a, b in sorted(c.items(), key=lambda x: (-x[1], x[0]))] for k, c in n.items()}


def new_by_day(con) -> list[dict]:
    """The shows that came in on each of the last 7 days, by province and by style (owner, 2026-12-16). Those already
    past count too, or the older days would shrink."""
    days = [(dt.date.today() - dt.timedelta(days=i)).isoformat() for i in reversed(range(NEW_DAYS))]
    rows = {d: Counter({f"prov_{plain(p)}": 0 for p in [*DAY_PROVINCES, "rest"]}
                       | {f"style_{g}": 0 for g in [*DAY_STYLES, "rest", "none"]}) for d in days}
    for born, genres, province in con.execute(f"SELECT born, genres, province {NEW}"):
        if (row := rows.get(born)) is None:
            continue
        row["prov_" + (plain(province) if province in DAY_PROVINCES else "rest")] += 1
        styles = styles_of(genres) - {"otros"} or {"none"}
        row.update({"style_" + (g if g in DAY_STYLES or g == "none" else "rest") for g in styles})
    return [{"day": f"{int(d[8:])}/{int(d[5:7])}", **rows[d]} for d in days]


def instagram(con, items: list[dict]) -> dict:
    """The shows recommended on Instagram (owner, 2026-12-20: "géneros que pongo en Instagram, ciudades…"): published
    or scheduled, not dropped; each show once, by style, province and town. And posts and stories published by day."""
    shows, per_day = {}, defaultdict(Counter)
    for i in items:
        if i.get("dropped") or i.get("paused"):
            continue
        if i["key"].split("|")[1:2] == ["libre"]:  # the owner's own posts aren't shows (insta.free)
            if i.get("done"):
                per_day[i["at"][:10]]["ig_" + ("posts" if i["kind"] == "post" else "stories")] += 1
            continue
        shows.setdefault(i["key"], i)
        if i.get("done"):
            per_day[i["at"][:10]]["ig_" + ("posts" if i["kind"] == "post" else "stories")] += 1
    n = {"ig_styles": Counter(), "ig_provinces": Counter(), "ig_cities": Counter(), "ig_venues": Counter()}
    for key in shows:
        r = con.execute("SELECT genres, province, city, venue FROM events WHERE key=?", (key,)).fetchone()
        genres, province, city, venue = r if r else (None, None, None, None)
        n["ig_venues"][venue or "Sin sala"] += 1
        n["ig_styles"].update({STYLES.get(g, g) for g in styles_of(genres) - {"otros"}} or {"Sin estilo"})
        n["ig_provinces"][province or "Sin provincia"] += 1
        n["ig_cities"][city or province or "Sin ciudad"] += 1
    out = {k: [{"name": a, "name_en": STYLE_EN.get(a, a), "shows": b}
               for a, b in sorted(_same_name(c).items(), key=lambda x: (-x[1], x[0]))] for k, c in n.items()}
    out["ig_recommended"] = len(shows)
    out["per_day"] = per_day
    return out


def export(con) -> dict:
    """Everything Grafana reads: one object per day (a figure nobody took that day is missing, not 0)."""
    days: dict[str, dict] = defaultdict(dict)
    with closing(_open()) as m:
        for r in m.execute("SELECT day, name, value FROM daily"):
            days[r["day"]][r["name"]] = r["value"]
        deploys = [{"at": r["at"], "event": r["event"], "minutes": r["minutes"], "ok": r["ok"],
                    **{f"min_{k}": r["minutes"] for k in ("push", "workflow_dispatch", "schedule")
                       if EVENT_ES[k] == r["event"]}}
                   for r in m.execute("SELECT * FROM deploys ORDER BY at")]
    for day, by, n in con.execute(f"SELECT born, born_by, COUNT(*) {NEW} GROUP BY 1, 2"):
        days[day][f"new_{by}"] = n
        days[day]["new_events"] = days[day].get("new_events", 0) + n
    for name in ("orgs", "directory", "sites_read"):
        for d, n in _by_day(con, f"SELECT day, {name} FROM growth").items():
            days[d][name] = n
    local = "date({}, 'unixepoch', 'localtime')"
    for name, sql in {
        "new_accounts": f"SELECT {local.format('classified_at')}, COUNT(*) FROM accounts GROUP BY 1",
        "new_directory": f"SELECT {local.format('found_at')}, COUNT(*) FROM orgs WHERE fit>=2 GROUP BY 1",
        "corrections": f"SELECT {local.format('at')}, COUNT(*) FROM review_log WHERE op<>'flag' GROUP BY 1",
        "dupes": f"SELECT {local.format('at')}, COUNT(*) FROM dupe_pairs WHERE same=1 GROUP BY 1",
    }.items():
        for d, n in _by_day(con, sql).items():
            days[d][name] = n
    try:
        lines = (DATA / "llm_usage.jsonl").read_text().split("\n")
    except OSError:
        lines = []
    for line in lines:
        try:
            u = json.loads(line)
        except ValueError:
            continue
        row = days[dt.date.fromtimestamp(u["t"]).isoformat()]
        row["claude_calls"] = row.get("claude_calls", 0) + 1
        row["claude_in"] = row.get("claude_in", 0) + (u.get("in") or 0)
        row["claude_out"] = row.get("claude_out", 0) + (u.get("out") or 0)
    try:
        from . import insta
        ig = instagram(con, insta.schedule_get())
    except Exception as e:  # noqa: BLE001 - the rest of the metrics all the same
        print(f"  métricas: sin lo de Instagram ({e})")
        ig = {"ig_styles": [], "ig_provinces": [], "ig_cities": [], "ig_recommended": 0, "per_day": {}}
    for d, c in ig.pop("per_day").items():
        days[d].update(c)
    try:
        from . import ig_stats
        stats = ig_stats.load()
        ig["ig_media"] = ig_stats.rows(con, stats, insta.schedule_get())
        for d, n in stats["followers"].items():
            days[d]["ig_followers"] = n
    except Exception as e:  # noqa: BLE001 - the rest of the metrics all the same
        print(f"  métricas: sin las cifras de Instagram ({e})")
        ig["ig_media"] = []
    days[today()]["ig_recommended"] = ig.pop("ig_recommended")
    names = sorted({n for d in days.values() for n in d})
    # every key in every row: a column is there even when its first days have no figure
    return {"updated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "days": [{"day": f"{d}T00:00:00Z", **{n: days[d].get(n) for n in names}} for d in sorted(days)],
            "deploys": deploys, "new_by_day": new_by_day(con), **spread(con), **ig}


# --- upload -----------------------------------------------------------------------------------------------------

def _gh(*args, body: dict | None = None):
    cmd = ["gh", *args] + (["--input", "-"] if body is not None else [])
    r = subprocess.run(cmd, input=json.dumps(body) if body is not None else None, capture_output=True, text=True,
                       timeout=120)
    if r.returncode:
        raise RuntimeError(f"gh {args[0]} {args[1]}: {r.stderr.strip()[:200]}")
    return json.loads(r.stdout or "null")


def upload(data: dict) -> None:
    """metrics.json in a branch of its own, with no history in common with main (a commit there deploys nothing)."""
    content, api = json.dumps(data, ensure_ascii=False), f"repos/{REPO}"
    try:
        sha = _gh("api", f"{api}/contents/metrics.json?ref={BRANCH}")["sha"]
    except RuntimeError as e:
        if "404" not in str(e):
            raise
        tree = _gh("api", f"{api}/git/trees", body={"tree": [
            {"path": "metrics.json", "mode": "100644", "type": "blob", "content": content}]})
        commit = _gh("api", f"{api}/git/commits", body={"message": "Metrics", "tree": tree["sha"], "parents": []})
        _gh("api", f"{api}/git/refs", body={"ref": f"refs/heads/{BRANCH}", "sha": commit["sha"]})
        return
    _gh("api", "-X", "PUT", f"{api}/contents/metrics.json", body={
        "message": "Metrics", "branch": BRANCH, "sha": sha,
        "content": base64.b64encode(content.encode()).decode()})


def run(con, publish: bool) -> None:
    from_logs()
    snapshot(con)
    if publish:
        try:
            note_deploys(_gh("run", "list", "-R", REPO, "-w", "daily.yml", "-L", "300", "--json",
                             "databaseId,event,startedAt,updatedAt,conclusion"))
        except (RuntimeError, OSError, ValueError, subprocess.TimeoutExpired) as e:
            print(f"  métricas: sin la lista de despliegues ({e})")
    data = export(con)
    (DATA / "metrics.json").write_text(json.dumps(data, ensure_ascii=False, indent=1))
    if publish:
        upload(data)
    print(f"métricas: {len(data['days'])} días, {len(data['deploys'])} despliegues{', publicadas' if publish else ''}")
