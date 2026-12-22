---
name: tutorial
description: Open the claude-kit field manual and a quick cheat sheet, or answer a "how do I … with the kit" question. Use when the operator asks how to use the kit, what a kit command does, why something was blocked, or where a kit file lives.
argument-hint: "[optional question, e.g. how does prod ok work]"
---

## Where the manual is

- Offline copy: `~/.claude/kit/docs/manual.html`. To open it in the browser: `! open ~/.claude/kit/docs/manual.html`
- The reasons behind every rule: `~/.claude/kit/README.md`
- A 15-minute reading tour, seven files in order: `~/.claude/kit/docs/tour.md`
- A sandbox to practise in: `~/.claude/kit/demo/setup.sh` builds it, `~/.claude/kit/demo/README.md` is the walkthrough

## Right now

- Kit: !`test -L ~/.claude/kit && echo "installed" || echo "NOT installed. Run: python3 ~/dev/claude-kit/install.py --apply --shell"`
- Model tier: !`python3 ~/dev/claude-kit/bin/pick_model.py --explain 2>/dev/null || echo "no usage data yet (the status line writes it)"`

## Cheat sheet (show this when no question was asked)

| Say or type | What happens |
|---|---|
| "commit, push and pr" · `/ship-pr` | gates → commit → review of non-trivial changes → PR with deploy notes |
| "check the review comments on the pr" · `/pr` | comments and CI triaged, fixes pushed, table back |
| "are we good?" · `/preflight` | GO / NO-GO on the exact commit |
| "run the tests" · `/verify` | the repo's gates for what changed, with counts (also runs before every commit) |
| "check the logs" · `/ops` | read-only prod/staging investigation |
| "does it look right?" · `/qa <page + what to check>` | browser check, screenshots in `/tmp/qa-shots` |
| "plan phase 2" · `/program` | plan file, waves, one review per stack |
| `/handoff`, then `/clear` | save state, start fresh; the next session loads it |
| "I have to go, keep working" · `/leave` | handoff as a plan, then a background session keeps going; `claude logs/attach/stop <id>` |

Only you: reply `prod ok` after reading a prod command · `/clear` after `/handoff` · `/model …`
when the notice says so · `! <command>` to run something yourself.

Status line: `ctx` amber means plan a handoff, red means do it after this step. `5h`/`7d` amber
means slow down, red means the SAVER tier is near (Opus main, Sonnet agents). The live tier and
its reason are in "Right now" above; the thresholds live in `statusline.py` and `hooks/lib.py`.

Blocked by mistake? Say "that was a false positive, adjust the kit policy". The log is at
`~/.claude/kit-state/guard.log`.

## If the operator asked something: $ARGUMENTS

Answer it in a few lines from `~/.claude/kit/README.md` and the kit files (`policy.json`,
`hooks/`, `skills/`, `agents/`). Read only what the question needs, and quote the exact
command or path. If no question was asked, show the manual link and the cheat sheet above,
nothing else.
