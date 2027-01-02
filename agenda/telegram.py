"""The owner's inbox: a private Telegram bot (owner, 2026-12-11: "un sistema para poder subirte adiciones
cuando no estoy delante del PC", free, cheap in Claude, simple). From the phone the owner shares or writes a
show, a poster, a link, an Instagram handle or a website; the Mac reads them and adds what it can.

- No server: the Mac asks Telegram for new messages (`getUpdates`). Telegram keeps them only 24 h, so
  `telegram poll` runs every hour and only stores them (no Claude), answering "recibido" so the owner knows it
  arrived. Right after, when some can be read (`ready`), `process` reads them with one Claude call and the site is
  published (telegram.yml; until 2026-12-31 only the daily run read them).
- Only the owner: the bot answers one Telegram user id, saved when the owner pairs with a one-time code
  (`telegram setup`, run by the owner in a terminal: the token is typed there, never shown to Claude or in git).
  Messages from anyone else, or from a group, are dropped unread and unanswered.
- What the owner writes is still data for Claude (forwarded texts are other people's), which has no tools but
  Read of data/img. Code checks each action: handles by pattern, websites must allow us in robots.txt.
- What isn't an addition ("esto es un tributo", "cambia el botón") goes to data/telegram/notas.md for the next
  session with Claude Code.
"""
from __future__ import annotations

import datetime as dt
import getpass
import json
import os
import re
import secrets
import time
import urllib.parse
import urllib.error
import urllib.request
from pathlib import Path

from .config import DATA, IMG, PROVINCES

DIR = DATA / "telegram"
CONF = DIR / "config.json"     # {"token", "owner", "chat", "offset"}: 0600, outside git (data/ is ignored)
INBOX = DIR / "inbox.jsonl"    # messages waiting for the daily run
DONE = DIR / "done.jsonl"      # processed ones, with what was done
NOTES = DIR / "notas.md"       # log of what was passed on to Claude (human-readable)
QUEUE = DIR / "para-claude.jsonl"  # the same, waiting for the daily Claude Code session (`telegram pending`)
SITE = "https://agendaunderground.es"
# Since 2026-12-18 GitHub polls (.github/workflows/telegram.yml, hourly) and processes (the daily run); the messages,
# and the notes for the Claude Code session on the Mac, travel as small files in the `telegram` release (gh.py):
# inbox-*.jsonl (waiting for the daily run), queue-*.jsonl (waiting for Claude) and answered-*.json (Claude's answers).
CLOUD = os.environ.get("GITHUB_ACTIONS") == "true"
RELEASE = "telegram"
NOTES_REL = "The owner's Telegram inbox between GitHub's hourly poll, the daily run and the Mac (agenda/telegram.py)."
ABOUT = SITE + "/acerca/"
IG_POST = re.compile(r"https?://(?:www\.)?instagram\.com/(?:[A-Za-z0-9_.]+/)?(?:p|reels?|tv)/([\w-]{5,20})")
READ = "posts-read.json"  # in DIR, on the Mac: the shared posts it already read
IG_WAIT = 7  # days a shared post waits for the Mac before it goes to Claude
HANDLE = re.compile(r"^[a-z0-9_.]{2,30}$")


# --- Private while they wait ------------------------------------------------------------------
# The repository is public, and so are its releases (owner, 2026-12-23: "los mensajes que yo le mando a telegram los puede
# ver alguien en el repo no?"): the messages go up encrypted. The key comes from the bot's token, which only this Mac and
# GitHub's secrets have; `telegram setup` with a new token makes the files still waiting unreadable (they are kept).

def _box():
    import base64
    import hashlib
    from cryptography.fernet import Fernet
    key = hashlib.scrypt(_conf()["token"].encode(), salt=b"agenda-telegram-release", n=2**14, r=8, p=1, dklen=32)
    return Fernet(base64.urlsafe_b64encode(key))


def _upload_private(f: Path) -> None:
    """A file of messages to the release, encrypted; the plain one goes from this disk."""
    from . import gh
    f.write_bytes(_box().encrypt(f.read_bytes()))
    gh.upload(RELEASE, f, NOTES_REL)
    f.unlink()


def _download_private(name: str, tmp: Path) -> str | None:
    """Its text; None if this token can't open it."""
    from cryptography.fernet import InvalidToken
    from . import gh
    raw = gh.download(RELEASE, name, tmp).read_bytes()
    if raw.lstrip()[:1] == b"{":  # from before 2026-12-23
        return raw.decode()
    try:
        return _box().decrypt(raw).decode()
    except InvalidToken:
        print(f"  ✗ Telegram: {name} no se puede abrir con el token de ahora")
        return None


# --- Telegram API ------------------------------------------------------------------------------

def _conf() -> dict | None:
    try:
        return json.loads(CONF.read_text())
    except (OSError, ValueError):
        return None


def _save_conf(c: dict) -> None:
    DIR.mkdir(parents=True, exist_ok=True)
    tmp = CONF.with_suffix(".tmp")
    tmp.write_text(json.dumps(c))
    os.chmod(tmp, 0o600)
    tmp.replace(CONF)


def _api(token: str, method: str, **params):
    """A Bot API call; `timeout` in params is Telegram's long-poll wait, the socket waits 20 s more."""
    data = json.dumps(params).encode()
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/{method}", data=data,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=params.get("timeout", 0) + 20) as r:
        out = json.loads(r.read())
    if not out.get("ok"):
        raise RuntimeError(f"Telegram {method}: {out.get('description')}")
    return out["result"]


def _asleep(now: dt.datetime | None = None) -> bool:
    """The owner sleeps until 10:00 (2026-12-31): what the bot says before arrives without a sound."""
    from zoneinfo import ZoneInfo
    return (now or dt.datetime.now(ZoneInfo("Europe/Madrid"))).hour < 10


