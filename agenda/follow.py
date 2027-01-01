"""Follow a search on Telegram (owner, 2026-12-18: "que la gente se suscriba al bot… «todos los de granada», «todos los
q incluyan la palabra X», «punk en almería»"; "no me gusta q dependan de mi mac").

The agenda's "Seguir esta búsqueda en Telegram" opens the public bot with the search in its start code (t.me/<bot>?start=<code>).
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
from zoneinfo import ZoneInfo

from .config import FOLLOW_BOT, PROVINCES, STYLES

ALPHA = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"  # the order is part of every code given out
PROV = list(PROVINCES)  # new provinces or styles go at the end of their lists, or old codes change meaning
STY = list(STYLES)
SITE = "https://agendaunderground.es/"
REF = "ref=telegram-avisos"  # on the messages' links: GoatCounter's referrer (owner, 2026-12-30); the same for everybody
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


def haystack(r, sg) -> str:
    """What a followed search's words are looked for in: a show (db.shown_row) and its subgenres."""
    from . import subgenres
    return " " + norm(" ".join([r["title"] or "", " ".join(json.loads(r["artists"] or "[]")), r["venue"] or "", r["city"] or "",
                                r["province"] or "", r["description"] or "",
                                " ".join(s.get("account") or "" for s in json.loads(r["sources"] or "[]")),
                                " ".join(subgenres.label(s) for s in sg)])) + " "


def button(what: str, where: str, provinces=(), styles=(), q: str = "") -> str:
    """The link of a generated page that follows what the page is about (owner, 2026-12-29: people from search engines and
    assistants land there, and only the agenda had it). Apart from the text a reader came for: data-nosnippet, and
    changes.py leaves it out. GoatCounter counts the presses by kind of page (`where`)."""
    code = encode(provinces, styles, q)
    if not FOLLOW_BOT or len(code) > 64 or code == "t":
        return ""
    return (f'<p class="follow" data-nosnippet><a href="https://t.me/{FOLLOW_BOT}?start={code}" target="_blank" rel="noopener nofollow"'
            f' data-goatcounter-click="telegram-{where}">{html.escape(what)} ↗</a></p>')


class Words:
    """The words that find a page's shows in the bot, or None when they would miss some or bring others' ("Ruido" is in
    many descriptions): then the page has no button rather than one that lies."""

    def __init__(self, H):
        self.H, self.hay = H, {}
        self.all = "\n".join(self._of(r) for r in H.upcoming)

    def _of(self, r) -> str:
        if r["key"] not in self.hay:
            self.hay[r["key"]] = haystack(r, self.H.sub[r["key"]])
        return self.hay[r["key"]]

    def find(self, names, shows: list, province: str | None = None) -> str | None:
        own = [self._of(r) for r in shows]
        coming = [self._of(r) for r in shows if r["date"] >= self.H.today]
        for name in dict.fromkeys(n for n in names if n):
            q = f" {norm(name)}"
            if len(q) < 4 or not own or sum(q in h for h in own) < 0.9 * len(own):
                continue
            if self.all.count(q) - sum(h.count(q) for h in coming) > len(coming):
                other = {r["key"] for r in self.H.upcoming if q in self._of(r) and province in (None, r["province"])}
                if len(other - {r["key"] for r in shows}) > len(coming):
                    continue
            return name
        return None


def shows(con, since: str | None, until: str) -> list[dict]:
    """Upcoming shown shows that came in after `since` and by `until` (days; `since` None = all upcoming in 7 days),
    with what the agenda's search looks at."""
    from . import subgenres
    from .db import next_day, shown_row
    today = dt.date.today().isoformat()
    if since is None:
        sql, args = "date>=? AND date<=? AND COALESCE(fit,1)>0", (today, (dt.date.today() + dt.timedelta(days=WEEK - 1)).isoformat())
    else:
        # moments since 2026-12-21 (born_at); a date alone, older rows' and older sends', is that whole day
        whole = lambda d: d if "T" in d else d + "T23:59:59"
        sql, args = ("date>=? AND COALESCE(fit,1)>0 AND COALESCE(born_at, born || 'T23:59:59')>? "
                     "AND COALESCE(born_at, born || 'T23:59:59')<=?", (today, whole(since), whole(until)))
    out = []
    for r in con.execute(f"SELECT * FROM events WHERE {sql} ORDER BY date, time", args):
        r = shown_row(r)
        arts = json.loads(r["artists"] or "[]")
        sg = subgenres.of_event(r)
        out.append({"k": r["key"].replace("|", "_"), "d": r["date"], "t": r["time"] and r["time"] + (" (madrugada)" if next_day(r) else ""), "ti": r["title"] or ", ".join(arts),
                    "v": r["venue"], "c": r["city"], "p": r["province"], "g": set(json.loads(r["genres"] or "[]") or ["otros"]),
                    "h": haystack(r, sg), "w": 1 if r["fit"] is None else r["fit"]})
    return out


