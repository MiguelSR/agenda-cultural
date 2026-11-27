# CLAUDE.md

Context for working on Agenda Cultural from scratch. README.md describes layout and commands; this
file holds decisions, the owner's preferences and pitfalls. **Keep it current**: when a decision is
taken, add it here in the same change, with the reason.

## The project in one paragraph

Personal daily digest of underground cultural events in Spain (metal, hardcore, punk, DIY/CSA,
flamenco, niche scenes), started 2026-11-27. The owner refuses to have Instagram/Facebook, where most
of these events are only announced. Python package `agenda/` collects events from Instagram (anonymous,
slow), conciertos.club and radar.squat.net, uses Claude (through `claude -p`) to classify accounts and
extract events, stores everything in `data/agenda.db` (SQLite), and writes `site/data.js` for the
static page `site/index.html` (filters by province, style, dates; directory of promoters/venues).

## Working with the owner

- Conversation in Spanish; code, comments and docs in English; CLI messages and site UI in Spanish.
- **No paid services** (owner, 2026-11-27: rejected Apify). Claude calls go through the owner's Claude
  Code subscription (`claude -p`), not the paid API.
- Not wanted: big commercial pop, "música urbana" (reggaeton/trap), tributes/covers, party promoters.
  Wanted: metal, hardcore punk, DIY, flamenco and any niche genre. This is the `fit` scale (0–3).
- Owner's seed accounts and venues are in `seeds.txt` (La Trinchera, Planta Baja, CSA Las Vegas,
  Sala El Tren, Wurlitzer Ballroom, Copérnico). Málaga, Granada and Madrid matter most.

## Decisions and why

**Instagram**
- Anonymous only. No login: the owner has no account and a burner could be banned; following lists
  need a login, so discovery uses **@mentions** (captions and bios) instead of the follow graph.
- **One request per profile**: `get_page_data("<user>/")` returns bio + the 12 latest posts with
  caption, 640px poster URL and id (post time = `(pk >> 23) + 1314220021721` ms). Instaloader's
  `get_posts()` must not be used: it requests full metadata per post, which fails logged out.
- **Pacing is shared on disk** (`data/ig_pace.json` + lock): ≥90 s (+0–30 s jitter) between requests;
  on 401/429/"wait" a 1 h cooldown that doubles per consecutive block. Never burst, never bypass —
  the owner's IP (and browser) got blocked for hours by iTunes in Metal Atlas.
- Must run on the owner's Mac, not GitHub Actions: Instagram blocks datacenter IPs.
- Stories are not available (no login); events announced only in stories are missed.
- Discovery only expands from seeds and accounts classified `fit ≥ 2` in Spain, to stay in the scene.

**Other sources**
- conciertos.club: province pages have schema.org microdata. Granada and Sevilla redirect to
  conciertosengranada.es / escenaensevilla.es (same platform). robots.txt disallows `/promotores` and
  `/flamenco`: never request them. Mostly mainstream; useful as complement and venue directory.
- radar.squat.net: open API (`/api/1.2/search/events.json`, facets country/date) — CSA events.
- **Excluded because their robots.txt disallows Anthropic's agents** (`anthropic-ai`, `ClaudeBot`):
  La Ganzúa (laganzua.net), Bandsintown and DICE (checked 2026-11-27, owner suggested the last two).
  Respect it. Bandsintown's official API (artist-based, needs an approved app_id) is a possible future
  source if the owner asks for a key.
- Venue websites were used once to find Instagram handles (Sala El Tren's site has none).

**Claude**
- `claude -p` with `--tools ""` (text) or only `Read` limited to `data/img` (posters), a JSON schema,
  no session persistence. Captions are untrusted input; the system prompt says so.
- Haiku for everything for now (cheap on the subscription quota). Posters are read only when the
  caption lacks the date/venue (`needs_poster`).

**Scheduling and hosting**
- Owner wants it on **GitHub Pages, updated by a cron that doesn't depend on their Mac** (2026-11-27).
  Plan: repo `MiguelSR/agenda-cultural`, site at miguelsr.js.org/agenda-cultural, workflow
  `.github/workflows/daily.yml` (state in the `data` release like Metal Atlas; Claude via
  `CLAUDE_CODE_OAUTH_TOKEN` from `claude setup-token`). Open question: whether Instagram answers
  from GitHub's datacenter IPs — `ig-probe.yml` checks it with one request. If it doesn't, the
  Instagram part has to stay on the Mac (`run-daily.sh` + `launchd/` plist, owner installs it).
- Claude was not allowed to create the public repo or install the launchd job itself: the owner
  does those steps (or grants the permission).
- conciertos.club's Sevilla sister site uses the old template (`<li itemscope itemtype=MusicEvent>`,
  windows-1252); the parser handles both.

**Seeds**
- `poderadolescente` (inactive 2014 contest account) and `alpujarrako` (doesn't exist) were wrong
  handles from the owner's list; disabled in seeds.txt until they give the right ones.

**Site**
- `data.js` (not JSON) so the page works from `file://`. Filter state in localStorage (try/catch).
- Instagram image URLs expire after some weeks; images hide themselves on error.
