"""Shows whose venue took their page away (owner, 2026-12-24: LaFarsa at RocknRolla, 15 January: its page, read on 9
December, was a 404 and the show wasn't in the venue's agenda any more. We read each page once, so nobody noticed).

The own pages of upcoming shows are asked for again (code only, no Claude). A page that is gone (404/410) on two days, while
the rest of its site works, means the show was most likely cancelled or moved: it is hidden, logged with the review's
corrections. If Instagram or a listing also has it, it isn't: a doubt for the daily Claude session. A page that comes back
brings its show back. Sites that lose many pages at once have changed their addresses: nothing is done.
"""
from __future__ import annotations

import json
import time
import urllib.error
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit

from . import review, structured, venues

PER_DAY, PER_HOST = 600, 40
SOON_DAYS, SOON, LATER = 30, 3 * 86400, 10 * 86400   # how often a page is asked for: shows in 30 days, the others
AGAIN = 20 * 3600                                    # the second look at a page that was gone
WHY = "La sala ha borrado la página de este concierto"
# read once by us, so they don't confirm anything
ONCE = ("union25.org", "ventaoficial.es")


def host(url: str | None) -> str:
    return urlsplit(url or "").netloc.lower().removeprefix("www.")


def ensure(con) -> None:
    con.execute("CREATE TABLE IF NOT EXISTS page_checks (url TEXT PRIMARY KEY, at REAL, gone REAL)")  # gone: since when


LOWEST: dict[str, str] = {}  # page → 'Desde 25 €', for the pages of this run that sell at several prices


def look(url: str) -> str:
    """'ok', 'gone' (the server says so) or '?' (no answer, or not allowed to ask)."""
    try:
        got = venues.fetch(url)
        if got and (low := structured.from_price(got[0])):
            LOWEST[url] = low
        return "ok" if got else "?"
    except urllib.error.HTTPError as e:
        return "gone" if e.code in (404, 410) else "?"
    except Exception:  # noqa: BLE001 - no answer says nothing of the show
        return "?"


def look_host(urls: list[str]) -> dict[str, str]:
    """One site's pages, one after another. Its gone pages count only if the site works and few of them are."""
    got, silent = {}, 0
    for u in urls:
        got[u] = look(u)
        silent = silent + 1 if got[u] == "?" else 0
        if silent >= 2:
            break
    gone = [u for u, s in got.items() if s == "gone"]
    if gone and "ok" not in got.values():
        p = urlsplit(urls[0])
        if look(f"{p.scheme}://{p.netloc}/") != "ok":
            gone, got = [], {}
    if len(gone) > 3 and len(gone) > len(got) * 0.3:
        return {u: s for u, s in got.items() if s != "gone"}
    return got


def _shows(con) -> list[tuple]:
    """(show, its own pages): upcoming ones shown, and those hidden here."""
    sites = {host(u) for r in con.execute("SELECT site, agenda_url FROM venue_sites").fetchall() for u in r if u}
    own = {r[0] for r in con.execute("SELECT url FROM venue_pages WHERE events BETWEEN 1 AND 3")}
    out = []
    for r in con.execute("SELECT * FROM events e WHERE date>=date('now','localtime') AND (COALESCE(fit, 1)>0 OR EXISTS (SELECT 1"
                         " FROM review_log l WHERE l.key=e.key AND l.op='drop' AND l.status='applied' AND l.why LIKE ?))"
                         " ORDER BY date", (WHY + "%",)).fetchall():
        pages = [s["url"] for s in json.loads(r["sources"] or "[]") if s.get("url") in own and host(s["url"]) in sites
                 and host(s["url"]) not in ONCE]
        if pages:
            out.append((r, pages))
    return out


def _due(con, shows: list[tuple]) -> list[str]:
    had = {u: (at, gone) for u, at, gone in con.execute("SELECT url, at, gone FROM page_checks")}
    soon = time.strftime("%Y-%m-%d", time.localtime(time.time() + SOON_DAYS * 86400))
    first, rest = [], []
    for r, pages in shows:
        for u in pages:
            at, gone = had.get(u, (0, None))
            if at < time.time() - (AGAIN if gone else SOON if r["date"] <= soon else LATER):
                (first if gone else rest).append(u)
    return list(dict.fromkeys(first + rest))


