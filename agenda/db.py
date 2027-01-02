"""SQLite storage: accounts (the directory), posts and events."""
from __future__ import annotations

import datetime as dt
import json
import re
import sqlite3
import time
from functools import lru_cache

from .config import DATA, DB_PATH, ROOT

SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
    username TEXT PRIMARY KEY,
    full_name TEXT, bio TEXT, followers INTEGER, external_url TEXT,
    status TEXT NOT NULL DEFAULT 'pending',   -- pending | ok | private | missing | error
    source TEXT,                              -- seed | web | mention
    discovered_from TEXT,
    mentions INTEGER NOT NULL DEFAULT 0,      -- times mentioned by relevant accounts
    last_fetched REAL, last_post REAL,
    -- classification (LLM)
    kind TEXT,          -- promoter | venue | collective | festival | band | artist | media | label | shop | other
    country TEXT, province TEXT, city TEXT,
    genres TEXT,        -- JSON list of STYLES keys
    fit INTEGER,        -- 0 irrelevant/mainstream, 1 borderline, 2 relevant, 3 core scene
    classified_at REAL, note TEXT
);
CREATE TABLE IF NOT EXISTS posts (
    shortcode TEXT PRIMARY KEY,
    username TEXT NOT NULL, taken_at REAL, caption TEXT, alt TEXT, image_url TEXT,
    mentions TEXT,       -- JSON list
    extracted INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS events (
    key TEXT PRIMARY KEY,         -- date|venue|headliner, normalised
    date TEXT NOT NULL, time TEXT,
    title TEXT, artists TEXT,     -- JSON list
    venue TEXT, city TEXT, province TEXT,
    genres TEXT, price TEXT, fit INTEGER,
    description TEXT, image_url TEXT,
    sources TEXT,                 -- JSON list of {type, url, account}
    updated_at REAL
);
CREATE TABLE IF NOT EXISTS venues (
    province TEXT NOT NULL, name TEXT NOT NULL, city TEXT, cc_slug TEXT, ig TEXT,
    PRIMARY KEY (province, name)
);
CREATE TABLE IF NOT EXISTS moved (  -- a show joined to another or moved to another day: its page leads to the one left
    key TEXT PRIMARY KEY, to_key TEXT, at TEXT);
CREATE TABLE IF NOT EXISTS hand_posters (  -- the poster the owner chose for a show: never replaced
    key TEXT PRIMARY KEY, image_url TEXT NOT NULL, at REAL
);
CREATE INDEX IF NOT EXISTS posts_user ON posts(username);
CREATE INDEX IF NOT EXISTS events_date ON events(date);
"""


# The organisers Instagram is read for. A promoter often works all over the country and names no town (owner, 2026-12-27:
# Toxic Waste, Skullswar: "aun así queremos leerlas"): one whose country isn't known is read too (shows abroad are skipped).
READ_ORGANISER = ("(fit>=2 AND (country='ES' AND kind IN ('promoter','venue','collective','festival','media')"
                  " OR kind='promoter' AND COALESCE(country,'')=''))")

# A venue whose own Instagram was judged off-scene (tributes, pop, cocktails) but that hosts scene shows: read and
# extracted like the scene's (owner, 2026-12-18: Kraanium at The Time, El Ejido, fit 0 for its tribute nights, missed).
SCENE_HOST = ("(a.kind='venue' AND a.org_id IN (SELECT oe.org_id FROM org_events oe JOIN events e ON e.key=oe.event_key"
              " WHERE oe.role='venue' AND e.fit>=2 AND e.date>=date('now', '-180 days')"
              # and the rooms in the directory by their shows (`orgs.by_its_shows`, 2027-01-01)
              " UNION SELECT id FROM orgs WHERE kind='venue' AND fit>=2))")


HELD_TOO_LONG = 60  # seconds


def watch(con: sqlite3.Connection, log=None) -> None:
    """Say when this connection keeps a write open long (it holds the line: the other lane's writes wait for it), so
    the step that does it can commit sooner. Only told, never cut."""
    import sys
    import threading
    opened = [0.0]

    def trace(sql: str) -> None:
        word = sql.lstrip()[:8].upper()
        if word.startswith("BEGIN"):
            opened[0] = time.time()
        elif word.startswith(("COMMIT", "ROLLBACK")) and opened[0]:
            held, opened[0] = time.time() - opened[0], 0.0
            if held > HELD_TOO_LONG:
                (log or (lambda m: print(m, file=sys.stderr)))(
                    f"  ! base de datos: escritura abierta {held:.0f} s ({threading.current_thread().name})")
    con.set_trace_callback(trace)


def connect(timeout: float = 600) -> sqlite3.Connection:
    DATA.mkdir(parents=True, exist_ok=True)
    # writers wait in line for SQLite's lock: the daily run's two lanes, the threads of a step (venues.crawl)
    con = sqlite3.connect(DB_PATH, timeout=timeout)
    con.execute("PRAGMA journal_mode=WAL")
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    cols = {r[1] for r in con.execute("PRAGMA table_info(accounts)")}
    # guess/priority: triage before fetching; claimed: a process is fetching it (see discover.next_pending)
    for col, typ in (("guess", "TEXT"), ("priority", "INTEGER"), ("claimed", "REAL"), ("org_id", "INTEGER"),
                     ("fb_page", "TEXT"), ("doubt", "TEXT"),  # doubt: what the classification wasn't sure of (review.org_doubts)
                     ("pro", "INTEGER")):  # pro: Meta's API read it (1) or not (0)  # Facebook page linked: a professional account ('' none, NULL not read yet)
        if col not in cols:
            con.execute(f"ALTER TABLE accounts ADD COLUMN {col} {typ}")
    # tags: subgenres Claude named (see subgenres.py); seo_pages: which generated pages are indexed
    # born, born_by: the day a show came in and what brought it (metrics.py); posts.via: api | anon (ig.py)
    # born_at: the moment, UTC, ISO (follow.py sends what came in since its last send, right after the daily run)
    for table, col in (("events", "tags"), ("events", "born"), ("events", "born_by"), ("posts", "via"), ("events", "born_at")):
        if col not in {r[1] for r in con.execute(f"PRAGMA table_info({table})")}:
            con.execute(f"ALTER TABLE {table} ADD COLUMN {col} TEXT")
    con.execute("CREATE TABLE IF NOT EXISTS seo_pages (path TEXT PRIMARY KEY, kind TEXT, indexed INTEGER,"
                " first REAL, changed REAL)")
    return con


def add_account(con, username: str, source: str, discovered_from: str | None = None) -> bool:
    """Insert a pending account; returns True if it is new."""
    username = username.lower().strip().lstrip("@")
    cur = con.execute(
        "INSERT OR IGNORE INTO accounts(username, source, discovered_from) VALUES (?,?,?)",
        (username, source, discovered_from))
    return cur.rowcount > 0


# A room that one site calls by another place's name: Salamandra's website gives every concert at Sala Moon as
# 'Committee', the nightclub in the same building (owner, 2026-12-27; the four ticket shops say Moon)
VENUE_ALIAS = {("committee", "Valencia"): "Sala Moon", ("sala committee", "Valencia"): "Sala Moon",
               # by its own name, not its account's (owner, 2026-12-28: "realmente se llama RocknRolla")
               **{(v, "Granada"): "RocknRolla" for v in ("rocknrollagranada", "rocknrolla", "rocknrolla underground club")},
               ("mala vida r'n'r bar", "Granada"): "Mala Vida", ("mala vida r'n'r bar gr", "Granada"): "Mala Vida",
               ("salatren", "Granada"): "Sala El Tren", ("sala tren", "Granada"): "Sala El Tren",
               ("sala premier granada", "Granada"): "Sala Premier",
               # aretoa = hall: Errenteria's cultural centre, as Oarsomusika writes it both ways (2027-01-01)
               ("niessen aretoa", "Gipuzkoa"): "Niessen Kulturgunea",
               # a slip of the account that announced a show there (owner, 2027-01-01)
               ("sala revi vizzio", "Madrid"): "Sala Vizzio"}


def venue_name(venue: str | None, province: str | None) -> str | None:
    return VENUE_ALIAS.get(((venue or "").strip().lower(), province), venue)


SOCIAL = re.compile(r"^(?:csoa|csa|cso|csc|ccs|cs|ateneo|espacio|centrosocial(?:okupado|autogestionado)?)(?=[a-z0-9]{3})")


def _venue_bag(v: str | None) -> list[str]:
    # 'Taberna J&J' (union25) = 'JJ Taberna' (owner, 2026-12-14): letters joined by '&' are one word
    v = re.sub(r"\b(\w)\s*&\s*(?=\w\b)", r"\1", _plain((v or "").lower()))
    words = sorted(re.findall(r"[a-z0-9]+", v))
    # 'La Carpa de Poble Espanyol' = 'La Carpa del Poble Espanyol' (2026-12-17). Not the articles: 'La del Movistar
    # Arena' is another room than 'Movistar Arena'.
    # 'Tablao Torero' = 'Tablao Flamenco Torero' (owner, 2026-12-19): what a tablao is, not its name
    return [w for w in words if w not in {"de", "del", "flamenco"}] or words


def same_venue(a, b) -> bool:
    """'Rocknrolla' ↔ 'Rocknrollagranada' (Granada), 'Sala El Sol' ↔ 'El Sol Madrid': same name once
    the city/province is removed, or one name starting the other (5+ letters). Same province if known."""
    from .cc import norm
    g = lambda r, k: r[k] if k in r.keys() else None  # dicts (new events) and sqlite rows
    a = {k: g(a, k) for k in ("venue", "city", "province")}
    b = {k: g(b, k) for k in ("venue", "city", "province")}
    if a["province"] and b["province"] and a["province"] != b["province"]:
        return False
    x, y = norm(a["venue"]), norm(b["venue"])
    if not x or not y:
        return False
    # 'Taberna JJ' ↔ 'JJ Taberna' (owner, 2026-12-11): the same words in another order
    if _venue_bag(a["venue"]) == _venue_bag(b["venue"]) and len(_venue_bag(a["venue"])) >= 2:
        return True
    # 'CSC La Nave' ↔ 'La Nave' (owner, 2026-12-08): a social centre's prefix is not its name
    x, y = (SOCIAL.sub("", v) or v for v in (x, y))
    if x[:20] == y[:20]:
        return True
    for place in {norm(a["city"]), norm(a["province"]), norm(b["city"]), norm(b["province"])} - {""}:
        x, y = (x.replace(place, "") or x), (y.replace(place, "") or y)
    return x == y or (min(len(x), len(y)) >= 5 and (x.startswith(y) or y.startswith(x)))


COMMON = {"sala", "live", "club", "band", "banda", "trio", "quartet", "cuarteto", "quinteto", "presenta",
          "concierto", "conciertos", "tributo", "tribute", "gira", "tour", "fest", "festival", "friends",
          "noche", "night", "session", "sesion", "musica", "special", "guest", "guests", "invitados", "plays",
          "entrada", "gratis", "ciclo", "jazz", "rock", "punk", "metal", "concert", "fiesta", "party"}
FEST = re.compile(r"(?<!mani)fest\b|festival", re.I)  # 'Estado Metal Fest', 'Alhambra Deathfest Vol I'
NO_PLACE = {"variaslocalidades", "variasubicaciones", "online", "porconfirmar", "tba"}
STOP_PERF = {"varios", "variosartistas", "invitados", "invitadosorpresa", "artistasinvitados", "sorpresa",
             "porconfirmar", "djset", "djsresidentes", "residentes", "jamsession", "openmic", "microabierto",
             "candlelight", "thejazzroom"}  # series under one name at many places


def _words(r) -> set[str]:
    import unicodedata
    g = lambda k: r[k] if k in r.keys() else None
    arts = g("artists")
    arts = " ".join(json.loads(arts) if isinstance(arts, str) else (arts or []))
    t = unicodedata.normalize("NFKD", f"{g('title') or ''} {arts}".lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    # A festival listed by its name only ('Estado Metal Fest', artists = the name): no band names to
    # compare, so it is name-less (it joins the bill at its venue if styles and times agree).
    names = json.loads(g("artists")) if isinstance(g("artists"), str) else (g("artists") or [])
    # 'Buio Omega Fest: A Night of Gore' (union25, 2026-12-12) gives the whole title as its one artist.
    heads = {_key((g("title") or "").split(":")[0]), _key(g("title"))}
    if FEST.search(g("title") or "") and all(_key(a) in heads for a in names):
        return set()
    words = {w for w in re.findall(r"[a-z0-9]{4,}", t)} - COMMON
    if not words:  # 'Jon Doe' has no word of 4+ letters but is a name (owner, 2026-12-10): the whole name counts
        words = {k for k in (_key(x) for x in [*names, g("title") or ""]) if len(k) >= 4} - COMMON
    return words


# The same few thousand names are compared hundreds of thousands of times (`dedupe_events` was over half of a build; owner,
# 2026-12-24: publishing took too long): what each becomes is remembered.
@lru_cache(maxsize=100_000)
def _key(s: str | None) -> str:
    return re.sub(r"[^a-z0-9]", "", _plain((s or "").replace("æ", "ae").replace("Æ", "AE").replace("ø", "o")))


BILL = re.compile(r"\s+\+\s+")
ART = re.compile(r"^(?:l'|(?:the|los|las|les|la|el|le|els|lo)\s+)", re.I)


def split_bill(arts) -> list[str]:
    """'Llamando a Julia + Primo Primo' as one artist (some listings) → two."""
    return [p.strip() for a in (arts or []) for p in BILL.split(a or "") if p.strip()]


# The night's, party's or cycle's name given as a performer next to the real ones (owner, 2026-12-11:
# 'Pull Up Crew' at Inferno, Jaén, the night's name, shown as a band beside its line-up)
NIGHT = re.compile(r"^(?:noche|fiesta|especial|ciclo)\b|\b(?:party|weekend|fiesta(?: de)? presentaci[oó]n)$"
                   r"|^jam session$", re.I)


# A jam is an event, not a band (owner, 2026-12-20: "Cremita Jam no es un grupo, es un evento recurrente en Granada";
# Mini Jam, Salsa Jam, Jam Funk had band pages): the word 'jam' on its own, not Pearl Jam or The Jam, nor 'X Jam Trio'.
JAM = re.compile(r"(?:^|\s)jam(?:\s|$)", re.I)
JAM_BAND = re.compile(r"^(?:the|pearl)\s+jam$|\b(?:trio|tr[ií]o|quartet|cuarteto|quintet|quinteto|band|banda)$", re.I)


def is_jam(a: str) -> bool:
    return bool(JAM.search(a.strip())) and not JAM_BAND.search(a.strip())


# What the event is, given as who plays (owner, 2026-12-16: 'Concierto benéfico' at Apolo, 'Espectáculo Flamenco' at
# Café Berlín). Whole names only: 'Gala' and 'JAM' alone may be somebody.
GENERIC = re.compile(
    r"^(?:(?:gran )?(?:concierto|concert)(?: (?:tradicional|ben[eé]fico?|solidari[oa]?|especial|extraordinari[oa]?))?"
    r"(?: (?:de |d['’])(?:navidad|nadal|año nuevo|any nou|reyes|reis|fin de año|bandas sonoras))?"
    r"|espect[aá]cul[oe] flamenc[oa]?|(?:gran )?fiesta de (?:nochevieja|fin de año|año nuevo)"
    r"|jam (?:session|funk|jazz|blues|flamenca|session jazz))$", re.I)


# A festival's day, union25's headline given as a performer (owner, 2026-12-15)
DAY_OF = re.compile(r"\((?:d[ií]a|day|jornada)\s*\d|\b\d/\d\)", re.I)


def tidy_title(title: str | None, artists) -> str | None:
    """'Starlite Festival Billboard Nº1Abraham Mateo + Álvaro de Luna: Abraham Mateo + Álvaro de Luna + …' (two
    glued lines of conciertos.club) → 'Starlite Festival Billboard Nº1: Abraham Mateo + …'; 'Drugos (Inverfest):
    Drugos' → 'Inverfest: Drugos'. The name before the colon must not repeat the bill (owner, 2026-12-15)."""
    head, sep, bill = (title or "").partition(": ")
    if not sep or not bill:
        return title
    names = sorted({_plain(a) for a in artists if len(_plain(a)) >= 3 and _plain(a) in _plain(bill)}, key=len, reverse=True)
    p = _plain(head)
    if len(p) != len(head) or not names:
        return title

    def only_names(s: str) -> bool:
        for n in names:
            s = s.replace(n, " ")
        return not re.sub(r"\b(?:y|and|e|i)\b|[^a-z0-9]", "", s)
    m = re.fullmatch(r"(.+?)\s*[\[(]([^\[\]()]{3,})[\])]", head)
    if m and only_names(p[:len(m[1])]):
        return f"{m[2].strip()}: {bill}"
    for i in sorted(p.find(n) for n in names if p.find(n) > 3):
        if only_names(p[i:]):
            start = re.sub(r"(?:\s+(?:y|i|e|x|and|con|with|presenta|presenta a)|[\s.:+&–-])+$", "", head[:i])
            return f"{start}: {bill}" if len(start) > 3 and start.count("(") == start.count(")") else title
    return title


# Notes about our own work, not for readers: where the text came from, what it lacked, how it was rated
# (owner, 2026-12-15: "Fiesta de club, no de escena").
_SRC = r"(?:listado|cartel|publicaci[oó]n|bio|post|anuncio|t[ií]tulo|calendario|fuente|caption)"
NOTE_CLAUSE = re.compile(
    rf",?\s*seg[uú]n (?:el|la|su|una?) {_SRC}\b(?: (?:del|de|de la)\b [^.;,()]*)?"
    r"|,\s*(?:pero )?sin [^.;,]*\b(?:indicad|especificad|confirmad)[oa]s?\b[^.;,]*"
    # a directory note's doubts about where the place is ("sede en Poble Espanyol, verificar provincia"; owner, 2026-12-17)
    r"|[.;,]?\s*(?:verificar|comprobar|confirmar) (?:la )?(?:provincia|ciudad|ubicaci[oó]n|sede|localidad)\b[^.;,]*"
    r"|[.;,]?\s*\b(?:ubicaci[oó]n|sede|provincia|ciudad|localidad) (?:no|por|pendiente|sin|a)\b[^.;,]*"
    r"\b(?:verifica|confirma|indica|identifica|especifica)\w*[^.;,]*"
    r"|[.;,]\s*(?:programaci[oó]n|identidad)[^.;,]* poco clara"  # our doubt, now on the venues' pages (2026-12-28)
    r"|\s*\(sala sin especificar\)|,\s*estilo a confirmar[^.;]*", re.I)
NOTE = re.compile(
    rf"\bno de (?:la )?escena\b|\bformato (?:de fiesta )?(?:comercial|generalista)|p[uú]blico generalista"
    rf"|^(?:pop|rock|pop[- ]rock)\S* (?:comercial|generalista)\b|\b(?:el|en el|del) listado\b|\b(?:en|consultar) la fuente\b"
    rf"|\best[aá] en el cartel\b|^sin [^.]*\b(?:indicad|especificad)[oa]s?\b|\bno se (?:indica|especifica|menciona)"
    rf"|\bestilo a confirmar|\bindicad[oa]s en (?:la|el) {_SRC}|^a[nñ]adid[oa] por (?:el|la)\b"
    rf"|^(?:año|fecha|hora|ciudad|estilo) (?:inferid|deducid)[oa]\b", re.I)

# That a show has tickets on sale, or which shop has them: any paid show does, and the button takes there (owner, 2026-12-30:
# "no aporta nada y suena mucho a ai slop"). What does tell something stays: free, sold out, the last ones, a price, what it includes.
_SALE = (r"(?:ya |a[uú]n |las |pr[oó]ximamente |anticipadas? |generales? |numeradas? |online )*(?:a la venta|disponibles?|en venta|vuelan|en|a trav[eé]s de|por|desde|v[ií]a)\b"
         r"(?:[^.;,()]|\.(?=\w))*")
SALE_TELLS = re.compile(r"grat|libre|agotad|sold ?out|[uú]ltim|€|euros?\b|incluy|invitaci|soci[oa]s|mensaje|reducid|descuento|devol"
                        r"|v[aá]lid|menores|niñ|puerta|taquilla|aforo", re.I)
SALE_CLAUSE = re.compile(rf"(?:[,;]\s*(?:y |con )?|\s+(?:y|con) )(?:las )?(?:entradas?|tickets?|venta de entradas) {_SALE}(?=[.;,]|$)", re.I)
SALE = re.compile(rf"^(?:las )?(?:entradas?|tickets?|venta (?:de entradas|general|anticipada)) {_SALE}[.;,]?$", re.I)


def _sale(m) -> str:
    return m.group(0) if SALE_TELLS.search(m.group(0)) else ""


def _categories() -> set[str]:
    """conciertos.club's categories, stored as the description until 2026-12-16 ("Pop-rock/Indie": a genre, not a text)."""
    from .config import CC_STYLE
    return {*CC_STYLE, "Danza/Ballet", "Otros", "World Music/Música Étnica", "Pop electrónico", "Electrónica/Dance", "Varios"}


def reader_text(text: str | None) -> str | None:
    """A description without our working notes; None if nothing else was there."""
    if not text:
        return text
    if text.strip() in _categories():
        return None
    t = SALE_CLAUSE.sub(_sale, NOTE_CLAUSE.sub("", text))
    parts = re.split(r"(?<=[.;])\s+", t)
    keep = [x for x in parts if not NOTE.search(x) and not (SALE.match(x) and not SALE_TELLS.search(x))]
    if t == text and len(keep) == len(parts):
        return text
    out = " ".join(keep).strip().rstrip(";,")
    return (out if not out or out[-1] in ".!?»" else out + ".") or None


def merge_styles(con) -> int:
    """Stored styles that went into another one (config.MERGED_STYLES): hardcore and emo are punk since
    2026-12-16 (owner).
    A show keeps the old name as a subgenre, so it is still shown and found by it."""
    from .config import MERGED_STYLES
    n, tables = 0, {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    for old, new in MERGED_STYLES.items():
        for table, col in (("events", "genres"), ("accounts", "genres"), ("orgs", "genres"), ("bill_styles", "styles"),
                           ("band_styles", "styles")):
            if table not in tables:
                continue
            for r in con.execute(f"SELECT rowid AS id, * FROM {table} WHERE {col} LIKE ?", (f'%"{old}"%',)).fetchall():
                got = list(dict.fromkeys(new if g == old else g for g in json.loads(r[col])))
                con.execute(f"UPDATE {table} SET {col}=? WHERE rowid=?", (json.dumps(got), r["id"]))
                if table == "events":
                    tags = json.loads(r["tags"] or "[]")
                    if not any(old in t for t in tags):
                        con.execute("UPDATE events SET tags=? WHERE rowid=?",
                                    (json.dumps(tags + [old], ensure_ascii=False), r["id"]))
                n += 1
    con.commit()
    return n


def clean_stored(con) -> int:
    """Descriptions stored before `reader_text` or by a prompt that ignored the rule; directory notes too."""
    n = 0
    for table, col, idc in (("events", "description", "key"), ("orgs", "note", "id"), ("accounts", "note", "username")):
        cols = {r[1] for r in con.execute(f"PRAGMA table_info({table})")}
        if col not in cols:
            continue
        for k, t in con.execute(f"SELECT {idc}, {col} FROM {table} WHERE {col} IS NOT NULL").fetchall():
            if (new := reader_text(t)) != t:
                con.execute(f"UPDATE {table} SET {col}=? WHERE {idc}=?", (new, k))
                n += 1
    con.commit()
    return n


def event_name(title: str | None, artists) -> tuple[str | None, list[str]]:
    """Performers without the event's own name, and the title with that name in front ('Noche Punk:
    Alberta + Recreo'). A performer 'Ciclo X: A, B' is the cycle's name and its bill; a performer that
    reads as a night's name ('Noche …', '… Party', 'Aupa Lumbreiras Fiesta Presentación') goes when
    others are named. Names like 'Pull Up Crew' can't be told from a band: the extraction rules cover them."""
    arts = split_bill(artists)
    name, out = None, []
    dj = lambda a: re.sub(r"^dj", "", _key(a))  # 'DJ Mata' = 'Mata'
    for a in arts:
        head, sep, tail = a.partition(": ")
        names = [x.strip(" .…") for x in re.split(r",\s*|\s+\+\s+", tail) if x.strip(" .…")] if sep else []
        others = {dj(x) for x in arts if x != a}
        # a list after the colon, or names the bill already has; not 'Wicked: El Musical'
        if head.strip() and (len(names) > 1 or (names and all(dj(x) in others for x in names))):
            name = name or head.strip()
            out += names
        else:
            out.append(a)
    if len(out) > 2:  # 'Descubre la escena de tu Ciudad (Día 2/2)'; '60 ANIVERSARIO - MOCEDADES Y LOS PANCHOS'
        whole = lambda a: sum(len(_key(x)) >= 5 and _key(x) in _key(a) for x in out if x != a) >= 2
        day = [a for a in out if DAY_OF.search(a)]
        keep = [a for a in out if a not in day and not whole(a)]
        if keep and len(keep) < len(out):
            name = name or (day[0].strip() if day else None)
            title = title if name else " + ".join(keep)
            out = keep
    if len(out) > 1:
        night = lambda a: NIGHT.search(a.strip()) or GENERIC.match(a.strip()) or is_jam(a)
        keep = [a for a in out if not night(a)]
        if keep and len(keep) < len(out):
            name = name or next(a for a in out if night(a))
            out = keep
        # 'Escuela ESMUVA' + 'ESMUVA': a school once (owner, 2026-12-16)
        schools = {re.sub(r"^(?:escuela|escola)", "", _key(a)) for a in out if re.match(r"escuela |escola ", a, re.I)}
        out = [a for a in out if _key(a) not in schools]
    elif out and (GENERIC.match(out[0].strip()) or is_jam(out[0])):  # nobody named
        return title or out[0], []
    seen, uniq = set(), []
    for a in out:
        if dj(a) and dj(a) not in seen:
            seen.add(dj(a))
            uniq.append(a)
    if uniq == arts or not uniq:
        return title, arts
    if not name and _key(title) == _key("".join(arts)):  # the title was the bill: without who went
        title = " + ".join(uniq)
    return (f"{name}: {' + '.join(uniq)}" if name else title), uniq


def shown_name(a: str) -> str:
    """An Instagram handle as a name, for readers ('uni.bertsolariak' → 'Uni Bertsolariak'; owner, 2026-12-16).
    Only those whose dots and underscores separate words. Stored as it came: `_fuller_bill` prefers real names."""
    if not re.fullmatch(r"@?[a-z0-9._]+", a) or not re.search(r"[._]", a):
        return a
    words = [w for w in re.split(r"[._]+", a.lstrip("@")) if w]
    if not words or any(len(w) < 2 or not w.isalpha() for w in words) or words[-1] in ("wav", "exe"):
        return a
    return " ".join("DJ" if w == "dj" else "DJs" if w == "djs" else w.capitalize() for w in words)


def shown_row(r) -> dict:
    """An event's row with its performers' handles as names, in the title too."""
    out = dict(r)
    arts = json.loads(out["artists"] or "[]")
    for a in arts:
        if (n := shown_name(a)) != a and out["title"]:
            out["title"] = out["title"].replace(a, n)
    out["artists"] = json.dumps([shown_name(a) for a in arts], ensure_ascii=False)
    return out


# 'Hercules & Love Affair' = 'Hercules and Love Affair' (owner, 2026-12-15)
AND = re.compile(r"\s+(?:&|and|y|e|i|und|et|eta)\s+", re.I)


@lru_cache(maxsize=100_000)
def _pkey(name: str) -> str:
    """A performer's key without a leading article: 'Les Testarudes' = 'Testarudes' (owner, 2026-12-08),
    'Los Saxos del Averno' = 'Saxos de la Verno'."""
    k = _key(AND.sub(" ", ART.sub("", name)))
    return k if len(k) >= 4 else _key(name)


def _performers(r) -> frozenset[str]:
    arts = r["artists"] if "artists" in r.keys() else None
    return _bill_keys(arts if isinstance(arts, str) else json.dumps(arts or []))


@lru_cache(maxsize=100_000)
def _bill_keys(arts: str) -> frozenset[str]:
    return frozenset(k for a in split_bill(json.loads(arts)) if len(k := _pkey(a)) >= 4 and k not in COMMON and k not in STOP_PERF)


def _shared(pa: set[str], pb: set[str]) -> int:
    """Performers in common: same name once spaces, accents and signs go ('De La Cueva' = 'Delacueva',
    'Fabulæ Dramatis' = 'Fabulae Dramatis'), or one starting the other ('Potato' ↔ 'Potatobanda')."""
    return sum(any(x == y or (min(len(x), len(y)) >= 5 and (x.startswith(y) or y.startswith(x))) for y in pb)
               for x in pa)


def _no_place(r) -> bool:
    """No usable venue: none, 'Varias localidades', or a festival's name given as its venue."""
    g = lambda k: r[k] if k in r.keys() else None
    v = _key(g("venue"))
    return not v or v in NO_PLACE or bool(FEST.search(g("venue") or "")) or v in _key(g("title"))


# Which edition a festival is on: '25° Skulls of Metal', 'Skulls of Metal XXV' (owner, 2026-12-26). One letter alone is left: 'X', 'V'
EDITION = re.compile(r"\b(?=[XVI]{2,}\b)X{0,3}(?:IX|IV|V?I{0,3})\b|\b\d{1,2}\s?[°ºª]")


def _fest_name(r) -> str:
    g = lambda k: r[k] if k in r.keys() else None
    head = EDITION.sub(" ", re.split(r"[:(·|]", g("title") or "")[0])
    return re.sub(r"\d+|festival|fest|edicion|vol[a-z]*|parte?|part", "", _key(head))


def same_festival(a, b) -> bool:
    """The same festival the same day under two names ('Bad Enemies Fest 2027' with no venue, 'Bad Enemies
    Part II' at Sala Riff; 'Z! Live 2027', 'Z! Live Rock Fest 2027 (K-ØS)'): one name starts the other once
    years, 'fest', 'vol.' go, one of them is a festival, and a venue is missing or the same. The town may be in one name
    only: 'Tesayrometalfest: Discerptus + …' and 'TesayRo Málaga Metal Fest' (owner, 2026-12-26)."""
    g = lambda r, k: r[k] if k in r.keys() else None
    pa, pb = g(a, "province"), g(b, "province")
    if (pa and pb and pa != pb) or (not pa and not pb and _key(g(a, "city")) != _key(g(b, "city"))):
        return False
    # both numbered is as good as the word 'fest': two confirmations of 'Skulls of Metal' were two shows (owner, 2026-12-26)
    if not any(FEST.search(f"{g(r, 'title') or ''} {g(r, 'venue') or ''}") for r in (a, b)) and not all(
            EDITION.search(re.split(r"[:(·|]", g(r, "title") or "")[0]) for r in (a, b)):
        return False
    x, y = _fest_name(a), _fest_name(b)
    if min(len(x), len(y)) < 5 or not (x.startswith(y) or y.startswith(x)):
        for place in {_town(a), _town(b), _key(pa), _key(pb)} - {""}:
            x, y = x.replace(place, ""), y.replace(place, "")
        if x != y or len(x) < 8:  # 'Málaga Metal Fest' without its town is any metal festival
            return False
    return _no_place(a) or _no_place(b) or same_venue(a, b)


def _fest_head(r) -> str:
    """The name before the colon, without article, year nor edition: 'El Festivalino', 'Festivalino 2027' → 'festivalino'."""
    return _head((r["title"] if "title" in r.keys() else None) or "")


@lru_cache(maxsize=100_000)
def _head(title: str) -> str:
    head = EDITION.sub(" ", re.split(r"[:(·|]", title)[0])
    return _key(ART.sub("", re.sub(r"\b20\d\d\b|!", " ", head).strip()))


def same_named_festival(a, b) -> bool:
    """One festival, whatever its name is made of (owner, 2027-01-02: Valparock was four shows, one per band; Festivalino,
    Viña Rock, Leyendas del Rock two a day: `same_festival` only knew those called 'fest'). The same day and town, and
    either the very same name, one of them without a place of its own ('Valparock: Preso' at 'Valparock'); or a band whose
    venue is the festival's name ('Trastienda RC' at 'Viña Rock'), when the other is the whole festival: its bill or its bare
    name, not one act of a cycle around town ('Festival Santas Pascuas: Rodrigo Cuevas' at the Baluarte)."""
    g = lambda r, k: r[k] if k in r.keys() else None
    if not g(a, "province") or g(a, "province") != g(b, "province") or _town(a) != _town(b) or not _town(a):
        return False
    if bool(g(a, "fit")) != bool(g(b, "fit")) and None not in (g(a, "fit"), g(b, "fit")):
        return False  # a tribute of the same festival stays hidden, apart from its bill
    x, y = _fest_head(a), _fest_head(b)
    spot = lambda r: _key(ART.sub("", re.sub(r"\b20\d\d\b", " ", g(r, "venue") or "").strip()))

    def placeless(r, name):
        v = spot(r)
        return not v or v in NO_PLACE or v == name or v in (_town(r), _town(r) + _key(g(r, "province")))
    if x == y and len(x) >= 5 and x not in COMMON and not GENERIC.fullmatch(x):
        # an event's name, not a band's: it has a year or a bill after it, in one of the two
        named = any(re.search(r"\b20\d\d\b|:\s", g(r, "title") or "") or FEST.search(g(r, "title") or "") for r in (a, b))
        return named and (placeless(a, x) or placeless(b, y))
    for fest, act, name in ((a, b, x), (b, a, y)):
        acts = _performers(fest) - {_pkey(name), _pkey(g(fest, "title") or "")}
        if len(name) >= 7 and spot(act) == name and len(acts) != 1 and len(acts) != 2:
            return True
    return False


def _town(r) -> str:
    return _key(re.split(r"[-/(]", (r["city"] if "city" in r.keys() else None) or "")[0])


def _near_venue(a, b) -> bool:
    """Same venue spelt otherwise: 'D8 Sorkuntza Faktoria' ↔ 'D8 Sorkunza', 'Func Club' ↔ 'Fun Club',
    a room of a venue ('La Cinc de Apolo' ↔ 'Apolo', 'Auditorio Baluarte' ↔ 'Baluarte')."""
    from difflib import SequenceMatcher
    from .cc import norm
    if same_venue(a, b) or (len(_key(a["venue"] if "venue" in a.keys() else None)) >= 5
                            and _key(a["venue"]) == _key(b["venue"] if "venue" in b.keys() else None)):
        return True  # 'Sala Vol' ↔ 'Salavol'
    x, y = (norm(r["venue"] if "venue" in r.keys() else None) for r in (a, b))
    n = min(len(x), len(y))
    return n >= 5 and (x in y or y in x or (n >= 6 and SequenceMatcher(None, x[:n], y[:n]).ratio() >= 0.85))


def same_lineup(a, b) -> bool:
    """Performers in common, same day, same province (owner, 2026-12-07: Estado Metal Fest three times:
    'Estado Metal Fest: Eshtadur + King Band' with the festival as venue, 'Los Cuervos + Fabulae Dramatis'
    with no venue, and 'Eshtadur + King + Fabulæ Dramatis + Aeon Cult' at Sala Riff). One band in common
    is enough when a venue is missing or is the same; two at different venues (a listing with the wrong
    room or town); one band alone in two named places can be two shows."""
    g = lambda r, k: r[k] if k in r.keys() else None
    A, B = _performers(a), _performers(b)
    n = _shared(A, B)
    if not n:
        return False
    ta, tb = _town(a), _town(b)
    same_town = min(len(ta), len(tb)) >= 5 and (ta.startswith(tb) or tb.startswith(ta))  # 'Castelló' ↔ 'Castelló de la Plana'
    pa, pb = g(a, "province"), g(b, "province")
    if pa and pb and pa != pb:
        # One of the two has the wrong province (owner, 2026-12-08: 'Testarudes' at Castelló, Barcelona;
        # 'Avulsed + …' at Groove, Bizkaia): a band isn't in two provinces the same day. Not for one band
        # alone at two places in different towns, nor two festivals sharing a few bands.
        return same_town or (n >= 2 and n == min(len(A), len(B))) or (
            len(_key(g(a, "venue"))) >= 5 and _key(g(a, "venue")) == _key(g(b, "venue")))
    if not pa and not pb and not same_town:
        return False
    return n >= 2 or _no_place(a) or _no_place(b) or _near_venue(a, b)


def same_bill_in_town(a, b) -> bool:
    """Same headliner in the same town on the same day, whatever the venue: a show moved to another
    room keeps its old venue in some listings (owner, 2026-12-02: Bloodhunter + Death & Legacy, Sala Uni
    per conciertos.club and the promoter, Sala Nazca per Hellpress's older announcement)."""
    from .cc import norm
    g = lambda r, k: r[k] if k in r.keys() else None
    if not g(a, "province") or g(a, "province") != g(b, "province"):
        return False
    if not _town(a) or _town(a) != _town(b):  # 'Bilbao-Bilbo' = 'Bilbao' (owner, 2026-12-15)
        return False
    head = lambda r: (lambda arts: norm(arts[0])[:20] if arts else "")(
        json.loads(g(r, "artists")) if isinstance(g(r, "artists"), str) else (g(r, "artists") or []))
    h = head(a)
    return len(h) >= 4 and h == head(b) and not played_twice(a, b)


def played_twice(a, b) -> bool:
    """One act at two named places the same day, over 3 h apart: two shows, not one that moved (2026-12-17: DJ
    Joaquín at Planta Baja at 16:30 and at Lemon Rock at 22:45, joined by the review)."""
    g = lambda r, k: r[k] if k in r.keys() else None
    if not g(a, "venue") or not g(b, "venue") or same_venue(a, b) or _near_venue(a, b):
        return False
    if not all(re.match(r"\d\d:\d\d", g(r, "time") or "") for r in (a, b)):
        return False
    ta, tb = (int(g(r, "time")[:2]) * 60 + int(g(r, "time")[3:5]) for r in (a, b))
    return min(abs(ta - tb), 1440 - abs(ta - tb)) > 180


def own_pages(a, b) -> bool:
    """Two pages of one website, their times over 90 min apart: two shows, whatever word their titles share (2026-12-20:
    Tempo Audiophile Club's 'La Coctelera: Luca Bernascone - Sala Lounge' at 17:30 and 'Roberto Tempo & Fabio
    Hurtado (Sala Lounge)' at 23:00; Marula's concert 'Papa Orbe & Salsa Boogaloo Syndicate' at 22:00 and its club
    night 'Much Boogaloo + Blanquito dj' at 00:00)."""
    g = lambda r, k: r[k] if k in r.keys() else None

    def pages(r):
        src = g(r, "sources")
        src = json.loads(src) if isinstance(src, str) else (src or [])
        out: dict[str, set[str]] = {}
        for s in src:
            u = (s.get("url") or "").split("#")[0].rstrip("/")
            if s.get("type") == "web" and (m := re.match(r"https?://(?:www\.)?([^/]+)/.+", u)):
                out.setdefault(m.group(1).lower(), set()).add(u.lower())
        return out
    pa, pb = pages(a), pages(b)
    apart = any(not pa[h] & pb[h] for h in pa.keys() & pb.keys())
    if not apart:
        return False
    # The same time, two rooms (2026-12-21, review's doubts: Auditorio Nacional's 'Concierto de Navidad' by the Orquesta
    # Sinfónica de Madrid and 'Excelentia. Gala de Navidad', both 19:30, joined on 'navidad'): two pages of one site
    # whose performers have none in common are two shows. A page given twice (Teatro Real's '…-intruso' and
    # '…-intruso-0') names the same performers.
    pf_a, pf_b = _performers(a), _performers(b)
    if pf_a and pf_b and not any(x == y or x.startswith(y) or y.startswith(x) for x in pf_a for y in pf_b):
        return True
    return not _same_time(a, b)  # unknown, or within 90 min (an agenda and the show's own page a little apart)


def same_account(a, b) -> bool:
    """One of the two has no venue, and the account that announced it is the night itself (owner, 2026-12-16):
    'World Groove Session' at Marula ↔ 'ofmindmusic + …', posted by @worldgroovesession without naming the
    room; 'CIRCUITO Open Mic' ↔ 'Circuito Open Mic: Reitze + …' at Cadavra, both by @circuito_openmic."""
    g = lambda r, k: r[k] if k in r.keys() else None
    if bool(g(a, "venue")) == bool(g(b, "venue")) or not _town(a) or _town(a) != _town(b) or not _same_time(a, b):
        return False
    acc = lambda r: {_key(s.get("account")) for s in json.loads(g(r, "sources") or "[]") if s.get("type") == "ig"}
    placed, loose = (a, b) if g(a, "venue") else (b, a)
    head = lambda r: _key(re.split(r":\s", g(r, "title") or "")[0])
    h = head(placed)
    return len(h) >= 8 and h in acc(loose) and (not _performers(placed) or head(loose) == h)


def same_fest_account(a, b) -> bool:
    """A band announced alone by the festival's own account, at the festival's venue that day, plays at the festival
    (owner, 2026-12-17: 'Maddening Flames' at La Bodega Skate, posted by @palantefest, beside 'Palante Fest:
    Parquesvr' at La Bodega Skate Center)."""
    g = lambda r, k: r[k] if k in r.keys() else None
    if not g(a, "province") or g(a, "province") != g(b, "province") or not _near_venue(a, b):
        return False

    def fests(r):  # the names of festivals among who announced it
        src = g(r, "sources")
        src = json.loads(src) if isinstance(src, str) else (src or [])
        return {k for s in src if s.get("type") == "ig" and len(k := _key(s.get("account"))) >= 8 and "fest" in k}
    for fest, act in ((a, b), (b, a)):
        head = re.split(r":\s", g(fest, "title") or "")[0]
        if FEST.search(head) and len(_key(head)) >= 8 and any(k.startswith(_key(head)) for k in fests(act)):
            return True
    return False


def plain_letters(s: str | None) -> str:
    """'ℝ𝕆ℂ𝕂 𝔸𝕄 𝕊ℍ𝔼ℝℝ𝕐 🅼🅴🆃🅰🅻 🅵🅴🆂🆃' → 'ROCK AM SHERRY METAL FEST': Instagram's decorated letters, as letters."""
    import unicodedata
    s = "".join(chr(65 + (ord(c) - 0x1F150) % 32) if 0x1F150 <= ord(c) <= 0x1F189 and (ord(c) - 0x1F150) % 32 < 26 else c
                for c in s or "")
    return unicodedata.normalize("NFKC", s)


def signers(con, rows) -> dict[str, set[str]]:
    """Event key → who signs its Instagram posts ("Photo by X on December 14, 2026"), as X writes its name."""
    code = {}
    for r in rows:
        for c in re.findall(r"instagram\.com/(?:p|reel)/([\w-]+)", r["sources"] or ""):
            code.setdefault(c, []).append(r["key"])
    out: dict[str, set[str]] = {}
    codes = list(code)
    for i in range(0, len(codes), 500):
        part = codes[i:i + 500]
        for p in con.execute(f"SELECT shortcode, alt FROM posts WHERE shortcode IN ({','.join('?' * len(part))})", part):
            m = re.match(r"(?:Photo|Video)(?: shared)? by (.+?) (?:on|in) \w+ \d", p["alt"] or "")
            if m:
                for k in code[p["shortcode"]]:
                    out.setdefault(k, set()).add(plain_letters(m[1]).strip())
    return out


def same_signed_night(a, b, by: dict[str, set[str]]) -> bool:
    """Two acts told one post each by the same festival or night, at one venue that day, are its bill (owner, 2026-12-27: Rock
    Am Sherry, Jerez, its six confirmations on the venue's grid shown as six shows). The signer must be a festival by its
    name, or be the name of one of the two shows ('The Eruption Collective'): a venue or a promoter signs different ones."""
    for who in by.get(a["key"], set()) & by.get(b["key"], set()):
        k = _key(who)
        if len(k) >= 6 and (FEST.search(who) or any(_key(r["title"]).startswith(k) for r in (a, b))):
            return _near_venue(a, b) and _same_time(a, b)
    return False


def same_show(a, b) -> bool:
    """Same venue (see same_venue) and the title/artists share a word that isn't the venue's own name:
    'Mea Culpa + Lluvia' ↔ 'Meaculpa + Lluvia', not 'Fuet!' ↔ 'HERDOIL + Chulería Joder!' at one venue.
    An event without usable words (a poster with no names) matches on the venue alone."""
    from .cc import norm
    if same_bill_in_town(a, b) or same_lineup(a, b) or same_festival(a, b) or same_named_festival(a, b) or same_account(a, b) or same_fest_account(a, b):
        return True
    if not same_venue(a, b):
        return False
    wa, wb = _words(a), _words(b)
    import re
    venue_words = set(re.findall(r"[a-z0-9]{4,}", " ".join(
        str(r[k] if k in r.keys() else "") for r in (a, b) for k in ("venue", "city", "province")).lower()))
    wa, wb = wa - venue_words, wb - venue_words
    # 'Cine Fórum' ↔ 'Cineforum: «Mr. Wain»' (owner, 2026-12-08): one title, spaces aside, starts the other
    ha, hb = (_key(r["title"] if "title" in r.keys() else None) for r in (a, b))
    if min(len(ha), len(hb)) >= 6 and (ha.startswith(hb) or hb.startswith(ha)) and \
            min(ha, hb, key=len) not in COMMON and _compatible(a, b):
        return True
    # 'Jon Doe' ↔ 'John Doe' at La Lolaina (owner, 2026-12-10): one name spelt otherwise, same venue and night.
    # Sources disagree on styles (rock/indie vs punk), so only the times must agree.
    from difflib import SequenceMatcher
    if min(len(ha), len(hb)) >= 5 and min(ha, hb, key=len) not in COMMON \
            and SequenceMatcher(None, ha, hb).ratio() >= 0.85 and _same_time(a, b):
        return True
    # 'DJ Ruidosa' ↔ 'Ruidos S.A. (DJ set)' at Lemon Rock, both at 23:45 (owner, 2026-12-11): a performer spelt
    # otherwise ('ruidosa' ↔ 'ruidossa'), same venue and the very same time, both given.
    t = lambda r: r["time"] if "time" in r.keys() else None
    if t(a) and t(a) == t(b) and any(min(len(x), len(y)) >= 5 and SequenceMatcher(None, x, y).ratio() >= 0.85
                                    for x in _performers(a) for y in _performers(b)):
        return True
    # 'Ciclo de Flamenco' (no performers, Taberna JJ's Instagram) ↔ 'Navidad Flamenca' at JJ Taberna, both 17:00
    # (owner, 2026-12-11): a cycle's name without bands, same venue, the very same time and a style in common.
    sty = lambda r: set(json.loads(r["genres"]) if isinstance(r["genres"], str) else (r["genres"] or [])) - {"otros"}
    v = lambda r: r["venue"] if "venue" in r.keys() else None
    # A cycle's name given as its one performer counts as none ('Navidad Flamenca' ↔ 'XI Ciclo Flamenco: Silvia de
    # Lolo', union25's headline as artist, 17:00; owner, 2026-12-14).
    bare = lambda r: not _performers(r) or _performers(r) == {_pkey(r["title"] if "title" in r.keys() else "")}
    if t(a) and t(a) == t(b) and (bare(a) or bare(b)) and sty(a) & sty(b) and \
            (_venue_bag(v(a)) == _venue_bag(v(b)) or norm(v(a)) == norm(v(b))) and _stems(a) & _stems(b):
        return True
    # 'NaviJaZZ JJ' (no performers: a re-read of the cycle's page) ↔ 'Le Gatto Swing Band', whose description says
    # 'Ciclo NAVIJAZZ', at Taberna JJ (owner, 2026-12-14): the cycle's name in the other show's title or description,
    # same venue, a style in common and the same time (or one without a time).
    if bool(_performers(a)) != bool(_performers(b)) and sty(a) & sty(b) and \
            (_venue_bag(v(a)) == _venue_bag(v(b)) or norm(v(a)) == norm(v(b))) and \
            (not t(a) or not t(b) or t(a) == t(b)):
        bare, named = (a, b) if not _performers(a) else (b, a)
        d = lambda r: r["description"] if "description" in r.keys() else None
        own = {w[:6] for w in venue_words if len(w) >= 6} | {w[:6] for w in COMMON if len(w) >= 6}
        cycle = _stems(bare) - own
        if cycle and cycle <= _stems({"title": f"{named['title'] if 'title' in named.keys() else ''} {d(named) or ''}"}):
            return True
    # 'The Off Beat Jam' (Marula Café's monthly post) ↔ 'Offbeat Jam (Jill Scott Tribute): …' or a page whose address
    # is /evento/hit-me-funk-jam-session-3/ (owner, 2026-12-15): a show without performers named in the other.
    if bool(_performers(a)) != bool(_performers(b)) and _same_time(a, b) and \
            vetoed(a["title"], a["artists"]) == vetoed(b["title"], b["artists"]):
        bare, named = (a, b) if not _performers(a) else (b, a)
        name = _pkey(bare["title"] or "")
        urls = [s.get("url") or "" for s in json.loads(named["sources"] or "[]") if s.get("type") != "ig"] \
            if "sources" in named.keys() and isinstance(named["sources"], str) else []
        hay = [_key(named["title"])] + [_key(x) for x in json.loads(named["artists"])
                                        ] if isinstance(named["artists"], str) else [_key(named["title"]), *map(_key, named["artists"])]
        if len(name) >= 8 and any(name in h for h in hay + [_key(u.rstrip("/").rsplit("/", 1)[-1]) for u in urls]):
            return True
    if wa and wb:
        return bool(wa & wb) and not own_pages(a, b)
    # Without names to compare, the venue alone is weak evidence (owner, 2026-12-06: an Instagram post
    # of a techno night, extracted with only "SSF" as title, joined Saratoga's concert the same night
    # at El Tren and replaced its description). Not the same show if the styles or the times disagree.
    return _compatible(a, b)


def _stems(r) -> set[str]:
    """First 6 letters of a title's long words: 'flamenco' = 'flamenca'. Two club nights at Apolo at midnight
    ('NALGAS Club', 'BRESH CLUB') share none, nor two rooms of Clasijazz at 18:00."""
    title = r["title"] if "title" in r.keys() else None
    return {w[:6] for w in re.findall(r"[a-z0-9]{6,}", _plain(title or ""))}


def _same_time(a, b) -> bool:
    g = lambda r, k: r[k] if k in r.keys() else None
    mins = lambda t: int(t[:2]) * 60 + int(t[3:5]) if t and len(t) >= 5 and t[2] == ":" else None
    ta, tb = mins(g(a, "time")), mins(g(b, "time"))
    return ta is None or tb is None or abs(ta - tb) <= 90


def _compatible(a, b) -> bool:
    g = lambda r, k: r[k] if k in r.keys() else None
    styles = lambda r: set(json.loads(g(r, "genres")) if isinstance(g(r, "genres"), str) else (g(r, "genres") or [])) - {"otros"}
    sa, sb = styles(a), styles(b)
    if sa and sb and not sa & sb:
        return False
    mins = lambda t: int(t[:2]) * 60 + int(t[3:5]) if t and len(t) >= 5 and t[2] == ":" else None
    ta, tb = mins(g(a, "time")), mins(g(b, "time"))
    return ta is None or tb is None or abs(ta - tb) <= 90


@lru_cache(maxsize=100_000)
def _plain(s: str) -> str:
    import unicodedata
    s = unicodedata.normalize("NFD", (s or "").lower())
    return "".join(c for c in s if not unicodedata.combining(c))


POSTERISH = re.compile(r"poster|text|cartel|texto|illustration|ilustraci|graphic|gráfico", re.I)
DAY_IN_TEXT = re.compile(r"\b\d{1,2}[/.-]\d{1,2}\b|\b\d{1,2} de (?:ene|feb|mar|abr|may|jun|jul|ago|sep|oct|nov|dic)", re.I)


def ig_pic(url: str | None) -> str | None:
    """The id of an Instagram picture, the same whatever the signed URL that serves it."""
    m = re.search(r"/(\d+_\d+_\d+)_n\.", url or "")
    return m.group(1) if m else None


def fix_images(con) -> int:
    """Each upcoming show gets the best poster among its Instagram posts (owner, 2026-12-06: Avulsed
    showed an afro party's poster; 2026-12-07: Estado Metal Fest showed a photo of a band playing, Nurcry
    a venue's monthly agenda; then Los Cuervos' tour poster). Best: one we can show (our copy, or a link
    not expired); then not a week's or month's agenda (still better than nothing); not a video's frame;
    alt text saying poster or text; about 1–2 dates (not a tour); naming the show; fewest dates. When the
    ideal one's link expired before we kept a copy, its account is read again first by the next refresh
    (`poster_refetch`): new links for its latest 12 posts. A venue's own page image (not Instagram) is kept, and
    the one the owner chose (`hand_posters`) is put back whatever came since."""
    from . import posters
    have = {p.name for p in posters.POSTERS.glob("*.webp")} if posters.POSTERS.exists() else set()
    con.execute("UPDATE events SET image_url=(SELECT h.image_url FROM hand_posters h WHERE h.key=events.key)"
                " WHERE key IN (SELECT key FROM hand_posters)")
    # Venta Oficial's own pictures are never shown (its legal notice; owner, 2026-12-19: facts only)
    con.execute("UPDATE events SET image_url=NULL WHERE image_url LIKE '%ventaoficial.es/%'")
    con.execute("CREATE TABLE IF NOT EXISTS poster_refetch (username TEXT PRIMARY KEY, at REAL)")
    posts = {r["shortcode"]: r for r in con.execute("SELECT shortcode, username, caption, alt, image_url FROM posts")}
    n = 0
    for r in con.execute("SELECT key, title, artists, image_url, sources FROM events WHERE date>=date('now')"
                         " AND (image_url IS NULL OR image_url LIKE '%cdninstagram%')"
                         " AND sources LIKE '%instagram.com/p/%'"
                         " AND key NOT IN (SELECT key FROM hand_posters)").fetchall():
        words = {w for a in json.loads(r["artists"] or "[]") + [r["title"] or ""]
                 for w in re.findall(r"[a-z0-9]{4,}", _plain(a))} - COMMON
        ig = [posts[m.group(1)] for s in json.loads(r["sources"] or "[]")
              if s.get("type") == "ig" and (m := re.search(r"/p/([^/]+)/", s.get("url") or "")) and m.group(1) in posts]
        ig = [p for p in ig if p["image_url"]]
        if not ig:
            continue
        text = lambda p: _plain(f"{p['caption'] or ''} {p['alt'] or ''}")
        days = lambda p: len(set(DAY_IN_TEXT.findall(p["caption"] or "")))
        # a venue's agenda of the week or month: better than nothing (owner, 2026-12-07), never first
        agenda = lambda p: "calendar" in (p["alt"] or "") or bool(re.search(
            r"\bagenda (?:completa|semanal|mensual|de (?:la semana|este mes|enero|febrero|marzo|abril|mayo|junio|"
            r"julio|agosto|septiembre|octubre|noviembre|diciembre))|programaci[oó]n (?:de|del mes)",
            p["caption"] or "", re.I))
        quality = lambda p: (not agenda(p),
                             not (p["alt"] or "").startswith("Video by"),  # a video's frame: rarely a poster
                             bool(POSTERISH.search(p["alt"] or "")),
                             days(p) <= 2,                                 # a tour's poster: another show's
                             any(w in text(p) for w in words),
                             -days(p))
        usable = lambda p: posters.file_for(p["image_url"]) in have or not posters.expired(p["image_url"])
        ideal = max(ig, key=quality)
        if not usable(ideal):  # its link expired before we kept a copy: read that account again
            con.execute("INSERT OR REPLACE INTO poster_refetch(username, at) VALUES (?, ?)",
                        (ideal["username"], time.time()))
        best = max(ig, key=lambda p: (usable(p), quality(p)))
        cur = next((p for p in ig if ig_pic(p["image_url"]) and ig_pic(p["image_url"]) == ig_pic(r["image_url"])), None)
        if cur is not None and (usable(cur), quality(cur)) >= (usable(best), quality(best)):
            if cur["image_url"] != r["image_url"]:  # the same picture, from a fresher (unexpired) URL
                con.execute("UPDATE events SET image_url=? WHERE key=?", (cur["image_url"], r["key"]))
            continue
        con.execute("UPDATE events SET image_url=? WHERE key=?", (best["image_url"], r["key"]))
        n += 1
    con.commit()
    return n


MONTHS = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
          "noviembre", "diciembre"]


def names_place(text: str, r) -> bool:
    """The post names the show's town, province or venue. Asked of accounts whose province we don't know (owner,
    2026-12-17: Luz Casal at Pamplona had Palante Fest's picture: that festival, in Jerez the same day, joked about her)."""
    t = _key(text)
    from .cc import norm
    places = {_key(re.split(r"[-/(]", r["city"] or "")[0]), _key(r["province"]), norm(r["venue"])}
    return any(len(x) >= 4 and x in t for x in places)


def posters_from_posts(con, log=print) -> int:
    """A poster for shows without one (conciertos.club's or a press listing's: their images are never
    taken) from the Instagram posts we already keep, no new request (owner, 2026-12-07: "¿no puedes
    buscarlo en la web o Instagram de la promotora?"). A post of the last 120 days before the show that
    names its headliner and its date (12/12, 12 de diciembre, 12 dic…), by an account of the show's
    province, or of none known if it names the place (`names_place`; the venue, the promoter, the band); the best by `fix_images`' rules. The post becomes one of the show's sources."""
    import datetime as dt
    posts = con.execute("SELECT p.shortcode, p.username, p.caption, p.alt, p.image_url, p.taken_at, a.province"
                        " FROM posts p LEFT JOIN accounts a ON a.username=p.username"
                        " WHERE p.image_url IS NOT NULL AND p.taken_at > ?", (time.time() - 240 * 86400,)).fetchall()
    text = [(p, _plain(f"{p['caption'] or ''} {p['alt'] or ''}")) for p in posts]
    # which posts have each word: every show looked through every post, 7 minutes on 2026-12-26 and growing with both
    having: dict[str, set[int]] = {}
    for i, (_, t) in enumerate(text):
        for w in set(re.findall(r"[a-z0-9]+", t)):
            having.setdefault(w, set()).add(i)
    n = 0
    for r in con.execute("SELECT key, date, title, artists, sources, province, city, venue FROM events"
                         " WHERE date>=date('now') AND image_url IS NULL AND COALESCE(fit, 1)>=1").fetchall():
        arts = json.loads(r["artists"] or "[]") or [r["title"] or ""]
        head = _plain(arts[0]).strip()
        if len(_key(head)) < 5 or _key(head) in STOP_PERF:
            continue
        d = dt.date.fromisoformat(r["date"])
        mon = MONTHS[d.month - 1]
        dates = re.compile(rf"(?<!\d)0?{d.day}\s*[/.-]\s*0?{d.month}(?!\d)|(?<!\d)0?{d.day}\s+(?:de\s+)?{mon[:3]}", re.I)
        name = re.compile(rf"(?<![a-z0-9]){re.escape(head)}(?![a-z0-9])")
        since = time.mktime(d.timetuple()) - 120 * 86400
        words = re.findall(r"[a-z0-9]+", head)
        some = sorted(set.intersection(*(having.get(w, set()) for w in words))) if words else range(len(text))
        hits = [p for p, t in (text[i] for i in some) if (p["taken_at"] or 0) > since and name.search(t) and dates.search(t)
                and (p["province"] == r["province"] if p["province"] and r["province"] else names_place(t, r))]
        if not hits:
            continue
        p = max(hits, key=lambda p: ("calendar" not in (p["alt"] or ""), not (p["alt"] or "").startswith("Video by"),
                                     bool(POSTERISH.search(p["alt"] or "")), p["taken_at"] or 0))
        sources = json.loads(r["sources"] or "[]")
        url = f"https://www.instagram.com/p/{p['shortcode']}/"
        if not any(s.get("url") == url for s in sources):
            sources.append({"type": "ig", "url": url, "account": p["username"]})
        con.execute("UPDATE events SET image_url=?, sources=? WHERE key=?",
                    (p["image_url"], json.dumps(sources, ensure_ascii=False), r["key"]))
        n += 1
    con.commit()
    log(f"  carteles encontrados en posts guardados: {n}")
    return n


def named_twice(title: str, arts: list[str]) -> tuple[str, list[str]]:
    """A band given twice in one bill, short and whole: 'Los Loncha + Bihotza + Loncha Velasco' (owner, 2026-12-23), 'Merino +
    Sandra Merino', 'Scila + Sons of Aguirre & Scila'. The whole name stays, where the first of the two was. The short one is
    the end of the other, or its beginning with an article before ('Los Loncha'): 'Ruido' beside 'Ruido Blanco' may be two."""
    words = lambda a: re.findall(r"\w+", _plain(ART.sub("", a)))
    def short_of(a: str, b: str) -> bool:
        x, y = words(a), words(b)
        if not x or len(x) >= len(y) or len("".join(x)) < 4:
            return False
        parts = [words(p) for p in AND.split(b)]
        return y[-len(x):] == x or (bool(ART.match(a)) and y[:len(x)] == x) or (len(parts) > 1 and any(p[:len(x)] == x for p in parts[1:]))
    out = list(arts)
    for a in arts:
        b = next((b for b in out if b != a and short_of(a, b)), None)
        if b is None or a not in out:
            continue
        if re.search(r"\bby\b|\bconcierto\b", b, re.I):  # 'Concierto de Sr Ruido', 'The NüMetal Resurrection by Roots': the event
            out.remove(b)
        else:
            i = min(out.index(a), out.index(b))
            out = [x for x in out if x not in (a, b)]
            out.insert(i, b)
    bill = " + ".join(arts)
    if out != arts and title.endswith(bill):
        title = title[:-len(bill)] + " + ".join(out)
    return title, out


def _tidy_bills(con) -> None:
    """Titles and performers as the rules of today write them (event_name, tidy_title)."""
    for key, title, arts in con.execute("SELECT key, title, artists FROM events WHERE artists LIKE '% + %'"
                                        " OR artists LIKE '%: %' OR date >= date('now')").fetchall():
        t, a = event_name(title, json.loads(arts or "[]"))
        t, a = named_twice(t, a)
        t = tidy_title(t, a)
        if t != title or a != json.loads(arts or "[]"):
            con.execute("UPDATE events SET title=?, artists=? WHERE key=?", (t, json.dumps(a, ensure_ascii=False), key))


def dedupe_events(con) -> int:
    """Join upcoming events that `upsert_event` would join today (rules improve; order of arrival
    matters): the one with more non-conciertos.club sources is kept, the other's sources move to it.
    Passes repeat while something joins: a joined show has a fuller bill that may match a third one."""
    for (name, prov), right in VENUE_ALIAS.items():
        con.execute("UPDATE events SET venue=? WHERE lower(venue)=? AND province=?", (right, name, prov))
    _tidy_bills(con)
    total = 0
    for _ in range(5):
        n = _dedupe_pass(con)
        total += n
        if not n:
            break
    if total:
        _tidy_bills(con)  # a joined show's title may repeat its bill
    return total


def note_move(con, old: str, new: str) -> None:
    """The show `old` is `new` from now on: pages.py keeps its page, leading there (owner, 2027-01-02: Bing complained of a
    404 at O Pepotazo's, the second most shown in Google that week, joined into another)."""
    con.execute("UPDATE moved SET to_key=? WHERE to_key=?", (new, old))
    con.execute("DELETE FROM moved WHERE key=?", (new,))
    con.execute("INSERT OR REPLACE INTO moved(key, to_key, at) VALUES (?,?,?)", (old, new, stamp()))


def _dedupe_pass(con) -> int:
    rows = con.execute("SELECT * FROM events WHERE date>=date('now','-1 day') ORDER BY date").fetchall()
    from .dupes import known_apart, known_same
    known, apart = known_same(con), known_apart(con)
    by = signers(con, rows)
    rich = lambda r: sum(s["type"] != "cc" for s in json.loads(r["sources"]))
    gone, n = set(), 0
    for i, a in enumerate(rows):
        for b in rows[i + 1:]:
            if b["date"] != a["date"]:
                break
            if a["key"] in gone or b["key"] in gone or frozenset((a["key"], b["key"])) in apart or not (
                    same_show(a, b) or same_signed_night(a, b, by) or frozenset((a["key"], b["key"])) in known):
                continue
            if rich(a) == 0 and rich(b) == 0:  # two conciertos.club listings: tablaos, pubs
                continue
            # A judged pair: its names may be a tour ('Lacosta') or a misspelling, so the fuller bill stays as it is
            judged = frozenset((a["key"], b["key"])) in known and not same_show(a, b) and not same_signed_night(a, b, by)
            rank = (lambda r: (len(_performers(r)), bool(r["venue"]), rich(r))) if judged else rich
            keep, drop = (a, b) if rank(a) >= rank(b) else (b, a)
            gone.update((keep["key"], drop["key"]))  # keep's row is stale now: next pass
            con.execute("DELETE FROM events WHERE key=?", (drop["key"],))
            note_move(con, drop["key"], keep["key"])
            con.execute("UPDATE OR IGNORE hand_posters SET key=? WHERE key=?", (keep["key"], drop["key"]))
            if (drop["born"] or "") < (keep["born"] or ""):  # the show is as old as the first of the two
                con.execute("UPDATE events SET born=?, born_by=?, born_at=? WHERE key=?",
                            (drop["born"], drop["born_by"], drop["born_at"], keep["key"]))
            ev = {k: drop[k] for k in ("date", "time", "title", "venue", "city", "province", "price", "fit",
                                       "description", "image_url")}
            ev.update(key=keep["key"], artists=[] if judged else json.loads(drop["artists"] or "[]"),
                      genres=json.loads(drop["genres"] or "[]"), subgenres=json.loads(drop["tags"] or "[]"))
            srcs = json.loads(drop["sources"])
            for src in srcs:  # a joined show's values aren't each source's own
                upsert_event(con, ev, src if "says" in src or len(srcs) == 1 else {**src, "says": {}})
            n += 1
    con.commit()
    return n


_VETO = None


def vetoed(title: str | None, artists) -> bool:
    """The owner's veto (veto.txt): kinds of event never shown, e.g. Candlelight (owner, 2026-12-06)."""
    global _VETO
    if _VETO is None:
        import re
        pats = [l.split("#", 1)[0].strip() for l in (ROOT / "veto.txt").read_text().splitlines()]
        _VETO = re.compile("|".join(f"(?:{p})" for p in pats if p) or r"(?!)", re.I)
    if isinstance(artists, str):
        artists = json.loads(artists or "[]")
    return bool(_VETO.search(" | ".join([title or "", *(artists or [])])))


def apply_veto(con) -> int:
    """fit 0 for vetoed events (run by build: a merge could raise a vetoed show's fit again)."""
    keys = [r["key"] for r in con.execute("SELECT key, title, artists FROM events WHERE COALESCE(fit, 1)>0")
            if vetoed(r["title"], r["artists"])]
    con.executemany("UPDATE events SET fit=0 WHERE key=?", [(k,) for k in keys])
    con.commit()
    return len(keys)


def save_text(con, url: str | None, text: str | None) -> None:
    """A page's own words, kept for the review (review.py; owner, 2026-12-16). Instagram's are in `posts`."""
    con.execute("CREATE TABLE IF NOT EXISTS source_text (url TEXT PRIMARY KEY, text TEXT, at REAL)")
    if url and text and text.strip():
        con.execute("INSERT OR REPLACE INTO source_text VALUES (?,?,?)", (url, text.strip()[:2500], time.time()))


def source_text(con, url: str | None) -> str | None:
    con.execute("CREATE TABLE IF NOT EXISTS source_text (url TEXT PRIMARY KEY, text TEXT, at REAL)")
    r = con.execute("SELECT text FROM source_text WHERE url=?", (url,)).fetchone()
    return r[0] if r else None


def stamp(t: float | None = None) -> str:
    """A moment as follow.py compares it: UTC, ISO to the second ('2026-12-21T09:41:07')."""
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t if t is not None else time.time()))


