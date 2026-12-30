#!/bin/sh
# Run once, on the Mac: gives GitHub the keys and starts the first look. Run it again to change the Polymarket key.
# The keys go from here straight into the repository's secrets: nobody can read them there, only its jobs can use them.
set -e; cd "$(dirname "$0")"; umask 077
repo=$(gh repo view --json nameWithOwner --jq .nameWithOwner)
echo "Make a NEW key for this site at https://polymarket.us/developer, so that you can take it back without stopping the bots."
printf 'Key ID: '; read -r id
printf 'Secret key (stays invisible): '; stty -echo; read -r secret; stty echo; echo
[ -n "$id" ] && [ -n "$secret" ] || { echo "both are needed, nothing was changed"; exit 1; }
[ -s .site_key ] || python3 -c 'import secrets; print(secrets.token_urlsafe(32))' > .site_key
SITE_KEY=$(cat .site_key); export SITE_KEY
POLYMARKET_KEY_ID=$id POLYMARKET_SECRET_KEY=$secret uv run -q --with cryptography==51.0.1 python3 -c '
import os, exchange
exchange.Account(os.environ["POLYMARKET_KEY_ID"], os.environ["POLYMARKET_SECRET_KEY"]).cash()' 2>/dev/null ||
  { echo "Polymarket does not accept this key, nothing was changed"; exit 1; }
printf %s "$id" | gh secret set POLYMARKET_KEY_ID -R "$repo"
printf %s "$secret" | gh secret set POLYMARKET_SECRET_KEY -R "$repo"
printf %s "$SITE_KEY" | gh secret set SITE_KEY -R "$repo"
if ! git ls-remote --exit-code -q origin state >/dev/null; then
  uv run -q --with cryptography==51.0.1 python3 -c '
import json, poll
open("state", "wb").write(poll.seal(poll.state_key(), json.load(open("seed.json"))))'
  sh keep.sh; rm state
fi
gh workflow enable poll.yml -R "$repo"; gh workflow run poll.yml -R "$repo"
echo; echo "Done. The site updates itself in a minute or two, then every 30 minutes:"
gh api "repos/$repo/pages" --jq .html_url
echo "This code opens the list of all your deposits there, keep it secret: $(uv run -q --with cryptography==51.0.1 python3 -c 'import poll; print(poll.code("owner"))')"