def send(c: dict, text: str, reply_to: int | None = None) -> None:
    quiet = {"disable_notification": True} if _asleep() else {}
    for i in range(0, len(text), 3500):  # Telegram's limit is 4096 characters
        extra = {"reply_parameters": {"message_id": reply_to, "allow_sending_without_reply": True}} \
            if reply_to and i == 0 else {}
        _api(c["token"], "sendMessage", chat_id=c["chat"], text=text[i:i + 3500], disable_web_page_preview=True,
             **quiet, **extra)


def notify(text: str) -> bool:
    """A message to the owner (publish.sh: the day's update is live). Never fails the caller."""
    c = _conf()
    if not c or not c.get("chat"):
        return False
    try:
        send(c, text)
        return True
    except Exception as e:  # noqa: BLE001 - a notice must not break publishing
        print(f"telegram: aviso no enviado ({type(e).__name__})")
        return False


def deployed(ok: bool, url: str) -> str:
    """The notice publish.sh sends when GitHub's deploy ends: upcoming shows on the site, link to the run."""
    import datetime as dt
    from . import db
    con = db.connect()
    today = dt.date.today().isoformat()
    up = con.execute("SELECT COUNT(*) FROM events WHERE date>=? AND fit>=1", (today,)).fetchone()[0]
    when = dt.datetime.now().strftime("%H:%M")
    from . import igapi
    left = igapi.expires_in_days()
    warn = (f"\n⏳ El token de la API de Instagram caduca en {max(0, int(left))} días: genera otro en el Explorador y"
            " ejecuta `python -m agenda igapi setup`.") if left is not None and left < 7 else ""
    if ok:
        return f"✅ Web actualizada ({when}): {up} conciertos próximos.\nhttps://agendaunderground.es/{warn}"
    return f"⚠️ La publicación de hoy falló en GitHub ({when}); la web sigue con los datos anteriores.\n{url}"


def from_owner(c: dict, msg: dict) -> bool:
    """The owner's own private chat with the bot, nothing else (groups, channels, other people)."""
    return (msg.get("chat", {}).get("type") == "private" and msg.get("from", {}).get("id") == c.get("owner")
            and msg.get("chat", {}).get("id") == c.get("chat") and not msg.get("from", {}).get("is_bot"))


def setup() -> None:
    """Run by the owner in a terminal: the bot's token (typed, not shown) and pairing with a one-time code."""
    token = getpass.getpass("Token del bot (de @BotFather; no se muestra al escribir): ").strip()
    me = _api(token, "getMe")
    _api(token, "deleteWebhook")
    code = secrets.token_hex(4)
    print(f"Bot @{me['username']}. Desde tu Telegram, envíale este mensaje en los próximos 10 minutos:\n\n"
          f"    /start {code}\n")
    offset, end = 0, time.time() + 600
    while time.time() < end:
        for u in _api(token, "getUpdates", offset=offset, timeout=30):
            offset = u["update_id"] + 1
            m = u.get("message") or {}
            if m.get("chat", {}).get("type") == "private" and (m.get("text") or "").strip() == f"/start {code}":
                c = {"token": token, "owner": m["from"]["id"], "chat": m["chat"]["id"], "offset": offset}
                _save_conf(c)
                send(c, "Emparejado. Solo te haré caso a ti. Mándame conciertos, carteles, enlaces, salas o "
                        "@ de Instagram, en texto normal; los leo cada día.")
                print(f"Emparejado con {m['from'].get('first_name', '')} (id {m['from']['id']}).")
                from . import gh  # the daily run is on GitHub (owner, 2026-12-18)
                try:
                    gh.secret_from_file("TELEGRAM_CONFIG", CONF)
                    print("Subido también a GitHub (secreto TELEGRAM_CONFIG).")
                except (RuntimeError, OSError) as e:
                    print(f"No se pudo subir a GitHub ({e}): ejecuta python -m agenda nube")
                return
    print("No llegó el código en 10 minutos: vuelve a ejecutar `python -m agenda telegram setup`.")


class _Lock:
    """The hourly poll and the daily run may meet: one at a time reads Telegram and touches the inbox."""

    def __enter__(self):
        import fcntl
        DIR.mkdir(parents=True, exist_ok=True)
        self.f = open(DIR / ".lock", "w")
        fcntl.flock(self.f, fcntl.LOCK_EX)

    def __exit__(self, *exc):
        self.f.close()


# --- hourly: store the owner's messages --------------------------------------------------------

def _download_photo(c: dict, file_id: str, name: str) -> str | None:
    """The largest photo, into data/img (the only folder Claude may read). The file URL carries the token:
    never stored, never logged."""
    try:
        f = _api(c["token"], "getFile", file_id=file_id)
        IMG.mkdir(parents=True, exist_ok=True)
        dest = IMG / f"tg_{name}.jpg"
        with urllib.request.urlopen(f"https://api.telegram.org/file/bot{c['token']}/{f['file_path']}", timeout=60) as r:
            dest.write_bytes(r.read())
        return str(dest)
    except Exception:
        return None


def _on_github() -> bool:
    """Whether the daily run is on GitHub yet (the repository variable `python -m agenda nube` sets)."""
    from . import gh
    try:
        return gh.run("variable", "get", "DAILY_RUN_ON_GITHUB", "-R", gh.REPO, check=False).strip() == "1"
    except Exception:  # noqa: BLE001 - no gh, no network: keep polling here
        return False


