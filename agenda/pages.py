"""Static pages written at build time, for search engines and link previews (neither runs JavaScript).

- site/e/<id>.html: one page per show (owner, 2026-12-05). A real page, not a redirect to the agenda
  (a redirect would make Google index the agenda instead of the show): poster, bill, date, place,
  price, styles, description and sources, with links back to the agenda filtered to that day (that
  province, or all of Spain) and the province's other shows that day.
- site/<province>/index.html: one page per province with upcoming shows (owner, 2026-12-05): the
  shows day by day, the province's venues and promoters, a button to the agenda filtered to it. What
  people search for ("conciertos metal Granada"). site/provincias/: the index of them.
- site/sitemap.xml: the home page, the province pages and the upcoming shows' pages.
- site/robots.txt and site/llms.txt: crawlers and AI assistants welcome; what the site is, for LLMs.
"""
from __future__ import annotations

import datetime as dt
import html
import json
import re
import unicodedata
from urllib.parse import quote, urlparse
from zoneinfo import ZoneInfo

from .config import FOLLOW_BOT, PROVINCES, SITE, STYLES
from .db import next_day

SITE_URL = "https://agendaunderground.es/"
MADRID = ZoneInfo("Europe/Madrid")
PAGE_DAYS_BACK = 120   # a shared link keeps working (and says the show is over) for a while
SAME_DAY = 12          # other shows that day in the province, listed under the show
PROVINCE_SHOWS = 250   # shows listed on a province page (the rest are in the agenda)
ORG_KINDS_ES = {"venue": "Salas", "promoter": "Promotoras", "collective": "Colectivos y centros sociales",
                "festival": "Festivales", "media": "Medios y agendas"}
MONTHS = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
          "octubre", "noviembre", "diciembre"]
DAYS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]

e = lambda s: html.escape(str(s or ""), quote=True)


def long_date(d: dt.date) -> str:
    """6 de diciembre de 2026"""
    return f"{d.day} de {MONTHS[d.month - 1]} de {d.year}"


def _page_ld(url: str, modified: str) -> str:
    """WebPage with dateModified: freshness for search engines and AI assistants (owner, 2026-12-06)."""
    ld = {"@context": "https://schema.org", "@type": "WebPage", "url": url, "dateModified": modified,
          "isPartOf": {"@type": "WebSite", "name": "Agenda underground", "url": SITE_URL}}
    return f'<script type="application/ld+json">{json.dumps(ld, ensure_ascii=False)}</script>\n'


def _and(xs: list[str]) -> str:
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " y " + xs[-1]


def crumb_ld(items: list[tuple[str, str]]) -> str:
    """schema.org BreadcrumbList (name, absolute url): Google shows it in results as "Agenda › Granada › …"."""
    ld = {"@context": "https://schema.org", "@type": "BreadcrumbList",
          "itemListElement": [{"@type": "ListItem", "position": i + 1, "name": n, "item": u}
                              for i, (n, u) in enumerate(items)]}
    return f'<script type="application/ld+json">{json.dumps(ld, ensure_ascii=False).replace("</", "<\\/")}</script>\n'


