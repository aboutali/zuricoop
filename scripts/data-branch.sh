#!/usr/bin/env bash
# Keep scraper state on the orphan branch "data", checked out as a worktree in ./data.
#   scripts/data-branch.sh pull          # check out (or create) the data branch in ./data
#   scripts/data-branch.sh push <label>  # commit changes in ./data and push them
set -euo pipefail

BRANCH="${ZURICOOP_DATA_BRANCH:-data}"
DIR="${ZURICOOP_DATA_DIR:-data}"

git config user.name  >/dev/null || git config user.name  "zuricoop-bot"
git config user.email >/dev/null || git config user.email "zuricoop-bot@users.noreply.github.com"

pull() {
  if git ls-remote --exit-code --heads origin "$BRANCH" >/dev/null 2>&1; then
    git fetch --depth=1 origin "$BRANCH"
    git worktree add -f -B "$BRANCH" "$DIR" "origin/$BRANCH"
  else
    git worktree add -f --detach "$DIR"
    (cd "$DIR" && git checkout --orphan "$BRANCH" && git rm -rqf . && git clean -fdq)
  fi
}

push() {
  local label="${1:-update}"
  cd "$DIR"
  git add -A
  if git diff --cached --quiet; then
    echo "data: no changes"
    return 0
  fi
  git commit -qm "data: $label $(date -u +%Y-%m-%dT%H:%MZ)"
  for attempt in 1 2 3 4; do
    if git push -q origin "HEAD:$BRANCH"; then
      return 0
    fi
    echo "push failed (attempt $attempt), rebasing on the remote branch"
    git pull -q --rebase -X theirs origin "$BRANCH" || true
    sleep $((attempt * 5))
  done
  echo "data: push failed" >&2
  return 1
}

case "${1:-}" in
  pull) pull ;;
  push) shift; push "$@" ;;
  *) echo "usage: $0 pull | push <label>" >&2; exit 2 ;;
esac