def poll(log=print) -> int:
    """New messages → inbox.jsonl. Only the owner's; the rest are dropped. Answers 'recibido'.
    On GitHub the inbox then goes to the `telegram` release; on the Mac (launchd's hourly job) nothing is done any
    more, so that one poller takes every message (AGENDA_TELEGRAM_HERE=1 to poll here anyway)."""
    # whatever gh says: on 2026-12-21 the Mac, waking up, couldn't ask GitHub, polled at :07 like telegram.yml, and
    # Telegram refused one of the two (409 Conflict: two getUpdates at once) — the failed "poll" runs the owner got
    if not CLOUD and os.environ.get("AGENDA_TELEGRAM_HERE") != "1":
        log("  Telegram: lo lee GitHub cada hora (telegram.yml)")
        read_shared(log)
        return 0
    with _Lock():
        n = _poll(log)
        if CLOUD and INBOX.exists() and INBOX.read_text().strip():
            f = DIR / f"inbox-{time.strftime('%Y%m%d-%H%M%S')}.jsonl"
            INBOX.rename(f)
            _upload_private(f)
        return n


def _own(text: str) -> str:
    """The owner's words without the message of ours they answer: a link in our question isn't one they share (2026-12-31:
    'es el domingo 17', answering about a post, had it read again and its show added a second time, on the 16th)."""
    return re.sub(r"^\[Responde a este mensaje del bot: «.*?»\] ", "", text or "", flags=re.S)


def _codes(text: str) -> list[str]:
    return list(dict.fromkeys(IG_POST.findall(_own(text))))


def read_shared(log=print) -> int:
    """The Instagram posts the owner shared with the bot (owner, 2026-12-24), read by the Mac in its hourly job: Instagram sends
    GitHub to its login page. One public page each, without an account, at the usual pace (ig.fetch_post); the answers go
    to the release, encrypted, for the daily run."""
    import tempfile
    from . import gh, ig
    if not _conf():
        return 0
    seen = json.loads((DIR / READ).read_text()) if (DIR / READ).exists() else {}
    tmp, todo = Path(tempfile.mkdtemp()), []
    for a in gh.assets(RELEASE, "post-"):  # GitHub had them already (_read_without_mac)
        seen |= {json.loads(l)["shortcode"]: time.time() for l in (_download_private(a, tmp) or "").split("\n") if l.strip()}
    for a in gh.assets(RELEASE, "inbox-"):
        for line in (_download_private(a, tmp) or "").split("\n"):
            if line.strip():
                todo += [c for c in _codes(json.loads(line)["text"]) if c not in seen and c not in todo]
    out = []
    for code in todo:
        try:
            out.append(ig.fetch_post(code))
        except ig.NotFound:  # deleted, or only for followers
            out.append({"shortcode": code, "gone": True})
        except Exception as e:  # noqa: BLE001 - a login wall, a pause, no network: the next hour
            log(f"  posts compartidos: {type(e).__name__}, se reintenta en una hora")
            break
    if out:
        f = DIR / f"post-{time.strftime('%Y%m%d-%H%M%S')}.jsonl"
        f.write_text("".join(json.dumps(p) + "\n" for p in out))
        _upload_private(f)
        now = time.time()
        seen = {c: t for c, t in seen.items() if now - t < 60 * 86400} | {p["shortcode"]: now for p in out}
        (DIR / READ).write_text(json.dumps(seen))
        log(f"  posts compartidos leídos: {len(out)} de {len(todo)}")
        gh.run("workflow", "run", "telegram.yml", "-R", gh.REPO, check=False)  # read now, not at the next :07
    return len(out)


# --- hourly on GitHub: is there something to read now? -----------------------------------------

EDITING = "editing.txt"  # in the `data` release: pull.sh leaves it, publish.sh takes it away
EDITING_MIN = 60         # a database pulled only to look at it doesn't hold the messages for longer


def busy() -> bool:
    """The daily run is on (or waiting its turn): it is the one writer of the database until it publishes."""
    from . import gh
    try:
        out = gh.run("run", "list", "-R", gh.REPO, "-w", "daily-run.yml", "-L", "5", "--json", "status", "-q", ".[].status")
    except Exception:  # noqa: BLE001 - can't tell: the messages wait an hour more
        return True
    return any(s != "completed" for s in out.split())


def _edited_by_hand() -> bool:
    """Somebody pulled the database on the Mac within the hour and hasn't published it: a publish now would make them redo it."""
    from . import gh
    at = gh.run("release", "view", "data", "-R", gh.REPO, "--json", "assets",
                "-q", f'.assets[] | select(.name=="{EDITING}") | .updatedAt').strip()
    return bool(at) and time.time() - dt.datetime.fromisoformat(at.replace("Z", "+00:00")).timestamp() < EDITING_MIN * 60


def _named(text: str) -> list[str]:
    """The accounts a message names beside a post's link: '@salatren', or instagram.com/salatren/p/…"""
    text = _own(text)
    found = re.findall(r"instagram\.com/([\w.]+)/(?:p|reels?|tv)/", text) + \
        re.findall(r"(?<![\w.])@([\w.]+)", re.sub(r"https?://\S+", " ", text))
    return list(dict.fromkeys(h.lower().strip(".") for h in found))[:3]


