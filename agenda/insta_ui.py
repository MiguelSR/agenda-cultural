"""A local page with what is scheduled on Instagram (owner, 2026-12-20: "esto es un infierno así hablado, prepárame
una UI para que entre en local"). `python -m agenda insta ui` serves it on http://localhost:8766: every story and post
in the `instagram` release's schedule.json, by day, with its image, hour, accounts and caption, whether it went out
(and its link), and a button to take it off the list. Also (owner, same day) a new recommendation: the show's link,
the owner's text, "Generar imágenes" to see both images, and "Programar" once they look right. Only on this Mac
(127.0.0.1); nothing is published from here, only scheduled for GitHub.
"""
from __future__ import annotations

import datetime as dt
import html
import json
import os
from collections import defaultdict
from datetime import datetime
from pathlib import Path
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, quote, unquote

from . import insta

PORT = int(os.environ.get("AGENDA_INSTA_PORT", 8766))
DAYS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MONTHS = insta.MONTHS_LONG


def _day(at: str) -> str:
    d = datetime.strptime(at[:10], "%Y-%m-%d")
    return f"{DAYS[d.weekday()].capitalize()} {d.day} de {MONTHS[d.month - 1]}"


def _state(i: dict) -> tuple[str, str]:
    if i.get("done"):
        link = i["done"] if str(i["done"]).startswith("http") else ""
        return "done", f'publicada · <a href="{html.escape(link)}" target="_blank">ver en Instagram ↗</a>' if link else "publicada"
    if i.get("dropped"):
        return "dropped", "no publicada: pasó la hora"
    if i.get("paused"):
        return "paused", "en pausa: no se publica hasta que la reanudes"
    if i.get("error"):
        return "error", "Instagram la rechazó, se reintenta cada hora: " + html.escape(i["error"])
    return "pending", "pendiente"


def no_words(i: dict) -> bool:
    """A post still to go out that has only the facts, without the owner's own words (owner, 2026-12-30: "toi programando
    algunas para meterle el texto después"). Read in the caption that will be published: the facts begin with the bill's
    line and the date's, and whatever the owner writes goes before them. A post of their own has no facts."""
    if i["kind"] != "post" or i.get("done") or i.get("dropped"):
        return False
    lines = (i.get("params", {}).get("caption") or "").strip().split("\n")
    if insta.free(i["key"]):
        return not lines[0]
    return next((n for n, x in enumerate(lines) if x.startswith("📅")), 0 if not lines[0] else 9) < 2


def _to_write(items: list[dict], now: datetime) -> str:
    """At the top: the posts without the owner's words, the soonest first; in red when one goes out in two days or less."""
    todo = sorted((i for i in items if no_words(i)), key=lambda i: i["at"])
    if not todo:
        return ""
    soon = (now + dt.timedelta(days=2)).strftime("%Y-%m-%d %H:%M")
    rows = "".join(f'<li{" class=soon" if i["at"] <= soon else ""}><a href="/draft?ev={quote(i["key"])}#intro">{html.escape(i["title"])}</a>'
                   f' <small>{"en pausa" if i.get("paused") else "sale el " + _day(i["at"]).lower() + " a las " + i["at"][11:]}</small></li>' for i in todo)
    n = len(todo)
    return (f'<section class="towrite"><h2>✏️ {"Falta tu texto en 1 publicación" if n == 1 else f"Falta tu texto en {n} publicaciones"}</h2>'
            f'<ul>{rows}</ul></section>')


def page(items: list[dict], now: datetime | None = None) -> str:
    now = now or datetime.now()
    show_past = sorted(items, key=lambda i: i["at"])
    by_day: dict[str, list[dict]] = defaultdict(list)
    for i in show_past:
        by_day[i["at"][:10]].append(i)
    out, old = [], []  # days gone by go apart, folded, at the end (owner, 2026-12-20)
    for day, its in by_day.items():
        cards = []
        for i in its:
            p = i.get("params", {})
            tags = [t["username"] for t in json.loads(p.get("user_tags") or "[]")]
            collab = json.loads(p.get("collaborators") or "[]")
            state, label = _state(i)
            kind = "Publicación" if i["kind"] == "post" else "Story"
            over = i["key"][:10] < now.strftime("%Y-%m-%d")
            late = i["at"] <= now.strftime("%Y-%m-%d %H:%M")
            ask = (' onclick="return confirm(\'Su hora ya ha pasado: saldrá en menos de una hora. ¿La reanudo?\')"' if late else "")
            hold = ("" if state == "paused" and over else
                    f'<button class="hold" formaction="/resume"{ask}>Reanudar</button> ' if state == "paused" else
                    '<button class="hold" formaction="/pause">Pausar</button> ')
            cancel = "" if state not in ("pending", "paused", "error") else (
                f'<form method="post" action="/cancel"><input type="hidden" name="key" value="{html.escape(i["key"])}">'
                f'<input type="hidden" name="kind" value="{i["kind"]}"><a class="edit" href="/draft?ev={quote(i["key"])}">'
                f'Editar</a> {hold}<button onclick="return confirm(\'¿Quitar {kind.lower()} de '
                f'{html.escape(i["title"], quote=True)}?\')">Quitar de la lista</button></form>')
            caption = f'<pre>{html.escape(p["caption"])}</pre>' if p.get("caption") else ""
            img = (f'<img class="zoom" src="{html.escape(p["image_url"])}" alt="" loading="lazy" title="Ver más grande">'
                   if p.get("image_url") else "")
            write = (f'<p class="write"><a href="/draft?ev={quote(i["key"])}#intro">✏️ Falta tu texto</a></p>' if no_words(i) else "")
            cards.append(f'''<article class="{state} {i["kind"]}{" wordless" if write else ""}">
{img}
<div class="txt"><p class="when"><b>{i["at"][11:]}</b> · {kind}</p><h3>{html.escape(i["title"])}</h3>
<p class="state">{label}</p>{write}
<p class="tags">{" ".join("@" + html.escape(t) for t in tags) or "sin etiquetas"}{
    f'<br><small>colaboradores invitados: {" ".join("@" + html.escape(c) for c in collab)}</small>' if collab else ""}</p>
{caption}{cancel}</div></article>''')
        # a paused one whose show is still to come stays in sight although its hour has gone by
        held = any(i.get("paused") and not i.get("done") and i["key"][:10] >= now.strftime("%Y-%m-%d") for i in its)
        (old if day < now.strftime("%Y-%m-%d") and not held else out).append(
            f'<section class="day"><h2>{_day(day)}</h2>{"".join(cards)}</section>')
    past = (f'<details class="past"><summary>Días pasados ({len(old)})</summary>{"".join(reversed(old))}</details>'
            if old else "")
    body = _to_write(items, now) + NEW_FORM + _drafts() + ("".join(out) or "<p>No hay nada programado para hoy ni más adelante.</p>") + past
    return _wrap(body)


