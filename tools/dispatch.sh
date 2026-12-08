#!/bin/sh
# Starts the "clouds" workflow through the GitHub API. Run hourly by a SiteGround
# cron job (Site Tools > Devs > Cron Jobs), because GitHub's own schedule did not
# fire for this repo. Lives in ~/live-earth/ on the server, outside public_html.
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
CODE=$(printf 'Authorization: Bearer %s\nAccept: application/vnd.github+json\nX-GitHub-Api-Version: 2022-11-28\n' "$TOKEN" |
  curl -sS -o "$DIR/last_response" -w '%{http_code}' --max-time 60 -X POST -H @- -d '{"ref":"main"}' "$URL" 2>>"$LOG")
echo "$(stamp) HTTP $CODE" >> "$LOG"     # 204 = run started; 401 = token expired or wrong
tail -n 1000 "$LOG" > "$LOG.tmp" && mv -f "$LOG.tmp" "$LOG"
[ "$CODE" = "204" ]