def born_by(con, source: dict) -> str:
    """What brought a new show: ig_api | ig_anon (how its post was read first), web (conciertos.club is one more
    website), radar, aviso… (owner, 2026-12-16: how many shows each way of reading Instagram really gives)."""
    kind = source.get("type") or "web"
    if kind != "ig":
        return "web" if kind == "cc" else kind
    code = re.search(r"/(?:p|reel|tv)/([\w-]+)", source.get("url") or "")
    r = con.execute("SELECT via FROM posts WHERE shortcode=?", (code[1],)).fetchone() if code else None
    if r and r["via"]:
        return "ig_" + r["via"]
    # a post stored before `via`: by its account
    r = con.execute("SELECT pro FROM accounts WHERE username=?", ((source.get("account") or "").lower(),)).fetchone()
    return "ig_api" if r and r["pro"] else "ig_anon"


# A club night belongs to the day it is announced for: '31 de diciembre, 01:00' opens in the small hours of the 1st (owner,
# 2026-12-24, PUBLÏC CLUB's corrections). The date is that night's, everywhere; what needs the real day asks `next_day`.
SMALL_HOURS = "06:00"
NEW_YEARS_EVE = re.compile(r"noche ?vieja|\b(fin|fim|fi|cap) (de |d\W?)(ano|any)\b|new year|\bnye\b|ano nuevo|"
                           r"campanadas|revetlla|urte ?zahar", re.I)


