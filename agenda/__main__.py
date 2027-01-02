"""Command line: python -m agenda <command>. Messages are in Spanish (the owner reads them)."""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time

from . import address, asked, budget, cc, classify, db, discover, dupes, events, feed, gone, guide, home, ig, igapi, handles, listings, metrics, muse, names, orgs, posters, review, site, styles, telegram, tickets, triage, union25, venues, ventaoficial
from .config import ROOT

CC_FRESH_HOURS = 12


def explored(con) -> None:
    """When the Mac's daily run last grew the network (the site's "Red" tab says so: GitHub's builds
    refresh conciertos.club only, so their "actualizado" date isn't the network's; owner, 2026-12-04)."""
    con.execute("CREATE TABLE IF NOT EXISTS runs (name TEXT PRIMARY KEY, at REAL)")
    con.execute("INSERT OR REPLACE INTO runs VALUES ('daily', ?)", (time.time(),))
    con.commit()


def seed(con) -> None:
    n = 0
    for line in (ROOT / "seeds.txt").read_text().splitlines():
        u = line.split("#", 1)[0].strip()
        if u:
            n += db.add_account(con, u, "seed")
            con.execute("UPDATE accounts SET source='seed' WHERE username=?", (u.lower(),))
    con.commit()
    print(f"semillas nuevas: {n}")


