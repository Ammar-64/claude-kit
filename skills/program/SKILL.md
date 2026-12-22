---
name: program
description: Plan and run a multi-PR program (a phase, a wave plan, a new methodology version). Inventory first, then work packages with model routing, parallel implementers in worktrees, one batched review per stack, human gates, and a fresh session per wave. Use for "plan phase 2", "keep going until the whole plan is implemented", "let's do wave 3".
argument-hint: "<program name or goal>"
---

This codifies what worked in earlier multi-PR programs, and removes what made them expensive:
10–45-day sessions at ~1M context, and one reviewer per PR per round.

## 1. Inventory → plan (one session)

- Read the source material (spec, docs, the current code on the trunk). Write
  `~/.claude/plans/<program>-inventory.md`: what exists and what the spec asks for. Keep it
  read-only.
- Write `~/.claude/plans/<program>.md`:
  - operating rules (accuracy first; gates stay human; never deploy during a live intake;
    whatever the repo adds)
  - blockers that need the operator or the client (missing docs, methodology questions), numbered
  - work packages, one table row each:

    `WP-n · scope · kind (logic | plumbing) · depends-on · gate/eval · est.`

  - critical path, and what can start now
  - risks to keep visible (paid evals and their budget, migrations touching signed/prod rows,
    the next migration slot)
- Get the operator's go. Put blockers and decision questions to the operator in one batch, not one at a time.

## 2. Execute in waves (one session per wave)

- A wave is up to 4 independent WPs. Brief each as an `implementer` with `isolation:
  "worktree"`. The brief carries base branch, branch name, scope, success condition, gates,
  and the exact files. Model follows the tier (CLAUDE.md): `implementer` runs opus by
  default; in SAVER pass `sonnet` for plumbing WPs, never for money or data-integrity ones.
  - Read-only exploration fans out freely (`Explore` with model haiku or sonnet).
  - Never more than 4 concurrent writers. On one shared worktree, about 30 agents thrashed
    the tree and hit rate limits.
- Verify each WP yourself: read the diff, rerun its gates. An implementer's "done" is a claim.
- Open the wave's PRs as one stack (`/ship-pr` → stacks.md). Then **one** `reviewer` for the
  whole stack, with a checklist brief: 3–6 named probes, mutations only on new clauses,
  "one report, no forks". Fold the MUST-FIXes in, then re-review only what changed.
- Update the plan file: WP status, PR numbers, merged SHAs, measured eval results (report
  causes separately: code vs key vs scorer).
- Merges and paid evals wait for the operator's go. Gates stay human.
- **End of wave → `/handoff` → /clear.** The next wave starts fresh from the handoff and
  the plan file. Don't carry a wave's context into the next.

## 3. Close

Every WP is merged or explicitly deferred. The plan file is marked COMPLETE with the final
main SHA. Durable learnings go to project memory. Give the operator a short summary: shipped,
deferred, what needs them.
