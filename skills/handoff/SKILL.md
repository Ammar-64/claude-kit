---
name: handoff
description: Save where this session stands so a fresh session continues without losing context, then tell the operator to /clear. Use when a PR or stack ships, when a wave of a program ends, when the status line shows a large context, or when the operator asks "if I start a new session would the context move there?".
---

## Inputs

- Handoff file for this repo + branch: !`python3 ~/.claude/kit/hooks/handoff_path.py`
- HEAD and tree: !`git log --oneline -1 2>/dev/null; git status --short 2>/dev/null | wc -l | xargs echo "dirty files:"`
- Open PRs by the operator here: !`gh pr list --author @me --state open --json number,title,headRefName -q '.[] | "#\(.number) \(.headRefName) — \(.title)"' 2>/dev/null | head -12`

## Write it

If the file exists, read it first and **replace** it with the current truth. Don't
append; history lives in git and the PRs. Keep it to 60 lines or fewer:

```
# <repo> · <branch> — <objective in one line>
Updated <YYYY-MM-DD HH:MM> · HEAD <sha> · tree clean | N dirty (<files>)

## Shipped this session
- #<pr> <title> — merged <sha> | open, CI <state>

## In flight
- <what's half-done, with file:line; open PRs and their CI/review state>

## Decisions (not recorded in code or PR bodies)
- chose X over Y because Z

## Gotchas learned
- <what bit us; durable ones ALSO go into project memory>

## Next
1. <the single next action, concrete enough to do cold>
2. <then…>

## Needs the operator
- <approvals, `! <cmd>` to run, client questions, credentials>
```

Then:
1. Save durable facts (gotchas, decisions that outlive this branch, preferences) to project
   memory as usual. The handoff is for continuity; memory is for knowledge.
2. Reply in two lines: `Handoff saved → <path>`, then "Run /clear. The next session loads
   it automatically (SessionStart hook)."
