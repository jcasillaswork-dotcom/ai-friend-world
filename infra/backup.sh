#!/usr/bin/env bash
# Backs up the world to its private GitHub repo.
# The databases are saved as readable .sql text next to each state.db, then everything is committed and pushed.
set -euo pipefail
WORLD="$(cd "$(dirname "$0")/.." && pwd)"
cd "$WORLD"

# Safety: never back up secrets
for secret in .env .keys; do
  if git ls-files --error-unmatch "$secret" >/dev/null 2>&1; then
    echo "STOP: $secret is tracked by git. Remove it with: git rm -r --cached $secret" >&2
    exit 1
  fi
done

# Safe text copy of each entity's memory, even while it is in use
for db in entities/*/state.db; do
  [ -f "$db" ] || continue
  tmp="$(mktemp)"
  sqlite3 "$db" ".backup '$tmp'"
  sqlite3 "$tmp" .dump > "${db%.db}.sql"
  rm -f "$tmp"
done

git add -A
if git diff --cached --quiet; then
  echo "No changes since the last backup."
else
  git commit -q -m "Backup $(date '+%Y-%m-%d %H:%M')"
fi
git push -q origin main
echo "Backup pushed to GitHub: $(git log -1 --format='%h %s')"
