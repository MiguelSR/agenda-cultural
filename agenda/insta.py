"""Recommending a show on the site's Instagram (owner, 2026-12-19): a story and a post from two templates.

Run from a Claude Code session, not by the daily run: the owner names a show, `draft` fills both templates with the
show's poster, bill, style, date and place and proposes a caption and the accounts to tag (also invited as
collaborators of the post); the owner looks at both images and only on their yes `publish` puts them on Instagram
through Meta's API. Meta downloads the images from a public address: the `instagram` release of the repo (an asset
is there at once, the site would need a deploy).
"""
from __future__ import annotations

import io
import json
import re
import subprocess
import time
import unicodedata
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

from . import igapi, posters, subgenres
from .config import DATA, ROOT, STYLES

DIR = DATA / "insta"
TEMPLATE = ROOT / "agenda" / "templates" / "insta.html"
RELEASE = "instagram"
REPO = "MiguelSR/agenda-cultural"
SIZES = {"story": 1920, "post": 1350}
DAYS = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"]
MONTHS = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]
MONTHS_LONG = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
               "noviembre", "diciembre"]
DAYS_LONG = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
# subgenres that read as "X metal" when the show's style is metal ("Doom metal", not "Doom")
METAL_FAMILY = {"doom", "black", "death", "thrash", "sludge", "heavy", "power", "speed", "folk", "gothic", "post",
                "progressive", "symphonic", "industrial", "nu"}
MAX_TAGS = 20  # Instagram's limit of accounts tagged on one image
MAX_COLLAB = 5
NOT_TAGGED = {"media"}  # listings that re-announce a show aren't part of it


def _late(ev) -> str:
    """'madrugada del viernes 1' for a night that starts after midnight."""
    from .db import next_day
    from .pages import small_hours
    return small_hours(next_day(ev))


def _key(s: str) -> str:
    # letters NFKD doesn't split: 'Gascøiiigne' is @gascoiiigne
    s = (s or "").translate(str.maketrans({"ø": "o", "Ø": "o", "æ": "ae", "Æ": "ae", "œ": "oe", "ß": "ss", "đ": "d"}))
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]", "", s)


def slug(event_key: str) -> str:
    s = unicodedata.normalize("NFKD", event_key).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


def short_date(d: str) -> str:
    x = date.fromisoformat(d)
    return f"{DAYS[x.weekday()]} {x.day} {MONTHS[x.month - 1]}"


def long_date(d: str) -> str:
    x = date.fromisoformat(d)
    return f"{DAYS_LONG[x.weekday()].capitalize()} {x.day} de {MONTHS_LONG[x.month - 1]} de {x.year}"


CUT = re.compile(r"\by \d+ más$")  # a bill as drafts wrote it until 2026-12-25


def bill(artists: list[str]) -> str:
    """The bill as people read it: handles as names, and every band named, however many (owner, 2026-12-25: an 'y 2 más'
    on the image was criticised). The template makes room for a long one."""
    from .db import shown_name
    return " + ".join(shown_name(a) for a in artists)


def genre(styles: list[str], tags: list[str]) -> str:
    """The line above the bill: the first subgenre, else the style."""
    if tags:
        t = subgenres.label(tags[0]) if tags[0] in subgenres.SUB else tags[0]
        if "metal" in styles and tags[0] in METAL_FAMILY and "metal" not in t.lower():
            t += " metal"
        return t[:1].upper() + t[1:]
    return STYLES.get(styles[0], "") if styles else ""


def _posts(con, key: str) -> list[dict]:
    """The show's Instagram posts: accounts named in each, who signs it, and whether it is about this show alone."""
    r = con.execute("SELECT sources FROM events WHERE key=?", (key,)).fetchone()
    out = []
    for code in re.findall(r"instagram\.com/(?:p|reel|tv)/([A-Za-z0-9_-]+)", (r and r[0]) or ""):
        p = con.execute("SELECT username, mentions, alt FROM posts WHERE shortcode=?", (code,)).fetchone()
        if p:
            m = re.match(r"(?:Photo|Video)(?: shared)? by (.+?) (?:on [A-Z][a-z]+ \d|in )", p[2] or "")
            shows = con.execute("SELECT COUNT(*) FROM events WHERE instr(sources, ?)>0", (f"/{code}/",)).fetchone()[0]
            named = list(dict.fromkeys([p[0]] + json.loads(p[1] or "[]")))
            out.append({"named": named, "by": _key(m[1]) if m else "", "alone": shows == 1})
    return out


