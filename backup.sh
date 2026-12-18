#!/usr/bin/env bash
# Dated copy of the database (owner, 2026-12-07): in data/backups/ and in the `backups` release on
# GitHub, the last 14 days of each. Run by run-daily.sh before the daily run; publish.sh's `data`
# release keeps only the latest copy, so this is what a broken database is recovered from.
# Restore: gunzip one, copy it over data/agenda.db, then ./publish.sh.
cd "$(dirname "$0")" || exit 1
set -e
KEEP=14
REPO=MiguelSR/agenda-cultural
mkdir -p data/backups
F="data/backups/agenda-$(date +%F).db"
rm -f "$F" "$F.gz"
sqlite3 data/agenda.db ".backup '$F'"      # a consistent copy even while the database is in use
gzip -9 "$F"
ls -1 data/backups/agenda-*.db.gz | sort -r | tail -n +$((KEEP + 1)) | xargs rm -f
gh release view backups -R $REPO >/dev/null 2>&1 ||
  gh release create backups -R $REPO --latest=false --title "Backups" \
    --notes "Daily copies of the database (backup.sh), the last $KEEP days."
for i in 1 2 3; do
  gh release upload backups "$F.gz" -R $REPO --clobber && break
  sleep $((i * 30))
done
gh release view backups -R $REPO --json assets -q '.assets[].name' | sort -r | tail -n +$((KEEP + 1)) |
  while read -r a; do gh release delete-asset backups "$a" -R $REPO -y; done
echo "copia $(basename "$F").gz"