def _wrap(body: str) -> str:
    return f'''<!doctype html><html lang="es" data-theme="dark"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Instagram programado · Agenda underground</title>
<style>
body{{margin:0;background:#101639;color:#e8e8f0;font:16px/1.45 system-ui,sans-serif}}
header{{padding:24px 32px;border-bottom:4px solid #ff4aa5}}h1{{margin:0;font-size:28px}}
header p{{margin:4px 0 0;color:#aab}}nav{{margin:10px 0 4px;display:flex;gap:18px;font-weight:700;font-size:17px}}main{{padding:8px 32px 48px;max-width:1100px}}
h2{{margin:32px 0 12px;font-size:20px;color:#ff4aa5}}details.past{{margin-top:40px;opacity:.7}}details.past summary{{cursor:pointer;font-size:18px;font-weight:700;color:#aab}}
article{{display:flex;gap:20px;background:#182055;border-radius:6px;padding:16px;margin-bottom:14px}}
article img{{width:150px;display:block;border:3px solid #ff4aa5}}article.post img{{width:180px}}
.txt{{flex:1;min-width:0}}.when{{margin:0;color:#aab}}h3{{margin:2px 0 6px;font-size:19px}}
.state{{margin:0 0 6px;font-weight:600}}.pending .state{{color:#ffd84a}}.done .state{{color:#6fe39a}}
.error .state,.dropped .state{{color:#ff7a7a}}.paused .state{{color:#9fb4ff}}.paused img{{opacity:.45}}
button.hold{{border-color:#ffd84a;color:#ffd84a}}button.hold:hover{{background:#ffd84a}}a{{color:#ff8cc6}}.tags{{margin:0 0 8px;color:#cfd2ec}}
.towrite{{background:#ffd84a;color:#101639;border-radius:6px;padding:14px 18px;margin:20px 0}}.towrite h2{{margin:0 0 6px;color:inherit}}
.towrite ul{{margin:0;padding-left:20px}}.towrite a{{color:inherit;font-weight:700}}.towrite .soon small{{background:#b3122e;color:#fff;padding:2px 7px;border-radius:3px;font-weight:700}}
article.wordless{{box-shadow:inset 6px 0 0 #ffd84a}}.write{{margin:0 0 8px}}.write a{{display:inline-block;background:#ffd84a;color:#101639;font-weight:700;padding:4px 10px;border-radius:4px;text-decoration:none}}
.write a:hover{{text-decoration:underline}}pre{{white-space:pre-wrap;font:14px/1.45 system-ui,sans-serif;background:#0e1335;padding:10px 12px;border-radius:4px;margin:0 0 10px}}
button{{background:none;border:1px solid #ff7a7a;color:#ff7a7a;padding:5px 10px;border-radius:4px;cursor:pointer}}
button:hover{{background:#ff7a7a;color:#101639}}button:disabled{{opacity:.4;cursor:default}}
form.new,form.edit{{background:#182055;border-radius:6px;padding:16px;margin:20px 0}}
label{{display:block;margin:10px 0 4px;color:#cfd2ec;font-weight:600}}label small{{font-weight:400;color:#aab}}
input[type=text],input[type=datetime-local],textarea{{width:100%;box-sizing:border-box;background:#0e1335;color:#e8e8f0;
 border:1px solid #3a4590;border-radius:4px;padding:8px 10px;font:15px system-ui,sans-serif}}textarea{{min-height:110px}}
button.go{{border-color:#ff4aa5;background:#ff4aa5;color:#101639;font-weight:700;padding:8px 16px;margin-top:14px}}
button.go:hover{{background:#ff8cc6}}.imgs{{display:flex;gap:20px;flex-wrap:wrap;margin:16px 0}}
.imgs img{{width:300px;border:3px solid #ff4aa5}}.err{{background:#5a1f2e;padding:10px 14px;border-radius:4px}}
.row{{display:flex;gap:16px;flex-wrap:wrap}}.row>div{{flex:1;min-width:200px}}h2 a{{color:inherit}}
fieldset{{border:1px solid #3a4590;border-radius:4px;margin:12px 0;padding:8px 12px;color:#aab}}fieldset[hidden]{{display:none}}
legend{{font-weight:600;color:#cfd2ec;padding:0 4px}}legend small{{font-weight:400;color:#aab}}
fieldset div{{display:flex;flex-wrap:wrap;gap:6px 20px;margin-bottom:6px}}fieldset label{{margin:0;font-weight:400;color:#e8e8f0;cursor:pointer;padding:3px 0}}
fieldset input{{width:17px;height:17px;vertical-align:-3px;accent-color:#ff4aa5}}fieldset label:has(:disabled){{opacity:.5;cursor:default}}
img.zoom{{cursor:zoom-in;transition:width .15s}}article img.zoom.big{{width:min(540px,100%);cursor:zoom-out}}
article:has(img.big){{flex-direction:column}}.imgs img.zoom.big{{width:min(640px,100%);cursor:zoom-out}}
a.edit{{display:inline-block;border:1px solid #ff4aa5;color:#ff8cc6;padding:5px 10px;border-radius:4px;
 text-decoration:none;margin-right:6px}}a.edit:hover{{background:#ff4aa5;color:#101639}}
.note{{background:#23306e;padding:10px 14px;border-radius:4px}}.note.ok{{background:#1d4a3a}}
.totals{{font-size:17px}}.stats{{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:16px}}
.stat{{background:#182055;border-radius:6px;padding:14px 16px}}.stat h3{{margin:0 0 10px;color:#ff4aa5}}
.stat ol{{list-style:none;margin:0;padding:0}}.stat li{{display:grid;grid-template-columns:9em 1fr 2em;gap:8px;align-items:center;margin:5px 0}}
.stat .n{{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}}.stat .bar{{height:12px;background:#ff4aa5;border-radius:2px}}
.stat li b{{text-align:right}}
@media(max-width:640px){{article{{flex-direction:column}}main,header{{padding-left:16px;padding-right:16px}}}}
</style></head><body><header><h1>Instagram programado</h1>
<nav><a href="/">Lo programado</a><a href="/stats">Estadísticas</a></nav>
<p>GitHub publica lo programado a su hora (lo mira cada hora, a los pocos minutos de la hora en punto). Recarga para ver
el estado de ahora.</p></header><main>{body}</main>
<script>document.addEventListener("click", e => {{ if (e.target.matches("img.zoom")) e.target.classList.toggle("big"); }});</script>
</body></html>'''


