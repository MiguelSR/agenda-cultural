# Agenda Cultural

A daily-updated agenda of independent, non-commercial concerts and cultural events in Spain: small
venues, social centres and squats (CSA/CSO), self-managed spaces and independent promoters, whatever
the style (metal, punk, hip hop, jazz, electronic, flamenco, experimental…).

**Site:** https://agendaunderground.es/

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

After a build, open `site/index.html` directly (it reads `site/data.js`, so it works from `file://`). The page is edited in `agenda/templates/index.html`; `site/index.html` is generated from it.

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
| `guide` | Córdoba Rock's Guía del Rock: associations and venues for the network |
| `check [--against DB]` | integrity and no large loss against another database (used by `publish.sh`) |
| `telegram setup\|poll\|process` | the owner's Telegram inbox (below) |
| `daily` | all of the above in a sensible order |

`publish.sh` waits for GitHub's deploy and sends a notice to the bot (`agenda telegram deployed`): site updated, or the run that failed.

### Telegram inbox

The owner sends additions from the phone to a private bot: shows (forwarded WhatsApp messages, plain text),
posters, links, Instagram handles, websites. Once, in a terminal:

1. In Telegram, @BotFather → `/newbot` (any name), then `/setjoingroups` → that bot → Disable.
2. `.venv/bin/python -m agenda telegram setup`: paste the token (not shown), then send the bot the
   `/start <code>` it prints. Only that Telegram account is answered from then on.
3. Install the hourly job (Telegram keeps messages 24 h):

```bash
cp launchd/com.miguel.agenda-telegram.plist ~/Library/LaunchAgents/ && launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.miguel.agenda-telegram.plist
```

The daily run reads the stored messages with one Claude call and answers with what it added. Requests that
aren't additions go to `data/telegram/notas.md`. Token and owner id: `data/telegram/config.json` (0600, not in git).

### Backups

`backup.sh` (run before each daily run) keeps a dated copy in `data/backups/` and in the `backups`
release on GitHub, 14 days each. `publish.sh` refuses to upload a database that fails `check` against
the published one (`AGENDA_FORCE_PUBLISH=1` to override). To restore:

```bash
gunzip -c data/backups/agenda-YYYY-MM-DD.db.gz > data/agenda.db && ./publish.sh
```

### Posters

`python -m agenda posters fetch` downloads our copies of the shows' posters into `data/posters/` (the
daily run does it). `publish.sh` uploads the new ones to the `posters` release; the deploy restores
them all. See `agenda/posters.py`.

### Tests

```bash
.venv/bin/pip install -r requirements-dev.txt && .venv/bin/python -m playwright install chromium
.venv/bin/python -m pytest -q
```

`tests/fixture.py` builds a small database (shows around today) into a temporary site
(`AGENDA_DATA`/`AGENDA_SITE`), never touching `data/` or `site/`. `test_shows.py`, `test_orgs.py` and
`test_pages.py` cover the rules (duplicate shows, organisations, schema.org, listings);
`test_build.py` the generated files (SEO, sitemap, contact address); `test_web.py` the page in
headless Chromium on a desktop and a phone (filters, shared links, open shows, theme, language,
first paint). A code push deploys only if they pass.

## Scheduling and hosting

Instagram refuses datacenter IPs, so the daily run happens on a Mac (`run-daily.sh`, started by
the launchd job in `launchd/`). When it finishes, `publish.sh` uploads the database to the `data`
release of this repository and triggers the `daily` GitHub Actions workflow, which restores it,
refreshes conciertos.club, builds the site and deploys it to GitHub Pages. The workflow also runs on
its own schedule, so the site stays current when the Mac is off. No Claude credentials live in GitHub.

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
  site.py       writes site/data.js
  pages.py      static pages per show (site/e/) and site/sitemap.xml
  network.py    writes site/network.js (the network page: nodes, links, map)
  geo.py        map of Spain's provinces (es-atlas, MIT) projected for that page
  budget.py     daily budgets shared by every run
  llm.py        `claude -p` wrapper with JSON schema
agenda/templates/index.html  the page (agenda, directory, network, about); the build writes site/index.html
seeds.txt       starting Instagram accounts
venues.txt      starting venue websites
listings.txt    metal press concert listings read daily
data/           database, images, pacing state (not in git)
```

`CLAUDE.md` records the design decisions and the reasons behind them.

## Sources not used

Sites whose `robots.txt` disallows Anthropic's crawlers (for example La Ganzúa, Bandsintown, DICE
and a number of venue websites) are not read. No paid scraping services are used.

## Instagram through Meta's API (optional)

`python -m agenda igapi setup` connects the site's professional Instagram account (linked to a Facebook Page, an
app in development mode at developers.facebook.com). Professional accounts are then read through Business
Discovery; personal ones, as before, anonymously. See `agenda/igapi.py`.

## Metrics

`python -m agenda metrics` gathers the figures of each day (requests, new shows, times, Claude calls) into `data/metrics.json`;
`metrics publish` (last step of `publish.sh`) also uploads it to the `metrics` branch. To see it in Grafana (it needs the
Infinity data source): `python tools/grafana-dashboard.py setup` once, then `… push`; or import `grafana/*.json` by hand.

## Licence

The code is under the MIT licence (see `LICENSE`). It doesn't cover what comes from others: the posters and the shows' data
(each show links its sources), the Archivo typeface (`site/archivo-OFL.txt`) and the map (es-atlas, MIT).