def _read_without_mac(items: list[dict], log) -> set[str]:
    """Shared posts GitHub can have without opening their page (owner, 2026-12-31): one we already keep, or one of the latest 25
    of a professional account the message names, through Meta's API. A link alone doesn't say whose it is, and the API
    leaves out personal accounts and posts signed with others: those wait for the Mac. They go up like the Mac's."""
    from . import home, igapi
    codes = {c for it in items for c in _codes(it["text"])}
    if not codes:
        return set()
    got = {}
    try:
        con = home._published()
        for c in codes:
            if r := con.execute("SELECT * FROM posts WHERE shortcode=?", (c,)).fetchone():
                got[c] = _kept(r)
        con.close()
    except Exception as e:  # noqa: BLE001 - no copy to look at: the Mac will read them
        log(f"  posts guardados: {type(e).__name__}")
    for it in items:
        for h in _named(it["text"]):
            left = [c for c in _codes(it["text"]) if c not in got]
            if not left:
                break
            try:
                got |= {p["shortcode"]: {**p, "username": h} for p in igapi.fetch(h).posts if p["shortcode"] in left}
            except (igapi.NotPro, igapi.Unavailable) as e:
                log(f"  @{h}: {type(e).__name__}, el post espera al Mac")
    if got:
        f = DIR / f"post-{time.strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(3)}.jsonl"
        f.write_text("".join(json.dumps(p) + "\n" for p in got.values()))
        _upload_private(f)
        log(f"  posts leídos sin el Mac: {len(got)} de {len(codes)}")
    return set(got)


def ready(log=print) -> bool:
    """Whether telegram.yml should read the waiting messages now (owner, 2026-12-31: up to 24 h went by between a message and
    its answer). Not during the daily run, nor over a change being made on the Mac; an Instagram post the Mac hasn't read
    yet starts nothing by itself. The answer goes to the workflow as `go`."""
    import tempfile
    from . import gh
    tmp, items, read = Path(tempfile.mkdtemp()), [], set()
    for a in gh.assets(RELEASE):
        if a.startswith(("inbox-", "post-")):
            got = [json.loads(l) for l in (_download_private(a, tmp) or "").split("\n") if l.strip()]
            if a.startswith("inbox-"):
                items += got
            else:
                read |= {p["shortcode"] for p in got}
    why = ("nada que leer" if not items else "está en marcha el proceso diario" if busy()
           else "hay un cambio a mano sin publicar" if _edited_by_hand() else "")
    if not why:
        read |= _read_without_mac([it for it in items if not set(_codes(it["text"])) <= read], log)
    go = [it for it in items if set(_codes(it["text"])) <= read or time.time() - (it.get("date") or 0) >= IG_WAIT * 86400]
    why = why or ("" if go else "los posts esperan al Mac")
    log(f"  mensajes: {len(items)} esperando, {len(go)} se pueden leer" + (f"; ahora no: {why}" if why else ""))
    if out := os.environ.get("GITHUB_OUTPUT"):
        with open(out, "a") as f:
            f.write(f"go={int(not why)}\n")
    return not why


def requeue(log=print) -> int:
    """The publish after `process` failed: its messages go back to the release, for the next hour (their additions were only in
    the runner's copy of the database, now lost)."""
    if not CLOUD or not DONE.exists():
        return 0
    items = [json.loads(l) for l in DONE.read_text().split("\n") if l.strip()]
    f = DIR / f"inbox-{time.strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(3)}.jsonl"
    f.write_text("".join(json.dumps({k: v for k, v in it.items() if k not in ("processed", "image")}, ensure_ascii=False) + "\n" for it in items))
    _upload_private(f)
    DONE.unlink()
    log(f"  {len(items)} mensajes vuelven a la cola")
    return len(items)


def _poll(log) -> int:
    c = _conf()
    if not c:
        return 0
    n = 0
    while True:
        try:
            ups = _api(c["token"], "getUpdates", offset=c.get("offset", 0), timeout=30)
        except urllib.error.HTTPError as e:
            if e.code != 409:
                raise
            log("  Telegram: otro lector a la vez (409); los mensajes esperan a la próxima hora")
            break
        if not ups:
            break
        for u in ups:
            c["offset"] = u["update_id"] + 1
            m = u.get("message") or {}
            if not from_owner(c, m):
                continue
            item = {"id": m["message_id"], "date": m.get("date"), "text": m.get("text") or m.get("caption") or ""}
            if said := (m.get("reply_to_message") or {}).get("text"):  # 'la de 20:45', answering one of our questions
                item["text"] = f"[Responde a este mensaje del bot: «{said[:600]}»] {item['text']}"
            origin = m.get("forward_origin") or {}
            who = (origin.get("sender_user") or {}).get("first_name") or origin.get("sender_user_name") or \
                (origin.get("chat") or {}).get("title")
            if origin:
                item["forwarded_from"] = who or "alguien"
            fid = (m["photo"][-1]["file_id"] if m.get("photo") else m["document"]["file_id"]
                   if (m.get("document") or {}).get("mime_type", "").startswith("image/") else None)
            if fid:  # on GitHub the picture is fetched when the daily run reads it (the hourly job keeps no files)
                item["image_id"] = fid
                if not CLOUD:
                    item["image"] = _download_photo(c, fid, str(m["message_id"]))
            if item["text"].strip() == "/start":
                continue
            DIR.mkdir(parents=True, exist_ok=True)
            with INBOX.open("a") as f:
                f.write(json.dumps(item, ensure_ascii=False) + "\n")
            n += 1
        _save_conf(c)  # offset first: a message is never stored twice
    if n:
        send(c, f"✓ Recibido ({n}). " + ("Está en marcha la actualización del día; lo leo cuando acabe y te cuento." if busy()
                                         else "Lo leo ahora y te cuento."))
    log(f"  avisos de Telegram recibidos: {n}")
    return n


# --- daily: read them with Claude --------------------------------------------------------------