def _signs(con, u: str, by: str) -> bool:
    """Is this account the one of 'Photo by Colilla Records' (@colilla_records)?"""
    r = con.execute("SELECT full_name FROM accounts WHERE username=?", (u,)).fetchone()
    return len(by) >= 4 and by in (_key(u), _key((r and r[0]) or ""))


def _full_name(con, u: str) -> str:
    r = con.execute("SELECT full_name FROM accounts WHERE username=?", (u,)).fetchone()
    return (r and r[0]) or ""


def _nearly(name: str, u: str) -> bool:
    """An account the show's own post names, spelt almost like the performer: 'Altrakaos' and @altrkaos.endeavour, 'Liños'
    and @linhos12inch."""
    from difflib import SequenceMatcher
    words = [_key(w) for w in re.split(r"[._\d]+", u) if len(_key(w)) >= 5]
    return any(SequenceMatcher(None, k, w).ratio() >= 0.85 for k in {_key(name), _key(re.sub("ñ", "nh", name.lower()))} for w in words)


def _begins(k: str, u: str) -> bool:
    """An account no post of the show names must begin with the name: 'Liños' isn't @elmolinosi, 'Sober' isn't
    @carlossobera, 'Lukas' isn't @djlukas (2026-12-23: two of them were on scheduled posts)."""
    return bool(re.match(rf"(?:los|las|el|la|the|grupo|banda|sala|club|bar|teatro|csa|cso|casa|pub)?{re.escape(k)}", _key(u)))


def handles(con, ev: dict) -> list[dict]:
    """Accounts to tag, each with why: the show's organisers and venue in the network; pending or known accounts whose
    handle spells a performer's or the venue's name, those its post names first; who signs the post, in the network or
    not (owner, 2026-12-23: @colilla_records, still pending, signed Doctrina's); and the promoters a post about this show
    alone names. Proposals: the owner checks them."""
    from .orgs import _kin
    out: dict[str, str] = {}
    posts = _posts(con, ev["key"])
    named = [u for p in posts for u in p["named"]]
    orgs: dict[int, list] = {}
    for r in con.execute("SELECT o.id, o.kind, c.value FROM org_events oe JOIN orgs o ON o.id = oe.org_id "
                         "JOIN channels c ON c.org_id = o.id AND c.type = 'instagram' WHERE oe.event_key = ?",
                         (ev["key"],)):
        if r[1] not in NOT_TAGGED:
            orgs.setdefault(r[0], []).append((r[1], r[2]))
    for oid, accs in orgs.items():
        # a venue's old account beside the one in use (@bar_mutante: "Síguenos en @mutante_sevilla")
        # and never one that only links the venue's website (@newclassics.jam, Tuesdays at 16 Toneladas, was on Guadalupe
        # Plata's post; owner, 2026-12-25)
        used = [x for x in accs if x[1] in named] or [x for x in accs if _kin(con, oid, _full_name(con, x[1]), x[1])] or accs
        for kind, u in used:
            band = _why(u, ev)  # a band's own account announcing its show doesn't organise it
            out.setdefault(u, band if band.startswith("grupo") and kind != "venue" else f"organización ({kind})")
    names = [(a, "grupo") for a in ev["artists"]]
    venue = re.sub(r"^(sala|club|bar|teatro|espacio|csa|cso)\s+", "", ev["venue"] or "", flags=re.I)
    if venue:
        names.append((venue, "sala"))
    for name, why in names:
        k = _key(name)
        if len(k) < 5 or f"{why}: {name}" in out.values():
            continue
        if u := next((u for u in named if k in _key(u)), None) or next((u for u in named if _nearly(name, u)), None):
            out.setdefault(u, f"{why}: {name}")
            continue
        for (u,) in con.execute("SELECT username FROM accounts WHERE replace(replace(username, '_', ''), '.', '') "
                                "LIKE ? AND status != 'missing' ORDER BY username = ? DESC, "
                                "replace(replace(username, '_', ''), '.', '') = ? DESC, (status = 'ok') DESC, "
                                "length(username)", (f"%{k}%", name.lstrip("@"), k)):
            if _begins(k, u):
                out.setdefault(u, f"{why}: {name}")
                break
    for p in posts:
        for u in p["named"]:
            a = con.execute("SELECT status, kind FROM accounts WHERE username=?", (u,)).fetchone()
            kind = a[1] if a and a[0] == "ok" else None
            if kind in NOT_TAGGED:
                continue
            if _signs(con, u, p["by"]):
                out.setdefault(u, f"organización ({kind})" if kind == "promoter" else "firma la publicación")
            elif p["alone"] and kind in ("promoter", "collective", "festival"):
                out.setdefault(u, "en la publicación")
    return [{"username": u, "why": w} for u, w in out.items()]


