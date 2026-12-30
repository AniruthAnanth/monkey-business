#!/bin/sh
# Puts the encrypted file "state" on the branch of the same name, always as its only commit
set -e
bot="41898282+github-actions[bot]@users.noreply.github.com"
export GIT_AUTHOR_NAME=poll GIT_AUTHOR_EMAIL="$bot" GIT_COMMITTER_NAME=poll GIT_COMMITTER_EMAIL="$bot"
tree=$(printf '100644 blob %s\tstate\n' "$(git hash-object -w state)" | git mktree)
git push -q -f origin "$(git commit-tree "$tree" -m state):refs/heads/state"
