#!/bin/zsh
# Started by the worker (launchctl kickstart com.sidequest.filler) when the website has "auto-fill on my Mac"
# requests: opens each application form in Chrome, fills it, and waits for you to submit it yourself.
export PATH="$HOME/.local/bin:/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin"
cd "$HOME/sidequest" || exit 1
grep -q '^DATABASE_URL=' .env 2>/dev/null || exit 0
mkdir -p data/logs
.venv/bin/python -m sidequest fill >> "data/logs/filler_$(date +%F).log" 2>&1
