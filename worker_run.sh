#!/bin/zsh
# Every 5 minutes (launchd: ~/Library/LaunchAgents/com.sidequest.worker.plist): run "tailor this job" requests
# made on the website. Exits at once when there are none, or when the website isn't configured.
export PATH="$HOME/.local/bin:/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin"
cd "$HOME/sidequest" || exit 1
grep -q '^DATABASE_URL=' .env 2>/dev/null || exit 0
mkdir -p data/logs
.venv/bin/python -m sidequest worker >> "data/logs/worker_$(date +%F).log" 2>&1
