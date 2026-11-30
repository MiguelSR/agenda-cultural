# Agenda Cultural

Daily digest of underground cultural events in Spain, gathered from venue websites, Instagram (without
an account), conciertos.club and radar.squat.net, filtered by province, style and dates.

## Layout

```
agenda/
  config.py     paths, provinces, style taxonomy, pacing constants
  db.py         SQLite schema (accounts, posts, events, venues) and event merging
  ig.py         anonymous, paced Instagram client (one request per profile)
  discover.py   snowball discovery through @mentions
  classify.py   Claude classification of accounts (kind, province, genres, fit 0–3)
  events.py     Claude extraction of events from posts/posters; radar.squat.net
  cc.py         conciertos.club province pages (events + venue directory)
  venues.py     venue websites: agenda pages → events and organisers (venues.txt)
  orgs.py       the network: organisations with channels (Instagram, web, agenda, conciertos.club)
  site.py       writes site/data.js
  llm.py        `claude -p` wrapper with JSON schema
site/index.html the page (open it directly or serve the folder)
seeds.txt       starting Instagram accounts
data/           database, raw images, pacing state (not in git)
```

## Commands

```
python -m agenda seed                 # load seeds.txt
python -m agenda discover --max 60    # fetch pending accounts (≈1.5 min each), classify, expand
python -m agenda cc [Provincia …]     # conciertos.club (all provinces by default)
python -m agenda radar                # radar.squat.net, next 3 weeks
python -m agenda extract              # events from unprocessed Instagram posts
python -m agenda venues [--force]     # venue websites (no Instagram)
python -m agenda orgs                 # update the network of organisations and classify new ones
python -m agenda promoters            # organisers found on venue websites
python -m agenda refresh --max 150    # re-fetch tracked accounts not fetched in 20 h
python -m agenda build                # site/data.js
python -m agenda daily                # all of the above, in order
python -m agenda status
```

Use `.venv/bin/python`. Needs the Claude Code CLI (found on PATH, in the VS Code extension, or `$CLAUDE_BIN`).
