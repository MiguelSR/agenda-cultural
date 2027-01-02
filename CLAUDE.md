# CLAUDE.md

Context for working on Agenda Cultural from scratch. README.md describes layout and commands; this
file holds decisions, the owner's preferences and pitfalls. README's **Glossary** (owner, 2026-12-16: "nunca me entero") says in plain words
what each term means, its thresholds and when each source is read: change it with the rule it describes. **Keep it current**: when a decision is
taken, add it here in the same change, with the reason.

## The project in one paragraph

Personal daily digest of underground cultural events in Spain (metal, hardcore, punk, DIY/CSA,
flamenco, niche scenes), started 2026-11-27. The owner refuses to have Instagram/Facebook, where most
of these events are only announced. Python package `agenda/` collects events from Instagram (anonymous,
slow), conciertos.club and radar.squat.net, uses Claude (through `claude -p`) to classify accounts and
extract events, stores everything in `data/agenda.db` (SQLite), and writes `site/data.js` for the
static page `site/index.html` (filters by province, style, dates; directory of promoters/venues).
**Edit the page in `agenda/templates/index.html`**: `site/index.html` is generated from it by `build`.

**The goal** (owner, 2026-11-30): a self-growing network of promoters, venues and festivals, built by
discovery, so the owner finds out about concerts. **Instagram is one channel, not the core**: an
organiser or event found only on a website (or any other source) is just as good. Never make an
Instagram handle a requirement for a promoter/venue to enter the network or the directory.

## Working with the owner

- Conversation in Spanish; code, comments and docs in English; CLI messages and site UI in Spanish.
- **No paid services** (owner, 2026-11-27: rejected Apify). Claude calls go through the owner's Claude
  Code subscription (`claude -p`), not the paid API.
- **What the site is about** (owner, 2026-12-05): finding **non-commercial, independent** shows — small
  venues, social centres, self-managed spaces, independent promoters — whatever the style (hip hop, jazz,
  electronic music count too), not "metal/punk/DIY". "DIY" is a kind of space, never a genre. Public copy
  (titles, descriptions, preview image, about, province pages) says "conciertos independientes y
  underground"; styles appear only as examples.
- **Veto** (`veto.txt`, owner, 2026-12-06: "no los quiero en mi plataforma"): kinds of event never shown,
  whatever their source and fit: regexes over title and performers, fit set to 0 on insert and again by
  `build` (`db.apply_veto`; a merge could raise it). First: Candlelight (332 upcoming, 98 were shown). Then (2026-12-07) The Jazz Room (Fever's tribute
  franchise, 24) and tributes/cover bands from any source: conciertos.club's took their fit from the
  category and skipped the extraction rule (31 of 33 shown tributes). A mixed bill with a tribute
  ('Gato Ventura + Tributo a Extremoduro') is hidden whole.
  A change to veto.txt deploys on push.
- **Every concert shows except tributes** (owner, 2026-12-10: "quitemos la restricción de urban / hip hop… no
  tiene sentido y nos puede dar quebraderos de cabeza editoriales. simplemente dejemos fuera los tributos").
  `fit` 0 (hidden) is now only tribute/cover bands (and veto.txt) and what isn't a concert (comedy, theatre,
  musicals, talks, workshops, themed party nights with no named artist); mainstream pop, urbana, reggaeton,
  trap are fit 1 like any generalist show. 3 core scene, 2 independent/niche. Changed in the extraction rules
  (`events.RULES`, shared by websites, listings, structured data), `config.CC_STYLE` and `union25.STYLE`; that
  day 105 conciertos.club shows (hip-hop, urbana, pop, latin) and 227 more after Claude re-judged the other
  hidden ones went to fit 1. The directory followed (owner, 2026-12-12, on Taberna JJ, a bar with live jazz and pop at fit 1: "acuérdate que habíamos
  relajado los criterios"): both classification prompts (`classify.PROMPT`, `orgs.PROMPT`) now say 2 = any small or
  independent place or organiser of original live music, any style, mixed programming included; 1 = big commercial or
  institutional infrastructure (arenas, auditoriums, chains, big tour promoters); 0 = mostly tributes/covers, party
  nights, not music. The 293 accounts and 165 orgs at 1 were judged again: 149 accounts went to 2, 52 to 0; the
  directory went from 826 to 1,002. Discovery still expands only from fit ≥ 2.
  **A room with several shows we accept is in the directory** (owner, 2027-01-01, on Sala Vizzio, Alcorcón, out of it as a nightclub: "cuando tenga varios
  conciertos q nosotros aceptamos la metemos"): `orgs.by_its_shows` (each sync) puts at 2 a venue with 3+ shows of fit ≥ 1 in the last 180 days or ahead,
  whatever its Instagram looks like; not arenas, theatres or institutions. Its note said why it was out, so it goes. ~60 rooms that day (La Riviera, Jimmy Jazz, Fun House,
  El Sótano, Porta Caeli…; five had been left 'sin clasificar'). Their Instagram is read like the scene's (`db.SCENE_HOST`). And a name corrected by hand is a `name` channel too: Vizzio's shows weren't linked to it.
- Owner's seed accounts and venues are in `seeds.txt` (La Trinchera, Planta Baja, CSA Las Vegas,
  Sala El Tren, Wurlitzer Ballroom, Copérnico). Málaga, Granada and Madrid matter most.
- **Small festivals matter too** (owner, 2026-11-28: Alpujarrako, Almendra Rock, Huevo Rock, MolviRock,
  Metalmería) and the promoter Andalucía Über Alles. Granada promoters the owner missed (2026-11-28): slowlywepromote,
  serpientenegrx, napalmitmorning — none had been @mentioned by any fetched account, so mention-based
  discovery can't find everything; add the owner's picks as seeds. Huevo Rock (Órgiva) and MolviRock (Molvízar) have
  no Instagram (only town-hall announcements; not worth tracking), marked `missing` in the DB.
- **Diabolical Mayhem IV** (owner, 2026-12-02) wasn't on any website: its organiser `osm_temple`
  (Order of the Satanis Music, Vitoria) announced it on Instagram with "hermanos" meditmetalmaniacs,
  hellions_hmfc, slowlywepromote and metalmeria. osm_temple became an owner seed; the post was added
  by hand (read in the in-app browser, one visit). Promoters of this scene cross-mention as a family.
- **La nit més freda de l'any** (owner, 2026-12-05): La Capsa's yearly extreme-metal night (El Prat de
  Llobregat, municipal) wasn't in the network at all. My first searches used the accented phrase and
  found nothing; the owner found it on concerts-metal.com, which shows a bot wall ("Human
  Verification") and disallows most AI crawlers in robots.txt: not a source. Search without accents
  too. La Capsa's site (robots allow us) and @lacapsa added (venues.txt, seeds.txt); its events came
  as city "Barcelona" (venues.txt has only the province), fixed by hand.
- **The Brian Jonestown Massacre** (owner, 2026-12-05; May–June 2027 at Apolo, La Riviera, Kafe Antzokia,
  announced 2026-12-02): beyond conciertos.club's ~2 months, not in the metal listings (psych rock;
  MariskalRock only had a news item), and Apolo and Kafe Antzokia were relevant orgs still waiting in
  `find_sites`' queue (229 of them, 8 first-time sites/day, Granada/Málaga/Madrid first). Both sites added
  to venues.txt (their agendas only reach a few months, so not BJM yet); the 3 dates added by hand.
- **More Málaga** (owner, 2026-12-07): seeds danzadmalditossociety, malagahardcore (Málaga HXC; handle
  from FullyAliveFest's list of collaborators) and bardelasmotos (Benalmádena; classified fit 0 from its
  cover bands). metalheadsmalaguenos and aheadbangerjourney (Headbanger Journey Producciones):
  web searches found neither, the owner gave both. **Velvet Club is Sala Core** (same room, renamed January 2025): velvetclub.es still served old
  event pages without a year, read as 2027 shows (6, deleted); the site is out of venues.txt, the org
  joined into Sala Core with 'Velvet Club' as a `name` channel.
- **Málaga** (owner, 2026-12-06: few metal/punk/hardcore shows): as many shows as Granada (122 vs 120 in
  90 days) but 34 of the scene vs 50, metal 2 vs 16. The network there had 10 Instagram accounts and no
  promoter (Granada's came from the owner's seeds), and La Trinchera's rock nights are mostly tributes
  (hidden). Done: CSA Las Vegas joined to Sopa Jervía (same place; owner), with the other name kept as a
  `name` channel so `orgs.by_name` keeps matching it (and `link_events` takes it as a venue name, whatever
  the org's kind: a venue org 'CSA Las Vegas' made from its events had appeared twice in the directory,
  merged by hand); 6 pending Málaga accounts raised to priority 4;
  Costa del Rock (Málaga's rock/metal directory) added to listings.txt. MyRockShows blocks ClaudeBot.
- **Medicina** (owner, 2026-12-06: "justo el caso de uso"): the Algeciras psych/punk/noise trio's tour
  post (@medicalnoise, 2026-12-03) named 6 dates; none was on the site. No tracked account had ever
  @mentioned the band; 4 of its venues (Antesala Algeciras, Chat Noir Badajoz, Anunnaki's Club Aracena,
  Louie Louie Estepona) are where the network has no seeds; the dates are 2–6 months ahead, beyond
  conciertos.club; Sala Riff (tracked) hadn't posted its May date. The band and those 4 venues are owner
  seeds; the 5 Spanish dates were added by hand (Gibraltar, 11 Dec at Mag Club, left out: not Spain).
- **Zaragoza** (owner's contact, 2026-12-08): seeds lacasadelloco (La Casa del Loco; an account abandoned in 2015,
  replaced on 2026-12-09 by locozaragoza, the handle its website locozaragozadiscoteca.com links (owner gave the site;
  its agenda, on the home page, had 'Lágrimas de Mermelada + Los Furtivos'; the account was already tracked as 'LOCO',
  joined by hand); its org was fit 1 from
  conciertos.club, mostly tributes; lacasadelloco.com is a parked domain) and avvarrebato (AVV Arrebato, La Madalena;
  arrebato.org has no agenda). Antípodas Producciones (summer concert series): web searches found no handle; the owner gave antipodasproducciones.
  Then (owner): "mete la casa del loco e ignora a los tributos, que hace también conciertos normales". So **the
  owner's seeds are always in the directory** (fit ≥ 2 in `orgs.sync`, whatever Instagram's classification: Bar de
  las Motos, Copérnico, Antesala, Anunnaki's, Louie Louie were fit 0–1 too), and orgs classified from their events
  are judged without their vetoed shows (`orgs._events`: tributes, Candlelight).
  Las Novias (11 Dec, Oasis) was already shown; 'Lágrimas de Mermelada + Los Furtivos' isn't in any source we read.
  Then (owner, 2026-12-10) two Zaragoza listings (`listings.txt`): **ZGZ en vivo** (zgzenvivo.es: its page is
  built in JavaScript from `data/datos.json`, ~700 upcoming shows gathered from Aragón Musical, Zaragoza Heavy and
  venues; read with code by `listings.json_listing`, one line per show; 568 shows on the first read); credited with zgzenvivo.es/, not its data file: `listings.shown_url`, owner, 2026-12-20). **Aragón en
  Vivo** (aragonenvivo.com) left out: ZGZ en vivo already had its shows (`venues.PAGED` takes its '/página/2/' anyway).
  **ZGZ en vivo's RSS** (they wrote on 2026-12-26, glad to be a source, and offered it; CC BY-NC-ND: name them with a link; owner: "pon RSS así
  tenemos enlaces a las fichas"): `listings.rss_listing` instead of their raw data/datos.json, which kept errors their site had corrected (Damn Nazion on
  2 January, Crowded at Creedence). Each show links its own page there: Claude names it, code checks it is in the text, takes the line's date and time, and
  asks again for the ones left out (33 in a row were skipped the first time). No nofollow for them (`hubs.FRIENDS`; owner: non-profit like us). The RSS only
  reaches two months: later shows we already had keep the link to their home page; asked them for a longer one. No images from them.
  **Songkick** (owner asked, same day): robots.txt disallows ClaudeBot, not a source.
- **Mardi Gras and La Boîte** (owner, 2026-12-11). 'Black Panda + Crucifucked' (A Coruña, 16 Jan 2027) was
  announced that very day by Black Panda (@blackpandadbeat, a collab with Mardi Gras), not yet in the venue's grid when
  read; Crucifucked's own profile (@crvcifvcked, read by hand) gave 4 more dates. 'Ósserp + Bocc + Tort' (La Boîte,
  Lleida, 12 Dec): La Boîte (@laboitelleida, only @mentioned once by Cotton Club Lleida) had never been read, and the
  show's post was by Yeti Produccions (@yeti.produccions, a collab on Ósserp's grid) with the date only on the poster.
  Both are owner seeds now; the shows were added from those posts (and Portugalete, 16 Jan, from the same tour).
- **DEE Fest and the Escuela de Handpan** (owner, 2026-12-21, two posts we didn't have): @deefestival (Dílar, 19 Jun 2027:
  091, Depresión Sonora, Rufus T. Firefly, Juventude; the date only on the poster) and @escuela_granada_sew_handpan (a handpan
  duo at Taberna del Beso, 19 Dec) had never been @mentioned by a tracked account. Both are owner seeds; the shows added by hand.
  Same day, **Canteras** (@canteras_festival, La Zubia, 8 May 2027; its poster wasn't online yet, the owner sent a photo of it
  on the street, used as its picture): an owner seed; the festival and its afterparty at Industrial Copera added by hand.
