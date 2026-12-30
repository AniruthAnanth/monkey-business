#!/bin/sh
# Run once, on the Mac: gives GitHub the keys and starts the first look. Run it again to change the Polymarket key.
# Put the key into the file .env before, or type it when asked.
# The keys go from here straight into the repository's secrets: nobody can read them there, only its jobs can use them.
set -e; cd "$(dirname "$0")"; umask 077
repo=$(gh repo view --json nameWithOwner --jq .nameWithOwner)
# the keys: from the file .env if it has them, see .env.example, else typed in
from_file() { [ -f .env ] && sed -n "s/^$1=//p" .env | tail -1 | tr -d "\"' \r" || true; }
id=$(from_file POLYMARKET_KEY_ID) secret=$(from_file POLYMARKET_SECRET_KEY)
if [ -z "$id" ] || [ -z "$secret" ]; then
  echo "Make a NEW key for this site at https://polymarket.us/developer, so that you can take it back without stopping the bots."
  printf 'Key ID: '; read -r id
  printf 'Secret key (stays invisible): '; trap 'stty echo' EXIT; trap 'exit 1' INT TERM; stty -echo; read -r secret; stty echo; echo
fi
[ -n "$id" ] && [ -n "$secret" ] || { echo "both are needed, nothing was changed"; exit 1; }
there=0; git ls-remote --exit-code -q origin refs/heads/state >/dev/null || there=$?  # 0: a look was kept before, 2: this is the first time
[ $there = 0 ] || [ $there = 2 ] || { echo "GitHub does not answer, nothing was changed"; exit 1; }
[ -s .site_key ] || [ $there = 2 ] || { echo "The file .site_key of the first setup is missing here. Nothing was changed"; exit 1; }
[ -s .site_key ] || python3 -c 'import secrets; print(secrets.token_urlsafe(32))' > .site_key
SITE_KEY=$(cat .site_key); export SITE_KEY
POLYMARKET_KEY_ID=$id POLYMARKET_SECRET_KEY=$secret uv run -q --with cryptography==51.0.1 python3 -c '
import os, exchange
exchange.Account(os.environ["POLYMARKET_KEY_ID"], os.environ["POLYMARKET_SECRET_KEY"]).cash()' 2>/dev/null ||
  { echo "Polymarket does not accept this key, nothing was changed"; exit 1; }
printf %s "$id" | gh secret set POLYMARKET_KEY_ID -R "$repo"
printf %s "$secret" | gh secret set POLYMARKET_SECRET_KEY -R "$repo"
printf %s "$SITE_KEY" | gh secret set SITE_KEY -R "$repo"
if [ $there = 2 ]; then
  uv run -q --with cryptography==51.0.1 python3 -c '
import json, poll
open("state", "wb").write(poll.seal(poll.state_key(), json.load(open("seed.json"))))'
  sh keep.sh; rm state
fi
gh api "repos/$repo/pages" --silent 2>/dev/null || gh api -X POST "repos/$repo/pages" -f build_type=workflow --silent
gh api -X PUT "repos/$repo/environments/pause" -F wait_timer=3 >/dev/null # minutes between two looks: without it they would follow each other at once
gh workflow enable poll.yml -R "$repo"; gh workflow run poll.yml -R "$repo"
echo; echo "Done. The site updates itself in a minute or two, then about every 5 minutes:"
gh api "repos/$repo/pages" --jq .html_url
echo "This code opens the whole portfolio and the list of all deposits there, keep it secret: $(uv run -q --with cryptography==51.0.1 python3 -c 'import poll; print(poll.code("owner"))')"
