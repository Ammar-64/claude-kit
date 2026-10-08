---
name: ship
description: Commit, review, push and open (or update) the PR for the current work, stack it when asked, and report CI. Use for "commit, push and pr", "open a pr", "ship it", "push if all is good", "stack this as well".
argument-hint: "[stack] [draft] [notes for the PR body]"
---

## Where we are

!`git status --short --branch 2>/dev/null | head -30`
!`git log --oneline -5 2>/dev/null`
!`gh pr view --json number,state,baseRefName,isDraft,url -q '"PR #\(.number) \(.state) → \(.baseRefName) \(.url)"' 2>/dev/null || echo "no PR for this branch yet"`
!`git ls-remote --heads origin develop 2>/dev/null | grep -q . && echo "trunk: develop" || echo "trunk: main"`

## Steps

1. **Branch.** If you're on the trunk (develop/main), or on a branch whose PR is MERGED,
   first create `<type>/<short-slug>` from `origin/<trunk>` and move the work there. Never
   push follow-ups to a merged PR's branch.
2. **Gates.** Run the pre-PR gates for the packages you touched: whatever the repo CLAUDE.md
   documents (e.g. `./scripts/typecheck.sh`, lint with warnings as errors on changed lines;
   others: `typecheck`/`check`, `lint`, `test` scoped with `--filter`). Report exact counts.
   A red gate stops here: fix it, or tell the operator it's red and why.
3. **Stage deliberately.** Stage only this change's files. Look for strays before committing:
   screenshots, `.env*`, scratch scripts, `nohup.out`, `*.log`. Never `git add -A` blind.
4. **Commit.** Subject: one plain-English sentence describing the behaviour change, ≤72 chars
   ("Stop an invoice being raised for an order already paid by card"). Use Conventional
   Commit prefixes only if the repo's `git log` does. The body says why, if not obvious. No
   AI attribution.
5. **Review** (before anything leaves the machine).
   - Skip it for trivial changes: docs, copy, or config only, or under ~30 changed lines
     with no logic. Say "no review: trivial" in the output.
   - Otherwise spawn one `reviewer` on `git diff origin/<trunk>...HEAD` with 3–6 probes
     picked from what changed (money, tenant scoping, migrations, silent failure, tests
     that can't fail). Add "one report, no forks".
   - If this branch is part of a stack that's still growing, review once when the stack
     is complete, not per PR.
   - Fix every MUST-FIX, rerun the gates, and commit the fixes. Re-review only if a fix
     changed logic, and at most once. Pass NOTED items to the operator in the output.
   - Run REQUESTED MUTATIONS yourself (back the file up with `cp`, break it, watch the
     test fail, restore from the copy).
   - Keep the review out of the PR: no "reviewed by" lines in commits or the PR body.
6. **Push.** `git push -u origin HEAD`.
7. **PR.** `gh pr create --base <trunk> --title "<subject>" --body …` with:
   - **What changed:** 2–5 bullets
   - **Why**
   - **How verified:** commands and counts
   - **Deploy notes:** migrations, env vars, ordering, anything the operator must do
   No AI mention. For an existing PR, push and update the body if the scope changed.
8. **Stack** (only if asked, or the branch builds on another open PR): follow
   [stacks.md](stacks.md). Always pass `--base <trunk>`.
9. **CI.** Don't sit watching. Report the PR URL and that checks are running. If the operator
   asks, or checks fail, run `/pr` (it uses `ci-doctor`).

Output: PR link(s), gates with counts, the review verdict (or why it was skipped), deploy
notes, and anything not done.
