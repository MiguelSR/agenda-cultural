"""Build the static site: site/index.html (hand-written) + site/data.js (generated).

data.js sets window.AGENDA so the page also works when opened from disk (file://), where
fetch() of a JSON file is blocked.
"""
from __future__ import annotations

import datetime as dt
import json
from zoneinfo import ZoneInfo

from .config import PROVINCES, SITE, STYLES


def fill_places(con) -> None:
    """Events whose post didn't say where: take city/province from the announcing account."""
    for r in con.execute("SELECT key, sources, city FROM events WHERE province IS NULL").fetchall():
        for s in json.loads(r["sources"]):
            a = s.get("account") and con.execute(
                "SELECT city, province FROM accounts WHERE username=? AND province IS NOT NULL", (s["account"],)).fetchone()
            if a:
                con.execute("UPDATE events SET province=?, city=COALESCE(city, ?) WHERE key=?",
                            (a["province"], a["city"], r["key"]))
                break
    con.commit()


def _day(ts: float | None) -> str | None:
    return dt.datetime.fromtimestamp(ts).date().isoformat() if ts else None


def build(con, log=print) -> None:
    from .db import dedupe_events
    fill_places(con)
    n = dedupe_events(con)
    if n:
        log(f"  {n} eventos duplicados juntados")
    since = (dt.date.today() - dt.timedelta(days=1)).isoformat()
    events, index = [], {}
    # fit 0 (mainstream, tributes, party nights) is never shown: not shipped either (28% of the file)
    for r in con.execute("SELECT * FROM events WHERE date>=? AND COALESCE(fit, 1)>0 ORDER BY date, time", (since,)):
        index[r["key"]] = len(events)
        events.append({
            "k": r["key"].replace("|", "_"),  # stable id for a show's permalink (?e=)
            "d": r["date"], "t": r["time"], "ti": r["title"], "a": json.loads(r["artists"] or "[]"),
            "v": r["venue"], "c": r["city"], "p": r["province"], "g": json.loads(r["genres"] or "[]"),
            "pr": r["price"], "f": r["fit"], "de": r["description"], "im": r["image_url"],
            "s": [{"t": s["type"], "u": s["url"], "a": s.get("account")} for s in json.loads(r["sources"])],
        })
    from . import orgs
    directory = orgs.directory(con, since)
    orgs.snapshot(con, since)
    for o in directory:  # the organisation's events, as positions in `events` (shown when it's clicked)
        o["ev"] = [index[k] for k in o.pop("ek") if k in index]
    venues = [{"n": r["name"], "p": r["province"], "c": r["city"]} for r in
              con.execute("SELECT * FROM venues ORDER BY province, name")]
    data = {"built": dt.datetime.now(ZoneInfo("Europe/Madrid")).isoformat(timespec="minutes"), "styles": STYLES,
            "provinces": list(PROVINCES), "events": events, "directory": directory, "venues": venues}
    SITE.mkdir(exist_ok=True)
    (SITE / "data.js").write_text("window.AGENDA=" + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n")
    from . import pages
    pages.write(con, log)
    from . import network
    network.build(con, log)
    log(f"  web: {len(events)} eventos, {len(directory)} organizaciones en el directorio, {len(venues)} salas")
