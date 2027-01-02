"""One page for a festival of several days (owner, 2027-01-02: "Sí, empieza"; Google's figures showed people searching for
'Drums of War 2027', 'Festivalino', 'Pintor Rock' and each day with a page of its own).

A festival of our directory has it in its organisation's page (two pages for one festival would compete); any other, in
site/festival/<name>/, without the year, so that next year's edition finds it known. The days keep their pages, which lead here.

Which shows are a festival: one name in a province, on 2+ days within SPAN, at two places at most and hardly more than a show
a day. A cycle around town (Inverfest) or an opera on for a week isn't one. The name must say so: 'fest', a festival of the
network, the year or edition in it, or 'Name: a long bill'.
"""
from __future__ import annotations

import datetime as dt
import json
import re
from collections import Counter

from . import follow
from .db import EDITION, FEST, _head, _key
from .hubs import _list, moved
from .tickets import best, is_free, is_pass

SPAN = 5  # days from the first to the last, without a gap: of a cycle we may know only some of its dates
# a tour's two nights, a yearly concert; and the festivals of months ('Festival de Jazz de Barcelona'), of which we'd say they last two days
NOT_ONE = re.compile(r"\b(?:tour|gira|conciertos?|orquesta|temporada|ciclo)\b|^festival (?:internacional )?del? ", re.I)


def _name(title: str) -> str:
    """'XX Viña Rock 2027 (día 1): Porretas' → 'Viña Rock'."""
    s = re.sub(r"\b20\d\d\b", " ", EDITION.sub(" ", re.split(r"[:(|]| · ", title or "")[0]))
    s = re.sub(r"\s+(?:vol\.?\s*(?:\d+|[IVX]+)?|[IVX])$", "", re.sub(r"\s+", " ", s).strip(" -–,"), flags=re.I)
    return s.strip(" -–,")


def _bare(h: str) -> str:
    return re.sub(r"^festival(?:de)?|(?:festival|fest)$", "", h) or h


def _same(a: str, b: str) -> bool:
    return _bare(a) == _bare(b) or min(len(a), len(b)) >= 8 and (a.startswith(b) or b.startswith(a))


