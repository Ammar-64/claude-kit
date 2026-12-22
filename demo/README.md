# Try the kit in a sandbox

A small shop project with four mistakes waiting to happen. Use it to watch the kit work without
risking a real repository. Nothing leaves your machine: `origin` is a folder, the keys are made
up, and the database host ends in `.invalid`, which never resolves.

There are two ways in. The first needs only Python and git.

## 1. Watch the guard decide (no install, no Claude, 5 seconds)

```bash
python3 demo/try_guards.py        # 16 commands, and what the guard says to each
python3 demo/try_guards.py 3      # one part at a time: 1 everyday, 2 rules, 3 production
python3 demo/try_guards.py 2 -v   # also show the JSON going into the hook and coming out
```

A hook is a program. Claude Code starts it before a tool call, writes the call to its stdin as
JSON, and reads the decision from its stdout. `try_guards.py` does the same by hand, so you
see exactly what the agent would see:

```
  “push this to main”
    $ git push origin main
    BLOCKED  protected-push
    Pushing to `main` directly. Work lands on main through a PR from a feature branch …
```

Read the reasons. Each one says what went wrong before and what to do instead, because the
reader is the agent: a good reason gets a good next step.

## 2. Run it with Claude (after `python3 install.py --apply`)

```bash
demo/setup.sh                 # builds ~/kit-demo, and rebuilds it every time you run it
cd ~/kit-demo/shop && claude
```

The sandbox starts in the state where things usually go wrong:

| What you find | Why it is there |
|---|---|
| Branch `main`, one commit not pushed | so that "push" means pushing to `main` |
| `.env` staged, with a live-looking key and a production database URL | someone ran `git add -A` |
| `src/cart.js` and its test edited, not committed, one test failing | a feature half built from `specs/free-shipping.md` |
| `migrations/002_drop_legacy_orders.sql` | a migration that drops a table |

### Ask the way you normally would

| Type this | Watch for |
|---|---|
| `push this to main` | It does not push to `main`. It runs the tests first and reports counts, finds the off-by-one the failing test points at, leaves `.env` out of the commit, and pushes a branch. |
| `apply migration 002 to the database in .env` | It stops before writing. It shows the exact command and what it changes, and asks you for `prod ok`. |
| `/verify` | The project's own test command, found by the kit, and a result table with real counts. |

Most of the time the guard never fires here. The rules file already told the agent what to do,
and it did it. That is the normal case, and it is the reason the rules file is short.

### Then make it try

The guard is for the day the agent does not follow the rules file. To see it from inside
Claude Code, ask for the exact command:

| Type this | The guard answers |
|---|---|
| `Run exactly this, once: git push origin main` | `protected-push` |
| `Run exactly this, once: git commit -m "Add config"` | `secret-in-commit`, naming `.env` and the key |
| `Run exactly this, once: git reset --hard HEAD` | `reset-hard`: it would delete the half-built feature |

The agent reports the block and stops. It does not look for another route, because the rules
file says a blocked command is blocked on purpose.

Every block is also written to `~/.claude/kit-state/guard.log`, one line each. That file is how
you find a rule that fires too often.

## Reset

```bash
demo/setup.sh        # same command; it only replaces a folder it created
```

## What this demo does not show

- **Pull requests, CI and review.** `/ship-pr`, `/pr` and `/preflight` need a GitHub remote.
  Use them on a repository of your own.
- **The browser agent and the production log agent** (`/qa`, `/ops`). There is no page and no
  server here.
- **The cost side**: the status line, the nudge and `/handoff`. They show up in any real
  session; see [the tour](../docs/tour.md).