ACTIONS = {
    "type": "object",
    "properties": {
        "events": {"type": "array", "items": None},  # set below: events.EVENT
        "accounts": {"type": "array", "items": {"type": "object", "properties": {
            "post": {"type": "string"}, "handle": {"type": "string"},
            "kind": {"type": "string", "enum": ["venue", "promoter", "festival", "collective", "band", "media", "other"]},
            "province": {"type": "string", "enum": [""] + list(PROVINCES)}},
            "required": ["post", "handle", "kind", "province"]}},
        "sites": {"type": "array", "items": {"type": "object", "properties": {
            "post": {"type": "string"}, "url": {"type": "string"}, "name": {"type": "string"},
            "kind": {"type": "string", "enum": ["venue", "promoter", "festival", "collective"]},
            "province": {"type": "string", "enum": list(PROVINCES)}},
            "required": ["post", "url", "name", "kind", "province"]}},
        "places": {"type": "array", "items": {"type": "object", "properties": {
            "post": {"type": "string"}, "name": {"type": "string"},
            "kind": {"type": "string", "enum": ["venue", "promoter", "festival", "collective"]},
            "town": {"type": "string"}, "province": {"type": "string", "enum": list(PROVINCES)}},
            "required": ["post", "name", "kind", "town", "province"]}},
        "notes": {"type": "array", "items": {"type": "object", "properties": {
            "post": {"type": "string"}, "text": {"type": "string"}}, "required": ["post", "text"]}},
        "not_understood": {"type": "array", "items": {"type": "object", "properties": {
            "post": {"type": "string"}, "why": {"type": "string", "description": "Spanish, short"}},
            "required": ["post", "why"]}},
    },
    "required": ["events", "accounts", "sites", "places", "notes", "not_understood"],
}

PROMPT = """The owner of a Spanish agenda of independent and underground concerts sends notes from the phone:
shows someone told them about (often forwarded WhatsApp messages), posters (image_path: read the file with
the Read tool), links (page: the page's text when we could read it), Instagram handles and websites of venues,
promoters or festivals. Consecutive messages may belong together (a poster, then a comment). Today is {today}.

Output, each with "post" = the message id it comes from:
1. events: every show the messages announce, with the rules below, past ones too (we tell the owner it has
   passed).
2. accounts: Instagram handles of venues, promoters, festivals, collectives (or bands) the owner wants
   followed, without @; never invent one.
3. sites: website addresses of venues/promoters/festivals the owner wants read (the address given, not a
   ticket shop or social network).
4. places: venues, promoters, festivals or collectives the owner names without a handle or address ("mete las
   salas de Úbeda: la tetería y el Café 31"): one each, with its town and province. We look them up.
   A message starting "[Responde a este mensaje del bot: …]" answers a question about a listed show: always one
   note with the question's show and the owner's answer, never an event.
5. notes: ONLY what 1-4 can't do, for Claude Code to do later: a correction ("esto es un tributo",
   "está duplicado", "la fecha está mal"), a removal, a change to the website, a question or request to Claude; in Spanish, as the owner said it
   with what it refers to. Never a description of the message or of what 1-4 already do: a message that only
   gives a handle, a website, a place or a show has no note (owner, 2026-12-14: notes like "comparte el
   Instagram de X; no indica qué es" read as if something had failed). Usually notes is empty.
   Nor that a poster doesn't say the town of its venue: leave town and province empty, we know our venues.
6. not_understood: messages you can't turn into any of the above, with a short reason in Spanish (e.g. "no
   dice la fecha").

""" + "{rules}" + """
"instagram_posts_already_added": posts the message links, whose shows and account are already in: don't give them again,
use them only to understand what the owner says beside the link (a correction, another show).

Messages (JSON):
{data}
"""


def _urls(text: str) -> list[str]:
    return re.findall(r"https?://[^\s<>\"']+", _own(text))


def _ig_handle(url: str) -> str | None:
    m = re.match(r"https?://(?:www\.)?instagram\.com/([A-Za-z0-9_.]{2,30})/?(?:\?.*)?$", url)
    return m[1].lower() if m and m[1].lower() not in {"p", "reel", "reels", "stories", "explore"} else None


def _page(url: str) -> str | None:
    """The page's text if robots.txt lets us (and Anthropic) read it; social networks and shops can't be read."""
    from . import venues
    if re.search(r"instagram\.com|facebook\.com|fb\.me|tiktok\.com|x\.com|twitter\.com|wa\.me", url):
        return None
    try:
        got = venues.fetch(url)
        return venues.page_text(got[0], 4000) if got else None
    except Exception:
        return None


def _add_account(con, handle: str, kind: str, province: str) -> bool:
    if not HANDLE.match(handle):
        return False
    new = con.execute("INSERT OR IGNORE INTO accounts(username, source, status) VALUES (?, 'seed', 'pending')",
                      (handle,)).rowcount
    if not new and kind != "band":
        con.execute("UPDATE accounts SET source='seed' WHERE username=? AND source!='seed'", (handle,))
    return True


def _add_site(con, s: dict) -> str:
    from . import venues
    url = s["url"].strip()
    if not re.match(r"https?://", url):
        url = "https://" + url
    if re.search(r"instagram\.com|facebook\.com|linktr\.ee|entradium|woutick|ticketmaster|wegow", url):
        return "no es una web que se pueda leer"
    try:
        if not venues.allowed(url):
            return "su robots.txt no nos deja leerla"
    except Exception:
        return "no carga"
    venues.ensure_schema(con)
    con.execute("INSERT INTO venue_sites(name, province, site, kind, auto) VALUES (?,?,?,?,1) ON CONFLICT(name)"
                " DO UPDATE SET site=excluded.site WHERE venue_sites.auto=1", (s["name"], s["province"], url, s["kind"]))
    return ""


def _poster(con, path: str | None, pid: str) -> str | None:
    """A poster sent as a photo: our own copy (posters.py), under a name of ours; no URL with the token."""
    from . import posters
    if not path or not Path(path).exists():
        return None
    url = f"https://agendaunderground.es/aviso/{pid}"
    posters.ensure_schema(con)
    posters.POSTERS.mkdir(parents=True, exist_ok=True)
    f = posters.file_for(url)
    if not posters._webp(Path(path).read_bytes(), posters.POSTERS / f):
        return None
    con.execute("INSERT OR REPLACE INTO posters(file, src, fetched, uploaded) VALUES (?,?,?,NULL)", (f, url, time.time()))
    return url


