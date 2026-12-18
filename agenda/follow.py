"""Follow a search on Telegram (owner, 2026-12-18: "que la gente se suscriba al bot… «todos los de granada», «todos los
q incluyan la palabra X», «punk en almería»"; "no me gusta q dependan de mi mac").

The agenda's "Seguir en Telegram" opens the public bot with the search in its start code (t.me/<bot>?start=<code>).
A Cloudflare Worker (bot/worker.js) answers the bot and keeps, in Cloudflare's D1, one row per followed search: the
chat's number, the code and the last day already sent (`upto`). Nothing else: no name, user name or phone.
Every morning GitHub Actions (.github/workflows/follow.yml) asks the Worker for the rows, sends each chat the shows of
its search that came in since (`events.born`), and tells the Worker what it sent. The Mac takes no part.

The code (Telegram allows 64 characters of [A-Za-z0-9_-]): "p" + one character per province (its place in
config.PROVINCES), "s" + one per style (its place in config.STYLES), "q" + the search text's words joined by "-";
parts joined by "_". "t" = everything. The page encodes it (`followCode` in templates/index.html) the same way.
Dates aren't followed: a follow is about what comes next."""
from __future__ import annotations

import datetime as dt
import html
import json
import os
import re
import time
import unicodedata
import urllib.parse
import urllib.request

from .config import PROVINCES, STYLES

ALPHA = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"  # the order is part of every code given out
PROV = list(PROVINCES)  # new provinces or styles go at the end of their lists, or old codes change meaning
STY = list(STYLES)
SITE = "https://agendaunderground.es/"
MAX_LINES = 25
WEEK = 7  # a new follower first gets the next 7 days (owner, 2026-12-18), from the Worker at once (site/seguir-7d.json)
CODE_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def norm(s) -> str:
    s = unicodedata.normalize("NFD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return " ".join(re.findall(r"[a-z0-9]+", s))


def encode(provinces=(), styles=(), q: str = "") -> str:
    parts = []
    if provinces:
        parts.append("p" + "".join(sorted(ALPHA[PROV.index(p)] for p in provinces)))
    if styles:
        parts.append("s" + "".join(sorted(ALPHA[STY.index(s)] for s in styles)))
    if norm(q):
        parts.append("q" + norm(q).replace(" ", "-"))
    return "_".join(parts) or "t"


def decode(code: str) -> dict | None:
    """{'p': set of province names, 's': set of style keys, 'q': normalised text}; None when it isn't a code."""
    if not CODE_RE.match(code or ""):
        return None
    f = {"p": set(), "s": set(), "q": ""}
    if code == "t":
        return f
    for part in code.split("_"):
        k, v = part[:1], part[1:]
        if k == "p" and v and all(c in ALPHA[:len(PROV)] for c in v):
            f["p"] = {PROV[ALPHA.index(c)] for c in v}
        elif k == "s" and v and all(c in ALPHA[:len(STY)] for c in v):
            f["s"] = {STY[ALPHA.index(c)] for c in v}
        elif k == "q" and v:
            f["q"] = norm(v.replace("-", " "))
        else:
            return None
    return f


def label(f: dict) -> str:
    """'«kraanium», Punk / Hardcore en Almería y Granada'."""
    what = ", ".join([f"«{f['q']}»"] * bool(f["q"]) + [STYLES[s] for s in sorted(f["s"], key=STY.index)]) or "todos los conciertos"
    ps = sorted(f["p"], key=PROV.index)
    where = "toda España" if not ps else ps[0] if len(ps) == 1 else ", ".join(ps[:-1]) + " y " + ps[-1]
    return f"{what} en {where}"


def agenda_link(f: dict) -> str:
    q = {}
    if f["p"]:
        q["prov"] = ",".join(sorted(norm(p).replace(" ", "-") for p in f["p"]))  # the page's slugs, not conciertos.club's
    if f["s"]:
        q["estilo"] = ",".join(sorted(f["s"]))
    if f["q"]:
        q["q"] = f["q"]
    return SITE + ("?" + urllib.parse.urlencode(q, safe=",") if q else "")


def shows(con, since: str | None, until: str) -> list[dict]:
    """Upcoming shown shows that came in after `since` and by `until` (days; `since` None = all upcoming in 7 days),
    with what the agenda's search looks at."""
    from . import subgenres
    from .db import shown_row
    today = dt.date.today().isoformat()
    if since is None:
        sql, args = "date>=? AND date<=? AND COALESCE(fit,1)>0", (today, (dt.date.today() + dt.timedelta(days=WEEK - 1)).isoformat())
    else:
        sql, args = "date>=? AND COALESCE(fit,1)>0 AND born>? AND born<=?", (today, since, until)
    out = []
    for r in con.execute(f"SELECT * FROM events WHERE {sql} ORDER BY date, time", args):
        r = shown_row(r)
        arts = json.loads(r["artists"] or "[]")
        sg = subgenres.of_event(r)
        hay = norm(" ".join([r["title"] or "", " ".join(arts), r["venue"] or "", r["city"] or "", r["province"] or "",
                             r["description"] or "", " ".join(s.get("account") or "" for s in json.loads(r["sources"])),
                             " ".join(subgenres.label(s) for s in sg)]))
        out.append({"k": r["key"].replace("|", "_"), "d": r["date"], "t": r["time"], "ti": r["title"] or ", ".join(arts),
                    "v": r["venue"], "c": r["city"], "p": r["province"], "g": set(json.loads(r["genres"] or "[]")),
                    "h": f" {hay} "})
    return out


def matches(e: dict, f: dict) -> bool:
    return ((not f["p"] or e["p"] in f["p"]) and (not f["s"] or bool(e["g"] & f["s"]))
            and (not f["q"] or f" {f['q']}" in e["h"]))


DAYS = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]
MONTHS = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]