def next_day(r) -> str | None:
    """The calendar day a show really starts on when it isn't its date's: after midnight. None for the others, and when
    only a guide gives it (union25, Venta Oficial): they may mean either day."""
    g = lambda k: r[k] if k in r.keys() else None
    if not re.match(r"\d\d:\d\d", g("time") or "") or g("time") >= SMALL_HOURS:
        return None
    src = g("sources") or "[]"
    src = json.loads(src) if isinstance(src, str) else src
    if src and all(re.search(r"//(www\.)?(union25\.org|ventaoficial\.es)/", s.get("url") or "") for s in src):
        return None
    import datetime as dt
    return (dt.date.fromisoformat(g("date")) + dt.timedelta(days=1)).isoformat()


def new_years_eve(r) -> str | None:
    """31 December for a New Year's Eve party given on 1 January at 01:00 (17 of 60 in 2026, some of them twice for it)."""
    g = lambda k: r[k] if k in r.keys() else None
    if not (g("date") or "").endswith("-01-01") or not "00:00" <= (g("time") or "") < SMALL_HOURS:
        return None
    if not NEW_YEARS_EVE.search(_plain(" ".join([g("title") or "", g("description") or ""]))):
        return None
    return f"{int(g('date')[:4]) - 1}-12-31"


def move_show(con, key: str, day: str) -> str:
    """A stored show to another day, with what points to it by its key."""
    new = f"{day}|{key.split('|', 1)[1]}"
    while con.execute("SELECT 1 FROM events WHERE key=?", (new,)).fetchone():
        new += "-2"  # there already: `dedupe_events` joins the two
    con.execute("UPDATE events SET key=?, date=?, updated_at=? WHERE key=?", (new, day, time.time(), key))
    for table, col in (("org_events", "event_key"), ("org_seen", "event_key"), ("review_log", "key")):
        if con.execute("SELECT 1 FROM sqlite_master WHERE name=?", (table,)).fetchone():
            con.execute(f"UPDATE OR IGNORE {table} SET {col}=? WHERE {col}=?", (new, key))
    note_move(con, key, new)
    return new