LOOKUP = """Find the Instagram account and the own website of this {kind} in Spain: {name} ({town}, {province}).
Search the web. Only give what a result clearly shows belongs to this very place (same name and town): an
Instagram handle without @, a website that is its own (not a directory, ticket shop or social network).
Empty strings when unsure; never guess a handle."""

LOOKUP_SCHEMA = {"type": "object", "properties": {
    "handle": {"type": "string"}, "website": {"type": "string"}, "evidence_url": {"type": "string"}},
    "required": ["handle", "website", "evidence_url"]}


def _add_place(con, p: dict) -> str:
    """A place the owner named: in the directory at once (like an owner's seed), its Instagram and website
    looked up by WebSearch (owner, 2026-12-13: 'la tetería y el Café 31' of Úbeda went to the notes and had to
    be asked again). What isn't found here, `orgs.find_sites` keeps looking for."""
    from . import llm, orgs
    oid = orgs.upsert(con, p["name"], p["province"], p["kind"], [], "aviso")
    con.execute("UPDATE orgs SET city=COALESCE(city, ?), fit=MAX(COALESCE(fit, 0), 2),"
                " class_src=COALESCE(class_src, 'owner'), classified_at=COALESCE(classified_at, ?),"
                " note=COALESCE(note, 'Añadida por el autor') WHERE id=?", (p["town"] or None, time.time(), oid))
    got = []
    try:
        res = llm.ask(LOOKUP.format(kind=KIND_ES.get(p["kind"], p["kind"]), name=p["name"], town=p["town"],
                                    province=p["province"]), LOOKUP_SCHEMA, web_search=True, timeout=300)
    except Exception as e:  # noqa: BLE001 - a spent budget or a failed search: find_sites tries later
        res = {"handle": "", "website": ""}
        got.append(f"búsqueda pendiente ({type(e).__name__})")
    h = res["handle"].strip().lstrip("@").lower().rstrip("/").rsplit("/", 1)[-1]
    if h and _add_account(con, h, p["kind"], p["province"]):
        con.execute("INSERT OR IGNORE INTO channels(type, value, org_id) VALUES ('instagram', ?, ?)", (h, oid))
        got.append(f"@{h}")
    if res["website"]:
        why = _add_site(con, {"url": res["website"], "name": p["name"], "kind": p["kind"], "province": p["province"]})
        got.append(f"web {res['website']}" + (f" ({why})" if why else ""))
    return ", ".join(got) or "sin Instagram ni web encontrados; se seguirá buscando su web"


KIND_ES = {"venue": "concert venue or bar with live music", "promoter": "concert promoter",
           "festival": "music festival", "collective": "cultural collective"}


def _note(text: str, item: dict | None = None) -> None:
    """For the daily Claude Code session (owner, 2026-12-15: "solo quiero tener una interfaz con la que
    comunicarme contigo"): the note, the message it came from and its id, to answer it on Telegram."""
    DIR.mkdir(parents=True, exist_ok=True)
    with NOTES.open("a") as f:
        f.write(f"- {dt.date.today().isoformat()}: {text.strip()}\n")
    with QUEUE.open("a") as f:
        f.write(json.dumps({"id": (item or {}).get("id"), "date": (item or {}).get("date"), "note": text.strip(),
                            "message": (item or {}).get("text", ""), "image": (item or {}).get("image"),
                            "image_id": (item or {}).get("image_id"), "queued": time.time()}, ensure_ascii=False) + "\n")


def _queued() -> tuple[list[dict], dict[str, set], set]:
    """Every queued note (this Mac's file and the release's), which asset each came from, and the ids answered."""
    import tempfile
    from . import gh
    notes = [json.loads(l) for l in QUEUE.read_text().split("\n") if l.strip()] if QUEUE.exists() else []
    tmp, by_asset, answered = Path(tempfile.mkdtemp()), {}, set()
    for a in gh.assets(RELEASE):
        if a.startswith("queue-"):
            if (text := _download_private(a, tmp)) is None:
                continue
            got = [json.loads(l) for l in text.split("\n") if l.strip()]
            notes += got
            by_asset[a] = {n.get("id") or 0 for n in got}
        elif a.startswith("answered-"):
            answered.add(json.loads(gh.download(RELEASE, a, tmp).read_text())["id"])
    return notes, by_asset, answered


def pending() -> list[dict]:
    """Notes waiting for Claude (`python -m agenda telegram pending` prints them as JSON)."""
    notes, _, answered = _queued()
    left = [n for n in notes if (n.get("id") or 0) not in answered]
    for n in left:  # a photo read on GitHub stayed there, its path of no use here (2027-01-02)
        fid = n.pop("image_id", None)
        if fid and not (n.get("image") and Path(n["image"]).exists()):
            here = IMG / f"tg_{n.get('id')}.jpg"
            n["image"] = str(here) if here.exists() else _download_photo(_conf(), fid, str(n.get("id")))
    return left