NEW_FORM = '''<form class="new" method="get" action="/draft"><h2>Nueva recomendación</h2>
<label for="ev">El concierto <small>(su enlace en agendaunderground.es, el post de Instagram del que salió, o su clave)</small></label>
<input type="text" id="ev" name="ev" required placeholder="https://agendaunderground.es/e/2026-12-25_funhouse_grizzlygreasy">
<button class="go">Abrir</button></form>'''

_con = {"at": 0.0, "con": None, "file": None, "stamp": "", "next": None, "thread": None}
CHECK = 300  # seconds between looks at whether GitHub has published another database


def _use(f: Path, stamp: str, at: float) -> None:
    from .home import open_copy
    old, old_file = _con["con"], _con["file"]
    _con.update(con=open_copy(f), file=f, stamp=stamp, at=at)
    if old is not None:
        old.close()
        import shutil
        shutil.rmtree(old_file.parent, ignore_errors=True)


def _mine(pulled: Path) -> Path:
    """This Mac's database, just pulled or published, copied: ./pull.sh refuses while another program has it open."""
    import sqlite3
    import tempfile
    from .home import COPY
    f = Path(tempfile.mkdtemp(prefix=COPY)) / "agenda.db"
    src, dst = sqlite3.connect(f"file:{pulled.parent / 'agenda.db'}?mode=ro", uri=True), sqlite3.connect(f)
    try:
        src.backup(dst)
    finally:
        src.close()
        dst.close()
    return f


def _fetch(stamp: str) -> None:
    """In a thread: the published database, only if it isn't the one we have."""
    from . import home
    try:
        new = home.published_stamp()
        if not new or new != stamp:
            _con["next"] = (home.published_file(), new)
    except Exception as e:  # noqa: BLE001 - the page goes on with the copy it has
        print(f"  no he podido bajar la base de datos: {e}", flush=True)


def _db(fresh: bool = False):
    """The published database. Never waited for while there is a copy (owner, 2026-12-30: "cuando hago click a un enlace es
    muyyyy lento": it was downloaded again every 30 minutes, 15 s with the page stopped): a newer one is looked for in a thread and
    used from the next click. Once this Mac has published or pulled (pulled.txt), its own is taken at once: a show corrected
    in a session was still the old one here (owner, 2026-12-27). `fresh` waits for the newest."""
    from .config import DATA
    pulled = DATA / "pulled.txt"
    changed = pulled.stat().st_mtime if pulled.exists() else 0
    if changed > _con["at"] and (DATA / "agenda.db").exists():
        _con["next"] = None  # older than what this Mac has just published
        _use(_mine(pulled), pulled.read_text().strip(), changed)
    t = _con["thread"]
    if not (t and t.is_alive()) and not _con["next"] and (fresh or _con["con"] is None or time.time() - _con.get("looked", 0) > CHECK):
        _con["looked"] = time.time()
        t = _con["thread"] = threading.Thread(target=_fetch, args=(_con["stamp"],), daemon=True)
        t.start()
    if t and (fresh or _con["con"] is None):
        t.join()
    if _con["next"]:
        (f, stamp), _con["next"] = _con["next"], None
        _use(f, stamp, time.time())
    if _con["con"] is None:
        raise RuntimeError("no he podido bajar la base de datos publicada")
    return _con["con"]


_sched = {"at": 0.0, "items": []}


def _scheduled(fresh: bool = False) -> list[dict]:
    """schedule.json as shown on the page, never to change it: asking GitHub takes a second, so what was read over a minute ago is
    shown and read again in a thread. After a change (`at` 0) it is waited for."""
    if fresh or not _sched["at"]:
        _sched.update(items=insta.schedule_get(), at=time.time())
    elif time.time() - _sched["at"] > 60:
        was = _sched["at"] = time.time()

        def again():
            try:
                items = insta.schedule_get()
            except (SystemExit, Exception):  # noqa: BLE001 - the next look will do
                return
            if _sched["at"] == was:  # nothing was changed or read meanwhile
                _sched["items"] = items
        threading.Thread(target=again, daemon=True).start()
    return _sched["items"]


_job = threading.Lock()


def _site_state(key: str) -> dict:
    f = insta.DIR / insta.slug(key) / "site.json"
    return json.loads(f.read_text()) if f.exists() else {}


def _set_site(key: str, **st) -> None:
    f = insta.DIR / insta.slug(key) / "site.json"
    f.write_text(json.dumps({**_site_state(key), **st, "at": time.strftime("%H:%M")}, ensure_ascii=False))


