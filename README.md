# Agenda Cultural

A personal, daily-updated agenda of underground cultural events in Spain: metal, hardcore, punk,
post-punk, DIY spaces and squats (CSA/CSO), flamenco, jazz, experimental and other niche scenes.

**Site:** https://miguelsr.js.org/agenda-cultural/

Most of these shows are only announced on Instagram, on small venue websites or in self-managed
spaces' own calendars, so no single listing covers them. This project builds and keeps growing a
**network of venues, promoters, collectives and festivals**, reads what each of them publishes and
turns it into one filterable agenda (province, style, dates) plus a directory of the scene.

## How it works

```
          seeds.txt, venues.txt  (starting points chosen by hand)
                     │
   ┌─────────────────┼──────────────────────────┬─────────────────────┐
   ▼                 ▼                          ▼                     ▼
 Instagram        organisation websites     conciertos.club       radar.squat.net
 (anonymous,      (agenda page → event      (schema.org data       (open API,
  paced)           pages, read with Claude)  per province)          squats)
   │                 │                          │                     │
   └──── events + who organises them + where ───┴─────────────────────┘
                     │
                     ▼
        network of organisations (orgs + channels)
        ├─ classified by Claude: kind, province, styles, fit 0–3
        ├─ new venues/organisers named by events join the network
        └─ their websites are looked up and read in later runs
                     │
                     ▼
        data/agenda.db (SQLite) ──► site/data.js ──► GitHub Pages
```

- **Discovery grows the network by itself.** Instagram accounts mentioned by relevant accounts,
  organisers named on event pages ("X presenta…"), and venues hosting relevant shows all become
  organisations; relevant ones (fit ≥ 2) get their website looked up and their agenda read.
  Instagram is one channel among others: an organiser that only exists on a website counts the same.
- **Claude does the reading.** Classification, event extraction from captions, posters and web
  pages, and picking event links from an agenda page all go through `claude -p` (the Claude Code
  CLI) with a JSON schema and no tools beyond what each step needs. Scraped text is treated as data.
- **Relevance (`fit`)**: 3 core underground, 2 independent/niche, 1 generalist, 0 mainstream,
  tributes or party nights (hidden by default on the site).
- **Polite by design.** Instagram is fetched without an account, one profile at a time, at least
  90 s apart, with long back-offs when it pushes back. Websites are read only if `robots.txt`
  allows both this client and Anthropic's crawlers, 5 s apart per host, and only new pages.
- **Press listings** (TodoHeavyMetal, Hellpress, MariskalRock, WebMetalExtremo) catch big tours and
  small festivals announced months ahead, which conciertos.club (about two months per province)
  and the latest 12 Instagram posts of a venue miss.
- **Daily budgets** (`agenda/budget.py`) cap Claude calls, web searches, Instagram requests and new
  websites per day, shared by every run; when one is spent, only that step stops.

## Running it

Requirements: Python 3.12+, the [Claude Code](https://claude.com/claude-code) CLI signed in (found
on `PATH`, in the VS Code extension, or via `$CLAUDE_BIN`), `sqlite3`, and `gh` for publishing.

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m agenda seed          # load seeds.txt
.venv/bin/python -m agenda daily         # everything below, in order
.venv/bin/python -m agenda status
```

The site has three views: the agenda, a directory of organisations and a **network** page showing
how discovery grew from the seeds on a map of Spain, day by day.

Open `site/index.html` directly (it reads `site/data.js`, so it works from `file://`).