def answer(msg_id: int | None, text: str) -> None:
    """Claude's answer to a queued message, as a reply to it on Telegram; the note leaves the queue."""
    from . import gh
    c = _conf()
    if not c:
        raise SystemExit("Telegram sin configurar")
    send(c, "🤖 " + text.strip(), reply_to=msg_id)
    key = msg_id or 0  # --id 0: a note without a message id
    if QUEUE.exists():
        rest = [n for n in QUEUE.read_text().split("\n") if n.strip() and (json.loads(n).get("id") or 0) != key]
        QUEUE.write_text("".join(n + "\n" for n in rest))
    f = DIR / f"answered-{key}-{time.strftime('%Y%m%d%H%M%S')}.json"
    f.write_text(json.dumps({"id": key}))
    gh.upload(RELEASE, f, NOTES_REL)
    f.unlink()
    _, by_asset, answered = _queued()  # a queue file whose notes are all answered goes, with its answers
    for a, ids in by_asset.items():
        if ids <= answered:
            gh.delete(RELEASE, a)
    left = set().union(*[ids for a, ids in by_asset.items() if not ids <= answered]) if by_asset else set()
    for a in gh.assets(RELEASE, "answered-"):
        if int(a.split("-")[1]) not in left:
            gh.delete(RELEASE, a)


def _told(ev: dict, key: str | None, new: bool) -> str:
    what = f"{ev['title']} · {ev['venue'] or ev['city'] or ''} · {ev['date']}"
    if ev.get("fit") == 0:
        return f"✗ {what}: no se muestra (tributo o no es un concierto)"
    if ev["date"] < dt.date.today().isoformat():
        return f"· {what}: ya pasó, no sale en la agenda"
    link = f"\n   {SITE}/e/{key.replace('|', '_')}" if key else ""
    return (f"✓ Nuevo en la agenda: {what}" if new else f"✓ Ya lo teníamos, añadido tu aviso: {what}") + link


def _kept(r) -> dict:
    """A row of `posts` as `ig.fetch_post` gives a post."""
    return {**{k: r[k] for k in ("shortcode", "username", "taken_at", "caption", "alt", "image_url")},
            "mentions": json.loads(r["mentions"] or "[]")}


def _shared_posts(con, items: list[dict]) -> tuple[dict[str, dict], list[str]]:
    """The Instagram posts these messages link: those we keep, and those the Mac read. And the release's files they came in."""
    import tempfile
    codes = {c for it in items for c in _codes(it["text"])}
    if not codes:
        return {}, []
    from . import gh
    got, files, tmp = {}, gh.assets(RELEASE, "post-"), Path(tempfile.mkdtemp())
    for a in files:
        for line in (_download_private(a, tmp) or "").split("\n"):
            if line.strip():
                p = json.loads(line)
                got[p["shortcode"]] = p
    for c in codes - set(got):
        if r := con.execute("SELECT * FROM posts WHERE shortcode=?", (c,)).fetchone():
            got[c] = _kept(r)
    return {c: p for c, p in got.items() if c in codes}, files


def _study_shared(con, items: list[dict], posts: dict, say, log) -> None:
    """The shared posts → shows and organisers, with feed.py's rules (only Spain), and the answer to each message."""
    from . import feed
    whose: dict[str, list] = {}
    for it in items:
        for c in _codes(it["text"]):
            if posts.get(c, {}).get("gone"):
                say(it["id"], "✗ Ese post ya no existe o su cuenta es privada.")
            elif c in posts:
                whose.setdefault(c, []).append(it["id"])
    if not whose:
        return
    for part, got in feed.study(con, [posts[c] for c in whose]):
        if isinstance(got, Exception):
            raise got  # the messages stay for the next run
        tell = lambda code, line: [say(i, line) for i in whose[code]]
        if part[0]["country"] == "other":
            for r in part:
                tell(r["shortcode"], f"✗ @{r['username']}: no es en España, no lo añado")
            continue
        added, followed = feed.store(con, part, got)
        for code, ev, key, new in added:
            tell(code, _told(ev, key, new))
        for r in part:
            if r["shortcode"] not in {a[0] for a in added}:
                tell(r["shortcode"], f"· @{r['username']}: no encuentro en el post un concierto próximo con fecha en España")
            if r["username"] in followed:
                tell(r["shortcode"], f"✓ @{r['username']}: la sigo desde ahora")


