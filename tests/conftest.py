"""Shared fixtures. Nothing here touches data/ or site/: AGENDA_DATA and AGENDA_SITE point to a
temporary folder before `agenda` is imported, the database is built from tests/fixture.py, and the
site is served from that folder the way GitHub Pages serves it (/e/<id> without .html)."""
from __future__ import annotations

import functools
import http.server
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="agenda-test-"))
os.environ["AGENDA_DATA"] = str(TMP / "data")
os.environ["AGENDA_SITE"] = str(TMP / "site")
sys.path.insert(0, str(ROOT))

from agenda import db, discover, orgs  # noqa: E402  (after the environment is set)


def fresh_db(path: Path):
    """An empty database with every table the code expects."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()
    old = db.DB_PATH
    db.DB_PATH = path
    try:
        con = db.connect()
    finally:
        db.DB_PATH = old
    orgs.ensure_schema(con)
    con.executescript(discover.EDGES)
    return con


@pytest.fixture
def con(tmp_path):
    c = fresh_db(tmp_path / "agenda.db")
    yield c
    c.close()


# --- the built site ---------------------------------------------------------------------------------

class PagesHandler(http.server.SimpleHTTPRequestHandler):
    """Like GitHub Pages: '/e/<id>' serves '/e/<id>.html'."""

    def translate_path(self, path):
        p = super().translate_path(path)
        if not os.path.exists(p) and os.path.exists(p + ".html"):
            return p + ".html"
        return p

    def log_message(self, *a):
        pass


@pytest.fixture(scope="session")
def site():
    """Build the fixture database into a site and serve it; yields (base_url, site_dir, connection)."""
    from tests import fixture
    from agenda import posters, site as site_mod
    out = TMP / "site"
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    tracked = subprocess.run(["git", "ls-files", "site"], cwd=ROOT, capture_output=True, text=True).stdout.split()
    for f in tracked:  # favicons, preview images, IndexNow key: committed files the build doesn't write
        dst = out / Path(f).relative_to("site")
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / f, dst)
    c = fresh_db(TMP / "data" / "agenda.db")
    fixture.load(c)
    posters.POSTERS.mkdir(parents=True, exist_ok=True)
    for (u,) in c.execute("SELECT image_url FROM events WHERE image_url IS NOT NULL").fetchall():
        (posters.POSTERS / posters.file_for(u)).write_bytes(PNG)
    site_mod.build(c, log=lambda *a: None)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(PagesHandler, directory=str(out)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}/", out, c
    srv.shutdown()
    c.close()


# --- the browser ------------------------------------------------------------------------------------

PNG = bytes.fromhex(  # a 1×1 pink pixel: the posters (our copies of the fixture's https://img.test/ images)
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000d49444154789c63f8ff94fa1f0005ff02fe8a2d6b4d0000000049454e44ae426082")


@pytest.fixture(scope="session")
def browser():
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


def _context(browser, mobile: bool):
    if mobile:
        ctx = browser.new_context(viewport={"width": 375, "height": 812}, is_mobile=True, has_touch=True,
                                  device_scale_factor=2, locale="es-ES")
    else:
        ctx = browser.new_context(viewport={"width": 1280, "height": 900}, locale="es-ES")
    # posters (our copies, absolute URLs) are served here
    ctx.route("https://agendaunderground.es/p/**", lambda r: r.fulfill(body=PNG, content_type="image/png"))
    return ctx


@pytest.fixture
def desktop(browser):
    ctx = _context(browser, False)
    yield ctx.new_page()
    ctx.close()


@pytest.fixture
def phone(browser):
    ctx = _context(browser, True)
    yield ctx.new_page()
    ctx.close()


@pytest.fixture(params=["desktop", "phone"])
def page(request, browser):
    """The same test on a desktop and on a phone."""
    ctx = _context(browser, request.param == "phone")
    p = ctx.new_page()
    p.mobile = request.param == "phone"
    yield p
    ctx.close()


def pytest_sessionfinish(session, exitstatus):
    shutil.rmtree(TMP, ignore_errors=True)


@pytest.fixture(autouse=True)
def _no_instagram_release(monkeypatch):
    """Tests never read or write the real schedule.json in the `instagram` release (2026-12-20: a publish test did)."""
    from agenda import insta
    store: list = []
    monkeypatch.setattr(insta, "schedule_get", lambda: [dict(i) for i in store])
    monkeypatch.setattr(insta, "schedule_put", lambda items: store.__setitem__(slice(None), items))
    from agenda import ig_stats
    monkeypatch.setattr(ig_stats, "load", lambda: {"media": {}, "followers": {}})
    monkeypatch.setattr(ig_stats, "save", lambda data: None)


def pytest_collection_modifyitems(items):
    """TEST_SHARD=1/2: every other test, so GitHub runs the two halves at once (daily.yml; owner, 2026-12-27)."""
    if shard := os.environ.get("TEST_SHARD"):
        i, n = map(int, shard.split("/"))
        items[:] = items[i - 1::n]