def misread_dates(con) -> int:
    """A date read off a poster that the same account gives otherwise (owner, 2026-12-24: Akeron in Murcia on 5 January too: the
    broken '8 ENERO' of its poster read as a 5). A show from one Instagram post whose caption never says that day, without a
    venue, goes to the day of the same account's fuller show with those bands, up to 10 days away in the same province."""
    rows = con.execute("SELECT * FROM events WHERE date>=date('now') AND COALESCE(fit,1)>=1").fetchall()
    by = {}
    for r in rows:
        for u in {s.get("account") for s in json.loads(r["sources"] or "[]") if s.get("type") == "ig"}:
            by.setdefault((u, r["province"]), []).append(r)
    posts = [u for r in rows for u in {s.get("url") for s in json.loads(r["sources"] or "[]")}]
    n = 0
    for r in rows:
        src, mine = json.loads(r["sources"] or "[]"), _performers(r)
        if r["venue"] or not mine or len(src) != 1 or src[0].get("type") != "ig" or "/p/" not in src[0]["url"]:
            continue
        if posts.count(src[0]["url"]) > 1:  # a post that gives several days: a festival's (Canela Party's three)
            continue
        p = con.execute("SELECT caption FROM posts WHERE shortcode=?", (src[0]["url"].split("/p/")[1].strip("/"),)).fetchone()
        if not p or re.search(rf"(?<!\d)0?{int(r['date'][8:])}(?!\d)", p[0] or ""):
            continue
        near = [o for o in by[(src[0].get("account"), r["province"])] if o["venue"] and mine <= _performers(o)
                and 0 < abs((dt.date.fromisoformat(o["date"]) - dt.date.fromisoformat(r["date"])).days) <= 10]
        if len({o["date"] for o in near}) == 1 and len(json.loads(near[0]["sources"])) > 1:
            move_show(con, r["key"], near[0]["date"])
            n += 1
    con.commit()
    return n