def _why(username: str, ev: dict) -> str:
    """What an account given by hand is, from its handle: a band of the bill, the venue, or just tagged."""
    u = _key(username)
    for a in ev["artists"]:
        if len(_key(a)) >= 4 and _key(a) in u:
            return f"grupo: {a}"
    for a in ev["artists"]:  # one of a duo: @rogerdeflormusic and @bernardtaylormusic are Roger & Bernard
        parts = re.split(r"\s*&\s*|\s+(?:y|e|i|and)\s+", a, flags=re.I)
        if len(parts) > 1 and any(len(_key(x)) >= 4 and u.startswith(_key(x)) for x in parts):
            return f"miembro: {a}"
    v = _key(re.sub(r"^(sala|club|bar|teatro|espacio|csa|cso)\s+", "", ev["venue"] or "", flags=re.I))
    return f"sala: {ev['venue']}" if len(v) >= 4 and v in u else "a mano"


def _role(con, username: str, ev: dict) -> str:
    """_why, and a promoter of the network organises it: @ferrorrecords, whose post completed Antinadal's draft, was tagged
    "a mano" and so the caption didn't say who organised it (owner, 2026-12-27)."""
    w = _why(username, ev)
    r = con.execute("SELECT kind FROM accounts WHERE username=? AND status='ok'", (username,)).fetchone()
    return "organización (promoter)" if w == "a mano" and r and r[0] == "promoter" else w


def caption(ev: dict, g: str, tags: list[dict], intro: str = "") -> str:
    """The facts. Every account the owner gave by hand is named, also one whose part in the show isn't known, unless their
    own words (intro) already do (owner, 2026-12-27: two accounts added to Roger & Bernard's draft and the text the same)."""
    by_why = {t["why"].split(":")[0]: t["username"] for t in tags}
    if "sala" not in by_why and "organización (venue)" in by_why:
        # of several venues in the network, the one where it is: Gruta 77's party was at Clamores (2026-12-23)
        venues = [t["username"] for t in tags if t["why"] == "organización (venue)"]
        by_why["sala"] = next((u for u in venues if _why(u, ev).startswith("sala")), venues[-1])
    bands = [next((t["username"] for t in tags if t["why"] == f"grupo: {a}"), None) for a in ev["artists"]]
    named = lambda u: re.search(rf"@{re.escape(u)}(?![\w.]*\w)", intro, re.I)
    duo = lambda a: ", ".join(f"@{t['username']}" for t in tags if t["why"] == f"miembro: {a}" and not named(t["username"]))
    bill = " + ".join(f"@{h}" if h else f"{a} ({m})" if (m := duo(a)) else a for a, h in zip(ev["artists"], bands)) or ev["title"]
    place = f"@{by_why['sala']}" if "sala" in by_why else ev["venue"]
    lines = [f"{g}: {bill}" if g else bill, f"📅 {long_date(ev['date'])}" + (f", {ev['time']}" if ev["time"] else "")
             + (f" ({late})" if (late := _late(ev)) else ""),
             f"📍 {place}, {ev['city'] or ''}".rstrip(", ")]
    if ev.get("price"):
        lines.append(f"🎟 {ev['price']}")
    org = [t["username"] for t in tags if t["why"].startswith("organización (promoter")]
    if org:
        lines.append("Organiza " + ", ".join("@" + o for o in org))
    if rest := [t["username"] for t in tags if t["why"] == "a mano" and not named(t["username"])]:
        lines.append(" ".join("@" + u for u in rest))
    return "\n".join(lines) + "\n\nMás conciertos en agendaunderground.es"


def _poster_jpg(url: str, dest: Path) -> None:
    """The poster as a JPEG: the original if it still loads (larger), else our own copy."""
    from PIL import Image
    raw = None
    if not url:
        raise SystemExit("este concierto no tiene cartel: complétalo con un enlace (un post de Instagram o su web)")
    if not posters.expired(url):
        try:
            from .config import USER_AGENT_CC  # our name, like every site we read (r2.dev refuses Python's own: 16 Toneladas)
            raw = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": USER_AGENT_CC}), timeout=30).read()
        except OSError:
            raw = None
    if raw is None:
        copy = posters.POSTERS / posters.file_for(url)
        if not copy.exists():
            raise SystemExit("este concierto no tiene cartel que podamos usar")
        raw = copy.read_bytes()
    Image.open(io.BytesIO(raw)).convert("RGB").save(dest, "JPEG", quality=95)