def fix_site(key: str, fix: dict, src: dict | None, tags: list[str] = (), why: str = "") -> None:
    """The show's record on the site, like a session would: ./pull.sh, the change, ./publish.sh (in a thread: minutes)."""
    import subprocess
    from . import db, enrich
    with _job:
        root = insta.ROOT
        try:
            _set_site(key, state="running", text="Bajando la base de datos publicada…")
            r = subprocess.run(["./pull.sh"], cwd=root, capture_output=True, text=True, timeout=900)
            if r.returncode:
                return _set_site(key, state="error", text="No he podido bajar la base de datos: " + (r.stderr or r.stdout)[-300:])
            con = db.connect()
            try:
                changed = enrich.apply(con, key, fix, src, why) if fix or src else []
                if new := enrich.add_tags(con, list(tags)):
                    changed.append(f"{new} cuenta{'s' if new > 1 else ''} nueva{'s' if new > 1 else ''} para explorar")
            finally:
                con.close()
            if not changed and not src:
                return _set_site(key, state="done", text="Nada que cambiar en la web.")
            _set_site(key, state="running", text="Publicando (" + (", ".join(changed) or "solo la fuente") + ")… tarda unos minutos.")
            r = subprocess.run(["./publish.sh"], cwd=root, capture_output=True, text=True, timeout=3600)
            if r.returncode:
                return _set_site(key, state="error", text="No se ha publicado: " + (r.stderr or r.stdout)[-400:])
            _set_site(key, state="done", text="Ficha de la web corregida y publicada: " + (", ".join(changed) or "fuente añadida")
                      + ". Se verá en la web en unos minutos.")
        except Exception as e:  # noqa: BLE001 - told on the page
            _set_site(key, state="error", text=f"{type(e).__name__}: {e}")


def start_fix(key: str, fix: dict, src: dict | None, tags: list[str] = (), why: str = "") -> None:
    """fix_site in a thread, written down first: a page closed half way takes it up again when it opens (`resume`)."""
    _set_site(key, state="running", text="En cola…", job={"fix": fix, "src": src, "tags": list(tags), "why": why})
    threading.Thread(target=fix_site, args=(key, fix, src, list(tags), why), daemon=True).start()


def _resume(key: str, job: dict, tries: int = 8, wait: float = 600) -> None:
    for i in range(tries):  # ./pull.sh refuses for an hour when the copy was changed and not published
        fix_site(key, job["fix"], job["src"], job["tags"], job["why"])
        if _site_state(key).get("state") != "error":
            return
        if i < tries - 1:
            time.sleep(wait)


def resume() -> list[str]:
    """Corrections cut half way (owner, 2026-12-27: Cremita Jam's new poster went out on Instagram and never reached the
    site, "Publicando…" for a week): done again, or said, if from before jobs were written down."""
    again = []
    for f in sorted(insta.DIR.glob("*/site.json")):
        st, meta = json.loads(f.read_text()), f.parent / "meta.json"
        if st.get("state") != "running" or not meta.exists():
            continue
        key = json.loads(meta.read_text())["key"]
        if job := st.get("job"):
            again.append(key)
            threading.Thread(target=_resume, args=(key, job), daemon=True).start()
        else:
            _set_site(key, state="error", text="Se cortó a medias: la web no tiene este cambio. Vuelve a completar la ficha con el enlace.")
    return again


def find_key(con, s: str) -> str | None:
    s = s.strip()
    if insta.free(s) and _meta(s):
        return s
    if m := re.search(r"/e/([^/?#]+)", s):
        r = con.execute("SELECT key FROM events WHERE replace(key, '|', '_') = ?", (unquote(m.group(1)).removesuffix(".html"),)).fetchone()
        return r[0] if r else None
    if m := re.search(r"instagram\.com/(?:[^/]+/)?(?:p|reel)/([^/?#]+)", s):
        r = con.execute("SELECT key FROM events WHERE sources LIKE ? ORDER BY date DESC", (f"%/p/{m.group(1)}/%",)).fetchone()
        return r[0] if r else None
    r = con.execute("SELECT key FROM events WHERE key = ?", (s,)).fetchone()
    return r[0] if r else None


# The slow parts of a draft (its images; reading the link that completes it), each in a thread: the page opens at once and
# asks how they go (owner, 2026-12-30: "que no me bloquee el proceso, si no q la imagen se vaya generando en background")
_work: dict[str, dict] = {}
MAKING, COMPLETING = "Generando las imágenes…", "Leyendo el enlace para completarlo… un post que no tenemos puede tardar un par de minutos."


def _busy(key: str) -> str:
    """What is being done with this draft, else ""."""
    w = _work.get(key)
    return w["text"] if w and w["thread"].is_alive() else ""


def _start(key: str, text: str, job) -> None:
    def run():
        try:
            job()
        except (SystemExit, Exception) as e:  # noqa: BLE001 - told on the page
            w["error"] = str(e) or type(e).__name__
    w = _work[key] = {"text": text, "error": "", "thread": threading.Thread(target=run, daemon=True)}
    w["thread"].start()


def _make_images(key: str) -> None:
    d = insta.DIR / insta.slug(key)
    try:
        insta.images(d)
    except (SystemExit, Exception) as e:
        (d / "meta.json").unlink(missing_ok=True)  # no images, no draft: opening it again tries again
        raise RuntimeError(f"No he podido generar las imágenes: {e}") from e


