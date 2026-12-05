"""Map of Spain's provinces for the network page, projected here so the page needs no map library.

Source: es-atlas 0.6.0 (TopoJSON, MIT licence, agenda/geo/). A simple projection is enough at this
scale: longitude scaled by cos(40°); the Canary Islands are moved into an inset below Andalucía.
Output is in a 1000-wide SVG coordinate space: one path per province and its centroid.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

from .cc import norm
from .config import PROVINCES

TOPO = Path(__file__).parent / "geo" / "es-provinces.json"
K = math.cos(math.radians(40))
CANARY_SHIFT = (7.0, 6.2)            # degrees moved east / north for the inset
ALIASES = {"illesbalears": "Baleares", "gibraltarterritorionoasociadoaningunaprovincia": None}


def _province(name: str) -> str | None:
    key = norm(name)
    if key in ALIASES:
        return ALIASES[key]
    ours = {norm(p): p for p in PROVINCES}
    for part in [name] + name.split("/"):
        if norm(part) in ours:
            return ours[norm(part)]
    return None


def _decode(topo: dict) -> list[list[tuple[float, float]]]:
    sx, sy = topo["transform"]["scale"]
    tx, ty = topo["transform"]["translate"]
    arcs = []
    for arc in topo["arcs"]:
        x = y = 0
        pts = []
        for dx, dy in arc:
            x += dx; y += dy
            pts.append((x * sx + tx, y * sy + ty))
        arcs.append(pts)
    return arcs


def _ring(arcs, idx: list[int]) -> list[tuple[float, float]]:
    out: list[tuple[float, float]] = []
    for i in idx:
        pts = arcs[i] if i >= 0 else arcs[~i][::-1]
        out.extend(pts[1:] if out else pts)
    return out


def _project(lon: float, lat: float, canary: bool) -> tuple[float, float]:
    if canary:
        lon, lat = lon + CANARY_SHIFT[0], lat + CANARY_SHIFT[1]
    return lon * K, -lat


def load() -> dict:
    """{'w', 'h', 'provinces': [{'p': name, 'd': svg path}], 'centre': {name: [x, y]}, 'inset': [x,y,w,h]}"""
    topo = json.loads(TOPO.read_text())
    arcs = _decode(topo)
    shapes = []
    for g in topo["objects"]["provinces"]["geometries"]:
        prov = _province(g["properties"]["name"])
        if not prov:
            continue
        polys = [g["arcs"]] if g["type"] == "Polygon" else g["arcs"]
        canary = prov in ("Las Palmas", "Santa Cruz de Tenerife")
        rings = [[_project(x, y, canary) for x, y in _ring(arcs, r)] for poly in polys for r in poly]
        shapes.append((prov, rings))
    xs = [x for _, rings in shapes for r in rings for x, _ in r]
    ys = [y for _, rings in shapes for r in rings for _, y in r]
    x0, y0, pad = min(xs), min(ys), 0.25
    scale = 1000 / (max(xs) - x0 + 2 * pad)
    tr = lambda x, y: ((x - x0 + pad) * scale, (y - y0 + pad) * scale)
    out = {"w": 1000, "h": round((max(ys) - y0 + 2 * pad) * scale), "provinces": [], "centre": {},
           "_rings": {}}  # map-unit polygons, for placing nodes inside (network.py removes it)
    canary_box = []
    for prov, rings in shapes:
        d, best, best_area = [], None, 0.0
        for r in rings:
            pts = [tr(x, y) for x, y in r]
            kept = [pts[0]] + [p for a, p in zip(pts, pts[1:]) if abs(p[0] - a[0]) + abs(p[1] - a[1]) > 0.6]
            if len(kept) < 3:
                continue
            d.append("M" + "L".join(f"{x:.1f},{y:.1f}" for x, y in kept) + "Z")
            out["_rings"].setdefault(prov, []).append(kept)
            area = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(kept, kept[1:] + kept[:1])) / 2
            if abs(area) > best_area:
                best_area, best = abs(area), kept
            if prov in ("Las Palmas", "Santa Cruz de Tenerife"):
                canary_box += kept
        out["provinces"].append({"p": prov, "d": "".join(d)})
        a = sum(p[0] * q[1] - q[0] * p[1] for p, q in zip(best, best[1:] + best[:1])) / 2
        cx = sum((p[0] + q[0]) * (p[0] * q[1] - q[0] * p[1]) for p, q in zip(best, best[1:] + best[:1])) / (6 * a)
        cy = sum((p[1] + q[1]) * (p[0] * q[1] - q[0] * p[1]) for p, q in zip(best, best[1:] + best[:1])) / (6 * a)
        out["centre"][prov] = [round(cx, 1), round(cy, 1)]
    if canary_box:
        bx = [p[0] for p in canary_box]; by = [p[1] for p in canary_box]
        out["inset"] = [round(min(bx) - 12), round(min(by) - 12), round(max(bx) - min(bx) + 24), round(max(by) - min(by) + 24)]
    return out


def lonlat_centres() -> dict[str, tuple[float, float]]:
    """Each province's centre in degrees, (lat, lon): the centroid of its largest ring (mainland or
    main island). Used to place events whose town couldn't be located."""
    topo = json.loads(TOPO.read_text())
    arcs = _decode(topo)
    out = {}
    for g in topo["objects"]["provinces"]["geometries"]:
        prov = _province(g["properties"]["name"])
        if not prov:
            continue
        polys = [g["arcs"]] if g["type"] == "Polygon" else g["arcs"]
        best, best_area = None, 0.0
        for poly in polys:
            r = _ring(arcs, poly[0])
            cross = [a[0] * b[1] - b[0] * a[1] for a, b in zip(r, r[1:] + r[:1])]
            area = sum(cross) / 2
            if abs(area) > best_area:
                best_area, best = abs(area), (r, cross, area)
        r, cross, area = best
        cx = sum((a[0] + b[0]) * c for a, b, c in zip(r, r[1:] + r[:1], cross)) / (6 * area)
        cy = sum((a[1] + b[1]) * c for a, b, c in zip(r, r[1:] + r[:1], cross)) / (6 * area)
        out[prov] = (round(cy, 4), round(cx, 4))
    return out