def message(f: dict, evs: list[dict], first: bool) -> str:
    e = html.escape
    head = ("Para empezar, lo que hay en los próximos 7 días" if first else
            "Conciertos nuevos en la agenda") + f" · <b>{e(label(f))}</b>"
    lines = [head, ""]
    for x in evs[:MAX_LINES]:
        d = dt.date.fromisoformat(x["d"])
        when = f"{DAYS[d.weekday()]} {d.day} {MONTHS[d.month - 1]}" + (f", {x['t']}" if x["t"] else "")
        where = ", ".join(dict.fromkeys(w for w in (x["v"], x["c"] or x["p"]) if w))
        lines.append(f"<b>{e(when)}</b> · <a href=\"{SITE}e/{e(x['k'])}\">{e(x['ti'] or '')}</a>" + (f" · {e(where)}" if where else ""))
    if len(evs) > MAX_LINES:
        lines.append(f"\n…y {len(evs) - MAX_LINES} más")
    lines.append(f"\n<a href=\"{e(agenda_link(f))}\">Ver tu búsqueda en la agenda</a> · /baja para dejar de recibirlos")
    return "\n".join(lines)


def _req(url: str, data: dict | None = None, key: str | None = None, timeout: int = 30):
    req = urllib.request.Request(url, data=json.dumps(data).encode() if data is not None else None,
                                 headers={"Content-Type": "application/json", "User-Agent": "AgendaUnderground/1.0",
                                          **({"Authorization": f"Bearer {key}"} if key else {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read() or b"null")


def tg_send(token: str, chat: int, text: str) -> str:
    """'ok', 'gone' (blocked the bot, chat deleted) or 'error'."""
    try:
        _req(f"https://api.telegram.org/bot{token}/sendMessage",
             {"chat_id": chat, "text": text, "parse_mode": "HTML", "disable_web_page_preview": True})
        return "ok"
    except urllib.error.HTTPError as err:
        if err.code == 429:
            time.sleep(min(int(err.headers.get("Retry-After") or 5), 60))
            return tg_send(token, chat, text)
        return "gone" if err.code in (400, 403) else "error"
    except Exception:
        return "error"


def send(con, dry: bool = False, log=print) -> int:
    """Each followed search gets the shows that came in since its last message; nothing when there are none."""
    url, key, token = (os.environ.get(k, "") for k in ("FOLLOW_URL", "FOLLOW_KEY", "FOLLOW_BOT_TOKEN"))
    if not (url and key and token):
        log("seguir: faltan FOLLOW_URL, FOLLOW_KEY o FOLLOW_BOT_TOKEN; no se manda nada")
        return 0
    subs = _req(url.rstrip("/") + "/subs", key=key)
    until = (dt.date.today() - dt.timedelta(days=1)).isoformat()  # whole days only: a show born today goes tomorrow
    # Followers of the same search on the same day get the same message: it is made once per (search, last day sent),
    # not once per follower; the shows since a day are read once per day, whatever the search.
    groups: dict[tuple, list[int]] = {}
    for s in subs:
        if decode(s["code"]) is not None and (s.get("upto") is None or s["upto"] < until):
            groups.setdefault((s["code"], s.get("upto")), []).append(s["chat_id"])
    since_cache: dict = {}
    done, gone, sent = [], set(), 0
    for (code, since), chats in groups.items():
        f = decode(code)
        if since not in since_cache:
            since_cache[since] = shows(con, since, until)
        evs = [x for x in since_cache[since] if matches(x, f)]
        text = message(f, evs, since is None) if evs else None
        if dry and text:
            log(f"{len(chats)} chat(s):\n{text}\n")
        for chat in chats:
            if chat in gone:
                continue
            if text and not dry:
                got = tg_send(token, chat, text)
                if got == "gone":
                    gone.add(chat)
                    continue
                if got != "ok":
                    continue  # tried again tomorrow, with the same shows and the new ones
                sent += 1
                time.sleep(0.05)  # Telegram: 30 messages a second at most
            done.append({"chat_id": chat, "code": code, "upto": until})
    if not dry:
        _req(url.rstrip("/") + "/done", {"done": done, "gone": sorted(gone)}, key=key)
    log(f"seguir: {len(subs)} búsquedas seguidas ({len(groups)} mensajes distintos), {sent} mensajes enviados,"
        f" {len(gone)} chats que ya no están")
    return sent


# data/follow.json: the Worker's address and the bot's name (both public), written by `setup`; read for the metrics
def _conf_path():
    from .config import DATA
    return DATA / "follow.json"


def stats() -> dict | None:
    """{'users': chats following something, 'searches': distinct searches followed}, from the Worker's public count."""
    try:
        url = json.loads(_conf_path().read_text())["url"]
        return _req(url.rstrip("/") + "/stats", timeout=15)
    except Exception:
        return None


def week_file(con) -> list[dict]:
    """site/seguir-7d.json: the next 7 days' shows with what a search looks at, for the Worker's first message."""
    return [{**x, "g": sorted(x["g"])} for x in shows(con, None, "")]


def site_file() -> dict:
    """site/seguir.json: what the Worker needs to name a code in its answer."""
    return {"p": PROV, "s": [[k, STYLES[k]] for k in STY], "a": ALPHA}


def setup() -> None:
    """Run by the owner in a terminal, once the Worker is deployed: the bot's token is typed here and goes straight to
    Cloudflare's and GitHub's secrets; it is never printed nor kept on disk. Two random keys are made the same way."""
    import getpass
    import secrets
    import subprocess
    from .config import ROOT
    token = getpass.getpass("Token del bot público (de @BotFather; no se ve al escribirlo): ").strip()
    me = _req(f"https://api.telegram.org/bot{token}/getMe")["result"]
    url = input("Dirección del Worker (https://agenda-seguir.….workers.dev): ").strip().rstrip("/")
    key, tg = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    for name, value in (("BOT_TOKEN", token), ("TG_SECRET", tg), ("FOLLOW_KEY", key)):
        subprocess.run(["npx", "wrangler", "secret", "put", name], input=value.encode(), cwd=ROOT / "bot", check=True,
                       stdout=subprocess.DEVNULL)
    for name, value in (("FOLLOW_BOT_TOKEN", token), ("FOLLOW_KEY", key)):
        subprocess.run(["gh", "secret", "set", name], input=value.encode(), cwd=ROOT, check=True)
    subprocess.run(["gh", "variable", "set", "FOLLOW_URL", "--body", url], cwd=ROOT, check=True)
    _req(f"https://api.telegram.org/bot{token}/setWebhook",
         {"url": url + "/tg", "secret_token": tg, "allowed_updates": ["message", "my_chat_member"], "drop_pending_updates": True})
    _req(f"https://api.telegram.org/bot{token}/setMyCommands", {"commands": [
        {"command": "lista", "description": "Lo que sigues"},
        {"command": "dejar", "description": "Dejar de seguir una búsqueda (/dejar 1)"},
        {"command": "baja", "description": "Borrarlo todo"}]})
    _req(f"https://api.telegram.org/bot{token}/setMyDescription", {"description":
        "Los conciertos nuevos de agendaunderground.es que te interesan, una vez al día. Filtra la agenda y pulsa "
        "«Seguir en Telegram». Solo se guarda el número de tu chat y lo que sigues; /baja lo borra todo."})
    _conf_path().write_text(json.dumps({"url": url, "bot": me["username"]}))
    print(f"Listo: @{me['username']} responde en {url}/tg. Dile a Claude ese nombre para poner el botón en la web.")
