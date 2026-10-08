# claude-kit: the operator's Claude Code setup

An orchestration layer for one person running several live codebases with Claude Code: short
conversational prompts, a PR → CI → review → merge → deploy loop, and prod ops from the same chat.
CLAUDE.md holds the rules; this file holds the reasons. Built for the author's setup; `policy.json`
and the "How the operator works" section of `global/CLAUDE.md` are the parts to make yours.

## Why: what the transcripts showed (Jun–Sep 2026, last 40 sessions)

| Measured | Value | What it means |
|---|---|---|
| Main-session context tokens | **26.7B** (Fable/Opus) | 82% of all usage |
| Subagent context tokens | 6.0B, of which **4.2B on Opus/Fable** | unpinned agents inherited the main model |
| Main turns run with >300k context | **70%** (35% >600k) | every turn re-reads all of it |
| Session length | 10–45 days, up to 14 compactions | marathon sessions, not work units |
| Largest tool output source | browser tools: 74MB into the main context | screenshots and DOM dumps, avg 113KB each |
| Top repeated prompts | "check the review comments on the pr" (126), merge/push/CI (700+), "are we good / would this break" (200) | the same loops, retyped |
| `/model` switches, `/rate-limit-options` | 72, 2 | quota pressure |

The shared "orchestration kit" we looked at optimizes the 18% (subagents) and adds a lot of
bureaucracy. This kit goes after the 82%: session lifecycle and keeping bulk out of the main
context. It pins models as a side effect, and turns the rules that kept being broken into
hooks.

## Design principles

1. **The main session is the cost.** End sessions at work-unit boundaries (`/handoff` →
   `/clear`, auto-reloaded). Show context and quota at all times (status line).
2. **Bulk goes to cheap agents that return verdicts.** Browser QA, logs, CI logs, and PR
   comment triage run on Sonnet and return under 500 words.
3. **Rules that were broken become hooks.** Memory and CLAUDE.md are requests. The
   `guard.py` hooks are enforcement. Every rule cites the incident behind it.
4. **Your loops are skills.** `/ship`, `/pr`, `/preflight`, `/handoff`, `/qa`, `/ops`,
   `/program`. Shell-injected facts are gathered before Claude reasons.
5. **No bureaucracy.** No buckets, no six-section briefs, no refuter on every change. You
   talk the way you already do.

## What's in it

