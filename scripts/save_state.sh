#!/bin/sh
# Save data/agent.db to the private state repository cloned in state-repo/.
# Safe to run twice: with no new data it commits nothing.
set -eu

cp data/agent.db state-repo/agent.db
cd state-repo
git add agent.db
if git diff --cached --quiet; then
  echo "No database changes to commit."
else
  git -c user.name="OCaml Agent" -c user.email="agent@ocaml-opportunity.local" \
    commit -m "Update agent.db from GitHub Actions run"
fi
# Also sends a commit that an earlier attempt could not push.
git push
