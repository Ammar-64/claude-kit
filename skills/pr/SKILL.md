---
name: pr
description: Work a PR's feedback loop end to end. Triage review comments (Copilot and humans), diagnose failing checks, resolve conflicts or a stale base, fix what's valid, and push. Use for "check the review comments on the pr", "ci failed", "two prs haven't passed ci", "check the merge conflict", "rebase with develop".
argument-hint: "[PR numbers — defaults to this branch's PR]"
---

## State

!`gh pr view $ARGUMENTS --json number,state,mergeable,mergeStateStatus,reviewDecision,headRefName,baseRefName,headRefOid -q '"#\(.number) \(.state) \(.headRefName)→\(.baseRefName) @\(.headRefOid[0:9]) mergeable=\(.mergeable)/\(.mergeStateStatus) review=\(if (.reviewDecision // "") == "" then "none" else .reviewDecision end)"' 2>/dev/null || echo "no PR found for: $ARGUMENTS"`
!`gh pr checks $ARGUMENTS --json name,bucket -q 'group_by(.bucket) | map("\(.[0].bucket)=\(length)") | join(" ")' 2>/dev/null || true`

## Loop

1. **Merged already?** Then say so. Fixes go on a new branch and a new PR (`/ship-pr`). Stop
   unless the operator asks for that.
2. **Collect in parallel** (one message, both agents):
   - `pr-feedback`: repo, PR number(s), "classify every unresolved thread and comment against HEAD".
   - `ci-doctor`: only if any check is `fail`. Give the PR number(s).
3. **Fix.**
   - VALID items: do small ones yourself. For a large or multi-file item, brief an
     `implementer`.
   - CAUSED CI failures: fix at the root; never skip or disable the check.
   - FLAKY/INFRA: `gh run rerun <id> --failed` once.
   - PRE-EXISTING: tell the operator; don't fix unrelated breakage in this PR unless asked.
4. **Behind base or conflicted.** `git fetch origin && git merge origin/<base>`, then resolve.
   - Rebase only if the branch was never pushed.
   - Repos marked `no_force_push` forbid force pushes even with lease, so merge there.
   - Stacks: `gh stack sync`.
5. **Verify and push.**
   - Re-run the gates for the touched packages and give counts.
   - Commit subject describes the fix in plain English ("Read the per-record results the API
     returns").
   - Push.
   - Don't reply to, resolve, or @mention anything on GitHub.
6. **Report** as a table: comment/check → fixed in `<sha>` · disagree (one-line why) ·
   needs the operator. Then the current check state.