def by_turn(due: list, places: int) -> list:
    """`due` ((turn, -overdue), username) in the order to fetch: see `refresh`."""
    due = sorted(due)
    if len(due) <= places:
        return due
    first = due[:places - places // 3]
    rest = sorted(due[len(first):], key=lambda d: d[0][1])
    return first + rest


REFRESH_API = int(os.environ.get("AGENDA_REFRESH_API", 525))


def refresh(con, max_fetch: int) -> None:
    """Re-fetch tracked accounts (relevant promoters/venues/collectives/festivals/media, and seeds) when
    due: daily if they posted in the last 10 days, every 3 days if in the last 45, else weekly. The seeds and the core scene's
    organisers daily for all those 45 (owner, 2026-12-31: Cavernal, 11 days quiet, announced Warlock Choice and was to be read 3 days later).
    Bands are not refreshed: they only serve discovery, and venues/promoters announce their shows.
    When more are due than `max_fetch`, two thirds of the places go by `turn` (the owner's seeds and the core
    scene's organisers, who announce shows that may be nowhere else; then other organisers and core venues; then the rest; owner, 2026-12-11:
    Cavernal's new show waited while 272 were due; 2026-12-16: the small before the big), and one third to the
    most overdue, whatever they are, so nobody waits for ever."""
    now = time.time()
    rows = con.execute(
        "SELECT username, last_fetched, last_post, source, kind, fit FROM accounts a WHERE status='ok' AND (source='seed' OR"
        " " + db.READ_ORGANISER + " OR " + db.SCENE_HOST + ")").fetchall()
    due = []
    personal = {r[0] for r in con.execute("SELECT username FROM accounts WHERE pro=0")}
    for r in rows:
        if ig.NO_ANON and r["username"] in personal:  # the Mac's anonymous lane reads them (home.py)
            continue
        age = now - (r["last_post"] or 0)
        core, organiser = (r["fit"] or 0) >= 3, r["kind"] in ("promoter", "festival", "collective")
        turn = 0 if r["source"] == "seed" or (core and organiser) else 1 if core or organiser else 2
        daily = 45 if turn == 0 else 10  # days without posting before it is read less often
        every = 20 * 3600 if age < daily * 86400 else 3 * 86400 if age < 45 * 86400 else 7 * 86400
        overdue = now - (r["last_fetched"] or 0) - every
        if overdue >= 0:
            due.append(((turn, -overdue), r["username"]))
    due = by_turn(due, max_fetch)
    # accounts whose post has the poster a show should show, but its link expired before we kept a copy
    # (db.fix_images): first, at most 30 a day; a new fetch brings new links for its latest 12 posts
    con.execute("CREATE TABLE IF NOT EXISTS poster_refetch (username TEXT PRIMARY KEY, at REAL)")
    want = [r[0] for r in con.execute("SELECT p.username FROM poster_refetch p JOIN accounts a ON"
                                      " a.username=p.username WHERE a.status='ok' AND COALESCE(a.last_fetched, 0)"
                                      " < p.at ORDER BY p.at LIMIT 30")]
    due = [((False, 0), u) for u in want] + [d for d in due if d[1] not in want]
    con.execute("DELETE FROM poster_refetch")
    con.commit()  # before hours of waiting for Meta: the websites' lane writes meanwhile (run_lanes)
    print(f"cuentas seguidas: {len(rows)}; toca revisar {len(due)} ({len(want)} por carteles caducados);"
          f" se revisan {min(len(due), max_fetch)}")
    blocked, elsewhere = False, 0
    for i, (u, got) in enumerate(ig.fetch_many([u for _, u in due[:max_fetch]], personal)):
        metrics.progress(i, min(len(due), max_fetch))
        if isinstance(got, ig.Profile):
            discover.store_profile(con, got)
            con.commit()
        elif isinstance(got, ig.NotFound):
            print(f"  · {u}: no encontrada")
        elif isinstance(got, ig.Private):
            print(f"  · {u}: privada")
        elif isinstance(got, (ig.LoginWall, ig.Unreachable)):
            print(f"  · {u}: Instagram no la sirvió ahora, se reintentará")
        elif isinstance(got, ig.Elsewhere):  # personal: the Mac's lane reads it from now on
            if got.pro is False:
                con.execute("UPDATE accounts SET pro=0 WHERE username=?", (u,))
                con.commit()
            elsewhere += 1
        elif isinstance(got, (ig.Blocked, budget.Exhausted)):
            if not blocked:  # the anonymous lane stops; the API lane goes on
                print(f"  ✗ Instagram pide pausa: {got}")
            blocked = True
        else:
            print(f"  ✗ {u}: {type(got).__name__}: {got}")
    if elsewhere:
        print(f"  {elsewhere} cuentas personales quedan para el Mac (home.py)")


def run_step(con, name: str, fn) -> None:
    """One step of the daily run; one failing source (or a spent daily budget) must not stop the rest. Its start and
    end are stamped in the log (live.py: two steps can go at once)."""
    print(f"-- {name}\n-> {name} {time.strftime('%Y-%m-%d %H:%M:%S')}", flush=True)
    t0, day = time.time(), metrics.today()
    metrics.CURRENT.step = name
    metrics.progress(0, 0)
    try:
        fn(con)
    except budget.Exhausted as e:
        print(f"  · {name}: {e}")
    except Exception as e:
        print(f"  ✗ {name}: {type(e).__name__}: {e}", file=sys.stderr)
        metrics.count("step_errors")
    finally:
        try:
            con.commit()  # nothing of a step left uncommitted: the other lane would wait for it
        except Exception:  # noqa: BLE001
            pass
        metrics.CURRENT.step = None
    metrics.step(name, (time.time() - t0) / 60, day)
    print(f"<- {name} {time.strftime('%Y-%m-%d %H:%M:%S')}", flush=True)


def run_lanes(con, steps: list, read=None) -> None:
    """The daily run's steps in order, but those of live.LANES' lanes at once (owner, 2026-12-21: Instagram waits
    hours for Meta's hourly limit while the websites could be read). Each lane has its own connection; SQLite lets
    one writer at a time and the others wait in line for it (busy timeout), so no two writes ever overlap.
    What needs everything read (the network) comes after them. The extraction's lane takes Instagram's posts as they
    are stored, and `read` (a threading.Event) tells it the other lanes have ended (owner, 2026-12-22)."""
    from .live import LANES
    names = [n for n, _ in steps]
    i = 0
    while i < len(steps):
        name = names[i]
        lane = next((ln for ln in LANES if name in ln), None)
        if lane is None:
            run_step(con, name, steps[i][1])
            i += 1
            continue
        group = [st for st in steps[i:] if any(st[0] in ln for ln in LANES)]
        i += len(group)
        con.commit()
        threads, last = [], []
        for ln in LANES:
            mine = [st for st in group if st[0] in ln]
            if not mine:
                continue
            def go(mine=mine):
                c = db.connect(timeout=LANE_WAIT)
                db.watch(c)
                try:
                    for n, fn in mine:
                        run_step(c, n, fn)
                finally:
                    if c is not con:  # a test's database is one connection
                        c.close()
            (last if "extracción" in ln else threads).append(
                threading.Thread(target=go, name="carril " + mine[0][0], daemon=True))
        for t in threads + last:
            t.start()
        for t in threads:
            t.join()
        if read:
            read.set()
        for t in last:
            t.join()


LANE_WAIT = 1800  # seconds a lane may wait for the other's write: a step commits as it goes, this is only a bound


CHECKS = 200  # Claude calls kept for what `store` does after extracting: its first day published 300 calls' worth unreviewed


def store(con, log=print) -> None:
    """The accounts read today, stored and published the same day (store.yml; owner, 2026-12-31): classified, their posts'
    shows extracted and passed through the same checks as the daily run's. Its steps aren't timed as the run's (Grafana).
    Nothing is published if the first one fails; each of the others may, as there."""
    home.ingest(con, log, keep=True)
    for name, fn in {"descubrimiento": lambda: log(discover.run(con, 0, 2)),
                     "extracción": lambda: events.extract_ig(con),
                     "red": lambda: (orgs.sync(con), orgs.classify(con)),
                     "estilos": lambda: styles.fill(con),
                     "duplicados": lambda: dupes.judge(con),
                     "revisión": lambda: review.run(con),
                     "carteles": lambda: (db.posters_from_posts(con), db.fix_images(con), posters.fetch(con)),
                     "clasificación": lambda: (orgs.sync(con), orgs.classify(con), orgs.translate_notes(con))}.items():
        log(f"-- {name} {time.strftime('%H:%M:%S')}")
        if name == "red":  # the extraction may have spent them all: the checks have their own
            budget.LIMITS["claude"] = budget.limit("claude") + CHECKS
            os.environ.pop("AGENDA_BUDGET_CLAUDE", None)
        try:
            fn()
        except budget.Exhausted as e:
            log(f"  · {name}: {e}")
        except Exception as e:  # noqa: BLE001
            print(f"  ✗ {name}: {type(e).__name__}: {e}", file=sys.stderr)
        con.commit()


def status(con) -> None:
    q = lambda s, *a: con.execute(s, a).fetchall()
    print("cuentas por estado:", dict(q("SELECT status, COUNT(*) FROM accounts GROUP BY status")))
    print("relevantes (fit≥2, España) por tipo:",
          dict(q("SELECT kind, COUNT(*) FROM accounts WHERE fit>=2 AND country='ES' GROUP BY kind")))
    pro = q("SELECT COUNT(*), SUM(fb_page<>'') FROM accounts WHERE status='ok' AND (fit>=2 OR source='seed')"
            " AND fb_page IS NOT NULL")[0]
    if pro[0]:
        print(f"cuentas seguidas con página de Facebook (profesionales seguro): {pro[1]} de {pro[0]} leídas desde el 12-12")
    api = dict(q("SELECT pro, COUNT(*) FROM accounts WHERE status='ok' AND (fit>=2 OR source='seed')"
                 " AND pro IS NOT NULL GROUP BY pro"))
    if api:
        print(f"API oficial de Instagram: {api.get(1, 0)} cuentas seguidas profesionales, {api.get(0, 0)} personales")
    print("pendientes con ≥2 menciones:", q("SELECT COUNT(*) FROM accounts WHERE status='pending' AND mentions>=2")[0][0])
    print("eventos futuros:", q("SELECT COUNT(*) FROM events WHERE date>=date('now')")[0][0])
    from . import llm
    use = llm.usage_today()
    if use:
        print("tokens de Claude hoy por tarea (llamadas · entrada · salida):")
        for task, s in sorted(use.items(), key=lambda x: -x[1]["in"]):
            print(f"  {task}: {s['calls']} · {s['in']:,} · {s['out']:,}")
    cc_total, cc_also = orgs.cc_coverage(con)
    if cc_total:
        print(f"conciertos.club: {cc_also} de {cc_total} conciertos ({100 * cc_also // cc_total}%) llegan también"
              " por otra fuente (objetivo ~85% para dejar de usarlo)")
    orgs.status(con)
    left = ig.cooldown_left()
    if left:
        print(f"Instagram en pausa {int(left // 60)} min más")


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="agenda")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("seed")
    d = sub.add_parser("discover"); d.add_argument("--max", type=int, default=40)
    d.add_argument("--min-priority", type=int, default=1)
    sub.add_parser("classify")
    c = sub.add_parser("cc"); c.add_argument("provinces", nargs="*")
    sub.add_parser("radar")
    v = sub.add_parser("venues"); v.add_argument("--force", action="store_true"); v.add_argument("--only")
    li = sub.add_parser("listings"); li.add_argument("--force", action="store_true")
    vo = sub.add_parser("ventaoficial"); vo.add_argument("--max", type=int, default=300)
    u25 = sub.add_parser("union25"); u25.add_argument("--max", type=int, default=union25.MAX_PAGES)
    u25.add_argument("--salas", action="store_true", help="solo las fichas de salas")
    sub.add_parser("promoters")
    sub.add_parser("guide")
    go = sub.add_parser("gone", help="conciertos cuya página ha borrado la sala"); go.add_argument("--max", type=int, default=gone.PER_DAY)
    sub.add_parser("images")
    sub.add_parser("tickets")
    sub.add_parser("dupes")
    sy = sub.add_parser("styles"); sy.add_argument("--set", nargs=2, metavar=("GRUPO", "ESTILOS"))  # "rock,jazz", for all its dates
    hd = sub.add_parser("handles", help="busca cuentas sin @ en los posts ya leídos por la API de Meta")
    hd.add_argument("--days", type=int, default=60)
    fd = sub.add_parser("feed", help="los posts sugeridos en Instagram, de un fichero HAR exportado por el dueño")
    fd.add_argument("file"); fd.add_argument("--dry", action="store_true")
    nm = sub.add_parser("names", help="los nombres de los grupos que solo conocemos por su cuenta de Instagram")
    nm.add_argument("--max", type=int, default=names.PER_DAY)
    rv = sub.add_parser("review", help="relee la agenda por día y provincia y corrige incoherencias")
    rv.add_argument("--days", type=int, default=review.DAYS)
    rv.add_argument("--max", type=int, default=review.MAX_CALLS)
    rv.add_argument("--dry", action="store_true", help="solo enseña los cambios")
    rv.add_argument("--log", action="store_true", help="los últimos cambios")
    rv.add_argument("--flags", action="store_true", help="las dudas sin resolver, en JSON")
    rv.add_argument("--settle", type=int, nargs="+", metavar="ID", help="dudas resueltas")
    rv.add_argument("--asked", type=int, nargs="+", metavar="ID", help="dudas preguntadas al dueño")
    rv.add_argument("--set", nargs=3, metavar=("KEY", "CAMPO", "VALOR"), help="corrige un dato (fit 0: no mostrar)")
    rv.add_argument("--why", default="a mano")
    po = sub.add_parser("posters"); po.add_argument("action", choices=["fetch", "pack", "mark", "repack"])
    po.add_argument("tar", nargs="*")
    ck = sub.add_parser("check"); ck.add_argument("--against")  # publish.sh: the published database
    sub.add_parser("orgs")
    mg = sub.add_parser("merge"); mg.add_argument("--apply", action="store_true"); mg.add_argument("--only")
    fs = sub.add_parser("sites"); fs.add_argument("--max", type=int, default=10)
    aq = sub.add_parser("asked"); aq.add_argument("--tell", action="store_true")  # do assistants cite us? (asked.py)
    sub.add_parser("extract")
    sub.add_parser("build")
    r = sub.add_parser("refresh"); r.add_argument("--max", type=int, default=150)
    dl = sub.add_parser("daily"); dl.add_argument("--max", type=int, default=150)
    dl.add_argument("--discover", type=int, default=150)
    # GitHub gives a job 6 h and the run takes 6-8: two jobs, the second from the "red" step on
    dl.add_argument("--part", type=int, choices=[1, 2], help="solo la primera o la segunda mitad de los pasos")
    sub.add_parser("nube", help="sube a GitHub los secretos del proceso diario (lo ejecuta el dueño)")
    sub.add_parser("tokens", help="avisa por Telegram de los tokens que caducan en una semana")
    ins = sub.add_parser("insta", help="recomendar un concierto en Instagram: story y publicación (desde una sesión)")
    ins.add_argument("action", choices=["draft", "publish", "schedule", "cancel", "pause", "resume", "due", "stats", "list", "ui"])
    ins.add_argument("key", nargs="?", help="clave del concierto (events.key)")
    ins.add_argument("--post-at", help="programar la publicación: 'AAAA-MM-DD HH:MM', hora de Madrid")
    ins.add_argument("--story-at", help="programar la story: 'AAAA-MM-DD HH:MM', hora de Madrid")
    ins.add_argument("--genre"); ins.add_argument("--band"); ins.add_argument("--place"); ins.add_argument("--text")
    ins.add_argument("--intro", help="el texto del dueño, al principio del pie")
    ins.add_argument("--date", help="la fecha en la imagen ('Noche 24-25 dic')")
    ins.add_argument("--tag", action="append", help="cuenta a etiquetar e invitar (sustituye a las propuestas)")
    ins.add_argument("--only", choices=["post", "story"])
    sub.add_parser("reloj", help="token para que Cloudflare arranque los procesos a su hora (lo ejecuta el dueño)")
    hm = sub.add_parser("home", help="el carril sin cuenta de Instagram en el Mac (cuentas personales)")
    hm.add_argument("action", choices=["fetch", "ingest", "scout", "ready", "store", "ours", "clear"]); hm.add_argument("--max", type=int, default=150)
    sub.add_parser("status")
    mt = sub.add_parser("metrics", help="las cifras de cada día, para Grafana")
    mt.add_argument("action", nargs="?", choices=["publish"])
    sub.add_parser("igapi").add_argument("action", choices=["setup"])
    tg = sub.add_parser("telegram"); tg.add_argument("action", choices=["setup", "poll", "ready", "process", "requeue", "deployed", "pending", "answer"])
    tg.add_argument("--ok", action="store_true"); tg.add_argument("--url", default="")
    tg.add_argument("--id", type=int, help="answer: the Telegram message id (from `pending`)")
    tg.add_argument("--text", default="", help="answer: the reply")
    fo = sub.add_parser("follow")  # follow.py: the morning's messages of followed searches (GitHub Actions), setup
    fo.add_argument("what", choices=["send", "setup", "photo"])
    fo.add_argument("--dry", action="store_true", help="print the messages instead of sending them")
    cl = sub.add_parser("cloud")  # GitHub Actions: no Instagram, no Claude
    cl.add_argument("--fresh-hours", type=float, default=CC_FRESH_HOURS,
                    help="re-read conciertos.club only if its last full read is older than this")
    cl.add_argument("--no-cc", action="store_true", help="never re-read conciertos.club: only rebuild")
    lv = sub.add_parser("live", help="cómo va la actualización de hoy, para Grafana")
    lv.add_argument("--pid", type=int, help="la sigue hasta que acabe ese proceso")
    a = ap.parse_args(argv)
    if a.cmd == "live":  # before connecting: it never writes to the database the daily run is using
        from . import live
        print(live.once()) if a.pid is None else live.follow(a.pid)
        return
    if a.cmd == "nube":
        from . import gh
        gh.cloud_setup()
        return
    if a.cmd == "insta":
        from . import insta
        if a.action == "ui":  # the owner's local page of what is scheduled
            from . import insta_ui
            insta_ui.serve()
            return
        if a.action == "due":  # GitHub, every hour (telegram.yml)
            print(f"instagram: {insta.due()} publicadas")
            return
        if a.action == "stats":  # GitHub, every hour too: how what we published does
            from . import ig_stats
            print(f"instagram: cifras de {ig_stats.run()} publicaciones y stories")
            return
        if a.action == "cancel":
            insta.cancel(a.key, (a.only,) if a.only else ("post", "story"))
            a.action = "list"
        if a.action in ("pause", "resume"):
            for kind in (a.only,) if a.only else ("post", "story"):
                getattr(insta, a.action)(a.key, kind)
            a.action = "list"
        if a.action in ("schedule", "list"):
            when = {k: v for k, v in (("post", a.post_at), ("story", a.story_at)) if v}
            if a.action == "schedule" and (not a.key or not when):
                raise SystemExit("insta schedule KEY --post-at 'AAAA-MM-DD HH:MM' y/o --story-at …")
            items = insta.schedule(a.key, when) if a.action == "schedule" else insta.schedule_get()
            for i in items:
                state = i.get("done") or ("no publicada" if i.get("dropped") else i.get("paused") and "en pausa" or i.get("error") and "error") or "pendiente"
                print(f"{i['at']}  {i['kind']:5}  {i['title']}  {state}")
            return
        if a.action == "publish":
            for kind, r in insta.publish(a.key, (a.only,) if a.only else ("post", "story")).items():
                print(kind, r.get("permalink"))
            return
        from .home import _published
        con = _published()  # the daily run is on GitHub: the published copy is the fresh one
        d = insta.draft(con, a.key, a.genre, a.band, a.place, a.tag, a.text, a.intro, a.date)
        meta = json.loads((d / "meta.json").read_text())
        print(f"{d}/story.jpg\n{d}/post.jpg\n")
        for t in meta["tags"]:
            print(f"@{t['username']}  ({t['why']})")
        print("\n" + meta["caption"])
        return
    if a.cmd == "tokens":
        from . import tokens
        print(tokens.check() or "ningún token caduca esta semana")
        return
    if a.cmd == "reloj":
        from . import gh
        gh.clock_setup()
        return
    if a.cmd == "home" and a.action == "scout":
        home.scout()
        return
    if a.cmd == "home" and a.action == "clear":
        home.clear()
        return
    if a.cmd == "home" and a.action in ("ready", "ours"):  # questions of the workflows: yes is 0
        raise SystemExit(0 if getattr(home, a.action)() else 1)
    if a.cmd == "home" and a.action == "fetch":  # the Mac's lane never opens the database (home.py)
        home.fetch(a.max)
        return
    con = db.connect()
    if a.cmd == "seed":
        seed(con)
    elif a.cmd == "discover":
        print(discover.run(con, a.max, a.min_priority))
    elif a.cmd == "classify":
        print(classify.classify_pending(con), "clasificadas")
    elif a.cmd == "cc":
        cc.update(con, a.provinces or None)
    elif a.cmd == "venues":
        print(venues.crawl(con, force=a.force or bool(a.only), only=a.only))
        print(venues.resolve(con), "cuentas nuevas por búsqueda")
    elif a.cmd == "listings":
        print(listings.crawl(con, force=a.force))
    elif a.cmd == "ventaoficial":
        print(ventaoficial.crawl(con, limit=a.max))
    elif a.cmd == "union25":
        print(union25.crawl_venues(con) if a.salas else union25.crawl(con, limit=a.max))
    elif a.cmd == "orgs":
        orgs.sync(con); orgs.classify(con); orgs.status(con)
    elif a.cmd == "merge":
        n = orgs.merge(con, a.apply, only=a.only)
        print(f"{n} duplicados {'juntados' if a.apply else 'por juntar (añade --apply)'}")
    elif a.cmd == "sites":
        orgs.sync(con); print(orgs.find_sites(con, a.max), "webs nuevas para leer")
    elif a.cmd == "promoters":
        venues.report(con)
    elif a.cmd == "radar":
        events.update_radar(con)
    elif a.cmd == "extract":
        events.extract_ig(con)
    elif a.cmd == "check":
        from . import check
        bad = check.problems(db.DB_PATH, a.against)
        for b in bad:
            print(f"  ✗ {b}")
        sys.exit(1 if bad else 0)
    elif a.cmd == "posters":
        from pathlib import Path
        if a.action == "fetch":
            db.posters_from_posts(con); db.fix_images(con); posters.fetch(con); posters.prune(con)
        elif a.action == "pack":
            print(posters.pack(con, Path(a.tar[0])))
        elif a.action == "mark":
            posters.mark(con, Path(a.tar[0]))
        else:
            print(posters.repack(con, a.tar))
    elif a.cmd == "tickets":
        tickets.fill(con, limit=100000)
        tickets.unshorten(con)
    elif a.cmd == "images":
        venues.page_images(con, limit=2000)
    elif a.cmd == "gone":
        gone.crawl(con, a.max)
    elif a.cmd == "guide":
        print(guide.crawl(con))
    elif a.cmd == "dupes":
        dupes.judge(con)
    elif a.cmd == "review":
        if a.log:
            review.show_log(con)
        elif a.flags:
            print(json.dumps(review.open_flags(con), ensure_ascii=False, indent=1))
        elif a.settle or a.asked:
            print(review.settle(con, a.settle or a.asked, asked=bool(a.asked)))
        elif a.set:
            review.fix(con, *a.set, why=a.why)
        else:
            review.run(con, days=a.days, max_calls=a.max, dry=a.dry)
    elif a.cmd == "build":
        site.build(con)
    elif a.cmd == "refresh":
        refresh(con, a.max)
    elif a.cmd == "daily":
        print(time.strftime("== %Y-%m-%d %H:%M"))
        print(f"tope de Claude hoy: {budget.for_the_queue(con)} llamadas")
        # Each step takes the connection it is to use: since 2026-12-21 (owner: "¿no se puede hacer una especie de
        # cola…?") Instagram and the websites go at once, each lane with its own connection (see run_lanes).
        read = threading.Event()  # every source has been read
        steps = [("avisos de Telegram", lambda c: telegram.process(c)),  # the owner's additions first
                 # lane A, Meta's API: ~200 accounts an hour, 450 a day on GitHub (owner, 2026-12-19)
                 ("cuentas personales", lambda c: home.ingest(c)),  # what the Mac read (home.py)
                 ("instagram", lambda c: refresh(c, REFRESH_API if ig.NO_ANON else a.max)),
                 ("descubrimiento", lambda c: print(discover.run(c, 0 if home.scouted(c) else a.discover, 2))),
                 # ^ new accounts are read by scout.yml and stored by store.yml; only without them are some read here
                 # lane B, websites and listings, while lane A waits for Meta
                 ("conciertos.club", lambda c: cc.update(c)), ("radar", lambda c: events.update_radar(c)),
                 ("webs", lambda c: (print(venues.crawl(c)), venues.resolve(c))),
                 ("imágenes de webs", lambda c: venues.page_images(c)),
                 ("entradas", lambda c: tickets.fill(c)),
                 ("páginas borradas", lambda c: gone.crawl(c)),  # shows taken away by their venue (owner, 2026-12-24)
                 ("agendas de prensa", lambda c: print(listings.crawl(c))),
                 ("union25", lambda c: (print(union25.crawl(c)), tickets.unshorten(c), union25.crawl_venues(c))),
                 ("venta oficial", lambda c: print(ventaoficial.crawl(c))),  # owner, 2026-12-19
                 ("guía del rock", lambda c: print(guide.crawl(c))),
                 # lane C, Instagram's posts to Claude as they come (owner, 2026-12-22)
                 ("extracción", lambda c: events.extract_ig(c, until=read)),
                 # one after another again
                 ("hoja de Muse", lambda c: muse.update(c)),  # after our own reading of the same posts (owner, 2027-01-02)
                 ("red", lambda c: (orgs.sync(c), orgs.classify(c), orgs.find_sites(c), orgs.place_by_site(c), address.update(c))),
                 ("estilos", lambda c: (names.fill(c), styles.fill(c))),  # the shows that came without one (owner, 2026-12-16)
                 ("duplicados", lambda c: dupes.judge(c)),  # before publishing (owner, 2026-12-15)
                 ("revisión", lambda c: review.run(c)),  # whole days, compared (owner, 2026-12-16)
                 # after every source: union25's new shows waited a day for their copy
                 ("carteles", lambda c: (db.posters_from_posts(c), db.fix_images(c), posters.fetch(c),
                                         posters.prune(c))),
                 ("clasificación", lambda c: (orgs.sync(c), orgs.classify(c), orgs.translate_notes(c))),
                 ("organizaciones sin actividad", lambda c: orgs.monthly_stale(c)),
                 ("citas en asistentes", lambda c: asked.monthly()),  # once a month (owner, 2026-12-27)
                 ("web", lambda c: (orgs.sync(c), explored(c), site.build(c)))]  # apart: a spent budget must not stop it
        cut = [n for n, _ in steps].index("red")
        steps = steps[:cut] if a.part == 1 else steps[cut:] if a.part == 2 else steps
        run_lanes(con, steps, read)
    elif a.cmd == "home" and a.action == "store":
        store(con)
    elif a.cmd == "home":
        home.ingest(con)
        print(discover.run(con, 0, 2))
    elif a.cmd == "asked":
        asked.run(tell=telegram.notify if a.tell else None)
    elif a.cmd == "handles":
        print("  posts con cuentas reconocidas sin @:", handles.backfill(con, a.days))
        print("  cuentas nuevas:", discover.expand(con))
        triage.run(con)
    elif a.cmd == "feed":
        feed.run(con, a.file, a.dry)
    elif a.cmd == "names":
        names.fill(con, a.max)
        print("  conciertos corregidos:", names.apply(con))
    elif a.cmd == "styles":
        if a.set:
            got = [g.strip() for g in a.set[1].split(",")]
            if not set(got) <= set(styles.OURS):
                raise SystemExit("estilos: " + ", ".join(styles.OURS))
            styles.set_band(con, a.set[0], got)
            print("  conciertos corregidos:", styles.unify(con))
        else:
            styles.fill(con)
    elif a.cmd == "metrics":
        metrics.run(con, a.action == "publish")
    elif a.cmd == "igapi":
        igapi.setup()
    elif a.cmd == "telegram":
        {"setup": telegram.setup, "poll": telegram.poll, "ready": telegram.ready, "requeue": telegram.requeue, "process": lambda: telegram.process(con),
         "deployed": lambda: telegram.notify(telegram.deployed(a.ok, a.url)),
         "pending": lambda: print(json.dumps(telegram.pending(), ensure_ascii=False, indent=1)),
         "answer": lambda: telegram.answer(a.id, a.text)}[a.action]()
    elif a.cmd == "status":
        status(con)
    elif a.cmd == "follow":
        from . import follow
        follow.setup() if a.what == "setup" else follow.set_photo() if a.what == "photo" else follow.send(con, dry=a.dry)
    elif a.cmd == "cloud":
        # 52 province pages, 5 s apart (~6 min): skipped when the Mac's database already has a recent
        # refresh (deploys right after publish.sh or after a code change). The 04:17 cron, before the
        # Mac's 05:30 run, still refreshes it, so the site stays current when the Mac is off.
        # A push only needs a rebuild: it never reads conciertos.club (`--no-cc`; owner, 2026-12-09: every
        # deploy took 6+ min while the Mac's run of the day hadn't published; GitHub's reads are never
        # uploaded, so each push read it again).
        age = cc.hours_since_update(con)
        if a.no_cc:
            print(f"conciertos.club: no se lee en un despliegue de código (última lectura hace {age:.1f} h)")
        elif age < a.fresh_hours:
            print(f"conciertos.club actualizado hace {age:.1f} h: no se vuelve a leer")
        else:
            cc.update(con)
        orgs.sync(con)  # which show is whose, after a change by hand: no need to do it before publishing (owner, 2026-12-27)
        site.build(con)


if __name__ == "__main__":
    main()
