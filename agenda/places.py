"""Coordinates of the towns where events happen, for the public API's "near a place" queries.

Towns are located once with Nominatim (OpenStreetMap's geocoder: free, at most one request per
second, results must be cached and attributed — https://operations.osmfoundation.org/policies/nominatim/)
and kept in the `places` table. A town that can't be found, or is found far from its province, falls
back to the province's centre (`geo.lonlat_centres`), marked as such so callers know it is coarse.
"""
from __future__ import annotations

import json
import math
import re
import time
import unicodedata
import urllib.parse
import urllib.request

from .config import USER_AGENT_CC

NOMINATIM = "https://nominatim.openstreetmap.org/search"
GAP = 1.1                # seconds between requests (policy: max 1/s)
MAX_LOOKUPS = 60         # new towns per build; the rest wait for the next one
RETRY_DAYS = 30          # a town not found is tried again after this
MAX_KM_FROM_PROVINCE = 160
ATTRIBUTION = "Coordenadas: © OpenStreetMap contributors (ODbL), vía Nominatim"

SCHEMA = """
CREATE TABLE IF NOT EXISTS places (
    key TEXT PRIMARY KEY,          -- norm(city)|province
    city TEXT, province TEXT,
    lat REAL, lon REAL,            -- NULL when not found
    looked_at REAL
);
"""


def key(city: str | None, province: str | None) -> str:
    return f"{_fold(city)}|{province or ''}"


def _fold(s: str | None) -> str:
    """Lowercase, no accents or punctuation. Not cc.norm: it drops 'la'/'el' ('La Laguna')."""
    s = unicodedata.normalize("NFKD", (s or "").lower())
    return re.sub(r"[^a-z0-9]+", "", "".join(c for c in s if not unicodedata.combining(c)))


def km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(a))


def _variants(city: str) -> list[str]:
    """'Bilbao-Bilbo' → ['Bilbao-Bilbo', 'Bilbao', 'Bilbo']; 'Alacant/Alicante' likewise."""
    out = [city]
    parts = [p.strip() for p in re.split(r"\s*[/-]\s*", city) if len(p.strip()) > 2]
    if len(parts) > 1:
        out += parts
    return out


def _lookup(city: str, province: str, centre: tuple[float, float] | None) -> tuple[float, float] | None:
    for q in _variants(city):
        url = NOMINATIM + "?" + urllib.parse.urlencode(
            {"q": f"{q}, {province}, España", "countrycodes": "es", "format": "jsonv2", "limit": 1})
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT_CC, "Accept-Language": "es"})
        time.sleep(GAP)
        with urllib.request.urlopen(req, timeout=15) as r:
            hits = json.load(r)
        if hits:
            lat, lon = float(hits[0]["lat"]), float(hits[0]["lon"])
            if not centre or km(lat, lon, *centre) <= MAX_KM_FROM_PROVINCE:
                return lat, lon
    return None


def update(con, log=print) -> int:
    """Locate the towns of upcoming events not looked up yet. Returns how many were found."""
    from .geo import lonlat_centres
    con.executescript(SCHEMA)
    centres = lonlat_centres()
    known = {r["key"]: r for r in con.execute("SELECT key, lat, looked_at FROM places")}
    todo, seen = [], set()
    for r in con.execute(
            "SELECT city, province, COUNT(*) n FROM events WHERE date>=date('now','-1 day') AND city<>''"
            " AND province IS NOT NULL GROUP BY city, province ORDER BY n DESC"):
        k = key(r["city"], r["province"])
        old = known.get(k)
        if k in seen or (old and (old["lat"] is not None or time.time() - old["looked_at"] < RETRY_DAYS * 86400)):
            continue
        seen.add(k)
        todo.append((k, r["city"], r["province"]))
    found = tried = 0
    for k, city, prov in todo[:MAX_LOOKUPS]:
        try:
            try:
                hit = _lookup(city, prov, centres.get(prov))
            except OSError:  # Nominatim times out now and then: one more try after a pause
                time.sleep(10)
                hit = _lookup(city, prov, centres.get(prov))
        except Exception as e:  # slow or down: must not stop the build; the rest wait for the next one
            log(f"  · lugares: {type(e).__name__}: {e}")
            break
        con.execute("INSERT OR REPLACE INTO places (key, city, province, lat, lon, looked_at) VALUES (?,?,?,?,?,?)",
                    (k, city, prov, hit and hit[0], hit and hit[1], time.time()))
        con.commit()
        tried += 1
        found += bool(hit)
    if todo:
        log(f"  lugares: {tried} buscados, {found} encontrados, {len(todo) - tried} para otro día")
    return found


def coords(con) -> tuple[dict[str, tuple[float, float]], dict[str, tuple[float, float]]]:
    """(towns: key → (lat, lon), provinces: name → (lat, lon))."""
    from .geo import lonlat_centres
    con.executescript(SCHEMA)
    towns = {r["key"]: (r["lat"], r["lon"]) for r in con.execute("SELECT key, lat, lon FROM places WHERE lat IS NOT NULL")}
    return towns, lonlat_centres()
