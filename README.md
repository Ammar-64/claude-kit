# claude-kit

Hooks, agents, skills, a status line and a launcher that make [Claude Code](https://claude.com/claude-code)
cheaper to run and safer to leave alone. Built by one developer for their own work: several live
codebases, short conversational prompts, a PR → CI → review → merge → deploy loop, and production
operations from the same chat. Everything in it exists because something in that work went wrong
or got retyped too many times.

It is not a framework. There are no buckets, no six-section briefs, no reviewer on every edit.
You talk to Claude the way you already do; the kit enforces the rules you keep having to repeat,
keeps bulky output out of the expensive conversation, and ends sessions before they get costly.

## Start here

| You have | Do this |
|---|---|
| 5 minutes, nothing installed | `python3 demo/try_guards.py`: 16 commands an agent might run, and what the guard says to each. Needs Python and git only. |
| 15 minutes | [The tour](docs/tour.md): seven files in reading order, one idea each. |
| 30 minutes | [The sandbox](demo/README.md): install, run `demo/setup.sh`, and work in a small project with four mistakes waiting to happen. |
| Your own setup to build | [Take one piece](#take-one-piece). The smallest is a [40-line hook](examples/first-hook/README.md). |

Three questions are worth keeping in mind while you read. Which mistake made each rule? What
was left out on purpose? Which one piece would you put in your own setup?

## What it changed for the author

Measured over the 30 days before the install and the 24 days after (`bin/usage_report.py`):

| | before | after |
|---|---|---|
| main-session context tokens per day | 292M | 150M |
| median context per API call | 481k | 238k |
| calls made with more than 300k of context | 72% | 34% |
| calls made with more than 600k | 36% | 2% |
| context tokens per message typed | 10M | 4M |
| median session length | 2.8 days | 0.3 days |
| subagent tokens on the top-tier model | 99M | 0 |

The main session is where the money goes: every message re-reads the whole context, and the
author's sessions used to run for days. Same amount of work, half the tokens.

## How it works

1. **The main session is the cost.** Sessions end at work-unit boundaries. `/handoff` writes
   where things stand to a file outside the repo; `/clear`; the next session loads it on its own.
   A nudge says when a session has grown expensive, in plain terms ("each message now costs
   ~7× a fresh session"). The status line shows context size and quota at all times.
2. **Bulk goes to cheap agents that return verdicts.** Browser checks, production logs, CI
   failures and review-comment triage run in Sonnet subagents and come back as a short table.
   Screenshots and DOM dumps never enter the main context.
3. **Rules that were broken become hooks.** CLAUDE.md is a request. A PreToolUse hook is
   enforcement. Every guard rule cites the incident behind it.
4. **Your loops are skills.** "commit, push and PR", "check the review comments", "are we good
   to merge?" are each one command with the facts gathered by shell before Claude reasons.
5. **Quality where it matters.** Implementation and review run on Opus with high effort; the
   kit never lets a subagent inherit the top-tier model by accident.

## What you get

### Commands

| You type | What happens |
|---|---|
| "commit, push and pr" · `/ship-pr` | gates with counts → deliberate staging → plain-English commit → review of non-trivial diffs → PR with deploy notes |
| "check the review comments" · `/pr` | review threads and CI failures triaged in parallel → fixes → push → one table |
| "are we good? safe to merge?" · `/preflight` | GO / NO-GO from scripted facts: CI for the exact SHA, migrations, env vars read in the diff |
| "run the tests" · `/verify` | the repo's own gates for the packages that changed, with counts. Claude Code also runs it before every commit (2.1.286+) |
| "check the logs" · `/ops` | read-only investigation of Railway, Vercel, AWS and Sentry in a Sonnet agent |
| "does the page look right?" · `/qa` | a Sonnet agent drives a headless browser and returns a verdict table plus screenshot paths |
| "plan phase 2" · `/program` | multi-PR programs: plan file, up to four implementers in worktrees, one batched review per stack |
| `/handoff` then `/clear` | save state, start fresh; the next session loads it |
| "I have to go, keep working" · `/leave` | the handoff becomes a numbered plan and a background session picks it up under the same guards |
| `/tutorial` | the manual (`docs/manual.html`) and a cheat sheet |

### Guards (PreToolUse hooks, deny with a reason)

- **AI attribution** in commits, PR text or comments. Nothing that reaches GitHub mentions AI
  authorship; the attribution setting is also turned off.
- **Pushes** straight to `develop`/`main` (unless the repo is listed as solo), plain `--force`
  anywhere, `--force-with-lease` in repos marked `no_force_push`.
- **Losing work:** `checkout --`, `restore`, `reset --hard` over uncommitted changes; bare
  `stash`/`stash pop`; `clean -f`.
- **Secrets in a commit:** a `git commit` whose diff carries a cloud or payment key, a private
  key, a password inside a connection URL, or a `.env` file.
- **Production writes:** database DDL/DML, migrations and seeds against hosts matching your
  prod markers; AWS, Terraform, Railway and Vercel changes; non-GET calls to your prod APIs;
  Stripe live keys. These are *approvable*: Claude shows the exact command and you reply
  `prod ok` to let that turn through. A question ("is prod ok?") doesn't count, and subagents
  never inherit the approval.
- **Subagents:** every one gets an explicit model, none gets the top-tier model, none spawns
  further agents, none forks past 150k of context. Read-only agents cannot commit, push,
  install or write into the repo; scratch work under `/tmp` (a `git worktree add /tmp/<name>`
  copy, say) is allowed.
- **Unverified edits:** a Stop hook sends Claude back once if it edited code and ran no
  test, typecheck, lint, build or browser check afterwards. It must verify or say plainly that
  the change is unverified. It never loops.

### Agents

| Agent | Model | Role |
|---|---|---|
| `implementer` | Opus, high | the only agent that writes code; works from a brief, usually in its own worktree |
| `reviewer` | Opus, high | adversarial review of a PR or a whole stack in one pass, checklist built from real shipped defects |
| `qa` | Sonnet | browser checks with inline Playwright (headless, isolated) |
| `ops` | Sonnet | read-only production and staging investigation |
| `ci-doctor` | Sonnet | why a CI check failed and whether the PR caused it |
| `pr-feedback` | Sonnet | every review comment on a PR against the code at HEAD, as a numbered fix list |

All of them read the project's memory index first, since subagents don't receive it.

### Status line

```
Fable 5.1 │ shop ⎇ feat/checkout │ PR #252 approved │ ctx 212k │ 5h 29% 7d 59% │ ⇢ f00c5504 working 15m
```

Model, repo and branch, PR state, context size (amber at 200k, red at 400k), the two usage
windows that decide your week, and the unattended session if one is running. A second line
per running subagent shows its type, model, effort and context size.

### Usage tiers and the launcher

Rate limits never trigger Claude Code's `fallbackModel`, and hooks can't switch models, so the
kit does the next best thing. The status line snapshots your usage; the `claude` shell function
(installed with `--shell`) starts new sessions on the top-tier model while weekly usage is on
pace and on Opus otherwise, and a hook tells Claude which tier is active so it picks Sonnet or
Opus for subagents accordingly. Thresholds live in `hooks/lib.py`.

### Leaving work running

`/leave` writes the handoff as a numbered plan with a done condition per step, then starts a
`claude --bg` session on the branch. That session loads the handoff through the same
SessionStart hook, runs under the same guards, never merges or deploys, stops at the first
ambiguity or red gate, chains at most three times when its context fills, and refuses to start
when usage is near the limit. Watch it with `claude logs <id>`, join it with
`claude attach <id>`, stop it with `claude stop <id>`. The status line and the next session you
open in that repo both tell you it exists.

## Why each rule exists

Nothing here was designed up front. Each piece was added after the thing in the right-hand
column happened, and the code carries the same note next to the rule.

| Piece | What happened first |
|---|---|
| No AI attribution in commits or PR text | It reached GitHub once. Removing it took a history rewrite and a force push. |
| No push straight to `develop` or `main` | Work landed on shared branches without a PR. |
| No plain `--force` | It can overwrite commits you have not fetched. One team repo forbids force pushes outright. |
| No `checkout --`, `restore` or `reset --hard` over uncommitted work | A `git checkout --` wiped four finished fixes and reported success. |
| No bare `git stash` or `stash pop` | The stash is shared by every worktree and every session, so a pop can take another session's entry. |
| No secrets in a commit | Local `.env` files pointed at production, and production keys sat in working trees. A commit is the moment they would leave the machine. |
| Production writes need `prod ok` | A local `.env` pointed at production, and a schema push dropped a constraint there. |
| No `@copilot` in PR text | The mention starts the Copilot coding agent, which can push to the branch. |
| Read-only agents cannot write | A reviewer started helpers that raced the main session's commits. |
| Every subagent gets a chosen model | Agents with no model inherited the most expensive one. Most subagent tokens were spent there. |
| Verify before stopping | "Are you confident nothing would break?" was asked about 200 times, and one repo's docs listed tests as passing that nothing had run. |
| Browser checks run in their own agent | Screenshots and page dumps were the largest source of tool output in the main session. |
| `/handoff`, then `/clear` | Sessions ran for days, and every message re-read all of it. |

## Left out on purpose

- **A sandbox.** The guard reads the commands the agent runs. It does not contain them. See
  "Limits worth knowing".
- **State files, index files and written briefs for every task.** That is paperwork for the
  most expensive model to read on every message. Plan files exist only for multi-PR programs.
- **A reviewer on every change.** The reviewer runs once per PR or stack, and again on money
  and data paths through `/preflight`.
- **A custom search agent.** The built-in Explore agent already skips the rules file, which
  makes it cheaper. The guard only makes you give it a model.
- **Memory on agents.** It would need write tools on agents that are read-only by design. They
  read the project's memory index instead.
- **Rules nobody broke.** A rule with no incident behind it is a guess, and every line of the
  rules file is paid for on every message.

## Take one piece

You do not need the whole kit, and most of it is shaped by one person's work. These pieces
stand on their own, smallest first.

| Piece | Copy | What you get |
|---|---|---|
| The ⛔ habit | nothing | Mark the lines of your rules file that a hook also enforces. The agent then knows a block is deliberate and does not look for a way round it. |
| Your first guard | [`examples/first-hook/`](examples/first-hook/README.md) | A 40-line hook with three rules and a test. Add a rule each time something goes wrong. |
| Verify | `skills/verify/`, `bin/gates.py`, `hooks/secrets.py` | `/verify` finds the project's own test, lint and typecheck commands and reports real counts. Change the two `~/.claude/kit/` paths in the skill to where you put the scripts. |
| Handoff | `skills/handoff/`, `hooks/session_start.py`, `hooks/handoff_path.py`, `hooks/lib.py` | End a session at a natural break and have the next one pick up where it stopped. |
| A verdict agent | `agents/qa.md` or `agents/ci-doctor.md` | The pattern for keeping bulk out of the main conversation: a cheaper model reads everything and returns a short table. |

## Requirements

- Claude Code 2.1.286 or newer (the `verify` skill convention and `--bg` sessions).
- Python 3.10+, git, and the GitHub CLI (`gh`, logged in).
- macOS or Linux. The launcher is a zsh function; everything else is shell-agnostic.
- `npx` for the `qa` agent's Playwright. Optional.
- A Claude plan that reports rate limits to the status line (Pro or Max) for the usage tiers.
  Without it, the tier logic stays on the default.

## Install

```bash
git clone <this repo> ~/dev/claude-kit && cd ~/dev/claude-kit
python3 tests/test_hooks.py && python3 tests/test_kit_files.py && python3 tests/test_install.py
python3 install.py                  # dry run: shows every change it would make
python3 install.py --apply --shell  # backs up, symlinks, merges settings, adds the launcher to ~/.zshrc
```

What `--apply` does to `~/.claude`:

- Symlinks `CLAUDE.md`, `agents/*`, `skills/*` and `kit` into this checkout, so editing here is
  editing the live setup. Existing files are backed up first.
- Merges `settings.json`: the hooks, `statusLine`, `attribution` (all
  off), `model`, two `env` keys (subagent model `sonnet`, spawn depth `1`) and the Playwright
  plugin flag. Nothing else is touched; `tests/test_install.py` proves it on a sandbox copy.

```bash
python3 install.py --uninstall      # removes the links and hooks, restores the backed-up files and prior settings values
```

Updating an older copy: pull, then run `python3 install.py --apply` again. It links what is new
and removes the link a renamed skill leaves behind (`/ship` became `/ship-pr`).

## Make it yours

The kit ships with the author's habits in a few clearly marked places. Change them before
relying on it:

- **`global/CLAUDE.md`, "How the operator works."** How you phrase things, what "are we
  good?" means, how client messages are handled. Keep the file short: every subagent pays for
  every line.
- **`policy.json`.** Your repos: which ones allow pushing `main` directly, which forbid force
  pushes, the regexes that identify production databases and APIs. The examples are
  placeholders.
- **`agents/reviewer.md`.** The checklist is built from defects the author's repos shipped.
  Replace it with yours.
- **`hooks/guard.py`, `rule_dev_stack`.** Protects a specific Docker-worktree convention
  (`scripts/worktree-env.sh`, `dev-stop.sh --keep-data`). Inert in repos without it; delete it
  if you never will.
- **Thresholds.** Nudge points in `hooks/context_nudge.py`, tier lines in `hooks/lib.py`,
  status line colours in `statusline.py`, hop cap and quota stop in `bin/leave.py`.
- **Calibrate against your own history.** `tests/replay_history.py` runs every Bash command
  from your recent sessions through the guard and lists what it would have blocked.
  `tests/replay_verify.py` does the same for the verify gate. Tune before you trust.

## Tests

```bash
python3 tests/test_hooks.py        # 222 cases: everyday commands, incidents, tiers, nudge, verify gate, secrets, /leave
python3 tests/test_kit_files.py    # frontmatter against the documented fields, read-only enforcement, skill injections
python3 tests/test_install.py      # install → reinstall → uninstall on a sandbox copy of ~/.claude
python3 tests/test_demo.py         # the sandbox, every command in the walkthrough, and the starter hook
python3 tests/replay_history.py    # your last sessions' commands through the guard
python3 tests/replay_verify.py     # your past turns through the verify gate
python3 bin/usage_report.py        # before/after a date: context per call, long-session share, agent models, denials
python3 bin/pick_model.py --explain  # which model a new session would start on, and why
```

## Limits worth knowing

- **The guard is a seatbelt, not a sandbox.** It reads shell commands. A script that shells
  out, or an MCP tool that writes, goes around it. It catches the commands Claude actually
  runs, which is where the incidents came from.
- **`prod ok` approves the whole turn**, not one command. Say it only after reading what Claude
  proposed.
- **The guards fail closed, the rest fail open.** The two PreToolUse guards carry
  `onFailure: "block"` (2.1.295): if a guard can't start, times out or prints garbage, the call is
  blocked and the hook is named, so a moved python or a bad edit shows up at once. A bug inside a
  rule still lets the command through (`run_failing_open`). The nudge, advisor, session-start and
  verify hooks fail open.
- **Claude Code moves.** Session-title rules changed within a day of being adopted. The
  "Keeping up" section below records what was checked and when; repeat it monthly.
- **Background sessions** need a trusted workspace (run `claude` there once) and share the
  working tree with you. Don't switch branches under one.

## Keeping up with Claude Code

Checked against 2.1.327 (2026-11-18); before that 2.1.322 (2026-11-10, the Fable 5.2 release),
2.1.316 (2026-11-02) and 2.1.295 (2026-10-08). On 2026-12-22 the tests, the sandbox walkthrough
and the starter hook were run on 2.1.355; the changelog between the two versions has not been
worked through for this copy yet.

- A built-in `/ship` arrived (2.1.328–2.1.332) and takes the name, so the kit's loop is now
  `/ship-pr`. The installer removes the dead link the old name leaves in `~/.claude/skills`.

- 2.1.323 removed the `subagentStatusLine` setting, so the kit's per-subagent line was deleted and
  the installer drops the entry an older install wrote.
- Left alone in 2.1.323–2.1.327: worktree-isolated subagents are now refused git commands that
  rewrite shared branches (overlaps the guard harmlessly); `"decision": "block"` holds in more
  cases (no kit hook prints one); `CLAUDE_CODE_DISABLE_AGENT_PROGRESS_SUMMARIES` (not set, the
  summaries show what a background agent is doing); `/goal` (useful by hand, `/leave` keeps its
  own hop-limited brief).

- Fable 5.2 (2.1.321): nothing to rename, the kit only uses aliases and `fable` now resolves to
  5.2. Its default effort is `medium`, and a top-level `effortLevel` no longer applies to it; the
  kit pins nothing. To raise it, run `/effort high` (Enter saves it per model, `s` is this session
  only). Don't use `CLAUDE_CODE_EFFORT_LEVEL`, which also overrides the subagent cap.
- The agent guard refuses any model name containing `fable` or `mythos` (`fable[1m]`,
  `claude-fable-5-2`), not only the bare alias, for Agent calls and Workflow stages.
- `/leave` starts its session with `permissions.denyInsteadOfPrompting` (2.1.319), so unattended
  work gets a denial instead of waiting on a prompt nobody will answer.

- `onFailure: "block"` on the two PreToolUse guards (see Limits above). 20s timeout for the Bash
  guard, 10s for the agent guard; the Bash guard itself runs in tens of milliseconds.
- `CLAUDE_CODE_SUBAGENT_EFFORT=medium` (2.1.316): subagents that pin no effort (Explore,
  general-purpose, plugin agents) ran at the main session's effort. Kit agents keep their own.
- The agent guard also matches the `Workflow` tool: a stage that names the top-tier model is
  denied. Unpinned workflow stages already fall back to `CLAUDE_CODE_SUBAGENT_MODEL`.
- Read-only agents may use scratch space: `sed -i`, redirects and git mutations are denied only
  inside the repo (the current tree, the main tree, and sibling worktrees under
  `.claude/worktrees/`). A month of guard logs showed reviewers retrying `/tmp` probes a dozen times.
- `git checkout -- <file>` over a dirty file passes when the same command copied the file first
  (`cp <file> <scratch> && git checkout -- <file>`), which is what the deny message asks for.
- `curl -G` with `-d` is a GET (the data becomes the query string); the prod-API rule no longer
  reads it as a write.
- Measured and left alone: `subagentPromptCacheTtl: "1h"`. Subagents get a 5-minute prompt cache
  even on a subscription. On the author's transcripts, 2.5% of subagent input was a cache write and
  only 0.8% sat behind a 5-to-60-minute gap a 1h TTL would bridge; the 1h write rate costs more.
  Measure your own before setting it.
- Noted: idle compaction (2.1.299, default on) summarizes a 200k+ session idle for ~54 minutes.
  `/handoff` then `/clear` stays cheaper; the SessionStart hook re-injects the handoff after a
  compaction too.
- Monthly pass: the changelog since the version above, `/usage` (`f` applies its fixes),
  `/doctor prompt-audit` and `/skill-doctor`, `/status` (broken agent or skill files, hook matchers
  that never match), `python3 bin/usage_report.py`, and the DENY lines in
  `~/.claude/kit-state/guard.log` for false positives.
- `attribution.sessionUrl: false` (2.1.281): the older `{commit, pr}` form left the session link on.
- A skill named `verify` (2.1.286) is run by Claude Code before every non-docs commit. The kit's
  detects the repo's gates (`bin/gates.py`: workspace package scripts, Nx affected, CI-local
  scripts, Makefile, pytest/ruff/mypy).
- `omitClaudeMd: true` (2.1.271) on the agents that only report back, to save the rules' tokens per spawn.
- SessionStart `sessionTitle`: a session that starts or resumes on a handoff is named after it
  (ignored after `/clear`; a title you set yourself is kept).
- `claude --bg`, `attach`, `logs`, `stop` are what `/leave` builds on.
- Left alone: `fallbackModel` still never fires on rate limits; `PreModelSwitch` could enforce
  the tier but the tier is advice; `permissions.blockWritesOutsideWorkingDirectories` (2.1.314)
  would also refuse the Write tool's scratchpad and handoff files.

## Review log

- **2026-09-14, independent review:** 10 findings, all fixed with regression tests (`R1`–`R11`):
  SQL on psql's stdin bypassed the prod rule; `2>/dev/null` made a prod AWS write look like
  staging; `vercel --scope x --prod` and `curl -sX DELETE` weren't parsed; "is prod ok?" counted
  as approval; the advisor crashed on a missing usage window; uninstall restored a stale
  backup; `stash drop <ref>` was over-blocked and `checkout -f` wasn't. A replay then caught
  two bugs in the fixes (heredoc SQL misattributed to psql; a FIFO redirect could hang the
  guard), also fixed. All prod-DB blocks in a 20,833-command replay were real writes.
- **2026-10-08, prompt audit** (`/doctor prompt-audit`): two contradictions fixed (program
  model routing vs. the tier rule; hardcoded thresholds in the tutorial).

## Licence

MIT. See `LICENSE`.