def on_the_day(key: str, at: str | None) -> bool:
    """Does the story go out on the day of the show? Then it says «¡Hoy!» (owner, 2026-12-25). Not scheduled yet: it will,
    the usual hour is that day's (insta_ui.default_times)."""
    return not at or at[:10] == key[:10]


def render(d: Path, meta: dict) -> None:
    from playwright.sync_api import sync_playwright
    html = TEMPLATE.read_text()
    for k, v in {"fonts": (ROOT / "site").as_uri(), "crowd": (TEMPLATE.parent / "insta-crowd.png").as_uri(),
                 "poster": (d / "poster.jpg").as_uri(), "genre": meta["genre"], "band": meta["band"],
                 "date": meta["date_label"], "today": "1" if meta.get("today") else "", "place": meta["place"]}.items():
        html = html.replace("{" + k + "}", v if k in ("fonts", "crowd", "poster") else _esc(v))

    def shoot():
        with sync_playwright() as p:
            b = p.chromium.launch()
            for kind, h in SIZES.items():
                page = b.new_page(viewport={"width": 1080, "height": h})
                (d / f"{kind}.html").write_text(html.replace('class="{kind}"', f'class="{kind}"'))
                page.goto((d / f"{kind}.html").as_uri())
                page.wait_for_selector("body[data-ready]")
                page.screenshot(path=str(d / f"{kind}.jpg"), type="jpeg", quality=92)
                page.close()
            b.close()
    # in a thread of its own: Playwright's sync API refuses a thread that already runs an event loop (the tests' browser)
    import threading
    err = []
    def run():
        try:
            shoot()
        except BaseException as e:  # noqa: BLE001 - raised again in the caller's thread
            err.append(e)
    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join()
    if err:
        raise err[0]


def _esc(s: str) -> str:
    return (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def draft(con, key: str, genre_label: str | None = None, band: str | None = None, place: str | None = None,
          tags: list[str] | None = None, text: str | None = None, intro: str | None = None,
          date_label: str | None = None, fix: dict | None = None, collab: list[str] | None = None, later: bool = False) -> Path:
    """Both images and data/insta/<slug>/meta.json (caption, accounts to tag), for the owner to look at. `later`: only the
    texts now; `images` makes the rest, and until then the draft says "making" and can't be scheduled or published."""
    if free(key):
        return _free_draft(key, tags, text, intro, genre_label, band, place, date_label, collab)
    r = con.execute("SELECT key, date, time, title, artists, venue, city, genres, tags, price, image_url "
                    "FROM events WHERE key = ?", (key,)).fetchone()
    if not r:
        raise SystemExit(f"no hay ningún concierto con la clave {key}")
    ev = dict(zip(("key", "date", "time", "title", "artists", "venue", "city", "genres", "tags", "price", "image"), r))
    for f in ("artists", "genres", "tags"):
        ev[f] = json.loads(ev[f] or "[]")
    d = DIR / slug(key)
    d.mkdir(parents=True, exist_ok=True)
    old = json.loads((d / "meta.json").read_text()) if (d / "meta.json").exists() else {}
    # what a link the owner gave says of the show (enrich.py), until the published database has it too
    fix = fix if fix is not None else old.get("fix") or {}
    for f in ("title", "artists", "time", "price"):
        if fix.get(f):
            ev[f] = fix[f]
    if fix.get("styles"):
        ev["genres"] = fix["styles"]
    ev["tags"] = sorted(set(ev["tags"]) | set(fix.get("subgenres") or []))
    if old.get("published"):
        raise SystemExit(f"ya publicado: {old['published']}")
    found = handles(con, ev)
    if tags is not None:
        found = [next((t for t in found if t["username"] == u), {"username": u, "why": _role(con, u, ev)}) for u in tags]
    elif old.get("tags"):
        found = old["tags"]
    found = invited(found, collab, old.get("tags"))
    g = genre_label if genre_label is not None else old.get("genre") or genre(ev["genres"], ev["tags"])
    # the bill as the show's record gives it ("bill") is kept beside the one written on the image: when nobody changed that one by
    # hand, a corrected record changes the image too (owner, 2026-12-27: Martell Rovellat, a promoter, stayed as the band)
    now, was = bill(ev["artists"]) or ev["title"], old.get("band") or ""
    by_hand = band if band and band != was else "" if CUT.search(was) or was == old.get("bill") else was
    meta = {"key": key, "genre": g, "band": by_hand or now, "bill": now,
            "date_label": date_label or old.get("date_label") or short_date(ev["date"]),
            # the venue alone is a draft made before its town was known, not the owner's words
            "place": place or (old.get("place") if old.get("place") != ev["venue"] else "") or " / ".join(x for x in (ev["venue"], ev["city"]) if x),
            "tags": found, **({"fix": fix} if fix else {}),
            **{k: old[k] for k in ("scheduled", "source") if old.get(k)}}
    # the owner's own words open the caption (owner, 2026-12-20); the facts follow, written again from the
    # database on each draft unless given by hand (--text)
    meta["intro"] = (intro if intro is not None else old.get("intro") or "").strip()
    meta["text"] = (text if text is not None else old.get("text") or "").strip()
    facts = meta["text"] or caption(ev, g, found, meta["intro"])
    meta["caption"] = f"{meta['intro']}\n\n{facts}" if meta["intro"] else facts
    meta["today"] = on_the_day(key, meta.get("scheduled", {}).get("story"))
    meta["making"] = ev["image"] or ""
    if later:
        (d / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1))
    else:
        images(d, meta)
    return d


