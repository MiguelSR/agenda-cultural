"""Instagram through Meta's official Graph API: Business Discovery (owner, 2026-12-12, a proof of concept).

The site's own professional account ('Agenda Underground', linked to a Facebook Page, an app in development mode)
can read the bio and latest posts of any other *professional* account (business or creator). `ig.fetch` asks here
first; a personal account (or any API failure) falls back to the anonymous, paced request.

Why: no 90 s pacing and no login walls (~200 calls an hour), 25 posts instead of 12, and it can run anywhere, not
only from a home IP. What it lacks: personal accounts (CSAs, collectives: still anonymous), collab posts shown on
another account's grid, and the image's alt text.

The token is typed by the owner in `python -m agenda igapi setup` (getpass), never seen by Claude, and kept in
data/igapi/config.json (0600). It is a Page token derived from a long-lived user token, so it doesn't expire.
"""
from __future__ import annotations

import datetime as dt
import fcntl
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from . import metrics
from .config import DATA

DIR = DATA / "igapi"
CONF = DIR / "config.json"      # {"token", "ig_user", "version"}
GRAPH = "https://graph.facebook.com"
VERSION = "v27.0"
# Meta's platform limit: 200 calls per user and rolling hour, Business Discovery included. We count our own calls and stop
# at CAP; each answer's X-App-Usage header (%), which also sees what another machine spends, stops us at FULL.
# Until 2026-12-22 calls went 20 s apart from 70% and, once at 90%, 10 minutes were waited each time: 136 an hour of
# the 200 (owner: "¿no lo podemos ajustar un poco más?"). Now 2 s apart up to CAP, then until the oldest call is an hour old.
MIN_GAP, CAP, FULL, HOUR = 2, int(os.environ.get("AGENDA_IG_CAP", 190)), 95, 3600  # scout.yml takes fewer
FULL_RETRY = 120  # full by the header alone: no call refreshes it, so one is tried after this
LIMIT_CODES = (4, 17, 32, 613)  # Meta's "too many calls"
POSTS = 25
FIELDS = ("username,name,biography,website,followers_count,media_count,"
          f"media.limit({POSTS}){{caption,media_type,media_url,thumbnail_url,permalink,timestamp}}")


class NotPro(Exception):
    """Not a professional account (or not found by the API): ask anonymously."""


class Unavailable(Exception):
    """No API configured, token invalid, rate limit, network: ask anonymously this time."""


class Full(Unavailable):
    """Meta's hourly limit is nearly spent: the rolling hour frees calls again in `wait` seconds."""
    def __init__(self, msg: str, wait: float = 120):
        super().__init__(msg)
        self.wait = max(wait, 1)


def _conf() -> dict | None:
    try:
        return json.loads(CONF.read_text())
    except (OSError, ValueError):
        return None


BROKEN = DIR / "broken.json"   # the token stopped working (Facebook error 190): off until `igapi setup`


def _tag(c: dict | None) -> str:
    """A token's fingerprint (never the token): broken.json names the one that broke, so a new one works at once,
    also on GitHub, where the config comes from a secret and broken.json from the published state."""
    import hashlib
    return hashlib.sha256((c or {}).get("token", "").encode()).hexdigest()[:12]


def configured() -> bool:
    c = _conf()
    if not (c and c.get("token") and c.get("ig_user")):
        return False
    try:
        return json.loads(BROKEN.read_text()).get("tag") not in (None, _tag(c))
    except (OSError, ValueError):
        return True


def _broken(msg: str) -> None:
    """Facebook invalidated the token (a security check on the account, a password change): stop using the API
    for every account after this one and tell the owner once (2026-12-12: a checkpoint, then 'session invalidated')."""
    if not configured():
        return
    BROKEN.write_text(json.dumps({"at": time.strftime("%Y-%m-%d %H:%M"), "error": msg[:300], "tag": _tag(_conf())}))
    from . import telegram
    telegram.notify("⚠️ La API de Instagram ha dejado de funcionar: Facebook invalidó el token "
                    f"({msg[:160]}). Seguimos con el modo anónimo. Entra en facebook.com con la cuenta de "
                    "Agenda Underground, resuelve lo que pida y vuelve a ejecutar en el Mac: python -m agenda igapi setup"
                    " (también lo sube a GitHub)")


def _get(path: str, token: str, version: str = VERSION, **params) -> dict:
    q = urllib.parse.urlencode({**params, "access_token": token})
    req = urllib.request.Request(f"{GRAPH}/{version}/{path}?{q}")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            _note_usage(r.headers.get("x-app-usage"))
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        _note_usage(e.headers.get("x-app-usage") if e.headers else None)
        try:
            err = json.loads(e.read()).get("error") or {}
        except ValueError:
            err = {}
        raise ApiError(err.get("code"), err.get("error_subcode"), err.get("message") or str(e)) from None