- **Ten posts from the owner's own feed** (owner, 2026-12-24: "más cosas de nuestro rollo q no tenemos"). What they showed: whole local scenes we had
  nothing of (Mallorca: Mar de Puces, Factoria de So; Vigo: Land's End Hardcore; El Pueblo Café Cultural, Ourense, pending unread), all seeds now;
  a band's own post for a venue that hadn't posted yet (Blokes Fantasma, Pub Lebistrot in Antequera); a party whose date and bands are in different
  posts (Sonido Custom's 10th anniversary: extraction reads each post alone). **Gazpatxo FestCultura**, the booker of XpresidentX, Porco Bravo, Rat-Zinger,
  KOP…: its agenda page has every date (67), but `venues.py` read only the ones with a page of their own; the page is in listings.txt now.
  Hora Zulu + XpresidentX in Ponferrada was moved from 13 to 6 February: the newest post wins, not the venue's older one (I had hidden the right one first).
- **The owner's Instagram feed, from a file** (owner, 2026-12-24: the site's account, after so much scrolling, is suggested only underground
  festivals: "¿podrías tú hacer scroll por mí?"). Driving their logged-in browser imitating a person was refused: it is automated use disguised
  from Instagram, and the account is the one that holds Meta's API. Instead the owner scrolls and exports the browser's network log (HAR);
  `agenda feed FILE.har` (`feed.py`) takes only the posts out of it (it also holds the session's cookies: never printed, copied or uploaded), drops
  what isn't in Spain ("no los queremos": half that feed is Latin American, and LocoFest, Daltónica or 12:51 look Spanish), and adds shows and
  organisers' accounts (pending, priority 4). First file: 240 posts, some 70 new dates, added by hand that day; the second, hours later: 189 unread
  posts, 69 new dates, 34 accounts (read first, reviewed, then stored: a long agenda poster, Krazzy Kray's, had given only its first 9 of 17 shows; unions, art and film
  festivals had passed for organisers, now told apart in the prompt); posts Claude skips in a mixed batch are asked again alone.
- **Search the web for a handle before guessing it or asking** (owner, 2026-11-28: "una simple búsqueda
  en google me saca los resultados"). Almendra Rock (`almendrarock_rubite`) and Sala El Tren
  (`salatren`) were one search away; guessed handles waste paced Instagram requests.

## Decisions and why

**Instagram**
- Anonymous only. No login: the owner has no account and a burner could be banned; following lists
  need a login, so discovery uses **@mentions** (captions and bios) instead of the follow graph.
- **Meta's official API first** (`igapi.py`; owner, 2026-12-12, a proof of concept: "ganamos tiempo… datos
  mejores"): the site's own professional account 'Agenda Underground' (linked to a Facebook Page; an app in
  development mode, no App Review) reads other professional accounts through Business Discovery: bio and 25 posts,
  2 s apart, up to 190 of its 200 calls/hour (until 2026-12-22 20 s apart over 70%, none over 90%)
  (owner: a fixed 20 s was "muy lento"; the hourly cap still makes ~470 accounts take ~2.5 h), no login walls, from any IP. `ig.fetch` tries it first;
  a personal account (error 110/2207013) or any API trouble falls back to the anonymous page. `accounts.pro`: 1 the
  API read it, 0 it said personal. Lost on the API path: collab posts on another grid (Terminal Violence on Napalm
  in the Morning's), coauthors and the image's alt text. The owner's no-account rule changed: an account only for
  the site is fine; the owner's worry is losing personal accounts (Sopa Jervía, collectives), hence the fallback.
  **The token can be invalidated** (2026-12-12, during the first scan: the owner logged in from a phone (a check, 190/459) and had to change the Facebook password, which invalidates every token, the page's too (190/460); not a block for the number of calls). On a 190 `igapi` writes data/igapi/broken.json, stops using the API and tells the owner on Telegram once; `igapi setup` clears it.
  **Again on 2026-12-16**: Meta asked to confirm the developer account ("actividad inusual"; the API answered 190, permissions
  missing), then another password change (190/460); a new token that day works. The owner puts the second security check down to
  logging in from the phone, a device Facebook didn't expect, like on the 12th: not to our calls. A slower pace (one call per 30 s,
  300 a day) was offered and refused: the pace stays. Use that Facebook account from the usual computer.
  **Both lanes at once** (`ig.fetch_many`; owner, 2026-12-13: why add the two times up?): refresh and discover read the API and the anonymous page in two threads, network only (the main thread writes the DB); the anonymous lane keeps its one request every ≥90 s. Accounts known personal (`pro=0`) skip the API. Discover goes in batches of 12.
  **Bio links to one show elsewhere** (`orgs.bio_site`; owner, 2026-12-13): Al-Andalus Dub Culture's bio linked its date at El Tren and the account became El Tren's org; Bloody Fest and Alergia Fest (salavol.com/agenda/…) were VOL, three ra.co party crews Elements Cave. Ticket shops (ra.co, fourvenues, passline, ticketandroll…) aren't websites.
  Token: `python -m agenda igapi setup` (the owner types app id, secret and an Explorer token; a Page token that
  doesn't expire is kept in data/igapi/config.json, 0600, never seen by Claude).
- **The owner's Muse agent, for a few accounts** (`muse.py`; owner, 2027-01-02: Meta's assistant reads personal accounts, posts signed with others and
  posters). Its terms (4.28) forbid collecting at scale or building datasets; it called 200 accounts a day "large scale". Reading hundreds with it, and with an account made for that, was refused:
  **tens, not hundreds**. Of 14,661 shows since December only 181 came from personal accounts alone, 76 accounts, 19 of them 113: those 19 first, Mondays and Thursdays. It writes a row per show in
  a Google sheet of the owner's, published as CSV (GitHub and Gmail ask for approval each time); its address is the secret `MUSE_SHEET`. The daily step `hoja de Muse` checks each new row with code (the post's
  shortcode carries its time, an account we know, the date), leaves out what we have from that post, and Claude judges the rest; "cambio" or "cancelado" is only a doubt for the daily session. The owner is
  told if no row comes in 10 days. No pictures. The Mac still reads those accounts: to take them off it once the sheet has proved as good. Its first test had poster names we had missed (Síntese, Tremolo).
- **Collab posts, read by the Mac** (owner, 2026-12-24: "este no lo tenemos a pesar de seguir la riff, q raro"). Meta's API leaves out every post another account
  signs, though it is on the profile's grid: for Sala Riff its newest was of 30 November, while the page had four of December. Measured on the grids
  read before 2026-12-12: 36% of the posts of our professional organisers (2,693 of 7,471), half or more for 164 accounts. `home.collabs`: the Mac's lane also
  reads, every 5 days, the professional ones with 30% or more signed by others (and once a month those never read that way), seeds and fit 3
  first, up to 50 of its 150 requests a day; same pace. They stay `pro=1`, read by the API each day as before.
  Among those never read, first the ones with most shows ahead that only other sources tell (owner, 2026-12-29: "¿cómo que no lo hemos pillado del instagram de new fizz?":
  Willy Tornado's own post, a collab with the room, whose page was 729th in the queue and whose website's robots.txt keeps us out; now 70th).
- **One request per profile**: `get_page_data("<user>/")` returns bio + the 12 latest posts with
  caption, 640px poster URL and id (post time = `(pk >> 23) + 1314220021721` ms). Instaloader's
  `get_posts()` must not be used: it requests full metadata per post, which fails logged out.
- **Pacing is shared on disk** (`data/ig_pace.json` + lock): ≥90 s (+0–30 s jitter) between requests;
  on 401/429/"wait" a 1 h cooldown that doubles per consecutive block. Never burst, never bypass —
  the owner's IP (and browser) got blocked for hours by iTunes in Metal Atlas.
- Anonymous requests must come from the owner's Mac, not a server: Instagram sends datacenter IPs to its login page
  (GitHub 2026-11-27; a Cloudflare Worker, Madrid, 2026-12-18, with a browser's user agent: 302 to the login). Getting
  past that (residential proxies, rotating IPs, disguised headers) is evading Instagram's block: not done.
- **Professional or personal?** (owner, 2026-12-12, weighing Meta's official API, whose Business Discovery reads
  only professional accounts, against losing personal ones like CSAs and collectives): anonymous page data has no
  "is_business"/category field (checked on @salatren). A linked Facebook page (`linked_fb_info`) is only possible on
  a professional account, so `accounts.fb_page` ('' none, NULL not read since) gives a lower bound; `status` shows it.
- **A 5xx or a timeout is not a missing account** (owner, 2026-12-14: @pecho_cuchillo, given by Telegram, was marked missing after a 503): `ig.Unreachable` leaves it as it was, asked again later. 9 others marked missing that way went back to pending.
- Stories are not available (no login); events announced only in stories are missed.
- **A redirect to the login page is not a private account** (owner, 2026-12-01: napalmitmorning and
  salaplantabaja, fetched fine the day before, were reported 'Private'). Instagram sends public profiles
  to its login page when wary of anonymous traffic; `ig.LoginWall` leaves the account as it was (retried
  later), and 3 in a row count as a block (cooldown). Only `is_private` in the page data means private.
- **Collab posts** (owner, 2026-12-07: Cavernal Producciones, organiser of shows we had, wasn't in the
  network): its posts appeared on VOUL's and Casa Juglar's profiles as collab posts ("Photo by CAVERNAL
  PRODUCCIONES"), the caption saying only "Organiza Cavernal Producciones", no @mention. `ig.authors`:
  a post's owner (when not the profile) and co-authors count as mentions. Checked 2026-12-07: each
  timeline node has `user.username` (La Trinchera's grid: Lucas Britez, Lugares Llenos, CLAN ROCK…);
  only posts stored from then on carry it (older rows keep their mentions).
  Organisers named in plain text are still missed. Cavernal became an owner seed.
- Discovery only expands from seeds and accounts classified `fit ≥ 2` in Spain, to stay in the scene.
- **Triage before fetching** (`triage.py`): mentions are mostly bands, poster designers and brands;
  ordering by mention count wasted the first hours on them (owner: "¿por qué no has añadido más
  promotoras / salas?"). Claude guesses each pending handle from the caption text around the mention
  (no Instagram request) → priority 3 promoter/venue/collective/festival … 0 designer/brand/foreign.
  Priority 0 is never fetched unless 3+ accounts mention it.
- **450 accounts a day through the API** (owner, 2026-12-19: Acid Mothers Temple's tour, all 7 Spanish venues in the network; Sala X
  and Moby Dick, who post every few days, unread for 6 days; 944 of 1,310 tracked accounts due, 489 over 3 days late). The 150 a
  day came from the anonymous lane's 90 s; Meta's API reads ~200 an hour, so on GitHub `refresh` reads `REFRESH_API` (450,
  ~2.5 h; `AGENDA_REFRESH_API`). Discovery stays at 150. The Mac's lane keeps its own 150.
- **A quiet promoter of the scene is read daily too** (owner, 2026-12-31: Warlock Choice + Santa Planta, 30 January, missing): Cavernal hadn't posted for 11 days, so it was read every 3; it announced the
  show, and a change in another's bill, eight hours after that day's reading. Seeds and fit-3 promoters, festivals and collectives are read every day while they posted in the last 45 days (~75 more reads a day; `REFRESH_API` 525).
- **The whole of Meta's hourly limit** (owner, 2026-12-22: "¿no lo podemos ajustar un poco más?"): Meta allows 200 calls per
  user and rolling hour (Business Discovery included, its docs); the 20 s from 70% and the fixed 10-minute waits at 90% gave 136 an
  hour (533 accounts, 05:34–09:30). Now `igapi` keeps the time of each call: 2 s apart up to 190 in the rolling hour, then it waits
  only until the oldest is an hour old; the header still stops it at 95% (another machine's calls count too), and Meta's own
  "too many calls" (4, 17, 32, 613) is a wait, not a failure. Not more users to raise the limit: that is evading it.
- **On GitHub, Meta's hourly limit is waited for** (2026-12-19: only 10 new organisations; the API was at 90% when discovery
  started, so it read 11 accounts and passed 157 to the Mac's lane, which reads ≤150 a day). With `AGENDA_NO_ANON` nothing else
  reads them, so `ig.fetch_many` waits for the rolling hour (10 min at a time, 2.5 h at most per batch; a job has 6 h) and the
  450 a day of `REFRESH_API` can be read at all.
- **New accounts are read apart from the daily run** (`home.scout`, scout.yml; owner, 2026-12-31, on Grafana's queue: "esto no baja ni a tiros", then "¿tiene q ser
  realmente esto algo acoplado a la publicación de cada día?"). The line mixed three queues: those that look like organisers were falling (505 → 355 in 5 days), the personal ones only the Mac reads
  and the doubtful ones and media only grew, since 150 a day never got to them. Now daily-run, once it has published, starts scout.yml: 300 accounts by Meta's API (120 an hour, leaving room
  for what is published meanwhile), no database written, the answers waiting in the `home` release like the Mac's; the next run stores them and its step "descubrimiento" classifies them, 70–90
  minutes less there. Without those answers it reads 150 itself, as before. Media go last (`discover.TURN`: of those read since 14 December 1 in 16 was an organiser; labels 1 in 6; the likely ones 4 in 10). Grafana's
  line is three (`metrics.queues`). The Mac's 150 a day stay, so that Instagram doesn't block it. Of them 40 are for personal
  accounts never read (`home.NEW`; owner, same day: "reserva 40 para cuentas nuevas"): the followed ones took all of them that day (115, no new one), and that queue grew from 242 to 288 in four days.
- **What those readings bring is published the same day** (`home store`, store.yml; owner, 2026-12-31: "por qué esperamos al día siguiente?"): waiting for the 05:30 run was only to have one
  writer. Now the hourly telegram.yml asks `home ready` (the reading has ended, no daily run, no change by hand under way) and starts store.yml, in the group `writer`: the new accounts and what the Mac read
  that morning are stored, classified, their shows extracted and passed through styles, duplicates, review and posters, and published. **A change by hand goes first**: with `./pull.sh`'s mark, or
  another publish meanwhile, it publishes nothing (`home ours`) and is tried again an hour later; the answers leave the `home` release only once published (`home clear`). It spends the Claude calls it needs (owner, same day: "gasta llamadas extras si hace falta
  pero no dejes basura colgando"): 1,000 at most, against a runaway, and 200 more only for what comes after the extraction (`CHECKS`: on its first day, with 300 in all, the posts spent them and
  duplicates and review didn't run; it was run again).
  The daily run reads new accounts itself only when none was stored in 30 hours (`home.scouted`). Not in Grafana's step minutes.
- **An account Claude leaves out of its answer is asked again alone**, and another day if it is skipped then too (`classify.classify_pending`, 2026-12-31): until then it was marked 'sin clasificar' and nobody
  came back to it (8 that day, Vigo Metalheads and Visor Fest among them).
- **Followers' messages at 10:00, however early the run ends** (owner, same day: "no quiero mandarle mensajes a la gente tan temprano"): follow.yml waits for that hour before it downloads the
  database. Without it an 8:30 end would have sent nothing all day (`awake` starts at 9:00, and the 14:00 fallback leaves it to the run). The bot's own messages to the owner before 10:00 make no sound.
- **JSON lines are split on "\n" only** (2026-12-19): captions carry U+2028 and other separators that `splitlines()` also cuts at;
  the first day's 92 answers from the Mac failed to store for it (`home.ingest`, the Telegram queues and inbox, the token log).
  A broken line is skipped, not the whole file.
- **The scene's mentions first** (owner, 2026-12-16): among pending accounts of one priority, those mentioned by seeds and fit-3
  accounts go before those only generalists mention; until then the most mentioned went first, which favours the big. Of accounts
  mentioned by the scene 33% turned out fit 3, by the others 8%. Only the order changes: a wrong fit costs a delay, not an entry.
  The daily refresh follows the same idea (420 due, 150 read that day): two thirds of the places to seeds and fit-3 organisers
  (promoters, festivals, collectives), then other organisers and fit-3 venues, then the rest; one third to the most overdue of all.
- **Pending accounts are claimed before fetching** (`accounts.claimed`, committed at once, expires
  after 2 h): on 2026-11-28 a manual discover and the daily run worked at the same time and both fetched
  every account, wasting half the paced requests.
- **Discovery: 150 new accounts a day** (`daily --discover`; owner, 2026-12-06, was 40): the daily run
  ended by ~7:15 with most of the 400 Instagram requests unused and no login walls; the queue of likely
  promoters/venues (~370) took 9 days. Same pacing, just a longer run. Parallel requests or other IPs
  (Cloudflare Workers were asked about) were refused: datacenter IPs get the login wall, and spreading
  requests to go faster is evading Instagram's limits.
- **Adaptive refresh** (`refresh` in `__main__.py`): ~1.75 min per account, so tracked accounts are
  re-fetched daily if they posted in the last 10 days, every 3 days if in the last 45, else weekly.
  Bands are never refreshed (discovery only).
  When more are due than the daily 150, the owner's seeds and promoters/festivals go first, then the most
  overdue (owner, 2026-12-11: Cavernal's 'Simón del Desierto + Luciérnaga' wasn't there: 272 accounts were due
  on 12-10, the network having grown with union25's and Guía del Rock's venues, and Cavernal, only hours
  overdue, waited behind weekly venues).

**Other sources**
- conciertos.club: province pages have schema.org microdata. Granada and Sevilla redirect to
  conciertosengranada.es / escenaensevilla.es (same platform). robots.txt disallows `/promotores` and
  `/flamenco`: never request them. Mostly mainstream; useful as complement and venue directory.
  **conciertosengranada.es shows only its first 39** (2026-12-24, on Sylvania at Sala Riff, whose room and style we lacked): the rest load on
  scrolling, but the page's own map data (`window.CONCIERTOS_DATA`) has them all, 127 up to March: `cc._map_data`. conciertos.club's own pages
  carry it too, but for all of Spain on each (3,444 shows): read there by mistake for one deploy (52 times over, provinces like
  'Pontevedra - Vigo'), now only on Granada's site. And joining duplicates takes the higher fit, so `build` runs `review.reapply` again after it.
- radar.squat.net: open API (`/api/1.2/search/events.json`) — CSA events. One request a day, country ES and no date: it gives every
  upcoming activity (64 on 2026-12-19, two months ahead); until then one request per day for 21 days.
- **Excluded because their robots.txt disallows Anthropic's agents** (`anthropic-ai`, `ClaudeBot`):
  La Ganzúa (laganzua.net), Bandsintown and DICE (checked 2026-11-27, owner suggested the last two).
  Respect it. Bandsintown's official API (artist-based, needs an approved app_id) is a possible future
  source if the owner asks for a key.
- **Venue websites** (`venues.py`, `venues.txt`; owner's idea, 2026-11-30): each venue's agenda page →
  Claude picks the single-event links → new event pages are read once → Claude extracts events (source
  `web`) and organisers ("X presenta…", "organiza…"). Organisers go to the `promoters` table; a handle
  comes from the page, from an account we already have with that name, or from a WebSearch lookup
  (`claude -p --tools WebSearch`; search engines rarely show Instagram handles, so most stay
  unresolved — that's fine, see the goal above). robots.txt must allow ClaudeBot/anthropic-ai too,
  5 s between requests per host, agendas re-read every 3 days. Pilot: 20 venues in Granada/Málaga/Madrid.
  Pilot run 2026-11-30: 170 pages → 145 events, 23 organisers (12 with handle, 8 new accounts);
  WebSearch found 0 of 11 handles (5 lookups per run now). No event links found at Industrial Copera,
  Sala Premier, Nazca, Wagon (agendas probably built with JavaScript); ZZ Pub's robots.txt forbids it;
  **Industrial Copera**'s industrialcopera.com expired and is a parked domain for sale: its site is now
  industrialcopera.net/programacion/ (owner, 2026-12-10; 46 shows, Los Enemigos, Parquesvr, La Pantera… were missing);
  Sala Riff's site fails certificate verification (an incomplete chain: since 2026-12-10 `agenda/__init__.py` uses
  the system trust store, truststore, which completes it like a browser; its site isn't kept up to date, not read).
  **User agent** (owner, 2026-12-10): `AgendaUnderground/1.0 (+https://agendaunderground.es/; …)` for every site we
  read, so a webmaster can tell who we are; Instagram is still asked the way instaloader does.
  **RocknRolla** (rocknrollagranada.es, 'no carga' on 2026-11-30) loads now: in venues.txt (owner's missing Granada
  list, 2026-12-10). **Aliatar**'s agenda had Íñigo Quintero and Alba Reche once read again.

- **An event page's own structured data goes with its text** (`venues._listing`; owner, 2026-12-10: El Tren's
  Non Servium page, 'Ene 23 2027' and the tour's first stops Girona and Santurtzi in the text, gave no show; its
  JSON-LD had the date). The prompt also says a venue's own event page is a show there even when the text is a
  band's tour announcement. El Tren's 29 empty pages were read again (the rest were past shows).
- **A page that gives the date after each name** (2027-01-02, two of the review's doubts, Josetxu Piperrak and Mujeres a day early): Jimmy Jazz Gasteiz's front page
  ('/' and '/eu/') was read as if it were a show's page, and each of its shows took the date of the one before: 21 upcoming ones twice or on a wrong day, joined by hand.
  A site's front page is never a show's now (`venues.HOME`), and the pages' prompt says to see first in which order name and date come, as the listings' did.
- **Lists of other events on an event page** (owner, 2026-12-10, after M.I.N.D.S.'s poster on Pyramid Collective):
  Planta Baja's "productos relacionados", Escenario Santander's other dates of a cycle… Claude took those shows
  too and credited them to the wrong page (19 upcoming shows, sometimes its image). The prompt now says only the
  page's own show(s); the wrong sources were dropped and those pages read again. Apolo's 'Nitsa + Astin' is
  Apolo's own Instagram post announcing both club nights: left as it is. **La Cochera Cabaret**: its music
  listing only (`/tipo-evento/musica/?events=next`; owner): the whole programme was mostly comedy and theatre.
- **The Metal Family** (metalfamily.es/eventos, owner, 2026-12-10): metal shows in all Spain, ~6 months, in
  listings.txt (98 shows on the first read). **union25.org** (owner, same day): ~2,200 upcoming shows of all Spain,
  a page per show with schema.org MusicEvent and the town and date in its URL (sitemaps `concierto-sitemapN.xml`);
  robots.txt allows us. Read with code by `union25.py` (owner: "me parece buena idea"): upcoming pages from the
  sitemaps (date in the URL), soonest first, each read once, 300 a day (5 s apart; the first ~2,200 took one
  long manual run); labelled lines give venue, town, province, date, time; the headline the full bill; its style
  category styles and fit like conciertos.club's (`union25.STYLE`: trap/reggaeton 0, metal/punk 2, pop-rock 1).
  Its posters are taken (owner, same day: they're labelled "Cartel oficial evento", posters made to circulate,
  unlike conciertos.club's press photos): schema.org `image`, our own copy by `posters.fetch`, only for a show
  without an image. Its ~300 **venue pages** (`sala-sitemap.xml`, owner: "sí, hazlo") give each venue's town,
  website and Instagram: read with code every 30 days (`union25.crawl_venues`, table `u25_venues`); `orgs.sync`
  step 7 adds them as channels to the venue's org when the network already has it (never a new org by itself),
  so `find_sites` reads its agenda without a WebSearch, and the Instagram goes to pending accounts at priority 3.
  union25 names no promoters (its schema.org organizer is always itself). Another step towards dropping conciertos.club (`cc_coverage`). **Entradium** answers
  403 to us and to the in-app browser. **User agent and robots.txt**: a robots.txt that disallows ClaudeBot or
  anthropic-ai (La Ganzúa, Songkick, Bandsintown, DICE) keeps them out whatever our user agent: the content goes
  to Claude, and a new name to get past the rule would be evading it.
- **Several sites at once** (owner, 2026-12-20: the daily run is slow, "paralelizar entre ellas"; the step `webs` took 30–123
  min, one site after another): `venues.crawl` reads 4 sites at a time (`AGENDA_WEB_WORKERS`), each thread with its own SQLite
  connection; the sites of one host go in one thread, and `_wait` keeps HOST_DELAY per host across threads, so no site gets
  more requests than before. Claude's calls for those sites run at the same time too.
  Then (owner, same day: "hazlo") the extraction of Instagram posts and the press listings: `llm.each` runs Claude's
  calls 4 at a time (`AGENDA_CLAUDE_WORKERS`), the same calls and tokens; only the threads call Claude or fetch, the
  database is written by the step's own thread. Listings are fetched 4 sites at once, then their new chunks asked.
- **Venue event pages without a date** (owner's list of missing shows, 2026-12-02): Barracudas' event
  pages carry only the title; the date is in the agenda's link text. That text goes with each page as
  `listing`. Pages that gave 0 events were forgotten so they're read again with it.
- **Press listings** (`listings.py`, `listings.txt`; owner's list of 12 missing shows, 2026-12-02).
  Why they were missed: conciertos.club province pages only reach ~2 months ahead (Madrid: 5 weeks)
  and don't list many shows at all (Manowar, Anthrax, Henge); venues' own sites list only the next
  few weeks (Silikona: 6 events) or nothing; Instagram gives the latest 12 posts, so a show announced
  months ago has scrolled away; the promoters (Manguales Extreme Metal Union, Mediterranean Metal
  Maniacs, Diabolical Mayhem) live on Facebook. Metal webs keep one long agenda page each: read
  daily, cut into content-defined chunks (a cut after a line whose hash ends in 0, 5–9 k chars), only
  unseen chunks go to Claude (stored in `venue_pages` as `url#hash`). The Metal Circus is excluded
  (robots.txt disallows ClaudeBot); Hellpress/TodoHeavyMetal/MariskalRock/WebMetalExtremo allow it.
- **Córdoba Rock** (cordobarock.es, owner, 2026-12-06, who found Los Barones + Caín at Motril's Teatro
  Calderón, 23 Jan 2027, missing): rock/metal agenda of all Spain, ~50 shows a page over 20+ pages
  (`?pag=N`). Listings now read their next pages too (`listings.read_all`, up to 40). Its robots.txt
  disallows the filtered views and `?ical=`: not used.
  Its legal notice forbids reproducing its own content for commercial ends without permission (owner:
  "no le robemos las imágenes"): only facts are taken (date, bill, venue, price), never its images or
  article text; listings never store an image (`listings.py`), so its shows have none unless another
  source brings one.
- **A past date without a year isn't next year's** (2026-12-21, found while adding the owner's DEE Fest): the listings'
  prompt said "the next such date on or after today", so MariskalRock's guide, still showing November and December 2026
  without a year, gave 43 of them as 2027 (091 at Tótem twice). Now the prompt says a date that just passed is a gone show,
  and `listings.gone_by` drops a show a year ahead whose day passed in the last 4 months when that year isn't in the text.
  The 43 were hidden with `review --set … fit 0` (kept by `reapply`).
  There were 150 more (2026-12-23, seen while adding a tour): read before the fix, or let through because another line of the text said 2027. The guide
  writes the year only for next December's. Hidden the same way; `gone_by` now wants the year beside that day or on a heading.
- **Humo Internacional** (owner, 2026-12-29: "¿por qué es de Barcelona? son de Oviedo"): the label and promoter was known only from VOL's website, which named it as
  organiser of a show, so it had taken that show's province; its account (@humointl) waited unread, taken for an artist. Now a seed, in Oviedo, and its page of concerts is in
  listings.txt (30 dates in Spain, some 20 new: La URSS' and Vacíos Cuerpos' tours). A promoter's province that comes only from one venue's website is a guess.
  **`orgs.place_guessed`** (owner, same day: "un flag para saber rápidamente si es deducida"; "es un dato para mí", so never shown on the site) says which are: 1 for an organiser whose
  province is only that of the show that named it, until its Instagram is read or somebody checks it (`review --set org:ID province …`, the same value too). `orgs.mark_guessed`, each sync.
- **Swamp Booking** (owner, 2026-12-26, on A Place to Bury Strangers' missing dates): an agency's tours of all Europe, a table per band (GigPress), in
  listings.txt. `listings.tour_listing` gives Claude only Spain's dates, each line with its band. First read: 34 dates, some 15 new. Promoters' own
  announcements win over it (it still said La Nau for Sala Wolf).
- **A show cut between two parts** (owner, 2026-12-25: Meshuggah at El Tren, "una cagada gorda"; it only plays Madrid): the cuts fall on any line, and
  The Metal Family's last part began with the place of the show before, so Claude gave each of its 12 shows its neighbour's place (Tierra Santa's
  whole tour). Each part now goes with the 10 lines before and after it (`listings.with_edges`), and the prompt says to see first in which order the
  listing gives date, name and place. Read again that way, its 11 dates match TodoHeavyMetal's. The wrong shows were taken out by hand (and 6 more dates that their one listing no longer gave).
- Listings with countdowns ("⏳ Faltan 12 días", "HOY") have them stripped before chunking, so a chunk
  keeps its hash from one day to the next.
- **Other people's addresses only lead to the public internet** (`net.urlopen`; owner, 2027-01-02, from a review ChatGPT made: a site's sitemap or redirect could send the crawler to this machine or its
  network; it missed that `Sitemap: file:///…` opened a file). Only http(s), only public IPs, checked when connecting, each redirect too. Any download whose address comes from a site, a post or a caption uses
  it, never `urllib.request.urlopen`; fixed addresses (Meta, Telegram, conciertos.club, radar) needn't. Sitemaps on another domain are still read: some sites have them so.
- **Sitemaps for infinite-scroll agendas** (owner, 2026-12-06: Apolo's agenda loads more shows as you
  scroll; the owner found its `/es/load-events` API, but robots.txt disallows `/load-events`, so not that).
  `venues.sitemap_events`: the site's sitemap (robots.txt `Sitemap:` or `/sitemap.xml`; an index is
  followed only into sitemaps named like events) gives more pages in the same folder as the agenda's own
  event links; a date in the URL keeps upcoming ones (soonest first), undated ones only if changed in
  180 days. Apolo's lists 142, Clasijazz's (The Events Calendar) 253 with a page per date of recurring
  series, so a series whose page gave no show isn't read again for its other dates. Still 30 new pages
  per venue and run. Paginated agendas (Clamores' `/livemusic?…_page=2`, Kafe Antzokia's `?pno=5`, WordPress `/page/2/`): up to 4
  next pages are read and their links in the same folder kept (`_more_pages`); Clamores' agenda URL was
  given by the owner. That day: 26% of conciertos.club's upcoming shows also came from elsewhere; 53
  venues whose site we read still had 223 shows only from conciertos.club.
- **Agendas named after a year** (owner, 2026-12-14: Quintessence's 'calendario-2026', In-Edit's 'programacion-2026/'): each read first looks on the agenda and home page for a link to the same address with a later year and moves to it (`venues.next_year_agenda`).
- **A website that joins an org after its site check** (Sala Villanos: 'sin web' on 2026-11-30, then
  its Instagram bio brought villanosdeljazz.es) is checked again: `find_sites` re-checks any web
  channel the note doesn't name.

**Network of organisations** (`orgs.py`, phase 1 of 4, 2026-11-30)
- `orgs` + `channels` (instagram | web | agenda | cc) + `org_events` (venue | organiser | announcer).
  `sync` rebuilds them from accounts, venue_sites, promoters and conciertos.club venues before each
  build; `accounts.org_id` links Instagram's crawl state to its organisation. Duplicates merge on a
  shared channel or the normalised name (exact, or one a prefix of the other in the same province:
  'Sala Nazca' ↔ 'Nazca Music Live').
- Instagram classification wins; the rest are classified from the events they host/organise. Venues
  from conciertos.club are only classified when one of their events has fit ≥ 2 (hundreds of
  auditoriums otherwise). The directory is `orgs` with fit ≥ 2, with "Organiza en …".
- **Lemon Rock** (Granada; owner, 2026-12-03: "de los que más conciertos tiene") was missing from the
  directory: classified fit 0 ("pop, comercial") from ten conciertos.club listings that give only a
  band name, so most of its nights were style "otros", fit 0. Now: the prompt says an unidentified band
  is unknown, not mainstream; the evidence is the 12 best-described events (style known, highest fit)
  with the total count, not the 10 latest; arenas, pavilions and congress palaces are fit 1 at most
  (the first try with the new sample raised Vistalegre, Olímpic Arena, BEC for a few metal tours);
  orgs classified from events are re-classified every 30 days (`RECLASSIFY_DAYS`). Re-run that day on
  the 90 at fit 0–1: 28 now fit ≥ 2 (ZZ Pub, Paris 15, La Cochera, Aliatar, Apolo, Sala Even, Sala Z…); @lemonrockgranada (never @mentioned by a tracked account) is an owner seed and
  its site is in venues.txt. `venues --only NAME` reads one venue now, outside the daily budget of
  first-time sites (a venue named by hand isn't automatic growth).
- **Phase 2 (2026-11-30): sites to read grow by themselves** (`orgs.find_sites`). Relevant orgs
  (fit ≥ 2) without a read site: the website in their Instagram bio, else a site on their link page
  (Linktree…), else a WebSearch by name (10 per run, Granada/Málaga/Madrid first). A site is accepted
  only if it loads, robots.txt allows us and Anthropic, and the page or domain names the org; the
  outcome is kept in `orgs.site_note` (many venues block ClaudeBot in robots.txt — respected).
  Accepted sites go to `venue_sites` with `auto=1` and their kind; promoters' sites are read the same
  way (events at other venues, the org itself as organiser). At most 8 first-time sites per day (budget); a
  site with no event links twice is retried after 30 days. Small sites listing events on the agenda
  page itself (no page per event) are read from that page (`events_on_page`).
- **Website lookup for any venue with one upcoming show** (`orgs.SITE_LOOKUP_UP`; owner, 2026-12-07:
  Cadillac Solitario, Madrid, the organizer of a show page, had no `url` in its schema.org data: it had
  one upcoming show, under `BUSY_VENUE`, so its website was never looked for; only conciertos.club knew it,
  and we never link there). Also: schema.org organizers and the venue-as-organizer were linked only for
  directory orgs (fit ≥ 2); now any org gets its website or Instagram (`Hubs.names`). Orgs are still made from event venues at 2+ shows; ~200 more venues in the
  queue, after the busier ones. cadillacsolitario.com added to venues.txt.
- **Replacing conciertos.club with venues' own websites** (owner, 2026-12-05). Their business is a
  site like this one, so the owner won't ask them and wants to stop depending on them — but needs the
  generalist shows they bring (fit 1: 858 of the 961 shows that came only from them; none fit 3).
  Hiding the attribution while still scraping was rejected (it doesn't lower the risk and contradicts
  the about page). Instead `find_sites` also looks for the website of **any venue with 2+ upcoming
  shown shows** (`BUSY_VENUE`), whatever its fit, busiest first (`up`), 30 lookups a run; daily budgets
  raised to 25 first-time sites and 40 WebSearch. `status` shows `cc_coverage`: share of
  conciertos.club's upcoming shows that also came from another source (22% on 2026-12-05, 348 venues
  queued). The aim (owner, 2026-12-10) is not to drop conciertos.club but that the site
  not depend on it: "fue un buen punto de inicio… pero no podemos ser simplemente un reflejo de ellos". Aim for
  ~85% of its shows coming from elsewhere too. Event venues with 2+ upcoming shown shows also
  become orgs (`sync` step 5), so they enter that queue; what's left outside are mostly rooms of venues
  already in the network ("Razzmatazz 1", "La 2 de Apolo"), covered once the main venue's site is read.
- **Phase 3 (2026-11-30): grow from what events name.** Co-organisers already enter through the
  `promoters` table; now every event venue with relevant shows (2+ events with fit ≥ 2, or one with
  fit 3) becomes a venue org, so phase 2 then finds and reads its site (CSA Las Vegas, La Casa
  Invisible, CSO La Rosa… came in this way). Junk places ('Varias ubicaciones', 'Online', a city,
  generic 'Gaztetxea') are skipped. Name matching also catches 'Wagon Madrid' ↔ 'Sala Lab Wagon'
  (province stripped, suffixes, ≥ 0.93 similarity) but never fuzzily for institutions (auditorios,
  palacios, plazas de toros…), which merged different towns' buildings.
  Institutions are recognised by the full name too ('Teatro Circo Murcia': `cc.norm` drops "teatro").
- **Phase 4 (2026-11-30): budgets, growth, sources, merging.**
  - **Daily budgets** (`budget.py`, `data/budget.json` with a lock, reset at midnight): 800 Claude
    calls (400 until 2026-12-12; 1,000 only while the queue of new websites is emptied, at most until 2026-12-31, `budget.for_the_queue`, owner, 2026-12-23; owner: "no estoy gastando casi tokens", lower it again if needed), 40 WebSearch
    lookups, 400 Instagram requests, 60 first-time websites per *day* (20 and 8 until 2026-12-05, 25 until 2026-12-23), not per run,
    so a manual run plus the launchd run can't spend twice. `AGENDA_BUDGET_<KIND>` overrides. A spent
    budget raises `budget.Exhausted`, which ends that step only; the site build is its own step so it
    always runs.
  - **Growth**: `orgs.origin` (instagram | site | organiser | cc | event; guessed from channels for
    older rows) and a `growth` row per day written by `build`. `status` shows new orgs in 7 days by
    origin, the last 8 days and today's budget use.
  - **No sources page** (removed 2026-12-05, owner: it overlapped with "Red"). What it had that mattered
    is in each directory entry (`rd`, `orgs._reading`): when its Instagram and website agenda were last
    read ("agenda sin eventos" if empty), or why the website isn't read (`site_note`: robots.txt, doesn't
    load, "sin web conocida", "aún sin buscar"). Old `#fuentes` links open the directory.
  - **`merge [--apply]`** joins pairs `by_name` would match today (keeps the Instagram-classified or
    older one); never two different Instagram accounts or websites. Run 2026-11-30: only 4 (rooms of
    Apolo and Movistar Arena, El Zaguán), since the network was rebuilt with the newer rules.

**Shows whose venue took their page away** (`gone.py`; owner, 2026-12-24, on LaFarsa at RocknRolla, 15 January: "no lo veo anotado en
la agenda… ¿estará cancelado?" → "ocultar y vigilar más"): each page is read once, so a cancelled show stayed. The daily step `páginas borradas`
asks again (code only, no Claude) for the venues' and promoters' own pages of upcoming shows: every 3 days those in the next 30, every 10 the
rest, 600 a day, 40 a site. A 404/410 on two days while the site works hides the show (`review_log`, so `reapply` keeps it); if Instagram or
a listing has it too, it is a doubt for the daily session (`review --flags`); union25 and Venta Oficial don't count, we read them once. If the page comes
back, so does the show. Many pages gone at once = the site changed its addresses: nothing is done. `agenda gone` runs it by hand.

**Quiet organisations** (owner, 2026-12-14: "agendas podridas"): `org_seen` keeps when each org's show was first
linked to it (`orgs._seen`, run by `link_events`; the first fill estimated it from the show's Instagram post time or
its web page's first read), `orgs.last_new` the newest. Once every 30 days the daily run sends the owner on Telegram
the directory orgs (fit ≥ 2, Spain) with no new show in 30 days, by province (`orgs.monthly_stale`; 84 of 1,157 on
the first fill). Orgs that never had a show count from when they entered (`found_at`).

**Duplicates judged before publishing** (`dupes.py`; owner, 2026-12-15: "¿podemos añadir un filtro anti dupe antes de la
publicación?"). `dedupe_events` already ran on every build, but only joins what its rules know. The daily step `duplicados`
(`agenda dupes`) lists the suspicious pairs left (same day and province, and the same venue at about the same time or a
name in common) and Claude (Sonnet) judges each once: a first look, then a second that must give the concrete evidence
(the first alone joined Sho-Hai with another Apolo night). Verdicts stay in `dupe_pairs`, applied on every build, so a
source read again doesn't split them; a judged join keeps the fuller bill and adds no names ('Lacosta' is a tour). First
run: 459 pairs, 86 the same. New rules that day: '&' = 'and' (Hercules & Love Affair), a jam's name found in the other's
title or page address (Marula's jams), bilingual towns ('Bilbao-Bilbo': Santana 27 = Santanazo). `tidy_title` takes the
bill out of the name before the colon ('… Nº1Abraham Mateo + …: Abraham Mateo', 'SARRIA [Inverfest]: Sarria');
`event_name` knows a festival's day ('Descubre la escena… (Día 2/2)').
A pair judged two shows (`same=0`: a verdict, or a split by hand) is never joined again by `dedupe_events` (2026-12-18: La
Gata y El Drago and Andrés Duende, Rincón del Arte Nuevo, split by the review's doubts, matched the rules again).

**A second reading before publishing** (`review.py`; owner, 2026-12-16: another Claude session shown the site's days found
duplicates and slips ours missed: "ahora cuando actualizas cada evento no tienes todo el contexto"). The daily step `revisión`
(after `duplicados`; `agenda review [--dry] [--log]`) gives Claude (Sonnet) whole days of a province for the next 30 days, with
each show's source texts, what each source said (`sources[].says`, stored by `upsert_event`) and suspicions found by code
(`hints`). It returns changes only: merge, set, drop, flag. Code refuses any whose quote isn't in the show's own texts or whose
value doesn't come from them (`refuse`); merges need `dupes`' second look and go to `dupe_pairs`. A batch wanting to merge or drop
over 5 shows and 20% applies none of those and tells the owner on Telegram. Only shows new or changed (fields or sources) are
read again (`reviewed`). `review_log` keeps every change; `reapply` (each build) repeats one when a re-read source brings the old
value back. **Look at `agenda review --log` now and then: an error that repeats is to be fixed in the extraction, not here.**
Doubts (`flag`) go to the daily Claude session (owner, same day: "cómo lo voy a revisar yo?"): the scheduled task
`telegram-claude` reads `agenda review --flags`, opens the sources, corrects with `--set KEY FIELD VALUE --why …`, `--settle ID`,
and asks the owner only what the sources don't settle, in one Telegram message (`--asked ID`); the owner's reply carries the
question (`telegram.poll`) and reaches the same session as a note. Unanswered, the show stays as it is.
The same doubt (same show, same quote) isn't raised again once listed, asked or settled (`review._asked_before`, 2026-12-30: Hazas at Zentral, asked the day before). Nor in almost
the same words with the same figures, nor whether it is a tribute twice for one show (owner, 2027-01-01: "ya me lo preguntaste ayer", 'Va x Pata Negra' and then 'Va por Pata Negra').
Web pages' text is kept from that day on (`source_text`, pages with few shows); before, only Instagram's captions were. Fixed at
the origin that day: conciertos.club's category ("Pop-rock/Indie") was stored as the description (2,372 cleaned) and its button
"Comprar entradas" as the price.

**A venue's town from its bio was a guess** (2026-12-16, found by the review's doubts): Fun House (C/ Palafox 8, Madrid, "sin
ciudad" in its bio) had been classified in Zaragoza, so its Instagram's shows appeared there beside the website's in Madrid; also
El Veintiuno (Huesca), VOL (Barcelona), Zulú Klub (Aldaya), Lo Submarino (Reus), Clavicémbalo (Lugo). `union25.fix_places`
(first step of `orgs.sync`) takes the town labelled on union25's venue page for that Instagram. The review had believed our own
description ("FUN HOUSE, Zaragoza") and dropped a real show: descriptions are no proof now, and a wrong town is never a reason to drop.

**A tablao with and without "Flamenco"** (owner, 2026-12-19: 'Zambomba flamenca en Torero' at Tablao Torero, from Madrid en
Vivo's Instagram, beside 'Essential Flamenco' at Tablao Flamenco Torero, from its website, 21–24 Dec at 18:00: that week the
zambomba is the show of its three passes). The two names weren't one venue, so not even `dupes` saw the pair; `_venue_bag`
leaves "flamenco" out of a venue's words, and the rule for shows without performers joined them. Only those 4 in the agenda.

**One act, two places, hours apart** (2026-12-17): DJ Joaquín played Planta Baja at 16:30 and Lemon Rock at 22:45, and the review joined them.
`db.played_twice` (two named places, both times known, over 3 h apart) keeps such a pair apart in the rules, in `dupes` and in the review.

**Two pages of one site, hours apart** (2026-12-20, found by the review's doubts): Tempo Audiophile Club's 17:30 and 23:00
sessions (both titles say "Sala Lounge") and Marula's 22:00 concert and 00:00 club night ('boogaloo' in both) were joined by
`same_show`'s shared-word rule, which didn't look at the times. `db.own_pages`: two different pages of one website with times
over 90 min apart are two shows. Both pairs split by hand and kept apart in `dupe_pairs`. And at the same time (2026-12-21, review's doubts: Auditorio Nacional's Sala
Sinfónica and Sala de Cámara at 19:30, 'Concierto de Navidad' and 'Excelentia. Gala de Navidad', joined on 'navidad'; the same
the next day with two Mesías): two pages of one site whose performers have none in common are two shows. Split by hand, with
DJ Symphonic's two passes in Valencia (17:30 and 20:30, joined through ventaoficial and union25).

**A local hour labelled as UTC** (2026-12-17): Fórum Evolución's structured data says 19:30+00:00 for a show its page gives at 19:30, stored
as 20:30. `structured._local_as_utc`: with +00:00, the hour the reader sees on the page decides. And a UTC start with milliseconds
('2026-12-26T21:30:00.000Z', Mardi Gras and Garufa Club's site, 2026-12-21) lost its zone in `structured._when` and was stored as
local, one or two hours early: 35 upcoming shows corrected from their pages.

**"Desde 25 €" when there are several prices** (owner, 2026-12-30: Independance's New Year's Eve said 25 €, the cheapest of four tickets, sold out by then:
"deberíamos usar ese patrón siempre q tengamos este caso"). Several prices in a show's own page data (`structured.from_price`, also when `gone.py` asks for the page again,
so stored shows get it in some days), two sources with different ones, or Venta Oficial, whose pages always say "desde" (`db.from_prices`, each build: 1,418 the first time). Advance and
door are still given both; a price corrected by hand stays.

**The venue's own hour over a guide's** (2026-12-25, a dozen of the review's doubts): the first source's hour stayed, and
conciertos.club's or union25's is often the doors' (Sala Impala: "Puertas 20:00 · 20:45h"; El Veintiuno: doors 22:30, start 23:00).
`db.venue_hours` (each build) takes the hour of the venue's own page when it is later, up to 2.5 h; an earlier one may be the
doors and is left alone (El Sol), like an hour corrected by hand. The owner, same day, on Porco Bravo: "hacemos caso a la sala".
Same day: a club's programme naming each night's crew (Cadavra: "SAT 16 — CERTAIN") gave the crew as the venue; said in `events.RULES`.
Five entries held several acts of one day (Libertad 8's three sessions, La Mirona's Mishima and its DJ night…): split by hand, kept in `dupe_pairs`.

**A club night has the day it is announced for** (2026-12-23): PUBLÏC CLUB (Oviedo, house and techno) wrote to the site asking to
be listed; it wasn't in the network, nobody had @mentioned it (now in seeds.txt and venues.txt). Its nights open at 00:00 or 01:00
and its structured data gives the next day's date, so 4 of 11 came a day late ('Noche de Reyes' on the 6th).
`structured._announced_night` takes the day in the page's title when it is the one before; the pages' prompt says it too.
Then (owner, 2026-12-24, on PUBLÏC CLUB's own corrections: "lo de los eventos la noche del 31 siempre dudo si ponerlo el 31 o el 1"): **the date
is the night's, 31 December, and the page says which day it really is**: "jueves 31 de diciembre, 01:00 (madrugada del viernes 1)", in the agenda
"madrugada del viernes 1" (`db.next_day`: before 06:00; not when only union25 or Venta Oficial give it, who may mean either day). Nearly every venue
announces it so (Marula's '6 enero, 01:00' is data of the 6th at 23:59). Until then the calendar links and schema.org put 186 such shows a day early,
and they came first in their day, not last. A New Year's Eve party given on 1 January at 01:00 goes to the 31st (`db.new_years_eve`, on insert and each
build: 17, some shown twice for it). Siroco's date is under its heading, not in the title: read there too. **A free pass isn't the ticket**
(`tickets.is_pass`; same club: Eventbrite's pass until 00:30, later 10 € at the door): the button says "Pase QR gratuito". And a style named as an
influence isn't what is played (its house night with Le Nomad was in Hip-hop): said in `events.RULES`.

**One source against the rest** (owner, 2026-12-24: "Yodiablo no parece muy metal"; "el concierto de Akeron en Murcia lo tenemos duplicado"). Yo Diablo
(garage) was metal in Murcia, whose only source is a metal room's monthly poster with bare names: `styles.outvoted` (each build) gives a band alone on the
bill, told by one source, the style that 3 in 4 of its other shows (4 at least) agree on when none has that one: 30 shows. Akeron's poster says '8 ENERO'
in broken letters, read as a 5: `db.misread_dates` moves a show from one post whose caption doesn't say the day, without a venue, to the day the same
account gives for those bands elsewhere (≤10 days, same province, 2+ sources); not a post that gives several days (Canela Party).

**Rubihaus, Azuqueca and not Alcalá** (owner, 2026-12-24, with the poster of Pleito + IGB): its website had given C/ Jaén 9, Alcalá de Henares (how the doubt
was settled on the 17th; it no longer loads), but in July it announced "la nueva Rubihaus" and the poster of the first session there says Azuqueca de Henares
(Guadalajara). Whether the old room is still open isn't known (the owner thinks there are two). The caption said "domingo 13 de enero", a slip for 13 December, a
Sunday, on the poster: for a doubt about a date or a town, open the poster.

**Several accounts, one organisation: the owner's seed writes it** (2026-12-23): after the daily run PUBLÏC CLUB was hidden from the
directory by 'Órbita // Püblic Club', one of its nights (fit 0), joined by the name and read after it; Sala Copérnico, a seed from
the first day, by Copérnico The Club. `orgs.sync` takes the seeds last. Between accounts that aren't seeds the last one still wins.

**An account's name that is a joke** (owner, 2026-12-31: 'Abierto por obras' is Espacio Seara, @seara.espacio, hola@espacioseara.com: "difícil pillar esto"). `review._odd_names`: when nothing of the
name is in the handle, but the email or website is, it is a doubt for the daily session. The first look found 13; 8 were corrected (Esquirlas de Metal and Noche de Rock had a person's name, Metal Garrotxa was 'MG2026').

**A promoter's tour page without towns** (2026-12-18, found by the review's doubts): HFMN Crew's pages for Ignite and Chuck
Ragan list every date of the tour; extraction gave some dates with the band as venue and no town, put in Barcelona (the agency's
province), so they never joined the real dates in Donostia, Oviedo, Castelló, Madrid. A show from a promoter's, collective's or
media site with neither town nor province is dropped now (`venues._extract`); a venue's or festival's own site still gives its province.

**union25's 'Hora' is often the doors** (2026-12-18: Haze "apertura de puertas 20:00, inicio 21:00", Mikel Erentxun, Memocracia
'10:30 am' for 22:30): `union25._start` takes the start the page's text gives ('inicio', 'comienzo', 'primer pase', 'dos pases',
'horario previsto', or another 'a las' hour when the label is the doors'). The pages read
before that were asked again on 2027-01-01 (688: 257 upcoming shows had the doors' hour; where a venue's own page said otherwise, nothing was changed). Its text also says "Versiones" for cover bands (Putovizio, The Crooks, The Children of Queen): fit 0 by hand.

**What the event is isn't who plays** (owner, 2026-12-16: 'Concierto benéfico' at Apolo, 'Espectáculo Flamenco' at Café
Berlín, 'Escuela ESMUVA + ESMUVA', 'pinchadiscos_djs + Macy Gray', 'uni.bertsolariak' listed as artists). `db.GENERIC` takes such whole
names out of the performers (they stay as the title's prefix); a school is named once; a handle of one source never goes before the
headliner another source names (a warm-up); handles whose dots and underscores separate words are *shown* as names (`db.shown_row`,
used by site.py and pages.py; stored as they came, since `_fuller_bill` prefers real names). `db.same_account`: a post without
the room by the night's own account is that night at its venue ('World Groove Session' at Marula ↔ @worldgroovesession's post;
'Circuito Open Mic' at Cadavra twice). That post's "FREE PASS de 22.30h a 23h" had become "gratis": the prompt and `tickets.is_free`
now say a free pass for some hours isn't free.

**A festival is where its shows are** (owner, 2026-12-17: Okkult Session and Rock The Sun, both at Barcelona's Poble Espanyol, were
in the directory in Madrid): an organiser named on a website took that website's province, right for a venue's site, wrong for a
promoter's (Madness Live!, Madrid). Now from a promoter's site it takes the show's province, and `orgs.place_by_shows` (each
sync) puts a festival, and a venue or collective without a province, where all its shows are. Instagram's own province wins;
promoters are left alone. Directory notes lose our doubts ("verificar provincia", "ubicación no indicada": 32).

**A promoter needn't have a town** (owner, 2026-12-27, on Toxic Waste, known since the 7th but neither read nor in the directory: "a veces operan en todo el
país y no se atan a una ciudad… aun así queremos leerlas"): Claude had left its country empty, and only 'ES' was read. `db.READ_ORGANISER`: a promoter without a
known country is read and its posts extracted (shows abroad are skipped); the prompt says ES for one that puts on shows in Spain, without a town. The 19 that
were so, reviewed by hand: 10 to ES (Hueso Promociones: the owner), a Chilean and a Canadian one out, Barracudas' old account dropped, 6 European tour agencies left without a country, now read.

**Where the organisations without a province are** (owner, 2027-01-02: "muchas organizaciones sin ciudad en la sección red"): 153, mostly agencies and magazines that say they work all
over Spain. `orgs.place_by_site` (step "red", 40 a day, each once in 60 days) reads the legal notice or contact page of their own website with code: a postal code's first two figures are
the province. Some 30 were settled by their own words (legal notice, Bandcamp, a profile); some 20 that say it nowhere but do all their nights in one town are marked as deduced: a reason that begins
with "deducida" keeps `place_guessed` at 1. Claude with web search found the base of only 10 of 121: not worth repeating. Agencies without a known country are still read but not drawn on the map.
Those left are really everywhere (a circuit of ateneus, Galicia's agendas) or don't say it: the map's corner is called "Toda España o sede desconocida".

**Doubts about the directory reach the owner** (owner, 2026-12-17, on "verificar provincia": "yo no voy verificando ficha por ficha, en
estos casos mándame telegram"; and "si tú mismo has podido ver q es en Barcelona, pónselo directamente"). Classification writes
its doubts in a field of their own (`doubt`), never in the public note; `review.org_doubts` (each sync) lists them once, plus
what code sees: a venue, collective or festival without a province, or a venue whose shows are all in another one. They go the way of
the shows' doubts: `review --flags` (key `org:<id>`), the daily Claude session looks for proof and corrects it itself (`review --set org:ID
province …`, kept by `reapply_orgs`), and asks on Telegram only what it can't find. First day: 26 without a province and La Bohemia
(Castellón, was in Valencia); 22 settled by their own posts or websites, 4 are region-wide
networks; Rubihaus by its website (Alcalá de Henares), which the owner found.
A corrected province can meet an older entry of the same name: each sync joins them (`merge(exact=True)`; 5 that day).
`place_by_shows` now counts for a venue only shows at itself (Rainbow, Granada, had gone to Armilla, where it announced one).
**A venue's town from its shows** (2026-12-22: ten doubts a day were "ciudad no indicada" for venues whose shows named it: La Perrera,
Lezo): the evidence given to Claude lacked the shows' town; now it has it, and `place_by_shows` gives a venue without a town the one
most of its own shows name. A town given as the venue ('Dalías') makes no venue. The media's doubts (16 that day: where a podcast is
based) aren't listed: they mislead nobody. Nor, since 2026-12-24, what is
only a matter of fit (how much is DJs or covers, how commercial it is, no concerts seen in its posts: about half of that day's doubts):
both prompts say so, and since 2026-12-29 Claude also names what each doubt is about (`doubt_about`) and `classify.doubt_of` drops those of
fit and a promoter's town (they kept coming: 184 were waiting). Same day as the prompts: a name's ending matches another's only at a word (`orgs._ends`:
AliveAsturias had joined 'Tribeca Live' by 'alive').

**All the doubts waiting, settled at once** (owner, 2027-01-01: "Sí, resuélvelas"): 50 about shows and 202 about organisations. Of the shows' most were right to raise (doors' hours from
guides, two sessions or an after in one entry, a festival described by one of its bands). Of the organisations' only some 30 were worth a look: `doubt_about` has two more answers that
`classify.doubt_of` drops, `deduced` (a town that fits, only not stated) and `edition` (a festival's last one has passed). Festivals that said goodbye and closed venues went to fit 0.

**A venue off the scene that hosts the scene** (owner, 2026-12-18: Kraanium at The Time, El Ejido, missing). The Time's Instagram
was classified fit 0 on 2026-12-07 (tributes, pop, cocktails), so it was never read again nor its posts extracted, though it hosts
metal shows (Loncha, fit 3). Now a venue whose org hosted a fit ≥ 2 show in the last 180 days or ahead (`db.SCENE_HOST`) is
refreshed and extracted like the scene's, whatever its own fit: 114 such venues that day (El Sol, La Riviera, La Trinchera,
Café Berlín…). Not in the directory for that. Hecatombe Records (the promoter, a label, read daily) hadn't posted the date either.

**Following a search on Telegram** (`follow.py`, `bot/`; owner, 2026-12-18: subscribers to "todos los de granada", "los q
incluyan la palabra X", "punk en almería"; "no quiero yo gestionar los datos de los users"; then "no me gusta q dependan de mi mac").
Telegram keeps nothing for a bot (a Mini App's CloudStorage is only read by the app on the user's phone) and a bot per user can't
be made, so one public bot keeps the least possible: per followed search, the chat's number, its code and the last day sent, in
Cloudflare's D1 (Europe) behind a free Worker that answers the bot (/start <code>, /lista, /dejar N, /baja; a blocked bot
forgets the chat). Supabase was weighed: it pauses free projects and would still need somewhere for the bot's code. "Seguir en
Telegram" under the filters puts the search in the start code (64 characters: a character per province and style by their place
in `config.PROVINCES`/`STYLES`, so new ones go at the end; the words; never dates). GitHub Actions (`follow.yml`, 9:00) sends each
search the shows born (`events.born`) after its last day, up to yesterday (whole days: none twice, none missed). A new follower
gets the next 7 days at once (owner, same day): the Worker reads `site/seguir-7d.json` (`follow.week_file`, every build, ~400 KB:
one file is lighter than a request per province) and filters it like `follow.matches`; its `upto` starts at yesterday, so a show
of that day may come twice but none is missed. A search can name several provinces (owner: "puedes suscribirte a varias
provincias"), and a chat can follow up to 10 searches. "Seguir esta búsqueda en Telegram" is in the built page (not added by the script: it
moved the list on phones). The messages go by province, then by day, each show with its style in bold (owner, after the first one: "vaya chapa
infernal! separa visual provincias y días, y resalta en negrita el género"); up to 12 a province, fewer when Telegram's 4096
characters (without tags) would be passed, then whole provinces counted at the end. `follow.message` and the Worker's `message`
are one layout in two languages: a test checks they write the very same text. The button says "Seguir esta búsqueda en Telegram" (owner, same day). The bot's picture is the favicon (owner: "mantén en sync la foto del bot y la A del favicon"):
`follow.photo_jpg` draws site/favicon.svg at 640 px with its background to the edges (Telegram cuts it round) and
`.github/workflows/bot-photo.yml` sets it (Bot API `setMyProfilePhoto`) whenever favicon.svg changes. The confirmation says the next 7 days
come right after and may take a few seconds (owner: the list took a while); days start with a capital (a line starts there).
The Worker logs what Telegram refuses (`[observability]` in wrangler.toml; never the messages). The first list
sometimes came minutes late, just before the owner's next message: reading all of Spain's week (~400 KB) took ~9 of the free
plan's 10 ms of CPU; a Worker over it is cut, and Telegram delivers that update again later. `build` writes one file per
province too (`site/seguir-7d/<place in PROVINCES>.json`); the Worker reads only the search's (all of Spain only without
provinces or with more than 12). **Several searches** (owner, same day: "qué pasa si me suscribo a 2 filtros?… Vale, un solo mensaje"): a chat
gets one message a day with the shows of all its searches, each once, every search linked to the agenda at the top; matching
is still once per (search, day) and chats following the same searches share the message. Adding another search, the bot says
so ("Añadida a tus búsquedas. Ahora sigues: …"). /lista shows each search with a "✕ Quitar" button (owner: removing from the
bot, the web being "mucho follón"); a press edits that message. The Worker sets Telegram's webhook itself (`/hook`, called by
each morning's send), so new kinds of update need no token typed again. The about page says what is kept (owner: yes, "Acerca de" changes) and, since
2026-12-27, who answers for it, with the owner's full name (their choice: a chat's number is personal data and the law asks for the controller's identity), why, for how long and
the reader's rights; it is also the bot's privacy policy, which Telegram's developer terms ask for (@BotFather, by the owner). The bot must never look up nor keep a follower's name. Both appear only once
`config.FOLLOW_BOT` is set. The bot's token goes from `follow setup` straight to Cloudflare's and GitHub's secrets.
Each message is made once per (search, last day sent) and sent to all its followers; the shows since a day are read once
(owner, same day: "si hay 1000 suscritos a «granada punk», no lo calculemos 1000 veces"). Grafana's product dashboard counts
followers and distinct searches (owner): the Worker's public `/stats` (counts only), taken by `metrics.snapshot` on the Mac
from the address `follow setup` keeps in data/follow.json. **Sent right after the daily run** (owner, 2026-12-21: the 9:00 send went while the day's update was still running, so
its new shows waited a day): daily-run's last step starts follow.yml (`after_run`), which sends what came in until that
moment (`events.born_at`, UTC to the second; `upto` is that moment; a date alone means that whole day). Its clocks (GitHub's
and Cloudflare's, 13:00 UTC) are a fallback: they send nothing while the day's run goes on or once it ran. Nor outside 12:00–22:00 (2026-12-29: GitHub's 14:00 clock came at 00:06, a new day without a run yet: three people were written to at midnight, and 4 more messages went after the morning's run). And no send at all, whatever starts it, writes between 22:00 and 9:00 (`follow.awake`; owner, same day: "no molestes a la gente de madrugada hombre"): those shows go in the next one. Messages sent per day too (owner, 2026-12-19): the Worker counts them in D1's `sent` table
('daily' from `/done`, 'welcome' when it sends the first 7 days) and `/stats` gives the last 30 days; on GitHub `follow.stats`
reads `FOLLOW_URL`. Counted from that day (its morning message added by hand).
**What is going to be followed is said first** (owner, 2026-12-25: somebody followed "t", everything): the link opens a box (`#followAsk`, a
`<dialog>`) with the provinces, styles and words, and "Continuar en Telegram" or "Cambiar filtros"; without filters it says so and "Elegir filtros" is the main button.
That button draws pink marker arrows at the province, search and styles (`pointAtFilters`; owner, same day: "medio punkis… nada con brillos"), not at the dates; gone by themselves in 5 s or when a filter is touched.
Not only for those who see them (owner, same day): the focus goes to the filters, whose label tells a screen reader what to choose; the three fields get a strong border (an ink edge on the arrows was tried: the owner prefers them without). While pointed at, a styles button with one chosen isn't pink: the arrow on it couldn't be seen (owner, 2027-01-01).

**The button on the pages people land on** (owner, 2026-12-29: "apenas sube el número de gente que usa lo de Telegram"; 3 to 7 daily messages): only the
agenda had it, while search engines and ChatGPT (~40 visits a day) send people to the generated pages. `follow.button` puts "Avísame por Telegram de los conciertos de
punk en Granada ↗" (or "cuando toque X") under the buttons of provinces, towns, dates, styles, subgenres, bands and organisations. `follow.Words` first checks that the name finds that
page's shows and doesn't bring many others' ("Ruido"): else a venue or town offers its province, a band nothing. It isn't a change of the page (`changes.py`), and GoatCounter counts the presses
by kind of page (`telegram-grupo`…). No public channels by province (owner, same day: "prefiero no tener esos canales"). Ideas not decided: the bot in groups, sharing from its messages.

**The generated pages' show lists, lighter** (owner, 2026-12-29, on Vigo's: "¿no es un poco agobiante este formato en las webs de SEO? difícil de digerir"): every
title in extra bold with a big hour beside it (empty when unknown) and a dotted line under each. Now each day is a panel with room, two columns (one on phones): the title and, under it
in small, the hour, the place and the subgenre; a town's own page doesn't repeat the town, and the opening paragraph names 6 styles and 4 subgenres at most. CSS only (`ul.more`), so
the pages' text, and what IndexNow is told, hardly change.
The first try put each day in a panel with two columns. Owner, same day: "no tiene sentido 2 columnas, es difícil de leer y hay mucha carga visual". **One column, no
panels nor lines**: a day's name, then each show's title and its small grey line, with only space between them.
Then (owner, same day: "poca diferenciación entre días, mucha línea en negrita… usar los números grandes de la agenda"): `pages.day_head`, the agenda's big pink number beside
its shows (above them on phones), a thin line between days, titles in medium weight and more air. No posters in these lists: half the shows have none, and they tired the owner on /salas/.
A day with one show left a big gap (owner, 2026-12-31): the day's name goes beside its number, not under it, and the list no longer stretches to the number's height.

**Descriptions are for readers** (owner, 2026-12-15: "Fiesta de club, no de escena", "Añadida por el autor", "¿por qué?"):
Claude wrote its rating or what the source lacked into the public text. `events.RULES` forbids it and `db.reader_text`
drops such sentences on insert and in `build` (89 cleaned), directory notes too.

**Nor that tickets are on sale** (owner, 2026-12-30, on "con entradas a la venta": "no aporta nada y suena mucho a ai slop"): the prompts forbid it and
`db.reader_text` drops it, with the shop's name (the button takes there). Free, sold out, a price or what the ticket includes stays. 226 texts that day.

**A style for the shows without one** (`styles.py`; owner, 2026-12-16, after the dashboard showed 1,991 of 6,068 upcoming shows as
'Otros' or nothing: nobody filtering by style found them). Daily step `estilos`: first the style most of the same band's own other
shows agree on (two at least; one listing alone gave Malú 'indie'), then Claude (Sonnet) once per bill (`bill_styles`), only from
the show's words or from a band it really knows; "unknown" stays as it was and is asked again after 60 days. A "DJ session" alone
is not electronica. `build` repeats both with code only (`styles.apply`). First run: 540 got one. Of the 1,451 left, ~760 unknown,
~430 were music our 13 styles lacked and ~260 aren't concerts.
**Better clues for the shows without a style** (owner, 2026-12-23: "¿qué hacemos con esos 718 sin pistas?"; 1,168 upcoming shows had
none, ~700 of them just a band's name). Claude saw only our summary ("Concierto de X en …") and an "unknown" lasted 60 days. Now it gets
the source's own words (`styles.announcement`: the post's caption or the page's text), the venue and town, and the styles of the
band's other bills as a hint; an unknown one is asked again as soon as any of that changes (`bill_styles.seen`). Tried and not worth
it, on samples: web search (2 of 20, 160,000 tokens), MusicBrainz (4 of the 10 it answered, 1 with a style), the venue's usual style
(21 shows, a guess). The band's own Instagram named it in ~6 of 16: see `bands.py` below. World
music isn't a style (~80 shows, nearly all already in folk, jazz or electronica): owner, same day, "déjalo como está".
First run: 147 shows got one, 1,021 left (~776 unknown bands; 200 that aren't concerts: theatre, comedy, ballet, films). Hiding those
200 was offered: owner, same day, "déjalos".
**The band's own Instagram** (`bands.py`; owner, same day: "¿puedes volver a reclasificar leyendo el instagram del grupo? y quizá también
bandcamp y musicbrainz?"): the step `estilos` reads, through Meta's API, the accounts of bands whose style nobody knows, 100 a day, the
soonest first, each once in 60 days: the handle the show's post names (77 bands), else the band's name tried as a handle (right in ~3
of 20, and @florida is a tourist board: Claude is told which was a try and takes it only when it fits). Personal accounts aren't
readable. Bandcamp's robots.txt disallows ClaudeBot and its search: not a source. MusicBrainz answered 5 of 22 (503 the rest)
and found only namesakes: not used. First 97 accounts: 61 read, 18 shows with a style, all right when checked by hand.
**One style per band** (`band_styles`; owner, 2027-01-01: Guadalupe Plata was jazz/blues, indie or rock depending on the date: "esto no puede ser… ¿no tenemos esto
centralizado?"). It wasn't: each show kept what its first source said, and the guides' broad categories (conciertos.club's "Jazz/Blues", union25's "pop-rock/indie") said different
things; 536 bands with shows ahead. Now Claude (Sonnet) decides once each band whose shows disagree (`styles.judge_bands`, in the step `estilos`), at most two styles, and every build
puts it on all its shows (`styles.unify`), whatever a source says later. With support acts, the headliner's first; festivals (5+ names) are left alone; a name of several artists or a
party gets none. By hand: `agenda styles --set "Grupo" rock,jazz`; a style the owner corrects on an Instagram draft is the band's too, never judged again.
The owner proposed a counter per band, the most cited winning. Tried on the 504: alone it agreed on 209 and was plainly wrong on many (Mocedades and Ignite rock/indie), since a
guide repeats its category on every date; 212 bands had 3 shows or fewer. So it is a help: kept in `band_styles.given` without the guides, and what most shows say is added as the second style.
**What we already knew and didn't use** (owner, 2026-12-24, on Grex and Sylvania in Granada: "tenemos info… ¿por qué no la sabemos?"): 122
styleless shows had their band with a style on another date. `styles.by_band` wanted two shows of the band alone on the bill; now every show it
heads (up to 4 names) counts, weighed by its sources, and one is enough unless only a guide's broad category backs it (Malú 'indie'). 93 got one.
Also: a website's own labels (`rel="tag"`: Taberna JJ's 'Canción de autor') are kept with its text (`[categories]`), the pages that
speak of one styleless show alone (its venue's, union25's, the ticket shop's: La Hora de Tomé's says it is a monologue) are read once, 200 a
day (`styles.read_pages`; entrance.es and entradium.com turn us away, not disguised), and Claude is told when a metal agenda lists the band (`listed_by`).
**Four more styles** (owner, same day: "Sip!"): Pop, Reggae / Ska, Latina, Clásica; urbana and trap stay in Hip-hop. Claude's
earlier answers become them by code (`styles.WAS_OTHER`); conciertos.club's and union25's categories map to them.
**Punk and hardcore are one style**, "Punk / Hardcore" (key `punk`; owner, same day), and Emo / Post-hardcore (4 upcoming shows) went in too; 15 in all: `config.MERGED_STYLES`, joined in the
database by `db.merge_styles` (each build and the daily step), the shows keep "hardcore" or "emo" as a subgenre. Old links (?estilo=hardcore, emo), saved
filters and /granada/hardcore/ lead to punk. Theatre, comedy, talks and workshops in the agenda stay for now (owner: "si vemos q va pesando demasiado lo mandamos a la mierda"), and
so does God Save the Queen, a Queen tribute ("no los vetes").

**Venta Oficial** (`ventaoficial.py`; owner, 2026-12-19: conciertosensevilla.es had Acid Mothers Temple at Sala X, not in
our network yet; the site is one of ventaoficial.es's city sites). A guide to official ticket shops earning commissions
(like conciertos.club), ~2,100 show pages of all Spain (`conciertos-sitemapN.xml`). Its robots.txt welcomes ClaudeBot by
name; its legal notice forbids reproducing its content: facts only (date, time, bill, venue, town, price, the shop's link
without its referral), never its pictures or texts. Read with code like union25: each `/c/` page's schema.org
MusicEvent (TheaterEvent, ComedyEvent are left out), soonest first by the date in the address, 300 a day, once each.
Its genre "Rock e indie" is a catch-all (Hardcore Punk Fest): left to `estilos`. A place gives only the town: the
province comes from a province's name, our shows in that town, or one Claude call a day for the unknown towns (table
`towns`): Nominatim's and Photon's robots.txt disallow their search. A sample of 30 pages: we had 4; La Trinchera's
Moñigo, Sala Palo Palo (Marinaleda), King Sapo at Nazca were missing. On the first 40 pages, 14 new shows, 11 joined.

**Recommending shows on Instagram** (`insta.py`; owner, 2026-12-19: "recomendemos en instagram el concierto X… me des
las dos imágenes para revisar y yo te lo confirme", in a session, not by Telegram). The owner's two templates (story and
post: logo, the poster in a pink frame, "RECOMENDADO", the style in pink above the bill ("Doom metal": owner), date and
place, the address, a crowd at the foot; "Conciertos recomendados" was dropped as redundant) are one HTML page rendered by
Playwright. `insta draft KEY` reads the published database (the daily run is on GitHub), takes the poster's original
(larger) or our copy, and proposes the accounts: the show's organisers in the network (not media), and accounts whose
handle spells a band's or the venue's name. **Check them**: the bands are often only pending accounts or not known at all
(Luciférnaga's came from the post's collaborators, read once in the in-app browser); give them with `--tag`. Every band is named on the images
(owner, 2026-12-25: "y 2 más", which cut bills of more than four, was criticised): the bill gets smaller and, past 40 px, the poster gives it room. **Nothing is published before the owner has seen both images and said yes**; then
`insta publish KEY` posts both: the post with the caption (facts only, the accounts @mentioned) and every tagged account
invited as a collaborator (each must accept; up to 5), the story with the same tags. Meta's API takes images only from a
public address: the repo's `instagram` release (GitHub's redirect works, tested), not the site, which needs a 3-minute
deploy. Meta's API can't change the profile's bio, picture or name, follow accounts or write first to anyone: the owner
does those in the app. Publishing allows 100 posts a day. First one, done by hand that day: Simón del Desierto +
Luciférnaga at Sala Juglar (its images are also in site/ as ig-simon-del-desierto*.jpg).
**The owner's own words** (2026-12-20: "a partir de hoy redactaré un pequeño texto para hacerlo más humano"): `--intro` opens
the caption, the facts follow (written again from the database on each draft, or given whole with `--text`); shown to the
owner with the images before publishing. **No link sticker by API**: Meta's publishing API puts no stickers on a story (link,
mention); its docs say mentioning users without a sticker is supported (our `user_tags`): Meta takes them, but nothing shows on the story (owner, 2026-12-21); a story with a link to the show's page is posted by the owner from the app with the image we draft.
**Scheduled** (owner, 2026-12-20: the post a few days before, the story on the day, "sin tener que venir yo a claude"):
`insta schedule KEY --post-at 'AAAA-MM-DD HH:MM' --story-at …` (Madrid time) uploads the images at once and adds them to
`schedule.json` in the `instagram` release; `insta due`, a step of the hourly telegram.yml (started by the Worker at :07),
publishes what is due and tells the owner on Telegram (also a refusal, once; tried again each hour; dropped 12 h late).
`insta list`, `insta cancel KEY [--only …]`. **Paused** (`insta pause`/`resume`, a button on the page; owner, 2026-12-25: a show that may have been
cancelled): it stays on the list and isn't published until resumed, also when edited; at its hour the owner is told once on Telegram; resumed later, it goes out within the hour, unless the show is over. What is already published isn't touched. Meta's API can't schedule. A wide poster no longer loses its sides: the frame
takes the poster's shape. `--date` writes the date on the images ('Noche 24-25 dic'). **A local page** (owner, same day: "esto es un infierno así hablado,
prepárame una UI para que entre en local"): `python -m agenda insta ui` (`insta_ui.py`, http://localhost:8766, only
127.0.0.1; launch.json 'instagram') shows schedule.json by day (today on; days gone by folded apart at the end, owner) with images, hour, accounts, caption and state, and takes a
pending one off the list. It is also where the owner makes one (owner, same day: "no es solo de consulta"): the show's
link (its page here, the Instagram post it came from, or its key) opens a draft whose images are made at once; the owner's
text, accounts and labels are saved and the images made again with one button; "Programar" schedules them as they are,
the owner's yes. What is scheduled is edited there too (owner, same day): "Editar" on a pending one opens its draft;
saving makes the images again and replaces what is scheduled, at the same hours; a time emptied takes that one off. A new draft comes with the owner's usual hours filled in (owner, 2026-12-21: "evitamos error humano"): the post 3 days
before at 12:00, the story on the day at 12:00 (`insta_ui.default_times`; an hour already gone stays empty); nothing is scheduled until "Programar". The page starts itself again when
the code changes (2026-12-22: the owner's had been started 3 minutes before that change and never showed it). Its
"Estadísticas" (`/stats`; owner, same day) count what the owner recommended by style, province, town and venue
(`metrics.instagram`, the show's own record; each show once, published or scheduled; names that differ only in accents are one, `metrics._same_name`: Valencia/València). **Who is invited** (owner, 2026-12-25): a box per account chooses
  the collaborators (five at most, Meta's limit; `collab` on each of the draft's tags); the others are only tagged. Not chosen: the first five. **«¡Hoy!»** (owner, same day): the
  story that goes out on the day of its show has it on the poster's corner, in yellow (the owner's pick: in pink it got lost) (`insta.on_the_day`); scheduled for another day, the image is made again without. **A show with little data** (owner, same day: Antinadal at Sala
Urania, only from conciertos.club, no poster): "Completar con un enlace" takes an Instagram post (from the posts we keep, else
its own public page, `ig.fetch_post`: one request without an account, paced as always; Meta's oEmbed needs App Review) or a web page (robots.txt; no conciertos.club or Córdoba Rock
pictures; a page without og:image gives its largest picture, `enrich.page_poster`: 16 Toneladas), Claude says what it gives of that show (`enrich.py`, facts only, refused if it isn't the same show; a post that is only its poster has the poster read), the draft is
made with it and its poster, and the site's record is corrected like a session would: ./pull.sh, `review.fix` (kept by
`reapply`), styles, source and poster, ./publish.sh, in a thread, its state on the page. "Descartar borrador" removes a draft
and what of it is still scheduled. **Who signs the post is proposed** (owner, 2026-12-23: @colilla_records was missing from Doctrina's draft): only the network's
organisers and handles spelling a band or the venue were; now also the account of the post's "Photo by …", pending or not, and the
promoters a post about that show alone names. A band's own account isn't its show's organiser, and of a venue's accounts the one the post
names is taken (@bar_mutante is the old one), never one that only links its website (@newclassics.jam, a jam at 16 Toneladas, was on
  Guadalupe Plata's scheduled post, a draft older than this rule; owner, 2026-12-25). And a band's account is first one of the post's, spelt almost alike too
(@linhos12inch, Liños); else its handle must begin with the name: @elmolinosi (Liños) and @djlukas (Lukas) were on scheduled posts. **Who organises it is in the caption too** (owner, 2026-12-27: @ferrorrecords, tagged and collaborator on Antinadal's, wasn't in the text): a promoter of the
network given by hand or by the completing link is "Organiza @…" (`insta._role`), and that link's post gives up to 20 accounts, not 10. And **every account added by hand is in
the caption** (owner, same day: Roger & Bernard's two, added on the page, the text the same): one of a duo beside its name, the rest on a line of their own, unless the owner's own
words name it; text written by hand in "Datos del pie" is left as it is. **Colilla Records** itself was added as an owner seed (a promoter: labels aren't in the directory, and it puts on
shows), and `orgs._signers` links a collab post's shows to who signs it, not only to the page where we read it. **Labels that put on shows are promoters** (owner, same day: "si organizan
conciertos nos interesan"): labels aren't in the directory, so `classify.PROMPT` now calls such a label a promoter. The 89 Spanish ones were
judged once from their posts (own words that they organise; tour dates of their bands aren't enough) and checked by hand: 30 went in, among
them La Agonía de Vivir (its 20th anniversary fest) and Hecatombe Records (an owner seed; Claude had
said no: its show posts are only the poster, without a caption). An account in a person's name gets the organisation's by `review._fix_org` (`name`). **Accounts that share a link aren't one organisation** (2026-12-23, found with the
labels): a website joined accounts, and ticket shops, link pages and youtu.be passed for websites; 51 accounts (Bola 8, Xerez Hardcore, Relapso
Records, Psilocybenea, Stone Garden…) were inside other entries, some with the wrong town. Those addresses are in `orgs.SOCIAL` now, an
account joins an entry that already has one by the website only when they share a word of their names (`orgs._kin`), and of an entry's accounts the
one with the highest fit writes it. A common word ('jazz',
  'cultural') joins no names, and union25's Instagram for a venue isn't taken when that account is no organisation (owner, 2026-12-25: JazzMadrid in
  Jazzville, El Cultural in ReviRadio, Tío Pepe in La Bodega, a dance school in Backstage). **Ghost venues** (owner, same day: "+Espárrago es un
festival, por qué lo metemos como sala?"): a venue made from a show's venue name stayed when the name was corrected; `orgs._drop_ghosts` removes
those with no show, website or account. The festival is a seed now. And a collective's own shows are linked by the venue's name too
(La Casa Invisible, the ateneus had none in their entries). **A post of the owner's own** (owner, same day: a poster for 28 December, "mételo a mano en lo programado"): key
`DATE|libre|name` (`insta.free`), made by `insta.free_draft` in our usual frame (owner: "también debes usar nuestro formato habitual"),
the image's lines (style, bill, date, place) written by hand; the page edits those, the caption and the accounts, nothing reaches the site, Grafana counts
it as published but not as a recommended show. **The owner's corrections feed the site** (owner, same day: "¿se nutre de estas
correcciones?… ¡claro!"): a bill or style line changed by hand on a draft (`enrich.from_draft`: 'Doom metal' → metal + doom;
a cut 'y N más' isn't a bill) and the accounts tagged that the network lacks (`enrich.add_tags`: pending, priority 4) go to
the site the same way. Claude runs locally there: an expired `claude` login on the Mac is told on the page. One request at a time (the published database is one SQLite connection, downloaded again after 30 min).
**A new draft opens at once** (owner, same day: "que no me bloquee el proceso, si no q la imagen se vaya generando en background"): its texts are there, the
images (2 s, more when a poster's server is slow) are made in a thread (`insta.images`; the draft says "making" meanwhile) and appear by themselves; until
then nothing can be saved or scheduled. "Completar con un enlace", minutes at times, also goes in a thread and no longer stops the page (`insta_ui._start`).
**One account Meta refuses isn't the whole post** (owner, 2026-12-29: "User not visible" on the New Year's Eve at Porta Caeli: @inkilinodj is private and can't be tagged,
@losbengala can be tagged but not invited): `insta._without_refused` asks for each alone in drafts never published, publishes without them and the notice names them. Meta did name the account, in `error_user_msg`, which we threw away: `_graph` keeps the whole error now.
**Its database never stops the page** (owner, 2026-12-30: "cuando hago click a un enlace es muyyyy lento", thinking it was the images: they take 0.6 s, once). Every 30
minutes it downloaded the published database again, 15 s with the page stopped. Now it looks in a thread, only downloads another one, and uses it from the next click; what this
Mac has just published is copied from its own disk. The schedule shown on a draft is a minute old at most; changes always read GitHub's. The copies in the temporary folder, never deleted (22 GB), go after a day.
**In Grafana** (owner, same day: "géneros que pongo en Instagram, ciudades…"): the product dashboard's row "Recomendados en
Instagram" (`metrics.instagram`, from schedule.json): shows recommended (published or scheduled, each once), by style, province
and town, and posts and stories published per day. What `insta publish` sends at once is added to schedule.json as done
(`_note_done`; the first two, by hand). Tests never touch the release (conftest's `_no_instagram_release`: a publish test
had written to it).

**First carousel** (owner, 2027-01-01: New Year's resolutions, 8 images, https://www.instagram.com/p/DhpiHXSIagw/), made and approved in a local page imitating Instagram. Meta's API takes
it: one `/media` per image (`is_carousel_item`, `alt_text`), then one `CAROUSEL` with its `children`. It can't pin a post to the profile: the owner does it in the app. What the owner
corrected: each joke must be about going to concerts, and short everyday words ("sin publi"); cookies and sign-up don't matter on Instagram.

**Completing with a post we already keep** (owner, 2026-12-30: Sigilo + Sacra, "este concierto no tiene cartel que podamos usar"): the page used the kept post's
picture link, expired on the 7th without a copy of ours. `enrich.read` asks Instagram for such a post again (`_image_gone`), and the kept link is renewed.
**It kept happening** (owner: "¿volverá a pasar esto más adelante?"): 40 pictures (78 shows) had no copy, over half from before 7 December, when copies began; the
rest, shows that came in later and took their poster from an older post, its link dead by then and the post past the API's latest ones (`poster_refetch` can't get
those). The Mac's lane now reads up to 10 such posts a day by their own page (`home.lost_posters`); the run on GitHub copies them that day. That day 39 of the 40 posts were read again (one was deleted). And a
poster on this disk without its row (lost with a later ./pull.sh) was never uploaded: `posters.fetch` writes the row again.

**A poster given by hand stays** (owner, 2026-12-30: completing a show with a link is their way to give it a poster, published on Instagram or not; "sí, que
no cambie"): `hand_posters` keeps the one `enrich.apply` brought, and `db.fix_images`, which picks among a show's Instagram posts, puts it back; it follows the show when two are joined.

A photo sent to the bot too (2027-01-02, XVI Metalmeria Fest: it kept the "save the date" and the photo was lost): when it gives one show, it is that show's
poster (`telegram.process`). And a photo read on GitHub stayed on its runner: the note for the Claude session now carries Telegram's file id, and `telegram pending` downloads it here.

**Posts scheduled without the owner's words** (owner, 2026-12-30: schedules some and writes the text later): their cards in the list have a yellow frame and "Falta tu texto"
(`insta_ui.no_words`, read in the caption itself); a list of them at the top was "ese cartel feo", removed. Only a notice: at its hour the post goes out with the facts alone.

**A correction cut half way** (owner, 2026-12-27: Cremita Jam's new poster was on Instagram, the site kept the old one): the page was closed while
publishing on the 20th and "Publicando…" stayed for a week, the change lost at the next pull. `insta_ui.start_fix` writes the job in site.json and
`resume` does it again when the page opens (retrying while ./pull.sh refuses).

**How our Instagram does** (`ig_stats.py`; owner, 2026-12-24: "géneros, provincias vs nivel de like / interacciones"): Meta's API gives our own
posts' reach, views, likes, comments, shares, saves and which invited accounts accepted, with the permission we had. `insta stats`, a step of the
hourly telegram.yml, reads live stories every hour (Meta drops their figures after 24 h; none when very few saw one) and each post once a
day for 30 days, plus the followers, into insights.json in the `instagram` release. A failed download stops it: saving an empty file over it would lose the
stories. Public, like the boards (owner: "importa?": no): counts only, never who. Grafana's product board has the followers and a row per post or story.
**No comparison by style or province yet**: 6 posts and 20 followers that day, and reach seemed to follow the collaborators who accepted (1,095 with
several, 14 with none). At ~30 posts: by reach and shares per post, never totals.

**Guía del Rock** (`guide.py`; owner, 2026-12-06, "muy buena idea"): Córdoba Rock's directories of
123 rock/metal associations (peñas, cultural associations, motoclubs) and 211 venues, read with code
(no Claude) every 30 days: name, type, town, province, Instagram, website. `sync` step 6 makes them
orgs (origin `guide`, drawn as listings); associations get fit 2 (`class_src='guide'`) until their
Instagram or events classify them; venues are classified like any other. Their Instagram handles go
to pending accounts at priority 3. Its podcasts/radio directory (`/medios/`) isn't read: they don't
announce concerts. Facts only (see its legal notice above).

**Events: one show, several sources** (`db.same_show`, 2026-11-30, owner spotted 'Mea Culpa + Lluvia'
twice): same date, same venue once the city/province is removed ('Rocknrolla' ↔ 'Rocknrollagranada')
or one name starting the other, and the title/artists share a word that isn't the venue's name
('Fuet!' and 'HERDOIL' the same night at Sala Totem stay apart). Two conciertos.club listings are
never joined (tablaos). `build` re-checks upcoming events (`dedupe_events`): 19 joined on the first run.
Also the same headliner in the same town on the same day, whatever the venue (`same_bill_in_town`;
owner, 2026-12-02, saw 'Bloodhunter + Death & Legacy' twice: the show moved from Sala Nazca to Sala
Uni and Hellpress kept the old room; venue spellings like 'Olímpic Arena' ↔ 'Pabellón Olímpico' too).
47 joined on that run. Candlelight series (headliner "Candlelight" everywhere) are conciertos.club-only,
so the cc rule keeps them apart.

**Same bill, same festival** (owner, 2026-12-07: "lo que más me preocupa… la calidad de los datos, veo
mucho duplicado"; Estado Metal Fest in Granada shown 3 times: the festival's name at Sala Riff from
conciertos.club, 'Eshtadur + King Band' with the festival as venue, 'Los Cuervos + Fabulae Dramatis' with no
venue, and the full bill at Sala Riff). `db.same_lineup`: same day and province, a performer in common
(spaces, accents, æ ignored; 'Potato' ↔ 'Potatobanda') — one is enough when a venue is missing, is a
festival's name or is the same; two at different named venues (a listing with the wrong room or town); one
band alone at two named places stays two shows. `db.same_festival`: one festival name starts the other once
years/'fest'/'vol.' go ('Bad Enemies Part II' ↔ 'Bad Enemies Fest 2027', 'Z! Live 2027' ↔ 'Z! Live Rock
Fest 2027 (K-ØS)'). A festival listed only by its name is name-less (joins its venue's show if styles and
times agree). Candlelight/The Jazz Room are never a shared performer. Then (owner, 2026-12-08: 'Les Testarudes'
at D8 Sorkuntza Faktoria and 'Testarudes' at 'D8 Sorkunza', Bilbao, the same night): performers compare without a
leading article (`db._pkey`); a bill given as one artist ('A + B', 144 stored) is split (`split_bill`, on insert
and by `dedupe_events`); venues also match spelt otherwise or as a room of another (`_near_venue`: 'Func Club' ↔
'Fun Club', 'La Cinc de Apolo' ↔ 'Apolo'); and a show in two provinces the same day is one when the towns match
('Castelló' ↔ 'Castelló de la Plana', a wrong province from Claude), the whole smaller bill (2+ bands) is shared,
or the venue's name is the same. One band alone in two towns, or festivals sharing a few bands, stay apart.
24 joined that day. Later that day (owner: 'Cinefórum: Mr. Wain' three times at La Nave, Málaga): a social
centre's prefix (CSC, CSA, CSO, Ateneo, Espacio…) isn't part of the venue's name (`db.SOCIAL`), and at one venue two
titles where one, spaces aside, starts the other ('Cine Fórum' ↔ 'Cineforum: «Mr. Wain»') are one show if styles
and times agree. 4 joined. A joined show keeps every band either
side named (handles like 'muyfragilxd' only when no name; spellings 'Cuelgue'/'Quelgue' once; the venue's
name never), the festival's name as prefix, and a venue if it had none (`_fuller_bill`). `dedupe_events`
repeats its pass while something joins and now includes shows without a venue. First run: 78 joined of
3,845 upcoming shown shows.

**A festival's confirmations are one show** (owner, 2026-12-27: Rock Am Sherry, Jerez, was six: "cuando en las publicaciones diga cosas tipo «segunda
confirmación» no suele ser un evento suelto"): a post per band on the venue's grid, only the first naming the festival; the others have its hashtag and are
signed by it, in decorated letters (🅼🅴🆃🅰🅻). `events.RULES` says a confirmation is the festival ('Rock Am Sherry Metal Fest: Killdozer'); captions and alt texts go
to Claude in plain letters (`db.plain_letters`); and `db.same_signed_night` joins acts of one day and venue whose posts the same festival, or the night one of them is
named after, signs (never a venue or promoter). The duplicates' judge had said "two shows" of all: it doesn't see who signs; those verdicts were deleted. It joined 3 more nights.

**A project isn't the whole house** (owner, 2026-12-30: searching "diversessions", inclusive evenings in L'Hospitalet, gave 21 shows of others). Its bio links
casadelamusica.cat, the site of all the Cases de la Música, which became its own. That site belongs to an entry of the network's now ('Cases de la Música', fit 1, not
in the directory); same with Joventuts Musicals de Lleida (Spain's agenda, 31 shows) and oleoSónica (eventick.es, a ticket shop, now in `orgs.SOCIAL`).
`review._others_sites` makes the next one a doubt: an organiser's site with another name and shows at 3+ places. And an organiser named on a page that lists
more than 3 different shows isn't given them all (`orgs._agenda_pages`: Neon Collective had Teatro Carrión's 39), unless the page is its cycle's. 'Diversessions Vol.37' is Diversessions'.

**A festival's edition number** (owner, 2026-12-26: Skulls of Metal, Begíjar, twice: '25° Skulls of Metal: Leize' and 'Skulls of Metal XXV: Neurosis').
`db.EDITION` leaves ordinals and Roman numerals out of a festival's name, and two numbered names count as a festival without the word 'fest'.

**A festival not called "fest"** (owner, 2027-01-02, from Google's figures: "busca festis repes y arregla"): Valparock was four shows, one per band, each in its own page; Festivalino, Viña Rock,
Leyendas del Rock, Low, Santander Music two or more a day. `db.same_named_festival`: same day and town and the very same name (no article, year nor edition), one without a place of its own; or a band whose venue
is the festival's name ('Trastienda RC' at 'Viña Rock') beside its whole bill, never one act of a cycle around town (Inverfest). 14 more by hand (Bonus Track Montmeló is PintorRock's); 60 joined. Rozalén was on
Sagato Rock's bill for sending a video. And 'A.S.M.' is a name, not a handle: an account has no capitals (`_fuller_bill`).

**A joined show's page leads to the one left** (owner, same day, Bing: "you have not notified IndexNow about new dead links", O Pepotazo's page, the second most shown in Google that week): until then the
page of a show joined to another, or moved to another day, became a 404: 489 in December. `db.note_move` keeps where each went (table `moved`), `pages.moved` writes a page there that leads to it, and
IndexNow is told once of pages gone or moved (`gone` in pages-seen.json). 380-odd of December's were recovered from the backups.

**Committee is Sala Moon** (owner, 2026-12-27, on Muchachito Bombo Infierno in Valencia): Salamandra's website gives each concert at Sala Moon as
"Committee", the nightclub of the same building; the ticket shops of the four we had say Moon. `db.VENUE_ALIAS`, on insert and each build: a room that one
site calls by another place's name goes there. "Hacemos caso a la sala" is for hours and dates; a band's poster and the ticket shop agreeing on the room win.

**A festival with its town in one name only** (owner, 2026-12-26: TesayRo Málaga Metal Fest twice on 30 January): 'Tesayrometalfest: Discerptus + …'
at Eddy's Factory and 'TesayRo Málaga Metal Fest' from a post without bands or venue. `db.same_festival` compares the two names again without the town and
province; then they must be the same whole name, of 8+ letters ('Málaga Metal Fest' alone is any metal festival).

**Names of short words** (owner, 2026-12-10): 'Jon Doe' (conciertos.club) and 'John Doe' (Córdoba Rock) at La
Lolaina the same night stayed two: one letter apart, styles disagreeing. Now one whole title close to the other
(≥ 0.85 similar) at the same venue is one show if the times agree. And a name with no word of 4+ letters
('Jon Doe', 'M.I.N.D.S.') counts as a name (`db._words`), not as name-less: M.I.N.D.S. (17:00) had joined
Pyramid Collective's DJ session at Planta Baja the same night and given it its poster. Split by hand.
Then (owner, 2026-12-11: 'DJ Ruidosa' from Lemon Rock's site and 'Ruidos S.A. (DJ set)' from its Instagram, both 23:45):
a performer spelt otherwise (≥ 0.85 similar: 'ruidosa' ↔ 'ruidossa') at the same venue and the very same time, both
given, is one show. Only that pair in the agenda then. Same day (owner): 'Taberna JJ' (its Instagram) and 'JJ Taberna' (its
site, conciertos.club) weren't one venue; now a venue's same words in another order are (`_venue_bag`): Radio Crooner,
María Romero, Cremita joined. And 'Ciclo de Flamenco' (no bands) = 'Navidad Flamenca', both 17:00: a show without
performers joins one at the same venue (same words) at the very same time with a style and a title stem in common
(`_stems`, 6 letters: 'flamenco' = 'flamenca'); without the stem, two club nights at Apolo at midnight joined.

**A cycle's page without names** (owner, 2026-12-14: Taberna JJ's 'NaviJaZZ JJ', its cycle's page read again with no
bands, beside 'Le Gatto Swing Band' and three more the same nights): a show without performers joins one at the same venue
with a style in common, at the same time or one without a time, when every word of its title (6+ letters, venue and
common words aside) is in the other's title or description ('Ciclo NAVIJAZZ'). Only those 4 pairs in the agenda.
Same day (owner: Amparo Sánchez y Mane Ferret, Navidad Flamenca twice): union25 writes the venue 'Taberna J&J', read as
'j j' ≠ 'jj'; letters joined by '&' are one word now (`_venue_bag`). And a cycle's name given as the show's one performer
('Navidad Flamenca', union25's 'XI Ciclo Flamenco: Silvia de Lolo') counts as no performer for the same-time cycle rule.
7 joined; the joined flamenco titles and union25's later times (21:30 vs the venue's 20:30) fixed by hand.

**The event's name is not a performer** (owner, 2026-12-11: 'Pull Up Crew' at Inferno, Jaén, the night's name, was
shown as a band beside its line-up Looeegee, Arrítmico, O-Live). The extraction rules (`events.RULES`) now say the
night's, cycle's, festival's or presenting crew's name goes in the title ('Pull Up Crew: Looeegee + …'), not in artists;
checked on that post. Names like that can't be told from a band by code ('Corner Soul Crew' plays). `db.event_name` (on
insert and in `dedupe_events`) catches the plain ones: a performer 'Noche Punk: Alberta, Recreo' (union25's headline,
cc's) is the name plus its bill; 'Noche …', '… Party', '… Weekend', '… Fiesta Presentación', 'Jam Session' go when
other performers are named; 'DJ Mata' = 'Mata'. 'Wicked: El Musical' or 'The Night Flight Orchestra' stay. 26 fixed.

**A band's name for its own style is not a band** (owner, 2026-12-24: 'Shallow Waters + Hortzak + Basktard Rock': "es el género q ellos
usan"; the post said "un setlist digno de su desgarrador Basktard Rock"): said in `events.RULES`.

**A festival of two days on one line** (owner, 2026-12-27: El Gorrino de San Antón, Villamalea): Córdoba Rock's list gives '15–16 Ene' and some bands of both days; stored
as one show with Saturday's bill on Friday. Split by hand from its ticket shop, whose picture is the festival's poster (Córdoba Rock's copy isn't taken, even when the owner points at it).
Its Instagram link was Loncha Velasco's tour, taken before posts had to name the place (`names_place`): the only one of those left.

**A post without a caption is its poster** (2026-12-24, on Camelbleu + Desorden at The Hall, Málaga, whose account posts only posters): of 620 such
posts by our organisers in 45 days, 270 were never looked at, since Claude has to ask for a poster and there is nothing to make it ask.
`events._ask_posts` now always sends them to the poster reading.

**A dated announcement that gave no show** (owner, 2026-12-28: Trespa & Roll, Trespaderne; its post said "8 bandazas… el sábado 8 de mayo" and the poster had the bill; Claude
answered nothing and nobody looked again). `events._missed_bill`: an organiser's post with a day that speaks of its bill, or a festival's with a day and next year, whose text gave no show or no
band, has its poster read. ~7 posts a day. The 74 stored ones of organisers without any upcoming show were read again: Sabika, Vértigo Rock, Beach Beer & Chaos, Moradillos' bill…, and
Sadness' move from Wurlitzer to El Sol. Trespa & Roll and Tresparock (July) are two festivals of one association, Trespa Joven.

**A name like a sentence, a date without a place** (owner, 2026-12-29: "No es «escaleras» es «construimos escaleras»"; Pablo García Valles in Motril on
28 and 30 January, when the website's row for the 28th is empty): both said in `events.RULES`. The empty row had taken the place of the one after it.

**A jam is an event, not a band** (owner, 2026-12-20: "Cremita Jam no es un grupo, es un evento recurrente en Granada"; Mini
Jam, Salsa Jam, Jam Funk had band pages): a performer with the word 'jam' on its own (`db.is_jam`; not Pearl Jam, The Jam or
'… Jam Trio') is the event's name beside others and no performer alone, and gets no band page. 'Afrojam'-like names stay.

**A festival's full title as its one artist** (owner, 2026-12-12: Buio Omega Fest twice at Sala Riff, 23 Jan 2027):
union25 gave 'Buio Omega Fest: A Night of Gore' as both title and artist, and the name-less check (`db._words`)
only compared the artist with the title before ':'. Now either counts; it joined Gruesome Stuff Relish's bill.

**A promoter's handle among the bands'** (owner, 2027-01-01: Oarsomusika, Errenteria, shown as the headliner of its own Punk/Oi! Jaialdia): a news account's post
listed it beside the three bands without saying who was who, and nobody had read its account. It is a seed now. No rule by code: of 17 upcoming bills with a promoter's name, nearly
all are sound systems or bands that do play. The day was on its poster (the post's "larunbatan" was the slip): for a doubt about a date, read the organiser's own post first.
'Niessen aretoa' is Niessen Kulturgunea (`db.VENUE_ALIAS`).

**A band twice in one bill** (owner, 2026-12-23: 'Los Loncha + Bihotza + Loncha Velasco', 4 dates): the short form had an article, so the full
name didn't replace it when sources joined. `_fuller_bill` compares without the article, and `db.named_twice` (each build) leaves the whole name
when a bill has both ('Merino + Sandra Merino', 'Scila + Sons of Aguirre & Scila'); 'Ruido' and 'Ruido Blanco' may be two bands.

**A band's collab post names only the others** (owner, 2026-12-12: 'Razorbleed + Ekuasym', Planta Baja, 14 Feb
2027, lacked Terminal Violence and Radity). Terminal Violence's post, a collab on Napalm in the Morning's grid,
said "tenemos una cita… junto a @_razorbleed_ y @ekuasym"; only its alt text said "Photo by TERMINAL VIOLENCE
THRASH". `events.RULES` now says the collab author of a first-person post plays and is the headliner (Haiku
ignored a general wording; it took it with that very example). Radity (same tour) was added by hand.

**An April Fools' show** (2027-01-01, seen while giving shows their town): Festival Hivernacle "announced" Radiohead on 28 December with #SantsInnocents, and it was on our bill. Said in `events.RULES`.

**A band's own post that doesn't name it** (owner, 2026-12-26: 'Mercy' at Sala Spectrum, Murcia, beside Yo Diablo's show the same night): the post, a collab on the
room's grid, was Yo Diablo's ("Photo by Yo Diablo") and said "volvemos a MERCY a darlo absolutamente todo". Said in `events.RULES`; joined by hand.

**Who presents a night isn't its band** (owner, 2026-12-27: 'Martell Rovellat' at Factoria de So, Mallorca, a promoter's night whose four bands
were only on the poster). Said in `events.RULES`, and when a post's show has one performer whose name is a promoter or collective we follow, its poster
is read (`events._only_organiser`); the poster's bill replaces it. Some "promoters" are bands (Lotura): the poster just says the same.

Same day: the draft on the local page kept the promoter as the band after the correction. The page takes a new copy of the database once this Mac has
published, says so when the show's record changed after the draft, and the image's bill follows the record unless written by hand (`bill` in meta.json).
And who a title names before the colon ('X presenta: …', 'Bloody Fest: …') is the show's organiser when it is a promoter, collective or festival of that
province (`orgs.TITLE_ORG`): 78 upcoming shows had no link to theirs.

**A tour list's place starting with "+"** (owner, 2026-12-12): Hamlet's tour post listed "03 ABR | HUÉTOR-TÁJAR,
GRANADA | +ESPÁRRAGO" (the festival +Espárrago); Claude made it 'Hamlet + Espárrago', a support act, likely nudged
by the rule on bills starting with "+". `events.RULES` now says the last column of such a list is the place. Fixed by hand.

**Not tried again: a shared post joins a show without performers** (owner, 2026-12-12: Rockampeños at Inferno, Jaén,
also stored as 'Concierto de rock de cierre de año' from the same post). Joining any no-performer show that shares an
Instagram post at the same venue and day joined 15 wrong pairs: weekly agenda posts (Teatre Balmes, Sabadell's
theatres) announce theatre and children's shows, which have no performers. Reverted; that one was joined by hand.
Same day: 'JJ Taberna' (conciertos.club, @tabernajj) and 'Taberna JJ' (Guía del Rock) joined with `merge --only`
(the batch `merge` also proposed Palau Sant Jordi ← Sant Jordi Club and El Tren ← Al-Andalus Dub Culture: wrong).

**A show without names joins another only if styles and times agree** (owner, 2026-12-06: Saratoga at
El Tren showed "Fiesta techno y acid…"): an Instagram post of a techno night the same day, extracted with
only "SSF" as title (no usable words), matched Saratoga on the venue alone, and its Instagram
description replaced Saratoga's. `same_show` still joins name-less events on the venue, but not when
both have styles that don't overlap or times more than 90 min apart. Fixed by hand (source moved to
"SSF: Circus Family v3"); a scan found no other such merge. Another one surfaced the same day (owner: Avulsed at El Tren showed
an afro party's poster): @salatren's "The Train Is Back" post had joined Avulsed before the rule; moved
to "Afrobeatz Party" by hand. **`db.fix_images`** (run by `build`): a show's image whose post doesn't
name the show (a monthly agenda post, a post joined by mistake) gives way to the image of one of its
Instagram posts that does; 30 changed on the first run.

**A festival's bill given by its accounts** (owner, 2026-12-17: Palante Fest, Jerez, shown as 'Parquesvr' and, apart, 'Maddening
Flames'): its line-up posts name the bands as '@maddeningflames @zeroazucarband…', and `_fuller_bill` left handles out as soon as
the other side had a name, so seven bands were lost. Now a longer list that contains every band of the shorter one is the bill,
handles included. A band's full name replaces its short form when sources join (owner, 2026-12-21: Loncha Velasco's tour
post said "los Loncha", and The Metal Family's 'Loncha Velasco' had joined each date without renaming it; 8 dates fixed). And a band announced alone by the festival's own account, at the festival's venue that day, is the festival
(`db.same_fest_account`). Only Palante Fest had lost its bill that way. And the other way round (owner, 2026-12-20: 'grizzlygreasy + capitanentresijos + varonaspower' at Fun
House, though its website and conciertos.club named Greasy & Grizzly, Capitán Entresijos, Varonas): a bill as long but with more
names than handles now replaces the handles. One of its posts, and its picture, also
showed on Luz Casal's show in Pamplona (the post jokes about her, same day): `posters_from_posts` took any post naming the headliner
and the date from an account without a known province; now such a post must name the show's town, province or venue.

**A show without a town** (owner, 2026-12-10: 'Calle Andrés Pérez, 8', Málaga, had no town on its page): `site.fill_places`
takes the town and province of other shows at the same venue (the most common, if one wins), else the announcing
account's.

**A province and no town** (owner, 2027-01-01: Kamikaze Helmets' Instagram image said only "Sala Fundición", not Logroño): a venue's own website seldom names its town, and `fill_places`
looked only at shows without a province; 330 upcoming ones had just the province. `site.fill_towns` (each build) takes the town of the venue's other shows in that province, else its entry's;
15 left. A draft whose place was the venue alone takes the town when it is made again (`insta.draft`); one written by hand stays.
The 15 were settled by hand (Ca Beleño is in Colloto, Festival Observa in Sabadell, Hivernacle in Vilafranca; Depedro's Les Nits de Sant Carles is in Palma, the owner said on 2027-01-02). From then on
(owner, same day: "avísame al telegram cuando entre un concierto sin ciudad y te lo corrijo ahí como una duda más") `review.town_doubts`, in the step `revisión`, makes each a doubt, once per
venue: the daily session looks for it and asks the owner only what it can't find.

**Tour posts that list only the support acts** (owner, 2026-12-05: "Kids of Rage + Acid Snot" was
missing a band): @hfmncrew (a booking agency, not a band) posted "2027 Tour Dates" as lines like
"16/01/2027 || BADALONA @ DOSROMBOS + KIDS OF RAGE + ACID SNOT"; the headliner, Ignite, was only on
the poster. The 8 dates were saved with the supports alone and didn't join the "Ignite" listings of
conciertos.club/press (no shared word), so each date was there twice. The extraction rules now say a
bill starting with "+" lacks its headliner: name it, or send the post to needs_poster. Fixed by hand.

**Claude**
- `claude -p` with `--tools ""` (text), only `Read` limited to `data/img` (posters) or only `WebSearch`
  (handle lookup by name), a JSON schema,
  no session persistence. Captions are untrusted input; the system prompt says so.
- **`claude -p` runs from a folder outside the repo** (`llm.NEUTRAL_DIR`, in the temp dir): run from
  the repo, every call loaded this CLAUDE.md (32 KB). Measured 2026-12-05: a trivial call took 15,000
  input tokens from the repo and 2,200 from outside (~7× less on every call's fixed part). Poster paths
  are absolute, so Read still works. Calls use the owner's subscription quota (no extra money), shared
  with their own Claude Code use, so fewer tokens per call matters.
- **Token log** (`data/llm_usage.jsonl`, `llm._log_usage`): every call's task (calling module.function)
  and tokens; `status` shows today's by task. To decide with data what to move from Claude to code.
- **Structured data first on websites** (`structured.py`; owner, 2026-12-05: "¿no podríamos tener un
  scraper en código?"): before Claude picks links and reads pages, `venues.crawl` looks on the agenda
  page for schema.org Event JSON-LD or a linked iCal feed; if found, dates/times/titles/links are read
  with code and only new items go to Claude in batches of 40 short items (performers, styles, fit,
  description, organisers named). 15 of 85 read sites had it (Fundición, El Gran Café, Kuivi,
  Wurlitzer, El Tren, Lemon Rock…). Some publish dates without times (El Tren): those shows come
  without time. Instagram, classification and web lookups stay with Claude (free text, judgement,
  a search engine).
- Haiku for everything for now (cheap on the subscription quota). Posters are read only when the
  caption lacks the date/venue (`needs_poster`).

**Telegram inbox** (`telegram.py`; owner, 2026-12-11: "subirte adiciones cuando no estoy delante del PC", free,
almost no Claude, simple; "que solo funcione con mi cuenta de Telegram"). A private bot; the owner shares shows,
posters, links, handles, websites in plain Spanish. No server: an hourly launchd job (`telegram poll`, no Claude)
stores the owner's messages (Telegram keeps them 24 h) and answers "recibido"; the daily run's first step
(`telegram process`) reads them in one Claude call (posters through Read of data/img), adds shows (source `aviso`,
or the linked page when robots.txt lets us read it), seeds Instagram handles, adds websites to `venue_sites`
(auto, robots.txt checked) and replies with what it did. Only the Telegram user id paired by a one-time code in
`telegram setup` (run by the owner in a terminal: the token is typed there, never seen by Claude, kept in
`data/telegram/config.json`, 0600) in a private chat; others, groups and channels are dropped unread and unanswered.
Message text is untrusted data for Claude (forwards are other people's). `publish.sh` then waits for GitHub's deploy (`gh run watch`) and sends the owner a notice (owner, 2026-12-12: "cuando
el GitHub action haya terminado"): upcoming shows on the site, or the failed run's link. Manual publishes notify too.
**Instagram posts shared with the bot** (owner, 2026-12-24: "prepara el bot para q yo le pueda compartir publicaciones de instagram"):
GitHub can't open a post (login page), so the Mac's hourly launchd job, which did nothing since the 18th, reads the posts linked in the waiting
messages (`telegram.read_shared`: one public page each, no account, usual pace) and uploads them encrypted (`post-*`); the daily run
adds their shows and organisers with `feed.py`'s rules (only Spain) and answers each message. A post not read yet waits, up to 7 days (the owner is
told once), then goes to Claude. A link with words beside it is also read as a message, the post's text with it.
A link in our own question isn't one the owner shares (`telegram._own`; 2026-12-31: their answer about Coro do Beco, "domingo 17", had its post read
again and the show added a second time, on the 16th): only their own words are searched for posts, pages and accounts; Claude still reads the question.
**An answer to each message** (owner, 2026-12-13: "para que yo me entere cuando mis sugerencias llegan a la app"): `process` replies to every message it read, quoting it, with what it did (new show with its page's link, already known, past, hidden as a tribute; account followed; website read or why not; place added; noted for a session; not understood), and says it goes live with the next publish, whose notice follows. **Places named without a handle or address** (owner, 2026-12-13: "Mete en la guía salas de Úbeda: la tetería y el Café 31" went to the notes, and the owner had to ask again: "¿de qué sirve que te lo diga por telegram?"): a `places` action puts each in the directory at once (fit 2, `class_src='owner'`, like a seed) and looks up its Instagram and website with one WebSearch each (`telegram._add_place`); what isn't found, `find_sites` keeps looking for. Facebook links are no use: reading other Pages needs Meta's 'Page Public Content Access' (App Review and a verified business), not our Instagram token.
Notes only for what needs a person (owner, 2026-12-14: every reply carried "📝 Esto no lo puedo hacer solo…" describing a handle just followed; Haiku wrote a note per message). The prompt now says notes are only corrections, removals or website changes, and past shows are returned as events (the reply says "ya pasó").
**What the bot can't do goes to Claude Code** (owner, 2026-12-15: "no me sirve de nada un bot que me diga que no
puede… solo quiero tener una interfaz con la que comunicarme contigo"): notes (corrections, duplicates, removals,
questions) and messages it didn't understand go to `data/telegram/para-claude.jsonl` with the message's id, and the
bot answers "📨 Se lo paso a Claude". A scheduled Claude Code task in the desktop app (`telegram-claude`, daily
10:00, while the app is open) reads `python -m agenda telegram pending`, does each one like a session would
(tests, commit, push, publish) and replies on Telegram with `python -m agenda telegram answer --id N --text …`,
which drops it from the queue. `notas.md` stays as a log. In a normal session, check `telegram pending` too.

**Read within the hour** (owner, 2026-12-31: "desde q te mando el mensaje a telegram hasta q me haces caso pueden pasar 24horas"; every 10 minutes was offered, an hour
is enough): only the daily run read the messages. Now telegram.yml, after its hourly poll, asks `telegram.ready`; if some can be read, its job `read` runs `process`, publishes and
answers (no Claude when there is nothing). Not while daily-run is on (05:30–10:00, the owner asleep): the "recibido" says so. Same `writer` group. **Against writing over each
other**: ./pull.sh leaves `editing.txt` in the `data` release and waits for a reading under way; `ready` leaves the messages for later while it is there (an hour at most), and ./publish.sh takes it
away. If the publish fails, `telegram requeue` puts the messages back. A shared Instagram post needs the Mac (which starts telegram.yml when it has read one) unless we already keep
that post, or the message names its account ("@salatren" beside the link) and Meta's API gives it among its latest 25 (`_read_without_mac`; owner, same day): the link alone doesn't say whose it is, and personal
accounts and posts signed with others aren't in the API. The task `telegram-claude` (corrections, questions)
runs each hour from 10:20 to 23:20, the review's doubts only in the day's first run. Old poster tars are repacked only on GitHub: this Mac lacks many posters, and they would have gone with them.

**A poster that doesn't say the town** (2026-12-31: Serpiente Negra's, "Sala Plantabaja"): the bot stored two shows without a province and passed the town on as a
note. `process` now runs `site.fill_places` (the town of our other shows at that venue; now also 'Sala X' = 'X', when all of that name are in one town), and the prompt says a missing town isn't a note.

**The owner's messages are private** (owner, 2026-12-23: "los puede ver alguien en el repo no?"): they were. The repo's releases and
artifacts are public, and the published state carried `done.jsonl` and `notas.md` (nothing reads them) while the `telegram` release held the
waiting ones in clear. Now nothing of data/telegram is published, and inbox-*/queue-* files are encrypted (`telegram._box`, Fernet, a key made
from the bot's token, which only the Mac and GitHub's secrets have). **Whatever goes to a release, an artifact or an Actions log is public.**

**Tests** (owner, 2026-12-06: "la web ya va teniendo cierta complejidad"): `tests/`, pytest + Playwright
(headless Chromium, free). A fixture database in a temporary folder (`AGENDA_DATA`, `AGENDA_SITE` in
`config.py`), never the real one. Every behaviour the owner asks for or reports as a bug gets a test
in the same change (`test_web.py` for the page, on desktop and phone). Run them before pushing; in
`daily.yml` code that breaks one isn't published (see **The tests run on GitHub, always**).
Run in parallel (`pytest -n auto`, pytest-xdist; each worker builds its own fixture site) and CI keeps
Chromium in its cache (owner, 2026-12-09: the test job was 60 s of a 2 min code deploy). First run: 107 tests, 17 s; with the one-open-show and duotone fixes reverted, their tests fail. Tests load the real web font (layout depends on it); one checks the phone header without it: on GitHub's Linux runner the wider fallback font made the logo and language button cover the theme button (now the tabs wrap instead).

**Metrics for the owner's Grafana** (`metrics.py`; owner, 2026-12-16: "para que yo pueda trackear las métricas q te pregunto
siempre"). Grafana Cloud's free plan keeps metrics 14 days, so nothing is sent to it: the history is in `data/metrics.db` (one row
per day and figure; apart from agenda.db) and `publish.sh`'s last step (`agenda metrics publish`) uploads it whole as metrics.json
to the `metrics` branch (no common history with main; a commit there deploys nothing), read by Grafana's Infinity data source: no
keys, nothing to expire. The file is public: counts only, never names or error texts. Counted as they happen: Instagram requests
by the API and without account, login walls, WebSearch, minutes per daily step; taken at publish: shows, queue, deploys
(`gh run list`), Claude calls (llm_usage.jsonl), review corrections. Not conciertos.club's coverage (owner,
same day: no longer interested in tracking it; `status` still prints it), and it counts among the websites, not as a source apart (owner). A new show = a row of `events`
by the day it came in (`born`) and what brought it first (`born_by`: ig_api, ig_anon, web, radar, aviso; from `posts.via`, the lane that
first read the post), both written by `upsert_event` (owner, same day: how many shows the API, the reads without an account and the rest
really give). Duplicates joined later go and a corrected venue doesn't count again (until then, keys were compared: 134 counted twice).
Days before 2026-12-16 come from the logs and backups (Instagram's
are estimates). Two dashboards, product and technical (owner, same day), the first with
shows by style and by province, all upcoming (`metrics.spread`) and new on each of the last 7 days (stacked bars, the same
series every day, the others together: `metrics.new_by_day`); punk and hardcore count as one; each also in English (`EN` in the tool; owner, same day). The owner shares
them with everybody as they are, Instagram's requests included; only a Grafana admin can (the token is an Editor), from Share → Share externally. Done that
day; the about page links them in the reader's language and says why: the site updates itself, isn't after money, hides nothing
(owner's idea); it links the repo too. **Licence**: MIT (owner, same day: "me importa poco lo q haga cada uno… siempre q no me
perjudique"; AGPL was offered), for the code only: posters and data come from others. Deleting a dashboard or its sharing changes its public address. They are generated: edit `tools/grafana-dashboard.py` and run it with
`push`, which puts them in the owner's Grafana and checks every panel gets data. Its address and a service account's token (Editor) are
typed by the owner with `setup` and kept in `data/grafana/config.json` (0600), never printed or committed (owner, same day: "no puedo
pasarte un token y tú lo haces?").

**Two lanes at once** (owner, 2026-12-21: "¿no se puede hacer una especie de cola a la que escriban los procesos…?"):
Instagram (personal accounts, refresh, discovery) spends hours waiting for Meta's hourly limit, so the websites and listings
(conciertos.club, radar, webs, their images and tickets, press, union25, Venta Oficial, Guía del Rock) go meanwhile in a
second lane (`__main__.run_lanes`, `live.LANES`), both in the first part on GitHub; extraction and what follows come after
both. Each lane has its own connection; SQLite's lock is the queue: one write at a time, the other waits in line (busy
timeout 30 min, a bound only). Our own queue of writes was weighed: every step reads before it writes (is this show known,
a duplicate…), so it would have meant moving each step's writes into tasks; SQLite already serializes them. What matters is
that a step doesn't keep a write open while it waits on the network: `run_step` commits after each step, `refresh` before
waiting for Meta, and `db.watch` logs "escritura abierta N s" when a lane holds one over a minute — fix the step it names.
Sites found by the network step are read the next day (webs used to come after it). Each step stamps its start and end in
the log (`-> name stamp`, `<- name stamp`) and its progress under its name (`metrics.CURRENT`), so Grafana shows both.

**A daily message that doesn't fit names the scene's shows first** (owner, 2027-01-01: "el bot de Telegram no me ha avisado de lo de acid mother's temple y
Guadalupe plata en granada"). It had: Granada had 22 new shows that day, a message names 12 a province, the soonest, and those two, in April, were in "…y 10 más" behind tablaos and DJ
sessions. Now the 12 are those of highest fit, then the soonest (`follow._section`, `w`), still shown by day; the first message (7 days, the Worker's) keeps the soonest.
Later that day the owner gave their own search, metal, punk and post-punk in four provinces: both shows are rock (one also jazz), so its filter left them out, not the cut of 12.
The change stays for those who follow a whole province. Before explaining a missing notice, decode the follower's search (`follow.decode`).

**Extraction from the first moment** (owner, 2026-12-22: "que empiece desde el primer momento"): the step `extracción` (Claude
reading Instagram's posts; websites were always read and extracted at once) is a third lane, `events.extract_ig(until=…)`: whole
batches of 8 as the posts are stored (a call for one post costs nearly the same as for eight), the rest when the other lanes
end; a batch that fails is tried again then. It saves its 10–20 min, not more: Meta's hourly limit is what makes the run long.
Two lanes now write shows, so `upsert_event` takes the turn to write (BEGIN IMMEDIATE) before looking whether the show exists.
On GitHub the first job now ends with it (`daily --part`, cut at "red").
**Two slips of the first run with lanes** (same day): `prensa` failed whole (a wrong variable name, `listings.crawl` had no
test; now it has), and `imágenes de webs` took 101 min for no image: ventaoficial.es didn't answer GitHub that day and its 64
pages were waited for one by one. `page_images` leaves a site after two silences, looks at a page again only after 14 days, and
never at Venta Oficial's: 51 of its pictures had come in this way, against the owner's rule (facts only); `fix_images` drops them.

**A band's name, not its handle** (`names.py`; owner, 2026-12-22: '@los_putos_oddballs' shown as "Los Putos Oddballs"; it's The
Oddballs: "de nuevo has usado un handle"). Turning a handle into words gives names nobody uses. For bands of upcoming shows known
only by their handle, or only from Instagram, Meta's API is asked once for the account's own name (daily step `estilos`, 60 a
day, soonest first; it shares the hourly limit); another source's spelling of that band wins ('Los Oddballs' → 'The Oddballs').
Not taken when it has nothing of the handle (@carcoma_lfo is 'Pablo Barros', its owner). Personal accounts can't be asked: they
stay as they were. Each build applies it (`names.apply`), also a venue given as its handle ('core.disco' → 'Sala Core').
**Meta's API gives captions without the "@"** ('nuestros amados los_putos_oddballs'), so posts read by it keep no mentions (8 of
18,647 posts): see **Accounts without their @** below.
**A handle that is the name plus "punk" or "oficial"** (owner, 2026-12-23: "el grupo no se llama Doctrinapunk, se llama Doctrina"; the account
calls itself Doctrinapunk too, so asking Meta was no use): `names.without_added` drops what was added (punk, hc, rock, band, oficial, music…) when
another of our shows has the band by its name (shinovaoficial, sidecarsrock, blakemusica); one written like a name also needs to be a handle of
the post and the band to be of that province (Peterpunk isn't Peter). A sound file's ending too ('fiasco.wav' is Fiasco; owner, 2026-12-24). The account was in the directory as a promoter in Parla: a band, taken out.
**A good name isn't changed for the account's other name** (2026-12-28, on 'ragebeat_hc + ingude.hc', which were still in the queue of 60 a day; the owner: "está mal
el nombre del grupo"): asking for 150 more at once turned Marcelo Criminal into 'marcelo garcía' and Elena Setién into 'Setien Elena'. A performer already written
like a name only takes another source's spelling or a part of its own handle; @pablopablo isn't 'Pablo'; names buried in accents or emojis are read clean.
**A handle tidied into a longer name** (owner, 2027-01-01: 'Helen Helen Yeehaw' is Helen Helen; "de nuevo hemos vuelto a asumir (mal) el nombre de un grupo por un handle"):
the account is @helenhelenyeeehaw, with three e's, and the name written with two no longer matched it, so it was never asked. `names.handle_of` finds the post's handle spelt almost
alike; `names.known_start` takes the band of ours (two words or more, 3+ shows) a handle's name begins with, when no other source uses the long one. Over the whole database: 4 shows changed, all right.
**Bands with a personal account** (owner, 2026-12-23: 'Desarrollos Esmeralda' is Esmeralda, "lo podías haber sacado del nombre de la cuenta"): Meta's API
can't read them (78 of the first 230 asked), so the Mac's lane asks their page (`names.personal`, up to 30 of its 150 requests a day, ten kept even on
a full day; answers of kind `name`). And a shorter name from the account wins when ours was only the handle written as words (`names.only_handle`:
Laurine, Esmeralda; not 'Golpe de Gracia' → 'GOLPE').
**That show was over**: posted on 27 November as "mañana sábado 28.12.26" (a slip for 28.11; 28 December is a Monday). The rules
now say a weekday or "mañana" wins over the written date, and `review.weekday_clash` makes it a doubt for the second reading
(618 upcoming shows agreed that day, 20 didn't, most of them another date of the same post).

**Accounts without their @** (`handles.py`; owner, 2026-12-22: "podemos tener un diccionario del español almacenado y marcar como
sospechosas palabras que no sean del diccionario?", e.g. 'salvardonana'). Since 2026-12-12 discovery lived only on bios and the
anonymous lane's posts. An account is a token with a dot, an underscore or digits; or one we know that is no word; any other
that no dictionary has is a suspect: it enters as a mention and `triage` (Claude, with its sentence, as for every pending
account) may call it a "word" (`status` 'word': never fetched nor asked again). Dictionary: `agenda/words/words.txt.gz`, 944,000 words of
Spanish, Catalan, English, Portuguese, French, Italian (wordfreq's lists, CC BY-SA, not MIT) and of our own posts, built by
`tools/build-words.py`. Basque and Galician aren't in it: there a suspect must also be spelt out nearby ('Salvar Doñana'). Measured on
4,491 posts whose real mentions we had: 92% right, ~95% found (58% of mentions have no dot or underscore, so those alone gave 38%).
`agenda handles` applied it once to the last 60 days' posts.

**First-time websites, the scene's first** (owner, 2026-12-22, asking whether we read Sala Palo Palo's): the queue went by province
name, so the ones waiting were always Sevilla, Valencia, Zaragoza (117 of them); now by fit, then the longest in the queue.

**60 first-time websites a day** (owner, 2026-12-23, on kubikvitoria.com: "estoy viendo q nos faltan conciertos"): known since the 7th, it was still in
the queue with 129 others, at 25 a day. The websites' lane runs beside Instagram's, which takes hours longer, so the day isn't longer.

**The run's length was missing since the 19th** (owner, 2026-12-26: "ha dejado de funcionar en grafana"): `metrics.from_logs` looked for a
line only the Mac's log had; on GitHub it starts "== inicio …". The lost days were filled from GitHub's own step times. A figure read from the log must be checked against GitHub's.

**Today's run, live** (`live.py`; owner, 2026-12-17: "métricas en tiempo real de cómo va el proceso de cada día"): the technical
dashboard's first row: the step it is at, how far, when it should end, each step's minutes against its median of 7 days.
`run-daily.sh` starts `agenda live --pid` beside the run; it only reads (the log, metrics.db, agenda.db read-only), so it can't
disturb it, and sends live.json every 5 minutes to the `live` branch, a single commit replaced each time. GitHub serves it up
to 5 minutes old, so "live" is ~10 minutes at worst. Long steps say how far they are with `metrics.progress(done, total)`.
A step added to the daily run goes in `live.STEPS` too (a test checks). **Edit run-daily.sh by replacing the file, not in
place, while it runs**: zsh reads a script as it goes.

**Scheduling and hosting**
- Site: GitHub Pages, repo `MiguelSR/agenda-cultural` (public), **https://agendaunderground.es/** (owner bought
  it 2026-12-05; before: https://miguelsr.js.org/agenda-cultural/, which GitHub now redirects here). The
  custom domain is set in the repo's Pages settings (API `cname`; no CNAME file: the site is deployed by
  the workflow). DNS at the owner's registrar: the four GitHub Pages A/AAAA records on the apex, `www`
  CNAME to `miguelsr.github.io`. `pages.SITE_URL` and the template's canonical/og URLs use it.
- **The daily run is on GitHub** (owner, 2026-12-18: "no quiero depender de mi ordenador… dejemos por ahora solo
  las de instagram no profesionales"). `daily-run.yml`: 05:30 in Madrid, two jobs (GitHub gives a job 6 h, the run
  takes 6-8; `daily --part 1|2`, cut at "red" (until 2026-12-22 at "extracción"), the database and the log passed as an artifact), concurrency
  group `writer`. Claude runs with the owner's subscription (`CLAUDE_CODE_OAUTH_TOKEN` from `claude setup-token`,
  the official way for GitHub Actions; the owner had refused it on 2026-11-30 when there was no hurry). Meta's API
  token and the inbox bot's config are secrets too (`IGAPI_CONFIG`, `TELEGRAM_CONFIG`), written as the files the
  code reads; the owner uploads all three with `python -m agenda nube` (`igapi setup` and `telegram setup` upload
  theirs again), never seen by Claude. On GitHub `AGENDA_NO_ANON=1`: the anonymous page is never asked; what the
  API can't read is `ig.Elsewhere`, recorded as `pro=0`. **The Mac's lane** (`home.py`, `run-daily.sh` by launchd):
  reads a copy of the published database, asks the anonymous page for personal accounts due (as `refresh`) and
  personal pending ones (discovery), ≤150 a day, and uploads the answers as small files to the `home` release; the
  next run on GitHub stores them first ("cuentas personales") and deletes them. The Mac writes no database; when
  it's off, those accounts wait. Its figures (accounts due and read, requests, login walls, minutes) go up as a `stats-*` file and
  into metrics.db under the day they were read: Grafana's technical board, "Instagram: cuentas personales" (owner: "quiero
  seguir monitorizándolo"; the boards are public, so personal vs professional accounts, never "el Mac"). **The inbox bot** is polled hourly by `telegram.yml` and only there (2026-12-21: the Mac's launchd poll, unable to ask gh on
waking up, polled at :07 too and Telegram answered 409 to one of them: the failed "poll" runs; a 409 now waits for the next hour); messages, notes for Claude
  (queue-*) and Claude's answers (answered-*) travel as files of the `telegram` release; the Mac's launchd poll
  does nothing now. **Changing data by hand** (a session, the `telegram-claude` task): `./pull.sh`, change,
  `./publish.sh`, which refuses while daily-run is in progress or when the published copy changed since the pull. `./pull.sh` refuses too
  (2026-12-22: the Telegram task pulled over a session's corrections) while another process has the database open or when it
  changed in the last hour and wasn't published; `--force` to pull anyway.
  The state release now carries metrics.db, llm_usage.jsonl and a broken API token's mark (`igapi.BROKEN`, keyed by
  the token's fingerprint, so a new secret works at once) besides the database.
- **GitHub's schedule isn't a clock** (2026-12-19: no daily run at 05:30 and no 9:00 send; daily.yml's 04:17 cron had come at
  10:37, 15:27, 00:27 on other days, and telegram.yml's hourly one three times in 14 hours). The bot's Worker has Cloudflare
  cron triggers (`bot/wrangler.toml`, `worker.js` `CRONS`, UTC) that start daily-run, follow and telegram through
  `workflow_dispatch`, with a fine-grained token that can only start this repo's workflows (`GH_DISPATCH`, typed by the owner
  with `python -m agenda reloj`, straight to the Worker's secrets). GitHub's own crons stay as a late fallback: daily-run's
  first job (`today`) skips the run when the published database already ran that day (`runs.daily`; `force` to run again);
  a second send or poll does nothing. Grafana's live row now gives the day of its figure ("Datos del 18/12 12:01").
- **Tokens that expire** (`tokens.py`; owner, 2026-12-19: "que el admin de telegram me mande avisos cuando un token esté por
  caducar (<1 semana)"): each day, before the run on GitHub, `agenda tokens` tells the owner on the inbox bot, from a week
  before, which one and the command that renews it. None is read: the clock's GitHub token (a year) by the expiry GitHub
  sends on each of the Worker's starts (D1 `meta`, `/stats` `clock`); Meta's page token never expires but its access to data
  does, 90 days after `igapi setup` (debug_token's `data_access_expires_at`: 2027-03-16 on that day); Claude's (`setup-token`,
  a year) by the variable `CLAUDE_TOKEN_SET` that `nube` writes (2026-12-18). Telegram's and Grafana's don't expire.
- Before 2026-12-18 (history): **Instagram refuses GitHub's runners** (probe 2026-11-27: anonymous profile page → login required).
  So the Mac does Instagram + Claude + radar + conciertos.club (`run-daily.sh`, launchd plist in
  `launchd/`), then `publish.sh` uploads `data/agenda.db` to the `data` release and triggers
  `daily.yml`. Consequence: Claude runs with the owner's local session; **no Claude token in GitHub**
  (the owner asked why GitHub would need it — it doesn't with this split).
- `daily.yml` also runs on a cron so the site keeps updating when the Mac is off: it restores the DB,
  refreshes conciertos.club (`python -m agenda cloud`), builds and deploys. It never uploads the DB,
  so it can't overwrite a newer one from the Mac. `cloud` skips conciertos.club (52 pages, 5 s apart, ~6 min)
  when the restored DB had a full refresh in the last 12 h (`runs` table, written by `cc.update`):
  deploys after `publish.sh` or a code change don't re-read it; the 04:17 cron, before the Mac's
  05:30 run, still does (owner asked why every deploy took 6 min, 2026-11-30).
- **A deploy without its database** (2026-12-27: "no such table: orgs"): publish.sh replaces the file in the release, for some seconds it isn't there,
  and a push at that moment (the Instagram page was publishing too) built from nothing. daily.yml now asks for it again for two minutes and stops there if it can't.
- **Triggers**: the 04:17 cron; `workflow_dispatch` from `publish.sh` (GitHub shows it as "Manually run
  by MiguelSR": the script uses the owner's `gh` session); and a push to main touching `agenda/`,
  `site/`, `requirements.txt` or the workflow (owner, 2026-12-05: until then a code change deployed
  nothing until the next publish). Docs-only commits don't deploy. `concurrency: pages` cancels an
  older run when a newer one starts; both build from the same released DB. A push never re-reads
  conciertos.club (`cloud --no-cc`; owner, 2026-12-09: until then it did when the DB's read was over 24 h old, so
  every push took 6+ min while the Mac's run of the day hadn't published). Pushes take ~2 min.
- **The tests run on GitHub, always** (owner, 2026-12-27: "y esas pruebas no las tenemos en github tb?"; then "porque no los hacemos solo en ese paso de CI/CD siempre y nos
  quitamos la complejidad esa"). Every run of `daily.yml` passes them beside the build, which takes longer; if one fails, nothing is published. Until then only pushes did, and a publish
  right after a push cancelled them and went out untested. A tag with the last version that passed, used by every workflow, was built and removed the same day: too much for what it
  gave. So: **on the Mac run them all before each push** (20 s; owner: "ahorrarnos viajes de ida y vuelta a github"), and **look at GitHub's result after each push and fix a failure at once**: daily-run, telegram and follow take main as it is.
  Same day: one test (`asked.monthly`) really read GoatCounter's page day by day, 73 of the suite's 77 s (look with `--durations=10`); and `orgs.sync` went from 78 to 9 s with
  the same result (`orgs._names`, remembered until a name or channel changes), so GitHub's build does it (`cloud`) and a change by hand needs none before `./publish.sh`.
- **Publishing in less time** (owner, 2026-12-24: "5 mins se me hacen demasiados"). Measured: ~35 s on the Mac, 90–100 s building on GitHub (54–67 s of them the
  build), ~35 s deploying, and ~60 s of waiting (IndexNow's job, a check every 30 s) before the owner was told. Over half of a build was `dedupe_events` making the same names
  plain again: `db._key`, `_pkey`, `_plain`, `_bill_keys` and `cc.norm` remember them (the same 74 pairs of 10,910 shows, in half the time). The database is uploaded
  once, after the posters; IndexNow is a job of its own (`ping`) and `publish.sh` only waits for `deploy`. And a publish over 12 h after the day's reading read conciertos.club again, 52 pages, ~5 min more: now
  only the cron does (`--no-cc` otherwise); the daily run's reading comes in the database.
- **Backups and a publish check** (owner, 2026-12-07: "si por error te cargases la base de datos…"). The
  `data` release holds only the latest copy and the daily run publishes by itself, so a broken database
  would have replaced the only good one. Now `backup.sh` (run by `run-daily.sh` before the run) keeps a
  dated gzip of the database in `data/backups/` and as an asset of the `backups` release on GitHub, 14
  days each (the repo is public, but so is the `data` release already). `publish.sh` first runs
  `agenda check --against` the published copy: SQLite's integrity check and no loss over 10% of events,
  orgs or accounts (20% of upcoming events); else it uploads nothing. `AGENDA_FORCE_PUBLISH=1` for a
  deliberate cut. Restore: gunzip a copy over `data/agenda.db`, then `./publish.sh`. No Time Machine
  on this Mac.
- (Superseded 2026-12-18, see above.) Moving the non-Instagram sources (webs, radar, network) to GitHub was considered (2026-11-30): it
  needs a subscription token (`claude setup-token`) as a repo secret and two writers of the DB. The
  owner chose to keep it as is: the Mac runs everything, GitHub only refreshes conciertos.club.
- The owner approved creating the public repo (2026-11-27). The launchd job is installed by the owner.
- **No conciertos.club images** (owner, 2026-12-06): their photos are copyrighted content hosted on
  their server, the part of their listings most like "reproducing their content". `cc.py` no longer
  takes them; the stored ones were dropped (207 replaced by the Instagram poster of the same show).
  A conciertos.club image would now always give way to another source's (`upsert_event`). Venue event
  pages keep their `og:image` (`venues.share_image`, a page with a single show, no logos). Shows that
  come only from conciertos.club have no picture until their venue's site is read.
- **Why so many shows have no image** (owner, 2026-12-07: 2,051 of 3,769 upcoming shown shows). By design:
  conciertos.club's (651 shows only from it) and press listings' (MariskalRock, Hellpress, Córdoba Rock…;
  ~1,100) are never taken. A bug: `venues.share_image` dropped any og:image with "default" in its URL as a
  logo, i.e. every Apolo poster (`/uploads/media/default/…`); now only file names like logo/default.jpg/
  no-image. `venues.page_images` (daily step, `agenda images`, no Claude) reads again the page of each
  upcoming show without image whose page had one show, and takes its og:image unless 3+ shows share it
  (the site's own picture).
- **Our own copies of the posters** (`posters.py`; owner, 2026-12-07, "venga hagámoslo así"). The real
  cause of most missing images: Instagram's image URLs are signed (`oe=`, hex Unix time) and expire within
  days; 509 of 1,301 upcoming shows' posters were dead, the other 792 within a week, and the page hides a
  broken image (Porco Bravo, Gruesome Stuff Relish). Now every poster we show (Instagram's and venues' or
  promoters' page images; never conciertos.club's or press listings') is downloaded once by the Mac, made a
  640 px WebP (~40 KB) and served as `/p/<file>.webp` (`pages.poster`, `site.py`); one file per picture
  (Instagram's picture id, whatever URL signs it). An expired Instagram link without a copy shows nothing;
  a copy can also come from a fresher URL of the same post or from data/img (posters Claude read).
  Kept as long as the show's page (`PAGE_DAYS_BACK`, 120 days; owner: no point in a 7-day TTL at this
  size). Legal: hosting a copy is a reproduction (CJEU Renckhoff), unlike linking; low risk (posters made
  to circulate, small, credited by the sources link, removed on request), the owner's choice.
  **The slow part wasn't downloading** (owner, 2026-12-26: "algo te pasa con los carteles"; I had said so twice): `db.posters_from_posts` read each of
  ~19,000 posts for each show without a poster, 9 minutes and growing with both; with an index of words, 5 s and the same 218 posters. Time a slow step before naming its cause.
  `fetch` skips the ones already in the release, not only those on this disk (2026-12-23: on the Mac, which lacks the ones GitHub kept, it began to download all again).
  Upload: no S3-like bucket on GitHub; `publish.sh` uploads only the posters not uploaded yet as one tar to
  the `posters` release, the deploy downloads every tar into data/posters. Tars older than 130 days are
  deleted after their posters still in use went into the new tar (`repack`: a show announced months ahead).
  GitHub Pages serves them from Fastly like the rest (cache 10 min, fixed by GitHub).
- **Nothing loads from other domains** (owner, 2026-12-15, on Google Fonts: "¿no es una cosa un poco alegal?"; LG
  München 2022 fined a site for giving Google its readers' IPs). Archivo's latin and latin-ext woff2 are in `site/`
  with its licence (OFL), in the hinted version Google gives Windows and Linux (its Mac/phone one, taken first, wrapped the
  phone header on GitHub's Linux runner and would look worse on Windows); posters are shown only as our own copy, never from the original server. 181 had none: the
  daily step `carteles` ran before union25 and the press listings (now after every source), and addresses with
  accents or spaces failed (`venues.ascii_url`). An image whose robots.txt refuses us isn't shown. A test checks it.
- **Which poster** (`db.fix_images`; owner, 2026-12-07: Estado Metal Fest showed a video's frame of a band,
  then Los Cuervos' European tour poster; Nurcry Sala Riff's December agenda). Among a show's Instagram
  posts: first one we can show (our copy, or a link not expired); then not a week's/month's agenda
  ("calendar" in Instagram's alt text, "agenda completa/de diciembre…"; still better than no image, owner);
  not a video's frame; alt text saying poster/text; about 1–2 dates (a tour's poster is another show's);
  naming the show; fewest dates. When the ideal post's link expired before we kept a copy, its account is
  read first by the next refresh (`poster_refetch`, 30 a day): new links for its latest 12 posts.
- **Posters for listing-only shows** (`db.posters_from_posts`; owner, 2026-12-07: "aunque sea de
  conciertos.club, ¿no puedes buscarlo en el Instagram de la promotora?"): from the ~6,400 posts we already
  keep (no new request), one of the last 120 days before the show that names its headliner and its date
  (12/12, 12 de diciembre…), by an account of the show's province or unknown; the post becomes a source
  (credit). First run: 53 found, Saratoga at El Tren among them (@salatren). Searching the web for posters
  of the rest: not done (no free image search; images of unknown rights).
- conciertos.club names some shows in two lines, `<strong>First</strong><br /><strong>Bands</strong>`: read as
  'First: Bands' (`cc._title`; owner, 2026-12-09: 'Serpiente NegraLos Saxos del Averno', the lines glued). The first
  line is a show, tour, cycle or promoter (its `color2` class marks all of them, not only promoters: a first fix that
  dropped it lost 'Tour Ritorno a Via Dalma'); it is left out only when it is a promoter of the network
  (`cc._promoter_prefix`). Titles aren't updated after insert, so 422 stored ones were fixed once by hand.
- conciertos.club's Sevilla sister site uses the old template (`<li itemscope itemtype=MusicEvent>`,
  windows-1252); the parser handles both.

**Seeds**
- `poderadolescente` (inactive 2014 contest account) and `alpujarrako` (doesn't exist) were wrong
  handles from the owner's list; disabled in seeds.txt until they give the right ones.

**Site**
- **Look** (owner, 2026-12-06, redesign with the frontend-design skill): a two-ink risograph print. Text in riso
  blue `#1c2b6e` on cool paper `#f1f1ec`; fluorescent pink `#ff4aa5` is the second ink (the logo's box, giant day
  numbers, active tab, link underlines, hard offset shadows), never text on paper. Dark mode: the same on navy
  `#101639`, the default since 2026-12-11 (owner: "me gusta más"; `<html data-theme="dark">` on every page);
  before, it followed the system until the moon/sun button next to the language one is used (owner,
  2026-12-06): the choice is `agenda.theme` in localStorage, set as `data-theme` by a head script before the
  CSS on the home and every static page (`pages.THEME`); only the home page has the button. Type: Archivo (one variable-width file, served from our domain, see below), condensed heavy for logo, days, times,
  titles. Desktop (≥1000 px): filters in a sticky sidebar, each day's number sticks in a gutter beside its shows;
  phones: filters scroll away, the day becomes a thin sticky bar. Posters are pink/blue duotones, colour on hover
  (owner liked it); on touch screens (no hover) the one poster nearest the middle of the screen is in colour (owner, 2026-12-11); full colour on show pages. A click (or Enter) on a show opens it in place as a card with the
  poster large and in colour, beside the text on desktop, full width below it on phones; another click closes it
  (owner, 2026-12-06: the thumbnail was too small and "enlace" only copies). One open at a time: opening one closes the other, keeping the clicked one in place. Links inside don't toggle. Owner's corrections: logo boxed and small (a full-width wordmark
  was too big); no fit legend (the colour square's `title` says it); count under the filters; "actualizado" in
  the footer (JS-written and `data-nosnippet`: no SEO value); the date filter is a custom dropdown like the
  styles one, mirroring a hidden `<select id="when">` that still drives the logic. Static pages share the tokens
  (`pages.CSS`, `pages.FONTS`). Locally `/e/<id>` needs `.html` (GitHub Pages adds it; http.server doesn't).
- `data.js` (not JSON) so the page works from `file://`. Filter state in localStorage (try/catch).
- **"Otros" holds every show without a style** (owner, 2026-12-24: FEDH "es imposible localizarlo si tenemos filtros activos"): 428 shown shows
  had an empty list, not "otros", and any style filter hid them. `site.py` and `follow.py` (Telegram) give them "otros".
- **Compact filters** (owner, 2026-12-06: the rows of date buttons and style chips were too much at
  first sight, above all on phones): dates are one `<select>` (Hoy, Este finde, Próximos 7/30 días,
  Todas las fechas, Elegir fechas…); "Elegir fechas…" shows two date fields prefilled with the range
  shown until then, and a shared link with dates arrives in that mode. Styles are one dropdown button
  ("Todos los estilos", "Metal, Punk", "3 estilos") with a checklist that stays open while choosing.
- **An open show links its venue's page** (owner, 2027-01-01, a friend's feedback: no way from it to the venue's other shows): the venue's name, in another tab so the agenda stays
  as it was; closed, it is plain text and a click opens the show. Not a search by the name: weaker, and it loses the reader's filters. `vo` in data.js, only when the venue has a page (so `site.build` writes the pages first).
- **Chosen dates** (owner, 2026-12-18: an end before the start could be picked; a start in March opened the end's calendar
  on this month): the end's `min` is the start, and the start has no bound (owner, same day: a `max` kept it before 16 Jan); a start after the end moves the end to it (so
  its calendar opens there), an end typed before the start moves the start.
- **Nothing on these dates, something later** (owner, 2026-12-18: searching "motril" in the next 30 days said "No hay
  eventos" and Los Barones, 36 days ahead, seemed gone): the empty list says how many match later, with "Ver todas las fechas".
- **Regular expressions in the search box** (owner, 2026-12-19: "lame" brought up every "flamenco"): text between slashes,
  `/\blame\b/`, is a regular expression over the same text without accents, any case; a broken one is plain text. Plain
  text still matches anywhere. Explained in "Acerca de" (Buscar). Such a search hides "Seguir en Telegram": the bot matches words.
- Province filter is a type-ahead multi-select (owner, 2026-11-28: scrolling a 52-item list was
  awkward): typing matches the start of any word, accents ignored; chips remove; none = all.
  Each province's count is what selecting it would show (current dates, styles, search; owner,
  2026-12-01: counts over every date, past ones included, didn't match the list).
  In the directory it counts its organisations (owner, 2026-12-26: Teruel said 1, a show, and listed 3).
  `.claude/launch.json` serves `site/` on :8765 for testing (localStorage doesn't work from `file://` in the preview).
- Instagram image URLs expire after some weeks; images hide themselves on error.
- Spanish/English interface (owner, 2026-11-30): `I18N` in index.html, a switch in the header (stored
  in localStorage, reloads the page), default from the browser language. Names of venues, promoters,
  bands and provinces are never translated; event descriptions and prices stay in Spanish as Claude writes them.
  Directory notes are shown in English too (owner, 2026-12-19: "deberían estar en inglés si la web cambia de idioma"):
  `orgs.translate_notes` (daily step `clasificación`) translates each new note once, a batch per Claude call, kept
  by its Spanish text in `note_en`; until then the Spanish one shows.
- **"aviso" isn't a source to show** (owner, 2026-12-29, on Willy Tornado's: "si no hay fuentes no pasa nada"): a show somebody told us about keeps it in the database, but
  neither the agenda nor its page names it; its description still shows.
- **Add to calendar** (owner, 2026-12-09): an opened upcoming show has "＋ añadir al calendario", which shows two
  options: Google Calendar's "new event" page (a link with title, dates, place, description and the show's page) and an
  .ics file made in the page (a Blob: Apple Calendar, Outlook, others). Madrid's wall time whatever the reader's zone;
  no time = a whole day; with a time it lasts 3 h (same estimate as `pages.event_ld`). No server, no account.
  Show pages have the same two (`pages.calendar`; owner, same day): Google's link and `site/e/<id>.ics`, written by
  `build` for upcoming shows only (no JavaScript there; GitHub Pages serves it as text/calendar).
  There it is the same folded button as in the agenda (owner: "me gustaba más el de la vista inline"), a
  `<details>`, so it needs no JavaScript either.
- **Where to buy tickets** (`tickets.py`; owner, 2026-12-14: "para que el usuario se ahorre un clic"; conciertos.club's
  links allowed, "no quiero enlaces con referral programs"). Each source keeps its own link (`sources[i].tickets`, ""
  when looked at and none), so joined shows keep them all; `tickets.best` shows the venue's/promoter's page's first,
  then Instagram, union25, conciertos.club. Found with code, never Claude: a page per show's link to a known ticket shop
  (or its "comprar entradas" button), the one naming the show when there are several; a caption's shop URL ("link en
  bio" is none); conciertos.club's "Comprar entradas"; schema.org `offers.url` when it is a shop. Referrals: affiliate
  redirectors are unwrapped to their target (conciertos.club's Fever and Ticketmaster buttons are Impact links, `/c/<id>/<id>/<id>?u=…` on fever.pxf.io or ticketmaster-es.tm7508.net) or
  dropped; `utm_*`, `ref`, `aff…`, `partner…`, click ids are stripped; resale sites never; nor a site's back office, sign-in, account or cart page (`tickets.PRIVATE`: Planta Baja's menu 'Taquilla' links to /wp-admin/, its staff's box office; 37 stored links went that day). A show's own page that sells it (a shop's product page: 'Añadir al carrito', og:type product) is its own ticket link (`tickets.CART`; owner, 2026-12-14: **Quintessence Metal Club**'s ticket shop, quintessencemetalclub.es/tienda-de-entradas, now also read as a site of the org beside its 'Calendario 2026', which lacked 2027's Extreme Lobotomy Party V). Planta Baja's pages are WooCommerce products too. A menu's general "Comprar entradas" (→ /tienda/) beside the show's own button gives way to the show's (Lennon's Club, 2026-12-15). A page with 2–3 shows (Lennon's two rooms the same night) shares its ticket link; agendas and pages with more aren't read for tickets. Daily step `entradas`
  (`agenda tickets` by hand) reads again the pages of upcoming shows not looked at yet, alternating sites. Shown as a
  pink "entradas ↗" on the opened show (next to the calendar) and "Comprar entradas" on show pages; it is the show's
  schema.org `offers.url` (an Offer with only the url when the price is unknown).
  **Free shows** (owner, 2026-12-15: "entrada libre" with a link to buy; 60 of them): no link, except a known ticket
  shop's page for that show, where one books the invitation (Stereolikes, Rei Ortolá), then labelled "reservar ↗" /
  "Reservar entrada gratis" (`tickets.is_free`, `best(sources, price)`). "Entrada libre hasta las 00:30" or "gratis
  socios" aren't free. union25.org's own pages (its button on free shows goes to /concierto-gratuito) are never a link.
  **union25's short links were an affiliate's** (owner, 2027-01-02: "quita los afiliados"): 144 upcoming shows had `tidd.ly/…`, Awin's, all to El Corte Inglés. `tickets.unshorten`
  (after union25's step) asks the short link where it leads, without following it, and keeps the shop's own address; one that doesn't answer isn't shown and is asked another day.
  **"ENTRADAS: MANGUAL.ES", without https** (owner, 2027-01-01: none of Manguales' shows had the button): `tickets.from_words` takes the address a caption gives after "entradas"/"tickets", if it
  opens (`_answers`); a front page is the last resort (`_front`) and that of a shop that sells everybody's shows is none. ~370 upcoming shows had nothing else. Captions are looked at again each run.
  Manguales' shop (Weeztix, linked from mangual.es) has a page per show, put in by hand for its 17: the shop's data comes from an API whose robots.txt disallows everybody, so it isn't read by code.
  It also showed that Drums of War 2027 moved from Barcelona to Revi Live, Madrid (its posts since 24 December): each day was there twice, once per city. Joined by hand, with the poster that says Madrid.
  Atlantean Kodex's tour has the poster the owner sent (`hand_posters`), which says Joker's House in Barcelona; the shop says Sala Bóveda: to be confirmed.
- **Shareable URL** (owner, 2026-12-05): the agenda's filters live in the query string, rewritten on
  every change — but the address stays clean on arrival (saved filters included) and with the default
  filters (owner, later that day: params on every visit were annoying); it fills in once a filter
  changes in that visit or when arriving from a shared link. No general "Compartir" button (removed
  2026-12-06, owner: counter-intuitive, the address bar already is the link); only each show's "enlace". The tabs have anchors: `#directorio` (owner, 2026-12-06: the directory had no permalink), `#red`, `#acerca`; the directory adds its kind (`?tipo=salas|promotoras|colectivos|festivales|medios`) and leaves out dates, which don't apply there. Only our parameters (prov, estilo, desde, hasta, q, e, tipo) make a shared link: `?fbclid=`,
  `?utm_…` from social media are ignored. **The logo resets everything** (filters, saved filters, tab,
  URL; owner, 2026-12-05: no quick way to reset). An owner's "it redirects to the filtered URL" was the
  browser's address-bar autocomplete plus saved filters, not the page. Rewritten on every change (`replaceState`, no history entry per click): `?prov=granada,malaga&estilo=metal&desde=…
  &hasta=…&q=…`, provinces as slugs. **Dates are always absolute**: a link shows what its sender saw
  ("este finde" is the sender's weekend; owner's choice). A link opened in another browser applies for
  that visit and isn't saved until the reader touches a filter; reloading one's own URL (the one this
  browser last wrote, `agenda.url`) keeps one's own relative range. "enlace" uses the phone's share
  sheet, else copies the link; where the sheet opens (touch + `navigator.share`) it reads "compartir" with
  the platform's share icon (Apple's box-and-arrow, else the three dots; owner, 2026-12-06). Each card has it: `?e=<event key with | → _>` (`k` in data.js)
  opens that day with the show highlighted below the sticky filters; a past show gives a notice.
- **A page per show** (owner, 2026-12-05: "enlace" copied text too; wanted only the link, with a
  WhatsApp preview): link previews don't run JavaScript, so `build` writes `site/e/<id>.html` for every
  show from 120 days ago on (~3,700 files, ~10 MB, not in git) with og:title/description/image, a
  schema.org `MusicEvent` and the text. "enlace" copies only `…/e/<id>` (GitHub Pages serves it
  without `.html`). Instagram poster URLs expire after some weeks, so older previews lose their image.
- **Lengths for search results** (owner, 2026-12-06, an SEO checker's advice): home title "Agenda
  underground: conciertos independientes en España" (56), meta descriptions cut at a word to ≤158
  characters with "…" (`pages.short`; og:description keeps the long text), the home's static block heading
  says "Próximos conciertos independientes y underground". The visible h1 stays the logo.
- **Show page titles** (`pages.page_title`; owner, 2026-12-06, after comparing with conciertos.club):
  "Avulsed + Carnation + Fleshcrawl en El Tren, Granada · 6 dic 2026" — bill, venue, town and year, as
  people search; venue/town left out when the title already has them; no " · Agenda underground" suffix
  (Google shows the site name; median length 59). **At most 70 characters** (owner, 2026-12-18: Bing flagged 2,862 show pages, 434 band and 201 organisation
  pages): a show's title loses the town, then the year, then the venue; other pages lose " · Agenda underground"; what's
  still too long is cut at a word with "…" (`pages.fit_title`).
- **A show page's poster opens on a click** (owner, 2026-12-24: "sale chiquitito… que al clickar se expanda, como tenemos en la agenda"): in place, at its
  real size (our copies are 640 px at most) and over the text; another click closes it. A few words of script in the button (`pages.POSTER_BUTTON`).
- **Show pages are real pages, not redirects** (`agenda/pages.py`; owner, 2026-12-05): an instant
  redirect to the agenda would have Google index the agenda instead of the show. Each page shows the
  poster, bill, date, place, price, styles, description and sources, with buttons back to the agenda
  for that day ("Más conciertos el <día> en <provincia>", "Todos los conciertos del <día>", "Ver en la
  agenda" = `?e=`) and the province's other shows that day (up to 12, linked: internal links).
  Past shows get `noindex` and "Este concierto ya pasó". `site/sitemap.xml` lists the home page and
  upcoming shows (not in git); submit it in Search Console (owner's Google account). Search Console:
  a "Domain" property for agendaunderground.es (DNS TXT at the owner's registrar). The old "URL prefix"
  property for the js.org address was verified by the `google-site-verification` meta tag in the
  template (harmless to keep). Pages are in Spanish only.
- **Links that count** (owner, 2026-12-23: "sí, quítalo"): a show page's source link has no `nofollow` when it is a venue's or
  promoter's own website (`Hubs.recommends`: the hosts of `venue_sites`), a small favour to them. Guides, press, conciertos.club,
  Instagram, ticket shops and the calendar keep it.
- **A page per province** (`site/<slug>/`, `pages.py`; owner, 2026-12-05), for searches like
  "conciertos metal Granada": the province's upcoming shows day by day (up to 250, linked to their
  pages), its directory orgs by kind (linked to their website or Instagram), the other provinces, an
  `ItemList` of shows, a button to the agenda filtered to it. Only provinces with upcoming shows (no
  empty pages; stale ones are deleted). `site/provincias/` lists them (footer link "conciertos por
  provincia"); show pages link to their province (breadcrumb and button). All in the sitemap.
  Generated, not in git (`site/*/`). Needs Python 3.12+ (nested quotes in f-strings).
- No "Hoy" / "Este fin de semana" boxes above the list (owner, 2026-11-30: just noise).
- **Network page** ("Red" tab, `#red`; owner's idea, 2026-11-30, for people curious about the data):
  the growth of the network on a map of Spain with a day slider. Owner first proposed one graph cloud
  per update; agreed instead on one graph with fixed positions (otherwise nodes jump between steps),
  then on placing nodes in their province (owner's idea): a sunflower spiral around the province
  centre, earliest in the middle, so it visibly grows outwards. Map: es-atlas (MIT, `agenda/geo/`),
  projected in `geo.py` at build time, no map library in the page. Data in `site/network.js`
  (`network.py`, loaded only by that tab): directory orgs + seeds + the Instagram accounts on the
  path from a seed. Links are directed and many-to-many (every mention between two nodes, with the
  first post where A mentioned B and its date); the one that led to a node is its discovery link
  (`par`), used for "path from the seed". Only organisations we use are drawn (directory orgs and seeds; owner,
  2026-11-30: a band like VOUL shouldn't appear): bands on a discovery path are skipped, the node
  points to the nearest drawn ancestor and lists them in `via` ("Sopa Jervía → VOUL → La Casika"). Every link says why it exists (`r`) and links its
  evidence: a mention (first post, or the bio), a show announced/organised at a venue (first such
  event's post or page; owner found 'Mencionada por HFMN CREW' on Sala Capitol with no link — it was
  never a mention), or an organiser named on a website (that page). The detail lists each kind apart. Colours: seeds in ink with a ring; Instagram / websites /
  listings in the validated categorical slots 1–3 (no 4th hue: conciertos.club and event venues share
  "listings"). `orgs.found_at` is when an org entered: real history exists only for Instagram
  (classification time, from 2026-11-27); everything else was rebuilt on 2026-11-30.
- **The map without its tangle** (feedback the owner passed on, 2026-12-16): only dots by default; each kind of line has a switch in the
  legend, and a selected organisation shows its own lines, the rest faded. The wheel moves the page (Ctrl/⌘ + wheel zooms); on phones one
  finger scrolls the page until zoomed in. Names keep 12 px, stay inside the map and don't overlap. "Cargando el mapa…" while
  network.js arrives. Brighter series colours in the dark theme (blue on navy was hard to see). No internal notes in the log's texts.
- **Search and whole path** (owner, 2026-12-30: they had to scroll the log's days to find an organisation, and only the last mention had its post):
  a search box over the map (name, account or province, accents ignored), and "Ver paso a paso" under the selected one: every step from the seed with the post, bio or
  page where it was seen and its date, the bands in between too (`st` in network.js, beside `via`). Folded by default ("no quiero meter ruido eh?"). It works
  backwards too: each step's first mention was already in `posts`; ~20 of 175 paths through a band lack some link.
- **Our own account is nobody's path** (owner, 2027-01-01, on La Plaza del Sexi: "no entiendo cómo llego a la plaza del sexi en el último paso"): what
  the owner gives (a feed file, a shared post, accounts tagged on a draft) is stored as discovered from @agendaunderground_es (`config.OWN_INSTAGRAM`), and since
  Simón del Desierto had mentioned us, the map said "mentioned by" us. Those ~50 organisations now say "Añadida a mano" and have no path (`hand` in network.js).
- **Nodes stay inside their province** (owner, 2026-12-05: crowded ones spilled into neighbours; owner
  chose packing over clustering, which would have hidden the growth animation): the spiral keeps only
  points inside the province's polygon (`geo.load()["_rings"]`) at a margin from its border; if they
  don't fit, the spacing shrinks by 10% until they do, and those nodes get `z` (< 1) to scale their
  radius in the page. Zoom in to tell them apart. That day: Madrid 0.43, Bizkaia 0.39, Barcelona 0.53.
- **Log** under the network chart (owner, 2026-12-02: "una bitácora para ver qué organizaciones se añaden
  cada día", retroactive): built in the page from each node's day (`t`, i.e. `orgs.found_at`), newest
  day first and open, each org with kind, province and how it came ("mencionada por X" = its `par`);
  clicking one selects it on the map. Same history caveat as the chart: before 2026-11-30 only
  Instagram dates are real (stated under the log).
- **"Last explored"** (owner, 2026-12-04: the site said "actualizado 4 dic" but the network showed
  nothing new that day): GitHub's builds (04:17 cron, pushes) only refresh conciertos.club; the
  network grows only when the Mac's daily run ends, hours after 05:30 (that day the Mac slept on
  battery and Instagram didn't start until 10:48). The Red tab now says when the network was last
  explored (`runs.daily`, written by `daily` before the build, or the newest `orgs.found_at`).
  `run-daily.sh` wraps the run in `caffeinate -i -s` (no idle sleep; no system sleep on AC power).
  **Catch-up** (owner, 2026-12-10: the Mac was off at 05:30, no run that day; launchd runs a job missed asleep
  but skips one missed powered off): the plist has `RunAtLoad`, and `run-daily.sh` runs once a day: not before
  05:30, not if today's log exists (written as soon as it starts; `--force` to run again). It also waits while
  another `python -m agenda` runs (one writer at a time), up to 6 h. The plist must be copied to
  ~/Library/LaunchAgents and reloaded (`launchctl bootout`/`bootstrap`) after a change.
- **Two kinds of seed** (owner, 2026-12-02: tell apart the seeds the owner gave from the ones Claude
  found): `seed` = an Instagram account in seeds.txt (all the owner's), drawn in ink; `pick` = a venue
  of venues.txt (Claude picked the websites pilot, 2026-11-30) that isn't also an owner's seed, drawn
  grey; both with the ring. Map, legend, chart, table, log and detail tell them apart.
- **Home page: static block and data in two parts** (owner, 2026-12-05). `build` writes `site/index.html`
  from `agenda/templates/index.html`, putting into `<!--STATIC-->` (inside the list) the scene shows
  (fit ≥ 2) of the next 7 days, linked to their pages, and the provinces: what crawlers and previews
  that don't run JavaScript see, and the first paint; the first render replaces it. It uses the list's own markup (day sections, event rows; headings and date after the days) and the filter buttons, count and header buttons carry default text, so that paint has the final layout (owner, 2026-12-06, saw an unstyled list first; measured same positions at 390 and 1280 px). `data.js` holds the
  next 21 days (`NEAR_DAYS`), `data-more.js` the rest (`window.AGENDA_MORE`), loaded after the first
  render and appended without rebuilding the shown days (`extend()`; the split is at a day boundary,
  and the directory's `ev` positions index the whole list). A shared link to a later show waits for
  it (`waitFocus`). First download 470 → 257 KB gzipped. `venues` was dropped from data.js (unused).
  **The first shows come inside the page** (owner, 2026-12-25: PageSpeed on a phone gave 66, LCP 4.7 s and CLS 0.333, "me gustaría
  tener también el rendimiento en verde"): everything waited for data.js (500 KB) and then the static block was swapped for a longer list.
  Now `build` puts `window.AGENDA` with today's first 40 shows in index.html (`site.first_data`), the list is drawn from them, and data.js
  (`near`, not blocking any more), then data-more.js, are added to it: `extend()` completes the last day drawn and touches nothing else, or
  draws again if they don't fit (another build's data.js). With JavaScript the static block is never shown (`html.js`), and what the script is
  about to change (English, a shared link, another tab, saved filters) stays hidden until it has (`html.wait`, 4 s at most). Until data.js
  is here the counts are blank and the directory says it is loading. On a throttled phone: list at 1 s, CLS 0.002; Lighthouse 97.
  **Not from this Mac's figures alone** (owner, 2026-12-26: PageSpeed still gave CLS 0.337 and 350 ms of blocking; here 0). Its Linux has no narrow
  system font: with a wide one the phone's header took a line more until Archivo came, and all jumped 35 px. "Archivo Fallback" (template and
  `pages.FONTS`) is the system's Arial/Liberation/Roboto with `size-adjust` to Archivo's widths (62, 70, 100%): measured by holding the font back and using
  Verdana or Arial, 0.327 → 0.007. And the data goes in files of ~250 KB (`site.data_files`: data.js, data-2.js…, data-more-N.js; run in order, each
  leaves a JSON text in window.AGENDA_PART): one of 3.6 MB blocked a phone while read; cutting it only inside the file didn't help. Local Lighthouse 95 → 100.
  **Room for a finger** (owner, same day, PageSpeed's accessibility): a show's links (source, "enlace") are 26 px tall, 24 at least (WCAG 2.5.8).
  On hover they get a thicker pink underline, not a pink block (owner, 2026-12-29: at that height it was a tight box). The generated pages have a `<main>`, the directory's provinces are `h2`. Lighthouse accessibility 100 on the home and the directory.
  A hidden Browser pane doesn't fire IntersectionObserver: test infinite scroll with the pane shown.
- Performance (owner noticed slowness, 2026-11-30): with no province selected the agenda drew 1,000+
  cards and 1,400 full-size (640px) Instagram posters at once. Now days are added in chunks of ~60
  events as the reader scrolls (IntersectionObserver), the search text is normalised once per event,
  and fit-0 events are not written to data.js at all (−28%).
  **The directory too** (owner, 2027-01-02: "en la búsqueda del directorio empieza a haber algunos problemas de performance"): it had grown from ~800 to 2,445 entries and each
  letter typed drew all that matched (27,000 elements; 0.44 s blocked on a slow phone). Now 60 at a time as the reader scrolls (`moreDir`), each entry's search text made plain once, and opening one draws only that one.
- No "Solo escena" / "Incluir comercial" checkboxes (owner, 2026-11-30: useless and redundant with the
  style filter). Fit 0 (mainstream, tributes, party nights) is never shown; colours still mark fit.
- **IndexNow** (`agenda/indexnow.py`; owner, 2026-12-06, for GEO: ChatGPT, Copilot and others search
  Bing's index; the owner imported the site into Bing Webmaster Tools from Search Console). Free, no
  account: after each scheduled/dispatched deploy (not pushes, to avoid resending the same URLs) the
  deploy job reads the live sitemap and posts the home page, province pages and shows changed in the
  last day. The key is public by design (`site/<key>.txt`, committed). The step never fails the deploy.
  **Bing does index** (its IndexNow report, 2026-12-26): 35 pages crawled up to 19 December, 1,370 from the 20th to the 24th, every one crawled also
  indexed. "Discovered but not crawled" (/provincias/) is a queue, not a refusal: a domain of three weeks with ~13,000 pages, and we sent 310,000 addresses in 12 days until the 22nd.
  **Only what really changed** (`changes.py`; owner, 2026-12-22, Bing: "/provincias/ discovered but not crawled", only the home
  indexed): each deploy sent ~6,700 addresses, several times a day; ~3,400 band, venue, style and province pages always said
  "changed today", shows moved with `updated_at` whenever a source was read again. Now each indexed page has a fingerprint of what
  a reader sees (not the design, the dates of update or the day's other shows) and its `lastmod` and `dateModified` move only with
  it. The memory is `pages-seen.json` on the live site (GitHub's build never uploads the database): daily.yml brings it to data/
  before building; IndexNow sends the pages changed since the last build that told it, once this run's file is live (Pages can serve the old
  one for 10 minutes). Nothing on our side was found to block Bing (200, no noindex, robots, sitemap, links from the home): a new domain.
- **Google's figures, first export** (owner, 2027-01-02; 25–31 December): 581 clicks and 16,839 impressions in 7 days, flat at ~80 a day; 427 of the clicks to show pages (average place 7.5), small shows nobody else tells
  doing best. "Conciertos en X" depends on the place: Asturias ~9th, Córdoba, Cantabria, Extremadura 65th–90th. In its AI answers: 85 clicks, 1,326 impressions. The 28-day one on 30 January (scheduled reminder).
- **Full schema.org MusicEvent** (`pages.event_ld`; owner, 2026-12-06, Search Console's first report
  flagged missing offers, organizer, endDate, image, performer): times carry Madrid's UTC offset;
  `endDate` is an estimate (same day without a time, else start + 3 h); `organizer` is the directory's
  organisers of the show, else the venue (it hosts it); `image` the poster, else `og.png`; `offers` only
  when the free-text price parses (number with €, or gratis/libre → 0; "agotadas" → SoldOut), its url a
  non-conciertos.club source. Never invented: ~half the shows have no price and keep that warning, ~3%
  no performers. Search Console's second report (2026-12-07): `location` and
  `eventStatus` "missing" came from pages crawled before; every built page has them (a test checks).
  Now a show without a description gets the plain facts ("Concierto: X en Sala, Ciudad, el …") and
  organizers' `url` falls back to their website or Instagram (`Hubs.org_link`). `availability` and
  `validFrom` stay out: we don't know them. "Página con redirección" is http→https, www→apex and
  `/granada` → `/granada/`: GitHub Pages, expected; no internal link redirects. Organisation pages list their next 20 shows with the same data.
- **Snippets** (owner, 2026-12-06, first Google results): the home's snippet was the header and filters
  in English ("updated 5 Dec… When Today This weekend"): Googlebot renders as en-US, so the page picked
  English. Crawlers (user agent with bot/crawl/spider/google-) now always get Spanish, and headers,
  filters and footers carry `data-nosnippet`; a show page searched by the site's name showed the footer.
  miguelsr.js.org results are old: they 301 to the new domain and drop out by themselves.
- **What the site does, where AIs read it** (owner, 2026-12-26: Gemini named every feature but the Telegram alerts): they were only in the button
  (`data-nosnippet`) and the script. `llms.txt` has a list of features in both languages, and the home's schema.org and static block name the alerts. A new
  feature goes in that list too.
- **What there is first, then who we are** (owner, 2026-12-30: "la página hace mucho hincapié en underground… ¿podemos decirles de alguna manera que tenemos
  conciertos de todo tipo?"): places' pages began "fuera del circuito comercial" and llms.txt said "no comerciales", though 57% of the upcoming shows are generalist. Now `hubs.prov_intro`
  opens them with the owner's words ("N conciertos en Granada, de todos los estilos: … con especial cariño por lo independiente y lo underground"), and llms.txt and the
  home's description say the same. The name, the claim, the home's title and the about page keep the identity. It overrides "public copy says conciertos independientes y underground" there.
- **robots.txt and llms.txt** (`pages.py`, generated by `build`; owner, 2026-12-06, GEO): robots.txt
  allows everything, names the AI search/assistant bots explicitly and points to the sitemap.
  `llms.txt` (llmstxt.org) says in Markdown what the site is, how the data is made, the URL filters,
  and links every province page with its count of upcoming shows. No email in it (see About). In Spanish, with a section
  "In English" (owner, 2026-12-19): what the site is, that the agenda has an English interface, the URL filters'
  Spanish names explained; the province list isn't repeated.
- **Freshness** (owner, 2026-12-06, GEO): every generated page carries `dateModified` (a `WebPage`
  JSON-LD next to the show's `MusicEvent`; the home's `WebSite`) and a visible date ("Datos de este
  concierto actualizados el …" on show pages from the event's `updated_at`; owner, 2026-12-07, read the
  shorter "Datos actualizados" as the site's date, today on province pages and the home's static
  block); the sitemap has `lastmod` for every URL (since 2026-12-22 the page's real last change, see IndexNow).
- **Subgenres** (`subgenres.py`; owner, 2026-12-06): people search "grindcore Madrid", "techno Bilbao";
  our styles are broad on purpose. Each show gets subgenre tags from a dictionary (regexes over title
  and description, with band and venue names removed, and never over conciertos.club's "description",
  which is only its category) plus a free `subgenres` field Claude fills in the extraction prompts
  (`events.tags`). Only in-scope subgenres (no trap/reggaeton). Shown as outlined tags on cards, found
  by the agenda's search, `genre` in show pages' schema.org. The filters stay the 13 styles.
- **Hub pages** (`hubs.py`; owner, 2026-12-06, GEO): a page per directory organisation (`/org/<slug>/`,
  MusicVenue/Organization), per style × province (`/granada/metal/`) and per subgenre nationwide
  (`/estilo/grindcore/`, index at `/estilo/`). Index rules (owner's thresholds): style and subgenre
  pages enter with 5+ shows in the next 90 days and stay while 3+ (the 90 days for niche searches like
  "punk Almería"); organisations while they have 1+ upcoming or 3+ shows in the last 180 days;
  provinces while they have shows. `seo_pages` remembers what was indexed (no flapping) and every page
  that ever existed: it is still written, `noindex`, instead of a 404 (province pages were deleted
  before). Province pages open with a paragraph naming their styles and subgenres, link their style
  pages and their organisations' pages. **Nothing of this in the agenda/home** (owner: no SEO-looking
  link blocks): links only where natural (show → its venue, tags → style/subgenre page, footer
  "por estilo"). First build: 366 org pages (289 indexed), 106 style × province, 34 subgenres.
- **Pages for what people ask** (`towns.py`; owner, 2026-12-27: that ChatGPT or Claude answer "dime conciertos en granada", any town, with us; "dale a puntos 1 2 y 3").
  In my search tool we didn't come up even by name; La Ganzúa, with pages by town, month and weekend, nearly always did. So: titles as people ask ("Conciertos en X: hoy, este finde
  y próximos días", not "Conciertos independientes en X"; the text still says what we are); a page per town (`/pontevedra/vigo/`, 5+ shows in 90 days, 3 to stay; one named like
  its province has the province's; spellings joined by `ALIAS`: Donostia/San Sebastián); and `hoy/` (today and tomorrow, since a late build must not lie), `este-fin-de-semana/` and
  three months for places with 20+ shows. The size of the place decides, not the day's shows, so they don't flap; a month gone by sends to the place. First build: 60 towns, 267 by date.
  Nothing of it in the agenda itself. What counts most, links from other sites, isn't code: venues, promoters, radios, press.
- **Venues and festivals by province** (`guides.py`; owner, 2026-12-28: "salas de conciertos de asturias… quiero tu opinión real" → "empecemos por salas y festivales"):
  `/asturias/salas/`, `/asturias/festivales/`, only with 5+ in the directory (3 to stay): 34 and 26 on the first build. Each one with its town, note, styles, next show and
  links (a bare list is worth nothing, and thin pages in series would hurt a domain of three weeks); left out: closed ones, and those with no website, Instagram or show in
  months. Linked from the province, from each venue's or festival's page and from /provincias/; not from the agenda. Social centres wait: the directory mixes them with
  collectives without a place. Promoters too: few people search for them, and most provinces have under 5.
  **Light on the eye** (owner, same day, on the first version, all bold, underlined and ruled: "un poco agobiante o es cosa mía?"). Text alone was still
  too much ("me genera estrés visual"): those with shows ahead are cards with room around them: what they are, the
  next show and, on a line of their own, web and instagram. Posters on the cards were tried for an hour ("las imágenes también saturan"); those without shows are one line each, below.
  **A place by its own name** (owner, same day, reading Granada's): not its account's nor its town's or slogan's (RocknRolla, not 'Rocknrollagranada'; Mala Vida; Perro
  Andaluz): the entry with `review --set org:ID name`, the shows' venue in `db.VENUE_ALIAS`. And a small bar isn't a "Sala": `hubs.kind_es` takes the word its note begins with.
- **One page for a festival of several days** (`fests.py`; owner, 2027-01-02, from Google's figures: people search 'Festivalino', 'Drums of War 2027', 'Pintor Rock' and each day had its own page): its dates,
  place, bill, tickets and days. In its entry when it is in the directory (two pages of one festival would compete), else `/festival/<name>/`, without the year: next year's edition finds it known, and once
  passed it leads to its province. The days keep their pages, which lead to it. What is a festival: one name on consecutive days (up to 5), two places at most, and 'fest', a festival of the network, or
  the year or edition in the name. A bill that
  sources give whole to several days (17 festivals) is told once, "todavía no sabemos qué día toca cada grupo" (`_undivided`; owner, same day, on Drums of War). Not tours, yearly concerts nor 'Festival de Jazz de…', which last for months. First build: 94. A line-up corrected with `review --set … artists` as a JSON list had become one
  band (Drums of War): `review._list` takes both forms.
  Then (owner, same day, on "Cartel de los días 26, 27 y 28": "no necesitamos ese nivel de granularidad… este formato es ladrillo total"): the whole bill together as "Artistas confirmados", in columns without
  underlines, one line saying the days aren't known yet, and a button per day.
  And on any show's page with 5+ names (owner, same day, on a day of Drums of War: "es infernal"; ~500 upcoming ones): the heading is the event's name, or its first three "y más", and the bill goes in that
  block under the card (`pages.heading`). The page's title, og: tags and schema.org keep the whole title.
- **A venue's page answers who looks for it by its name** (`hubs._venue_page`, `address.py`; owner, 2027-01-02: "mejoremos las fichas de las salas", after Google's figures: El Estallido, Burgos, shown 105 times
  for one click). First its street and number with "Cómo llegar" (a plain link to Google Maps; nothing of it loads here), then "Esta semana" and "Más adelante"; the buttons to other pages go after its shows. The
  title says "próximos conciertos y dirección", the description names the next two shows and the address; so do its shows' pages and their schema.org (`streetAddress`). The address is read with code, never
  guessed: its Instagram bio, its own website's pages (two at least), its captions (three times the same), else its website's front or contact page (`address.update`, step "red", 40 a day, once in 60 days). Not
  the legal notice: that is the company's (Villanos, Madrid, gave Valencia); nor a website that doesn't name it. By hand, and kept: `review --set org:ID address "C/ X, 3"`, or "" when it was wrong.
- **Salas by style, inside the style pages** (owner, 2026-12-29: "¿tiene sentido tener cosas tipo /madrid/salas/punk?" → "me parece bien"): `/madrid/punk/` has
  "Salas de punk en Madrid" (`hubs._style_places`: the places (up to 20) with 2+ of its shows, recent and coming, when 3+ places have them), a button to it and "Conciertos y salas de…"
  in the title. Pages of their own were counted first: ~35, half of them Madrid's and Barcelona's, and Madrid's punk venues are all rock's too. If the venues' pages
  bring people, those two cities could have them. Our shows go back only to late November 2026, so the counts grow for some months.
- **A venue's page is about the shows at it** (owner, 2026-12-29, on Loop, a small bar in Granada: "le tenemos marcados conciertos q no son ahí"). Two faults: its entry
  had an empty name key (its Instagram name was in decorated letters), so `link_events` gave it every show of Granada without a venue (now such a show is nobody's); and a venue's page listed what its
  account only announces, without saying where (300 of 4,400 upcoming links). `Hubs.is_at` tells them apart; the rest go under "También anuncia, en otros sitios", with the place.
- **Do assistants name us?** (`asked.py`; owner, same day: "¿no puedes hacerlo tú?… periódicamente, para comprobar cómo vamos con respecto a los okrs"): every 28 days the daily run
  (step `citas en asistentes`) asks a clean Claude with only a web search 42 questions (20 towns, "conciertos en X" and "de punk/metal/jazz en X", and our name), keeps `citas_*` and
  `vistas_*` (%) in metrics.db and tells the owner on Telegram beside the goals (`GOALS`): scene 20% in March, 50% in June, 80% in December 2027; general 15% in June, 40% in
  December; our name always. By hand: `agenda asked [--tell]`. It is Claude's search, not ChatGPT's: a trend. ChatGPT's answers would need its paid API.
  **Visits from assistants** (owner, same day: "sí, añádelas"): the baseline was 0 of 42, yet GoatCounter showed ChatGPT already sending ~30 people a day (~200 in the first
  week), many to province and style pages. The same step keeps each day's visits by assistant (`asked.visits`: `visitas_chatgpt`…, from the counter's public page) and the
  monthly message gives the last 28 days beside the 28 before. Look at the counter before saying nobody finds us.
- **Band pages and breadcrumbs** (owner, 2026-12-06, after comparing with QConciertos, whose ~7,800
  artist pages are its strongest SEO): `/grupo/<slug>/` (`hubs.py`, MusicGroup with its events) for
  bands with 1+ upcoming show and 2+ counting the last 120 days (817 on the first build); spellings join
  by slug; `ART_STOP` drops non-bands ("varios", "DJ…", "tributo…") and Candlelight/Jazz Room series.
  Show pages link their bands ("Más fechas de …"). Every generated page carries a schema.org
  `BreadcrumbList` (Agenda › provincia › página). Past shows stay `noindex` (QConciertos keeps them).
- **/acerca/ and /directorio/ are pages too** (`sections.py`; owner, 2026-12-28: "¿tiene sentido q directorio, red y acerca de sean anchors en vez de páginas en sí
  mismas?" → "sí, hazlas"): for a search engine '#acerca' is the home. The tabs stay (instant, with the filters, in English too) and so do the old links; the pages are in Spanish, in
  the sitemap, llms.txt and every footer. The about text is written once, in the template, and taken from there; the mail address is assembled by the page, and the paragraph with the
  owner's full name is `data-nosnippet`. /directorio/ is an entrance: how many of each kind, venues and festivals by province, and each province's tab. The map (Red) stays a tab: nobody searches for it.
  The about tab hid the other tabs and had a "Volver" button; now the header is always whole (owner, same day: "perdemos parte del header, ¿por qué?"), on these two pages too.
- **Link previews and basic SEO** (owner, 2026-12-05): description, canonical, Open Graph +
  `twitter:card` with `site/og-noche.png` (1200×630, the riso logo on the night colours, owner 2026-12-11;
  `tools/og-image.py dark|light <file>` draws it from `tools/og-image.html`; `og-riso.png`, the day one of
  2026-12-06, stays for old links), favicon (`favicon.svg`, `favicon-32.png`, `apple-touch-icon.png`, same look), a schema.org
  `WebSite`. Show pages without a poster use it too. **A new preview image gets a new file name**: WhatsApp
  and Facebook cache previews by URL (owner kept seeing the old dark one); `og.png` stays as a copy for old
  references. A link already shared keeps its old preview in WhatsApp; a new one (or `?v=2`) gets the new. **Google's site name and favicon** (owner, 2026-12-14: results showed 'agendaunderground.es' and a globe): the home's `WebSite` already named 'Agenda underground'; added `alternateName`, 48 and 192 px PNG icons and /favicon.ico (Google wants multiples of 48 px). Google takes weeks to pick them up. Still to do if wanted: static pages per province/venue + sitemap,
  Search Console (needs the owner's Google account).
- **About / contact** (`#acerca`, footer link and "Acerca de" in the header — the footer is hard to
  reach under the infinite list; owner, 2026-12-05. It also says why: ad-ridden listings or social
  media, and that today's AI-assisted tools made an ad-free one cheap to build; owner, 2026-12-05): what the site is, that it's
  non-profit, where the data comes from, that Claude can be wrong, a contact address for
  additions/corrections/removals (never write it in plain text anywhere in this public repo), and a link
  to Metal Atlas. The AI point is that it makes such a site cheap to build, so readers can have an
  ad-free option (owner, 2026-12-06) — not that AI is what makes a site ad-free. The address is the site's own mailbox (owner, 2026-12-06), stored reversed
  and XOR-ed (`MAILX`) and put into the text as a `mailto:` link when the about page opens (no "show"
  button any more), so it is never in the HTML or script as text.
- **Visits counted by GoatCounter** (owner, 2026-12-20: "Metamos GoatCounter en la página"): no cookies, no personal data
  kept. Its script (ISC) is served from our domain (`site/count.js`, a copy of gc.zgo.at/count.js), so the only request that
  goes out is the count itself to `<code>.goatcounter.com`; on every page (`config.count_tag`: the home's head, `pages.py`'s
  two layouts). `config.GOATCOUNTER` is the site's code, "" counts nothing. The about page says so and links its public figures (owner: no personal data, so they can be public; made public in GoatCounter's settings).
  **The bot's messages are counted apart** (owner, 2026-12-30: a quarter of the visits came as "unknown"; "sí hazlo"): their links carry
  `?ref=telegram-avisos`, the same for everybody (which message or who pressed isn't told), and GoatCounter shows it as the source. The home cleans
  its address before the counter runs, so it hands it over first (`window.goatcounter.referrer`); ChatGPT's `utm_source` was lost there too.
  **Sharing a show is counted twice** (owner, same day: "así podemos comparar las veces q ha sido compartido vs el rate success"): events
  `compartir-concierto` (the phone's sheet, only when something was shared) and `copiar-enlace-concierto`, each with the show's address after a slash (owner, next day: "¿no puedo saber cuál es?"), and the link given carries `?ref=compartido`, the
  source of the visits it brings. Which app it went to can't be known; og: tags can't tell either.
  **How people leave the pages search engines bring them to** (owner, 2027-01-02: "mi feeling es q les damos demasiadas opciones"): `site/salidas.js`, on generated pages only, counts
  for those who come from a search engine or an assistant (not `?ref=` links) `seo-<page>/0-llega`, `/1-pulsa-algo` and `/<where to>` (agenda, entradas, ciudad, cabecera…); filter "seo-" in
  GoatCounter. Looked at on 16 January (owner: four weeks were too many), to take away what nobody presses; under ~300 arrivals a kind of page says little. Their source is "recuento-de-salidas", not Google again.
- **Radar as inspiration** (owner, 2026-12-19): the about page's first part says the site is inspired by radar.squat.net, the agenda
  of social centres and self-managed spaces, for a wider audience and focused on music, with a link. No comparison of ethics
  (owner: "no quiero meterme en todo el berenjenal político").
- **What the site stands for** (owner, 2026-12-15): under the logo, "Tu agenda de conciertos y eventos sin publicidad, sin
  cookies y sin registro." (a test checks there are no cookies) and, since 2026-12-16 (owner: "any style,
  every province" was generic SEO text, and the first line only says what we lack), "Salas pequeñas, centros sociales y
  autogestión, de todos los estilos y en toda España.". The about page explains
  "underground": the scene is the core, mainstream that turns up is fine; and it also names the site's own ethos, the old
  internet's: self-managed, non-profit, not everything a business.
- **No public API** (removed 2026-12-05, owner: "no la necesito"). There was one from 2026-12-01
  (`site/api/events.json` + `places.json` with Nominatim coordinates per town, a JS client and docs).
  Dropped after talking about legal risk: republishing the whole aggregate in bulk, conciertos.club's
  listings included, is what looks most like extracting their database (EU database right). The
  `places` table is left in the DB, unused. Don't bring the API back without asking.
- **Directory introduction** (owner, 2026-12-16): "¿Tienes un grupo y buscas dónde tocar? ¿Organizas conciertos y te falta sala?…"
  takes the claim's place in that tab (the claim shows only in the agenda; both across the full width, the filters and, in the directory,
  the kinds (Salas, Promotoras…) in the left column, so the tabs line up). It doesn't promise bands to promoters: the directory has none.
- Directory (owner, 2026-11-30): clicking an organisation's name unfolds its upcoming events (all of
  them, as cards; `ev` = positions in `events`, from `org_events`); Instagram and website are separate
  pill links.