GUIDES = {"union 25", "venta oficial", "zgz en vivo", "mariskalrock"}


def venue_hours(con) -> int:
    """The hour of the venue's own page wins over an earlier one from a guide (2026-12-25, the review's doubts: Sala
    Impala's page says "Puertas 20:00 · 20:45h"; conciertos.club's 20:00, stored first, stayed). A guide's earlier hour is
    the doors'. The venue's earlier one may be the doors too, and over 2.5 h apart it may be another pass: left alone, as is
    an hour corrected by the review or by hand."""
    from .cc import norm
    fixed = {r[0] for r in con.execute("SELECT DISTINCT key FROM review_log WHERE field='time' AND status='applied'")} \
        if con.execute("SELECT 1 FROM sqlite_master WHERE name='review_log'").fetchone() else set()
    mins = lambda t: int(t[:2]) * 60 + int(t[3:5])
    n = 0
    for r in con.execute("SELECT key, time, venue, sources FROM events WHERE date>=date('now') AND time IS NOT NULL"
                         " AND venue IS NOT NULL").fetchall():
        own, guides = set(), set()
        for s in json.loads(r["sources"] or "[]"):
            t, who = (s.get("says") or {}).get("time"), s.get("account") or ""
            if not t or not re.fullmatch(r"\d\d:\d\d", t):
                continue
            if s.get("type") == "cc" or who.lower() in GUIDES:
                guides.add(t)
            elif s.get("type") == "web" and norm(who) == norm(r["venue"]):
                own.add(t)
        if r["key"] in fixed or len(own) != 1 or r["time"] not in guides or r["time"] in own:
            continue
        t = own.pop()
        if 0 < mins(t) - mins(r["time"]) <= 150:
            con.execute("UPDATE events SET time=? WHERE key=?", (t, r["key"]))
            n += 1
    con.commit()
    return n


