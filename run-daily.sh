#!/bin/zsh
# Daily run, started by launchd (~/Library/LaunchAgents/com.miguel.agenda-cultural.plist).
# Takes several hours: Instagram requests are paced ~1.5 min apart on purpose.
cd "$(dirname "$0")" || exit 1
mkdir -p logs
export PYTHONUNBUFFERED=1
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:$HOME/.local/bin"
LOG="logs/daily-$(date +%F).log"
# caffeinate: no idle sleep while it runs (-s: no system sleep on AC power). With the lid closed on
# battery the Mac sleeps anyway and the run only creeps along in brief wakes (2026-12-04).
./backup.sh >> "$LOG" 2>&1 || echo "copia de seguridad fallida" >> "$LOG"
caffeinate -i -s ./.venv/bin/python -m agenda daily >> "$LOG" 2>&1
if [[ -x ./publish.sh ]]; then ./publish.sh >> "$LOG" 2>&1; fi
# keep two weeks of logs
find logs -name 'daily-*.log' -mtime +14 -delete
