#!/bin/zsh
# The Mac's part of the daily run, started by launchd (~/Library/LaunchAgents/com.miguel.agenda-cultural.plist).
# Since 2026-12-18 the daily run is on GitHub (.github/workflows/daily-run.yml; owner: "no quiero depender de mi
# ordenador"). Instagram sends GitHub's IPs to its login page, so only the personal accounts, which Meta's API
# can't read, are read here, anonymously and paced (~1.5 min apart): agenda/home.py uploads what it reads and the
# next run on GitHub stores it. This Mac doesn't write the database; if it's off, those accounts just wait.
cd "$(dirname "$0")" || exit 1
mkdir -p logs
export PYTHONUNBUFFERED=1
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:$HOME/.local/bin"
LOG="logs/home-$(date +%F).log"
# Once a day (launchd also starts this at login: RunAtLoad), not before 05:30. `--force` runs anyway.
if [[ "$1" != "--force" ]]; then
  [[ -e "$LOG" || "$(date +%H%M)" < "0530" ]] && exit 0
  sleep 60  # after a boot, let the network come up
fi
# Until the owner has given GitHub the secrets (python -m agenda nube), the whole run stays on this Mac.
if ! gh secret list -R MiguelSR/agenda-cultural 2>/dev/null | grep -q '^CLAUDE_CODE_OAUTH_TOKEN'; then
  rm -f "$LOG"
  exec ./run-daily-mac.sh "$@"
fi
echo "== inicio $(date '+%F %T')" >> "$LOG"
# caffeinate: no idle sleep while it runs (-s: no system sleep on AC power)
caffeinate -i -s ./.venv/bin/python -m agenda home fetch >> "$LOG" 2>&1
echo "== fin $(date '+%F %T')" >> "$LOG"
find logs -name '*.log' -mtime +14 -delete
