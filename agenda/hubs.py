"""Pages people (and AI assistants) search for, beyond single shows (owner, 2026-12-06, GEO/SEO):

- site/org/<slug>/: one per directory organisation (venue, promoter, collective, festival, media):
  what it is, where, its styles and subgenres, its links, its upcoming and recent shows; schema.org
  MusicVenue or Organization.
- site/<province>/<style>/: "Conciertos de metal en Granada", where there are enough shows.
- site/estilo/<subgenre>/: "Conciertos de grindcore en España" (subgenres.py), nationwide; and
  site/estilo/: the index of styles and subgenres.
- site/grupo/<slug>/: a band's dates ("Avulsed Granada", "gira Ignite 2027": band + town is what people
  search most); schema.org MusicGroup with its events.

Which pages are indexed (in the sitemap, no `noindex`) is decided here, with memory in `seo_pages`
so a page doesn't flap in and out of the index (owner's thresholds, 2026-12-06):
- style × province and subgenre: 5+ shows in the next 90 days to enter, indexed while 3+;
- organisation: 1+ upcoming show, or 3+ in the last 180 days;
- band: 1+ upcoming show and 2+ counting the recent ones (a single date is the show's own page);
- province: while it has upcoming shows.
A page that existed once is still written later (noindex, "no hay conciertos próximos") instead of
disappearing: links shared or already indexed keep working.

None of this shows in the agenda itself (owner: no SEO-looking link blocks): these pages link to each
other where a link is natural (a show to its venue, a province to its styles).
"""
from __future__ import annotations

import datetime as dt
import json
import re
import time
from collections import Counter
from urllib.parse import urlsplit

from . import address, follow, subgenres
from .config import MERGED_STYLES, STYLES
from .db import is_jam

HORIZON = 90          # days ahead counted for style and subgenre pages
ENTER, STAY = 5, 3    # shows in HORIZON to enter the index / to stay in it
ORG_PAST = 180        # an organisation with 3+ shows in these past days stays indexed
LIST_MAX = 150        # shows listed on a hub page

STYLE_SLUG = {"metal": "metal", "punk": "punk", "postpunk": "post-punk",
              "indie": "indie", "rock": "rock", "flamenco": "flamenco", "jazz": "jazz",
              "electronica": "electronica", "folk": "folk", "hiphop": "hip-hop",
              "pop": "pop", "reggae": "reggae-ska", "latina": "latina", "clasica": "clasica"}
STYLE_TITLE = {"metal": "metal", "punk": "punk y hardcore", "postpunk": "post-punk y noise",
               "indie": "indie", "rock": "rock y garage", "flamenco": "flamenco",
               "jazz": "jazz y blues", "electronica": "electrónica", "folk": "folk y cantautor",
               "hiphop": "hip hop", "pop": "pop", "reggae": "reggae y ska", "latina": "música latina",
               "clasica": "música clásica"}
STYLE_SHORT = {"metal": "metal", "punk": "punk", "postpunk": "post-punk",
               "indie": "indie", "rock": "rock", "flamenco": "flamenco", "jazz": "jazz", "electronica": "electrónica",
               "folk": "folk", "hiphop": "hip hop", "pop": "pop", "reggae": "reggae", "latina": "latina", "clasica": "clásica"}
KIND_ES = {"venue": "Sala", "promoter": "Promotora", "collective": "Colectivo / centro social",
           "festival": "Festival", "media": "Medio / agenda"}
_PLACE = re.compile(r"(?:peque[ñn]o )?(bar|pub|caf[eé]|taberna|cervecer[ií]a|cocteler[ií]a|teatro|auditorio|parque|recinto|pabell[oó]n|carpa|chigre|club)\b", re.I)


def kind_es(o: dict) -> str:
    """What a place is, as its note begins: 'Bar pequeño de punk…' is a bar, not a 'Sala' (owner, 2026-12-28, Perro Andaluz)."""
    m = _PLACE.match(o["note"] or "") if o["kind"] == "venue" else None
    return m[1].capitalize() if m else KIND_ES.get(o["kind"], "Organización")


ORG_KINDS = ("promoter", "venue", "collective", "festival", "media")
# names in `artists` that aren't a band, or series of tribute/classical nights with no page of their own
ART_STOP = {"candlelight", "the-jazz-room", "varios", "varios-artistas", "invitados", "invitado-sorpresa",
            "artista-invitado", "artistas-invitados", "sorpresa", "tba", "por-confirmar", "dj", "djs", "dj-set",
            "dj-residente", "djs-residentes", "residentes", "jam-session", "jam", "open-mic", "micro-abierto",
            "musicos-invitados", "banda-invitada", "y-mas", "mas"}


def moved(to: str) -> str:
    """A page that sends to another at once; search engines take it as a redirect."""
    from .pages import SITE_URL
    u = SITE_URL + to
    return (f'<!doctype html><html lang="es"><meta charset="utf-8"><title>Agenda underground</title>'
            f'<link rel="canonical" href="{u}"><meta http-equiv="refresh" content="0; url=/{to}"><a href="/{to}">{u}</a></html>\n')


def deeper(s: str) -> str:
    """pages._head/FOOT link one level up ("../"); hub pages are two levels deep."""
    return s.replace('href="../', 'href="../../')


def _list(xs: list[str]) -> str:
    if len(xs) < 2:
        return "".join(xs)
    return ", ".join(xs[:-1]) + (" e " if xs[-1][:1].lower() in "ií" else " y ") + xs[-1]  # 'punk e indie'


def host(url: str | None) -> str:
    """'https://www.salarem.es/evento/x' → 'salarem.es'."""
    url = url or ""
    return (urlsplit(url if "://" in url else "//" + url).hostname or "").removeprefix("www.")


FRIENDS = {"zgzenvivo.es"}  # they offer us their RSS (owner, 2026-12-26: "como su web es non profit tiene sentido")


