"""The Mac's anonymous Instagram lane (owner, 2026-12-18: "no quiero depender de mi ordenador… dejemos por ahora solo
las de instagram no profesionales").

The daily run is on GitHub (.github/workflows/daily-run.yml), where Meta's API reads professional accounts. Instagram
sends datacenter IPs to its login page, so personal accounts (accounts.pro=0: CSAs, collectives…) are read here, on the
owner's connection, as before: one request at a time, ≥90 s apart (ig.fetch_anon). This lane never writes the
database: it reads a copy of the published one to know whom to ask, and uploads what Instagram answered to the `home`
release, one small file per batch; the next daily run on GitHub stores it (`ingest`) and deletes those files.
When the Mac is off, those accounts simply wait.

The accounts nobody has read yet go the same way since 2026-12-31 (`scout`; owner: "¿tiene q ser realmente esto algo acoplado a
la publicación de cada día?"): GitHub reads 300 of them through Meta's API once the day's run has published (scout.yml). It took
the run 70-90 minutes a day for 150. And both lanes' answers are stored, classified and published that same day (store.yml;
owner, same day: "por qué esperamos al día siguiente?"), when nobody else is changing the database (`ready`, `ours`).
"""
from __future__ import annotations

import dataclasses
import json
import re
import shutil
import sqlite3
import tarfile
import tempfile
import time
import unicodedata
from pathlib import Path

from . import budget, db, gh, ig, names, posters
from .config import DATA

RELEASE = "home"
DIR = DATA / "home"
SENT = DIR / "sent.json"      # what this lane already read, and when: the published copy learns it a day later
BATCH = 10                    # results per uploaded file
MAX = 150                     # requests a day (≥90 s apart: ~4 h)
COLLABS, COLLAB_EVERY = 50, 5 * 86400  # of them, for professional accounts whose collab posts the API leaves out (`collabs`)
BY = re.compile(r"(?:Photo|Video)(?: shared)? by (.+?) (?:on|in) \w+")  # Instagram's alt text names who signs a post
NEW = 40                      # of them, kept for accounts never read before (owner, 2026-12-31), however many followed ones are due
SCOUT = 300                   # accounts read for the first time each day, by GitHub (`scout`)
STORED = "guardadas.json"     # the release's files `ingest` stored, deleted once the database is published (`clear`)
NAMES = 30                    # of them, at most, for the names of bands with a personal account (names.personal), after the rest

POSTERS = 10                  # and for posts whose picture link expired before we kept a copy (`lost_posters`)


COPY = "agenda-copia-"  # the temporary folders of the copies downloaded


def published_stamp() -> str:
    """When the published database was uploaded, as ./pull.sh notes it in pulled.txt ("" when GitHub can't be asked)."""
    return gh.run("release", "view", "data", "-R", gh.REPO, "--json", "assets", "-q",
                  '.assets[] | select(.name=="state.tar.gz") | .updatedAt', check=False).strip()


def published_file() -> Path:
    """The database GitHub published last, in a folder of its own. Copies over a day old are deleted: nobody did, and the
    Instagram page's added up to 22 GB (2026-12-30)."""
    for old in Path(tempfile.gettempdir()).glob(COPY + "*"):
        if time.time() - old.stat().st_mtime > 86400:
            shutil.rmtree(old, ignore_errors=True)
    tmp = Path(tempfile.mkdtemp(prefix=COPY))
    gh.download("data", "state.tar.gz", tmp)
    with tarfile.open(tmp / "state.tar.gz") as t:
        t.extract("data/agenda.db", tmp, filter="data")
    (tmp / "state.tar.gz").unlink()
    return tmp / "data/agenda.db"