def slug(s: str) -> str:
    """Same as the page's slug(): province names in the agenda's URL (?prov=a-coruna)."""
    s = unicodedata.normalize("NFD", (s or "").lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


def night_order(r) -> str:
    """A day's shows by hour, those after midnight last (before the ones without an hour)."""
    return ("90" if next_day(r) else "") + (r["time"] or "99")


def page_id(key: str) -> str:
    return key.replace("|", "_")


def when(r) -> str:
    d = dt.date.fromisoformat(r["date"])
    late = small_hours(next_day(r))
    return f"{DAYS[d.weekday()]} {d.day} de {MONTHS[d.month - 1]} de {d.year}" + (f", {r['time']}" if r["time"] else "") + \
        (f" ({late})" if late else "")


def small_hours(day: str | None) -> str:
    """'madrugada del viernes 1', for a night that starts after midnight (db.next_day)."""
    if not day:
        return ""
    d = dt.date.fromisoformat(day)
    return f"madrugada del {DAYS[d.weekday()]} {d.day}"


def with_night(r, text: str) -> str:
    return " · ".join(x for x in (small_hours(next_day(r)), text) if x)


def day_short(date: str) -> str:
    d = dt.date.fromisoformat(date)
    return f"{DAYS[d.weekday()]} {d.day} de {MONTHS[d.month - 1]}"


def day_head(date: str) -> str:
    """Opens a day of a generated page's list, its number as big as in the agenda. DAY_END closes it."""
    d = dt.date.fromisoformat(date)
    return (f'<section class="d"><h3 class="day"><span>{DAYS[d.weekday()].capitalize()}</span> <b>{d.day}</b> '
            f'<span>de {MONTHS[d.month - 1]}</span></h3><ul class="more">')


DAY_END = "</ul></section>"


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


CSS = """:root{--bg:#f1f1ec;--panel:#fafaf7;--ink:#1c2b6e;--muted:#5b6491;--line:#cfd2e3;--pink:#ff4aa5;--on-pink:#1c2b6e;
--chip:#e2e4ee;--chip-on:#1c2b6e;--chip-on-ink:#f1f1ec;--cond:"Archivo","Archivo Fallback",system-ui,sans-serif}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]){--bg:#101639;--panel:#161e4a;--ink:#eef0ff;--muted:#a5acd8;--line:#2a346c;
--pink:#ff5cb0;--on-pink:#101639;--chip:#222b60;--chip-on:#eef0ff;--chip-on-ink:#101639}}
:root[data-theme=dark]{--bg:#101639;--panel:#161e4a;--ink:#eef0ff;--muted:#a5acd8;--line:#2a346c;
--pink:#ff5cb0;--on-pink:#101639;--chip:#222b60;--chip-on:#eef0ff;--chip-on-ink:#101639}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);
font:16px/1.55 "Archivo","Archivo Fallback",system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
::selection{background:var(--pink);color:var(--on-pink)}:focus-visible{outline:2px solid var(--pink);outline-offset:2px}
.wrap{max-width:46rem;margin:0 auto;padding:16px}
header{display:flex;flex-wrap:wrap;align-items:baseline;gap:4px 12px;padding:6px 0 12px;border-bottom:3px solid var(--ink)}
header>a{color:var(--ink);text-decoration:none;font:900 28px/1 var(--cond);font-stretch:62%;text-transform:uppercase;
letter-spacing:.005em;display:inline-flex;align-items:baseline;gap:.18em;white-space:nowrap}
header>a span{color:var(--on-pink);background:var(--pink);padding:.06em .16em .02em;display:inline-block;
transform:rotate(-1.5deg);box-shadow:3px 3px 0 var(--ink)}
.crumb{font-size:14px;color:var(--muted)}.crumb a{color:var(--ink);font-weight:600;font-size:14px;text-decoration-color:var(--pink);text-decoration-thickness:2px;text-underline-offset:2px}
.card{background:var(--panel);border:1.5px solid var(--ink);border-radius:2px;padding:22px;margin-top:22px;
display:grid;grid-template-columns:minmax(0,1fr) auto;gap:22px;box-shadow:7px 7px 0 var(--pink)}
.poster{border:0;padding:0;margin:0;background:none;align-self:start;cursor:zoom-in}
.card img{display:block;width:200px;max-width:38vw;border-radius:2px;background:var(--chip)}
.card.big{grid-template-columns:minmax(0,1fr)}.card.big .poster{order:-1;justify-self:center;cursor:zoom-out}
.card.big img{width:auto;min-width:300px;max-width:100%}
h1{font:900 42px/.98 var(--cond);font-stretch:62%;letter-spacing:-.005em;margin:0 0 10px;text-wrap:balance}
.artists{font-size:16px;margin:0 0 10px}.meta{color:var(--muted);margin:3px 0}
.when{font:800 22px/1.15 var(--cond);font-stretch:70%;color:var(--ink);margin:0 0 4px}
.tags{display:flex;flex-wrap:wrap;gap:6px;margin:12px 0}.tag{background:var(--chip);border-radius:2px;padding:2px 9px;font-size:13px;font-weight:700}
a.tag{color:var(--ink);text-decoration:none}a.tag:hover{background:var(--pink);color:var(--on-pink)}
.meta a,.artists a,.lead a,.desc a{color:var(--ink);font-weight:600;text-decoration-color:var(--pink);text-decoration-thickness:2px;text-underline-offset:2px}
.desc{margin:12px 0}.src{font-size:14px;color:var(--muted)}
.src a{color:var(--ink);text-decoration:underline;text-decoration-color:var(--pink);text-decoration-thickness:2px;text-underline-offset:3px;margin-right:12px}
.src a:hover{background:var(--pink);color:var(--on-pink)}
.past{background:var(--pink);color:var(--on-pink);border-radius:2px;padding:8px 12px;margin:0 0 14px;font-size:14px;font-weight:700}
.go{display:flex;flex-wrap:wrap;gap:8px;margin:28px 0 4px}
.btn{display:inline-block;text-decoration:none;border-radius:2px;padding:9px 14px;font-size:15px;font-weight:700;
background:var(--chip);color:var(--ink)}.btn:hover{box-shadow:inset 0 0 0 1.5px var(--ink)}
.cal{margin-top:16px}.cal summary{list-style:none;display:inline-block;cursor:pointer;font-size:13px;font-weight:700;
border:1.5px solid var(--ink);border-radius:2px;background:var(--bg);color:var(--ink);padding:5px 11px}
.cal summary::-webkit-details-marker{display:none}.cal summary::before{content:"＋ "}.cal[open] summary::before{content:"− "}
.cal summary:hover,.cal[open] summary{background:var(--pink);color:var(--on-pink);border-color:var(--pink)}
.cal p{display:flex;gap:6px;flex-wrap:wrap;margin:8px 0 0}
.cal p a{font-size:13px;font-weight:700;color:var(--ink);background:var(--chip);border-radius:2px;padding:5px 11px;text-decoration:none}
.cal p a:hover{background:var(--chip-on);color:var(--chip-on-ink)}
.tix{margin:16px 0 0}.tix a{display:inline-block;font-size:14px;font-weight:700;background:var(--pink);color:var(--on-pink);
border:1.5px solid var(--pink);border-radius:2px;padding:6px 13px;text-decoration:none}.tix a:hover{background:var(--bg);color:var(--ink)}
.tix span{font-size:13px;color:var(--muted);margin-left:8px}
.follow{margin:10px 0 0;font-size:14px}.follow a{display:inline-block;padding:3px 0;color:var(--ink);font-weight:700;
text-decoration-color:var(--pink);text-decoration-thickness:2px;text-underline-offset:3px}.follow a:hover{background:var(--pink);color:var(--on-pink)}
.btn.main{background:var(--pink);color:var(--on-pink)}.btn.main:hover{box-shadow:3px 3px 0 var(--ink)}
h2{font:900 32px/.95 var(--cond);font-stretch:62%;color:var(--ink);margin:40px 0 10px;padding-bottom:6px;border-bottom:3px solid var(--ink)}
ul.more{list-style:none;margin:0;padding:0;display:grid;gap:26px}
ul.more li{display:grid;grid-template-columns:auto minmax(0,1fr);column-gap:8px}ul.more li>span+span{display:contents}
ul.more a{grid-area:1/1/2/3;color:var(--ink);font-weight:500;font-size:17px;line-height:1.35;text-decoration:none}
ul.more a:hover{text-decoration:underline;text-decoration-color:var(--pink);text-decoration-thickness:2px}
ul.more .t,ul.more .m{grid-row:2;margin-top:4px;font-size:14px;line-height:1.45;color:var(--muted);font-weight:400}
ul.more .t{font-variant-numeric:tabular-nums}ul.more .t:empty{display:none}ul.more .t:empty+span .m{grid-column:1/3}
footer{margin:48px 0 12px;padding-top:12px;border-top:3px solid var(--ink);font-size:13px;color:var(--muted)}
footer a{color:var(--ink);text-decoration-color:var(--pink);text-decoration-thickness:2px;text-underline-offset:2px}
.where{font-weight:600;font-size:18px;margin:0 0 10px}.where a{color:var(--ink);margin-left:8px;white-space:nowrap;text-decoration-color:var(--pink);text-decoration-thickness:2px;text-underline-offset:3px}.lead.none{margin-top:28px}
.lead{color:var(--muted);margin:6px 0 0;font-size:16.5px}
nav.tabs{display:flex;flex-wrap:wrap;gap:2px;align-items:center;margin-left:auto}nav.tabs a{font:800 21px/1 var(--cond);font-stretch:70%;color:var(--ink);text-decoration:none;padding:6px 8px 5px}
nav.tabs a:hover{background:var(--chip)}nav.tabs a[aria-current]{background:var(--pink);color:var(--on-pink)}nav.tabs a.lang{font:600 13px/1 "Archivo","Archivo Fallback",system-ui,sans-serif;padding:8px 6px}nav.tabs a.lang:not([aria-current]){color:var(--muted)}
@media (max-width:560px){nav.tabs{margin-left:-8px;width:100%}}
.about p,.about li{line-height:1.62}.about code{background:var(--chip);padding:1px 5px;border-radius:2px}
h1.big{font-size:64px;line-height:.88;margin:26px 0 12px;text-shadow:.03em .03em 0 var(--pink)}
.d{display:grid;grid-template-columns:152px minmax(0,1fr);gap:0 28px;align-items:start;padding:24px 0 28px;border-top:1px solid color-mix(in srgb,var(--muted) 40%,transparent)}
.btns+.d,.follow+.d,ul+.d{margin-top:30px}h2+.d{border-top:0;padding-top:14px}
h3.day{position:sticky;top:20px;display:grid;grid-template-columns:auto 1fr;column-gap:10px;margin:0;font:800 17px/1.12 var(--cond);font-stretch:70%;color:var(--ink)}
h3.day b{grid-row:1/3;font:900 64px/.8 var(--cond);font-stretch:62%;letter-spacing:-.02em;color:var(--pink);font-variant-numeric:lining-nums}h3.day span{grid-column:2}h3.day span:first-child{align-self:end}
@media (max-width:700px){.d{display:block}h3.day{position:static;margin-bottom:18px}h3.day b{font-size:56px}}
ul.bands{list-style:none;margin:16px 0;padding:0;columns:3;column-gap:24px}ul.bands li{break-inside:avoid;padding:5px 0;line-height:1.3;font-weight:500}
ul.bands a{color:var(--ink);text-decoration:none}ul.bands a:hover{text-decoration:underline;text-decoration-color:var(--pink);text-decoration-thickness:2px}.d ul.bands{margin-top:0;columns:2}.go.days{margin-top:16px}
@media (max-width:560px){ul.bands{columns:2}}
ul.dir{list-style:none;padding:0;margin:18px 0 0;display:grid;grid-template-columns:1fr 1fr;gap:18px}ul.dir li{position:relative;background:var(--panel);padding:20px 22px 16px}ul.dir li:hover{background:var(--chip)}
ul.dir .n{font-weight:800;font-size:18px;line-height:1.2;color:var(--ink);text-decoration:none}ul.dir a.n::after{content:"";position:absolute;inset:0}ul.dir .w{font-size:13px;color:var(--muted);margin-left:8px}
ul.dir p{margin:6px 0 0;font-size:14px;line-height:1.45;color:var(--muted)}ul.dir p.s{margin-top:12px}ul.dir p.s b{color:var(--pink)}ul.dir p.s a{position:relative;color:var(--ink);text-decoration:none;font-weight:600}
ul.dir p.l{margin-top:10px;display:flex;gap:14px;font-size:13px}ul.dir p.l a{position:relative;color:var(--muted);text-decoration:none;padding:4px 0}
ul.dir a:hover{text-decoration:underline;text-decoration-color:var(--pink);text-decoration-thickness:2px}h3.more{font-size:14px;font-weight:600;color:var(--muted);margin:22px 0 4px}ul.dirs{margin-top:8px}ul.dirs a{text-decoration:none}
@media (max-width:700px){ul.dir{grid-template-columns:1fr}}
ul.orgs{list-style:none;padding:0;margin:0;columns:2;column-gap:24px}ul.orgs li{break-inside:avoid;padding:4px 0;font-size:15px}
ul.orgs a{color:var(--ink);font-weight:700;text-decoration-color:var(--pink);text-decoration-thickness:2px;text-underline-offset:2px}ul.orgs .m{color:var(--muted);font-size:13px}
ul.provs{list-style:none;padding:0;margin:0;columns:3;column-gap:20px}ul.provs li{padding:3px 0}
ul.provs a{color:var(--ink);text-decoration:none;font-weight:700}ul.provs a:hover{text-decoration:underline;text-decoration-color:var(--pink);text-decoration-thickness:2px}ul.provs .m{color:var(--muted);font-size:13px}
@media (max-width:560px){ul.orgs{columns:1}ul.provs{columns:2}h1.big{font-size:46px}header>a{font-size:26px}}
@media (max-width:560px){.card{grid-template-columns:1fr;padding:16px;box-shadow:5px 5px 0 var(--pink)}.poster{order:-1;justify-self:center}.card img{width:auto;max-width:100%;max-height:300px}.card.big .poster,.card.big img{width:100%;min-width:0;max-height:none}h1{font-size:36px}}"""

# Archivo (variable width) is the site's type: condensed heavy for titles and dates. One stylesheet, one
# woff2 for Latin; text shows in the system font until it arrives.
# The night/day choice made on the home page (agenda.theme), applied before the CSS.
from .config import FOLLOW_BOT, count_tag, exits_tag  # noqa: E402

THEME = ('<script>try{const t=JSON.parse(localStorage.getItem("agenda.theme"));'  # night by default (owner, 2026-12-11)
         'if(t==="light")document.documentElement.dataset.theme=t}catch(e){}</script>')
# Served from our own domain: Google Fonts would get every reader's IP (owner, 2026-12-15).
FONTS = '''<link rel="preload" href="/archivo-latin.woff2" as="font" type="font/woff2" crossorigin><style>@font-face{font-family:Archivo;font-weight:400 900;font-stretch:62% 125%;font-display:swap;src:url(/archivo-latin-ext.woff2) format("woff2");unicode-range:U+0100-02BA,U+02BD-02C5,U+02C7-02CC,U+02CE-02D7,U+02DD-02FF,U+0304,U+0308,U+0329,U+1D00-1DBF,U+1E00-1E9F,U+1EF2-1EFF,U+2020,U+20A0-20AB,U+20AD-20C4,U+2113,U+2C60-2C7F,U+A720-A7FF}
@font-face{font-family:Archivo;font-weight:400 900;font-stretch:62% 125%;font-display:swap;src:url(/archivo-latin.woff2) format("woff2");unicode-range:U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,U+0329,U+2000-206F,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD}
@font-face{font-family:"Archivo Fallback";font-weight:400 500;font-stretch:62%;size-adjust:67%;ascent-override:131.0%;descent-override:31.3%;line-gap-override:0%;src:local("Arial"),local("ArialMT"),local("Liberation Sans"),local("Arimo"),local("Roboto"),local("Roboto-Regular")}
@font-face{font-family:"Archivo Fallback";font-weight:600 900;font-stretch:62%;size-adjust:69%;ascent-override:127.2%;descent-override:30.4%;line-gap-override:0%;src:local("Arial Bold"),local("Arial-BoldMT"),local("Liberation Sans Bold"),local("LiberationSans-Bold"),local("Arimo Bold"),local("Roboto Bold"),local("Roboto-Bold"),local("Arial"),local("Liberation Sans"),local("Roboto")}
@font-face{font-family:"Archivo Fallback";font-weight:400 500;font-stretch:70%;size-adjust:74%;ascent-override:118.6%;descent-override:28.4%;line-gap-override:0%;src:local("Arial"),local("ArialMT"),local("Liberation Sans"),local("Arimo"),local("Roboto"),local("Roboto-Regular")}
@font-face{font-family:"Archivo Fallback";font-weight:600 900;font-stretch:70%;size-adjust:76%;ascent-override:115.5%;descent-override:27.6%;line-gap-override:0%;src:local("Arial Bold"),local("Arial-BoldMT"),local("Liberation Sans Bold"),local("LiberationSans-Bold"),local("Arimo Bold"),local("Roboto Bold"),local("Roboto-Bold"),local("Arial"),local("Liberation Sans"),local("Roboto")}
@font-face{font-family:"Archivo Fallback";font-weight:400 500;font-stretch:100%;size-adjust:98.5%;ascent-override:89.1%;descent-override:21.3%;line-gap-override:0%;src:local("Arial"),local("ArialMT"),local("Liberation Sans"),local("Arimo"),local("Roboto"),local("Roboto-Regular")}
@font-face{font-family:"Archivo Fallback";font-weight:600 900;font-stretch:100%;size-adjust:98.5%;ascent-override:89.1%;descent-override:21.3%;line-gap-override:0%;src:local("Arial Bold"),local("Arial-BoldMT"),local("Liberation Sans Bold"),local("LiberationSans-Bold"),local("Arimo Bold"),local("Roboto Bold"),local("Roboto-Bold"),local("Arial"),local("Liberation Sans"),local("Roboto")}</style>'''


def _iso(day: str, hm: str | None, plus_h: int = 0) -> str:
    """A show's date, or date and time with Madrid's UTC offset (Google warns without a time zone)."""
    if not hm:
        return day
    t = dt.datetime.fromisoformat(f"{day}T{hm[:5]}").replace(tzinfo=MADRID) + dt.timedelta(hours=plus_h)
    return t.isoformat(timespec="minutes")


def calendar(r, title: str, url: str) -> tuple[str, str]:
    """Add to calendar (owner, 2026-12-09): Google Calendar's "new event" link and an .ics file, as the
    home page's opened show makes them: Madrid's time, 3 h long, or a whole day without a time."""
    import urllib.parse
    if r["time"] and re.match(r"\d{1,2}:\d{2}", r["time"]):
        hh, mm = map(int, r["time"][:5].split(":"))
        start = dt.datetime.fromisoformat(next_day(r) or r["date"]).replace(hour=hh, minute=mm, tzinfo=MADRID)
        z = lambda t: t.astimezone(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        s, en, v = z(start), z(start + dt.timedelta(hours=3)), ":"
    else:
        d = dt.date.fromisoformat(r["date"])
        s, en, v = d.strftime("%Y%m%d"), (d + dt.timedelta(days=1)).strftime("%Y%m%d"), ";VALUE=DATE:"
    where = ", ".join(x for x in (r["venue"], r["city"] if r["city"] != r["venue"] else None,
                                  r["province"] if r["province"] != r["city"] else None) if x)
    text = "\n\n".join(x for x in (r["description"], r["price"], url) if x)
    google = "https://calendar.google.com/calendar/render?" + urllib.parse.urlencode(
        {"action": "TEMPLATE", "text": title, "dates": f"{s}/{en}", "details": text, "location": where})
    x = lambda t: re.sub(r"([\\;,])", r"\\\1", t or "").replace("\n", "\\n")

    def fold(line: str) -> str:  # 75 octets a line at most
        out, cur = [], ""
        for ch in line:
            if len((cur + ch).encode()) > 74:
                out.append(cur)
                cur = ""
            cur += ch
        return "\r\n ".join(out + [cur])
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//agendaunderground.es//ES", "CALSCALE:GREGORIAN",
             "METHOD:PUBLISH", "BEGIN:VEVENT", f"UID:{page_id(r['key'])}@agendaunderground.es", f"DTSTAMP:{stamp}",
             f"DTSTART{v}{s}", f"DTEND{v}{en}", f"SUMMARY:{x(title)}", f"LOCATION:{x(where)}",
             f"DESCRIPTION:{x(text)}", f"URL:{url}", "END:VEVENT", "END:VCALENDAR"]
    return google, "\r\n".join(fold(l) for l in lines) + "\r\n"


def _offer(r, url: str) -> dict | None:
    """schema.org Offer from the free-text price ("15 €", "16,50€", "Desde 38,99 €", "gratis")."""
    p = (r["price"] or "").lower()
    o = {"@type": "Offer", "url": url, "priceCurrency": "EUR"}
    if "agotad" in p:
        o["availability"] = "https://schema.org/SoldOut"
    m = re.search(r"(\d+(?:[.,]\d{1,2})?)\s*(?:€|eur)", p)
    if m:
        o["price"] = m.group(1).replace(",", ".")
    elif re.search(r"gratis|libre|gratuit|free", p):
        o["price"] = "0"
    return o if len(o) > 3 else None


_PUBLIC = None


def poster(url: str | None) -> str | None:
    """The poster's public URL: our own copy (posters.py), else the original if it still works."""
    global _PUBLIC
    if _PUBLIC is None:
        from .posters import Public
        _PUBLIC = Public(SITE_URL)
    return _PUBLIC(url)


def directions(name: str, street: str, city: str) -> str:
    """Google Maps at a venue: its name and address, for who presses it; nothing of it loads here."""
    return "https://www.google.com/maps/search/?api=1&query=" + quote(", ".join(x for x in (name, street, city) if x))


def event_ld(r, H=None, title: str | None = None) -> dict:
    """schema.org MusicEvent of a show, for its page and the organisations' pages.

    endDate isn't known: the same day for shows without a time, else 3 h after the start (an estimate;
    Google asks for it). The organizer is the organisers we know, else the venue (it hosts the show).
    The image is the poster, else the site's preview image."""
    url = f"{SITE_URL}e/{page_id(r['key'])}"
    title = title or title_of(r)
    prov = r["province"]
    img = poster(r["image_url"]) or SITE_URL + "og-noche.png"
    place_ = {"@type": "Place", "name": r["venue"] or r["city"] or prov or "España",
              "address": {"@type": "PostalAddress", **({"streetAddress": a} if H and (a := H.address_of(r)) else {}), "addressLocality": r["city"] or "",
                          "addressRegion": prov or "", "addressCountry": "ES"}}
    ld = {"@type": "MusicEvent", "name": title, "url": url,
          "startDate": _iso(next_day(r) or r["date"], r["time"]), "endDate": _iso(next_day(r) or r["date"], r["time"], 3),
          "eventAttendanceMode": "https://schema.org/OfflineEventAttendanceMode",
          "eventStatus": "https://schema.org/EventScheduled", "location": place_, "image": [img]}
    artists = json.loads(r["artists"] or "[]")
    if artists:
        ld["performer"] = [{"@type": "MusicGroup", "name": a} for a in artists]
    # a show without a description gets the plain facts (Search Console, 2026-12-07: missing description)
    ld["description"] = r["description"] or f"Concierto: {title}" + (f" en {place(r)}" if place(r) else "") + \
        f", {when(r)}."
    if H:
        tags = [t for t, _ in H.tag_links(r)]
        if tags:
            ld["genre"] = tags
    orgs = H.organizers(r["key"]) if H else []
    if orgs:
        ld["organizer"] = orgs
    elif r["venue"]:
        u = H.org_link(H.venue_of[r["key"]]) if H and r["key"] in H.venue_of else None
        ld["organizer"] = {"@type": "Organization", "name": r["venue"], **({"url": u} if u else {})}
    from .tickets import best, is_pass
    tk = best(r["sources"], r["price"])  # where to buy (owner, 2026-12-14), else a source that isn't conciertos.club
    if is_pass(tk):  # not where the price of the offer is paid
        tk = None
    offer_url = tk or next((x["url"] for x in json.loads(r["sources"] or "[]")
                            if x.get("url") and x.get("type") not in ("cc", "aviso")), url)
    off = _offer(r, offer_url) or ({"@type": "Offer", "url": tk, "priceCurrency": "EUR"} if tk else None)
    if off:
        ld["offers"] = off
    return ld


def page_title(r, title: str) -> str:
    """'Avulsed + Carnation en El Tren, Granada · 6 dic 2026': band, venue, town and
    year, as people search ("Avulsed El Tren", "concierto Avulsed Granada 2026"; owner, 2026-12-06)."""
    d = dt.date.fromisoformat(r["date"])
    town = r["city"] or r["province"] or ""
    venue = r["venue"] or ""
    if venue and slug(venue) in slug(title):  # 'Malmö 040 en Movistar Arena'
        venue = ""
    if town and (slug(town) in slug(venue) or slug(town) in slug(title)):
        town = "" if not venue else town if slug(town) not in slug(venue) else ""
    # At most TITLE_MAX characters (owner, 2026-12-18: Bing flagged titles over 70, 2,862 show pages): first the town
    # goes, then the year, then the venue (with the year back); a title still too long is cut at a word.
    for v, t, year in ((venue, town, True), (venue, "", True), (venue, town, False), (venue, "", False),
                       ("", "", True), ("", "", False)):
        where = ", ".join(x for x in (v, t) if x)
        out = f"{title}{' en ' + where if where else ''} · {d.day} {MONTHS[d.month - 1][:3]}{f' {d.year}' if year else ''}"
        if len(out) <= TITLE_MAX:
            return out
    tail = f" · {d.day} {MONTHS[d.month - 1][:3]}"
    return cut(title, TITLE_MAX - len(tail)) + tail


TITLE_MAX = 70


def cut(text: str, n: int) -> str:
    """`text` in at most n characters, cut at a word with '…'."""
    if len(text) <= n:
        return text
    head = text[:n - 1].rsplit(" ", 1)[0].rstrip(" ,·:+-–")
    return head + "…"


def fit_title(title: str) -> str:
    """A page's <title> in at most TITLE_MAX characters: the site's name goes first (Google and Bing show it
    anyway), then the rest is cut at a word."""
    suffix = " · Agenda underground"
    if len(title) > TITLE_MAX and title.endswith(suffix):
        title = title[:-len(suffix)]
    return cut(title, TITLE_MAX)


# A click opens the poster in place, large, as in the agenda; another closes it (owner, 2026-12-24)
POSTER_BUTTON = ('<button type="button" class="poster" aria-expanded="false" aria-label="Ampliar el cartel" onclick="'
                 "const b=this.closest('.card').classList.toggle('big');this.setAttribute('aria-expanded',b);"
                 "this.setAttribute('aria-label',b?'Reducir el cartel':'Ampliar el cartel')\">")


LONG_BILL = 5


def band_list(bands: list, H=None) -> str:
    """A long bill in columns, each name to its page."""
    return '<ul class="bands">' + "".join(
        f'<li><a href="{e(u)}">{e(a)}</a></li>' if (u := H and H.artist_url(a)) else f"<li>{e(a)}</li>" for a in bands) + "</ul>"


def heading(title: str, bands: list) -> str:
    """The h1 of a show with a long bill (owner, 2027-01-02, on a day of Drums of War, 23 bands in giant letters: "es infernal"):
    the event's name; without one, its first three, since the block below has them all. Search engines and links still get the whole title."""
    named = [b for b in bands if slug(b) in slug(title)]
    if len(named) < LONG_BILL:
        return title
    head, colon, tail = title.partition(": ")
    if colon and not any(slug(b) in slug(head) for b in bands):
        return head
    return " + ".join(named[:3]) + " y más"


def _show_page(r, others: list, today: str, H=None) -> str:
    pid = page_id(r["key"])
    title = title_of(r)
    artists = json.loads(r["artists"] or "[]")
    bill = artists if len(artists) >= LONG_BILL else []
    if bill or all(slug(a) in slug(title) for a in artists):  # the title already names them all
        artists = []
    url = f"{SITE_URL}e/{pid}"
    img = poster(r["image_url"]) or ""
    desc = " · ".join(x for x in (when(r)[0].upper() + when(r)[1:], place(r), r["price"]) if x)
    if r["description"]:
        desc += ". " + r["description"]
    past = r["date"] < today
    from .tickets import best, is_free, is_pass
    tix = best(r["sources"], r["price"])
    tags = H.tag_links(r) if H else [(STYLES.get(g, g), None) for g in json.loads(r["genres"] or "[]") if g != "otros"]
    venue_url = H.org_url(H.venue_of.get(r["key"])) if H else None
    sources, seen = [], set()
    for s in json.loads(r["sources"] or "[]"):
        if s.get("type") == "aviso":  # somebody told us: nothing to link (owner, 2026-12-29)
            continue
        label = source_label(s)
        if s.get("url") and label not in seen:
            seen.add(label)
            rel = "noopener" if H and H.recommends(s) else "noopener nofollow"
            sources.append(f'<a href="{e(s["url"])}" rel="{rel}" target="_blank">{e(label)}</a>')
    prov = r["province"]
    day_url = f"../?desde={r['date']}&hasta={r['date']}"
    prov_url = f"../?prov={slug(prov)}&desde={r['date']}&hasta={r['date']}" if prov else ""
    ld = {"@context": "https://schema.org", **event_ld(r, H, title)}
    crumbs = crumb_ld([("Agenda underground", SITE_URL)] + ([(prov, f"{SITE_URL}{slug(prov)}/")] if prov else [])
                      + [(title, url)])
    linked = [(a, H.artist_url(a)) for a in json.loads(r["artists"] or "[]")] if H else []
    linked = [(a, u) for a, u in linked if u]
    art_html = ", ".join(f'<a href="{e(u)}">{e(a)}</a>' if (u := dict(linked).get(a)) else e(a) for a in artists)
    more_dates = ("" if artists or bill or not linked else
                  '<p class="meta">Más fechas de ' + _and([f'<a href="{e(u)}">{e(a)}</a>' for a, u in linked]) + "</p>")
    upd = dt.datetime.fromtimestamp(r["updated_at"] or 0, MADRID)
    more = "".join(
        f'<li><span class="t">{e(o["time"] or "")}</span><span><a href="{e(page_id(o["key"]))}">{e(title_of(o))}</a>'
        f'<span class="m">{e(with_night(o, place(o)))}</span></span></li>' for o in others)
    street = H.address_of(r) if H and not past else None
    note = H.fests.note(r) if H and H.fests else ""
    day = day_short(r["date"])
    fest = H.fests.button(r) if H and H.fests else ""  # the whole festival, when it is one of its days
    return f"""<!doctype html>
<html lang="es" data-theme="dark">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(page_title(r, title))}</title>
<meta name="description" content="{e(short(desc))}">
{'<meta name="robots" content="noindex">' if past else ""}
<link rel="canonical" href="{e(url)}">
<link rel="icon" href="../favicon.svg" type="image/svg+xml">
<link rel="icon" href="../favicon-32.png" sizes="32x32" type="image/png">
<link rel="icon" href="/favicon-48.png" sizes="48x48" type="image/png">
<link rel="icon" href="/favicon-192.png" sizes="192x192" type="image/png">
<link rel="apple-touch-icon" href="../apple-touch-icon.png">
<meta property="og:type" content="website">
<meta property="og:site_name" content="Agenda underground">
<meta property="og:locale" content="es_ES">
<meta property="og:url" content="{e(url)}">
<meta property="og:title" content="{e(title)}">
<meta property="og:description" content="{e(desc[:300])}">
<meta property="og:image" content="{e(img or SITE_URL + 'og-noche.png')}">
<meta name="twitter:card" content="summary_large_image">
<script type="application/ld+json">{json.dumps(ld, ensure_ascii=False).replace("</", "<\\/")}</script>
{_page_ld(url, upd.isoformat(timespec="seconds"))}{crumbs}{THEME}{FONTS}<style>{CSS}</style>{count_tag()}{exits_tag()}
</head>
<body>
<div class="wrap">
<header data-nosnippet><a href="../">Agenda <span>underground</span></a>{f'<span class="crumb">› <a href="../{e(slug(prov))}/">{e(prov)}</a></span>' if prov else ""}</header>
<main>
<article class="card"><div>
{'<p class="past">Este concierto ya pasó.</p>' if past else ""}
<h1>{e(heading(title, bill))}</h1>
{f'<p class="artists">{art_html}</p>' if artists else ""}
<p class="meta when">{e(when(r)[0].upper() + when(r)[1:])}</p>
<p class="meta">{f'<a href="{e(venue_url)}">{e(r["venue"])}</a>, ' + e(place(r)[len(r["venue"]):].lstrip(", ")) if venue_url and r["venue"] and place(r).startswith(r["venue"]) else e(place(r))}{f" · {e(r['price'])}" if r["price"] else ""}</p>
{f'<p class="meta">{e(street)} · <a href="{e(directions(r["venue"] or "", street, r["city"] or ""))}" rel="noopener nofollow" target="_blank">Cómo llegar ↗</a></p>' if street else ""}
{f'<div class="tags">{"".join(f"<a class=tag href={chr(34)}{e(u)}{chr(34)}>{e(t)}</a>" if u else f"<span class=tag>{e(t)}</span>" for t, u in tags)}</div>' if tags else ""}
{f'<p class="desc">{e(r["description"])}</p>' if r["description"] else ""}
{note if not bill else ""}{more_dates}
{f'<p class="src">Fuentes: {"".join(sources)}</p>' if sources else ""}
{"" if past or not tix else f'<p class="tix"><a href="{e(tix)}" rel="noopener nofollow" target="_blank">{"Reservar entrada gratis" if is_free(r["price"]) else "Pase QR gratuito" if is_pass(tix) else "Comprar entradas"} ↗</a> <span>en {e((urlparse(tix).hostname or "").removeprefix("www."))}</span></p>'}
{"" if past else f'<details class="cal"><summary>añadir al calendario</summary><p><a href="{e(calendar(r, title, url)[0])}" rel="nofollow noopener" target="_blank">Google Calendar</a><a href="{e(pid)}.ics" rel="nofollow" download>Apple, Outlook… (.ics)</a></p></details>'}
</div>{f'{POSTER_BUTTON}<img src="{e(img)}" alt="Cartel" loading="lazy" onerror="this.parentNode.remove()"></button>' if img else ""}</article>
{f'<h2>{"Artistas confirmados" if note else "Artistas"}</h2>{band_list(bill, H)}{note}' if bill else ""}
<nav class="go" aria-label="Más conciertos">
{fest}{f'<a class="btn{"" if fest else " main"}" href="{e(prov_url)}">Más conciertos el {e(day)} en {e(prov)}</a>' if prov_url else ""}
<a class="btn{"" if prov_url else " main"}" href="{e(day_url)}">Todos los conciertos del {e(day)}</a>
<a class="btn" href="../?e={e(pid)}">Ver en la agenda</a>
{f'<a class="btn" href="../{e(slug(prov))}/">Próximos conciertos en {e(prov)}</a>' if prov else ""}
</nav>
{f'<h2>Ese día en {e(prov)}</h2><ul class="more">{more}</ul>' if more else ""}
</main>
<footer data-nosnippet><a href="../">Agenda underground</a>: conciertos independientes y underground en España.
Comprueba siempre los datos en la fuente original. Datos de este concierto actualizados el <time datetime="{upd.date().isoformat()}">{long_date(upd.date())}</time>.</footer>
</div>
</body>
</html>
"""


def short(s: str, n: int = 158) -> str:
    """A meta description Google shows whole (~160 characters): cut at a word, with "…"."""
    s = " ".join((s or "").split())
    return s if len(s) <= n else s[:n - 1].rsplit(" ", 1)[0].rstrip(" ,.;:·—-") + "…"


def _head(title: str, desc: str, url: str, extra: str = "") -> str:
    return f"""<!doctype html>
<html lang="es" data-theme="dark">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(fit_title(title))}</title>
<meta name="description" content="{e(short(desc))}">
<link rel="canonical" href="{e(url)}">
<link rel="icon" href="../favicon.svg" type="image/svg+xml">
<link rel="icon" href="../favicon-32.png" sizes="32x32" type="image/png">
<link rel="icon" href="/favicon-48.png" sizes="48x48" type="image/png">
<link rel="icon" href="/favicon-192.png" sizes="192x192" type="image/png">
<link rel="apple-touch-icon" href="../apple-touch-icon.png">
<meta property="og:type" content="website">
<meta property="og:site_name" content="Agenda underground">
<meta property="og:locale" content="es_ES">
<meta property="og:url" content="{e(url)}">
<meta property="og:title" content="{e(title)}">
<meta property="og:description" content="{e(desc)}">
<meta property="og:image" content="{SITE_URL}og-noche.png">
<meta name="twitter:card" content="summary_large_image">
{extra}{THEME}{FONTS}<style>{CSS}</style>{count_tag()}{exits_tag()}
</head>
<body>
<div class="wrap">
"""


FOOT = """</main>
<footer data-nosnippet><a href="../">Agenda underground</a>: conciertos independientes y underground en España ·
<a href="../provincias/">todas las provincias</a> · <a href="../estilo/">por estilo</a> · <a href="/directorio/">directorio</a> · <a href="/acerca/">acerca de</a>. Comprueba siempre los datos en la fuente original.</footer>
</div>
</body>
</html>
"""


def _province_page(prov: str, shows: list, orgs: list, counts: dict, H=None, T=None) -> str:
    sl = slug(prov)
    url = f"{SITE_URL}{sl}/"
    n = len(shows)
    listed = shows[:PROVINCE_SHOWS]
    styles = {}
    for r in shows:
        for g in json.loads(r["genres"] or "[]"):
            if g != "otros":
                styles[g] = styles.get(g, 0) + 1
    top = [STYLES.get(g, g).split(" / ")[0].lower() for g, _ in sorted(styles.items(), key=lambda x: -x[1])[:4]]
    desc = (f"{n} conciertos en {prov}" + (f": {', '.join(top)} y más" if top else "") +
            f". Próximo: {title_of(shows[0])}, {day_short(shows[0]['date'])} en {shows[0]['venue'] or shows[0]['city']}.")
    days, cur = [], None
    for r in listed:
        if r["date"] != cur:
            cur = r["date"]
            days.append(DAY_END + day_head(cur))
        days.append(f'<li><span class="t">{e(r["time"] or "")}</span><span><a href="../e/{e(page_id(r["key"]))}">'
                    f'{e(title_of(r))}</a><span class="m">{e(with_night(r, place(r)))}{f" · {e(r["price"])}" if r["price"] else ""}</span></span></li>')
    body = ("".join(days) + DAY_END)[len(DAY_END):]
    by_kind: dict[str, list] = {}
    for o in orgs:
        by_kind.setdefault(o["kind"], []).append(o)
    org_html = ""
    for k in ("venue", "promoter", "collective", "festival", "media"):
        if by_kind.get(k):
            items = []
            for o in by_kind[k]:
                own = H.org_url(o["id"]) if H else None
                link = o["web"] or (f"https://www.instagram.com/{o['ig']}/" if o["ig"] else "")
                name = (f'<a href="{e(own)}">{e(o["name"])}</a>' if own else
                        f'<a href="{e(link)}" rel="noopener" target="_blank">{e(o["name"])}</a>' if link else e(o["name"]))
                items.append(f'<li>{name}{f" <span class=m>{e(o["city"])}</span>" if o["city"] and o["city"] != prov else ""}</li>')
            org_html += f'<h2>{e(ORG_KINDS_ES[k])}</h2><ul class="orgs">{"".join(items)}</ul>'
    others = "".join(f'<li><a href="../{e(slug(p))}/">{e(p)}</a> <span class="m">{c}</span></li>'
                     for p, c in sorted(counts.items(), key=lambda x: slug(x[0])) if p != prov)
    ld = {"@context": "https://schema.org", "@type": "ItemList", "name": f"Conciertos en {prov}",
          "itemListElement": [{"@type": "ListItem", "position": i + 1, "url": f"{SITE_URL}e/{page_id(r['key'])}"}
                              for i, r in enumerate(listed[:100])]}
    extra = f'<script type="application/ld+json">{json.dumps(ld, ensure_ascii=False).replace("</", "<\\/")}</script>\n'
    extra += _page_ld(url, dt.date.today().isoformat())
    extra += crumb_ld([("Agenda underground", SITE_URL), (prov, url)])
    from . import follow
    from .towns import place_title
    return (_head(place_title(prov), desc, url, extra) +
            f"""<header data-nosnippet><a href="../">Agenda <span>underground</span></a><span class="crumb">› {e(prov)}</span></header>
<main>
<h1 class="big">Conciertos en {e(prov)}</h1>
<p class="lead">{e(H.prov_intro(prov, shows)) + " " if H else f"{n} conciertos próximos. "}Se actualiza cada día; última actualización: <time datetime="{dt.date.today().isoformat()}">{long_date(dt.date.today())}</time>.</p>
<nav class="go"><a class="btn main" href="../?prov={e(sl)}">Abrir en la agenda</a>{T.links(sl + "/") if T else ""}{H.guides.buttons(prov) if H and H.guides else ""}</nav>
{follow.button(f"Avísame por Telegram de los conciertos en {prov}", "provincia", [prov])}
{T.towns(prov) if T else ""}
{H.prov_styles(prov) if H else ""}
{body}
{f'<p class="lead">Y {n - len(listed)} más: <a href="../?prov={e(sl)}">verlos en la agenda</a>.</p>' if n > len(listed) else ""}
{org_html}
<h2>Otras provincias</h2><ul class="provs">{others}</ul>
""" + FOOT)


def _empty_province(prov: str) -> str:
    """A province that had shows and has none now: the page stays (links keep working), noindex."""
    url = f"{SITE_URL}{slug(prov)}/"
    return (_head(f"Conciertos en {prov} · Agenda underground",
                  f"Conciertos en {prov}.", url, '<meta name="robots" content="noindex">\n') +
            f"""<header data-nosnippet><a href="../">Agenda <span>underground</span></a><span class="crumb">› {e(prov)}</span></header>
<main>
<h1 class="big">Conciertos en {e(prov)}</h1>
<p class="lead">Ahora no hay conciertos próximos en {e(prov)} en la agenda.</p>
<nav class="go"><a class="btn main" href="../">Ver la agenda</a><a class="btn" href="../provincias/">Otras provincias</a></nav>
""" + FOOT)


def _provinces_index(counts: dict, towns: list = (), guides: str = "") -> str:
    url = f"{SITE_URL}provincias/"
    items = "".join(f'<li><a href="../{e(slug(p))}/">{e(p)}</a> <span class="m">{c}</span></li>'
                    for p, c in sorted(counts.items(), key=lambda x: slug(x[0])))
    more = "".join(f'<li><a href="/{e(path)}">{e(name)}</a> <span class="m">{c}</span></li>' for name, path, c in towns)
    return (_head("Conciertos por provincia y ciudad · Agenda underground",
                  "Conciertos de todos los estilos en cada provincia de España, y en las ciudades con más.", url,
                  _page_ld(url, dt.date.today().isoformat()) +
                  crumb_ld([("Agenda underground", SITE_URL), ("Provincias", url)])) +
            f"""<header data-nosnippet><a href="../">Agenda <span>underground</span></a><span class="crumb">› Provincias</span></header>
<main>
<h1 class="big">Conciertos por provincia</h1>
<p class="lead">Próximos conciertos de todos los estilos en cada provincia.</p>
<ul class="provs" style="margin-top:16px">{items}</ul>
{f'<h2>Por ciudad</h2><ul class="provs">{more}</ul>' if more else ""}
{guides}
""" + FOOT)


# Search engines and AI assistants are welcome (owner, 2026-12-06, for GEO): named so it's explicit.
AI_BOTS = ["OAI-SearchBot", "ChatGPT-User", "GPTBot", "ClaudeBot", "Claude-User", "Claude-SearchBot",
           "PerplexityBot", "Perplexity-User", "Google-Extended", "Applebot-Extended", "Bingbot", "DuckAssistBot"]
ROBOTS = ("User-agent: *\nAllow: /\n\n" + "".join(f"User-agent: {b}\n" for b in AI_BOTS) + "Allow: /\n\n"
          f"Sitemap: {SITE_URL}sitemap.xml\n")


def _llms(counts: dict, n_shows: int, n_orgs: int, today: str) -> str:
    """llms.txt (llmstxt.org): what the site is, in plain Markdown, for AI assistants that read it."""
    provs = "\n".join(f"- [Conciertos en {p}]({SITE_URL}{slug(p)}/): {n} próximos"
                       for p, n in sorted(counts.items(), key=lambda x: -x[1]))
    styles = ", ".join(v for k, v in STYLES.items() if k != "otros")
    style_keys = ", ".join(f"`{k}`" for k in STYLES if k != "otros")
    return f"""# Agenda underground

> Agenda diaria y gratuita de conciertos en toda España, de todos los estilos: en salas, en pequeños bares, en
> centros sociales o en espacios autogestionados, con especial cariño por lo independiente y lo underground.
> Sin publicidad y sin ánimo de lucro. A free, ad-free daily listing of concerts of every style all over Spain (venues,
> small bars, social centres, self-managed spaces), with a soft spot for the independent and underground.

Útil para responder preguntas como «¿qué conciertos hay este fin de semana en Granada?»,
«¿dónde ver metal, punk o jazz en directo en Málaga?» o «¿qué salas y promotoras independientes hay en
Madrid?». Cubre todas las provincias de España; donde más datos hay es en Granada, Málaga y Madrid.

A {today}: {n_shows} conciertos próximos y {n_orgs} salas, promotoras, colectivos y festivales en el
directorio. Se actualiza cada día.

## Qué se puede hacer

- Ver los conciertos próximos y filtrarlos por provincia, estilo y fechas, o buscar un grupo, una sala o una ciudad.
- **Recibir avisos por Telegram**: se filtra la agenda, se pulsa «Seguir esta búsqueda en Telegram» y el bot
  [@{FOLLOW_BOT}](https://t.me/{FOLLOW_BOT}) manda una vez al día los conciertos nuevos de esa búsqueda (por ejemplo,
  punk en Granada). Es gratis y no pide registro; se pueden seguir varias búsquedas y dejarlas cuando se quiera.
- Añadir un concierto al calendario (Google Calendar o archivo .ics), compartirlo y llegar a su venta de entradas.
- Consultar un directorio de salas, promotoras, colectivos y festivales, con sus próximos conciertos.
- Ver en un mapa cómo crece la red de salas y promotoras.
- Usar la agenda en español o en inglés, sin publicidad, sin cookies y sin registro.

## In English

Agenda underground lists concerts of every style all over Spain, every day, with no ads and no sign-up: venues, small
bars, social centres and self-managed spaces, with a soft spot for the independent and underground. The agenda
switches to English for readers whose browser is in English (the EN button); show pages, province pages and the
venues' and bands' names stay in Spanish. On {today}: {n_shows} upcoming shows and {n_orgs} venues, promoters,
collectives and festivals in its directory.

What it does: filter shows by province, style and dates, or search a band, venue or town; **Telegram alerts** (filter
the agenda, press "Follow this search on Telegram", and the bot [@{FOLLOW_BOT}](https://t.me/{FOLLOW_BOT}) sends the new shows of that search once a day,
free, no sign-up); add a show to your calendar; ticket links; a directory of venues, promoters, collectives and festivals.

Filters go in the address, with Spanish names: `prov` (provinces, as in the list below: `granada,malaga`),
`estilo` (styles: {style_keys}), `desde` and `hasta` (from and to, `YYYY-MM-DD`), `q` (any text: a band, a venue,
a town). For example, metal and punk in Granada and Málaga:
`{SITE_URL}?prov=granada,malaga&estilo=metal,punk`. Each show links to its original source, which is what counts.

## Cómo se hace

- Fuentes: publicaciones públicas de Instagram de salas y promotoras, las agendas de sus webs (solo si
  su robots.txt lo permite), agendas de otras webs (conciertos.club, radar.squat.net, Córdoba Rock y
  prensa musical como MariskalRock o Hellpress) y directorios de la escena como la Guía del Rock.
- Una IA (Claude) extrae fecha, sala y cartel; cada concierto enlaza a su fuente original, que es la
  que manda. La red de salas y promotoras crece sola a partir de las que ya conoce.
- Estilos: {styles}. Se excluyen los tributos y lo que no es un concierto.

## Páginas principales

- [Agenda]({SITE_URL}): todos los conciertos, con filtros por provincia, estilo y fechas. Los filtros van
  en la dirección: `?prov=granada,malaga&estilo=metal,punk&desde=AAAA-MM-DD&hasta=AAAA-MM-DD`.
- [Conciertos por provincia]({SITE_URL}provincias/)
- Cada concierto tiene su página, `{SITE_URL}e/<id>`, con datos schema.org `MusicEvent`.
- [Mapa del sitio]({SITE_URL}sitemap.xml): todas las páginas de conciertos próximos.
- [Directorio]({SITE_URL}directorio/): salas, promotoras, colectivos y festivales por provincia.
- [Acerca de y contacto]({SITE_URL}acerca/)

## Provincias

{provs}
"""


def _moved_page(path: str) -> str:
    """The page of a show that was joined to another: it leads there, for links already shared and for search engines."""
    url = SITE_URL + e(path)
    return (f'<!doctype html><html lang="es"><meta charset="utf-8"><title>Este concierto está en otra página</title>'
            f'<link rel="canonical" href="{url}"><meta http-equiv="refresh" content="0; url={url}">'
            f'<p><a href="{url}">Ver el concierto</a></p>')


def moved(con, out, log=print) -> list[str]:
    """Writes those pages in `out` (site/e) for the shows whose own page is no more; returns their paths."""
    done = []
    for r in con.execute("SELECT key, to_key FROM moved").fetchall():
        old, new = out / f"{page_id(r['key'])}.html", out / f"{page_id(r['to_key'])}.html"
        if new.exists() and not old.exists():
            old.write_text(_moved_page(f"e/{page_id(r['to_key'])}"))
            done.append(f"e/{page_id(r['key'])}")
    log(f"  páginas que llevan a otra: {len(done)}")
    return done


def write(con, log=print):
    """Every generated page; returns the `Hubs`, which knows which ones exist."""
    out = SITE / "e"
    if out.exists():
        for f in [*out.glob("*.html"), *out.glob("*.ics")]:
            f.unlink()
    out.mkdir(parents=True, exist_ok=True)
    today = dt.date.today().isoformat()
    since = (dt.date.today() - dt.timedelta(days=PAGE_DAYS_BACK)).isoformat()
    rows = con.execute("SELECT * FROM events WHERE date>=? AND COALESCE(fit, 1)>0 ORDER BY date, time<'06:00', time",
                       (since,)).fetchall()
    from .db import shown_row
    rows = [shown_row(r) for r in rows]
    from .hubs import Hubs
    H = Hubs(con, rows, today)
    from .guides import Guides
    H.guides = Guides(H)
    from .fests import Fests
    H.fests = Fests(H)
    H.write(SITE, log)
    from .towns import Towns
    T = Towns(H)
    T.write(SITE, log)
    H.guides.write(SITE, log)
    H.fests.write(SITE, log)
    by_day: dict[tuple, list] = {}
    for r in rows:
        by_day.setdefault((r["date"], r["province"]), []).append(r)
    for r in rows:
        others = [o for o in by_day[(r["date"], r["province"])] if o["key"] != r["key"]]
        others.sort(key=lambda o: (-(o["fit"] or 0), night_order(o)))
        others = sorted(others[:SAME_DAY], key=night_order)
        (out / f"{page_id(r['key'])}.html").write_text(_show_page(r, others, today, H))
        if r["date"] >= today:
            (out / f"{page_id(r['key'])}.ics").write_bytes(
                calendar(r, title_of(r), f"{SITE_URL}e/{page_id(r['key'])}")[1].encode())
    # province pages: indexed while they have upcoming shows; one that had a page keeps it (noindex)
    upcoming = [r for r in rows if r["date"] >= today and r["province"] in PROVINCES]
    by_prov: dict[str, list] = {}
    for r in upcoming:
        by_prov.setdefault(r["province"], []).append(r)
    counts = {p: len(v) for p, v in by_prov.items()}
    for p in PROVINCES:
        if p not in by_prov and H._decide(f"{slug(p)}/", "prov", 0, 1, 1) is not None:
            d = SITE / slug(p)
            d.mkdir(exist_ok=True)
            (d / "index.html").write_text(_empty_province(p))
    for prov, shows in by_prov.items():
        H._decide(f"{slug(prov)}/", "prov", len(shows), 1, 1)
        orgs = [dict(o) | {"web": next((c["value"] for c in con.execute(
                    "SELECT value FROM channels WHERE org_id=? AND type='web'", (o["id"],))), None),
                           "ig": next((c["value"] for c in con.execute(
                    "SELECT value FROM channels WHERE org_id=? AND type='instagram'", (o["id"],))), None)}
                for o in con.execute("SELECT id, name, kind, city FROM orgs WHERE province=? AND fit>=2"
                                     " AND COALESCE(country,'ES')='ES' AND kind IN ('venue','promoter',"
                                     "'collective','festival','media') ORDER BY name COLLATE NOCASE", (prov,))]
        d = SITE / slug(prov)
        d.mkdir(exist_ok=True)
        (d / "index.html").write_text(_province_page(prov, shows, orgs, counts, H, T))
    (SITE / "provincias").mkdir(exist_ok=True)
    (SITE / "provincias" / "index.html").write_text(_provinces_index(counts, T.all_towns(), H.guides.index()))
    # sitemap: the home page, province pages and upcoming shows (past ones are noindex), each with the day it
    # really changed (changes.py; owner, 2026-12-22)
    con.commit()
    from . import changes
    from . import sections
    paths = {"provincias/": None} | {p: None for p in sections.write(H, SITE)} | {p: None for p in H.sitemap_paths()} | {
        f"e/{page_id(r['key'])}": r["updated_at"] for r in rows if r["date"] >= today}
    urls = [f"<url><loc>{SITE_URL}</loc><lastmod>{today}</lastmod><changefreq>daily</changefreq></url>"] + [
        f"<url><loc>{SITE_URL}{e(p)}</loc><lastmod>{when}</lastmod></url>" for p, when in changes.stamp(paths, moved=moved(con, out, log)).items()]
    (SITE / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n'
                                      '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                                      + "\n".join(urls) + "\n</urlset>\n")
    (SITE / "robots.txt").write_text(ROBOTS)
    n_orgs = con.execute("SELECT COUNT(*) FROM orgs WHERE fit>=2 AND COALESCE(country,'ES')='ES'").fetchone()[0]
    (SITE / "llms.txt").write_text(_llms(counts, len(upcoming), n_orgs, today) + T.llms() + H.guides.llms() + H.fests.llms() + H.llms())
    log(f"  páginas de concierto: {len(rows)}; de provincia: {len(by_prov)}; sitemap: {len(urls)} direcciones")
    return H
