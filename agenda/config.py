"""Paths, provinces and the style taxonomy shared by every module."""
from __future__ import annotations

import glob
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# AGENDA_DATA / AGENDA_SITE: the tests build a fixture database into a temporary site
DATA = Path(os.environ.get("AGENDA_DATA") or ROOT / "data")
DB_PATH = DATA / "agenda.db"
RAW = DATA / "raw"
IMG = DATA / "img"
SITE = Path(os.environ.get("AGENDA_SITE") or ROOT / "site")
PACE_FILE = DATA / "ig_pace.json"

# Says who we are, so a site can tell us apart and write to us (owner, 2026-12-10). Instagram isn't asked with it.
USER_AGENT_CC = "AgendaUnderground/1.0 (+https://agendaunderground.es/; non-commercial concert agenda)"

# Instagram: one profile request per account, at most one every IG_MIN_GAP seconds.
IG_MIN_GAP = float(os.environ.get("AGENDA_IG_GAP", "90"))
IG_JITTER = 30.0
# First block → wait this long; each further consecutive block doubles it.
IG_COOLDOWN = 60 * 60

CC_DELAY = 5.0  # seconds between conciertos.club requests


# On GitHub's runners the anonymous Instagram page is never asked (its datacenter IPs get the login page): the API
# reads professional accounts there, and the Mac reads the personal ones (agenda/home.py). Owner, 2026-12-18.
NO_ANON = os.environ.get("AGENDA_NO_ANON") == "1"


def claude_bin() -> str:
    """The Claude Code CLI: $CLAUDE_BIN, the PATH, or the newest VS Code extension binary."""
    if os.environ.get("CLAUDE_BIN"):
        return os.environ["CLAUDE_BIN"]
    for d in os.environ.get("PATH", "").split(":"):
        p = Path(d) / "claude"
        if p.is_file():
            return str(p)
    found = sorted(glob.glob(os.path.expanduser(
        "~/.vscode/extensions/anthropic.claude-code-*/resources/native-binary/claude")))
    if not found:
        raise RuntimeError("Claude Code CLI not found; set CLAUDE_BIN")
    return found[-1]


# Province name → conciertos.club slug. Canonical names are what the site shows. Their order is part of follow.py's codes.
PROVINCES: dict[str, str] = {
    "A Coruña": "a-coruna", "Álava": "alava-vitoria-gasteiz", "Albacete": "albacete",
    "Alicante": "alicante", "Almería": "almeria", "Asturias": "asturias", "Ávila": "avila",
    "Badajoz": "badajoz", "Baleares": "baleares", "Barcelona": "barcelona", "Bizkaia": "bilbao-bizkaia",
    "Burgos": "burgos", "Cáceres": "caceres", "Cádiz": "cadiz", "Cantabria": "cantabria-santander",
    "Castellón": "castellon", "Ceuta": "ceuta", "Ciudad Real": "ciudad-real", "Córdoba": "cordoba",
    "Cuenca": "cuenca", "Gipuzkoa": "gipuzkoa-san-sebastian-donostia", "Girona": "girona",
    "Granada": "granada", "Guadalajara": "guadalajara", "Huelva": "huelva", "Huesca": "huesca",
    "Jaén": "jaen", "La Rioja": "la-rioja-logrono", "Las Palmas": "las-palmas", "León": "leon",
    "Lleida": "lleida", "Lugo": "lugo", "Madrid": "madrid", "Málaga": "malaga", "Melilla": "melilla",
    "Murcia": "murcia", "Navarra": "navarra-pamplona-iruna", "Ourense": "ourense", "Palencia": "palencia",
    "Pontevedra": "pontevedra-vigo", "Salamanca": "salamanca", "Santa Cruz de Tenerife": "tenerife",
    "Segovia": "segovia", "Sevilla": "sevilla", "Soria": "soria", "Tarragona": "tarragona",
    "Teruel": "teruel", "Toledo": "toledo", "Valencia": "valencia", "Valladolid": "valladolid",
    "Zamora": "zamora", "Zaragoza": "zaragoza",
}

# Styles the site filters by (their order is part of follow.py's codes: a new one goes at the end). The LLM and the conciertos.club mapping both use these keys.
STYLES: dict[str, str] = {
    "metal": "Metal",
    "punk": "Punk / Hardcore",  # one style since 2026-12-16 (owner)
    "postpunk": "Post-punk / Noise",
    "indie": "Indie / Alternativo",
    "rock": "Rock / Garage",
    "flamenco": "Flamenco",
    "jazz": "Jazz / Blues",
    "electronica": "Electrónica / Experimental",
    "folk": "Folk / Cantautor",
    "hiphop": "Hip-hop",      # and urbana: too few for one of its own (owner, 2026-12-16)
    "pop": "Pop",             # these four since 2026-12-16: they were in "Otros"
    "reggae": "Reggae / Ska",
    "latina": "Latina",
    "clasica": "Clásica",
    "otros": "Otros",
}

# GoatCounter's site code (owner, 2026-12-20: visits counted, no cookies, no personal data); "" counts nothing.
OWN_INSTAGRAM = "agendaunderground_es"  # ours: accounts given by hand come "from" it (feed.store, enrich.add_tags)
GOATCOUNTER = "agendaunderground"


def count_tag() -> str:
    """The visit counter: GoatCounter's own script, served from our domain (site/count.js, ISC); only the count goes out."""
    return (f'<script data-goatcounter="https://{GOATCOUNTER}.goatcounter.com/count" async src="/count.js"></script>'
            if GOATCOUNTER else "")


def exits_tag() -> str:
    """Generated pages only: how those who come from a search leave them (site/salidas.js; owner, 2027-01-02)."""
    return '<script async src="/salidas.js"></script>' if GOATCOUNTER else ""


# The public Telegram bot that sends followed searches (follow.py); "" hides "Seguir esta búsqueda en Telegram" until it exists.
FOLLOW_BOT = "agendaunderground_subs_bot"

MERGED_STYLES = {"hardcore": "punk", "emo": "punk"}  # a style that went into another; its name stays as a subgenre

# conciertos.club "estilo" → (styles, fit). fit 0 is hidden: since 2026-12-10 (owner: "quitemos la restricción de
# urban / hip hop… simplemente dejemos fuera los tributos") only tributes and musicals; every other concert shows.
CC_STYLE = {
    "Metal/Rock duro": (["metal"], 2), "Punk/Hardcore": (["punk"], 2),
    "Post-Punk": (["postpunk"], 2), "Rock and roll/Garage": (["rock"], 2),
    "Rock/Rock Alternativo": (["rock", "indie"], 1), "Pop-rock/Indie": (["indie"], 1),
    "Flamenco/Copla": (["flamenco"], 1), "Jazz/Swing": (["jazz"], 1), "Blues/RNB": (["jazz"], 1),
    "Electrónica": (["electronica"], 1), "Experimental": (["electronica"], 2),
    "Folk": (["folk"], 1), "Cantautores": (["folk"], 1), "Americana/Folk Rock/Country": (["folk", "rock"], 1),
    "Mestizaje/Fusión": (["otros"], 1), "Reggae/Ska": (["reggae"], 1), "Soul/Funk": (["jazz"], 1),
    "Hip-Hop": (["hiphop"], 1), "Urbana/Reggaeton/Trap": (["hiphop"], 1), "Pop": (["pop"], 1),
    "Música ligera": (["pop"], 1), "Versiones/Tributos": (["otros"], 0), "Música Latina": (["latina"], 1),
    "Musicales/Teatro musical": (["otros"], 0), "Clásica": (["clasica"], 1),
}
