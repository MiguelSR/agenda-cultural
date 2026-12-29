"""Pages for what people ask (owner, 2026-12-27: "dime conciertos en granada", any town; "dale a puntos 1 2 y 3"):

- site/<province>/<town>/: "Conciertos en Vigo", for towns that aren't named like their province (those have the
  province's page: Granada, Málaga). 5+ shows in 90 days to enter, indexed while 3+ (hubs.ENTER, STAY).
- <place>/hoy/ (today and tomorrow), <place>/este-fin-de-semana/ and <place>/<month>-<year>/, for provinces and
  towns with enough shows (BIG): decided by the size of the place, not by how many play that day, so they don't go
  in and out of the index. A day without shows says so and gives the next ones.

"Hoy" has tomorrow too, and every title says its dates: the site is built in the early morning, or later when GitHub's
clock is late, and a page still open or not yet built must not lie. A page that is no longer made (a month gone by, a
town without shows) sends its readers to its place's page.
"""
from __future__ import annotations

import calendar
import datetime as dt
from collections import Counter

from . import follow
from .db import _venue_bag
from .hubs import ENTER, HORIZON, STAY, _list, moved

BIG, BIG_STAY = 20, 12  # shows of a place in HORIZON for its pages by date / to keep them
MONTHS_AHEAD = 3        # this month and the next two
NEXT = 10               # the next shows, when there are none on the page's dates

# one town, several spellings (by slug); those named like their province are its own page
ALIAS = {"bilbao-bilbo": "Bilbao", "bilbo": "Bilbao", "pamplona-iruna": "Pamplona", "iruna": "Pamplona",
         "iruna-pamplona": "Pamplona", "donostia": "San Sebastián", "san-sebastian-donostia": "San Sebastián",
         "donostia-san-sebastian": "San Sebastián", "vitoria": "Vitoria-Gasteiz", "gasteiz": "Vitoria-Gasteiz",
         "palma-de-mallorca": "Palma", "castello": "Castellón", "castello-de-la-plana": "Castellón",
         "castellon-de-la-plana": "Castellón", "las-palmas-de-gran-canaria": "Las Palmas", "la-coruna": "A Coruña",
         "coruna": "A Coruña", "jerez": "Jerez de la Frontera", "elx": "Elche", "elche-elx": "Elche", "elx-elche": "Elche",
         "alacant": "Alicante", "alicante-alacant": "Alicante", "xixon": "Gijón", "gijon-xixon": "Gijón",
         "santiago": "Santiago de Compostela", "orense": "Ourense", "gerona": "Girona", "lerida": "Lleida",
         "hospitalet-de-llobregat": "L'Hospitalet de Llobregat", "alcoi": "Alcoy", "alcoy-alcoi": "Alcoy",
         "sagunt": "Sagunto", "tarrasa": "Terrassa", "gandia": "Gandia"}


def place_title(name: str) -> str:
    """As people ask it (owner, 2026-12-27: nobody searches "conciertos independientes en…"), the longest that isn't cut."""
    from .pages import TITLE_MAX
    t = f"Conciertos en {name}"
    return next(x for x in (f"{t}: hoy, este finde y próximos días", f"{t}: hoy y este finde", t) if len(x) <= TITLE_MAX or x == t) + " · Agenda underground"


def weekend(today: dt.date) -> tuple[dt.date, dt.date]:
    """Friday to Sunday: this one, also from inside it."""
    friday = today + dt.timedelta(days=4 - today.weekday())
    return max(friday, today), friday + dt.timedelta(days=2)


def _span(a: dt.date, b: dt.date) -> str:
    from .pages import MONTHS
    if a == b:
        return f"{a.day} de {MONTHS[a.month - 1]}"
    return (f"{a.day}-{b.day} de {MONTHS[b.month - 1]}" if a.month == b.month else
            f"{a.day} de {MONTHS[a.month - 1]} - {b.day} de {MONTHS[b.month - 1]}")


def periods(today: dt.date) -> list[dict]:
    """slug, link label, how the title and the sentence say it, first and last day."""
    from .pages import MONTHS
    t = today + dt.timedelta(days=1)
    f, s = weekend(today)
    out = [{"slug": "hoy", "label": "Hoy y mañana", "a": today, "b": t, "none": "Hoy y mañana no hay",
            "title": f"hoy y mañana ({_span(today, t)})"},
           {"slug": "este-fin-de-semana", "label": "Este fin de semana", "a": f, "b": s, "none": "Este fin de semana no hay",
            "title": f"este fin de semana ({_span(f, s)})"}]
    y, m = today.year, today.month
    for i in range(MONTHS_AHEAD):
        name = MONTHS[m - 1]
        out.append({"slug": f"{name}-{y}", "label": f"{name.capitalize()} de {y}", "a": max(today, dt.date(y, m, 1)),
                    "b": dt.date(y, m, calendar.monthrange(y, m)[1]), "none": f"En {name} no hay", "title": f"en {name} de {y}"})
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