class Hubs:
    def recommends(self, source: dict) -> bool:
        """A show's source that is a venue's or promoter's own website, or a non-profit agenda like ours (FRIENDS): linked
        without nofollow (owner, 2026-12-23 and 2026-12-26)."""
        return source.get("type") == "web" and host(source.get("url")) in self.sites | FRIENDS

    def __init__(self, con, rows: list, today: str):
        from .pages import slug
        self.con, self.today = con, today
        self.end = (dt.date.fromisoformat(today) + dt.timedelta(days=HORIZON)).isoformat()
        self.rows = rows
        self.upcoming = [r for r in rows if r["date"] >= today]
        self.near = [r for r in self.upcoming if r["date"] <= self.end]
        self.sub = {r["key"]: subgenres.of_event(r) for r in rows}
        self.state = {r["path"]: dict(r) for r in con.execute("SELECT * FROM seo_pages")}
        self.now = time.time()
        # the websites of venues and promoters we read (not guides or press): show pages recommend them (`recommends`)
        self.sites = {host(v["site"]) for v in con.execute("SELECT site FROM venue_sites")} - {""}
        # organisations of the directory (and any that had a page before), with stable paths
        self.orgs, self.org_path = {}, {}
        q = ("SELECT * FROM orgs WHERE (fit>=2 AND COALESCE(country,'ES')='ES' AND kind IN (%s))"
             " OR id IN (%s) ORDER BY id" % (",".join("?" * len(ORG_KINDS)), ",".join(
                 str(int(p["kind"][4:])) for p in self.state.values() if (p["kind"] or "").startswith("org:")) or "0"))
        taken = {p: int(s["kind"][4:]) for p, s in self.state.items() if (s["kind"] or "").startswith("org:")}
        for o in con.execute(q, ORG_KINDS):
            o = dict(o)
            old = next((p for p, i in taken.items() if i == o["id"]), None)
            if old:
                path = old
            else:
                base = slug(o["name"])
                ps = slug(o["province"] or "")
                if ps and ps not in base:
                    base += "-" + ps
                path = f"org/{base}/"
                if path in taken or path in self.org_path.values():
                    path = f"org/{base}-{o['id']}/"
            self.orgs[o["id"]] = o
            self.org_path[o["id"]] = path
        self.ch = {}
        for c in con.execute("SELECT org_id, type, value FROM channels"):
            self.ch.setdefault(c["org_id"], {}).setdefault(c["type"], c["value"])
        self.org_ev: dict[int, list] = {}   # org id → [(event row, role)]
        self.venue_of: dict[str, int] = {}  # event key → venue org id
        self.hosted: dict[int, set] = {}    # org id → keys of the shows at it (org_ev keeps one role per show)
        self.organisers_of: dict[str, list] = {}  # event key → organiser org ids
        by_key = {r["key"]: r for r in rows}
        # every organisation's name: a show's venue and organisers are named in its schema.org data,
        # with their website or Instagram, even outside the directory (owner, 2026-12-07: Cadillac
        # Solitario, fit 1, organizer without url)
        self.names = {o["id"]: o["name"] for o in con.execute("SELECT id, name FROM orgs")}
        for oe in con.execute("SELECT org_id, event_key, role FROM org_events"):
            r = by_key.get(oe["event_key"])
            if r is None or oe["org_id"] not in self.names:
                continue
            if oe["org_id"] in self.orgs:
                lst = self.org_ev.setdefault(oe["org_id"], [])
                if all(x[0]["key"] != r["key"] for x in lst):
                    lst.append((r, oe["role"]))
            if oe["role"] == "venue":
                self.venue_of.setdefault(r["key"], oe["org_id"])
                self.hosted.setdefault(oe["org_id"], set()).add(r["key"])
            elif oe["role"] == "organiser":
                self.organisers_of.setdefault(r["key"], []).append(oe["org_id"])
        # a venue's page is about the shows at it: what its account announces elsewhere goes apart, saying where (owner,
        # 2026-12-29: Loop, a small bar, had shows of other places as its own)
        self.elsewhere: dict[int, list] = {}
        for oid, evs in self.org_ev.items():
            if (o := self.orgs[oid])["kind"] == "venue":
                self.elsewhere[oid] = [x for x in evs if not self.is_at(o, x[0])]
                self.org_ev[oid] = [x for x in evs if self.is_at(o, x[0])]
        address.ensure_schema(con)
        self.address = {r["org_id"]: r["address"] for r in con.execute("SELECT org_id, address FROM addresses")}
        self.indexed: dict[str, bool] = {}  # path → indexed, for every hub page written this build
        # bands: every spelling of a name (slug) together, the commonest spelling shown
        self.art: dict[str, list] = {}
        spell: dict[str, dict] = {}
        for r in rows:
            for a in dict.fromkeys(json.loads(r["artists"] or "[]")):
                k = slug(a)
                if len(k) < 3 or k in ART_STOP or k.startswith("tributo") or k.startswith("dj-") or is_jam(a):
                    continue
                if all(x["key"] != r["key"] for x in self.art.get(k, [])):
                    self.art.setdefault(k, []).append(r)
                spell.setdefault(k, {})[a] = spell.get(k, {}).get(a, 0) + 1
        self.words = follow.Words(self)  # the words that follow a page's shows on Telegram
        self.guides = None  # guides.py, set before `write`
        self.fests = None   # fests.py, the same
        self.art_name = {k: max(v, key=lambda a: (v[a], a != a.upper())) for k, v in spell.items()}

    def is_at(self, o: dict, r) -> bool:
        """Is this show, which a venue hosts or announces, at that venue? Its name may be spelt otherwise ('Sala Copérnico
        Madrid', the show's 'Sala Copérnico'); announced without saying where, it is at home."""
        from . import db
        from .cc import norm
        from .db import _near_venue, same_venue
        if r["key"] in self.hosted.get(o["id"], ()):
            return True
        if r["province"] and o["province"] and r["province"] != o["province"]:
            return False
        a, b = ({"venue": v, "city": "", "province": o["province"], "title": ""} for v in (r["venue"], o["name"]))
        words = lambda v: {w for w in re.findall(r"\w+", db._plain(v or "")) if norm(w)}
        x, y = words(r["venue"]), words(o["name"])  # 'LAUT' ↔ 'LAUT Concert'
        return not r["venue"] or same_venue(a, b) or _near_venue(a, b) or bool(x and y and (x <= y or y <= x))

    def address_of(self, r) -> str | None:
        """Street and number of a show's venue."""
        oid = self.venue_of.get(r["key"])
        return self.address.get(oid) if oid in self.orgs and self.is_at(self.orgs[oid], r) else None

    # --- index decisions -------------------------------------------------------------------------
    def _decide(self, path: str, kind: str, n: int, enter: int, stay: int) -> bool | None:
        """True/False = write the page (indexed or not); None = no page."""
        old = self.state.get(path)
        idx = n >= enter or bool(old and old["indexed"] and n >= stay)
        if old is None and not idx:
            return None
        if old is None or bool(old["indexed"]) != idx:
            self.con.execute("INSERT OR REPLACE INTO seo_pages VALUES (?,?,?,?,?)",
                             (path, kind, int(idx), old["first"] if old else self.now, self.now))
        self.indexed[path] = idx
        return idx

    def org_url(self, org_id) -> str | None:
        p = self.org_path.get(org_id)
        return f"/{p}" if p and p in self.indexed else None

    def org_link(self, org_id) -> str | None:
        """Where an organisation is: its page here, else its website, else its Instagram (Search
        Console, 2026-12-07: organizer without url)."""
        from .pages import SITE_URL
        u = self.org_url(org_id)
        if u:
            return SITE_URL + u[1:]
        ch = {r["type"]: r["value"] for r in self.con.execute(
            "SELECT type, value FROM channels WHERE org_id=? AND type IN ('web', 'instagram')"
            " ORDER BY type DESC", (org_id,))}
        if ch.get("web"):
            return ch["web"]
        return f"https://www.instagram.com/{ch['instagram']}/" if ch.get("instagram") else None

    def organizers(self, key: str) -> list[dict]:
        """schema.org organizers of a show: the organisations that organise it, in the directory or not."""
        out = []
        for oid in dict.fromkeys(self.organisers_of.get(key, [])):
            u = self.org_link(oid)
            out.append({"@type": "Organization", "name": self.names[oid], **({"url": u} if u else {})})
        return out

    def artist_url(self, name: str) -> str | None:
        from .pages import slug
        p = f"grupo/{slug(name)}/"
        return f"/{p}" if self.indexed.get(p) else None

    def style_url(self, prov: str, style: str) -> str | None:
        from .pages import slug
        p = f"{slug(prov)}/{STYLE_SLUG.get(style, style)}/"
        return f"/{p}" if self.indexed.get(p) else None

    def sub_url(self, k: str) -> str | None:
        p = f"estilo/{k}/"
        return f"/{p}" if self.indexed.get(p) else None

    # --- writing ---------------------------------------------------------------------------------
    def write(self, site, log=print) -> None:
        from .pages import slug
        con = self.con
        n_org = n_sty = n_sub = 0
        # organisations
        past_from = (dt.date.fromisoformat(self.today) - dt.timedelta(days=ORG_PAST)).isoformat()
        for oid, o in self.orgs.items():
            evs = self.org_ev.get(oid, [])
            up = sum(1 for r, _ in evs if r["date"] >= self.today)
            past = sum(1 for r, _ in evs if past_from <= r["date"] < self.today)
            in_dir = (o["fit"] or 0) >= 2 and (o["country"] or "ES") == "ES"
            ok = in_dir and (up >= 1 or past >= 3)
            path = self.org_path[oid]
            old = self.state.get(path)
            if not ok and old is None and not in_dir:
                continue
            if old is None or bool(old["indexed"]) != ok:
                con.execute("INSERT OR REPLACE INTO seo_pages VALUES (?,?,?,?,?)",
                            (path, f"org:{oid}", int(ok), old["first"] if old else self.now, self.now))
            self.indexed[path] = ok
        # style × province and subgenres: decided before writing, so pages can link to each other
        by_ps: dict[tuple, list] = {}
        by_sub: dict[str, list] = {}
        for r in self.near:
            for g in json.loads(r["genres"] or "[]"):
                if g in STYLE_SLUG and r["province"]:
                    by_ps.setdefault((r["province"], g), []).append(r)
            for k in self.sub[r["key"]]:
                by_sub.setdefault(k, []).append(r)
        style_pages = []
        known = {p for p, s in self.state.items() if s["kind"] == "style"}
        provs = {r["province"] for r in self.rows if r["province"]}
        for prov in sorted(provs):
            for g in STYLE_SLUG:
                path = f"{slug(prov)}/{STYLE_SLUG[g]}/"
                shows = by_ps.get((prov, g), [])
                if (shows or path in known) and self._decide(path, "style", len(shows), ENTER, STAY) is not None:
                    style_pages.append((prov, g, path, shows))
        # the pages of a style that went into another (/granada/hardcore/) send their readers to it
        for path in known:
            prov_slug, _, old = path.strip("/").partition("/")
            if old not in MERGED_STYLES:
                continue
            to = f"{prov_slug}/{STYLE_SLUG[MERGED_STYLES[old]]}/"
            to = to if any(p == to for _, _, p, _ in style_pages) else f"{prov_slug}/"
            if self.state[path]["indexed"]:
                con.execute("UPDATE seo_pages SET indexed=0, changed=? WHERE path=?", (self.now, path))
            self.indexed[path] = False
            (site / path).mkdir(parents=True, exist_ok=True)
            (site / path / "index.html").write_text(moved(to))
        sub_pages = []
        known = {p for p, s in self.state.items() if s["kind"] == "sub"}
        for k in subgenres.SUB:
            path = f"estilo/{k}/"
            shows = by_sub.get(k, [])
            if (shows or path in known) and self._decide(path, "sub", len(shows), ENTER, STAY) is not None:
                sub_pages.append((k, path, shows))
        # bands
        art_pages = []
        for k, shows in self.art.items():
            up = sum(1 for r in shows if r["date"] >= self.today)
            ok = up >= 1 and len(shows) >= 2
            path = f"grupo/{k}/"
            old = self.state.get(path)
            if not ok and old is None:
                continue
            if old is None or bool(old["indexed"]) != ok:
                con.execute("INSERT OR REPLACE INTO seo_pages VALUES (?,?,?,?,?)",
                            (path, "art", int(ok), old["first"] if old else self.now, self.now))
            self.indexed[path] = ok
            art_pages.append((k, path))
        for path, st in self.state.items():  # a band no longer in any show: its page stays, noindex
            if st["kind"] == "art" and path not in self.indexed:
                if st["indexed"]:
                    con.execute("UPDATE seo_pages SET indexed=0, changed=? WHERE path=?", (self.now, path))
                self.indexed[path] = False
                art_pages.append((path[6:-1], path))
        con.commit()
        n_art = 0
        for k, path in art_pages:
            d = site / path
            d.mkdir(parents=True, exist_ok=True)
            (d / "index.html").write_text(self._artist_page(k, path))
            n_art += 1
        for oid, o in self.orgs.items():
            path = self.org_path[oid]
            if path in self.indexed:
                d = site / path
                d.mkdir(parents=True, exist_ok=True)
                (d / "index.html").write_text(self._org_page(o, path))
                n_org += 1
        for prov, g, path, shows in style_pages:
            d = site / path
            d.mkdir(parents=True, exist_ok=True)
            (d / "index.html").write_text(self._style_page(prov, g, path, shows))
            n_sty += 1
        for k, path, shows in sub_pages:
            d = site / path
            d.mkdir(parents=True, exist_ok=True)
            (d / "index.html").write_text(self._sub_page(k, path, shows))
            n_sub += 1
        (site / "estilo").mkdir(exist_ok=True)
        (site / "estilo" / "index.html").write_text(self._styles_index(by_ps, by_sub))
        self.indexed["estilo/"] = True
        log(f"  fichas: {n_org} organizaciones, {n_art} grupos, {n_sty} estilo×provincia, {n_sub} subgéneros"
            f" ({sum(self.indexed.values())} indexables)")

    # --- pieces ----------------------------------------------------------------------------------
    def _show_list(self, shows: list, with_prov: bool = False, no_place: bool = False, no_city: bool = False) -> str:
        from .pages import DAY_END, day_head, e, page_id, place, title_of, with_night
        out, cur = [], None
        for r in shows[:LIST_MAX]:
            if r["date"] != cur:
                cur = r["date"]
                out.append(DAY_END + day_head(cur))
            where = "" if no_place else place(r) if with_prov else ", ".join(x for x in (r["venue"], None if no_city and r["venue"] else r["city"]) if x)
            where = with_night(r, where)
            tags = [subgenres.label(k) for k in self.sub.get(r["key"], [])]
            out.append(f'<li><span class="t">{e(r["time"] or "")}</span><span><a href="/e/{e(page_id(r["key"]))}">'
                       f'{e(title_of(r))}</a><span class="m">{e(where)}'
                       f'{" · " if where and tags else ""}{e(", ".join(tags))}</span></span></li>')
        return ("".join(out) + DAY_END)[len(DAY_END):] if out else ""

    def _orgs_for(self, prov: str | None, test) -> list[tuple[dict, int]]:
        """Directory organisations (in `prov`, if given) with shows passing `test`, most shows first."""
        out = []
        for oid, evs in self.org_ev.items():
            o = self.orgs[oid]
            if (o["fit"] or 0) < 2 or (prov and o["province"] != prov):
                continue
            n = sum(1 for r, _ in evs if r["date"] >= self.today and test(r))
            if n:
                out.append((o, n))
        return sorted(out, key=lambda x: (-x[1], x[0]["name"].lower()))

    def _style_places(self, prov: str, g: str) -> list[tuple[dict, int]]:
        """Where a style is played most in a province (owner, 2026-12-29, instead of a page per style of /madrid/salas/): the
        places with 2+ of its shows, the recent ones and the ones to come; [] when fewer than 3 places."""
        out = []
        for oid, evs in self.org_ev.items():
            o = self.orgs[oid]
            if (o["fit"] or 0) >= 2 and o["province"] == prov and o["kind"] != "festival":
                n = sum(1 for r, _ in evs if self.is_at(o, r) and g in json.loads(r["genres"] or "[]"))
                if n >= 2:
                    out.append((o, n))
        return sorted(out, key=lambda x: (-x[1], x[0]["name"].lower()))[:20] if len(out) >= 3 else []

    def _org_links(self, orgs: list[tuple[dict, int]], limit: int = 30) -> str:
        from .pages import e
        items = []
        for o, n in orgs[:limit]:
            url = self.org_url(o["id"])
            name = f'<a href="{e(url)}">{e(o["name"])}</a>' if url else e(o["name"])
            items.append(f'<li>{name} <span class="m">{e(kind_es(o).lower())}'
                         f'{", " + e(o["city"]) if o["city"] else ""} · {n}</span></li>')
        return f'<ul class="orgs">{"".join(items)}</ul>' if items else ""

    def _ld(self, ld: dict) -> str:
        return f'<script type="application/ld+json">{json.dumps(ld, ensure_ascii=False).replace("</", "<\\/")}</script>\n'

    def _page(self, title: str, desc: str, path: str, ld: dict | None, body: str, crumb: str,
              bc: list[tuple[str, str]] = ()) -> str:
        """`bc`: breadcrumb trail below the home page, (name, path), the page itself last."""
        from .pages import FOOT, SITE_URL, _head, _page_ld, crumb_ld
        url = SITE_URL + path
        extra = (self._ld(ld) if ld else "") + _page_ld(url, self.today)
        extra += crumb_ld([("Agenda underground", SITE_URL)] + [(n, SITE_URL + p) for n, p in bc])
        if not self.indexed.get(path):
            extra += '<meta name="robots" content="noindex">\n'
        foot = FOOT
        # links in `crumb` and `body` are already written for two levels deep
        return (deeper(_head(title, desc, url, extra)) +
                f'<header data-nosnippet><a href="../../">Agenda <span>underground</span></a><span class="crumb">{crumb}</span></header>\n<main>\n'
                + body + deeper(foot))

    def _org_page(self, o: dict, path: str) -> str:
        from .pages import SITE_URL, e, event_ld, night_order, slug
        oid = o["id"]
        evs = sorted(self.org_ev.get(oid, []), key=lambda x: (x[0]["date"], night_order(x[0])))
        up = [r for r, _ in evs if r["date"] >= self.today]
        past = [r for r, _ in evs if r["date"] < self.today][::-1]
        fest = self.fests and self.fests.of_org.get(oid)  # its edition of several days, all in one (fests.py)
        ch = self.ch.get(oid, {})
        web, ig = ch.get("web"), ch.get("instagram")
        kind = kind_es(o)
        where = ", ".join(x for x in (o["city"], o["province"] if o["province"] != o["city"] else None) if x)
        styles: dict[str, int] = {}
        subs: dict[str, int] = {}
        for r, _ in evs:
            for g in json.loads(r["genres"] or "[]"):
                if g in STYLE_TITLE:
                    styles[g] = styles.get(g, 0) + 1
            for k in self.sub[r["key"]]:
                subs[k] = subs.get(k, 0) + 1
        for g in json.loads(o["genres"] or "[]"):
            if g in STYLE_TITLE:
                styles.setdefault(g, 0)
        st = [STYLE_SHORT[g] for g, _ in sorted(styles.items(), key=lambda x: -x[1])][:5]
        sg = [subgenres.label(k) for k, _ in sorted(subs.items(), key=lambda x: -x[1])][:6]
        lead = f'{kind}{" en " + where if where else ""}.'
        if o["note"]:
            # a festival's page has said where and when just above
            lead = ("" if fest else lead + " ") + o["note"].rstrip(".") + "."
        facts = []
        if st:
            facts.append(f"Estilos: {_list(st)}" + (f" (sobre todo {_list(sg)})" if sg else "") + ".")
        if not fest:
            facts.append(f"{len(up)} concierto{'s' if len(up) != 1 else ''} próximo{'s' if len(up) != 1 else ''} en la agenda."
                         if up else "Ahora no tiene conciertos próximos en la agenda.")
        links = []
        if web:
            links.append(f'<a class="btn" href="{e(web)}" rel="noopener" target="_blank">Web</a>')
        if ig:
            links.append(f'<a class="btn" href="https://www.instagram.com/{e(ig)}/" rel="noopener" target="_blank">Instagram</a>')
        q = e(o["name"])
        links.append(f'<a class="btn main" href="../../?q={q}">Ver en la agenda</a>')
        if o["province"]:
            links.append(f'<a class="btn" href="../../{e(slug(o["province"]))}/">Conciertos en {e(o["province"])}</a>')
        if self.guides:
            links.append(self.guides.button(o))
        if o["kind"] == "venue":
            return self._venue_page(o, path, lead, st, sg, up, past, links)
        hosted = [r for r, role in evs if role != "venue" and r["venue"] and r["date"] >= self.today]
        at = sorted({r["venue"] for r in hosted})
        body = (f'<h1 class="big">{e(o["name"])}</h1><p class="lead">{e(lead)}</p>'
                f'<p class="lead">{e(" ".join(facts))}'
                f'{" Organiza en " + e(_list(at[:6])) + "." if at and o["kind"] != "venue" and not fest else ""}</p>'
                f'<nav class="go">{"".join(links)}</nav>' + self._follow_org(o, [r for r, _ in evs], up))
        if fest:
            body = body.replace(f'<h1 class="big">{e(o["name"])}</h1>', f'<h1 class="big">{e(self.fests.full(fest))}</h1>'
                                f'<p class="lead">{e(self.fests.lead(fest))}</p>{self.fests.tickets(fest)}', 1) + self.fests.block(fest)
        if rest := [r for r in up if not fest or self.fests.of.get(r["key"]) is not fest]:
            body += (f"<h2>{'Más conciertos' if fest else 'Próximos conciertos'}</h2>"
                     f"{self._show_list(rest, with_prov=o['kind'] != 'venue', no_place=o['kind'] == 'venue')}")
        recent = [r for r in past if r["date"] >= (dt.date.fromisoformat(self.today) - dt.timedelta(days=ORG_PAST)).isoformat()]
        if recent:
            body += (f"<h2>Conciertos recientes</h2>"
                     f"{self._show_list(sorted(recent[:12], key=lambda r: r['date']), with_prov=o['kind'] != 'venue', no_place=o['kind'] == 'venue')}")
        other = sorted((r for r, _ in self.elsewhere.get(oid, []) if r["date"] >= self.today), key=lambda r: (r["date"], night_order(r)))
        if other:
            body += f"<h2>También anuncia, en otros sitios</h2>{self._show_list(other, with_prov=True)}"
        url = SITE_URL + path
        same = [x for x in (web, f"https://www.instagram.com/{ig}/" if ig else None) if x]
        typ = "MusicVenue" if o["kind"] == "venue" else "Festival" if o["kind"] == "festival" else "Organization"
        ld = {"@context": "https://schema.org", "@type": typ if typ != "Festival" else "Organization",
              "name": o["name"], "url": url, **({"sameAs": same} if same else {}),
              **({"description": o["note"]} if o["note"] else {}),
              ("address" if o["kind"] == "venue" else "areaServed"): (
                  {"@type": "PostalAddress", "addressLocality": o["city"] or "", "addressRegion": o["province"] or "",
                   "addressCountry": "ES"} if o["kind"] == "venue" else (o["province"] or "España")),
              "event": ([self.fests.ld(fest, url)] if fest else []) + [event_ld(r, self) for r in rest[:20]]}
        if not ld["event"]:
            del ld["event"]
        title = f"{o['name']}{' (' + (o['city'] or o['province']) + ')' if (o['city'] or o['province']) else ''}"
        desc = f"{lead} {' '.join(facts)}"[:300]
        crumb = (f'› <a href="../../{e(slug(o["province"]))}/">{e(o["province"])}</a> › {e(o["name"])}'
                 if o["province"] else f"› {e(o['name'])}")
        bc = ([(o["province"], slug(o["province"]) + "/")] if o["province"] else []) + [(o["name"], path)]
        if fest:
            return self._page(f"{self.fests.title(fest)} · Agenda underground", self.fests.lead(fest), path, ld, body, crumb, bc)
        return self._page(f"{title}: conciertos · Agenda underground", desc, path, ld, body, crumb, bc)

    def _venue_page(self, o: dict, path: str, lead: str, st: list, sg: list, up: list, past: list, links: list) -> str:
        """What who looks for a venue by its name wants (owner, 2027-01-02: "mejoremos las fichas de las salas"; Google showed El
        Estallido 105 times for one click): where it is and what is on this week, first; the rest, after its shows."""
        from .pages import SITE_URL, cut, day_short, directions, e, event_ld, night_order, title_of
        oid, name, city = o["id"], o["name"], o["city"] or o["province"] or ""
        street = self.address.get(oid)
        where = ", ".join(x for x in (street, city) if x)
        week_end = (dt.date.fromisoformat(self.today) + dt.timedelta(days=6)).isoformat()
        week, later = [r for r in up if r["date"] <= week_end], [r for r in up if r["date"] > week_end]
        # the note often says what it is: 'Bar de rock y pizza…' after 'Bar en Burgos' says it twice
        what = (o["note"] or "").rstrip(". ")
        what = what + "." if what else lead
        style = f" Estilos: {_list(st)}" + (f" (sobre todo {_list(sg)})" if sg else "") + "." if st else ""
        place = (f'<p class="where">{e(where)} <a href="{e(directions(name, street, city))}" rel="noopener nofollow" target="_blank">Cómo llegar ↗</a></p>'
                 if street else f'<p class="where">{e(", ".join(x for x in (o["city"], o["province"] if o["province"] != o["city"] else None) if x))}</p>')
        own = [x for x in links if 'rel="noopener"' in x]
        body = (f'<h1 class="big">{e(name)}</h1>{place}<p class="lead">{e(what + style)}</p>'
                + (f'<nav class="go">{"".join(own)}</nav>' if own else ""))
        show = lambda rows: self._show_list(rows, no_place=True)
        if week:
            body += f"<h2>Esta semana</h2>{show(week)}"
        if later:
            body += f"<h2>{'Más adelante' if week else 'Próximos conciertos'}</h2>{show(later)}"
        if not up:
            body += '<p class="lead none">Ahora no tenemos conciertos suyos en la agenda.</p>'
        body += f'{self._follow_org(o, up + past, up)}<nav class="go">{"".join(x for x in links if x not in own)}</nav>'
        since = (dt.date.fromisoformat(self.today) - dt.timedelta(days=ORG_PAST)).isoformat()
        if recent := [r for r in past if r["date"] >= since][:12]:
            body += f"<h2>Conciertos recientes</h2>{show(sorted(recent, key=lambda r: r['date']))}"
        other = sorted((r for r, _ in self.elsewhere.get(oid, []) if r["date"] >= self.today), key=lambda r: (r["date"], night_order(r)))
        if other:
            body += f"<h2>También anuncia, en otros sitios</h2>{self._show_list(other, with_prov=True)}"
        ch = self.ch.get(oid, {})
        same = [x for x in (ch.get("web"), f"https://www.instagram.com/{ch['instagram']}/" if ch.get("instagram") else None) if x]
        ld = {"@context": "https://schema.org", "@type": "MusicVenue", "name": name, "url": SITE_URL + path, **({"sameAs": same} if same else {}),
              **({"description": o["note"]} if o["note"] else {}),
              "address": {"@type": "PostalAddress", **({"streetAddress": street} if street else {}), "addressLocality": o["city"] or "",
                          "addressRegion": o["province"] or "", "addressCountry": "ES"},
              **({"event": [event_ld(r, self) for r in up[:20]]} if up else {})}
        # search results: who plays next and where it is, not what kind of place it is
        nexts = [f"{re.sub(r'^\w+ ', '', day_short(r['date']))}, {cut(title_of(r), 45)}" for r in up[:2]]
        desc = ((f"Próximos conciertos: {'; '.join(nexts)}. " if len(nexts) > 1 else f"Próximo concierto: {nexts[0]}. " if nexts else "")
                + (f"Está en {where}. " if where else "") + what)
        town = f", {city}" if city and city.lower() not in name.lower() else ""
        title = f"{name}{town}: {'próximos ' if up else ''}conciertos{' y dirección' if street else ''}"
        from .pages import slug
        crumb = (f'› <a href="../../{e(slug(o["province"]))}/">{e(o["province"])}</a> › {e(name)}' if o["province"] else f"› {e(name)}")
        bc = ([(o["province"], slug(o["province"]) + "/")] if o["province"] else []) + [(name, path)]
        return self._page(f"{title} · Agenda underground", desc, path, ld, body, crumb, bc)

    def _follow_org(self, o: dict, shows: list, up: list) -> str:
        """Its shows on Telegram, by its name or, for a place, as its shows write it ('Moon', 'Sala Moon')."""
        place = o["kind"] == "venue"
        prov = o["province"] if place and o["province"] in follow.PROV else None
        spelt = [v for v, _ in Counter(r["venue"] for r in shows if r["venue"]).most_common(2)] if place else []
        q = self.words.find([o["name"], *spelt], up or shows, prov)
        if not q:  # no words of its own: its province's shows
            return follow.button(f"Avísame por Telegram de los conciertos en {o['province']}", "provincia",
                                 [o["province"]]) if o["province"] in follow.PROV else ""
        return follow.button(f"Avísame por Telegram de los conciertos {'en' if place else 'de'} {o['name']}",
                             "sala" if place else "promotora", [prov] if prov else [], q=q)

    def _artist_page(self, k: str, path: str) -> str:
        from .pages import SITE_URL, e, event_ld, night_order, slug
        shows = sorted(self.art.get(k, []), key=lambda r: (r["date"], night_order(r)))
        name = self.art_name.get(k) or k.replace("-", " ").title()
        up = [r for r in shows if r["date"] >= self.today]
        past = [r for r in shows if r["date"] < self.today][::-1][:12]
        towns = list(dict.fromkeys(r["city"] or r["province"] for r in up if r["city"] or r["province"]))
        styles: dict[str, int] = {}
        subs: dict[str, int] = {}
        for r in shows:
            for g in json.loads(r["genres"] or "[]"):
                if g in STYLE_TITLE:
                    styles[g] = styles.get(g, 0) + 1
            for s in self.sub[r["key"]]:
                subs[s] = subs.get(s, 0) + 1
        st = [STYLE_SHORT[g] for g, _ in sorted(styles.items(), key=lambda x: -x[1])][:3]
        sg = [subgenres.label(s) for s, _ in sorted(subs.items(), key=lambda x: -x[1])][:4]
        if up:
            n = len(up)
            lead = (f"{n} concierto{'s' if n != 1 else ''} próximo{'s' if n != 1 else ''} de {name} en España"
                    + (f": {_list(towns[:8])}" + (" y más" if len(towns) > 8 else "") if towns else "") + ".")
        else:
            lead = f"Ahora no hay conciertos próximos de {name} en la agenda."
        if st or sg:
            lead += f" {_list(sg or st).capitalize()}."
        body = (f'<h1 class="big">{e(name)}: conciertos</h1><p class="lead">{e(lead)}</p>'
                f'<nav class="go"><a class="btn main" href="../../?q={e(name)}">Ver en la agenda</a></nav>'
                + (follow.button(f"Avísame por Telegram cuando toque {name}", "grupo", q=q) if (q := self.words.find([name], shows)) else ""))
        if up:
            body += f"<h2>Próximos conciertos</h2>{self._show_list(up, with_prov=True)}"
        if past:
            body += f"<h2>Conciertos recientes</h2>{self._show_list(past[::-1], with_prov=True)}"
        venues = []
        for r in up:
            oid = self.venue_of.get(r["key"])
            if oid and (u := self.org_url(oid)) and (u, self.orgs[oid]["name"]) not in venues:
                venues.append((u, self.orgs[oid]["name"]))
        if venues:
            body += ('<h2>Salas</h2><ul class="orgs">'
                     + "".join(f'<li><a href="{e(u)}">{e(n)}</a></li>' for u, n in venues[:20]) + "</ul>")
        ld = {"@context": "https://schema.org", "@type": "MusicGroup", "name": name, "url": SITE_URL + path,
              **({"genre": sg or st} if (sg or st) else {}),
              **({"event": [event_ld(r, self) for r in up[:20]]} if up else {})}
        desc = lead[:300]
        title = f"{name}: conciertos{' en ' + _list(towns[:3]) if towns and len(towns) <= 3 else ''} · Agenda underground"
        return self._page(title, desc, path, ld, body, f"› {e(name)}", [(name, path)])

    def _style_page(self, prov: str, g: str, path: str, shows: list) -> str:
        from .pages import SITE_URL, e, page_id, slug
        name = STYLE_TITLE[g]
        n = len(shows)
        subs: dict[str, int] = {}
        for r in shows:
            for k in self.sub[r["key"]]:
                fam = {"metal", "punk"}
                if subgenres.SUB[k][1] == g or (g in fam and subgenres.SUB[k][1] in fam):
                    subs[k] = subs.get(k, 0) + 1
        sg = [subgenres.label(k) for k, _ in sorted(subs.items(), key=lambda x: -x[1])[:6]]
        orgs = self._orgs_for(prov, lambda r: g in json.loads(r["genres"] or "[]"))
        venues = [o["name"] for o, _ in orgs if o["kind"] == "venue"][:4]
        places = self._style_places(prov, g)
        rest = [x for x in orgs if x[0]["id"] not in {o["id"] for o, _ in places}]
        salas = self.guides and self.guides.url(prov, "venue")
        where = ""
        if places:
            where = (f'<h2 id="salas">Salas de {e(name)} en {e(prov)}</h2>'
                     f'<p class="lead">Las salas, bares y centros sociales donde más se programa, con el número de conciertos de {e(name)} que llevan en los últimos meses y los que tienen por delante: '
                     f'para ir de concierto o para buscar dónde tocar.</p>{self._org_links(places)}'
                     + (f'<nav class="go"><a class="btn" href="{e(salas)}">Todas las salas de {e(prov)}</a></nav>' if salas else ""))
        if n:
            lead = (f"{n} concierto{'s' if n != 1 else ''} de {name} en {prov} en los próximos {HORIZON} días"
                    + (f", sobre todo en {_list(venues)}" if venues else "") + "."
                    + (f" Subgéneros: {_list(sg)}." if sg else ""))
        else:
            lead = f"Ahora no hay conciertos de {name} próximos en {prov} en la agenda."
        others = []
        for g2 in STYLE_SLUG:
            u = self.style_url(prov, g2)
            if u and g2 != g:
                others.append(f'<li><a href="{e(u)}">{e(STYLE_TITLE[g2].capitalize())}</a></li>')
        body = (f'<h1 class="big">Conciertos de {e(name)} en {e(prov)}</h1><p class="lead">{e(lead)}</p>'
                f'<nav class="go"><a class="btn main" href="../../?prov={e(slug(prov))}&amp;estilo={e(g)}">Abrir en la agenda</a>'
                f'<a class="btn" href="../">Todos los conciertos en {e(prov)}</a>'
                + (f'<a class="btn" href="#salas">Salas de {e(name)}</a>' if places else "") + "</nav>"
                + follow.button(f"Avísame por Telegram de los conciertos de {name} en {prov}", "estilo", [prov], [g])
                + self._show_list(shows)
                + where + (f"<h2>{'Otras salas y promotoras' if places else 'Salas y promotoras'}</h2>{self._org_links(rest)}" if rest else "")
                + (f'<h2>Otros estilos en {e(prov)}</h2><ul class="provs">{"".join(others)}</ul>' if others else ""))
        ld = {"@context": "https://schema.org", "@type": "ItemList", "name": f"Conciertos de {name} en {prov}",
              "itemListElement": [{"@type": "ListItem", "position": i + 1, "url": f"{SITE_URL}e/{page_id(r['key'])}"}
                                  for i, r in enumerate(shows[:100])]}
        # "salas punk madrid" is searched too (owner, 2026-12-29)
        return self._page(f"Conciertos {'y salas ' if places else ''}de {name} en {prov} · Agenda underground", lead[:300], path, ld, body,
                          f'› <a href="../">{e(prov)}</a> › {e(name.capitalize())}',
                          [(prov, slug(prov) + "/"), (name.capitalize(), path)])

    def _sub_page(self, k: str, path: str, shows: list) -> str:
        from .pages import SITE_URL, e, page_id, slug
        name, parent, _ = subgenres.SUB[k]
        n = len(shows)
        provs: dict[str, int] = {}
        for r in shows:
            if r["province"]:
                provs[r["province"]] = provs.get(r["province"], 0) + 1
        top = sorted(provs.items(), key=lambda x: -x[1])
        lead = (f"{n} concierto{'s' if n != 1 else ''} de {name} en España en los próximos {HORIZON} días"
                + (f": {_list([f'{p} ({c})' for p, c in top[:6]])}" if top else "") + "."
                if n else f"Ahora no hay conciertos de {name} próximos en la agenda.")
        keys = {r["key"] for r in shows}
        orgs = self._orgs_for(None, lambda r: r["key"] in keys)
        parent_links = "".join(
            f'<a class="btn" href="{e(u)}">{e(STYLE_TITLE[parent].capitalize())} en {e(p)}</a>'
            for p, _ in top[:4] if parent in STYLE_TITLE and (u := self.style_url(p, parent)))
        body = (f'<h1 class="big">Conciertos de {e(name)} en España</h1><p class="lead">{e(lead)}</p>'
                f'<nav class="go"><a class="btn main" href="../../?q={e(name)}">Abrir en la agenda</a>{parent_links}</nav>'
                + (follow.button(f"Avísame por Telegram de los conciertos de {name}", "subgenero", q=name) if shows and self.words.find([name], shows) else "")
                + self._show_list(shows, with_prov=True)
                + (f"<h2>Salas y promotoras</h2>{self._org_links(orgs, 20)}" if orgs else ""))
        ld = {"@context": "https://schema.org", "@type": "ItemList", "name": f"Conciertos de {name} en España",
              "itemListElement": [{"@type": "ListItem", "position": i + 1, "url": f"{SITE_URL}e/{page_id(r['key'])}"}
                                  for i, r in enumerate(shows[:100])]}
        return self._page(f"Conciertos de {name} en España · Agenda underground", lead[:300], path, ld, body,
                          f'› <a href="../">Estilos</a> › {e(name)}', [("Estilos", "estilo/"), (name, path)])

    def _styles_index(self, by_ps: dict, by_sub: dict) -> str:
        from .pages import FOOT, SITE_URL, _head, _page_ld, crumb_ld, e
        url = SITE_URL + "estilo/"
        subs = sorted((k for k in subgenres.SUB if self.indexed.get(f"estilo/{k}/")),
                      key=lambda k: subgenres.label(k).lower())
        sub_html = "".join(f'<li><a href="{k}/">{e(subgenres.label(k))}</a> <span class="m">{len(by_sub.get(k, []))}</span></li>'
                           for k in subs)
        ps = sorted(((p, g) for (p, g) in by_ps if self.style_url(p, g)), key=lambda x: (STYLE_TITLE[x[1]], x[0]))
        style_html = "".join(f'<li><a href="{e(self.style_url(p, g))}">{e(STYLE_TITLE[g].capitalize())} en {e(p)}</a>'
                             f' <span class="m">{len(by_ps[(p, g)])}</span></li>' for p, g in ps)
        body = ('<header data-nosnippet><a href="../">Agenda <span>underground</span></a><span class="crumb">› Estilos</span></header><main>'
                '<h1 class="big">Conciertos por estilo</h1>'
                f'<p class="lead">Conciertos de los próximos {HORIZON} días, por subgénero y por '
                'estilo en cada provincia.</p>'
                + (f'<h2>Subgéneros</h2><ul class="provs">{sub_html}</ul>' if sub_html else "")
                + (f'<h2>Estilos por provincia</h2><ul class="orgs">{style_html}</ul>' if style_html else ""))
        return (_head("Conciertos por estilo · Agenda underground",
                      "Conciertos en España por estilo y subgénero: grindcore, stoner, techno, "
                      "free jazz… y por estilo en cada provincia.", url,
                      _page_ld(url, self.today) + crumb_ld([("Agenda underground", SITE_URL), ("Estilos", url)]))
                + body + FOOT)

    # --- for the rest of the site ------------------------------------------------------------------
    def prov_intro(self, name: str, shows: list) -> str:
        """The first words of a province's or town's page, the owner's own (2026-12-30): what there is first, then who we
        are. It began "fuera del circuito comercial", though over half of the shows are generalist."""
        styles: dict[str, int] = {}
        for r in shows:
            for g in json.loads(r["genres"] or "[]"):
                if g in STYLE_TITLE:
                    styles[g] = styles.get(g, 0) + 1
        st = [STYLE_SHORT[g] for g, _ in sorted(styles.items(), key=lambda x: -x[1])]
        kinds = f", de todos los estilos: {', '.join(st[:6])}…" if len(st) > 4 else f": {_list(st)}." if st else "."
        n = len(shows)
        return (f"{n} concierto{'s' if n != 1 else ''} en {name}{kinds} Conciertos en salas, en pequeños bares, en centros "
                "sociales o en espacios autogestionados, con especial cariño por lo independiente y lo underground.")

    def prov_styles(self, prov: str) -> str:
        from .pages import e
        items = [f'<li><a href="{e(u)}">{e(STYLE_TITLE[g].capitalize())}</a></li>'
                 for g in STYLE_SLUG if (u := self.style_url(prov, g))]
        return f'<h2>Por estilo</h2><ul class="provs">{"".join(items)}</ul>' if items else ""

    def tag_links(self, r) -> list[tuple[str, str | None]]:
        """(label, url or None) for a show's styles and subgenres."""
        out = []
        for g in json.loads(r["genres"] or "[]"):
            if g in STYLE_TITLE:
                out.append((STYLES[g], self.style_url(r["province"], g) if r["province"] else None))
        for k in self.sub.get(r["key"], []):
            out.append((subgenres.label(k), self.sub_url(k)))
        return out

    def sitemap_paths(self) -> list[str]:
        return [p for p, ok in sorted(self.indexed.items()) if ok]

    def llms(self) -> str:
        from .pages import SITE_URL
        subs = sorted((k for k in subgenres.SUB if self.indexed.get(f"estilo/{k}/")), key=lambda k: subgenres.label(k))
        out = [f"\n## Por estilo\n\n- [Conciertos por estilo]({SITE_URL}estilo/): subgéneros y estilos por provincia."]
        out += [f"- [Conciertos de {subgenres.label(k)} en España]({SITE_URL}estilo/{k}/)" for k in subs]
        n_org = sum(1 for p, ok in self.indexed.items() if ok and p.startswith("org/"))
        n_art = sum(1 for p, ok in self.indexed.items() if ok and p.startswith("grupo/"))
        out.append(f"\n## Salas y promotoras\n\nCada una de las {n_org} salas, promotoras, colectivos y festivales "
                   f"activos tiene su ficha en `{SITE_URL}org/<nombre>/` (qué es, dónde, estilos, enlaces y "
                   "próximos conciertos); están enlazadas desde la página de su provincia.")
        out.append(f"\n## Grupos\n\n{n_art} grupos con varias fechas tienen página con su gira: "
                   f"`{SITE_URL}grupo/<nombre>/`, enlazada desde cada uno de sus conciertos.")
        return "\n".join(out) + "\n"