ONE_PRICE = re.compile(r"\s*(desde|a partir de|des de)?\s*(\d+(?:[.,]\d+)?) ?(?:€|euros?)\s*", re.I)


def euros(x: float) -> str:
    return (f"{x:.0f}" if x == int(x) else f"{x:.2f}".replace(".", ",")) + " €"


def from_prices(con) -> int:
    """"Desde 25 €" instead of "25 €" when that isn't the only price (owner, 2026-12-30, on Independance's New Year's Eve, whose
    25 € tickets were gone: "deberíamos usar ese patrón siempre q tengamos este caso"): a source says "desde", or two give
    different ones. Venta Oficial's pages always say "desde". A price under half of the stored one is something else (a booking
    fee, a member's), and one corrected by hand stays."""
    fixed = {r[0] for r in con.execute("SELECT DISTINCT key FROM review_log WHERE field='price' AND status='applied'")} \
        if con.execute("SELECT 1 FROM sqlite_master WHERE name='review_log'").fetchone() else set()
    num = lambda m: float(m[2].replace(",", "."))
    n = 0
    for r in con.execute("SELECT key, price, sources FROM events WHERE date>=date('now') AND price LIKE '%€%'").fetchall():
        now = ONE_PRICE.fullmatch(r["price"])
        if not now or now[1] or r["key"] in fixed:
            continue
        said, several = {num(now)}, False
        for s in json.loads(r["sources"] or "[]"):
            m = ONE_PRICE.fullmatch((s.get("says") or {}).get("price") or "")
            if m and num(m) >= num(now) / 2:
                said.add(num(m))
                several |= bool(m[1]) or "//ventaoficial.es/" in (s.get("url") or "")
        if several or len(said) > 1:
            con.execute("UPDATE events SET price=? WHERE key=?", (f"Desde {euros(min(said))}", r["key"]))
            n += 1
    con.commit()
    return n


