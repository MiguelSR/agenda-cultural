"""Tokens that expire (owner, 2026-12-19: "que el admin de telegram me mande avisos cuando un token esté por caducar"):
a notice on the owner's Telegram inbox bot every day from a week before, with the command that renews it.

None of them is ever read here: only when each expires, as its service says it.
- The clock's GitHub token (`python -m agenda reloj`, a year at most): GitHub sends its expiry on every answer; the
  Worker keeps it at each start it makes and `/stats` gives it (`clock`), with the status of its last answer.
- Meta's page token never expires, but its access to data does, 90 days after the owner last went through `igapi
  setup` (`data_access_expires_at` of Meta's debug_token, asked with the token itself).
- Claude's token for GitHub (`claude setup-token`, valid a year): the day `nube` uploaded it, a repository variable
  (`CLAUDE_TOKEN_SET`), the expiry a year later.
Telegram's bot tokens and Grafana's don't expire.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import urllib.parse
import urllib.request

WARN_DAYS = 7
CLAUDE_DAYS = 365


def _clock() -> tuple[dt.date | None, str | None]:
    from .follow import stats
    c = (stats() or {}).get("clock") or {}
    if c.get("status") == 401:
        return dt.date.min, "ya no vale"
    try:  # '2027-12-18 12:00:00 +0100' or '… UTC'
        return dt.date.fromisoformat(str(c.get("expires"))[:10]), None
    except ValueError:
        return None, None


def _meta() -> dt.date | None:
    from . import igapi
    c = igapi._conf()
    if not c or not c.get("token"):
        return None
    q = urllib.parse.urlencode({"input_token": c["token"], "access_token": c["token"]})
    with urllib.request.urlopen(f"https://graph.facebook.com/{c.get('version', igapi.VERSION)}/debug_token?{q}",
                                timeout=30) as r:
        d = json.load(r).get("data") or {}
    ends = [t for t in (d.get("expires_at"), d.get("data_access_expires_at")) if isinstance(t, int) and t > 0]
    return dt.date.fromtimestamp(min(ends)) if ends else None


def _claude() -> dt.date | None:
    try:
        return dt.date.fromisoformat(os.environ.get("CLAUDE_TOKEN_SET", "")) + dt.timedelta(days=CLAUDE_DAYS)
    except ValueError:
        return None


def expiries() -> list[tuple[str, dt.date | None, str]]:
    """(what, when it expires or None if unknown, the command that renews it)."""
    out = []
    for what, how, read in (("el reloj de Cloudflare (token de GitHub)", "python -m agenda reloj", _clock),
                            ("el acceso de Meta a Instagram", "python -m agenda igapi setup", _meta),
                            ("Claude en GitHub", "python -m agenda nube", _claude)):
        try:
            got = read()
        except Exception as e:  # noqa: BLE001 - one service down must not hide the others
            print(f"  · {what}: no se pudo saber ({type(e).__name__})")
            got = None
        when = got[0] if isinstance(got, tuple) else got
        out.append((what, when, how))
    return out


def message(rows, today: dt.date) -> str | None:
    lines = []
    for what, when, how in rows:
        if when is None or (when - today).days > WARN_DAYS:
            continue
        days = (when - today).days
        state = "ya no vale" if when == dt.date.min or days < 0 else "caduca hoy" if days == 0 else \
            f"caduca el {when:%d/%m} ({'mañana' if days == 1 else f'en {days} días'})"
        lines.append(f"• {what}: {state}. Renuévalo en el Mac con: {how}")
    return "🔑 Tokens por caducar\n" + "\n".join(lines) if lines else None


def check(log=print, today: dt.date | None = None) -> str | None:
    from . import telegram
    rows = expiries()
    for what, when, _ in rows:
        log(f"  {what}: {'?' if when is None else 'no vale' if when == dt.date.min else when}")
    text = message(rows, today or dt.date.today())
    if text:
        telegram.notify(text)
    return text