| Command | What it does |
|---|---|
| `cc [Provincia …]` | conciertos.club province pages: events and venue directory |
| `radar` | radar.squat.net events for the next weeks |
| `refresh --max N` | re-fetch tracked Instagram accounts (adaptive: daily to weekly) |
| `discover --max N` | fetch pending Instagram accounts, classify them, follow their mentions |
| `extract` | events from new Instagram posts (and posters when needed) |
| `orgs` | update the network of organisations and classify new ones |
| `sites --max N` | find websites for relevant organisations and queue them for reading |
| `venues [--force] [--only NAME]` | read queued websites' agendas: events and organisers (`--only`: one venue, now) |
| `listings [--force]` | metal press concert listings (`listings.txt`): only new chunks go to Claude |
| `promoters` | organisers found on websites, with their Instagram handle if known |
| `merge [--apply]` | list (or join) duplicate organisations |
| `build` | write `site/data.js` (and today's growth snapshot) |
| `status` | accounts, network size and growth, today's budget use |
| `daily` | all of the above in a sensible order |

## Scheduling and hosting

Instagram refuses datacenter IPs, so the daily run happens on a Mac (`run-daily.sh`, started by
the launchd job in `launchd/`). When it finishes, `publish.sh` uploads the database to the `data`
release of this repository and triggers the `daily` GitHub Actions workflow, which restores it,
refreshes conciertos.club, builds the site and deploys it to GitHub Pages. The workflow also runs on
its own schedule, so the site stays current when the Mac is off. No Claude credentials live in GitHub.

## Public API

Other websites can use the events, for example "shows within 30 km of a place between two dates".
Documentation and a live explorer: https://miguelsr.js.org/agenda-cultural/api/

GitHub Pages is static, so it can't answer query parameters itself. The build writes
`site/api/events.json` (every upcoming event with `lat`/`lon` of its town) and `site/api/places.json`
(towns and province centres for `near=`); `site/api/agenda.js` downloads them and filters by distance,
dates, province, style and text:

```html
<script src="https://miguelsr.js.org/agenda-cultural/api/agenda.js"></script>
<script>
  AgendaCultural.events({ near: "Granada", km: 30, from: "2026-12-05", to: "2026-12-14" })
    .then((r) => console.log(r.total, r.events));
</script>
```

The docs page reads the same parameters from its URL
(`api/?near=Granada&km=30&from=2026-12-05&to=2026-12-14`) and shows the result, and
`AgendaCultural.params(location.search)` turns any page's query string into options. Towns are
located once with Nominatim (OpenStreetMap; at most 60 new towns per build, 1 request/s) and cached;
a town that can't be found uses its province's centre (`precision: "province"`).

## Layout

```
agenda/
  config.py     paths, provinces, style taxonomy, pacing constants
  db.py         SQLite schema (accounts, posts, events, venues) and event merging
  ig.py         anonymous, paced Instagram client (one request per profile)
  discover.py   snowball discovery through @mentions
  triage.py     guesses what a mentioned account is before spending a request on it
  classify.py   classification of Instagram accounts
  events.py     event extraction from posts/posters; radar.squat.net
  cc.py         conciertos.club
  venues.py     websites: agenda page → event pages → events and organisers
  listings.py   long concert listings of the metal press, read in chunks
  orgs.py       the network: organisations, channels, website lookup, classification by events
  site.py       writes site/data.js and the public API files (site/api/events.json, places.json)
  places.py     coordinates of event towns (Nominatim, cached in the `places` table)
  network.py    writes site/network.js (the network page: nodes, links, map)
  geo.py        map of Spain's provinces (es-atlas, MIT) projected for that page
  budget.py     daily budgets shared by every run
  llm.py        `claude -p` wrapper with JSON schema
site/index.html the page (agenda, directory, sources)
site/api/       public API: agenda.js (client) and index.html (docs + query-parameter explorer)
seeds.txt       starting Instagram accounts
venues.txt      starting venue websites
listings.txt    metal press concert listings read daily
data/           database, images, pacing state (not in git)
```

`CLAUDE.md` records the design decisions and the reasons behind them.

## Sources not used

Sites whose `robots.txt` disallows Anthropic's crawlers (for example La Ganzúa, Bandsintown, DICE
and a number of venue websites) are not read. No paid scraping services are used.
