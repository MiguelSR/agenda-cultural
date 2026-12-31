#!/usr/bin/env bash
# The database as GitHub's daily run published it, into data/ on this Mac (owner, 2026-12-18: the daily run is on
# GitHub). Run it before changing anything by hand, then ./publish.sh; the copy that was here stays as
# data/agenda.db.bak-pull.
cd "$(dirname "$0")" || exit 1
set -e
R=MiguelSR/agenda-cultural
# Someone is writing to it (another Claude session, an `agenda` command): replacing the file would lose what they do
# (2026-12-22: the Telegram task pulled over a session's corrections). `insta ui` only reads its own copy.
if [[ "${1:-}" != "--force" ]]; then
  for p in $(lsof -t data/agenda.db 2>/dev/null); do
    if ! ps -o command= -p "$p" | grep -q "insta ui"; then
      echo "pull: otro proceso está usando data/agenda.db ($p); espera a que acabe (--force para bajarla igualmente)"
      exit 1
    fi
  done
  # corrections made here and not published yet
  if [[ -f data/agenda.db && -f data/pulled.txt && -n "$(find data/agenda.db data/agenda.db-wal -newer data/pulled.txt -mmin -60 -size +0 2>/dev/null)" ]]; then
    echo "pull: data/agenda.db ha cambiado en la última hora y no consta que se haya publicado; publícala antes, o --force"
    exit 1
  fi
fi
TMP=$(mktemp -d)
# GitHub reads the owner's Telegram messages every hour and publishes (telegram.yml; 2026-12-31). While this mark is there
# (an hour at most, or until ./publish.sh) it leaves them for later; if it is doing it right now, wait for it.
date > "$TMP/editing.txt"
gh release upload data "$TMP/editing.txt" -R $R --clobber >/dev/null 2>&1 || echo "pull: no he podido avisar a GitHub de que hay cambios a mano"
for i in $(seq 1 60); do
  [[ -z "$(gh run list -R $R -w telegram.yml -s in_progress --json databaseId -q '.[].databaseId' 2>/dev/null)" ]] && break
  [[ $i == 1 ]] && echo "pull: GitHub está leyendo los mensajes de Telegram; espero a que acabe"
  sleep 10
done
# store.yml (the accounts read today) publishes nothing once the mark is there; if it was publishing already, wait until
# its database is up
for i in $(seq 1 60); do
  ID=$(gh run list -R $R -w store.yml -s in_progress --json databaseId -q '.[0].databaseId' 2>/dev/null || true)
  [[ -z "$ID" ]] && break
  AT=$(gh run view "$ID" -R $R --json jobs -q '.jobs[].steps[] | select(.name=="Publish" and .status=="in_progress") | .startedAt' 2>/dev/null || true)
  [[ -z "$AT" || "$(gh release view data -R $R --json assets -q '.assets[] | select(.name=="state.tar.gz") | .updatedAt')" > "$AT" ]] && break
  [[ $i == 1 ]] && echo "pull: GitHub está publicando las cuentas nuevas; espero a que acabe"
  sleep 10
done
gh release download data -R $R -p state.tar.gz -D "$TMP"
[[ -f data/agenda.db ]] && sqlite3 data/agenda.db ".backup 'data/agenda.db.bak-pull'"
rm -f data/agenda.db-wal data/agenda.db-shm
tar xzf "$TMP/state.tar.gz"
gh release view data -R $R --json assets -q '.assets[] | select(.name=="state.tar.gz") | .updatedAt' > data/pulled.txt
echo "base de datos al día: publicada $(cat data/pulled.txt)"