def _complete(file: Path, key: str, link: str, account: str) -> None:
    """The draft made again with what the owner's link says of the show, and the site's record corrected with it."""
    from . import enrich
    from .home import open_copy
    con = open_copy(file)  # SQLite: a connection of this thread's own
    try:
        ev = dict(con.execute("SELECT * FROM events WHERE key=?", (key,)).fetchone())
        ev["artists"] = json.loads(ev["artists"] or "[]")
        src = enrich.read(con, link, account)
        fix = enrich.judge(ev, src)
        if not fix["same_show"]:
            raise RuntimeError("ese enlace no parece de este concierto (otra fecha o sitio)")
        d = insta.DIR / insta.slug(key)
        d.mkdir(parents=True, exist_ok=True)
        if src["image"]:
            insta._poster_jpg(src["image"], d / "poster.jpg")
        m = _meta(key)
        for k in ("band", "genre"):  # made again from what the link says
            m.pop(k, None)
        m["source"] = src["url"]
        (d / "meta.json").write_text(json.dumps(m, ensure_ascii=False, indent=1))
        # the accounts the post names (and its own) to tag, unless the owner chose them already
        tags = None if m.get("tags") else list(dict.fromkeys(
            [*([src["account"]] if src["account"] else []), *src["mentions"]]))[:20] or None  # Meta's limit; 10 left @ce.lia.tron out
        insta.draft(con, key, tags=tags, fix={k: fix[k] for k in fix if k != "same_show"})
        if waiting := pending(key):
            insta.schedule(key, waiting)
    except (SystemExit, Exception) as e:
        if "caption" not in _meta(key):  # it wasn't a draft yet
            (insta.DIR / insta.slug(key) / "meta.json").unlink(missing_ok=True)
        why = ("tu sesión de Claude en este Mac ha caducado: escribe «claude auth login» en una terminal y vuelve a"
               " probar" if "authenticate" in str(e) else str(e))
        raise RuntimeError(f"No he podido completarlo: {why}") from e
    finally:
        con.close()
    start_fix(key, fix, src, [t["username"] for t in _meta(key).get("tags", [])])


def _meta(key: str) -> dict:
    f = insta.DIR / insta.slug(key) / "meta.json"
    return json.loads(f.read_text()) if f.exists() else {}


def _drafts() -> str:
    """Drafts made here or in a session, not scheduled or published yet."""
    rows = []
    for f in sorted(insta.DIR.glob("*/meta.json"), reverse=True):
        m = json.loads(f.read_text())
        if m.get("key") and not m.get("scheduled") and not m.get("published"):
            rows.append(f'<li><a href="/draft?ev={quote(m["key"])}">{html.escape(m.get("band", m["key"]))}</a> '
                        f'<small>{html.escape(m["key"][:10])}</small></li>')
    return f"<h2>Borradores sin programar</h2><ul>{''.join(rows)}</ul>" if rows else ""


# a box per account in the text field, kept up to date as the owner types; both forms send the choice
COLLAB_JS = """<script>
(() => {
  const field = document.getElementById("tags"), set = document.getElementById("collab"), box = set.querySelector("div");
  const max = +set.dataset.max, on = new Set(set.dataset.on.split(" ").filter(Boolean)), seen = new Set();
  const names = () => [...new Set(field.value.split(/[\\s,]+/).map((x) => x.replace(/^@+/, "")).filter(Boolean))];
  names().forEach((n) => seen.add(n));
  function draw(typed) {
    const all = names();
    const chosen = () => all.filter((n) => on.has(n)).length;
    if (!typed) all.forEach((n) => { if (!seen.has(n)) { seen.add(n); if (chosen() < max) on.add(n); } });
    const full = chosen() >= max;
    box.replaceChildren(...all.map((n) => {
      const l = document.createElement("label"), c = document.createElement("input");
      c.type = "checkbox"; c.name = "collab"; c.value = n; c.checked = on.has(n); c.disabled = full && !c.checked;
      c.onchange = () => { c.checked ? on.add(n) : on.delete(n); draw(true); };
      l.append(c, " @" + n); return l;
    }));
    set.hidden = !all.length;
    document.getElementById("collabN").textContent = `(${chosen()} de ${max} como mucho)`;
  }
  field.addEventListener("input", () => draw(true));   // half a name isn't an account yet
  field.addEventListener("change", () => draw(false));
  document.querySelector('form[action="/schedule"]').addEventListener("submit", (ev) => {
    for (const [k, v] of [["collab_sent", "1"], ...names().filter((n) => on.has(n)).map((n) => ["collab", n])]) {
      const h = document.createElement("input"); h.type = "hidden"; h.name = k; h.value = v; ev.target.append(h);
    }
  });
  draw(false);
})();
</script>"""

# while something is being done: no saving nor scheduling, and the page asks until it is over, without losing what is typed
BUSY_JS = """<script>
(() => {
  const p = document.getElementById("busy"), key = p.dataset.key, reload = p.dataset.reload === "1";
  const forms = [...document.querySelectorAll("form.edit")], btns = forms.flatMap((f) => [...f.querySelectorAll("button")]);
  let typed = false;
  forms.forEach((f) => f.addEventListener("input", () => { typed = true; }));
  btns.forEach((b) => { b.disabled = true; });
  const ask = async () => {
    const r = await fetch("/busy?ev=" + encodeURIComponent(key)).then((x) => x.json()).catch(() => ({ busy: "?" }));
    if (r.busy) return setTimeout(ask, 500);
    if (r.error) { p.className = "err"; p.textContent = r.error; }
    else if (reload && !typed) return location.replace("/draft?ev=" + encodeURIComponent(key));
    else if (reload) p.textContent = "Ya está completado. Recarga para verlo (perderás lo que has escrito sin guardar).";
    else { document.querySelectorAll("img[data-src]").forEach((i) => { i.src = i.dataset.src; i.hidden = false; }); p.remove(); }
    if (!(reload && !r.error)) btns.forEach((b) => { b.disabled = false; });
  };
  setTimeout(ask, 300);
})();
</script>"""


def pending(key: str) -> dict[str, str]:
    """What of this show is still waiting to go out: {kind: 'YYYY-MM-DD HH:MM'}."""
    return {i["kind"]: i["at"] for i in _scheduled()
            if i["key"] == key and not i.get("done") and not i.get("dropped")}