| Piece | Does | Why (evidence) |
|---|---|---|
| `hooks/guard.py` (PreToolUse Bash) | Blocks AI attribution, pushes to develop/main, plain `--force`, force pushes in repos marked no_force_push, `checkout --`/`reset --hard` over uncommitted work, bare `stash`/`pop`, `dev-stop.sh` without `--keep-data`, raw compose / `-u root` / host install in repos using the worktree dev-stack convention, and prod writes (DB, AWS, Railway, Vercel, prod APIs, Stripe live keys). Read-only agents can't commit or write. A `git commit` whose diff carries a key, private key, password URL or `.env` file is blocked (`hooks/secrets.py`). | Memories: attribution needed a history rewrite; `git checkout --` wiped 4 fixes; local `.env` is PROD; drizzle push dropped a prod CHECK; ECS secret ordering; `@copilot` pushes. The replay caught `dev-stop.sh` without `--keep-data` 4× and prod fulfillment-API DELETEs. |
| `prod ok` approval | Prod-class blocks pass for one turn when your latest typed message says `prod ok` as an answer ("is prod ok?" doesn't count). | You ran prod migrations on purpose ("merge psql -f migrations/0148"). The guard should ask, not stop you. Claude can't type your messages; subagents never inherit the approval. |
| `hooks/agent_guard.py` (PreToolUse Agent) | Every subagent gets a chosen model. No fable subagents, no nesting, no forks past 150k context. | 4.2B subagent tokens ran on Opus/Fable. A reviewer forked itself 3× and raced the lead. |
| `hooks/session_start.py` + `/handoff` | Handoffs live at `~/.claude/handoffs/<repo>/<branch>.md` (outside git) and load automatically on start, `/clear`, or resume. | "If I start a new session, would the context move there?" (asked repeatedly) |
| `hooks/context_nudge.py` | Tells you when a session has grown expensive, in cost terms ("~7× a fresh session per message"): first at 300k, then every +100k, firmer from 500k; 200k / +75k in SAVER tier. Claude is told to offer `/handoff` only after the current step. | 70% of turns above 300k; your fresh sessions start at ~60k |
| `statusline.py` | `model │ repo ⎇ branch │ PR #n state │ ctx 412k │ 5h 41% 7d 63%` | The two numbers that decide your usage, always visible |
| Agents | `qa`, `ops`, `ci-doctor`, `pr-feedback`: Sonnet, read-only (enforced). `reviewer`: Opus/high, batched, a checklist built from your real defects. `implementer`: Opus/high, the only writer. All of them read the repo's memory index first. | Quality where it matters, Sonnet where it's triage. Subagents don't receive auto memory, so they'd miss the repo's gotchas. |
| Fable when there's headroom | The status line snapshots your 5h/7d usage. The `claude` launcher (`--shell`) starts on `fable[1m]` while weekly usage is on pace, else `opus[1m]`. `model_advisor.py` tells Claude the tier (MAX: opus agents; SAVER: sonnet agents) and tells you when a `/model` switch is due. | Rate limits never trigger `fallbackModel`, and hooks can't switch models, so this is the most automation available. |
| `hooks/verify_gate.py` (Stop) | If code was edited since your message and no test/typecheck/lint/build/QA ran afterwards (or the edited script was never run), Claude gets one more turn to verify, or must say it's unverified. It never loops. | "are you confident nothing would break?" (200×). The replay shows it fires on 9% of code-edit turns (1% of all turns). |
| `qa` owns its browser | Playwright runs inline in the qa agent (headless, isolated); the plugin is disabled in the main session. | Browser output was the largest context bloat |
| Skills | `/ship`, `/pr`, `/preflight`, `/verify`, `/handoff`, `/qa`, `/ops`, `/program`, `/tutorial` (manual + cheat sheet; offline copy in `docs/manual.html`) | Your most repeated prompts. `/verify` is also what Claude Code (2.1.286+) runs on its own right before any commit, so gates run even outside `/ship`. |
| `global/CLAUDE.md` | ~1k tokens of rules. The gh-stack reference moved into `/ship`. | Every subagent pays for every line |
| `/leave` + `bin/leave.py` | "I have to go, keep working on this": writes the handoff as a numbered plan, then starts a fresh `claude --bg` session on the branch that loads it through the SessionStart hook and runs under the same guards. It never merges, deploys or touches prod, stops at the first ambiguity, chains at most 3 hops, and refuses when usage is near the limit. The next session on the branch is told about it (id, state, logs/attach/stop). | Unattended work has to be safe by construction: the guard, the verify gate and the hop cap are what make leaving possible. |
| `policy.json` | Per-repo facts: direct-push repos, a team no-force rule, prod DB markers, prod API hosts | Edit without touching code |

## Day to day

| You type | What happens now |
|---|---|
| "commit, push and pr" | `/ship`: branch check → gates with counts → deliberate staging → plain-English commit → `reviewer` on non-trivial diffs (MUST-FIXes folded in) → PR with deploy notes |
| "check the review comments on the pr" | `/pr`: `pr-feedback` and `ci-doctor` in parallel → fixes → push → table |
| "are we good? should I merge?" | `/preflight`: scripted facts (CI for the exact SHA, migrations, env vars in the diff) → GO/NO-GO table |
| "check the logs" / "how's the live app?" | `/ops` in a read-only Sonnet agent |
| "does the page look right?" | `/qa` in a Sonnet agent; you get a table and screenshot paths |
| "plan phase 2" / "do wave 3" | `/program`: plan file, ≤4 worktree implementers, one reviewer per stack, fresh session per wave |
| Claude wants to write to prod | Blocked. Claude shows the exact command; you reply `prod ok` (or run `! <cmd>`) |
| "I have to go, keep going on this" | `/leave`: handoff written as a plan → background session on the branch → `claude logs/attach/stop <id>` to watch it |
| PR merged / ctx ≥ ~350k | Claude offers `/handoff` → you `/clear` → the next session starts with the handoff |

## Install, test, uninstall

```bash
python3 tests/test_hooks.py        # 167 cases: everyday commands, incidents, tiers, advisor, verify gate, review regressions
python3 tests/test_kit_files.py    # frontmatter vs the documented fields, read-only enforcement
python3 tests/test_install.py      # install → reinstall → uninstall on a sandbox copy of ~/.claude
python3 tests/replay_history.py    # replay your last 40 sessions' Bash commands through the guard
python3 tests/replay_verify.py     # replay past turns through the verify gate
python3 bin/pick_model.py --explain  # which model a new session would start on, and why
python3 bin/usage_report.py          # before/after the install: context per call, long-session share, agent models, denials

python3 install.py                 # dry run
python3 install.py --apply --shell # backs up, symlinks, merges settings, adds the `claude` launcher to ~/.zshrc
python3 install.py --uninstall     # removes links and hooks, restores the files and prior settings values
```

The settings merge touches only `env` (spawn depth 1, subagent model sonnet), `attribution`
(commit, PR and session link all hidden), `hooks`, `statusLine`, `subagentStatusLine`, `model` (`fable[1m]`), and the playwright plugin flag. Your auto-mode config,
permissions, and other plugins are untouched (verified by `test_install.py`).

## Tuning

- **Guard false positive?** `~/.claude/kit-state/guard.log` records every deny and approval.
  Adjust `policy.json`, or the rule in `guard.py`, then run `replay_history.py`.
- **New prod database or API:** add a regex to `prod_db_markers` / `prod_api_hosts`.
- **A repo where pushing main directly is fine:** add `"direct_push": ["main"]`.

## Deliberately left out

- **Buckets, STATE/INDEX files, briefs as files.** That's bureaucracy on the expensive
  model, and you work conversationally. Plan files are used only for programs, where you
  already used them.
- **A refuter on every change.** The reviewer runs once per stack, and on money/data paths
  via `/preflight`.
- **A custom haiku "scout".** The built-in Explore skips CLAUDE.md (cheaper). The agent
  guard makes you pass it a model.
- **`memory:` on agents.** It needs write tools on read-only agents. `ops` reads the project
  memory directly instead.

## Known limits

- The guard is a seatbelt, not a sandbox. A script that shells out (`python -c
  "subprocess…"`) can get past it. It catches the commands Claude actually runs, which is
  where the incidents came from.
- `protected-push` uses the branch checked out when the command runs. The replay uses
  today's branches, so its protected-push count is approximate.
- `prod ok` approves everything in that turn, not a single command. Say it only after seeing
  what Claude proposed.
- The `qa` agent's inline Playwright needs `npx`. If the browser tools fail, re-enable the
  plugin (`enabledPlugins`); the agent accepts either tool namespace.


## Keeping up with Claude Code

Checked against 2.1.295 (2026-10-08). What the kit uses that arrived after it was built, and
what was checked and left alone:

- `attribution.sessionUrl: false` (2.1.281): the old `{commit, pr}` form left the session-link
  trailer on for cloud and Remote Control sessions.
- A skill named `verify` (2.1.286) is run by Claude Code itself before every non-docs commit.
  `/verify` detects the repo's gates (`bin/gates.py`: workspace package scripts, Nx affected,
  `scripts/ci-local.sh`, Makefile, pytest/ruff/mypy) and reports counts.