def images(d: Path, meta: dict | None = None) -> None:
    """The slow part of a draft: the poster downloaded and both images drawn; then it is a whole draft."""
    meta = meta or json.loads((d / "meta.json").read_text())
    if not (d / "poster.jpg").exists():
        _poster_jpg(meta["making"], d / "poster.jpg")
    render(d, meta)
    meta.pop("making", None)
    (d / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1))


def free(key: str) -> bool:
    """A post of the owner's own, not a show of the agenda (owner, 2026-12-20: the 28 December poster): key 'DATE|libre|name'."""
    return key.split("|")[1:2] == ["libre"]


def free_draft(key: str, image: Path, title: str, tags: list[str] = (), intro: str = "", genre_label: str = "",
               place: str = "", date_label: str = "") -> Path:
    """The owner's own image in our usual frame (owner, same day: "también debes usar nuestro formato habitual"):
    the line above the bill, the bill, date and place are written by hand; then only what the owner edits changes."""
    from PIL import Image
    d = DIR / slug(key)
    d.mkdir(parents=True, exist_ok=True)
    Image.open(image).convert("RGB").save(d / "poster.jpg", quality=95)
    meta = {"key": key, "free": True, "band": title, "genre": genre_label, "place": place,
            "date_label": date_label or short_date(key[:10]), "tags": [{"username": t, "why": ""} for t in tags],
            "intro": intro.strip(), "text": ""}
    meta["caption"] = meta["intro"]
    meta["today"] = True
    render(d, meta)
    (d / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1))
    return d


def _free_draft(key: str, tags: list[str] | None, text: str | None, intro: str | None, genre_label: str | None = None,
                band: str | None = None, place: str | None = None, date_label: str | None = None,
                collab: list[str] | None = None) -> Path:
    d = DIR / slug(key)
    meta = json.loads((d / "meta.json").read_text())
    if meta.get("published"):
        raise SystemExit(f"ya publicado: {meta['published']}")
    if tags is not None:
        meta["tags"] = invited([{"username": t, "why": ""} for t in tags], collab, meta.get("tags"))
    for k, v in (("intro", intro), ("text", text)):
        if v is not None:
            meta[k] = v.strip()
    for k, v in (("genre", genre_label), ("band", band), ("place", place), ("date_label", date_label)):
        if v is not None:
            meta[k] = v.strip()
    meta["caption"] = "\n\n".join(x for x in (meta["intro"], meta["text"]) if x)
    meta["today"] = on_the_day(key, meta.get("scheduled", {}).get("story"))
    render(d, meta)
    (d / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1))
    return d


def _upload(path: Path, name: str) -> str:
    """An asset is named after its file ('#label' only sets a label): a copy with the public name goes up."""
    import shutil
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        f = Path(tmp) / name
        shutil.copy(path, f)
        subprocess.run(["gh", "release", "upload", RELEASE, str(f), "--clobber", "-R", REPO], check=True,
                       capture_output=True)
    return f"https://github.com/{REPO}/releases/download/{RELEASE}/{name}"


