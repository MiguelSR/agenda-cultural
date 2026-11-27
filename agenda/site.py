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


def sources(con, since: str) -> dict:
    """Per province: Instagram accounts read, conciertos.club page, radar.squat.net places, with the
    number of upcoming events each one contributed."""
    from .cc import base_url
    ig_count: dict[str, int] = {}
    radar_count: dict[tuple, int] = {}
    cc_count: dict[str, int] = {}
    for r in con.execute("SELECT province, sources FROM events WHERE date>=?", (since,)):
        for s in json.loads(r["sources"]):
            if s["type"] == "ig" and s.get("account"):
                ig_count[s["account"]] = ig_count.get(s["account"], 0) + 1
            elif s["type"] == "radar":
                k = (r["province"], s.get("account") or "?")
                radar_count[k] = radar_count.get(k, 0) + 1
            elif s["type"] == "cc" and r["province"]:
                cc_count[r["province"]] = cc_count.get(r["province"], 0) + 1
    out: dict[str, dict] = {}
    rows = con.execute("SELECT username, full_name, kind, province, fit, source, last_fetched FROM accounts"
                       " WHERE status='ok' AND province IS NOT NULL AND (fit>=1 OR source='seed')"
                       " AND COALESCE(country,'ES')='ES'")
    for r in rows:
        p = out.setdefault(r["province"], {"ig": [], "radar": [], "cc": None})
        p["ig"].append({"u": r["username"], "n": r["full_name"], "k": r["kind"], "f": r["fit"],
                        "e": ig_count.get(r["username"], 0),
                        "lf": dt.datetime.fromtimestamp(r["last_fetched"]).date().isoformat() if r["last_fetched"] else None})
    for (prov, place), n in radar_count.items():
        if prov:
            out.setdefault(prov, {"ig": [], "radar": [], "cc": None})["radar"].append({"n": place, "e": n})
    for prov in PROVINCES:
        if prov in cc_count:
            out.setdefault(prov, {"ig": [], "radar": [], "cc": None})["cc"] = {"u": base_url(prov)[0], "e": cc_count[prov]}
    for p in out.values():
        p["ig"].sort(key=lambda x: (-x["e"], -(x["f"] or 0), x["u"]))
        p["radar"].sort(key=lambda x: -x["e"])
    return out


def build(con, log=print) -> None:
    fill_places(con)
    since = (dt.date.today() - dt.timedelta(days=1)).isoformat()
    events = []
    for r in con.execute("SELECT * FROM events WHERE date>=? ORDER BY date, time", (since,)):
        events.append({
            "d": r["date"], "t": r["time"], "ti": r["title"], "a": json.loads(r["artists"] or "[]"),
            "v": r["venue"], "c": r["city"], "p": r["province"], "g": json.loads(r["genres"] or "[]"),
            "pr": r["price"], "f": r["fit"], "de": r["description"], "im": r["image_url"],
            "s": [{"t": s["type"], "u": s["url"], "a": s.get("account")} for s in json.loads(r["sources"])],
        })
    directory = []
    for r in con.execute("SELECT * FROM accounts WHERE status='ok' AND fit>=2 AND country='ES' AND kind IN"
                         " ('promoter','venue','collective','festival','media') ORDER BY province, kind, username"):
        directory.append({"u": r["username"], "n": r["full_name"], "k": r["kind"], "p": r["province"],
                          "c": r["city"], "g": json.loads(r["genres"] or "[]"), "f": r["fit"], "no": r["note"],
                          "fo": r["followers"]})
    venues = [{"n": r["name"], "p": r["province"], "c": r["city"]} for r in
              con.execute("SELECT * FROM venues ORDER BY province, name")]
    data = {"built": dt.datetime.now(ZoneInfo("Europe/Madrid")).isoformat(timespec="minutes"), "styles": STYLES,
            "provinces": list(PROVINCES), "events": events, "directory": directory, "venues": venues,
            "sources": sources(con, since)}
    SITE.mkdir(exist_ok=True)
    (SITE / "data.js").write_text("window.AGENDA=" + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n")
    log(f"  web: {len(events)} eventos, {len(directory)} cuentas en el directorio, {len(venues)} salas")
