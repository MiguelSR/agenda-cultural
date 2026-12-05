"""Static pages written at build time, for search engines and link previews (neither runs JavaScript).

- site/e/<id>.html: one page per show (owner, 2026-12-05). A real page, not a redirect to the agenda
  (a redirect would make Google index the agenda instead of the show): poster, bill, date, place,
  price, styles, description and sources, with links back to the agenda filtered to that day (that
  province, or all of Spain) and the province's other shows that day.
- site/sitemap.xml: the home page and the upcoming shows' pages.
"""
from __future__ import annotations

import datetime as dt
import html
import json
import re
import unicodedata
from urllib.parse import urlparse

from .config import SITE, STYLES

SITE_URL = "https://miguelsr.js.org/agenda-cultural/"
PAGE_DAYS_BACK = 120   # a shared link keeps working (and says the show is over) for a while
SAME_DAY = 12          # other shows that day in the province, listed under the show
MONTHS = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
          "octubre", "noviembre", "diciembre"]
DAYS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]

e = lambda s: html.escape(str(s or ""), quote=True)


def slug(s: str) -> str:
    """Same as the page's slug(): province names in the agenda's URL (?prov=a-coruna)."""
    s = unicodedata.normalize("NFD", (s or "").lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


def page_id(key: str) -> str:
    return key.replace("|", "_")


def when(r) -> str:
    d = dt.date.fromisoformat(r["date"])
    return f"{DAYS[d.weekday()]} {d.day} de {MONTHS[d.month - 1]} de {d.year}" + (f", {r['time']}" if r["time"] else "")


def day_short(date: str) -> str:
    d = dt.date.fromisoformat(date)
    return f"{DAYS[d.weekday()]} {d.day} de {MONTHS[d.month - 1]}"


def place(r) -> str:
    return ", ".join(x for x in (r["venue"], r["city"] if r["city"] != r["venue"] else None,
                                 r["province"] if r["province"] != r["city"] else None) if x)


def title_of(r) -> str:
    return r["title"] or ", ".join(json.loads(r["artists"] or "[]")) or "Concierto"


def source_label(s: dict) -> str:
    t, a = s.get("type"), s.get("account")
    if t == "ig":
        return "@" + a if a else "Instagram"
    if t == "web":
        return "web de " + a if a else urlparse(s.get("url") or "").netloc.removeprefix("www.") or "web"
    return {"cc": "conciertos.club", "radar": "radar.squat.net"}.get(t, t or "fuente")


CSS = """:root{--bg:#f6f4ef;--panel:#fff;--ink:#1d1b18;--muted:#6b665e;--line:#e2ddd3;--accent:#b3261e;
--chip:#ece7dc;--chip-on:#1d1b18;--chip-on-ink:#f6f4ef}
@media (prefers-color-scheme:dark){:root{--bg:#141311;--panel:#1d1b18;--ink:#ece7dc;--muted:#9c968b;--line:#2f2c27;
--accent:#ff6b5e;--chip:#2a2723;--chip-on:#ece7dc;--chip-on-ink:#141311}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);
font:16px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
.wrap{max-width:44rem;margin:0 auto;padding:16px}
header a{color:var(--ink);text-decoration:none;font-weight:700;font-size:18px}header a span{color:var(--accent)}
.card{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:20px;margin-top:14px;
display:grid;grid-template-columns:minmax(0,1fr) auto;gap:18px}
.card img{width:180px;max-width:38vw;border-radius:10px;align-self:start;background:var(--chip)}
h1{font-size:26px;line-height:1.2;margin:0 0 6px}
.artists{font-size:16px;margin:0 0 10px}.meta{color:var(--muted);margin:2px 0}
.when{font-weight:600;color:var(--ink)}
.tags{display:flex;flex-wrap:wrap;gap:6px;margin:10px 0}.tag{background:var(--chip);border-radius:999px;padding:2px 10px;font-size:13px}
.desc{margin:10px 0}.src{font-size:14px;color:var(--muted)}.src a{color:var(--accent);text-decoration:none;margin-right:12px}
.past{background:var(--chip);border-radius:8px;padding:8px 12px;margin:0 0 12px;font-size:14px}
.go{display:flex;flex-wrap:wrap;gap:8px;margin:16px 0 4px}
.btn{display:inline-block;text-decoration:none;border-radius:999px;padding:8px 16px;font-size:15px;
background:var(--chip);color:var(--ink)}.btn.main{background:var(--chip-on);color:var(--chip-on-ink)}
h2{font-size:15px;text-transform:uppercase;letter-spacing:.05em;color:var(--muted);margin:28px 0 6px}
ul.more{list-style:none;margin:0;padding:0}ul.more li{border-bottom:1px solid var(--line);padding:9px 0;display:grid;
grid-template-columns:52px minmax(0,1fr);gap:10px}ul.more .t{color:var(--muted);font-variant-numeric:tabular-nums}
ul.more a{color:var(--ink);font-weight:600;text-decoration:none}ul.more a:hover{text-decoration:underline}
ul.more .m{display:block;color:var(--muted);font-size:14px;font-weight:400}
footer{margin:28px 0 12px;font-size:13px;color:var(--muted)}footer a{color:var(--muted)}
@media (max-width:560px){.card{grid-template-columns:1fr}.card img{width:auto;max-width:100%;max-height:240px;order:-1;justify-self:center}h1{font-size:22px}}"""


def _show_page(r, others: list, today: str) -> str:
    pid = page_id(r["key"])
    title = title_of(r)
    artists = json.loads(r["artists"] or "[]")
    if all(slug(a) in slug(title) for a in artists):  # the title already names them all
        artists = []
    url = f"{SITE_URL}e/{pid}"
    img = r["image_url"] if (r["image_url"] or "").startswith("https://") else ""
    desc = " · ".join(x for x in (when(r)[0].upper() + when(r)[1:], place(r), r["price"]) if x)
    if r["description"]:
        desc += ". " + r["description"]
    past = r["date"] < today
    styles = [STYLES.get(g, g) for g in json.loads(r["genres"] or "[]") if g != "otros"]
    sources, seen = [], set()
    for s in json.loads(r["sources"] or "[]"):
        label = source_label(s)
        if s.get("url") and label not in seen:
            seen.add(label)
            sources.append(f'<a href="{e(s["url"])}" rel="noopener nofollow" target="_blank">{e(label)}</a>')
    prov = r["province"]
    day_url = f"../?desde={r['date']}&hasta={r['date']}"
    prov_url = f"../?prov={slug(prov)}&desde={r['date']}&hasta={r['date']}" if prov else ""
    ld = {"@context": "https://schema.org", "@type": "MusicEvent", "name": title,
          "startDate": r["date"] + (f"T{r['time']}" if r["time"] else ""), "url": url,
          "eventAttendanceMode": "https://schema.org/OfflineEventAttendanceMode",
          "eventStatus": "https://schema.org/EventScheduled",
          "location": {"@type": "Place", "name": r["venue"] or r["city"] or prov,
                       "address": {"@type": "PostalAddress", "addressLocality": r["city"] or "",
                                   "addressRegion": prov or "", "addressCountry": "ES"}},
          "performer": [{"@type": "MusicGroup", "name": a} for a in json.loads(r["artists"] or "[]")]}
    if r["description"]:
        ld["description"] = r["description"]
    if img:
        ld["image"] = img
    more = "".join(
        f'<li><span class="t">{e(o["time"] or "")}</span><span><a href="{e(page_id(o["key"]))}">{e(title_of(o))}</a>'
        f'<span class="m">{e(place(o))}</span></span></li>' for o in others)
    day = day_short(r["date"])
    return f"""<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(title)} · {e(day)}{f" · {e(r['city'] or prov)}" if (r['city'] or prov) else ""} · Agenda underground</title>
<meta name="description" content="{e(desc[:300])}">
{'<meta name="robots" content="noindex">' if past else ""}
<link rel="canonical" href="{e(url)}">
<link rel="icon" href="../favicon.svg" type="image/svg+xml">
<link rel="icon" href="../favicon-32.png" sizes="32x32" type="image/png">
<link rel="apple-touch-icon" href="../apple-touch-icon.png">
<meta property="og:type" content="website">
<meta property="og:site_name" content="Agenda underground">
<meta property="og:locale" content="es_ES">
<meta property="og:url" content="{e(url)}">
<meta property="og:title" content="{e(title)}">
<meta property="og:description" content="{e(desc[:300])}">
<meta property="og:image" content="{e(img or SITE_URL + 'og.png')}">
<meta name="twitter:card" content="summary_large_image">
<script type="application/ld+json">{json.dumps(ld, ensure_ascii=False).replace("</", "<\\/")}</script>
<style>{CSS}</style>
</head>
<body>
<div class="wrap">
<header><a href="../">Agenda <span>underground</span></a></header>
<article class="card"><div>
{'<p class="past">Este concierto ya pasó.</p>' if past else ""}
<h1>{e(title)}</h1>
{f'<p class="artists">{e(", ".join(artists))}</p>' if artists else ""}
<p class="meta when">{e(when(r)[0].upper() + when(r)[1:])}</p>
<p class="meta">{e(place(r))}{f" · {e(r['price'])}" if r["price"] else ""}</p>
{f'<div class="tags">{"".join(f"<span class=tag>{e(s)}</span>" for s in styles)}</div>' if styles else ""}
{f'<p class="desc">{e(r["description"])}</p>' if r["description"] else ""}
{f'<p class="src">Fuentes: {"".join(sources)}</p>' if sources else ""}
</div>{f'<img src="{e(img)}" alt="Cartel" loading="lazy" onerror="this.remove()">' if img else ""}</article>
<nav class="go" aria-label="Más conciertos">
{f'<a class="btn main" href="{e(prov_url)}">Más conciertos el {e(day)} en {e(prov)}</a>' if prov_url else ""}
<a class="btn{"" if prov_url else " main"}" href="{e(day_url)}">Todos los conciertos del {e(day)}</a>
<a class="btn" href="../?e={e(pid)}">Ver en la agenda</a>
</nav>
{f'<h2>Ese día en {e(prov)}</h2><ul class="more">{more}</ul>' if more else ""}
<footer><a href="../">Agenda underground</a>: conciertos de metal, hardcore, punk, DIY y flamenco en España.
Comprueba siempre los datos en la fuente original.</footer>
</div>
</body>
</html>
"""


def write(con, log=print) -> int:
    out = SITE / "e"
    if out.exists():
        for f in out.glob("*.html"):
            f.unlink()
    out.mkdir(parents=True, exist_ok=True)
    today = dt.date.today().isoformat()
    since = (dt.date.today() - dt.timedelta(days=PAGE_DAYS_BACK)).isoformat()
    rows = con.execute("SELECT * FROM events WHERE date>=? AND COALESCE(fit, 1)>0 ORDER BY date, time",
                       (since,)).fetchall()
    by_day: dict[tuple, list] = {}
    for r in rows:
        by_day.setdefault((r["date"], r["province"]), []).append(r)
    for r in rows:
        others = [o for o in by_day[(r["date"], r["province"])] if o["key"] != r["key"]]
        others.sort(key=lambda o: (-(o["fit"] or 0), o["time"] or "99"))
        others = sorted(others[:SAME_DAY], key=lambda o: o["time"] or "99")
        (out / f"{page_id(r['key'])}.html").write_text(_show_page(r, others, today))
    # sitemap: the home page and upcoming shows (past ones are noindex)
    urls = [f"<url><loc>{SITE_URL}</loc><changefreq>daily</changefreq></url>"] + [
        f"<url><loc>{SITE_URL}e/{e(page_id(r['key']))}</loc>"
        f"<lastmod>{dt.datetime.fromtimestamp(r['updated_at'] or 0).date().isoformat()}</lastmod></url>"
        for r in rows if r["date"] >= today]
    (SITE / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n'
                                      '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                                      + "\n".join(urls) + "\n</urlset>\n")
    log(f"  páginas de concierto: {len(rows)}; sitemap: {len(urls)} direcciones")
    return len(rows)