def _graph(path: str, data: dict | None = None) -> dict:
    cfg = igapi._conf()
    url = f"https://graph.facebook.com/{cfg['version']}/{path}"
    body = urllib.parse.urlencode({**(data or {}), "access_token": cfg["token"]}).encode() if data is not None else None
    if body is None:
        url += ("&" if "?" in url else "?") + "access_token=" + cfg["token"]
    try:
        return json.load(urllib.request.urlopen(urllib.request.Request(url, body), timeout=60))
    except urllib.error.HTTPError as e:
        err = json.loads(e.read().decode() or "{}").get("error", {})
        # everything Meta says, not only its short message (owner, 2026-12-29: "¿no tienes log de qué fallo ha dado?")
        more = " · ".join(str(x) for x in (err.get("error_user_title"), err.get("error_user_msg"),
                                           "/".join(str(err[k]) for k in ("code", "error_subcode") if err.get(k))) if x)
        raise SystemExit(f"Meta: {err.get('message', e)}" + (f" ({more})" if more else ""))


# Meta refuses the whole post for one account: a private one can't be tagged, some don't let themselves be invited
REFUSED = re.compile(r"user not visible|invalid user id", re.I)


def _without_refused(params: dict) -> tuple[dict, dict]:
    """The same post without the accounts Meta refuses, and which ones: {"tags": […], "collaborators": […]}. Meta names
    one at a time and not whether tagged or invited, so each is asked for alone, in a draft that is never published."""
    me = igapi._conf()["ig_user"]
    base = {k: v for k, v in params.items() if k not in ("user_tags", "collaborators")}

    def ok(**one) -> bool:
        try:
            _graph(f"{me}/media", {**base, **{k: json.dumps(v) for k, v in one.items()}})
        except SystemExit as e:
            if REFUSED.search(str(e)):
                return False
            raise
        return True
    out, gone = dict(base), {"tags": [], "collaborators": []}
    tags = json.loads(params.get("user_tags") or "[]")
    who = json.loads(params.get("collaborators") or "[]")
    good = [t for t in tags if ok(user_tags=[t])]
    gone["tags"] = [t["username"] for t in tags if t not in good]
    friends = [u for u in who if u not in gone["tags"] and ok(collaborators=[u])]
    gone["collaborators"] = [u for u in who if u not in friends and u not in gone["tags"]]
    if good:
        out["user_tags"] = json.dumps(good)
    if friends:
        out["collaborators"] = json.dumps(friends)
    return out, gone


def _refused_text(r: dict) -> str:
    gone = r.get("refused") or {}
    return "".join(f"\n{what}: {', '.join('@' + u for u in gone[k])}" for k, what in (
        ("tags", "Sin etiquetar (Instagram no deja; suele ser una cuenta privada)"),
        ("collaborators", "Etiquetada pero sin invitar como colaboradora (no lo permite)")) if gone.get(k))


def _publish_one(params: dict) -> dict:
    cfg = igapi._conf()
    gone = {}
    try:
        c = _graph(f"{cfg['ig_user']}/media", params)
    except SystemExit as e:
        if not REFUSED.search(str(e)):
            raise
        params, gone = _without_refused(params)
        c = _graph(f"{cfg['ig_user']}/media", params)
    for _ in range(36):
        s = _graph(f"{c['id']}?fields=status_code,status")
        if s.get("status_code") == "FINISHED":
            break
        if s.get("status_code") == "ERROR":
            raise SystemExit(f"Meta no pudo procesar la imagen: {s.get('status')}")
        time.sleep(5)
    p = _graph(f"{cfg['ig_user']}/media_publish", {"creation_id": c["id"]})
    return {**_graph(f"{p['id']}?fields=permalink,media_product_type"), **({"refused": gone} if gone else {})}


def invited(tags: list[dict], collab: list[str] | None, old: list[dict] | None = None) -> list[dict]:
    """The accounts with the owner's choice of who is invited as a collaborator (owner, 2026-12-25); without a new choice,
    the one already made stays."""
    said = {t["username"]: t["collab"] for t in old or [] if "collab" in t} if collab is None else {
        t["username"]: t["username"] in collab for t in tags}
    return [{**t, "collab": said[t["username"]]} if t["username"] in said else t for t in tags]


def collaborators(tags: list[dict]) -> list[str]:
    """Whom the post invites as collaborators, five at most (Meta's limit); all the others are only tagged. An account
    nobody has chosen about is invited when it is among the first five."""
    return [t["username"] for i, t in enumerate(tags) if t.get("collab", i < MAX_COLLAB)][:MAX_COLLAB]


def user_tags(tags: list[dict]) -> str:
    """Tags spread over the poster's area so they don't pile up on one spot."""
    spots = [(.4, .4), (.6, .5), (.4, .6), (.6, .7), (.5, .3), (.5, .55)]
    return json.dumps([{"username": t["username"], "x": spots[i % len(spots)][0], "y": spots[i % len(spots)][1]}
                       for i, t in enumerate(tags[:MAX_TAGS])])


