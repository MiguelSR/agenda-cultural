"""Our own copy of each show's poster (owner, 2026-12-07).

Instagram's image URLs are signed and expire within days (509 of 1,301 upcoming shows' posters were
already dead, the rest within a week), and the page hides a broken image: "sin imagen". So each poster
shown (Instagram's, or a venue's or promoter's own page image) is downloaded once, made a 640 px WebP and
served from our site (`/p/<file>.webp`). conciertos.club's and press listings' images are never taken
(see CLAUDE.md). A poster lives as long as its show's page: shows up to PAGE_DAYS_BACK days old.

The Mac downloads; GitHub only builds. `publish.sh` uploads the posters not yet uploaded as one tar to
the `posters` release (only the new ones, a few MB a day); the deploy workflow downloads every tar of
that release into data/posters before building. Tars older than 130 days are deleted there, after
their posters still in use went into a newer one (`repack`).
"""
from __future__ import annotations

import hashlib
import io
import re
import tarfile
import time
import urllib.parse
import urllib.request
from collections import Counter
from pathlib import Path

from .config import DATA, IMG, SITE
from .db import ig_pic

POSTERS = DATA / "posters"
SIZE = 640
RETRY_DAYS = 3
SILENCES = 2  # a site whose pictures fail this many times in a row is left for the next run
NOT_OURS = re.compile(r"conciertos\.club|conciertosengranada\.es|escenaensevilla\.es|cordobarock\.es")


def ensure_schema(con) -> None:
    con.execute("CREATE TABLE IF NOT EXISTS posters (file TEXT PRIMARY KEY, src TEXT, fetched REAL,"
                " uploaded REAL, tar TEXT)")
    # pictures that couldn't be had, not asked for again until RETRY_DAYS have passed
    con.execute("CREATE TABLE IF NOT EXISTS poster_misses (file TEXT PRIMARY KEY, at REAL)")


def file_for(url: str) -> str:
    """One file per picture: an Instagram picture keeps its name whatever signed URL serves it."""
    return hashlib.sha1((ig_pic(url) or url).encode()).hexdigest()[:16] + ".webp"


def expired(url: str) -> bool:
    """An Instagram URL past its signature's date (`oe=`, hex Unix time)."""
    m = re.search(r"[?&]oe=([0-9A-Fa-f]+)", url or "")
    return bool(m) and int(m[1], 16) < time.time()


def _have() -> set[str]:
    return {p.name for p in POSTERS.glob("*.webp")} if POSTERS.exists() else set()


class Public:
    """The image URL the site shows for a show: our copy, or none. Never the original: its server would get
    every reader's IP (owner, 2026-12-15)."""

    def __init__(self, site_url: str):
        self.base, self.have = site_url + "p/", _have()

    def __call__(self, url: str | None) -> str | None:
        if not url or not url.startswith("https://") or NOT_OURS.search(url):
            return None
        f = file_for(url)
        return self.base + f if f in self.have else None


def _webp(raw: bytes, dest: Path) -> bool:
    from PIL import Image
    try:
        im = Image.open(io.BytesIO(raw))
        im = im.convert("RGB")
        im.thumbnail((SIZE, SIZE))
        im.save(dest, "WEBP", quality=78, method=6)
        return True
    except Exception:
        return False


def _get(url: str) -> bytes | None:
    from . import venues
    url = venues.ascii_url(url)  # 'MÁLAGA_2027-2.jpg', 'Mumbo Jumbo.png': urllib refuses them as they are
    host = urllib.parse.urlsplit(url).netloc
    if "cdninstagram" not in host and "fbcdn" not in host:
        if not venues.allowed(url):  # a venue's or promoter's site: its robots.txt, its pace
            return None
        venues._wait(host)
    else:
        time.sleep(0.5)
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.read()
    except Exception:
        return None


