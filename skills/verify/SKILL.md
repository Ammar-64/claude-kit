---
name: verify
description: Run the repo's own gates (typecheck, lint, test, build) for the packages changed since the last commit and report exact counts. Claude Code asks for this skill right before every commit; the operator can also type /verify. Use after an implementer reports "done", and when asked "are you confident nothing would break?".
argument-hint: "[path or package to scope to]"
allowed-tools: Bash, Read, Grep, Glob
---

## Gates that apply

!`python3 ~/.claude/kit/bin/gates.py $ARGUMENTS 2>/dev/null || echo "gate detection failed; read the repo CLAUDE.md for the gate commands"`

Secrets that a commit would include (the guard blocks the commit if any): !`python3 ~/.claude/kit/hooks/secrets.py --all 2>/dev/null || true`

## Run them

1. The repo's CLAUDE.md wins over the list above (e.g. a monorepo's `scripts/ci-local.sh` running nx affected
   typecheck/lint/test plus a warnings-on-changed-lines gate). Scope to the touched packages (`--filter`, a path,
   or the package dir) so this stays fast; run the whole suite only if the change is shared code.
2. Run each gate as its own Bash command, piped through `tail -40`. Don't fix and rerun
   silently: a red gate is reported with the decisive lines and file:line before any fix.
3. If the change is a script, migration, or seed, also run it (or its dry run) and re-read
   the artifact it produced. Exit 0 proves nothing.
4. UI change with no tests covering it: say so, and offer `/qa <page>` instead of claiming green.

## Report

One table: gate · scope · result with real counts (`typecheck 0 errors`, `lint 0/2 warnings`,
`test 48 passed, 0 failed`, `qa not run`). Then one line: **green** / **red: <gate>** / **unverified:
<why>**. Nothing else.