def default_times(key: str, now: dt.datetime | None = None) -> dict[str, str]:
    """The hours the owner most often picks (2026-12-21: "pre-rellenes esos text box… evitamos error humano"): the post
    3 days before the show at 12:00, the story on the day at 12:00. An hour already gone is left empty."""
    try:
        day = dt.date.fromisoformat(key[:10])
    except ValueError:
        return {}
    now = now or dt.datetime.now()
    out = {"post": dt.datetime.combine(day - dt.timedelta(days=3), dt.time(12)),
           "story": dt.datetime.combine(day, dt.time(12))}
    return {k: f"{v:%Y-%m-%d %H:%M}" for k, v in out.items() if v > now}


def _new_bill(key: str, m: dict) -> str:
    """The show's bill when its record was corrected after this draft was made, else ""."""
    if not m.get("bill") or m.get("free") or m.get("published") or (m.get("fix") or {}).get("artists"):
        return ""
    try:
        r = _db().execute("SELECT artists, title FROM events WHERE key=?", (key,)).fetchone()
    except Exception:  # noqa: BLE001 - no database now: the draft is shown all the same
        return ""
    now = (insta.bill(json.loads(r[0] or "[]")) or r[1]) if r else ""
    return now if now != m["bill"] else ""


def draft_page(key: str, error: str = "", note: str = "") -> str:
    m = _meta(key)
    v = lambda k: html.escape(m.get(k) or "", quote=True)
    s = insta.slug(key)
    stamp = int(time.time())
    busy = _busy(key)
    if not busy and not error:
        error = _work.pop(key, {}).get("error", "")
    src_ = "hidden data-src" if busy == MAKING else "src"
    imgs = (f'<div class="imgs"><img class="zoom" {src_}="/img/{s}/post.jpg?{stamp}" title="Ver más grande">'
            f'<img class="zoom" {src_}="/img/{s}/story.jpg?{stamp}" title="Ver más grande"></div>'
            f'<pre>{html.escape(m.get("caption", ""))}</pre>') if m else "<p>Aún sin imágenes.</p>"
    tags = " ".join(t["username"] for t in m.get("tags", []))
    why = "; ".join(f'@{t["username"]}: {t["why"]}' for t in m.get("tags", []))
    sched = pending(key)
    usual = {} if sched else default_times(key)  # a new one: the owner's usual hours, filled in, never scheduled by themselves
    at = lambda k: (sched.get(k) or usual.get(k) or "").replace(" ", "T")
    kinds = {"post": "la publicación", "story": "la story"}
    waiting = (f'<p class="note">Programado: {", ".join(f"{kinds[k]} el {_day(a)[0].lower() + _day(a)[1:]} a las {a[11:]}" for k, a in sorted(sched.items()))}. '
               "Lo que guardes aquí cambia también lo programado.</p>") if sched else ""
    note = f'<p class="note ok">{html.escape(note)}</p>' if note else ""
    if (new := _new_bill(key, m)):
        note += (f'<p class="err">La ficha de la web ha cambiado: ahora tocan {html.escape(new)}. Guarda para volver a generar las '
                 'imágenes y el texto.</p>')
    done = m.get("published", {})
    err = f'<p class="err">{html.escape(error)}</p>' if error else ""
    if busy:
        err += (f'<p class="note" id="busy" role="status" data-key="{html.escape(key, quote=True)}" '
                f'data-reload="{int(busy != MAKING)}">{html.escape(busy)}</p>')
    site = _site_state(key)
    site = (f'<p class="note{" ok" if site.get("state") == "done" else ""}">Ficha de la web ({site["at"]}): '
            f'{html.escape(site["text"])}{" Recarga para ver cómo va." if site.get("state") == "running" else ""}</p>') if site else ""
    src = m.get("source")
    enrich_form = f'''<form class="edit" method="post" action="/enrich"><input type="hidden" name="key" value="{html.escape(key, quote=True)}">
<label for="link">Completar con un enlace <small>(un post de Instagram o una página con los datos de este concierto: se toman de
ahí el cartel, los grupos, la hora, el precio y el estilo, y se corrige también la ficha de la web){
    " · ahora: " + html.escape(src) if src else ""}</small></label>
<input type="text" id="link" name="link" placeholder="https://www.instagram.com/p/…" required>
<button class="go">Completar</button> <small>Un post que no tenemos guardado puede tardar un par de minutos: a Instagram se le
pide sin cuenta y despacio.</small></form>'''
    discard = f'''<form method="post" action="/discard" onsubmit="return confirm('¿Descartar este borrador?{
        " También se quita lo programado." if sched else ""}')"><input type="hidden" name="key" value="{html.escape(key, quote=True)}">
<button>Descartar borrador</button></form>''' if not done else ""
    title = m.get("band")
    if not title:
        try:
            title = _db().execute("SELECT title FROM events WHERE key=?", (key,)).fetchone()[0]
        except Exception:  # noqa: BLE001 - the key will do
            title = key
    if m.get("free"):  # the owner's own image: no show behind it, only the caption and the accounts
        enrich_form = ""
    body = f'''<h2>{html.escape(title)}</h2><p><small>{html.escape(key)}</small></p>{err}{note}{site}{waiting}{imgs}
{enrich_form}
<form class="edit" method="post" action="/draft"><input type="hidden" name="key" value="{html.escape(key, quote=True)}">
<label for="intro">Tu texto <small>(abre el pie de la publicación; la story no lleva texto)</small></label>
<textarea id="intro" name="intro">{v("intro")}</textarea>
<label for="tags">Cuentas a etiquetar <small>(separadas por espacios){
    " · ahora: " + html.escape(why) if why else ""}</small></label>
<input type="text" id="tags" name="tags" value="{html.escape(tags, quote=True)}">
<input type="hidden" name="collab_sent" value="1">
<fieldset id="collab" data-max="{insta.MAX_COLLAB}" data-on="{html.escape(" ".join(insta.collaborators(m.get("tags", []))), quote=True)}">
<legend>Invitar como colaborador <small id="collabN"></small></legend><div></div>
<small>A quien marques le llega la invitación y, si la acepta, la publicación sale también en su perfil. A los demás solo se les
etiqueta. En la story se etiqueta a todos.</small></fieldset>
<div class="row"><div><label for="genre">Estilo en la imagen</label><input type="text" id="genre" name="genre" value="{v("genre")}"></div>
<div><label for="date">Fecha en la imagen</label><input type="text" id="date" name="date" value="{v("date_label")}"></div></div>
<div class="row"><div><label for="band">Grupos en la imagen</label><input type="text" id="band" name="band" value="{v("band")}"></div>
<div><label for="place">Sala / ciudad en la imagen</label><input type="text" id="place" name="place" value="{v("place")}"></div></div>
{"" if m.get("free") else f'''<label for="text">Datos del pie <small>(vacío: se escriben solos desde la ficha)</small></label>
<textarea id="text" name="text">{v("text")}</textarea>'''}
<button class="go">Guardar y volver a generar las imágenes</button></form>
<form class="edit" method="post" action="/schedule"><input type="hidden" name="key" value="{html.escape(key, quote=True)}">
<h2>Programar</h2><p>Con las imágenes de arriba tal como están. Deja vacía la hora de lo que no quieras publicar (si ya
estaba programado, se quita). Lo que esté en pausa sigue en pausa. La story lleva «¡Hoy!» solo si sale el mismo día del concierto.</p>
<div class="row"><div><label for="post_at">Publicación {("· ya publicada" if "post" in done else "")}</label>
<input type="datetime-local" id="post_at" name="post_at" value="{at("post")}"{" disabled" if "post" in done else ""}></div>
<div><label for="story_at">Story {("· ya publicada" if "story" in done else "")}</label>
<input type="datetime-local" id="story_at" name="story_at" value="{at("story")}"{" disabled" if "story" in done else ""}></div></div>
<button class="go">Programar</button></form>{discard}{COLLAB_JS}{BUSY_JS if busy else ""}'''
    return _wrap(body)


