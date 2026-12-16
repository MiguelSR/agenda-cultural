#!/bin/zsh
# Upload the database to the `data` release and ask GitHub to rebuild and deploy the site.
cd "$(dirname "$0")" || exit 1
set -e
sqlite3 data/agenda.db "PRAGMA wal_checkpoint(TRUNCATE);" >/dev/null
TMP=$(mktemp -d)
# Never overwrite the published copy with a broken or emptied database (owner, 2026-12-07): integrity
# and no large loss against what is published. AGENDA_FORCE_PUBLISH=1 skips it for a deliberate cut.
if [[ -z "$AGENDA_FORCE_PUBLISH" ]]; then
  if gh release download data -R MiguelSR/agenda-cultural -p state.tar.gz -D "$TMP/pub" >/dev/null 2>&1; then
    tar xzf "$TMP/pub/state.tar.gz" -C "$TMP/pub"
    AGAINST=(--against "$TMP/pub/data/agenda.db")
  else
    AGAINST=()
  fi
  if ! ./.venv/bin/python -m agenda check "${AGAINST[@]}"; then
    echo "publish: la base de datos no pasa la comprobación; no se publica (copias en data/backups/)"
    exit 1
  fi
fi
tar czf "$TMP/state.tar.gz" data/agenda.db
gh release view data -R MiguelSR/agenda-cultural >/dev/null 2>&1 ||
  gh release create data -R MiguelSR/agenda-cultural --title "Data" --notes "Database state, uploaded by the owner's Mac."
for i in 1 2 3 4; do
  gh release upload data "$TMP/state.tar.gz" -R MiguelSR/agenda-cultural --clobber && break
  sleep $((i * 30))
done
# Our copies of the posters (agenda/posters.py): only the ones not uploaded yet, as one tar in the
# `posters` release; tars older than 130 days go, their posters still in use first into the new tar.
R=MiguelSR/agenda-cultural
gh release view posters -R $R >/dev/null 2>&1 ||
  gh release create posters -R $R --latest=false --title "Posters" --notes "Our copies of the shows' posters, uploaded by the owner's Mac (agenda/posters.py)."
OLD=($(gh release view posters -R $R --json assets -q ".assets[] | select(.createdAt < \"$(date -v-130d +%Y-%m-%d)\") | .name"))
[[ ${#OLD[@]} -gt 0 ]] && ./.venv/bin/python -m agenda posters repack "${OLD[@]}" >/dev/null
PT="$TMP/posters-$(date +%Y%m%d-%H%M%S).tar"
UP=1
if [[ "$(./.venv/bin/python -m agenda posters pack "$PT")" != "0" ]]; then
  UP=0
  for i in 1 2 3; do
    if gh release upload posters "$PT" -R $R; then ./.venv/bin/python -m agenda posters mark "$PT"; UP=1; break; fi
    sleep $((i * 30))
  done
fi
# old tars only once their posters still in use are safely in the new one
[[ $UP == 1 ]] && for a in "${OLD[@]}"; do gh release delete-asset posters "$a" -R $R -y >/dev/null; done
OUT=$(gh workflow run daily.yml -R MiguelSR/agenda-cultural 2>&1); echo "$OUT"
echo "publicado $(date '+%F %T')"
# Tell the owner on Telegram when GitHub's deploy has ended (owner, 2026-12-12), whatever its outcome.
RUN=$(print -r -- "$OUT" | grep -oE 'actions/runs/[0-9]+' | head -1 | cut -d/ -f3)
if [[ -n "$RUN" ]]; then
  if gh run watch "$RUN" -R $R --exit-status -i 30 >/dev/null 2>&1; then OK=(--ok); else OK=(); fi
  ./.venv/bin/python -m agenda telegram deployed "${OK[@]}" --url "https://github.com/$R/actions/runs/$RUN" || true
  echo "despliegue terminado $(date '+%F %T') ${OK:-con fallo}"
fi
# The owner's Grafana (agenda/metrics.py; owner, 2026-12-16), last: it includes this deploy's time.
./.venv/bin/python -m agenda metrics publish || true
