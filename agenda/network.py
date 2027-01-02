"""The network as a graph for the site's "Red" page: how discovery grew from the seeds.

Nodes are the relevant organisations (the directory: fit ≥ 2 in Spain), the seeds, and every account
on the Instagram discovery path from a seed to them (bands included), so "A mentioned B, B mentioned
C" can be followed. Each node has the day it entered (`orgs.found_at`) and the node that led to it:

  instagram  the account that @mentioned it (accounts.discovered_from)
  web        the website whose event pages named it as organiser (promoters.venues)
  listing    the organisation that announced or organised most of its events (event venues), or none
             (conciertos.club's venue directory)

Links: discovery (child → the node that led to it), mentions between nodes, and "shared events"
(an organiser and the venue hosting its events). Written to site/network.js, loaded only by that page.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import time

from . import geo
from .config import OWN_INSTAGRAM, SITE
from .orgs import ORG_KINDS, account_name, ensure_schema

SPACING = 8.5                                   # map units between nodes in a province's spiral
GOLDEN = math.pi * (3 - math.sqrt(5))
NO_PROVINCE = (840, 770)                        # bottom-right corner of the map (empty sea)

ORIGIN_GROUP = {"instagram": "ig", "site": "web", "organiser": "web", "cc": "list", "event": "list", None: "list"}


def _inside(x: float, y: float, rings: list) -> bool:
    hit = False
    for ring in rings:  # even-odd over all rings (islands, enclaves)
        for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
            if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
                hit = not hit
    return hit


def _edge_dist(x: float, y: float, rings: list) -> float:
    best = float("inf")
    for ring in rings:
        for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
            dx, dy = x2 - x1, y2 - y1
            t = max(0.0, min(1.0, ((x - x1) * dx + (y - y1) * dy) / (dx * dx + dy * dy or 1)))
            best = min(best, math.hypot(x - x1 - t * dx, y - y1 - t * dy))
    return best


def _inside_spiral(cx: float, cy: float, n: int, rings: list | None) -> tuple[list, float]:
    """n positions on a sunflower spiral around (cx, cy), earliest in the middle, keeping only points
    inside the province with a margin from its border; if they don't fit, the spacing shrinks until
    they do (owner, 2026-12-05: Madrid's 65 nodes spilled into Toledo and Guadalajara)."""
    spiral = lambda s, i: (cx + s * math.sqrt(i + (0.5 if i else 0)) * math.cos(i * GOLDEN),
                           cy + s * math.sqrt(i + (0.5 if i else 0)) * math.sin(i * GOLDEN))
    if not rings:
        return [spiral(SPACING, i) for i in range(n)], SPACING
    s = SPACING
    while True:
        margin, pts = min(4.0, 0.6 * s), []
        for i in range(n * 25):
            x, y = spiral(s, i)
            if _inside(x, y, rings) and _edge_dist(x, y, rings) >= margin:
                pts.append((x, y))
                if len(pts) == n:
                    return pts, s
        if s < 1.2:  # a tiny province with many nodes: give up on the margin rather than loop
            return (pts + [spiral(s, i) for i in range(n)])[:n], s
        s *= 0.9


def backfill_found(con) -> None:
    """`found_at` once per organisation: when its Instagram account was first read (classified), else
    when the organisation was created. History before 2026-11-30 exists only for Instagram."""
    for o in con.execute("SELECT id, created FROM orgs WHERE found_at IS NULL").fetchall():
        r = con.execute("SELECT MIN(COALESCE(classified_at, last_fetched)) FROM accounts WHERE org_id=?",
                        (o["id"],)).fetchone()[0]
        con.execute("UPDATE orgs SET found_at=? WHERE id=?", (min(x for x in (r, o["created"], time.time()) if x), o["id"]))
    con.commit()


SEEDS = ("seed", "pick")   # owner's seeds; venues Claude picked for the websites pilot


def _day(ts: float | None) -> str:
    return dt.date.fromtimestamp(ts or time.time()).isoformat()


def build(con, log=print) -> dict:
    ensure_schema(con)
    backfill_found(con)
    acc = {r["username"]: r for r in con.execute(
        "SELECT username, full_name, kind, fit, province, source, discovered_from, org_id,"
        " COALESCE(classified_at, last_fetched) AS t FROM accounts")}
    orgs = {r["id"]: r for r in con.execute("SELECT * FROM orgs")}
    seeds_sites = {r["org_id"] for r in con.execute("SELECT org_id FROM venue_sites WHERE auto=0 AND org_id IS NOT NULL")}
    events = {r[0]: r[1] for r in con.execute("SELECT org_id, COUNT(DISTINCT event_key) FROM org_events oe JOIN events e"
                                              " ON e.key=oe.event_key AND e.date>=date('now','-1 day') GROUP BY org_id")}
    nodes: dict[str, dict] = {}

    def org_node(oid: int) -> str:
        o = orgs[oid]
        nid = f"o{oid}"
        if nid not in nodes:
            igs = [a for a in acc.values() if a["org_id"] == oid]
            # two kinds of seed: the owner's (seeds.txt) and the venues Claude picked for the websites
            # pilot (venues.txt, 2026-11-30); an owner's venue that is in both counts as the owner's
            g = ("seed" if any(a["source"] == "seed" for a in igs) else "pick" if oid in seeds_sites
                 else ORIGIN_GROUP.get(o["origin"], "list"))
            nodes[nid] = {"id": nid, "n": o["name"], "k": o["kind"], "p": o["province"], "f": o["fit"], "g": g,
                          "t": _day(o["found_at"]), "e": events.get(oid, 0), "ig": igs[0]["username"] if igs else None,
                          "rel": bool((o["fit"] or 0) >= 2 and o["kind"] in ORG_KINDS)}
        return nid

    def acc_node(u: str) -> str:
        a = acc[u]
        if a["org_id"] in orgs:
            return org_node(a["org_id"])
        nid = f"a:{u}"
        if nid not in nodes:
            nodes[nid] = {"id": nid, "n": account_name(a["full_name"], u), "k": a["kind"], "p": a["province"],
                          "f": a["fit"], "g": "seed" if a["source"] == "seed" else "ig", "t": _day(a["t"]),
                          "e": 0, "ig": u, "rel": False}
        return nid

    # 1. Relevant organisations and seeds.
    for oid, o in orgs.items():
        # without a country nor a province: agencies from abroad that bring tours here (read, but not on a map of Spain; owner, 2027-01-02)
        if (o["fit"] or 0) >= 2 and o["kind"] in ORG_KINDS and (o["country"] or ("ES" if o["province"] else "")) == "ES":
            org_node(oid)
    for a in acc.values():
        if a["source"] == "seed" and a["org_id"] in orgs:
            org_node(a["org_id"])
    for oid in seeds_sites:
        if oid in orgs:
            org_node(oid)

    # 2. Who led to each node; Instagram ancestors are added up to the seed.
    parent: dict[str, str] = {}
    by_org_acc: dict[int, list] = {}
    for a in acc.values():
        if a["org_id"]:
            by_org_acc.setdefault(a["org_id"], []).append(a)
    site_org = {r["name"]: r["org_id"] for r in con.execute("SELECT name, org_id FROM venue_sites")}
    promoters = {}
    for r in con.execute("SELECT name, venues FROM promoters ORDER BY first_seen"):
        from .cc import norm
        from .orgs import clean_name
        promoters.setdefault(norm(clean_name(r["name"])), json.loads(r["venues"] or "[]"))
    hosts: dict[int, dict[int, int]] = {}
    for r in con.execute("SELECT v.org_id AS venue, o.org_id AS org, COUNT(*) AS n FROM org_events v JOIN org_events o"
                         " ON o.event_key=v.event_key AND o.role<>'venue' AND v.role='venue' AND o.org_id<>v.org_id"
                         " GROUP BY 1, 2"):
        hosts.setdefault(r["venue"], {})[r["org"]] = r["n"]

    todo = list(nodes)
    while todo:
        nid = todo.pop()
        node = nodes[nid]
        if node["g"] in SEEDS or nid in parent:
            continue
        p = None
        igs = [acc[nid[2:]]] if nid.startswith("a:") else by_org_acc.get(int(nid[1:]), [])
        # ours isn't an organisation that mentions others: what comes "from" it was given by hand, and has no path (owner,
        # 2027-01-01: La Plaza del Sexi "mentioned" by us, and we by Simón del Desierto)
        if any(a["discovered_from"] == OWN_INSTAGRAM for a in igs):
            node["hand"] = 1
            continue
        for a in igs:
            if a["discovered_from"] in acc and a["discovered_from"] != a["username"]:
                p = acc_node(a["discovered_from"])
                break
        if p is None and nid.startswith("o"):
            o = orgs[int(nid[1:])]
            if o["origin"] == "organiser":
                for site in promoters.get(o["key"], []):
                    if site_org.get(site) in orgs:
                        p = org_node(site_org[site])
                        break
            if p is None and hosts.get(o["id"]):
                best = max(hosts[o["id"]].items(), key=lambda x: x[1])[0]
                if best in orgs and (orgs[best]["fit"] or 0) >= 2:
                    p = org_node(best)
        if p and p != nid:
            parent[nid] = p
            if p not in todo:
                todo.append(p)
    for nid, p in parent.items():
        nodes[nid]["par"] = p

    # 3. Links, directed and many-to-many: every mention between two nodes (A → B, and B → A if it
    #    happened too), with the first post where it happened; the one that led to a node is marked
    #    as its discovery link. Web organisers link from the site that named them; organisers and the
    #    venues hosting their events are linked too ("shared events").
    first: dict[tuple, tuple] = {}
    for r in con.execute("SELECT username, shortcode, taken_at, mentions FROM posts ORDER BY taken_at"):
        for m in json.loads(r["mentions"] or "[]"):
            first.setdefault((r["username"], m.lower()), (r["taken_at"], r["shortcode"]))
    links: dict[tuple, dict] = {}

    def add(s_, t_, k, u=None, d=None):
        cur = links.get((s_, t_))
        if cur is None:
            links[(s_, t_)] = {"s": s_, "t": t_, "k": k, **({"u": u} if u else {}), **({"d": d} if d else {})}
        else:  # several accounts of one organisation: keep the earliest mention
            if d and (not cur.get("d") or d < cur["d"]):
                cur.update(u=u, d=d)
            if k == "d":
                cur["k"] = "d"
    ig_node = {}
    for nid in nodes:
        if nid.startswith("a:"):
            ig_node[nid[2:]] = nid
        else:
            for a in by_org_acc.get(int(nid[1:]), []):
                ig_node[a["username"]] = nid
    for r in con.execute("SELECT src, dst FROM edges"):
        s_, t_ = ig_node.get(r["src"]), ig_node.get(r["dst"])
        if s_ and t_ and s_ != t_:
            ev = first.get((r["src"], r["dst"]))
            add(s_, t_, "d" if parent.get(t_) == s_ else "m",
                f"https://www.instagram.com/p/{ev[1]}/" if ev else f"https://www.instagram.com/{r['src']}/",  # bio
                _day(ev[0]) if ev else None)
    promoter_url = {}
    for r in con.execute("SELECT name, urls FROM promoters ORDER BY first_seen"):
        from .cc import norm
        from .orgs import clean_name
        promoter_url.setdefault(norm(clean_name(r["name"])), (json.loads(r["urls"] or "[]") or [None])[0])
    def shown_event(org: int, venue: int) -> tuple:
        """The first event `org` announced or organised at `venue`: (url where it did, date)."""
        users = {a["username"] for a in by_org_acc.get(org, [])}
        for r in con.execute("SELECT e.date, e.sources FROM org_events o JOIN org_events v ON v.event_key=o.event_key"
                             " AND v.role='venue' JOIN events e ON e.key=o.event_key WHERE o.org_id=? AND v.org_id=?"
                             " AND o.role<>'venue' ORDER BY e.date", (org, venue)):
            srcs = json.loads(r["sources"])
            best = next((x for x in srcs if x.get("account") in users), None) or next(
                (x for x in srcs if x["type"] == "web"), None) or (srcs[0] if srcs else {})
            return best.get("url"), r["date"]
        return None, None

    # Why a link exists ("r"): mention (default, with the first post), host (announced or organised
    # shows at that venue, with the first one), web (named as organiser on that site's event page).
    for child, par in parent.items():
        if (par, child) not in links:
            o = orgs.get(int(child[1:])) if child.startswith("o") else None
            if o and o["origin"] == "organiser":
                add(par, child, "d", promoter_url.get(o["key"]))
                links[(par, child)]["r"] = "web"
            elif o and par.startswith("o"):
                u, d = shown_event(int(par[1:]), o["id"])
                add(par, child, "d", u, d)
                links[(par, child)]["r"] = "host"
            else:
                add(par, child, "d")
    for venue, orgs_n in hosts.items():
        for org, n in orgs_n.items():
            s_, t_ = f"o{org}", f"o{venue}"
            if s_ in nodes and t_ in nodes and (s_, t_) not in links and (t_, s_) not in links:
                u, d = shown_event(org, venue)
                add(s_, t_, "e", u, d)
                links[(s_, t_)]["r"] = "host"

    # Only the organisations we use are drawn (owner, 2026-11-30: a band like VOUL shouldn't appear).
    # Bands and other accounts on a discovery path are skipped: a node points to the nearest drawn
    # node up its path and keeps the skipped names in `via` ("La Trinchera → via VOUL → X").
    kept = {nid for nid, n in nodes.items() if n["rel"] or n["g"] in SEEDS}
    new_parent = {}
    for nid in kept:
        via, last, up, seen = [], nid, parent.get(nid), {nid}
        while up and up not in kept and up not in seen:
            seen.add(up); via.append(nodes[up]); last = up; up = parent.get(up)
        if up in kept:
            new_parent[nid] = up
            if via:
                nodes[nid]["via"] = [v["n"] for v in reversed(via)]
                # each step through them with its evidence, for "step by step" (owner, 2026-12-30)
                ids = [up, *(v["id"] for v in reversed(via)), nid]
                nodes[nid]["st"] = [{"ig": nodes[b]["ig"], **{k: l[k] for k in ("u", "d", "r") if (l := links.get((a, b), {})).get(k)}}
                                    for a, b in zip(ids, ids[1:])]
                if (up, nid) in links:  # it also mentioned it directly
                    links[(up, nid)]["k"] = "d"
                else:  # only through the band: a path link, not a mention
                    links[(up, nid)] = {"s": up, "t": nid, "k": "d", "v": 1}
            elif (up, nid) in links:
                links[(up, nid)]["k"] = "d"
    parent = new_parent
    nodes = {nid: n for nid, n in nodes.items() if nid in kept}
    for n in nodes.values():
        n.pop("par", None)
        if n["id"] in parent:
            n["par"] = parent[n["id"]]
    links = {k: l for k, l in links.items() if l["s"] in kept and l["t"] in kept}
    for l in links.values():  # a former discovery link that is now just a mention
        if l["k"] == "d" and parent.get(l["t"]) != l["s"]:
            l["k"] = "m"

    # A node can't appear before the one that led to it (estimated dates): pull it forward.
    def day(nid, seen=()):
        p = parent.get(nid)
        if p and p not in seen:
            nodes[nid]["t"] = max(nodes[nid]["t"], day(p, seen + (nid,)))
        return nodes[nid]["t"]
    for nid in nodes:
        day(nid)

    # 4. Positions: a sunflower spiral around each province's centre, the earliest in the middle, so
    #    the network visibly grows outwards. Nodes without a Spanish province go to a corner.
    m = geo.load()
    groups: dict[str, list[dict]] = {}
    for n in nodes.values():
        groups.setdefault(n["p"] if n["p"] in m["centre"] else "", []).append(n)
    rings = m.pop("_rings", {})
    for prov, members in groups.items():
        cx, cy = m["centre"].get(prov) or NO_PROVINCE
        members.sort(key=lambda n: (n["t"], -n["e"], n["n"].lower()))
        pts, s = _inside_spiral(cx, cy, len(members), rings.get(prov))
        for n, (x, y) in zip(members, pts):
            n["x"], n["y"] = round(x, 1), round(y, 1)
            if s < SPACING:  # a crowded province: smaller nodes (the page scales their radius by this)
                n["z"] = round(s / SPACING, 2)
    days = sorted({n["t"] for n in nodes.values()})
    if groups.get(""):
        m["noprov"] = [NO_PROVINCE[0], NO_PROVINCE[1] - SPACING * math.sqrt(len(groups[""])) - 10]
    con.execute("CREATE TABLE IF NOT EXISTS runs (name TEXT PRIMARY KEY, at REAL)")
    ran = con.execute("SELECT MAX(COALESCE((SELECT at FROM runs WHERE name='daily'), 0),"
                      " (SELECT MAX(found_at) FROM orgs))").fetchone()  # a run with older code records nothing
    out = {"days": days, "map": m, "nodes": list(nodes.values()),
           "links": list(links.values()),
           "explored": ran and ran[0] and dt.datetime.fromtimestamp(ran[0], dt.timezone.utc).isoformat(timespec="minutes")}
    (SITE / "network.js").write_text("window.NETWORK=" + json.dumps(out, ensure_ascii=False, separators=(",", ":")) + ";\n")
    log(f"  red: {len(nodes)} nodos, {len(links)} enlaces, {len(days)} días")
    return out