class Fests:
    """Decided before the organisations' pages are written (they show their edition), written by `write`."""

    def __init__(self, H):
        from .pages import night_order, slug
        self.H = H
        self.of: dict[str, dict] = {}      # show key → its festival
        self.of_org: dict[int, dict] = {}  # organisation → its edition to come
        self.own: dict[str, dict] = {}     # path → a festival with a page of its own
        known: dict[str, list] = {}
        for o in H.con.execute("SELECT id, name, province, fit FROM orgs WHERE kind='festival' AND fit>=1"):
            known.setdefault(o["province"], []).append((_head(o["name"]), o["id"]))
        groups: dict[tuple, list] = {}
        for r in H.rows:
            if r["province"] and len(h := _head(r["title"] or "")) >= 3:
                groups.setdefault((h, r["province"]), []).append(r)
        for (h, prov), rows in groups.items():
            days = sorted({r["date"] for r in rows})
            if len(days) < 2 or days[-1] < H.today or len(rows) > 1.5 * len(days):
                continue
            a, b = dt.date.fromisoformat(days[0]), dt.date.fromisoformat(days[-1])
            if (b - a).days >= SPAN or len(days) <= (b - a).days or len({_key(r["venue"]) for r in rows if r["venue"]} - {h}) > 2:
                continue
            org = next((i for n, i in known.get(prov, []) if n and _same(n, h)), None)
            if not (org or any(self._says(r) for r in rows)):
                continue
            name = Counter(_name(r["title"]) for r in rows).most_common(1)[0][0]
            if NOT_ONE.search(name):
                continue
            f = {"name": name, "year": days[-1][:4], "province": prov, "a": a, "b": b, "days": days,
                 "rows": sorted(rows, key=lambda r: (r["date"], night_order(r))), "org": None}
            if org in H.orgs and (H.orgs[org]["fit"] or 0) >= 2 and org not in self.of_org:
                f["org"], self.of_org[org] = org, f
            else:
                path = f"festival/{slug(name)}/"
                if path in self.own:
                    path = f"festival/{slug(name)}-{slug(prov)}/"
                f["path"], self.own[path] = path, f
                H._decide(path, f"fest:{prov}", 1, 1, 1)
            for r in rows:
                self.of[r["key"]] = f
            f["open"] = self._undivided(f)

    @staticmethod
    def _says(r) -> bool:
        head, colon, _ = (r["title"] or "").partition(":")
        bill = json.loads(r["artists"] or "[]")
        if "+" in head or any(_key(a) == _head(head) for a in bill):  # a bill, or the band itself
            return False
        return bool(FEST.search(head) or re.search(r"\b20\d\d\b", head) and bill or EDITION.search(head) and len(bill) > 1
                    or colon and len(head.split()) > 1 and len(bill) >= 5)

    def url(self, r) -> str | None:
        f = self.of.get(r["key"])
        return f and (self.H.org_url(f["org"]) if f["org"] else "/" + f["path"])

    def button(self, r) -> str:
        """On the page of one of its days."""
        from .pages import e
        f, u = self.of.get(r["key"]), self.url(r)
        return f'<a class="btn main" href="{e(u)}">{e(self.full(f))}: todos los días y el cartel</a>' if u else ""

    @staticmethod
    def full(f: dict) -> str:
        return f"{f['name']} {f['year']}"

    def title(self, f: dict) -> str:
        from .pages import TITLE_MAX
        n = self.full(f)
        tries = [f"{n}: fechas, cartel y entradas", f"{n}: fechas y cartel", n]
        if not any(self._tickets(r) for r in f["rows"]):
            tries.pop(0)
        return next((t for t in tries if len(t) <= TITLE_MAX), n)

    @staticmethod
    def _tickets(r) -> str | None:
        t = best(r["sources"], r["price"])
        return None if t and is_pass(t) else t

    def _when(self, f: dict) -> str:
        from .pages import MONTHS, _and
        ds = [dt.date.fromisoformat(d) for d in f["days"]]
        last = f"{ds[-1].day} de {MONTHS[ds[-1].month - 1]} de {ds[-1].year}"
        if (ds[-1] - ds[0]).days + 1 == len(ds) > 2:
            return f"del {ds[0].day}{'' if ds[0].month == ds[-1].month else ' de ' + MONTHS[ds[0].month - 1]} al {last}"
        return "el " + _and([str(d.day) + ("" if d.month == ds[-1].month else f" de {MONTHS[d.month - 1]}") for d in ds[:-1]] + [last])

    def _where(self, f: dict) -> tuple[str | None, str | None]:
        """Its place (not the festival's own name given as one) and its town."""
        pick = lambda k: next(iter(Counter(v for r in f["rows"] if (v := r[k])).most_common(1)), (None,))[0]
        v = pick("venue")
        return (None if v and _same(_head(v), _head(f["name"])) else v), pick("city")

    def lead(self, f: dict) -> str:
        v, city = self._where(f)
        where = ", ".join(x for x in (v, None if v and city and _key(city) in _key(v) else city) if x) or f["province"]
        if city and _key(city) != _key(f["province"]) and _key(f["province"]) not in _key(where):
            where += f" ({f['province']})"
        price = next((r["price"] for r in f["rows"] if r["price"]), None)
        names = self._bands(f)
        return (f"{self.full(f)} se celebra {self._when(f)} en {where}."
                + (f" Toca{'n' if len(names) > 1 else ''} {', '.join(names[:8]) + ' y más' if len(names) > 8 else _list(names)}." if names else " El cartel todavía no lo tenemos.")
                + (f" Precio: {price.rstrip('.')}." if price else ""))

    @staticmethod
    def _bill(f: dict, r) -> list[str]:
        """Who plays that day, without the festival's own name given as a band."""
        h = _head(f["name"])
        return [a for a in json.loads(r["artists"] or "[]") if (k := _key(a)) and not (k in h and len(k) >= 8 or h in k)]

    def _undivided(self, f: dict) -> set[str]:
        """The days whose bill is the festival's, not theirs: sources give it whole, a few names more or less, to each day
        (owner, 2027-01-02: every band on every day of Drums of War, whose warm-up did have its own). Half of the shorter
        bill in another day's is enough; a band that plays twice isn't."""
        bills = {r["key"]: {_key(a) for a in self._bill(f, r)} for r in f["rows"]}
        alike = lambda a, b: min(len(a), len(b)) > 1 and 2 * len(a & b) >= min(len(a), len(b))
        day = {r["key"]: r["date"] for r in f["rows"]}
        return {k for k, b in bills.items() if any(day[k] != day[o] and alike(b, c) for o, c in bills.items())}

    def note(self, r) -> str:
        """On the page of a day whose bill is the whole festival's."""
        f = self.of.get(r["key"])
        return ('<p class="meta">Es el cartel de varios días: falta saber cuál toca cada grupo.</p>'
                if f and r["key"] in f["open"] else "")

    def _bands(self, f: dict, rows=None) -> list[str]:
        out: dict[str, str] = {}
        for r in f["rows"] if rows is None else rows:
            for a in self._bill(f, r):
                out.setdefault(_key(a), a)
        return list(out.values())

    def tickets(self, f: dict) -> str:
        """Its one link to buy; when each day has its own, they are on the days' pages."""
        from .pages import e
        tix = list(dict.fromkeys(t for r in f["rows"] if r["date"] >= self.H.today and (t := self._tickets(r))))
        what = "Reservar entrada gratis" if all(is_free(r["price"]) for r in f["rows"]) else "Comprar entradas"
        return f'<p class="tix"><a href="{e(tix[0])}" rel="noopener nofollow" target="_blank">{what} ↗</a></p>' if len(tix) == 1 else ""

    def block(self, f: dict) -> str:
        """Its days with who plays each one. When the bill isn't divided yet, all of it together and the days apart, without saying
        which days it is known for (owner, 2027-01-02: "«Artistas confirmados» queda mucho más orgánico… este formato es ladrillo
        total"): names in columns, not a paragraph of underlined ones."""
        from .pages import DAYS, MONTHS, day_head, e, page_id, with_night
        H = self.H
        def names(bands):
            return '<ul class="bands">' + "".join(
                f'<li><a href="{e(u)}">{e(a)}</a></li>' if (u := H.artist_url(a)) else f"<li>{e(a)}</li>" for a in bands) + "</ul>"
        page = lambda r: f'/e/{e(page_id(r["key"]))}'
        bands = self._bands(f)
        if f["open"] or not bands:
            out = (f'<h2>Artistas confirmados</h2>{names(bands)}<p class="lead">Falta saber qué día toca cada uno.</p>' if bands else "")
            days = ""
            for r in f["rows"]:
                d = dt.date.fromisoformat(r["date"])
                days += f'<a class="btn" href="{page(r)}">{DAYS[d.weekday()].capitalize()} {d.day} de {MONTHS[d.month - 1]}</a>'
            return f'{out}<h2>Días</h2><nav class="go days">{days}</nav>'
        out, cur = "<h2>Día a día</h2>", None
        for r in f["rows"]:
            if r["date"] != cur:
                out += ("</div></section>" if cur else "") + day_head(r["date"]).removesuffix('<ul class="more">') + "<div>"
                cur = r["date"]
            bill = self._bill(f, r)
            sub = " · ".join(x for x in (r["time"], with_night(r, r["venue"] or ""), r["price"]) if x)
            out += (names(bill) if bill else "<p>Grupos por confirmar</p>") + f'<p class="lead">{e(sub)}{" · " if sub else ""}<a href="{page(r)}">Ver este día</a></p>'
        return out + "</div></section>"

    def ld(self, f: dict, url: str) -> dict:
        from .pages import SITE_URL, event_ld, poster
        v, city = self._where(f)
        img = next((p for r in f["rows"] if (p := poster(r["image_url"]))), None) or SITE_URL + "og-noche.png"
        days = [event_ld(r, self.H) for r in f["rows"]]
        offer = next((d["offers"] for d in days if d.get("offers")), None)
        return {"@type": "Festival", "name": self.full(f), "url": url, "startDate": f["days"][0], "endDate": f["days"][-1],
                "eventAttendanceMode": "https://schema.org/OfflineEventAttendanceMode", "eventStatus": "https://schema.org/EventScheduled",
                "location": {"@type": "Place", "name": v or city or f["province"], "address": {
                    "@type": "PostalAddress", "addressLocality": city or "", "addressRegion": f["province"], "addressCountry": "ES"}},
                "image": [img], "description": self.lead(f),
                "organizer": {"@type": "Organization", "name": f["name"], "url": url},
                **({"performer": [{"@type": "MusicGroup", "name": a} for a in b]} if (b := self._bands(f)) else {}),
                **({"offers": offer} if offer else {}), "subEvent": days}

    def follow(self, f: dict) -> str:
        q = self.H.words.find([f["name"]], f["rows"])
        return follow.button(f"Avísame por Telegram de lo nuevo de {f['name']}", "festival", q=q) if q else ""

    def _page(self, path: str, f: dict) -> str:
        from .pages import POSTER_BUTTON, SITE_URL, e, poster, slug
        H, prov = self.H, f["province"]
        lead, url = self.lead(f), SITE_URL + path
        img = next((p for r in f["rows"] if (p := poster(r["image_url"]))), None)
        card = (f'<article class="card"><div><h1>{e(self.full(f))}</h1><p class="desc">{e(lead)}</p>{self.tickets(f)}</div>'
                + (f'{POSTER_BUTTON}<img src="{e(img)}" alt="Cartel" loading="lazy" onerror="this.parentNode.remove()"></button>' if img else "")
                + "</article>")
        go = (f'<a class="btn main" href="../../?prov={slug(prov)}&amp;desde={f["days"][0]}&amp;hasta={f["days"][-1]}&amp;q={e(f["name"])}">Ver en la agenda</a>'
              f'<a class="btn" href="/{slug(prov)}/">Conciertos en {e(prov)}</a>'
              + (f'<a class="btn" href="{e(u)}">Festivales en {e(prov)}</a>' if H.guides and (u := H.guides.url(prov, "festival")) else ""))
        return H._page(f"{self.title(f)} · Agenda underground", lead, path, {"@context": "https://schema.org", **self.ld(f, url)},
                       f'{card}<nav class="go">{go}</nav>{self.follow(f)}{self.block(f)}',
                       f'› <a href="/{slug(prov)}/">{e(prov)}</a> › {e(f["name"])}', [(prov, slug(prov) + "/"), (self.full(f), path)])

    def write(self, site, log=print) -> None:
        from .pages import slug
        for path, f in self.own.items():
            self._put(site, path, self._page(path, f))
        # one whose edition has passed, or that went into the directory, sends its readers on
        for path, s in self.H.state.items():
            if (s["kind"] or "").startswith("fest:") and path not in self.own:
                self.H._decide(path, s["kind"], 0, 1, 1)
                name = path.split("/")[1]
                org = next((i for i, f in self.of_org.items() if slug(f["name"]) == name), None)
                self._put(site, path, moved((self.H.org_url(org) or "/")[1:] if org else slug(s["kind"][5:]) + "/"))
        self.H.con.commit()
        log(f"  festivales de varios días: {len(self.own)} con página propia, {len(self.of_org)} en la de su organización")

    @staticmethod
    def _put(site, path: str, html: str) -> None:
        (site / path).mkdir(parents=True, exist_ok=True)
        (site / path / "index.html").write_text(html)

    def llms(self) -> str:
        from .pages import SITE_URL
        fs = sorted([*self.own.values(), *self.of_org.values()], key=lambda f: f["a"])
        out = [f"- [{self.full(f)}]({SITE_URL}{(f.get('path') or (self.H.org_url(f['org']) or '/')[1:])}): {self._when(f)}, "
               f"{self._where(f)[1] or f['province']}" for f in fs]
        return "\n## Festivales de varios días\n\n" + "\n".join(out) + "\n" if out else ""