def stats_page(con, items: list[dict]) -> str:
    """What the owner has recommended most (owner, 2026-12-20: provinces, styles, venues): each show once, published
    or scheduled; a show of two styles counts in both."""
    from . import metrics
    ig = metrics.instagram(con, items)
    live = [i for i in items if not i.get("dropped") and not i.get("paused")]
    done = [i for i in live if i.get("done")]
    count = lambda kind, its: sum(i["kind"] == kind for i in its)
    head = (f'<p class="totals"><b>{ig["ig_recommended"]}</b> conciertos recomendados · '
            f'<b>{count("post", done)}</b> publicaciones y <b>{count("story", done)}</b> stories publicadas · '
            f'<b>{count("post", live) - count("post", done)}</b> publicaciones y <b>{count("story", live) - count("story", done)}</b>'
            " stories por salir</p>")

    def bars(title: str, rows: list[dict]) -> str:
        top = max((r["shows"] for r in rows), default=1)
        li = "".join(f'<li><span class="n">{html.escape(r["name"])}</span><span class="bar" style="width:{r["shows"] / top * 100:.0f}%">'
                     f'</span><b>{r["shows"]}</b></li>' for r in rows)
        return f'<section class="stat"><h3>{title}</h3><ol>{li or "<li>Nada aún</li>"}</ol></section>'

    body = (f'<h2>Lo que más has recomendado</h2>{head}<div class="stats">'
            + bars("Estilos", ig["ig_styles"]) + bars("Provincias", ig["ig_provinces"])
            + bars("Ciudades", ig["ig_cities"]) + bars("Salas", ig["ig_venues"]) + "</div>"
            '<p><small>Cada concierto cuenta una vez, publicado o programado. Uno de dos estilos cuenta en los dos. '
            "Estilo, ciudad y sala son los de su ficha en la web.</small></p>")
    return _wrap(body)