def matches(e: dict, f: dict) -> bool:
    return ((not f["p"] or e["p"] in f["p"]) and (not f["s"] or bool(e["g"] & f["s"]))
            and (not f["q"] or f" {f['q']}" in e["h"]))


DAYS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MONTHS = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre",
          "diciembre"]
LIMIT = 3800  # Telegram takes 4096 characters a message, counted without the HTML tags (a link's address is free)


def _visible(s: str) -> int:
    return len(re.sub(r"<[^>]+>", "", s))


def _e(s) -> str:  # as `esc` in bot/worker.js, so both write the same message
    return str(s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def _section(prov: str, items: list[dict], k: int) -> str:
    """A province's shows, day by day, each with its style in bold (owner, 2026-12-18: "vaya chapa infernal! separa
    visual provincias y días, y resalta en negrita el género"). When they don't all fit, the scene's go in first, then the
    soonest (owner, 2027-01-01: Acid Mothers Temple and Guadalupe Plata, in April, were among the "…y 10 más" behind
    DJ sessions and tablaos); still shown by day."""
    lines, last = [f"<b>{_e(prov.upper())}</b>"], None
    chosen = sorted(sorted(range(len(items)), key=lambda i: -items[i].get("w", 0))[:k])
    for x in (items[i] for i in chosen):
        if x["d"] != last:
            d = dt.date.fromisoformat(x["d"])
            lines.append(f"\n<u>{DAYS[d.weekday()].capitalize()} {d.day} de {MONTHS[d.month - 1]}</u>")  # a line starts
            last = x["d"]
        place = x["v"] or ""
        if x["c"] and norm(x["c"]) != norm(prov) and norm(x["c"]) not in norm(place):
            place = f"{place}, {x['c']}" if place else x["c"]
        styles = ", ".join(STYLES[g] for g in sorted((g for g in x["g"] if g in STYLES and g != "otros"), key=STY.index))
        lines.append((f"{x['t']} · " if x["t"] else "") + f"<a href=\"{SITE}e/{_e(x['k'])}?{REF}\">{_e(x['ti'])}</a>"
                     + (f" · {_e(place)}" if place else "") + (f" · <b>{_e(styles)}</b>" if styles else ""))
    if len(items) > k:
        lines.append(f"…y {len(items) - k} más en {_e(prov)}")
    return "\n".join(lines)


def marked(url: str) -> str:
    return url + ("&" if "?" in url else "?") + REF


def message(fs: list[dict], evs: list[dict], first: bool) -> str:
    """One message for all the searches a chat follows (owner, 2026-12-18: "un solo mensaje"): each search linked to the
    agenda at the top, then the shows of any of them, each once, by province and then by day. Up to 12 shows a
    province, fewer when the message would be too long, and provinces that still don't fit are counted at the end."""
    head = [f"<b>{'Para empezar: los próximos 7 días' if first else 'Conciertos nuevos en la agenda'}</b>"]
    head += [f"<a href=\"{_e(marked(agenda_link(f)))}\">{_e(label(f))}</a>" for f in fs]
    foot = ["/lista para ver o quitar tus búsquedas · /baja para borrarlo todo"]
    if first:  # owner, 2026-12-18: say what comes next, at the very end
        foot += ["", "A partir de ahora, te mandaré las novedades una vez al día."]
    by: dict[str, list] = {}
    for x in evs:
        by.setdefault(x["p"] or "Sin provincia", []).append(x)
    order = sorted(by, key=lambda p: PROV.index(p) if p in PROV else len(PROV))
    if not evs:
        return "\n".join(head + ["", "Ninguno por ahora; te aviso en cuanto aparezca.", ""] + foot)
    for k in (12, 8, 5, 3):
        parts, rest, size = [], 0, sum(_visible(x) + 1 for x in head + foot) + 60
        for p in order:
            sec = _section(p, by[p], k)
            if rest or size + _visible(sec) + 2 > LIMIT:
                rest += len(by[p])
                continue
            parts.append(sec)
            size += _visible(sec) + 2
        if not rest or k == 3:
            break
    body = "\n\n".join(parts) + (f"\n\n…y {rest} más en otras provincias" if rest else "")
    return "\n".join(head + ["", body, ""] + foot)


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


def awake(now: dt.datetime | None = None) -> bool:
    """Nobody is written to at night (owner, 2026-12-29: "no molestes a la gente de madrugada hombre"), whatever started
    the send. Nothing is lost: each search keeps its last moment sent and the next send takes it all."""
    now = now or dt.datetime.now(ZoneInfo("Europe/Madrid"))
    return 9 <= now.hour < 22


def send(con, dry: bool = False, log=print) -> int:
    """Each followed search gets the shows that came in since its last message; nothing when there are none."""
    url, key, token = (os.environ.get(k, "") for k in ("FOLLOW_URL", "FOLLOW_KEY", "FOLLOW_BOT_TOKEN"))
    if not (url and key and token):
        log("seguir: faltan FOLLOW_URL, FOLLOW_KEY o FOLLOW_BOT_TOKEN; no se manda nada")
        return 0
    if not dry and not awake():
        log("seguir: es de noche; los avisos esperan al próximo envío")
        return 0
    hook = _req(url.rstrip("/") + "/hook", {}, key=key)  # the Worker keeps Telegram's webhook as it needs it (buttons too)
    log(f"seguir: webhook {'al día' if (hook or {}).get('ok') else 'sin confirmar'}")
    subs = _req(url.rstrip("/") + "/subs", key=key)
    # Right after the daily run (owner, 2026-12-21: "¿no deberían llegar después de la actualización?"): everything that
    # came in until now; the next send takes what came in after this moment, so nothing goes twice and nothing is missed.
    from .db import stamp
    until = stamp()
    # One message a chat, with the shows of all its searches, each once (owner, 2026-12-18). Still nothing is worked
    # out per follower: the shows since a day are read once, each (search, last day sent) is matched once, and chats
    # following the very same searches share one message (owner: "si hay 1000 suscritos… no lo calculemos 1000 veces").
    chats: dict[int, list[tuple]] = {}
    for s in subs:
        if decode(s["code"]) is not None and (s.get("upto") is None or s["upto"] < until):
            chats.setdefault(s["chat_id"], []).append((s["code"], s.get("upto")))
    since_cache: dict = {}
    match_cache: dict = {}
    text_cache: dict = {}
    done, gone, sent = [], set(), 0
    for chat, mine in chats.items():
        mine = sorted(mine, key=lambda m: (m[0], m[1] or ""))
        mkey = tuple(mine)
        if mkey not in text_cache:
            evs: dict[str, dict] = {}
            for code, since in mine:
                if (code, since) not in match_cache:
                    if since not in since_cache:
                        since_cache[since] = shows(con, since, until)
                    f = decode(code)
                    match_cache[(code, since)] = [x for x in since_cache[since] if matches(x, f)]
                for x in match_cache[(code, since)]:
                    evs.setdefault(x["k"], x)
            ordered = sorted(evs.values(), key=lambda x: (x["d"], x["t"] or ""))
            fs = [decode(c) for c in dict.fromkeys(c for c, _ in mine)]
            text_cache[mkey] = message(fs, ordered, all(since is None for _, since in mine)) if ordered else None
        text = text_cache[mkey]
        if dry and text:
            log(f"chat {chat}:\n{text}\n")
        if text and not dry:
            got = tg_send(token, chat, text)
            if got == "gone":
                gone.add(chat)
                continue
            if got != "ok":
                continue  # tried again tomorrow, with the same shows and the new ones
            sent += 1
            time.sleep(0.05)  # Telegram: 30 messages a second at most
        done += [{"chat_id": chat, "code": code, "upto": until} for code, _ in mine]
    if not dry:
        _req(url.rstrip("/") + "/done", {"done": done, "gone": sorted(gone), "sent": sent}, key=key)
    log(f"seguir: {len(subs)} búsquedas seguidas, {len(chats)} chats, {len(text_cache)} mensajes distintos, {sent} enviados,"
        f" {len(gone)} chats que ya no están")
    return sent


# data/follow.json: the Worker's address and the bot's name (both public), written by `setup`; read for the metrics
def _conf_path():
    from .config import DATA
    return DATA / "follow.json"


def stats() -> dict | None:
    """{'users': chats following something, 'searches': distinct searches followed, 'sent': [{day, kind, n}] messages
    sent in the last 30 days ('daily', 'welcome')}, from the Worker's public count."""
    try:
        url = os.environ.get("FOLLOW_URL") or json.loads(_conf_path().read_text())["url"]  # GitHub: its variable
        return _req(url.rstrip("/") + "/stats", timeout=15)
    except Exception:
        return None


def week_file(con) -> list[dict]:
    """site/seguir-7d.json: the next 7 days' shows with what a search looks at, for the Worker's first message."""
    return [{**{k: v for k, v in x.items() if k != "w"}, "g": sorted(x["g"])} for x in shows(con, None, "")]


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
         {"url": url + "/tg", "secret_token": tg, "allowed_updates": ["message", "my_chat_member", "callback_query"], "drop_pending_updates": True})
    _req(f"https://api.telegram.org/bot{token}/setMyCommands", {"commands": [
        {"command": "lista", "description": "Lo que sigues"},
        {"command": "dejar", "description": "Dejar de seguir una búsqueda (/dejar 1)"},
        {"command": "baja", "description": "Borrarlo todo"}]})
    # the description (and the about text) are the owner's, set in @BotFather (owner, 2026-12-18): not touched here
    _conf_path().write_text(json.dumps({"url": url, "bot": me["username"]}))
    print(f"Listo: @{me['username']} responde en {url}/tg. Dile a Claude ese nombre para poner el botón en la web.")


