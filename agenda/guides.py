"""Pages of the directory by province (owner, 2026-12-28: "salas de conciertos de asturias… quiero tu opinión real"; "empecemos por salas
y festivales"): site/<province>/salas/ and site/<province>/festivales/.

Only where there is something to tell: 5+ organisations to enter the index, 3 to stay (hubs.ENTER, STAY). Each one with its
town, what it is, its styles, its next show and its links: a bare list of names is worth nothing. Promoters are left for
later, if these work, and social centres too: in the directory they are mixed with collectives that have no place of their own.
"""
from __future__ import annotations

import datetime as dt
import json
import re

from .config import PROVINCES
from .hubs import ENTER, STAY, STYLE_SHORT, _list, kind_es
from .towns import ALIAS

KINDS = {"venue": "salas", "festival": "festivales"}
LABEL = {"venue": "Salas de conciertos", "festival": "Festivales"}
CLOSED = re.compile(r"\b(?:ahora|ya|actualmente|cuenta) cerrad[oa]|\bcerró\b|cierre definitivo", re.I)


def _initial(name: str) -> str:
    """'Sala El Tren' → 'T'."""
    from .cc import norm
    k = norm(name) or name
    return next((ch for ch in k if ch.isalnum()), "·").upper()


class Guides:
    """Decided before the organisations' pages are written (they link here), written by `write`."""

    def __init__(self, H):
        from .pages import slug
        self.H = H
        by: dict[tuple, list] = {}
        for oid, o in H.orgs.items():
            ch = H.ch.get(oid, {})
            if (o["kind"] in KINDS and (o["fit"] or 0) >= 2 and (o["country"] or "ES") == "ES" and o["province"]
                    and not CLOSED.search(o["note"] or "")
                    # nothing to go by: no website, no Instagram and no show in months
                    and (ch.get("web") or ch.get("instagram") or H.org_ev.get(oid))):
                by.setdefault((o["province"], o["kind"]), []).append(o)
        self.pages = {}  # (province, kind) → (path, its organisations)
        for prov in PROVINCES:
            for kind, sl in KINDS.items():
                orgs, path = by.get((prov, kind), []), f"{slug(prov)}/{sl}/"
                if H._decide(path, "guide", len(orgs), ENTER, STAY) is not None:
                    self.pages[prov, kind] = (path, orgs)

    def url(self, prov: str | None, kind: str) -> str | None:
        p = self.pages.get((prov, kind))
        return f"/{p[0]}" if p and self.H.indexed.get(p[0]) else None

    def button(self, o: dict) -> str:
        """On an organisation's page: the others of its kind in its province."""
        from .pages import e
        u = self.url(o["province"], o["kind"])
        return f'<a class="btn" href="{e(u)}">{e(LABEL[o["kind"]])} en {e(o["province"])}</a>' if u else ""

    def buttons(self, prov: str) -> str:
        from .pages import e
        return "".join(f'<a class="btn" href="{e(u)}">{e(LABEL[k])}</a>' for k in KINDS if (u := self.url(prov, k)))

    def index(self) -> str:
        """For the page of all provinces."""
        from .pages import e, slug
        out = ""
        for kind in KINDS:
            items = "".join(f'<li><a href="{e(self.url(p, kind))}">{e(p)}</a> <span class="m">{len(self.pages[p, kind][1])}</span></li>'
                            for p in sorted(PROVINCES, key=slug) if self.url(p, kind))
            out += f'<h2>{e(LABEL[kind])} por provincia</h2><ul class="provs">{items}</ul>' if items else ""
        return out

    def llms(self) -> str:
        from .pages import SITE_URL
        out = ""
        for kind in KINDS:
            items = "\n".join(f"- [{LABEL[kind]} en {p}]({SITE_URL}{self.pages[p, kind][0]}): {len(self.pages[p, kind][1])}"
                              for p in PROVINCES if self.url(p, kind))
            out += f"\n## {LABEL[kind]} por provincia\n\n{items}\n" if items else ""
        return out

    def _card(self, o: dict, up: list, town: bool) -> str:
        """One with shows ahead: a poster of its next ones (or its initial), what it is, its next show and, on a
        line of their own, its links. Owner, 2026-12-28, on two versions that were only text: "me genera estrés visual"."""
        from .pages import SITE_URL, cut, day_short, e, page_id, poster, title_of
        url, r, n = self.H.org_url(o["id"]), up[0], len(up) - 1
        img = next((u for x in up if (u := poster(x["image_url"]))), None)
        pic = (f'<span class="pic"><img src="{e(img.replace(SITE_URL, "/"))}" alt="" loading="lazy" decoding="async"></span>' if img else
               f'<span class="pic no" aria-hidden="true">{e(_initial(o["name"]))}</span>')
        name = f'<a class="n" href="{e(url)}">{e(o["name"])}</a>' if url else f'<b class="n">{e(o["name"])}</b>'
        where = f'<span class="w">{e(o["city"])}</span>' if town and o["city"] else ""
        note = f'<p>{e(cut(o["note"].rstrip(". "), 90))}</p>' if o["note"] else ""
        ch = self.H.ch.get(o["id"], {})
        links = "".join(f'<a href="{e(u)}" rel="noopener" target="_blank">{t}</a>' for t, u in (
            ("web", ch.get("web")), ("instagram", ch.get("instagram") and f"https://www.instagram.com/{ch['instagram']}/")) if u)
        return (f'<li>{pic}<div>{name}{where}{note}<p class="s"><b>{e(re.sub(r"^\w+ ", "", day_short(r["date"])))}</b> '
                f'<a href="/e/{e(page_id(r["key"]))}">{e(cut(title_of(r), 60))}</a>{f" y {n} más" if n else ""}</p>'
                f'{f"<p class=l>{links}</p>" if links else ""}</div></li>')

    def _line(self, o: dict, town: bool) -> str:
        """One without shows ahead: its name, and in two words what it is."""
        from .pages import e
        url = self.H.org_url(o["id"])
        name = f'<a href="{e(url)}">{e(o["name"])}</a>' if url else e(o["name"])
        kind = kind_es(o).lower() if o["kind"] == "venue" else ""
        styles = ", ".join([STYLE_SHORT[g] for g in json.loads(o["genres"] or "[]") if g in STYLE_SHORT][:3])
        what = " · ".join(x for x in (o["city"] if town else "", " de ".join(x for x in (kind, styles) if x)) if x)
        return f'<li>{name} <span class="m">{e(what)}</span></li>'

    def _block(self, orgs: list, up: dict, town: bool, more: str) -> str:
        cards = "".join(self._card(o, up[o["id"]], town) for o in orgs if up[o["id"]])
        lines = "".join(self._line(o, town) for o in orgs if not up[o["id"]])
        return ((f'<ul class="dir">{cards}</ul>' if cards else "") + (f'<h3 class="more">{more}</h3>' if cards and lines and more else "")
                + (f'<ul class="orgs dirs">{lines}</ul>' if lines else ""))

    def _page(self, prov: str, kind: str, path: str, orgs: list) -> str:
        from .pages import SITE_URL, e, night_order, slug
        H, n = self.H, len(orgs)
        up = {o["id"]: sorted((r for r, _ in H.org_ev.get(o["id"], []) if r["date"] >= H.today),
                              key=lambda r: (r["date"], night_order(r))) for o in orgs}
        town_of = lambda o: ALIAS.get(slug(o["city"] or ""), o["city"] or "").strip()
        towns: dict[str, list] = {}
        spelt: dict[str, str] = {}
        for o in orgs:
            towns.setdefault(slug(town_of(o)), []).append(o)
            spelt.setdefault(slug(town_of(o)), town_of(o))
        biggest = [spelt[k] for k in sorted(towns, key=lambda k: (-len(towns[k]), k)) if k][:4]
        label = f"{LABEL[kind]} en {prov}"
        if kind == "venue":
            title = f"{label}: dónde ver y dónde tocar"
            active = sum(1 for o in orgs if up[o["id"]])
            lead = (f"{n} salas, bares y otros espacios con música en directo en {prov}"
                    + (f" ({_list(biggest)}{'…' if len(towns) > len(biggest) else ''})" if len(biggest) > 1 else "")
                    + f"; {active} con conciertos próximos en la agenda. Qué programa cada sitio, su web y su Instagram: "
                    "para ir de concierto o para buscar dónde tocar con tu grupo.")
            by_name = lambda o: (-len(up[o["id"]]), o["name"].lower())
            body = "".join(f"<h2>{e(spelt[k] or 'Otros sitios')}</h2>{self._block(sorted(towns[k], key=by_name), up, False, 'Sin conciertos en la agenda ahora')}"
                           for k in sorted(towns, key=lambda k: (not k, -len(towns[k]), k)))
        else:
            today = dt.date.fromisoformat(H.today)
            title = f"Festivales de música en {prov} {today.year + (today.month >= 10)}"
            dated = sorted((o for o in orgs if up[o["id"]]), key=lambda o: up[o["id"]][0]["date"])
            rest = sorted((o for o in orgs if not up[o["id"]]), key=lambda o: o["name"].lower())
            lead = (f"{n} festivales de música en {prov}, sobre todo pequeños e independientes: dónde son, de qué estilos, "
                    f"su web y su Instagram. {len(dated) or 'Ninguno'} con fecha en la agenda.")
            body = ((f"<h2>Con fecha en la agenda</h2>{self._block(dated, up, True, "")}" if dated else "")
                    + (f"<h2>Sin fecha por ahora</h2>{self._block(rest, up, True, "")}" if rest else ""))
        other = next(k for k in KINDS if k != kind)
        go = (f'<a class="btn main" href="/{slug(prov)}/">Conciertos en {e(prov)}</a>'
              + (f'<a class="btn" href="{e(u)}">{e(LABEL[other])} en {e(prov)}</a>' if (u := self.url(prov, other)) else ""))
        near = "".join(f'<li><a href="{e(self.url(p, kind))}">{e(p)}</a></li>'
                       for p in sorted(PROVINCES, key=slug) if p != prov and self.url(p, kind))
        body = (f'<h1 class="big">{e(label)}</h1><p class="lead">{e(lead)}</p><nav class="go">{go}</nav>{body}'
                f'<p class="lead">¿Falta alguno o hay algo mal? <a href="/#acerca">Escríbenos</a>.</p>'
                + (f'<h2>{e(LABEL[kind])} en otras provincias</h2><ul class="provs">{near}</ul>' if near else ""))
        typ = "MusicVenue" if kind == "venue" else "Organization"
        ld = {"@context": "https://schema.org", "@type": "ItemList", "name": label, "numberOfItems": n, "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "item": {"@type": typ, "name": o["name"], **({"url": u} if (u := H.org_link(o["id"])) else {}),
             **({"address": {"@type": "PostalAddress", "addressLocality": o["city"] or "", "addressRegion": prov, "addressCountry": "ES"}}
                if kind == "venue" else {})}} for i, o in enumerate(sorted(orgs, key=lambda o: (-len(up[o["id"]]), o["name"].lower()))[:100])]}
        name = LABEL[kind].split()[0]
        return H._page(f"{title} · Agenda underground", lead, path, ld, body, f'› <a href="/{slug(prov)}/">{e(prov)}</a> › {e(name)}',
                       [(prov, slug(prov) + "/"), (name, path)])

    def write(self, site, log=print) -> None:
        for (prov, kind), (path, orgs) in self.pages.items():
            (site / path).mkdir(parents=True, exist_ok=True)
            (site / path / "index.html").write_text(self._page(prov, kind, path, orgs))
        self.H.con.commit()
        log(f"  salas y festivales por provincia: {len(self.pages)}")
