#!/bin/zsh
# Upload the database to the `data` release and ask GitHub to rebuild and deploy the site.
cd "$(dirname "$0")" || exit 1
set -e
sqlite3 data/agenda.db "PRAGMA wal_checkpoint(TRUNCATE);" >/dev/null
TMP=$(mktemp -d)
tar czf "$TMP/state.tar.gz" data/agenda.db
gh release view data -R MiguelSR/agenda-cultural >/dev/null 2>&1 ||
  gh release create data -R MiguelSR/agenda-cultural --title "Data" --notes "Database state, uploaded by the owner's Mac."
for i in 1 2 3 4; do
  gh release upload data "$TMP/state.tar.gz" -R MiguelSR/agenda-cultural --clobber && break
  sleep $((i * 30))
done
gh workflow run daily.yml -R MiguelSR/agenda-cultural
echo "publicado $(date '+%F %T')"