def _others(r, pages: list[str]) -> list[str]:
    return [s.get("url") or s.get("type") for s in json.loads(r["sources"] or "[]")
            if s.get("url") not in pages and host(s.get("url")) not in ONCE]


def _several_prices(con, shows: list[tuple]) -> None:
    """The pages just read that sell at several prices: kept in what their source says (`db.from_prices` does the rest)."""
    alone = {r[0] for r in con.execute("SELECT url FROM venue_pages WHERE events=1")}
    for r, pages in shows:
        if not any(u in LOWEST and u in alone for u in pages):
            continue
        now = con.execute("SELECT sources FROM events WHERE key=?", (r["key"],)).fetchone()
        srcs = json.loads(now["sources"] or "[]") if now else []
        for s in srcs:
            if s.get("url") in LOWEST and s["url"] in alone:
                s["says"] = {**(s.get("says") or {}), "price": LOWEST[s["url"]]}
        con.execute("UPDATE events SET sources=? WHERE key=?", (json.dumps(srcs, ensure_ascii=False), r["key"]))


def crawl(con, limit: int = PER_DAY, log=print) -> dict:
    ensure(con)
    review.ensure_schema(con)
    con.commit()
    shows = _shows(con)
    by_host = defaultdict(list)
    for u in _due(con, shows):
        if len(by_host[host(u)]) < PER_HOST and limit > 0:
            by_host[host(u)].append(u)
            limit -= 1
    seen: dict[str, str] = {}
    with ThreadPoolExecutor(venues.WORKERS) as pool:
        for got in pool.map(look_host, [us for us in by_host.values() if us]):
            seen |= got
    _several_prices(con, shows)
    now = time.time()
    for u, s in seen.items():
        if s != "?":
            con.execute("INSERT INTO page_checks VALUES (?,?,?) ON CONFLICT(url) DO UPDATE SET at=excluded.at,"
                        " gone=CASE WHEN excluded.gone IS NULL THEN NULL ELSE COALESCE(page_checks.gone, excluded.gone) END",
                        (u, now, now if s == "gone" else None))
    con.commit()
    n = {"pages": len(seen), "gone": sum(s == "gone" for s in seen.values()), "hidden": 0, "doubts": 0, "back": 0}
    since = dict(con.execute("SELECT url, gone FROM page_checks WHERE gone IS NOT NULL"))
    for r, pages in shows:
        if r["fit"] == 0:
            if any(seen.get(u) == "ok" for u in pages):
                for (i,) in con.execute("SELECT rowid FROM review_log WHERE key=? AND op='drop' AND status='applied' AND why LIKE ?",
                                        (r["key"], WHY + "%")).fetchall():
                    review.undo(con, i)
                n["back"] += 1
                log(f"    vuelve: {r['date']} {r['title']}")
        elif any(u in seen for u in pages) and all(since.get(u, now) <= now - AGAIN for u in pages):
            if not _others(r, pages):
                review.fix(con, r["key"], "fit", "0", f"{WHY} ({pages[0]})")
                n["hidden"] += 1
                log(f"    fuera: {r['date']} {r['title']} · {pages[0]}")
            elif not con.execute("SELECT 1 FROM review_log WHERE key=? AND why LIKE ?", (r["key"], WHY + "%")).fetchone():
                con.execute("INSERT INTO review_log VALUES (?,?,?,?,?,?,?,?,?,?,?)", (now, r["key"], "flag", None, None, None, None, "",
                            f"{WHY} ({pages[0]}), pero sale en otro sitio: ¿cancelado o cambiado de fecha?", "flag", r["title"]))
                n["doubts"] += 1
    con.commit()
    log(f"  páginas borradas: {n['pages']} revisadas, {n['gone']} ya no están; {n['hidden']} conciertos fuera,"
        f" {n['doubts']} dudas, {n['back']} de vuelta")
    return n
