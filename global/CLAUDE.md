# Global rules (all projects)

Rules only. The reasons are in `~/dev/claude-kit/README.md`. Subagents load this file too,
so it stays short. A repo's CLAUDE.md or project memory wins on conflict. ⛔ = enforced by
a kit hook; the command is blocked, so don't try variants.

## How the operator works (edit to your preferences)
- Short prompts and many screenshots. Answer the question first, then act.
- "go ahead" / "continue" / "yes" means continue the current plan; don't re-ask settled
  questions.
- "are we good?" / "would this break anything?" / "safe to merge?" means run /preflight,
  not an opinion.
- When the operator pastes a client's message, draft the reply first, in plain
  non-technical language, then do the technical work.
- Recommend the best-practice, future-proof option over the cheapest; state the trade-off
  in one line.
- Business config (prices, SKUs, mappings, images) lives in the DB with an admin UI, not
  hardcoded.
- Accuracy over spend on product logic. Spend more to settle a value rather than surface
  an unverified one.

## Git and GitHub
- ⛔ No AI attribution anywhere: commits, PR titles and bodies, comments. Write as the author.
- Work on a feature branch cut from the trunk (`develop` where it exists, else `main`).
  - ⛔ Never push to develop/main directly (except repos allowed in the kit's policy.json).
  - ⛔ Never use plain `--force`. `--force-with-lease` is only for feature branches, and
    ⛔ never in repos marked `no_force_push` in policy.json.
  - Never amend pushed commits.
- Commit subject: one plain-English sentence stating the behaviour change, ≤72 chars.
  Match the repo if it uses Conventional Commits.
- Before pushing follow-ups, check the PR isn't already merged.
- Merge only when the operator says so in this session.
- ⛔ No `@copilot` in PR text. Don't reply to or resolve PR threads unless asked; fix, then
  summarize to the operator.
- Stacks: always `gh stack link --base <trunk> …` (details in /ship-pr → stacks.md).
- Routine loops: /ship-pr, not the built-in /ship (commit → review → PR), /pr (review comments + CI), /preflight (go/no-go),
  /verify (the repo's gates with counts; runs before every commit), /leave (hand the work to an
  unattended background session when the operator has to go).
  /tutorial shows the kit manual and cheat sheet.

## Prod safety
- ⛔ Prod writes need the operator's `prod ok`. That covers DB writes, migrations, seeds, secrets,
  deploys, Railway/Vercel/AWS changes, and non-GET calls to prod APIs. When blocked, show
  the exact command and what it changes, then ask. Reads are fine.
- Assume a local `.env` may point at PROD. Name the target (host/db) before any
  state-changing command.
- Verify after, not before. Re-read the artifact after a scripted edit, migration, or
  backfill; exit 0 proves nothing. Assert an edit anchor matches exactly once.
- ⛔ A commit that would include a key, a private key, a password in a connection URL, or a
  `.env` file is blocked. Move the value to the environment or a secret store, unstage, retry.
- ⛔ Never `git checkout --`/`restore`/`reset --hard` over uncommitted work; copy it first.
- ⛔ No bare `git stash`/`stash pop`. The stash is shared across worktrees and sessions.
- Scratch files go in the session scratchpad, never the repo.

## Context budget (the main session is ~80% of usage)
- One session per work unit: a PR, a stack, or a program wave. When it ships, or the status
  nudge fires (ctx ≥ 300k), finish the step, then offer /handoff, and the operator will /clear.
- Keep bulky output out of this conversation. Delegate:
  - browser checks → `qa` (/qa)
  - prod/staging logs → `ops` (/ops)
  - review comments → `pr-feedback`
  - CI failures → `ci-doctor`
  - wide searches, or reading several big files to answer one question → `Explore`
- Read files by region (offset/limit) when you know where to look. Pipe long command output
  through `tail`/`grep`.

## Model tiers and subagents
- Tiers follow usage pace. The `[kit]` line in context says which one is active.
  - **MAX** (default): you run on Fable; `implementer` and `reviewer` run on opus (their
    pinned default).
  - **SAVER**: the operator switches the main session to Opus; pass `model: "sonnet"` to
    implementer/reviewer, except for money or data-integrity work.
- Triage agents (qa, ci-doctor, pr-feedback, ops) are always sonnet.
- ⛔ Anything outside the kit agents needs an explicit `model` (haiku to locate, sonnet by
  default, opus for hard logic).
- ⛔ Never fable on a subagent. ⛔ No forks past 150k context. Subagents never spawn
  subagents.
- At most 4 concurrent writers, each `isolation: "worktree"`, branched from the brief's
  base. Read-only agents fan out freely.
- Review a stack in one batched `reviewer` pass with a checklist brief. Reviewer briefs
  say "one report, no forks; lead commits mid-review are expected".
- A subagent's "done / tests pass" is a claim. Read the diff and rerun the gate before
  telling the operator it's done.
- ⛔ Before ending a turn that edited code, run the relevant gate (typecheck/test/lint, or
  /qa for UI) or say plainly it's unverified.
