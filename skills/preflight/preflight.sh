#!/usr/bin/env bash
# Mechanical merge/deploy facts for /preflight. Read-only; never prints secret values.
# Usage: preflight.sh [PR ...]   (defaults to the current branch's PR)
set -uo pipefail

prs=("$@")
if [ ${#prs[@]} -eq 0 ]; then
  n=$(gh pr view --json number -q .number 2>/dev/null) || { echo "no PR for the current branch"; exit 0; }
  prs=("$n")
fi

for pr in "${prs[@]}"; do
  gh pr view "$pr" --json number,title,state,isDraft,mergeable,mergeStateStatus,reviewDecision,baseRefName,headRefName,headRefOid,additions,deletions,changedFiles \
    -q '"#\(.number) \(.title)\n  state=\(.state) draft=\(.isDraft) mergeable=\(.mergeable) mergeState=\(.mergeStateStatus) review=\(if (.reviewDecision // "") == "" then "none" else .reviewDecision end)\n  \(.headRefName) -> \(.baseRefName) @ \(.headRefOid[0:9])  +\(.additions)/-\(.deletions) in \(.changedFiles) files"' 2>/dev/null \
    || { echo "#$pr: not found"; continue; }
  echo "  checks: $(gh pr checks "$pr" --json bucket -q 'group_by(.bucket) | map("\(.[0].bucket)=\(length)") | join(" ")' 2>/dev/null)"
  failing=$(gh pr checks "$pr" --json name,bucket -q '[.[] | select(.bucket=="fail") | .name] | join(", ")' 2>/dev/null)
  if [ -n "$failing" ]; then echo "  failing: $failing"; fi
  files=$(gh pr diff "$pr" --name-only 2>/dev/null)
  echo "  migrations/schema: $(printf '%s\n' "$files" | grep -E '(^|/)(migrations?|drizzle)/|schema\.prisma$|shared/schema\.ts$|\.sql$' | head -8 | tr '\n' ' ')"
  echo "  infra/deploy:      $(printf '%s\n' "$files" | grep -E '\.tf$|Dockerfile|docker-compose|railway\.(json|toml)|vercel\.json|\.github/workflows/|nx\.json|turbo\.json' | head -8 | tr '\n' ' ')"
  echo "  deps:              $(printf '%s\n' "$files" | grep -E '(^|/)package\.json$|pnpm-lock\.yaml$|pyproject\.toml$' | head -6 | tr '\n' ' ')"
  envs=$(gh pr diff "$pr" 2>/dev/null | grep -E '^\+[^+]' \
    | grep -oE "process\.env\.[A-Z0-9_]+|process\.env\[['\"][A-Z0-9_]+|get(OrThrow)?(<[^>]*>)?\(['\"][A-Z0-9_]+|os\.environ(\.get)?[\[(]['\"][A-Z0-9_]+|env\(['\"][A-Z0-9_]+" \
    | grep -oE '[A-Z][A-Z0-9_]{2,}$' | sort -u | tr '\n' ' ')
  echo "  env vars read in added lines: ${envs:-none}"
done
exit 0