def new_years_nights(con) -> int:
    rows = con.execute("SELECT * FROM events WHERE date>=date('now') AND date LIKE '%-01-01' AND time<?", (SMALL_HOURS,)).fetchall()
    moved = [move_show(con, r["key"], d) for r in rows if (d := new_years_eve(r))]
    con.commit()
    return len(moved)


def upsert_event(con, ev: dict, source: dict) -> tuple[str, bool] | None:
    """Insert an event or merge a new source into an existing one with the same key.
    Returns (the stored event's key, whether it is new)."""
    if not con.in_transaction:
        # the turn to write is taken before looking for the show: two lanes (Instagram's extraction and the websites,
        # 2026-12-22) can't both find it missing and store it twice
        con.execute("BEGIN IMMEDIATE")
    if "says" not in source:  # what this very source gave, before joining others (review.py compares them)
        source = {**source, "says": {k: ev[k] for k in ("time", "price", "venue", "title") if ev.get(k)}}
    ev = {**ev, "description": reader_text(ev.get("description")),
          "venue": venue_name(ev.get("venue"), ev.get("province"))}
    if day := new_years_eve(ev):
        ev = {**ev, "date": day, "key": f"{day}|{ev['key'].split('|', 1)[1]}"}
    if vetoed(ev.get("title"), ev.get("artists")):
        ev = {**ev, "fit": 0}
    if ev.get("artists"):
        title, arts = event_name(ev.get("title"), ev["artists"])
        ev = {**ev, "title": title, "artists": arts}
    row = con.execute("SELECT sources, description, image_url, time, price, tags FROM events WHERE key=?",
                      (ev["key"],)).fetchone()
    if row is None and (ev.get("venue") or ev.get("artists")):
        # Same date and venue from another source (or with the artists in another order) is the same
        # event. Two listings from conciertos.club at one venue on one day stay separate (tablaos, pubs).
        for other in con.execute("SELECT key, venue, city, province, title, artists, sources, genres, time FROM events"
                                 " WHERE date=?", (ev["date"],)):
            if same_show({**ev, "sources": json.dumps([source])}, other) and not (
                    source.get("type") == "cc" and all(s["type"] == "cc" for s in json.loads(other["sources"]))):
                ev = {**ev, "key": other["key"]}
                row = con.execute("SELECT sources, description, image_url, time, price, tags FROM events WHERE key=?",
                                  (other["key"],)).fetchone()
                break
    if row is None and ev.get("artists"):
        # Without a usable venue match: same date and same headliner is the same event.
        from .cc import norm
        head = norm(ev["artists"][0])[:20]
        for other in con.execute("SELECT key, artists, venue FROM events WHERE date=?", (ev["date"],)):
            arts = json.loads(other["artists"] or "[]")
            if head and arts and norm(arts[0])[:20] == head and (not ev.get("venue") or not other["venue"]):
                ev = {**ev, "key": other["key"]}
                row = con.execute("SELECT sources, description, image_url, time, price, tags FROM events WHERE key=?",
                                  (other["key"],)).fetchone()
                break
    now = time.time()
    subs = [s.strip().lower() for s in ev.get("subgenres") or [] if s.strip()]
    if row is None:
        con.execute(
            "INSERT INTO events(key,date,time,title,artists,venue,city,province,genres,price,fit,"
            "description,image_url,sources,updated_at,tags,born,born_by,born_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (ev["key"], ev["date"], ev.get("time"), ev.get("title"), json.dumps(ev.get("artists") or [], ensure_ascii=False),
             ev.get("venue"), ev.get("city"), ev.get("province"), json.dumps(ev.get("genres") or []),
             ev.get("price"), ev.get("fit"), ev.get("description"), ev.get("image_url"),
             json.dumps([source], ensure_ascii=False), now, json.dumps(subs, ensure_ascii=False) if subs else None,
             time.strftime("%Y-%m-%d"), born_by(con, source), stamp()))
        return ev["key"], True
    sources = json.loads(row["sources"])
    old = json.loads(row["tags"] or "[]")
    tags = old + [s for s in subs if s not in old]
    same = next((s for s in sources if s.get("url") == source.get("url")), None)
    if same is None:
        sources.append(source)
    elif source["says"]:
        same["says"] = source["says"]
    if same is not None and source.get("tickets"):  # where to buy, found on a later read (tickets.py)
        same["tickets"] = source["tickets"]
    # Instagram text is usually richer than a listing; keep what is missing, prefer IG descriptions.
    con.execute(
        "UPDATE events SET sources=?, updated_at=?, time=COALESCE(time, ?), price=COALESCE(price, ?),"
        " image_url=CASE WHEN ? IS NOT NULL AND (image_url IS NULL OR image_url LIKE '%conciertos.club/%'"
        " OR image_url LIKE '%escenaensevilla.es/%' OR image_url LIKE '%conciertosengranada.es/%') THEN ?"
        " ELSE image_url END, description=CASE WHEN ?='ig' AND ? IS NOT NULL THEN ? ELSE"
        " COALESCE(description, ?) END, fit=MAX(COALESCE(fit,0), COALESCE(?,0)), tags=? WHERE key=?",
        (json.dumps(sources, ensure_ascii=False), now, ev.get("time"), ev.get("price"), ev.get("image_url"),
         ev.get("image_url"),
         source.get("type"), ev.get("description"), ev.get("description"), ev.get("description"),
         ev.get("fit"), json.dumps(tags, ensure_ascii=False) if tags else None, ev["key"]))
    _fuller_bill(con, ev)
    return ev["key"], False