class _Handler(BaseHTTPRequestHandler):
    def _send(self, code: int, body: str, ctype: str = "text/html; charset=utf-8", **headers) -> None:
        data = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        for k, v in headers.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:  # noqa: N802
        path, _, qs = self.path.partition("?")
        if path == "/":
            try:
                return self._send(200, page(_scheduled(fresh=True)))
            except RuntimeError as e:
                return self._send(200, _wrap(f'<p class="err">{html.escape(str(e))}. Recarga en un momento.</p>'))
        if path == "/stats":
            return self._send(200, stats_page(_db(), _scheduled()))
        if path == "/draft":
            ev = parse_qs(qs).get("ev", [""])[0]
            key = find_key(_db(), ev) or find_key(_db(fresh=True), ev)  # a show published a moment ago
            if not key:
                return self._send(200, _wrap(NEW_FORM + f'<p class="err">No encuentro ese concierto en la agenda: {html.escape(ev)}</p>'))
            failed = _work.get(key, {}).get("error")  # told once; opening it again tries again
            if not _busy(key) and not failed and (not (m := _meta(key)) or "making" in m):
                try:
                    insta.draft(_db(), key, later=True)
                    _start(key, MAKING, lambda: _make_images(key))
                except (SystemExit, Exception) as e:  # noqa: BLE001 - shown on the page
                    return self._send(200, draft_page(key, f"No he podido generar las imágenes: {e}"))
            ok = parse_qs(qs).get("ok") == ["1"]
            return self._send(200, draft_page(key, note="Guardado: lo programado ya lleva estas imágenes y este texto." if ok else ""))
        if path == "/busy":
            key = parse_qs(qs).get("ev", [""])[0]
            busy = _busy(key)
            return self._send(200, json.dumps({"busy": busy, "error": "" if busy else _work.pop(key, {}).get("error", "")}),
                              "application/json")
        if m := re.fullmatch(r"/img/([a-z0-9-]+)/(post|story)\.jpg", path):
            f = insta.DIR / m.group(1) / f"{m.group(2)}.jpg"
            if f.exists():
                data = f.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "image/jpeg")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
        self._send(404, "no")

    def do_POST(self) -> None:  # noqa: N802
        sent = parse_qs(self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode(), keep_blank_values=True)
        form = {k: v[0] for k, v in sent.items()}
        collab = sent.get("collab", []) if "collab_sent" in form else None  # None: the page said nothing about it
        key = form.get("key", "")
        _sched["at"] = 0  # what is changed is read from GitHub, not from the page's memory
        try:
            self._post(key, form, collab)
        finally:
            _sched["at"] = 0

    def _post(self, key: str, form: dict, collab: list[str] | None) -> None:
        if self.path in ("/draft", "/schedule", "/enrich", "/discard") and _busy(key):  # the page's buttons are off meanwhile
            return self._send(200, draft_page(key, "Espera a que termine lo que está en marcha."))
        _work.pop(key, None)
        if self.path == "/cancel":
            if key and form.get("kind") in ("post", "story"):
                insta.cancel(key, (form["kind"],))
            return self._send(303, "", Location="/")
        if self.path in ("/pause", "/resume") and key and form.get("kind") in ("post", "story"):
            try:
                getattr(insta, self.path[1:])(key, form["kind"])
            except (SystemExit, Exception) as e:  # noqa: BLE001
                return self._send(200, _wrap(f'<p class="err">No se ha podido: {html.escape(str(e))}</p><p><a href="/">Volver</a></p>'))
            return self._send(303, "", Location="/")
        if self.path == "/draft" and key:
            before = _meta(key)
            tags = [t.lstrip("@") for t in re.split(r"[\s,]+", form.get("tags", "")) if t.strip("@ ")]
            try:
                insta.draft(_db(), key, form.get("genre") or None, form.get("band") or None, form.get("place") or None,
                            tags, form.get("text", ""), form.get("intro", ""), form.get("date") or None, None, collab)
            except (SystemExit, Exception) as e:  # noqa: BLE001
                return self._send(200, draft_page(key, f"No he podido generar las imágenes: {e}"))
            # the owner's own corrections reach the site (owner, 2026-12-20): a bill or style written by hand, and the
            # accounts tagged that the network lacks
            from . import enrich
            changed = {k: form.get(k, "") for k in ("band", "genre") if form.get(k, "") and form.get(k) != before.get(k, "")}
            fix = enrich.from_draft(changed.get("genre", ""), changed.get("band", ""))
            new_tags = [t for t in tags if t not in {x["username"] for x in before.get("tags", [])}]
            if (fix or new_tags) and not insta.free(key):
                start_fix(key, fix, None, new_tags, "corregido por el owner en la página de Instagram")
            if waiting := pending(key):  # what is scheduled goes out as it looks now
                try:
                    insta.schedule(key, waiting)
                except (SystemExit, Exception) as e:  # noqa: BLE001
                    return self._send(200, draft_page(key, f"Imágenes nuevas, pero lo programado no ha cambiado: {e}"))
                return self._send(303, "", Location=f"/draft?ev={quote(key)}&ok=1")
            return self._send(303, "", Location=f"/draft?ev={quote(key)}")
        if self.path == "/discard" and key:
            if not _meta(key).get("published"):
                if pending(key):
                    insta.cancel(key)
                import shutil
                shutil.rmtree(insta.DIR / insta.slug(key), ignore_errors=True)
            return self._send(303, "", Location="/")
        if self.path == "/enrich" and key:
            _db()  # the newest there is
            file = _con["file"]
            _start(key, COMPLETING, lambda: _complete(file, key, form.get("link", ""), form.get("account", "")))
            return self._send(303, "", Location=f"/draft?ev={quote(key)}")
        if self.path == "/schedule" and key:
            when = {k: form[f"{k}_at"].replace("T", " ") for k in ("post", "story") if form.get(f"{k}_at")}
            off = tuple(k for k in pending(key) if k not in when)
            if not when and not off:
                return self._send(200, draft_page(key, "Pon al menos una hora."))
            if collab is not None and (m := _meta(key)):  # boxes changed without saving first
                m["tags"] = insta.invited(m.get("tags", []), collab)
                (insta.DIR / insta.slug(key) / "meta.json").write_text(json.dumps(m, ensure_ascii=False, indent=1))
            try:
                if off:
                    insta.cancel(key, off)
                if when:
                    insta.schedule(key, when)
            except (SystemExit, Exception) as e:  # noqa: BLE001
                return self._send(200, draft_page(key, f"No se ha podido programar: {e}"))
            return self._send(303, "", Location="/")
        self._send(404, "no")

    def log_message(self, *a) -> None:
        pass


def _code() -> float:
    """When the code last changed."""
    return max(p.stat().st_mtime for p in Path(__file__).parent.glob("*.py"))


def _stale(started: float, now: float | None = None) -> bool:
    """New code is there, whole (untouched for 5 s, and it compiles), and nothing of ours is half done."""
    changed = _code()
    if changed <= started or (now or time.time()) - changed < 5 or threading.active_count() > 1:
        return False
    try:
        for p in Path(__file__).parent.glob("*.py"):
            compile(p.read_text(), str(p), "exec")
    except SyntaxError:
        return False
    return True


class _Server(HTTPServer):
    """Starts itself again when the code changes (owner, 2026-12-22: the usual hours, added 3 minutes after this page
    had been started, were missing from it for a day)."""
    started = 0.0

    def service_actions(self):  # between requests, twice a second
        if _stale(self.started):
            print("Hay una versión nueva: me reinicio.", flush=True)
            self.server_close()
            os.execv(sys.executable, [sys.executable, "-m", "agenda", *sys.argv[1:]])


def serve(port: int = PORT) -> None:
    started = _code()
    print(f"Instagram programado: http://localhost:{port}/  (Ctrl+C para parar)", flush=True)
    server = _Server(("127.0.0.1", port), _Handler)  # one request at a time: one SQLite connection
    server.started = started
    for key in resume():
        print(f"  se retoma la corrección de {key}, cortada a medias", flush=True)
    server.serve_forever()