def process(con, log=print) -> int:
    """Waiting messages → events, accounts, websites, notes; then a summary to the owner."""
    from . import events, llm
    from .db import upsert_event
    from .site import fill_places
    c = _conf()
    if not c:
        return 0
    try:
        poll(log)
    except Exception as e:
        log(f"  ✗ Telegram: {type(e).__name__}")
    pulled = []
    if CLOUD:  # what the hourly poll stored in the release
        import tempfile
        from . import gh
        tmp = Path(tempfile.mkdtemp())
        for a in gh.assets(RELEASE, "inbox-"):
            if (text := _download_private(a, tmp)) is None:
                continue
            DIR.mkdir(parents=True, exist_ok=True)
            with INBOX.open("a") as f:
                f.write(text)
            pulled.append(a)
    if not INBOX.exists() or not INBOX.read_text().strip():
        return 0
    items = [json.loads(l) for l in INBOX.read_text().split("\n") if l.strip()]
    posts, post_files = _shared_posts(con, items)
    waiting, by_post = [], {}  # one answer per message, as a reply to it (owner, 2026-12-13)
    say = lambda post, line: by_post.setdefault(str(post), []).append(line)
    for it in items:
        if any(c not in posts for c in _codes(it["text"])):
            if time.time() - (it.get("date") or 0) < IG_WAIT * 86400:
                waiting.append(it)
            else:
                _note("El Mac no ha podido leer este post de Instagram en una semana", it)
                say(it["id"], "📨 No he podido abrir ese post de Instagram; se lo paso a Claude.")
    now_ = [it for it in items if it not in waiting]
    _study_shared(con, now_, posts, say, log)
    # a bare link is done; with words beside it, Claude reads the message too, the post's text with it
    ask = [it for it in now_ if not _codes(it["text"]) or len(re.sub(r"https?://\S+", "", it["text"]).strip()) > 3]
    for it in ask:
        if it.get("image_id") and not it.get("image"):
            it["image"] = _download_photo(c, it["image_id"], str(it["id"]))
    data, sources = [], {}
    for it in ask:
        pid = str(it["id"])
        d = {"post": pid, "sent": events._date_label(it["date"] or time.time()), "text": it["text"][:3000]}
        if it.get("forwarded_from"):
            d["forwarded_from"] = it["forwarded_from"]
        if it.get("image"):
            d["image_path"] = it["image"]
        for u in _urls(it["text"]):
            h = _ig_handle(u)
            if h:
                d.setdefault("instagram_handles", []).append(h)
            elif "page" not in d and (p := _page(u)):
                d["page"], d["page_url"] = p, u
                sources[pid] = {"type": "web", "url": u, "account": urllib.parse.urlsplit(u).netloc.removeprefix("www.")}
        if mine := [posts[c] for c in _codes(it["text"]) if c in posts and not posts[c].get("gone")]:
            d["instagram_posts_already_added"] = [{"account": p["username"], "caption": (p["caption"] or "")[:1500]} for p in mine]
        sources.setdefault(pid, {"type": "aviso", "url": ABOUT, "account": None})
        data.append(d)
    schema = json.loads(json.dumps(ACTIONS))
    schema["properties"]["events"]["items"] = events.EVENT
    res = dict.fromkeys(("events", "accounts", "sites", "places", "notes", "not_understood"), []) if not data else \
        llm.ask(PROMPT.format(today=dt.date.today().isoformat(), rules=events.RULES,
                                data=json.dumps(data, ensure_ascii=False, indent=1)),
                  schema, images=any("image_path" in d for d in data))
    for raw in res["events"]:
        ev = events._clean(raw)
        if ev and raw.get("post") in sources:
            img = next((it.get("image") for it in items if str(it["id"]) == raw["post"]), None)
            poster = _poster(con, img, raw["post"])
            key, new = upsert_event(con, {**ev, "image_url": poster}, sources[raw["post"]]) or (None, True)
            if key and poster and sum(e.get("post") == raw["post"] for e in res["events"]) == 1:
                # the owner's poster of that one show is the one it keeps, not the "save the date" it had
                con.execute("UPDATE events SET image_url=? WHERE key=?", (poster, key))
                con.execute("INSERT OR REPLACE INTO hand_posters (key, image_url, at) VALUES (?,?,?)", (key, poster, time.time()))
            say(raw["post"], _told(ev, key, new))
    fill_places(con)  # a poster naming only the room: its town is in our other shows there
    for a in res["accounts"]:
        h = a["handle"].lstrip("@").lower().strip()
        say(a["post"], f"✓ @{h}: la sigo desde ahora" if _add_account(con, h, a["kind"], a["province"])
            else f"✗ @{h}: no parece un @ válido")
    for s_ in res["sites"]:
        why = _add_site(con, s_)
        say(s_["post"], f"✗ web {s_['url']}: {why}" if why else f"✓ web de {s_['name']}: la leo desde ahora")
    for p in res.get("places", []):
        say(p["post"], f"✓ {p['name']} ({p['town'] or p['province']}) al directorio: {_add_place(con, p)}")
    item = {str(it["id"]): it for it in items}
    for n in res["notes"]:
        _note(n["text"], item.get(str(n["post"])))
        say(n["post"], "📨 Se lo paso a Claude; te contesto por aquí cuando lo vea.")
    for n in res["not_understood"]:  # Claude, with the repository at hand, may still make sense of it
        _note(f"No lo entendió el bot ({n['why']})", item.get(str(n["post"])))
        say(n["post"], "📨 No lo he sacado yo solo; se lo paso a Claude y te contesto por aquí.")
    lines = [l for ls in by_post.values() for l in ls]
    con.commit()
    with DONE.open("a") as f:
        for it in now_:
            f.write(json.dumps({**it, "processed": time.time()}, ensure_ascii=False) + "\n")
    with _Lock():  # messages that arrived meanwhile stay for the next run
        rest = [l for l in INBOX.read_text().split("\n") if l.strip()][len(items):]
        # the Mac looks every hour: only later than that is it worth telling
        first = [it for it in waiting if not it.get("told") and time.time() - (it.get("date") or 0) > 2 * 3600]
        for it in first:
            it["told"] = True
        INBOX.write_text("".join(json.dumps(it, ensure_ascii=False) + "\n" for it in waiting) + "".join(l + "\n" for l in rest))
        if CLOUD and waiting:  # back to the release, for the Mac to read their posts
            f = DIR / f"inbox-{time.strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(3)}.jsonl"
            INBOX.rename(f)
            _upload_private(f)
    if CLOUD:
        from . import gh
        if not waiting:
            pulled += post_files
        for a in pulled:
            gh.delete(RELEASE, a)
        if QUEUE.exists() and QUEUE.read_text().strip():  # notes for the Claude Code session on the Mac
            f = DIR / f"queue-{time.strftime('%Y%m%d-%H%M%S')}.jsonl"
            QUEUE.rename(f)
            _upload_private(f)
    try:
        for it in first:
            send(c, "⏳ Ese post de Instagram lo tiene que abrir tu Mac y aún no ha podido. Lo leeré cuando esté encendido.", reply_to=it["id"])
        for it in now_:
            ls = by_post.get(str(it["id"])) or ["Leído, pero no saqué nada de este mensaje."]
            send(c, "\n".join(ls) + ("\n\nSale en la web con la próxima publicación (te aviso)."
                                    if any(l.startswith("✓") for l in ls) else ""), reply_to=it["id"])
    except Exception as e:
        log(f"  ✗ respuesta de Telegram: {type(e).__name__}")
    log(f"  avisos de Telegram: {len(items)} mensajes → {len(lines)} cosas")
    return len(items)