def _fuller_bill(con, ev: dict) -> None:
    """A joined show keeps every performer either side named, and a venue if it had none (owner,
    2026-12-07: Estado Metal Fest came as the festival's name at Sala Riff, two bands with the festival
    as venue, and two bands with no venue; now one show, 'Estado Metal Fest: Eshtadur + King + Fabulæ
    Dramatis + Aeon Cult + Los Cuervos' at Sala Riff)."""
    row = con.execute("SELECT title, artists, venue, city FROM events WHERE key=?", (ev["key"],)).fetchone()
    if _no_place(row) and ev.get("venue") and not _no_place(ev):
        con.execute("UPDATE events SET venue=?, city=COALESCE(?, city) WHERE key=?",
                    (ev["venue"], ev.get("city"), ev["key"]))
    named = lambda arts: [a for a in split_bill(arts) if not FEST.search(a) and _key(a)]
    have = named(json.loads(row["artists"] or "[]"))
    new = named(ev.get("artists") or [])
    from difflib import SequenceMatcher
    like = lambda x, y: x == y or (min(len(x), len(y)) >= 4 and (x.startswith(y) or y.startswith(x))) or (
        min(len(x), len(y)) >= 5 and SequenceMatcher(None, x, y).ratio() >= 0.8)  # 'Cuelgue' ↔ 'Quelgue'
    place = _key(row["venue"] or ev.get("venue"))
    # Instagram handles ('bensterling_dj', 'muyfragilxd') only when there is no name for that band
    # (an account has no capitals: 'A.S.M.' is a name, lost from V Sagato Rock's bill, 2027-01-02)
    handle = lambda a: bool(re.search(r"[._@]", a) and (a[0] == "@" or a == a.lower())) or (a == a.lower() and " " not in a and len(a) > 8)
    names = lambda arts: sum(not handle(a) for a in arts)
    base, extra = (new, have) if (names(new), len(new)) > (names(have), len(have)) else (have, new)
    # The whole bill given by its accounts (owner, 2026-12-17: Palante Fest stayed 'Parquesvr' alone; its line-up post
    # named the other seven as '@maddeningflames @zeroazucarband…'): a longer list with every band of the shorter one
    # is the bill, so its handles are bands too, not other spellings of those already named.
    within = lambda few, many: few and len(many) > len(few) and all(any(like(_key(a), _key(b)) for b in many) for a in few)
    if within(base, extra):
        handles = [a for a in extra if handle(a) and not any(like(_key(a), _key(b)) for b in base)]
    else:
        handles = []
    # a band's full name over its short form (owner, 2026-12-21: Loncha Velasco's tour post said "los Loncha", and The
    # Metal Family's 'Loncha Velasco' joined it without renaming it): a name of more words that starts with it
    # (or without its article: 'Los Loncha', 2026-12-23)
    words = lambda a: len(ART.sub('', a).split())
    fuller = lambda a: next((b for b in extra if not handle(b) and words(b) > words(a) and not FEST.search(b)
                             and _key(b).startswith((_key(a), _pkey(a))) and len(_pkey(a)) >= 4), None)
    renamed = [fuller(a) or a for a in base]
    grew = renamed != base
    base = renamed
    union = base + handles + [a for a in extra if not handle(a) and _key(a) not in place  # 'Riff' at Sala Riff
                    and not any(like(_key(a), _key(b)) for b in base)]
    # who one side calls the headliner, before a handle of the other ('pinchadiscos_djs', Macy Gray's warm-up)
    if union and handle(union[0]):
        if head := next((x[0] for x in (have, new) if x and not handle(x[0]) and x[0] in union), None):
            union = [head] + [a for a in union if a != head]
    # the festival's name, if only the other side had it
    fest = (not FEST.search(row["title"] or "") and ev.get("title") and FEST.search(ev["title"].split(":")[0])
            and ev["title"].split(":")[0].strip())
    # the same bill named instead of given by its accounts (owner, 2026-12-20: 'grizzlygreasy + capitanentresijos +
    # varonaspower' at Fun House stayed so once its website said 'Greasy & Grizzly', 'Capitán Entresijos', 'Varonas')
    if not union or (len(union) <= len(have) and names(union) <= names(have) and not fest and not grew):
        return
    prefix = fest or next((t.split(":")[0].strip() for t in (row["title"], ev.get("title"))
                   if t and ":" in t and not any(like(_key(t.split(":")[0]), _key(x)) for x in union)), None)
    prefix = prefix or next((t for t in (row["title"], ev.get("title")) if t and FEST.search(t)), None)
    # 'Viña Rock', with no bands, and 'Trastienda RC' at 'Viña Rock': the name isn't lost
    prefix = prefix or next((t for t, v in ((row["title"], ev.get("venue")), (ev.get("title"), row["venue"]))
                             if t and v and _fest_head({"title": t}) == _fest_head({"title": v})), None)
    title = f"{prefix}: {' + '.join(union)}" if prefix else " + ".join(union)
    con.execute("UPDATE events SET title=?, artists=? WHERE key=?",
                (title, json.dumps(union, ensure_ascii=False), ev["key"]))