def fetch(con, days_back: int = 120, limit: int = 3000, log=print) -> int:
    """Download the posters of shows from `days_back` days ago on that we don't have yet. An expired
    Instagram URL can still come from the poster file Claude read (data/img/<shortcode>.jpg)."""
    ensure_schema(con)
    POSTERS.mkdir(parents=True, exist_ok=True)
    # the ones already in the `posters` release too: this Mac lacks those GitHub's daily run kept, and a fetch here
    # started to download them all again (2026-12-23)
    have = _have() | {r[0] for r in con.execute("SELECT file FROM posters WHERE uploaded IS NOT NULL")}
    disk, known = _have(), {r[0] for r in con.execute("SELECT file FROM posters")}
    rows = con.execute("SELECT key, image_url, sources FROM events WHERE date>=date('now', ?)"
                       " AND image_url LIKE 'https://%' AND COALESCE(fit, 1)>=1 ORDER BY date",
                       (f"-{days_back} day",)).fetchall()
    n = tried = 0
    # owner, 2026-12-26 ("¿qué está tardando tanto?"): each run asked again for every picture that had failed before, two
    # silent sites at up to a minute each: over 8 minutes for one new poster
    missed = {r[0] for r in con.execute("SELECT file FROM poster_misses WHERE at>?", (time.time() - RETRY_DAYS * 86400,))}
    silent: Counter = Counter()
    for r in rows:
        url = r["image_url"]
        f = file_for(url)
        host = urllib.parse.urlsplit(url).netloc
        # on this disk but unknown to this database (the row went with a later ./pull.sh): it was never uploaded, and the
        # site had no poster (Claudia Arenas's tour, 2026-12-30)
        if f in disk and f not in known and not NOT_OURS.search(url):
            con.execute("INSERT INTO posters(file, src, fetched, uploaded) VALUES (?,?,?,NULL)", (f, url, time.time()))
            con.commit()
            known.add(f)
        if f in have or NOT_OURS.search(url) or silent[host] >= SILENCES:
            continue
        # an Instagram picture is looked at again anyway: a fresher link to it may have been read since, and an expired one costs nothing
        if f in missed and "cdninstagram" not in url:
            continue
        if tried >= limit:
            break
        tried += 1
        raw = None if expired(url) else _get(url)
        if raw is None and "cdninstagram" in url:
            # the same picture from a fresher URL (the account was read again), or the file Claude read
            for sc in re.findall(r"instagram\.com/p/([^/\"]+)/", r["sources"] or ""):
                post = con.execute("SELECT image_url FROM posts WHERE shortcode=?", (sc,)).fetchone()
                if not post or ig_pic(post[0]) != ig_pic(url):
                    continue
                if post[0] != url and not expired(post[0]):
                    raw = _get(post[0])
                if raw is None and (IMG / f"{sc}.jpg").exists():
                    raw = (IMG / f"{sc}.jpg").read_bytes()
                if raw:
                    break
        if raw and _webp(raw, POSTERS / f):
            con.execute("INSERT OR REPLACE INTO posters(file, src, fetched, uploaded) VALUES (?,?,?,NULL)",
                        (f, url, time.time()))
            con.commit()
            con.execute("DELETE FROM poster_misses WHERE file=?", (f,))
            have.add(f)
            silent[host] = 0
            n += 1
        elif "cdninstagram" not in url:
            silent[host] += 1
            con.execute("INSERT OR REPLACE INTO poster_misses VALUES (?,?)", (f, time.time()))
            con.commit()
    log(f"  carteles: {n} nuevos guardados ({tried} intentados, {len(have)} en total)")
    return n


def prune(con, days_back: int = 130, log=print) -> int:
    """Delete posters no show from `days_back` days ago on uses (its page is gone too)."""
    ensure_schema(con)
    used = {file_for(r[0]) for r in con.execute(
        "SELECT image_url FROM events WHERE date>=date('now', ?) AND image_url IS NOT NULL", (f"-{days_back} day",))}
    gone = [f for f in _have() if f not in used]
    for f in gone:
        (POSTERS / f).unlink()
    con.executemany("DELETE FROM posters WHERE file=?", [(f,) for f in gone])
    con.commit()
    if gone:
        log(f"  carteles: {len(gone)} borrados (conciertos de hace más de {days_back} días)")
    return len(gone)


def pack(con, dest: Path) -> int:
    """A tar of the posters not uploaded yet (publish.sh uploads it, then `mark`)."""
    ensure_schema(con)
    files = [r[0] for r in con.execute("SELECT file FROM posters WHERE uploaded IS NULL")
             if (POSTERS / r[0]).exists()]
    if not files:
        return 0
    with tarfile.open(dest, "w") as t:
        for f in files:
            t.add(POSTERS / f, arcname=f)
    return len(files)


def mark(con, tar: Path) -> None:
    """The tar's posters are in the release now."""
    with tarfile.open(tar) as t:
        names = t.getnames()
    con.executemany("UPDATE posters SET uploaded=?, tar=? WHERE file=?",
                    [(time.time(), tar.name, f) for f in names])
    con.commit()


def repack(con, tars: list[str]) -> int:
    """Tars about to be deleted from the release (older than RELEASE_DAYS): their posters still in use
    go into the next tar (a show announced months ahead keeps its poster)."""
    ensure_schema(con)
    n = 0
    for t in tars:
        n += con.execute("UPDATE posters SET uploaded=NULL WHERE tar=?", (t,)).rowcount
    con.commit()
    return n


def to_site(con, days_back: int = 120) -> int:
    """Copy into site/p/ the posters of the shows whose pages are written; nothing else."""
    import shutil
    out = SITE / "p"
    out.mkdir(parents=True, exist_ok=True)
    have = _have()
    want = {f for r in con.execute("SELECT image_url FROM events WHERE date>=date('now', ?) AND image_url"
                                   " LIKE 'https://%'", (f"-{days_back} day",))
            if (f := file_for(r[0])) in have}
    for p in out.glob("*.webp"):
        if p.name not in want:
            p.unlink()
    for f in want:
        if not (out / f).exists():
            shutil.copy2(POSTERS / f, out / f)
    return len(want)