- `omitClaudeMd: true` (2.1.271) on `qa` and `pr-feedback`: they return reports to the lead,
  so the ~1k tokens of global rules bought nothing per spawn. `ops` and `ci-doctor` keep it
  (repo CLAUDE.md names services, scripts and log locations they need).
- SessionStart `sessionTitle`: a session that starts or resumes on a handoff is named after it, so
  `/resume` and the agents list show "repo · branch — objective" instead of the first prompt. (Titles
  are ignored after `/clear`, and a title you set yourself is kept.)
- `subagentStatusLine`: model and context size per running subagent, so an agent on the wrong
  model is visible while it runs, not in next month's usage report.
- Left alone, on purpose: `fallbackModel` still never triggers on rate limits (docs: "rate-limit
  … errors never trigger a switch"), so the launcher stays. `onFailure: "block"` (2.1.295) would
  make the guard fail closed; it's a day-old flag with no docs page yet, revisit. `PreModelSwitch`
  could block `/model fable` in the SAVER tier, but the tier is advice, not policy.
- `claude --bg` (background sessions with `attach`, `logs`, `stop`) is what `/leave` builds on.
- Worth running occasionally: `/doctor prompt-audit` (2.1.283) over CLAUDE.md, skills and
  agents, and `/skill-doctor`.

## Review log

- **2026-09-14, independent code review (high effort):** 10 findings, all confirmed and fixed, each
  with a regression test (`R1`–`R10` in `tests/test_hooks.py` and `tests/test_install.py`).
  - SQL on psql's stdin (heredoc, `< file`, pipe) bypassed the prod-DB rule
  - `2>/dev/null` made a prod AWS write look like staging
  - `vercel --scope x --prod` and `curl -sX DELETE` / `--request=POST` weren't parsed
  - "is prod ok?" counted as approval
  - the model advisor crashed when a usage window was missing
  - uninstall restored a stale backup; `--shell` crashed on a fresh machine
  - `stash drop <ref>` was blocked; `checkout -f` / `switch --discard-changes` weren't

  The replay then caught two problems in the fixes themselves, both also fixed and tested:
  heredoc SQL was being attributed to psql when it belonged to `cat > file.sql`, and a
  redirect from a FIFO or `/dev/tty` could hang the guard (`R11`). After the fixes, all 52
  prod-DB blocks in the 20,833-command replay are real writes.
