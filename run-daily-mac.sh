#!/bin/zsh
# The whole daily run on this Mac, as until 2026-12-18: run-daily.sh starts it only while GitHub lacks the
# secrets of the run there (python -m agenda nube). Then GitHub's daily-run.yml takes over.
# Takes several hours: Instagram requests are paced ~1.5 min apart on purpose.
cd "$(dirname "$0")" || exit 1
mkdir -p logs
export PYTHONUNBUFFERED=1
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:$HOME/.local/bin"
LOG="logs/daily-$(date +%F).log"
# Catch-up (owner, 2026-12-10: the Mac was off at 05:30 and launchd skips a job missed while powered off,
# unlike one missed asleep). launchd also starts this at login/load (RunAtLoad), so it runs only once a day:
# not if today's run already started (its log exists) or before 05:30. `--force` runs anyway.
if [[ "$1" != "--force" ]]; then
  [[ -e "$LOG" || "$(date +%H%M)" < "0530" ]] && exit 0
  sleep 60  # after a boot, let the network come up
fi
echo "== en cola $(date '+%F %T')" >> "$LOG"  # from now on, today's run has started
# One writer at a time: wait (up to 6 h) while another `python -m agenda` runs (a manual read, a build),
# seen free twice a minute apart.
for i in {1..360}; do
  pgrep -f "python -m agenda" >/dev/null || { sleep 60; pgrep -f "python -m agenda" >/dev/null || break; }
  sleep 60
done
echo "== inicio $(date '+%F %T')" >> "$LOG"
# caffeinate: no idle sleep while it runs (-s: no system sleep on AC power). With the lid closed on
# battery the Mac sleeps anyway and the run only creeps along in brief wakes (2026-12-04).
./backup.sh >> "$LOG" 2>&1 || echo "copia de seguridad fallida" >> "$LOG"
# Beside it, how it is going for the owner's Grafana (agenda/live.py; owner, 2026-12-17): it only reads.
./.venv/bin/python -m agenda live --pid $$ >> "$LOG" 2>&1 &
LIVE=$!
caffeinate -i -s ./.venv/bin/python -m agenda daily >> "$LOG" 2>&1
if [[ -x ./publish.sh ]]; then AGENDA_CLOUD=1 ./publish.sh >> "$LOG" 2>&1; fi
kill $LIVE 2>/dev/null  # launchd ends what is left of the job: the last word is said here
./.venv/bin/python -m agenda live >> "$LOG" 2>&1
# keep two weeks of logs
find logs -name 'daily-*.log' -mtime +14 -delete
