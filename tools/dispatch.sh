#!/bin/sh
# Backup trigger for the "clouds" workflow. Run at minute 47 by a SiteGround
# cron job (Site Tools > Devs > Cron Jobs); starts a run only if none started in
# the last 45 min (GitHub's schedule is unreliable). Lives in ~/live-earth/, outside public_html.
#
# ~/live-earth/github_token: a fine-grained token for hettbeans/live-earth only,
# permission "Actions: read and write". Never printed or logged.
set -u
DIR="$HOME/live-earth"
LOG="$DIR/dispatch.log"
URL="https://api.github.com/repos/hettbeans/live-earth/actions/workflows/clouds.yml/dispatches"

stamp() { date -u +%Y-%m-%dT%H:%M:%SZ; }
if [ ! -s "$DIR/github_token" ]; then
  echo "$(stamp) no token file" >> "$LOG"
  exit 1
fi
TOKEN=$(tr -cd 'A-Za-z0-9_' < "$DIR/github_token")   # drops newlines and a Windows byte-order mark
# Headers go in on stdin so the token never appears in the process list.
hdrs() { printf 'Authorization: Bearer %s\nAccept: application/vnd.github+json\nX-GitHub-Api-Version: 2022-11-28\n' "$TOKEN"; }

# Backup only: skip if a run (GitHub's own schedule or any other) started in the last 45 min.
LAST=$(hdrs | curl -sS --max-time 60 -H @- "${URL%/dispatches}/runs?per_page=1" 2>>"$LOG" |
  grep -o '"created_at": *"[^"]*"' | head -1 | sed 's/.*"\([^"]*\)"$/\1/')
if [ -n "$LAST" ] && [ $(( $(date -u +%s) - $(date -u -d "$LAST" +%s) )) -lt 2700 ]; then
  echo "$(stamp) skip: last run started $LAST" >> "$LOG"
  exit 0
fi

CODE=$(hdrs | curl -sS -o "$DIR/last_response" -w '%{http_code}' --max-time 60 -X POST -H @- -d '{"ref":"main"}' "$URL" 2>>"$LOG")
echo "$(stamp) HTTP $CODE" >> "$LOG"     # 204 = run started; 401 = token expired or wrong
tail -n 1000 "$LOG" > "$LOG.tmp" && mv -f "$LOG.tmp" "$LOG"
[ "$CODE" = "204" ]