def photo_jpg() -> bytes:
    """The bot's picture is the site's favicon (owner, 2026-12-18: "mantén en sync la foto del bot y la A del favicon"):
    site/favicon.svg drawn at 640 px with its background to the edges, since Telegram cuts the picture to a circle."""
    import io
    from PIL import Image
    from playwright.sync_api import sync_playwright
    from .config import ROOT
    svg = (ROOT / "site" / "favicon.svg").read_text()
    svg = re.sub(r'(<rect width="64" height="64") rx="\d+"', r"\1", svg, count=1)
    with sync_playwright() as p:
        b = p.chromium.launch()
        page = b.new_page(viewport={"width": 640, "height": 640})
        page.set_content(f'<body style="margin:0">{svg.replace("<svg ", "<svg width=\"640\" height=\"640\" ", 1)}</body>')
        png = page.screenshot()
        b.close()
    out = io.BytesIO()
    Image.open(io.BytesIO(png)).convert("RGB").save(out, "JPEG", quality=92)
    return out.getvalue()


def set_photo(log=print) -> None:
    """Puts photo_jpg() as the bot's profile picture (Bot API setMyProfilePhoto), with FOLLOW_BOT_TOKEN.
    Run by .github/workflows/bot-photo.yml whenever site/favicon.svg changes."""
    import uuid
    token = os.environ["FOLLOW_BOT_TOKEN"]
    jpg, b = photo_jpg(), uuid.uuid4().hex
    body = (f'--{b}\r\nContent-Disposition: form-data; name="photo"\r\n\r\n'
            '{"type":"static","photo":"attach://pic"}\r\n'
            f'--{b}\r\nContent-Disposition: form-data; name="pic"; filename="bot.jpg"\r\nContent-Type: image/jpeg\r\n\r\n'
            ).encode() + jpg + f"\r\n--{b}--\r\n".encode()
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/setMyProfilePhoto", data=body,
                                 headers={"Content-Type": f"multipart/form-data; boundary={b}"})
    with urllib.request.urlopen(req, timeout=60) as r:
        ok = json.loads(r.read()).get("ok")
    log(f"foto del bot: {'puesta' if ok else 'Telegram no la aceptó'} ({len(jpg) // 1024} KB)")
