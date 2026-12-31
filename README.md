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
- **Relevance (`fit`)** goes from 3 (the core scene) to 0 (never shown). See the [glossary](#glossary).
- **Polite by design.** Instagram is fetched without an account, one profile at a time, at least
  90 s apart, with long back-offs when it pushes back. Websites are read only if `robots.txt`
  allows both this client and Anthropic's crawlers, 5 s apart per host, and only new pages.
- **Press listings** (TodoHeavyMetal, Hellpress, MariskalRock, WebMetalExtremo) catch big tours and
  small festivals announced months ahead, which conciertos.club (about two months per province)
  and the latest 12 Instagram posts of a venue miss.
- **Daily budgets** (`agenda/budget.py`) cap Claude calls, web searches, Instagram requests and new
  websites per day, shared by every run; when one is spent, only that step stops.

## Glossary

What each word means here, what something must meet to be called that, and when it is read. In brackets, the word used on the
site or in the Spanish messages.

### The short version

1. A name turns up: somebody @mentions it on Instagram, a website names it, or a show takes place there.
2. It becomes an **organisation** when, depending on how it turned up:
   - *mentioned on Instagram*: we have read its account and it is a venue, promoter, collective, festival or media, not a band or a person;
   - *named on a website as the organiser of a show*: at once;
   - *a place where shows happen*: it has had 2 shows with fit 2 or 3, or 1 with fit 3, or has 2 upcoming shows on the site.
3. Claude gives it a **fit** from 0 to 3. With 2 or 3 it is in the **directory**.
4. If it has an Instagram account or a website we can read, it becomes a **source we read**: we go back to it regularly.
5. What it publishes becomes **shows**. Those with fit 1 to 3 are on the site.

Being in the directory and being read are two different things. An organisation can be in the directory with nothing to read
(no website found, a private account), and a big auditorium can be read without ever being in the directory.

### Things

| Term | What it is | What it must meet |
|---|---|---|
| **Show, event** (concierto, evento) | One performance: a date, a place, who plays. Found in several places, it is still one show with several sources. | A known date, in Spain. Without a date it isn't stored. |
| **Organisation** (organización) | Anybody who puts on or announces shows. There are five kinds, below. | One of the [ways in](#how-something-becomes-an-organisation). |
| **Venue** (sala) | A place with shows: a club, a bar, a theatre. | |
| **Promoter** (promotora) | Organises concerts, usually in other people's venues. | |
| **Collective** (colectivo) | A social centre, squat, ateneo or cultural association that programmes shows. It may have its own space. | |
| **Festival** (festival) | A festival, also the small ones. | |
| **Media** (medio) | A blog, radio, fanzine or agenda that announces other people's shows. | |
| **Band, artist** (grupo) | Who plays. Never an organisation: their accounts are read once, to find the promoters and venues they mention. | A page of its own: 1 upcoming show, and 2 counting the last 120 days. |
| **Account** (cuenta) | An Instagram profile, of anybody. Most accounts we know are only a name somebody mentioned. | |
| **Channel** (canal) | A way to reach an organisation: its Instagram, its website, its agenda page, its page on conciertos.club or another name it goes by. An organisation may have several. Instagram is never required. | |
| **Seed** (semilla) | A starting point chosen by hand: an account in `seeds.txt` or a website in `venues.txt`. An account in `seeds.txt` is always in the directory, whatever its fit. | |
| **Source** (fuente) | Where a show was found: a post, a page of a website, a listing. Each show links its own. | |
| **Listing** (agenda de prensa) | A website that lists other people's shows (`listings.txt`, union25.org, ventaoficial.es, conciertos.club). It gives us shows; it is not an organisation. | |
| **Network** (red) | All the organisations and how each was found. | |
| **Directory** (directorio) | The part of the network shown on the site. | One of the five kinds, in Spain, with fit 2 or 3. |

### Fit

How close something is to what the site is about. Claude gives it, to organisations and to shows separately.

| Fit | An organisation | A show |
|---|---|---|
| **3** | Core scene: metal, hardcore, punk, self-managed spaces. | The same. |
| **2** | Any small or independent place or organiser with original live music, of any style. | Independent or niche. |
| **1** | Big or institutional: arenas, auditoriums, chains, big tour promoters. Not in the directory. | Any other concert. It is shown. |
| **0** | Mostly tributes, covers or party nights, or not about music. Not in the directory. | Tributes and cover bands, and what isn't a concert. **Never shown.** Nor is anything that matches `veto.txt`. |

So a show can be on the site although its venue isn't in the directory. That is normal with big venues.

### How something becomes an organisation

| Way in | Condition |
|---|---|
| **Its Instagram account** | We have read the account and Claude says it is one of the five kinds. |
| **Its website** | It is in `venues.txt`, or the owner sent it. |
| **Named as organiser on a website** ("X presenta…") | Once is enough. |
| **Venue of shows we already have** | One of these: **2 shows with fit 2 or 3**, or **1 show with fit 3**, or **2 upcoming shows** that are on the site. With fewer, it is only the name of a place on a show. |
| **Venue in conciertos.club** | Being listed there. |
| **Guía del Rock** (Córdoba Rock's directory) | Being listed there. Its associations start with fit 2. |
| **The owner** | Told to the Telegram bot. It starts with fit 2. |

Two names that mean the same place are joined: same Instagram, same website, or nearly the same name in the same province.

**How its fit is decided.** With an Instagram account, from its bio and latest posts. Without one, from its shows: an organiser
needs one show, a venue needs one show with fit 2 or 3. Until then it has no fit and isn't in the directory. A fit decided from
shows is looked at again every 30 days.

### Where we read shows, and when

This is what "an organisation we read" means: at least one of the first two rows applies to it.

| What we read | Which ones | How often |
|---|---|---|
| **Followed account** (cuenta seguida) | Seeds; accounts of the five kinds, in Spain, with fit 2 or 3; and venues of any fit that hosted a show of fit 2 or 3 in the last 180 days or have one coming. | Every day if it posted in the last 10 days (45 for seeds and the core scene's organisers), every 3 days if in the last 45, every week otherwise. At most 525 a day (150 for personal accounts, read by the Mac): when more are due, seeds and the core scene go first and the rest wait. |
| **Read website** (web que leemos) | The site of a relevant organisation, or of **any venue with 1 upcoming show**. `robots.txt` must let us in. | Every 3 days, only its new pages. If no shows are found twice in a row, once every 30 days. At most 60 websites a day are read for the first time. |
| **A show's own page** (páginas borradas) | Upcoming shows with a page on their venue's or promoter's website. Gone on two days, the show is hidden. | Every 3 days if the show is in the next 30, every 10 otherwise. |
| **Listings** | `listings.txt`, union25.org, ventaoficial.es, conciertos.club. | Every day, only what is new. |
| **Radar** | radar.squat.net, the next 21 days. | Every day. |
| **The owner's messages** | What is sent to the Telegram bot. | Read every hour and published at once (not from 05:30 to about 10:00, during the daily run). |

**Accounts not known yet** wait in a queue (pendientes). Claude guesses what each one is from the text around the mention, and
likely promoters, venues, collectives and festivals go first. 300 are read each day, media last, apart from the daily run (`scout.yml`), and what they bring is classified and published that same day (`store.yml`). An account is only followed after
that first reading. Names enter the queue from the mentions of seeds and of accounts in Spain with fit 2 or
3, and from websites and directories that give an account.

**Websites not known yet** are looked up: first in the links of the Instagram bio, then with a web search, the venues with most
upcoming shows first. A website is accepted if it loads, `robots.txt` lets us read it and it names the organisation.

### From a post or a page to a show

1. **Read.** Instagram's official API if the account is professional; if not, the public page, without an account. Posts from the
   last 60 days count. Websites: each show's own page, or the agenda itself if it has none.
2. **Extract** (extracción). Claude takes the shows out of the text. It looks at the poster only when the text lacks the date or
   the place. This applies to accounts with fit 1 or more, and to seeds.
   It goes on while the accounts are still being read, eight posts at a time.
3. **Join** (duplicados). The same day and place with a name in common is the same show: its sources are added up. Doubtful pairs
   are judged by Claude.
4. **Style** (estilos). Shows that came without one get the band's usual style, if known; else Claude reads the announcement and the band's own Instagram (100 accounts a day) for it. What it doesn't know is asked again when there is something new, or after 60 days.
5. **Review** (revisión). Claude reads whole days of the next 30 again and corrects slips. What it can't settle, about a show or about an organisation of the directory (its town, above all), is looked into by the daily Claude session, which corrects what it can prove and asks the owner the rest on Telegram.
6. **Publish.** The site is built and deployed. A show leaves the agenda after its date; its page stays 120 days.

### Questions that come up

- **An organisation is in the directory but has no shows. Why?** It has none upcoming, we can't read its website or account, or it
  only announces them in stories, which we can't see. Its entry says what is read and when.
- **I added a venue and its shows don't appear.** Its account or website has to be read first: usually the next daily run.
- **A venue has had shows on the site for a while and isn't in the directory.** It has too few shows to become an
  organisation (see the table above), it is waiting for its fit, or its fit is 0 or 1.
- **What counts as a new show in the figures?** A show on the site, counted once, on the day it came in and for the source that
  brought it first. Duplicates joined later stop counting.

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
| `follow send [--dry]\|setup` | the public bot's morning messages for followed searches (below) |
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

That job also reads the Instagram posts shared with the bot (GitHub can't open them): the Mac has to be on for a while. Any post from the
app, "Compartir" → Telegram → the bot; within an hour or two, with the Mac on (or without it when the
message also names the account, "@salatren", if it is a professional one, or when we already keep that post), its shows are added if they are in Spain, and it answers.

The daily run reads the stored messages with one Claude call and answers with what it added. Requests that
aren't additions go to `data/telegram/notas.md`. Token and owner id: `data/telegram/config.json` (0600, not in git).

### Following a search on Telegram

Readers can follow a search (provinces, styles, words) with "Seguir esta búsqueda en Telegram" under the filters; a public bot sends them
every morning the new shows of it. The bot is answered by a Cloudflare Worker (`bot/`, free plan), which keeps in Cloudflare's
D1 only each chat's number, the search's code and the last day sent; `.github/workflows/follow.yml` sends the messages at
9:00 from the published database (`agenda follow send`), one message per search and day whatever its followers; a new follower gets the next 7 days at once, from
the Worker (`site/seguir-7d.json`). The Mac takes no
part, except counting followers for Grafana (the Worker's public `/stats`). Once:

1. In Telegram, @BotFather → `/newbot` (a public name), `/setjoingroups` → Disable.
2. A free Cloudflare account, then `cd bot && npx wrangler login`.
3. `npx wrangler d1 create agenda-seguir --location weur`, its `database_id` into `bot/wrangler.toml`,
   `npx wrangler d1 execute agenda-seguir --remote --file schema.sql`, `npx wrangler deploy`.
4. `.venv/bin/python -m agenda follow setup`: the bot's token (not shown) and the Worker's address go to Cloudflare's and
   GitHub's secrets, with two random keys, and the webhook is set.
5. The bot's name in `config.FOLLOW_BOT`: the button and the about page's paragraph appear.

### Backups

`backup.sh` (run before each daily run, on GitHub) keeps a dated copy in the `backups`
release on GitHub, 14 days each. `publish.sh` refuses to upload a database that fails `check` against
the published one (`AGENDA_FORCE_PUBLISH=1` to override). To restore:

```bash
gh release download backups -p agenda-YYYY-MM-DD.db.gz && gunzip -c agenda-YYYY-MM-DD.db.gz > data/agenda.db && AGENDA_FORCE_PUBLISH=1 ./publish.sh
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

GitHub runs them all in every publish; if one fails, nothing is published.

## Scheduling and hosting

The daily run happens on GitHub Actions (`.github/workflows/daily-run.yml`, 05:30 in Madrid, two jobs: GitHub
gives a job 6 hours). It restores the database from the `data` release, reads every source (Instagram through
Meta's API, websites, listings, union25, radar, conciertos.club), runs Claude with the owner's subscription
(`CLAUDE_CODE_OAUTH_TOKEN`), and `publish.sh` uploads the database and posters and triggers `daily.yml`, which
builds the site and deploys it to GitHub Pages. `telegram.yml` polls the private inbox bot every hour and, when there is something, reads it with Claude and publishes.

Instagram sends datacenter IPs to its login page, so personal Instagram accounts (which the API can't read) are
read by the owner's Mac (`run-daily.sh`, launchd job in `launchd/`; `agenda home fetch`): anonymously, paced, and
uploaded to the `home` release for the next run on GitHub. The Mac never writes the published database. To change
data by hand on the Mac: `./pull.sh`, change it, `./publish.sh` (which refuses while the daily run is going or when
the published copy changed since the pull).
It also reads, every 5 days, the professional accounts whose pages are largely other people's posts (collabs), which the API leaves out.

Secrets (set once by the owner on the Mac with `python -m agenda nube`): `CLAUDE_CODE_OAUTH_TOKEN` (from
`claude setup-token`), `IGAPI_CONFIG` and `TELEGRAM_CONFIG` (from data/igapi and data/telegram).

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
  follow.py     followed searches: codes, matching, the morning's Telegram messages
agenda/templates/index.html  the page (agenda, directory, network, about); the build writes site/index.html
seeds.txt       starting Instagram accounts
venues.txt      starting venue websites
listings.txt    metal press concert listings read daily
bot/            the public Telegram bot: Cloudflare Worker and its D1 schema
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

**Recommending a show** (`agenda/insta.py`, from a Claude Code session): `python -m agenda insta draft "<event key>"`
fills the story (1080×1920) and post (1080×1350) templates (`agenda/templates/insta.html`) with the show's poster,
style, bill, date and place, and proposes a caption and the accounts to tag (`--tag` replaces them, `--genre`,
`--band`, `--place`, `--text` correct the rest) in `data/insta/<key>/`. Once the owner says yes to both images,
`python -m agenda insta publish "<event key>"` uploads them to the `instagram` release (Meta downloads them from a
public address) and publishes the post, with the tagged accounts invited as collaborators, and the story. `--intro` puts the
owner's own text before the facts, `--date` the date shown on the images. To publish later instead:
`insta schedule "<event key>" --post-at "2026-12-21 12:00" --story-at "2026-12-25 12:00"` (Madrid time); GitHub's hourly
`telegram.yml` runs `insta due` and tells the owner on Telegram. `insta list` and `insta cancel` show and undo it; `insta pause` and
`insta resume` hold it back until you are sure the show goes on; `insta ui` shows it as a page on http://localhost:8766.

## Metrics

`python -m agenda feed FILE.har [--dry]` reads the posts Instagram suggested to the owner (`agenda/feed.py`). In the browser: open
the developer tools' Network tab, scroll the feed for a while, export the log as HAR. Then `./pull.sh`, this, `./publish.sh`.
The file carries the session's cookies: never put it in the repo; delete it afterwards.

`python -m agenda metrics` gathers the figures of each day (requests, new shows, times, Claude calls) into `data/metrics.json`;
`metrics publish` (last step of `publish.sh`) also uploads it to the `metrics` branch. To see it in Grafana (it needs the
Infinity data source): `python tools/grafana-dashboard.py setup` once, then `… push`; or import `grafana/*.json` by hand.

## Licence

The code is under the MIT licence (see `LICENSE`). It doesn't cover what comes from others: the posters and the shows' data
(each show links its sources), the Archivo typeface (`site/archivo-OFL.txt`) and the map (es-atlas, MIT).