class ApiError(Exception):
    def __init__(self, code, subcode, message):
        super().__init__(f"{code}/{subcode}: {message}")
        self.code, self.subcode = code, subcode


def _note_usage(header: str | None) -> None:
    try:
        pct = max(json.loads(header).values())
    except (TypeError, ValueError, AttributeError):
        return
    DIR.mkdir(parents=True, exist_ok=True)
    (DIR / "usage").write_text(json.dumps({"pct": pct, "at": time.time()}))


def usage() -> float:
    """The share of the hourly limit last reported (0 when that is too old to go by)."""
    try:
        u = json.loads((DIR / "usage").read_text())
    except (OSError, ValueError):
        return 0
    return u["pct"] if time.time() - u["at"] < (FULL_RETRY if u["pct"] >= FULL else HOUR) else 0


def _calls() -> list[float]:
    """When our calls of the last hour were made, oldest first."""
    try:
        return [t for t in json.loads((DIR / "calls").read_text()) if t > time.time() - HOUR]
    except (OSError, ValueError, TypeError):
        return []


def _wait_turn() -> None:
    DIR.mkdir(parents=True, exist_ok=True)
    with open(DIR / ".lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        calls = _calls()
        if len(calls) >= CAP:
            raise Full(f"{len(calls)} llamadas en la última hora", calls[-CAP] + HOUR - time.time() + 1)
        if (pct := usage()) >= FULL:
            raise Full(f"límite horario de Meta al {pct}%", FULL_RETRY)
        if calls and calls[-1] + MIN_GAP > time.time():
            time.sleep(calls[-1] + MIN_GAP - time.time())
        (DIR / "calls").write_text(json.dumps([round(t, 1) for t in calls] + [round(time.time(), 1)]))


SHORTCODE = re.compile(r"instagram\.com/(?:[^/]+/)?(?:p|reel|tv)/([A-Za-z0-9_-]+)")


def to_posts(media: list[dict]) -> list[dict]:
    """The API's media as ig.Profile posts (same shortcodes as the anonymous pages, so rows don't double)."""
    from .ig import mentions
    out = []
    for m in media:
        code = SHORTCODE.search(m.get("permalink") or "")
        if not code:
            continue
        ts = m.get("timestamp")
        taken = dt.datetime.strptime(ts, "%Y-%m-%dT%H:%M:%S%z").timestamp() if ts else None
        img = m.get("thumbnail_url") if m.get("media_type") == "VIDEO" else m.get("media_url")
        cap = m.get("caption") or ""
        out.append({"shortcode": code.group(1), "taken_at": taken, "caption": cap, "alt": "",
                    "image_url": img or m.get("thumbnail_url"), "mentions": mentions(cap)})
    return out


def fetch(username: str):
    """Bio and the latest 25 posts of a professional account, as an ig.Profile."""
    from .ig import Profile
    c = _conf()
    if not c or not c.get("token") or not c.get("ig_user"):
        raise Unavailable("sin configurar")
    _wait_turn()
    metrics.count("ig_api")
    try:
        data = _get(c["ig_user"], c["token"], c.get("version", VERSION),
                    fields=f"business_discovery.username({username}){{{FIELDS}}}")
    except ApiError as e:
        # 110/2207013 'cannot be found' is what a personal (or missing) account gives; 100 a bad username
        if e.code in (110, 100) or e.subcode == 2207013:
            raise NotPro(str(e)) from None
        metrics.count("ig_api_errors")
        if e.code in LIMIT_CODES:
            raise Full(str(e), 300) from None
        if e.code == 190:
            _broken(str(e))
        raise Unavailable(str(e)) from None
    except (OSError, ValueError) as e:
        raise Unavailable(f"{type(e).__name__}: {e}") from None
    bd = data.get("business_discovery") or {}
    if not bd:
        raise NotPro(username)
    prof = Profile(username=username, full_name=bd.get("name") or "", bio=bd.get("biography") or "",
                   followers=bd.get("followers_count"), external_url=bd.get("website") or None)
    prof.posts = to_posts((bd.get("media") or {}).get("data") or [])
    prof.via = "api"
    return prof


def name(username: str) -> str:
    """The name a professional account gives itself (names.py)."""
    c = _conf()
    if not configured():
        raise Unavailable("sin configurar")
    _wait_turn()
    metrics.count("ig_api")
    try:
        data = _get(c["ig_user"], c["token"], c.get("version", VERSION),
                    fields=f"business_discovery.username({username}){{username,name}}")
    except ApiError as e:
        if e.code in (110, 100) or e.subcode == 2207013:
            raise NotPro(str(e)) from None
        if e.code == 190:
            _broken(str(e))
        raise Unavailable(str(e)) from None
    except (OSError, ValueError) as e:
        raise Unavailable(f"{type(e).__name__}: {e}") from None
    return (data.get("business_discovery") or {}).get("name") or ""


# --- setup (run by the owner in a terminal) ------------------------------------------------------------------

PERMS = "instagram_basic, instagram_manage_insights, pages_show_list, pages_read_engagement, business_management"


def _write(conf: dict) -> None:
    DIR.mkdir(parents=True, exist_ok=True)
    tmp = CONF.with_suffix(".tmp")
    tmp.write_text(json.dumps(conf))
    os.chmod(tmp, 0o600)
    tmp.replace(CONF)
    BROKEN.unlink(missing_ok=True)


def expires_in_days() -> float | None:
    """Days left on a long-lived user token (Meta's docs: Business Discovery wants a user token, 60 days)."""
    c = _conf()
    return (c["expires"] - time.time()) / 86400 if c and c.get("expires") else None


def setup() -> None:
    import getpass
    print("Conexión con la API oficial de Instagram (Business Discovery).\n"
          "Necesitas: la app de developers.facebook.com (ID y clave secreta: Configuración de la app → Básica) y un\n"
          "token de usuario del Explorador de la API Graph (developers.facebook.com/tools/explorer) con los permisos\n"
          f"{PERMS}.\nNada de esto se muestra ni sale de este Mac salvo hacia graph.facebook.com.\n")
    app_id = input("ID de la app: ").strip()
    secret = getpass.getpass("Clave secreta de la app (no se ve al escribir): ").strip()
    short = getpass.getpass("Token del Explorador (no se ve al escribir): ").strip()
    try:
        ex = _get("oauth/access_token", short, grant_type="fb_exchange_token", client_id=app_id,
                  client_secret=secret, fb_exchange_token=short)
        long = ex["access_token"]
        pages = _get("me/accounts", long, fields="name,access_token,instagram_business_account{username}")
        perms = [p["permission"] for p in _get("me/permissions", long).get("data", []) if p.get("status") == "granted"]
    except ApiError as e:
        raise SystemExit(f"Meta respondió: {e}")
    linked = [p for p in pages.get("data", []) if p.get("instagram_business_account")]
    if not linked:
        names = [p.get("name") for p in pages.get("data", [])]
        raise SystemExit("Ninguna página con cuenta profesional de Instagram vinculada.\n"
                         f"  Páginas que ve el token: {names or 'ninguna'}\n  Permisos concedidos: {perms or '?'}")
    page = linked[0]
    if len(linked) > 1:
        for i, p in enumerate(linked):
            print(f"  {i}: {p['name']} → @{p['instagram_business_account'].get('username')}")
        page = linked[int(input("¿Cuál? ") or 0)]
    base = {"ig_user": page["instagram_business_account"]["id"], "version": VERSION, "page": page["name"],
            "account": page["instagram_business_account"].get("username")}
    print(f"Página '{base['page']}', cuenta @{base['account']}. Probando con @salatren…")
    # the page token never expires; Meta's reference asks for a user token (60 days): the first that works stays
    tries = [("de página (no caduca)", {"token": page["access_token"]}),
             ("de usuario (caduca en 60 días)", {"token": long, "expires": time.time() + ex.get("expires_in", 5184000)})]
    errors = []
    for label, tok in tries:
        _write({**base, **tok})
        try:
            p = fetch("salatren")
            print(f"✓ Funciona con el token {label}: {p.full_name}, {p.followers} seguidores, {len(p.posts)} publicaciones.")
            from . import gh  # the daily run is on GitHub (owner, 2026-12-18)
            try:
                gh.secret_from_file("IGAPI_CONFIG", CONF)
                print("✓ Subido también a GitHub (secreto IGAPI_CONFIG).")
            except (RuntimeError, OSError) as e:
                print(f"✗ No se pudo subir a GitHub ({e}): ejecuta python -m agenda nube")
            return
        except (NotPro, Unavailable) as e:
            errors.append(f"token {label}: {e}")
    CONF.unlink()  # a token that doesn't work would only cost every account a failed call
    missing = [x.strip() for x in PERMS.split(",") if x.strip() not in perms]
    raise SystemExit("✗ La prueba falló; no se guarda nada.\n  " + "\n  ".join(errors) +
                     f"\n  Permisos concedidos: {perms}" + (f"\n  Faltan: {missing}" if missing else ""))