def open_copy(f: Path) -> sqlite3.Connection:
    con = sqlite3.connect(f"file:{f}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    return con


def _published() -> sqlite3.Connection:
    """A read-only copy of the database GitHub published last."""
    return open_copy(published_file())


def due(con, sent: dict, now: float | None = None, room: int | None = None) -> list[str]:
    """Personal accounts to read today: tracked ones that are due (as `refresh` decides for the rest; seeds and the core
    scene's organisers first), then pending ones in discovery's order. With `room` for only so many, NEW of the places are the
    pending ones': the tracked ones took all 115 that day, and the queue only grew (242 on 27 December, 288 on the 31st)."""
    from .discover import TURN
    now = now or time.time()
    rows = con.execute(
        "SELECT username, last_fetched, last_post, source, kind, fit FROM accounts a WHERE status='ok' AND pro=0 AND"
        " (source='seed' OR " + db.READ_ORGANISER +
        " OR (a.kind='venue' AND a.org_id IN (SELECT oe.org_id FROM org_events oe JOIN events e ON e.key=oe.event_key"
        " WHERE oe.role='venue' AND e.fit>=2 AND e.date>=date('now', '-180 days'))))").fetchall()
    out = []
    for r in rows:
        age = now - (r["last_post"] or 0)
        every = 20 * 3600 if age < 10 * 86400 else 3 * 86400 if age < 45 * 86400 else 7 * 86400
        last = max(r["last_fetched"] or 0, sent.get(r["username"], 0))
        if now - last >= every:
            core, organiser = (r["fit"] or 0) >= 3, r["kind"] in ("promoter", "festival", "collective")
            turn = 0 if r["source"] == "seed" or (core and organiser) else 1 if core or organiser else 2
            out.append((turn, last, r["username"]))
    pending = [r[0] for r in con.execute(
        "SELECT username FROM accounts WHERE status='pending' AND pro=0 AND (source<>'mention' OR priority>=1 OR"
        " mentions>=3)" + TURN)]
    tracked, new = [u for *_, u in sorted(out)], [u for u in pending if now - sent.get(u, 0) > 86400]
    if room is None:
        return tracked + new
    tracked = tracked[:max(0, room - min(len(new), NEW))]
    return tracked + new[:max(0, room - len(tracked))]


def collabs(con, sent: dict, now: float | None = None) -> list[str]:
    """Professional organisers whose grids live off other people's posts, to be read here too: Meta's API leaves collab
    posts out (owner, 2026-12-24, on a show of Sala Riff's we lacked: the API's newest post was from 30 November, its page had four of
    December). First those where 30% or more of what the page showed was signed by others, then those never read this way:
    first the ones with most shows ahead that we know from others and not from their own posts (owner, 2026-12-29, on a
    show at New Fizz: ten ahead, none from its account, and it was 729th in the queue)."""
    now = now or time.time()
    ahead = dict(con.execute("SELECT a.username, COUNT(DISTINCT e.key) FROM accounts a JOIN org_events x ON x.org_id=a.org_id"
                             " JOIN events e ON e.key=x.event_key WHERE a.pro=1 AND e.date>=date('now') AND e.fit>0"
                             " AND e.sources NOT LIKE '%\"account\": \"' || a.username || '\"%' GROUP BY a.username"))
    out = []
    for r in con.execute("SELECT username, full_name, source, fit FROM accounts WHERE status='ok' AND pro=1 AND (source='seed' OR"
                         " (fit>=2 AND country='ES')) AND kind IN ('promoter','venue','collective','festival')").fetchall():
        own = {_plain(r["full_name"])[:8], _plain(r["username"])[:8]} - {""}
        by = [m[1] for (alt,) in con.execute("SELECT alt FROM posts WHERE username=? AND alt LIKE '%by %'", (r["username"],))
              if (m := BY.match(alt or "")) and _plain(m[1])]
        others = sum(_plain(x)[:8] not in own for x in by)
        known = len(by) >= 6
        if known and others < len(by) * 0.3:
            continue
        last = sent.get("collab:" + r["username"], 0)
        if now - last >= (COLLAB_EVERY if known else 30 * 86400):
            core = r["source"] == "seed" or (r["fit"] or 0) >= 3
            out.append((not known, not core, 0 if known else -ahead.get(r["username"], 0), last, -others, r["username"]))
    return [u for *_, u in sorted(out)]


def lost_posters(con, sent: dict, now: float | None = None) -> list[str]:
    """Posts whose picture an upcoming show should have, but whose signed link expired before we made a copy: a show that
    came in later from another source and found its poster in an old post (owner, 2026-12-30: "¿volverá a pasar esto más
    adelante?"). The API gives only an account's latest posts, and no collabs; the post's own page always has it."""
    now = now or time.time()
    kept = con.execute("SELECT 1 FROM sqlite_master WHERE name='posters'").fetchone()  # this copy is read-only
    have = {r[0] for r in con.execute("SELECT file FROM posters")} if kept else set()
    posts = {posters.file_for(r[1]): r[0] for r in con.execute(
        "SELECT shortcode, image_url FROM posts WHERE image_url LIKE '%cdninstagram%'")}
    out = []
    for (url,) in con.execute("SELECT image_url FROM events WHERE date>=date('now') AND COALESCE(fit, 1)>=1 AND"
                              " image_url LIKE '%cdninstagram%' ORDER BY date"):
        f = posters.file_for(url)
        code = posts.get(f)
        if (code and f not in have and posters.expired(url) and code not in out
                and now - sent.get("poster:" + code, 0) > 14 * 86400):
            out.append(code)
    return out


def _read_posters(codes: list[str], sent: dict, st: dict, log=print) -> list[dict]:
    lines = []
    for code in codes:
        st["ig_anon"] += 1
        try:
            url = ig.fetch_post(code).get("image_url")
        except (ig.Blocked, budget.Exhausted) as e:
            log(f"  ✗ Instagram pide pausa: {e}")
            st["home_blocked"] = 1
            break
        except ig.LoginWall:
            st["ig_walls"] += 1
            continue  # asked again another day
        except ig.NotFound:
            url = None  # deleted: not asked again for a while
        except Exception as e:  # noqa: BLE001
            log(f"  · cartel {code}: {type(e).__name__}, se reintentará")
            continue
        sent["poster:" + code] = time.time()
        if url:
            lines.append({"u": code, "at": time.time(), "kind": "poster", "image_url": url})
        log(f"  {'✓' if url else '·'} cartel {code}")
    return lines


def _plain(s: str | None) -> str:
    return re.sub(r"\W", "", unicodedata.normalize("NFKC", s or "").lower())


def _result(u: str, got, pro: bool = False) -> dict | None:
    if isinstance(got, ig.Profile):
        got.pro = pro
        return {"u": u, "at": time.time(), "kind": "profile", "p": dataclasses.asdict(got)}
    if isinstance(got, (ig.NotFound, ig.Private)):
        return {"u": u, "at": time.time(), "kind": "missing" if isinstance(got, ig.NotFound) else "private",
                "note": str(got)[:200]}
    return None  # a login wall, a 5xx: asked again another day


def _upload(lines: list[dict], who: str = "") -> None:
    DIR.mkdir(parents=True, exist_ok=True)
    f = DIR / f"anon-{who}{time.strftime('%Y%m%d-%H%M%S')}.jsonl"
    # every character outside ASCII written as \uXXXX: no separator inside a caption can split a line (2026-12-19)
    f.write_text("".join(json.dumps(x) + "\n" for x in lines))
    try:
        gh.upload(RELEASE, f, "Personal Instagram accounts read by the owner's Mac (agenda/home.py), waiting for the"
                  " daily run on GitHub.")
        f.unlink()
    except RuntimeError as e:
        print(f"  ✗ no se pudo subir {f.name} ({e}): se reintenta en la próxima ronda")


def fetch(max_fetch: int = MAX, log=print) -> int:
    """Read today's personal accounts anonymously and upload the answers."""
    DIR.mkdir(parents=True, exist_ok=True)
    for f in sorted(DIR.glob("anon-*.jsonl")):  # left by a run that couldn't upload
        lines = [json.loads(x) for x in f.read_text().split("\n") if x.strip()]
        f.unlink()
        _upload(lines)
    sent = json.loads(SENT.read_text()) if SENT.exists() else {}
    con = _published()
    bands = [u for u in names.personal(con) if time.time() - sent.get("name:" + u, 0) > 7 * 86400][:NAMES]
    shared = collabs(con, sent)[:COLLABS]
    lost = lost_posters(con, sent)[:POSTERS]
    max_fetch -= len(lost)
    room = max(0, max_fetch - min(len(bands), 10))  # ten places are theirs even on a full day
    todo = due(con, sent, room=max(0, room - min(len(shared), COLLABS // 2)))  # and half of theirs to the collab posts
    shared = [u for u in shared if u not in todo][:max(0, room - len(todo))]
    todo = todo + shared
    bands = [u for u in bands if u not in todo][:max_fetch - len(todo)]
    con.close()
    log(f"cuentas personales: {len(todo) - len(shared)} para leer desde este Mac, {len(shared)} con posts compartidos, y {len(bands)} nombres de grupos")
    # what this lane did, for the owner's Grafana (owner, 2026-12-18: "quiero seguir monitorizándolo"): its own file,
    # stored in metrics.db by the next run on GitHub (`ingest`), under the day it was read
    st = {"day": time.strftime("%Y-%m-%d"), "home_due": len(todo) - len(shared), "ig_anon": 0, "ig_walls": 0, "home_read": 0,
          "home_blocked": 0}
    t0 = time.time()
    batch, n = _read_posters(lost, sent, st, log), 0
    SENT.write_text(json.dumps(sent))
    for u in todo + bands if not st["home_blocked"] else []:
        band = u in bands
        st["ig_anon"] += 1
        try:
            got = ig.fetch_anon(u)
        except (ig.Blocked, budget.Exhausted) as e:
            log(f"  ✗ Instagram pide pausa: {e}")
            st["home_blocked"] = 1
            break
        except ig.LoginWall as e:
            st["ig_walls"] += 1
            got = e
        except Exception as e:  # noqa: BLE001 - one account must not stop the rest
            got = e
        sent["name:" + u if band else "collab:" + u if u in shared else u] = time.time()
        r = _result(u, got)
        if r is not None and r["kind"] == "profile" and u in shared:
            r["p"]["pro"] = True  # still read by the API every day
        if band and r is not None:
            batch.append({"u": u, "at": r["at"], "kind": "name", "name": got.full_name if r["kind"] == "profile" else ""})
            log(f"  ✓ {u}: se llama {batch[-1]['name'] or '(sin nombre)'}")
        elif r is not None:
            batch.append(r)
            n += r["kind"] == "profile"
            log(f"  ✓ {u}: {len(got.posts)} posts" if r["kind"] == "profile" else f"  · {u}: {r['kind']}")
        else:
            log(f"  · {u}: {type(got).__name__}, se reintentará")
        if len(batch) >= BATCH:
            _upload(batch)
            batch = []
        SENT.write_text(json.dumps({k: v for k, v in sent.items() if time.time() - v < 30 * 86400}))
    if batch:
        _upload(batch)
    st["home_read"], st["home_minutes"] = n, round((time.time() - t0) / 60, 1)
    f = DIR / f"stats-{time.strftime('%Y%m%d-%H%M%S')}.json"
    f.write_text(json.dumps(st))
    try:
        gh.upload(RELEASE, f, "Personal Instagram accounts read by the owner's Mac (agenda/home.py).")
        f.unlink()
    except RuntimeError as e:
        print(f"  ✗ no se pudieron subir las cifras ({e})")
    log(f"cuentas personales: {n} leídas y subidas")
    return n


def scout(max_fetch: int = SCOUT, log=print) -> int:
    """On GitHub, apart from the daily run: accounts never read before, through Meta's API, in discovery's order. No writer of
    the database: the answers wait in the release for the next run, whose step "descubrimiento" classifies them."""
    from . import discover
    con = _published()
    waiting, tmp = set(), Path(tempfile.mkdtemp())
    for a in gh.assets(RELEASE, "anon-"):  # read already, not stored yet
        for line in gh.download(RELEASE, a, tmp).read_text().split("\n"):
            if line.strip():
                waiting.add(json.loads(line).get("u"))
    todo = [u for (u,) in con.execute("SELECT username FROM accounts WHERE status='pending' AND pro IS NOT 0"
                                      + discover.WORTH + discover.TURN, (2,)) if u not in waiting][:max_fetch]
    con.close()
    log(f"cuentas nuevas: {len(todo)} para leer")
    st = {"day": time.strftime("%Y-%m-%d"), "ig_api": 0}
    batch, n = [], 0
    for u, got in ig.fetch_many(todo):
        if isinstance(got, ig.Elsewhere):  # personal (the Mac's lane reads it), or the API is not available
            r = {"u": u, "at": time.time(), "kind": "personal"} if got.pro is False else None
        else:
            r = _result(u, got, pro=True)
        if r is None:
            log(f"  · {u}: {type(got).__name__}, se reintentará")
            continue
        st["ig_api"] += 1
        n += r["kind"] == "profile"
        batch.append(r)
        if len(batch) >= 50:
            _upload(batch, "api-")
            batch = []
    if batch:
        _upload(batch, "api-")
    f = DIR / f"stats-api-{time.strftime('%Y%m%d-%H%M%S')}.json"
    DIR.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(st))
    gh.upload(RELEASE, f, "Instagram accounts read for the first time (agenda/home.py).")
    log(f"cuentas nuevas: {n} leídas y subidas; {st['ig_api'] - n} personales o que no existen")
    return n


def _stats(names: list[str], tmp: Path, log=print, keep: bool = False) -> None:
    """The Mac lane's figures into metrics.db, added to its day (a day may have more than one run)."""
    from contextlib import closing
    from . import metrics
    for a in names:
        st = json.loads(gh.download(RELEASE, a, tmp).read_text())
        day = st.pop("day")
        with closing(metrics._open()) as m, m:
            for k, v in st.items():
                if k == "home_blocked":
                    m.execute("INSERT INTO daily VALUES (?,?,?,0) ON CONFLICT(day, name) DO UPDATE SET"
                              " value=MAX(value, excluded.value), est=0", (day, k, v))
                else:
                    m.execute("INSERT INTO daily VALUES (?,?,?,0) ON CONFLICT(day, name) DO UPDATE SET"
                              " value=CASE est WHEN 1 THEN 0 ELSE value END + excluded.value, est=0", (day, k, v))
        if not keep:
            gh.delete(RELEASE, a)
    if names:
        log(f"cuentas personales: cifras de {len(names)} rondas a las métricas")


def scouted(con) -> bool:
    """Accounts read by `scout` were stored in the last 30 hours: without any, the daily run reads some itself."""
    con.execute("CREATE TABLE IF NOT EXISTS runs (name TEXT PRIMARY KEY, at REAL)")
    r = con.execute("SELECT at FROM runs WHERE name='scout'").fetchone()
    return bool(r) and time.time() - r[0] < 30 * 3600


def _running(workflow: str) -> bool:
    out = gh.run("run", "list", "-R", gh.REPO, "-w", workflow, "-L", "5", "--json", "status", "-q", ".[].status")
    return any(s != "completed" for s in out.split())


def ready(log=print) -> bool:
    """Whether what `scout` read today can be stored now (telegram.yml asks every hour, and starts store.yml): it has ended,
    and nobody else is changing the database."""
    from . import telegram
    why = ("nada que guardar" if not gh.assets(RELEASE, "anon-api-") else "aún se están leyendo" if _running("scout.yml")
           else "ya se están guardando" if _running("store.yml") else "está en marcha el proceso diario" if telegram.busy()
           else "hay un cambio a mano sin publicar" if telegram._edited_by_hand() else "")
    log("cuentas nuevas: " + (why or "listas para guardar"))
    return not why


def ours(log=print) -> bool:
    """Just before store.yml publishes: nobody has pulled the database on the Mac nor published another since it was restored.
    A change by hand goes first; the answers stay in the release and are stored an hour later."""
    from . import telegram
    f = DATA / "pulled.txt"
    if telegram._edited_by_hand() or not f.exists() or f.read_text().strip() != published_stamp():
        log("cuentas nuevas: hay un cambio a mano de por medio; se guardarán más tarde")
        return False
    return True


def clear(log=print) -> int:
    """The published database has them: the files `ingest(keep=True)` stored leave the release."""
    f = DIR / STORED
    names = json.loads(f.read_text()) if f.exists() else []
    for a in names:
        gh.delete(RELEASE, a)
    f.unlink(missing_ok=True)
    log(f"cuentas nuevas: {len(names)} ficheros guardados y borrados")
    return len(names)


def ingest(con, log=print, keep: bool = False) -> int:
    """On GitHub, first thing: store what the Mac and `scout` read, then delete those files from the release. The step
    "descubrimiento" (discover.run) classifies the new ones, once Meta's hour is being spent on the rest.
    With `keep` (store.yml, which may not get to publish) they are only noted down, for `clear`."""
    tmp, new_ones = Path(tempfile.mkdtemp()), 0
    stats = gh.assets(RELEASE, "stats-")
    _stats(stats, tmp, log, keep)
    names = gh.assets(RELEASE, "anon-")
    if keep:
        DIR.mkdir(parents=True, exist_ok=True)
        (DIR / STORED).write_text(json.dumps(stats + names))
    if not names:
        log("cuentas personales: nada nuevo")
        return 0
    tmp = Path(tempfile.mkdtemp())
    for a in names:
        gh.download(RELEASE, a, tmp)
    n = bad = 0
    for a in names:
        # "\n" only: captions carry Unicode line separators (U+2028…), which splitlines() also cuts at (2026-12-19)
        for line in (tmp / a).read_text().split("\n"):
            if line.strip():
                try:
                    r = json.loads(line)
                except ValueError:  # one broken answer doesn't lose the rest: that account is read again
                    bad += 1
                    continue
                n += (new := apply(con, r))
                new_ones += new if a.startswith("anon-api-") else 0
    if bad:
        log(f"  ✗ cuentas personales: {bad} respuestas ilegibles")
    if new_ones:
        con.execute("CREATE TABLE IF NOT EXISTS runs (name TEXT PRIMARY KEY, at REAL)")
        con.execute("INSERT OR REPLACE INTO runs VALUES ('scout', ?)", (time.time(),))
    con.commit()
    for a in names if not keep else []:
        gh.delete(RELEASE, a)
    log(f"cuentas personales: {n} perfiles guardados ({len(names)} ficheros), {new_ones} de ellos nuevos")
    return n


def apply(con, r: dict) -> int:
    """One answer from the Mac's lane; older than what we already have, it is skipped."""
    from .discover import store_profile
    if r["kind"] == "name":
        names.store(con, r["u"], r["name"], r["at"])
        return 0
    if r["kind"] == "personal":  # the API can't read it: the Mac will
        con.execute("UPDATE accounts SET pro=0 WHERE username=? AND status='pending'", (r["u"],))
        return 0
    if r["kind"] == "poster":  # a new link: `db.fix_images` gives it to the show, `posters.fetch` copies it that day
        con.execute("UPDATE posts SET image_url=? WHERE shortcode=?", (r["image_url"], r["u"]))
        return 0
    row = con.execute("SELECT last_fetched FROM accounts WHERE username=?", (r["u"],)).fetchone()
    if not row or (row[0] or 0) >= r["at"]:
        return 0
    if r["kind"] == "profile":
        p = dict(r["p"])
        prof = ig.Profile(**p)
        store_profile(con, prof)
        con.execute("UPDATE accounts SET last_fetched=? WHERE username=?", (r["at"], r["u"]))
        return 1
    status = "missing" if r["kind"] == "missing" else "private"
    if con.execute("SELECT status FROM accounts WHERE username=?", (r["u"],)).fetchone()[0] != "pending":
        return 0  # a tracked account isn't given up on one answer (as `refresh`)
    con.execute("UPDATE accounts SET status=?, last_fetched=?, note=COALESCE(?, note) WHERE username=?",
                (status, r["at"], r.get("note") if status == "missing" else None, r["u"]))
    return 0
