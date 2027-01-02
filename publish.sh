#!/usr/bin/env bash
# Upload the database (and the little state that goes with it) to the `data` release, the new posters to the
# `posters` release, and ask GitHub to rebuild and deploy the site. Run by the daily run on GitHub
# (.github/workflows/daily-run.yml, AGENDA_CLOUD=1) and, after a change by hand, on the Mac (after ./pull.sh).
cd "$(dirname "$0")" || exit 1
set -e
PY="${PY:-./.venv/bin/python}"
R=MiguelSR/agenda-cultural
sqlite3 data/agenda.db "PRAGMA wal_checkpoint(TRUNCATE);" >/dev/null
TMP=$(mktemp -d)
# On the Mac, one writer at a time (owner, 2026-12-18: the daily run is on GitHub): never while it runs, and never
# over a database published after the one this Mac pulled (./pull.sh), which would undo that run's work.
if [[ -z "$AGENDA_CLOUD" && -z "$AGENDA_FORCE_PUBLISH" ]]; then
  if [[ -n "$(gh run list -R $R -w daily-run.yml -s in_progress --json databaseId -q '.[].databaseId')" ]]; then
    echo "publish: el proceso diario está en marcha en GitHub; publica cuando termine (./pull.sh y repite el cambio)"
    exit 1
  fi
  NOW=$(gh release view data -R $R --json assets -q '.assets[] | select(.name=="state.tar.gz") | .updatedAt')
  if [[ ! -f data/pulled.txt || "$(cat data/pulled.txt)" != "$NOW" ]]; then
    echo "publish: lo publicado ha cambiado desde tu último ./pull.sh; ejecuta ./pull.sh, repite el cambio y publica"
    exit 1
  fi
fi
# Never overwrite the published copy with a broken or emptied database (owner, 2026-12-07): integrity
# and no large loss against what is published. AGENDA_FORCE_PUBLISH=1 skips it for a deliberate cut.
if [[ -z "$AGENDA_FORCE_PUBLISH" ]]; then
  if gh release download data -R $R -p state.tar.gz -D "$TMP/pub" >/dev/null 2>&1; then
    tar xzf "$TMP/pub/state.tar.gz" -C "$TMP/pub"
    AGAINST=(--against "$TMP/pub/data/agenda.db")
  else
    AGAINST=()
  fi
  if ! $PY -m agenda check "${AGAINST[@]}"; then
    echo "publish: la base de datos no pasa la comprobación; no se publica (copias en el release backups)"
    exit 1
  fi
fi
# The database and the little state the next run needs (metrics, Claude's usage log, a broken API token's mark).
# The release is public: nothing of data/telegram, the owner's messages (2026-12-23).
STATE=(data/agenda.db)
for f in data/metrics.db data/llm_usage.jsonl data/igapi/broken.json; do
  [[ -f "$f" ]] && STATE+=("$f")
done
# Our copies of the posters (agenda/posters.py): only the ones not uploaded yet, as one tar in the
# `posters` release; tars older than 130 days go, their posters still in use first into the new tar.
gh release view posters -R $R >/dev/null 2>&1 ||
  gh release create posters -R $R --latest=false --title "Posters" --notes "Our copies of the shows' posters (agenda/posters.py)."
CUT=$($PY -c 'import datetime as d; print((d.date.today() - d.timedelta(days=130)).isoformat())')
# only on GitHub, whose runs bring every poster first: this Mac lacks many, and theirs would go with the old tar
OLD=()
[[ -n "$GITHUB_ACTIONS" ]] && OLD=($(gh release view posters -R $R --json assets -q ".assets[] | select(.createdAt < \"$CUT\") | .name"))
[[ ${#OLD[@]} -gt 0 ]] && $PY -m agenda posters repack "${OLD[@]}" >/dev/null
PT="$TMP/posters-$(date +%Y%m%d-%H%M%S).tar"
UP=1
if [[ "$($PY -m agenda posters pack "$PT")" != "0" ]]; then
  UP=0
  for i in 1 2 3; do
    if gh release upload posters "$PT" -R $R; then $PY -m agenda posters mark "$PT"; UP=1; break; fi
    sleep $((i * 30))
  done
fi
# old tars only once their posters still in use are safely in the new one
if [[ $UP == 1 ]]; then for a in "${OLD[@]}"; do gh release delete-asset posters "$a" -R $R -y >/dev/null; done; fi
# The database goes once, after the posters: which ones are uploaded is written in it (until 2026-12-24 it went twice).
sqlite3 data/agenda.db "PRAGMA wal_checkpoint(TRUNCATE);" >/dev/null
tar czf "$TMP/state.tar.gz" "${STATE[@]}"
gh release view data -R $R >/dev/null 2>&1 ||
  gh release create data -R $R --title "Data" --notes "Database state, uploaded by the daily run."
for i in 1 2 3 4; do
  gh release upload data "$TMP/state.tar.gz" -R $R --clobber && { SENT=1; break; }
  sleep $((i * 30))
done
[[ -n "$SENT" ]] || { echo "publish: no se ha podido subir la base de datos"; exit 1; }
gh release view data -R $R --json assets -q '.assets[] | select(.name=="state.tar.gz") | .updatedAt' > data/pulled.txt
# the mark ./pull.sh left: GitHub can read the owner's messages again
[[ -z "$GITHUB_ACTIONS" ]] && gh release delete-asset data editing.txt -R $R -y >/dev/null 2>&1 || true
OUT=$(gh workflow run daily.yml -R $R 2>&1); echo "$OUT"
echo "publicado $(date '+%F %T')"
# Tell the owner on Telegram when GitHub's deploy has ended (owner, 2026-12-12), whatever its outcome.
sleep 5
# the run GitHub says it started; its list can lag and give the one before, already deployed (2027-01-02)
RUN=$(grep -oE 'actions/runs/[0-9]+' <<<"$OUT" | grep -oE '[0-9]+$' | tail -1 || true)
[[ -n "$RUN" ]] || RUN=$(gh run list -R $R -w daily.yml -e workflow_dispatch -L 1 --json databaseId -q '.[0].databaseId')
if [[ -n "$RUN" ]]; then
  # the site is live when the job `deploy` ends; what follows (IndexNow) isn't waited for (owner, 2026-12-24)
  OK=()
  for i in $(seq 1 240); do
    ST=$(gh run view "$RUN" -R $R --json status,jobs -q '([.jobs[] | select(.name=="deploy") | .conclusion][0] // "") + " " + .status' 2>/dev/null || true)
    [[ "$ST" == success* ]] && { OK=(--ok); break; }
    [[ "$ST" == *" completed" ]] && break
    sleep 5
  done
  $PY -m agenda telegram deployed "${OK[@]}" --url "https://github.com/$R/actions/runs/$RUN" || true
  echo "despliegue terminado $(date '+%F %T') ${OK:-con fallo}"
fi
# The owner's Grafana (agenda/metrics.py; owner, 2026-12-16), last. This deploy's minutes go with the next one's.
$PY -m agenda metrics publish || true