def _params(meta: dict, kind: str, d: Path, key: str) -> dict:
    """What Meta's API is sent for one image; the image goes up to the release first (a public address)."""
    s = slug(key)
    if kind == "post":
        who = collaborators(meta["tags"])
        return {"image_url": _upload(d / "post.jpg", f"{s}.jpg"), "caption": meta["caption"],
                "user_tags": user_tags(meta["tags"]), **({"collaborators": json.dumps(who)} if who else {})}
    return {"image_url": _upload(d / "story.jpg", f"{s}-story.jpg"), "media_type": "STORIES",
            "user_tags": user_tags(meta["tags"])}


def publish(key: str, what: tuple[str, ...] = ("post", "story")) -> dict:
    """Only after the owner said yes to both images in the session."""
    d = DIR / slug(key)
    meta = json.loads((d / "meta.json").read_text())
    done = meta.setdefault("published", {})
    for kind in ("post", "story"):
        if kind in what and kind not in done:
            done[kind] = _publish_one(_params(meta, kind, d, key))
            (d / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1))
            _note_done(key, kind, meta.get("band") or key, done[kind].get("permalink", ""))
    return done


def _note_done(key: str, kind: str, title: str, link: str) -> None:
    """What went out at once is kept in schedule.json too, so the page and Grafana count it (owner, 2026-12-20)."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    at = datetime.now(ZoneInfo("Europe/Madrid")).strftime("%Y-%m-%d %H:%M")
    try:
        schedule_put(schedule_get() + [{"key": key, "kind": kind, "at": at, "title": title, "params": {}, "done": link or True}])
    except Exception as e:  # noqa: BLE001 - published all the same
        print(f"  instagram: no apuntado en schedule.json ({e})")


# --- scheduled publishing (owner, 2026-12-20: the post one day, the story days later, "sin tener que venir yo a
# claude"). Meta's API can't schedule, so the images go up now and the list of what is due lives in the release as
# schedule.json; `insta due`, run every hour on GitHub (telegram.yml), publishes what is due and tells the owner.
SCHEDULE = "schedule.json"
LATE_HOURS = 12  # a story for a night that went past: not published at all


def _madrid(at: str):
    from datetime import datetime
    from zoneinfo import ZoneInfo
    return datetime.strptime(at, "%Y-%m-%d %H:%M").replace(tzinfo=ZoneInfo("Europe/Madrid"))


def schedule_get() -> list[dict]:
    """Never an empty list for a failed download (or the moment while another upload replaces the file): saving after
    that would wipe out everything scheduled (2026-12-25)."""
    for wait in (3, 6, 0):
        r = subprocess.run(["gh", "release", "download", RELEASE, "-p", SCHEDULE, "-O", "-", "-R", REPO],
                           capture_output=True, text=True)
        if r.returncode == 0 and r.stdout.strip():
            return json.loads(r.stdout)
        time.sleep(wait)
    raise RuntimeError(f"no he podido leer lo programado: {r.stderr.strip()[:200]}")


def schedule_put(items: list[dict]) -> None:
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        f = Path(tmp) / SCHEDULE
        f.write_text(json.dumps(items, ensure_ascii=False, indent=1))
        subprocess.run(["gh", "release", "upload", RELEASE, str(f), "--clobber", "-R", REPO], check=True,
                       capture_output=True)


def schedule(key: str, when: dict[str, str]) -> list[dict]:
    """Only after the owner's yes to both images: each kind at its Madrid time ('2026-12-21 12:00')."""
    d = DIR / slug(key)
    meta = json.loads((d / "meta.json").read_text())
    if "making" in meta:
        raise SystemExit("las imágenes aún se están haciendo")
    if "story" in when and meta.get("today") != (today := on_the_day(key, when["story"])):
        meta["today"] = today  # another day than the images were made for
        render(d, meta)
    items = schedule_get()
    for kind, at in when.items():
        _madrid(at)  # a malformed time fails here, not on GitHub
        if kind in meta.get("published", {}):
            raise SystemExit(f"{kind} ya publicado: {meta['published'][kind].get('permalink')}")
        same = lambda i: i["key"] == key and i["kind"] == kind and not i.get("done")
        held = any(i.get("paused") for i in items if same(i))  # edited while paused: still paused
        items = [i for i in items if not same(i)]
        items.append({"key": key, "kind": kind, "at": at, "title": meta["band"], "params": _params(meta, kind, d, key),
                      **({"paused": True} if held else {})})
        meta.setdefault("scheduled", {})[kind] = at
    schedule_put(items)
    (d / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1))
    return [i for i in items if not i.get("done")]


