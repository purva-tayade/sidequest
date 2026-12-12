#!/bin/zsh
# Morning job search: started by launchd (~/Library/LaunchAgents/com.sidequest.daily.plist).
# Finds new postings, checks sponsorship, tailors resumes. It never applies: run `sidequest apply` yourself.
export PATH="$HOME/.local/bin:/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin"
cd "$HOME/sidequest" || exit 1
mkdir -p data/logs
LOG="data/logs/run_$(date +%F).log"

# Don't start a second run while one is still going.
if ! mkdir data/.run.lock 2>/dev/null; then
  echo "$(date) another run is in progress; skipping" >> "$LOG"
  exit 0
fi
trap 'rmdir data/.run.lock' EXIT

echo "=== $(date) morning run ===" >> "$LOG"
.venv/bin/python -m sidequest run >> "$LOG" 2>&1
code=$?

summary=$(grep -E "report:|tailoring [0-9]+ resumes" "$LOG" | tail -2 | sed -E 's/^[0-9:]+ INFO //' | tr '\n' ' ' | tr -d '"')
if [ $code -eq 0 ]; then
  msg="Done. ${summary}Run 'sidequest apply' when you're ready."
else
  msg="The run failed (exit $code). Log: ~/sidequest/$LOG"
fi
osascript -e "display notification \"$msg\" with title \"Job search agent\"" 2>/dev/null
exit $code
