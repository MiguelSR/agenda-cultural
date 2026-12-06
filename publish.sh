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
gh workflow run daily.yml -R MiguelSR/agenda-cultural
echo "publicado $(date '+%F %T')"
