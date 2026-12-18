#!/usr/bin/env bash
# The database as GitHub's daily run published it, into data/ on this Mac (owner, 2026-12-18: the daily run is on
# GitHub). Run it before changing anything by hand, then ./publish.sh; the copy that was here stays as
# data/agenda.db.bak-pull.
cd "$(dirname "$0")" || exit 1
set -e
R=MiguelSR/agenda-cultural
TMP=$(mktemp -d)
gh release download data -R $R -p state.tar.gz -D "$TMP"
[[ -f data/agenda.db ]] && sqlite3 data/agenda.db ".backup 'data/agenda.db.bak-pull'"
rm -f data/agenda.db-wal data/agenda.db-shm
tar xzf "$TMP/state.tar.gz"
gh release view data -R $R --json assets -q '.assets[] | select(.name=="state.tar.gz") | .updatedAt' > data/pulled.txt
echo "base de datos al día: publicada $(cat data/pulled.txt)"