def cancel(key: str, kinds: tuple[str, ...] = ("post", "story")) -> list[dict]:
    """What is still pending for that show, off the list."""
    items = schedule_get()
    keep = [i for i in items if i.get("done") or i.get("dropped") or not (i["key"] == key and i["kind"] in kinds)]
    schedule_put(keep)
    d = DIR / slug(key)
    if (d / "meta.json").exists():
        meta = json.loads((d / "meta.json").read_text())
        for k in kinds:
            meta.get("scheduled", {}).pop(k, None)
        (d / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1))
    return [i for i in keep if not i.get("done")]


def _now():
    from datetime import datetime
    from zoneinfo import ZoneInfo
    return datetime.now(ZoneInfo("Europe/Madrid"))


def pause(key: str, kind: str) -> None:
    """Kept on the list but not published until `resume` (owner, 2026-12-25: a show that may have been cancelled)."""
    items = schedule_get()
    for i in items:
        if i["key"] == key and i["kind"] == kind and not i.get("done") and not i.get("dropped"):
            i["paused"] = True
            i.pop("told", None)
    schedule_put(items)


def resume(key: str, kind: str, now=None) -> None:
    """Goes out at its hour again; when that hour has gone by, with the next hourly run, if the show isn't over."""
    now = now or _now()
    late = False
    items = schedule_get()
    for i in items:
        if i["key"] == key and i["kind"] == kind and i.get("paused") and not i.get("done"):
            if key[:10] < f"{now:%Y-%m-%d}":
                raise SystemExit("ese concierto ya ha pasado")
            i.pop("paused"), i.pop("told", None)
            late = _madrid(i["at"]) <= now
            if late:
                i["at"] = f"{now:%Y-%m-%d %H:%M}"
    schedule_put(items)
    if late and kind == "story" and (DIR / slug(key) / "meta.json").exists():
        schedule(key, {kind: f"{now:%Y-%m-%d %H:%M}"})  # another day: with or without «¡Hoy!»


def _save_due(touched: list[dict], before: list[dict]) -> None:
    """What `due` did, written over the list as it is now: publishing takes a while, and a story paused or edited on the
    owner's page meanwhile must stay so."""
    try:
        items = schedule_get()
    except RuntimeError:  # the list as it was read: not saving would publish the same again within the hour
        items = before
    for t in touched:
        now = next((i for i in items if i["key"] == t["key"] and i["kind"] == t["kind"] and not i.get("done")), None)
        if now is None:
            if t.get("done"):
                items.append(t)
        elif t.get("done"):
            now.update({k: t[k] for k in ("done", "at", "params")})
            now.pop("paused", None)
        else:
            now.update({k: t[k] for k in ("dropped", "error", "told") if k in t})
    schedule_put(items)


def due(now=None, notify=None) -> int:
    """What is due, published (on GitHub, every hour). A failure is told once and tried again for LATE_HOURS."""
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo
    if notify is None:
        from .telegram import notify
    now = now or datetime.now(ZoneInfo("Europe/Madrid"))
    n, touched, items = 0, [], schedule_get()
    before = json.loads(json.dumps(items))
    for i in items:
        if i.get("done") or i.get("dropped") or _madrid(i["at"]) > now:
            continue
        what = "la publicación" if i["kind"] == "post" else "la story"
        if i.get("paused"):
            if not i.get("told"):
                i["told"] = True
                touched.append(i)
                notify(f"⏸️ Era la hora de {what} de {i['title']}, pero está en pausa: no la publico. "
                       "Si al final se hace, dale a «Reanudar» en la página de Instagram.")
            continue
        touched.append(i)
        if now - _madrid(i["at"]) > timedelta(hours=LATE_HOURS):
            i["dropped"] = now.isoformat(timespec="minutes")
            notify(f"⚠️ No he podido publicar {what} de {i['title']} a su hora ({i['at']}); ya no la publico.")
            continue
        try:
            r = _publish_one(i["params"])
        except (SystemExit, Exception) as e:  # noqa: BLE001 - told to the owner, tried again next hour
            if not i.get("error"):
                notify(f"⚠️ Instagram no ha aceptado {what} de {i['title']}: {e}. Lo intento cada hora.")
            i["error"] = str(e)[:300]
            continue
        i["done"] = r.get("permalink") or "ok"
        n += 1
        notify(f"📸 Publicada {what} de {i['title']}\n{i['done']}{_refused_text(r)}")
    if touched:
        _save_due(touched, before)
    return n