class Towns:
    """Decided before anything is written (the province pages link here), written by `write`."""

    def __init__(self, H):
        from .pages import slug
        self.H, self.today = H, dt.date.fromisoformat(H.today)
        self.periods = periods(self.today)
        by_prov: dict[str, list] = {}
        by_town: dict[tuple, list] = {}
        spelt: dict[tuple, dict] = {}
        for r in H.upcoming:
            if not r["province"]:
                continue
            by_prov.setdefault(r["province"], []).append(r)
            city = ALIAS.get(slug(r["city"] or ""), r["city"] or "").strip()
            k = (r["province"], slug(city))
            if k[1] and k[1] != slug(r["province"]):
                by_town.setdefault(k, []).append(r)
                spelt.setdefault(k, {})[city] = spelt.get(k, {}).get(city, 0) + 1
        near = lambda shows: sum(1 for r in shows if r["date"] <= H.end)
        self.places = []  # name, province, path, shows, is it a town
        self.of_prov: dict[str, list] = {}
        for (prov, sl), shows in by_town.items():
            name, path = max(spelt[prov, sl], key=spelt[prov, sl].get), f"{slug(prov)}/{sl}/"
            if path in H.indexed or H._decide(path, "town", near(shows), ENTER, STAY) is None:
                continue  # a style's page has that address, or too few shows
            self.places.append((name, prov, path, shows, True))
            if H.indexed[path]:
                self.of_prov.setdefault(prov, []).append((name, path, len(shows)))
        self.places += [(p, p, f"{slug(p)}/", shows, False) for p, shows in by_prov.items()]
        self.dated: dict[str, list] = {}  # a place's path → its periods with a page
        for name, prov, path, shows, _ in self.places:
            for p in self.periods:
                month = p["slug"] not in ("hoy", "este-fin-de-semana")
                n = sum(1 for r in shows if p["a"].isoformat() <= r["date"] <= p["b"].isoformat())
                if month and n < STAY:
                    continue
                if H._decide(path + p["slug"] + "/", "when", near(shows), BIG, BIG_STAY):
                    self.dated.setdefault(path, []).append(p)

    def links(self, path: str, but: str = "") -> str:
        """The place's pages by date, as buttons."""
        from .pages import e
        return "".join(f'<a class="btn" href="/{path}{p["slug"]}/">{e(p["label"])}</a>'
                       for p in self.dated.get(path, []) if p["slug"] != but)

    def towns(self, prov: str, but: str = "") -> str:
        from .pages import e
        items = "".join(f'<li><a href="/{path}">{e(name)}</a> <span class="m">{n}</span></li>'
                        for name, path, n in sorted(self.of_prov.get(prov, []), key=lambda x: -x[2]) if path != but)
        return f'<h2>Por ciudad</h2><ul class="provs">{items}</ul>' if items else ""

    def all_towns(self) -> list[tuple[str, str, int]]:
        from .pages import slug
        return sorted((t for ts in self.of_prov.values() for t in ts), key=lambda t: slug(t[0]))

    def llms(self) -> str:
        from .pages import SITE_URL
        towns = "\n".join(f"- [Conciertos en {n}]({SITE_URL}{path}): {c} próximos"
                          for n, path, c in sorted(self.all_towns(), key=lambda t: -t[2]))
        dated = _list([f"`{p['slug']}/`" for p in self.periods])
        return ((f"\n## Ciudades\n\n{towns}\n" if towns else "")
                + f"\n## Por fecha\n\nLas provincias y ciudades con más conciertos tienen además {dated}: por ejemplo, "
                f"`{SITE_URL}granada/hoy/` (hoy y mañana) o `{SITE_URL}granada/este-fin-de-semana/`.\n")

    def _put(self, site, path: str, html: str) -> None:
        (site / path).mkdir(parents=True, exist_ok=True)
        (site / path / "index.html").write_text(html.replace('href="../../', 'href="/').replace('href="../', 'href="/'))

    def _agenda(self, name: str, prov: str, shows: list, town: bool, p: dict | None = None) -> str:
        from .pages import e, slug
        q = f"/?prov={slug(prov)}"
        if town and all(slug(name) in slug(r["city"]) for r in shows):  # 'Donostia' isn't found by 'San Sebastián'
            q += "&q=" + name.replace(" ", "+")
        if p:
            q += f"&desde={p['a']}&hasta={p['b']}"
        return f'<a class="btn main" href="{e(q)}">Abrir en la agenda</a>'

    def _follow(self, name: str, prov: str, shows: list, town: bool) -> str:
        spelt = [c for c, _ in Counter(r["city"] for r in shows if r["city"]).most_common(1)]
        q = self.H.words.find([name, *spelt], shows, prov) if town else ""
        if q is None:  # a town written in several ways: the whole province
            name, town, q = prov, False, ""
        return follow.button(f"Avísame por Telegram de los conciertos en {name}", "ciudad" if town else "provincia", [prov], q=q)

    def _ld(self, name: str, shows: list) -> dict:
        from .pages import SITE_URL, page_id
        return {"@context": "https://schema.org", "@type": "ItemList", "name": name, "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "url": f"{SITE_URL}e/{page_id(r['key'])}"} for i, r in enumerate(shows[:100])]}

    def _town(self, name: str, prov: str, path: str, shows: list) -> str:
        from .pages import day_short, e, slug, title_of
        H, n = self.H, len(shows)
        keys = {r["key"] for r in shows}
        orgs = H._orgs_for(prov, lambda r: r["key"] in keys)
        r = shows[0]
        desc = (f"{n} conciertos próximos en {name}, en salas pequeñas, centros sociales y con promotoras independientes. "
                f"Próximo: {title_of(r)}, {day_short(r['date'])}{' en ' + r['venue'] if r['venue'] else ''}.")
        body = (f'<h1 class="big">Conciertos en {e(name)}</h1><p class="lead">Agenda de conciertos en {e(name)} ({e(prov)}): salas '
                f'pequeñas, centros sociales, espacios autogestionados y promotoras independientes. {e(H.prov_intro(name, shows))} '
                f'Se actualiza cada día.</p><nav class="go">{self._agenda(name, prov, shows, True)}{self.links(path)}'
                f'<a class="btn" href="/{slug(prov)}/">Todo en {e(prov)}</a></nav>' + self._follow(name, prov, shows, True) + H._show_list(shows, no_city=True)
                + (f"<h2>Salas y promotoras</h2>{H._org_links(orgs)}" if orgs else "")
                + self.towns(prov, path).replace("Por ciudad", f"Más ciudades de {e(prov)}"))
        return H._page(place_title(name), desc, path,
                       self._ld(f"Conciertos en {name}", shows), body, f'› <a href="/{slug(prov)}/">{e(prov)}</a> › {e(name)}',
                       [(prov, slug(prov) + "/"), (name, path)])

    def _dated(self, name: str, prov: str, base: str, shows: list, town: bool, p: dict) -> str:
        from .pages import day_short, e, slug, title_of
        H, path = self.H, base + p["slug"] + "/"
        on = [r for r in shows if p["a"].isoformat() <= r["date"] <= p["b"].isoformat()]
        n, title = len(on), f"Conciertos en {name} {p['title']}"
        if on:
            venues = list({tuple(_venue_bag(r["venue"])): r["venue"] for r in on if r["venue"]}.values())  # 'JJ Taberna' = 'Taberna JJ'
            lead = (f"{n} concierto{'s' if n != 1 else ''} en {name} {p['title']}"
                    + (f": en {', '.join(venues[:5])} y más sitios" if len(venues) > 5 else f": en {_list(venues)}" if venues else "") + ".")
            listing = H._show_list(on, no_city=town)
        else:
            after = [r for r in shows if r["date"] > p["b"].isoformat()][:NEXT]
            lead = f"{p['none']} conciertos en {name} en la agenda." + (
                f" El próximo: {title_of(after[0])}, {day_short(after[0]['date'])}." if after else "")
            listing = f"<h2>Los próximos</h2>{H._show_list(after, no_city=town)}" if after else ""
        trail = [(prov, slug(prov) + "/")] + ([(name, base)] if town else []) + [(p["label"], path)]
        crumb = "".join(f'› <a href="/{q}">{e(t)}</a> ' for t, q in trail[:-1]) + f"› {e(p['label'])}"
        body = (f'<h1 class="big">{e(title)}</h1><p class="lead">{e(lead)} Sobre todo salas pequeñas, centros sociales y promotoras '
                f'independientes, de cualquier estilo.</p><nav class="go">{self._agenda(name, prov, shows, town, p)}'
                f'{self.links(base, p["slug"])}<a class="btn" href="/{base}">Todos los conciertos en {e(name)}</a></nav>'
                + self._follow(name, prov, shows, town) + listing)
        return H._page(f"{title} · Agenda underground", lead[:300], path, self._ld(title, on) if on else None, body, crumb, trail)

    def write(self, site, log=print) -> None:
        H, n_town, n_when, done = self.H, 0, 0, set()
        for name, prov, path, shows, town in self.places:
            if town:
                self._put(site, path, self._town(name, prov, path, shows))
                done.add(path)
                n_town += 1
            for p in self.dated.get(path, []):
                self._put(site, path + p["slug"] + "/", self._dated(name, prov, path, shows, town, p))
                done.add(path + p["slug"] + "/")
                n_when += 1
        written = {p[2] for p in self.places}
        for path, st in H.state.items():
            if st["kind"] not in ("town", "when") or path in done:
                continue
            parent = path.rstrip("/").rpartition("/")[0] + "/"
            to = parent if st["kind"] == "town" or parent in written else parent.partition("/")[0] + "/"
            self._put(site, path, moved(to))
            if st["indexed"]:
                H.con.execute("UPDATE seo_pages SET indexed=0, changed=? WHERE path=?", (H.now, path))
            H.indexed[path] = False
        H.con.commit()
        log(f"  por ciudad: {n_town}; por fecha: {n_when}")
