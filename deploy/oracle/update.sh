#!/usr/bin/env bash
# Deploy main when it has moved. Runs every five minutes from saturn-update.timer.
# This copy lives outside the repository, so code from it only ever runs as the saturn user.
set -euo pipefail

app=/opt/saturn
cd /
as_saturn() { sudo -u saturn -H "$@"; }
git_() { as_saturn git -C "$app" "$@"; }

git_ fetch -q origin main
before=$(git_ rev-parse HEAD)
after=$(git_ rev-parse origin/main)
[[ $before != "$after" ]] || exit 0

# A release that did not start is not tried again. The next one is.
failed=/var/lib/saturn-update.failed
[[ $(cat "$failed" 2>/dev/null) != "$after" ]] || exit 0

# A restart would cut an analysis short. Wait for the next round, unless nothing runs.
busy=$(as_saturn psql -d saturn -tAc "select count(*) from runs where status = 'running'")
[[ $busy == 0 ]] || { echo "An analysis is running. Trying again later."; exit 0; }

deploy() {
  git_ reset -q --hard "$1" \
    && as_saturn "$app/.venv/bin/pip" install -q -e "$app/backend[models]" \
    && systemctl start saturn-migrate \
    && systemctl restart saturn-api saturn-worker \
    && curl -fsS --retry 20 --retry-delay 2 --retry-connrefused -o /dev/null http://127.0.0.1:8000/api/health
}

echo "Deploying $after"
deploy "$after" || {
  echo "$after" > "$failed"
  echo "It does not start. Going back to $before."
  deploy "$before"
  exit 1
}
