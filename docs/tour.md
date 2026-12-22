# A 15-minute tour

Read the kit in this order. Each stop is one file, one idea, and one thing to try. You do not
need to install anything for stops 1 to 4.

The idea behind all of it: **a rule starts as a sentence, and becomes code only after it is
broken.** So for every piece, ask which mistake put it there.

| | Stop | File | Minutes |
|---|---|---|---|
| 1 | The rules file | `global/CLAUDE.md` | 2 |
| 2 | A rule that became a hook | `hooks/guard.py` | 4 |
| 3 | The test that keeps the rule honest | `tests/test_hooks.py` | 2 |
| 4 | Settings that are not code | `policy.json` | 1 |
| 5 | A loop that became a skill | `skills/verify/SKILL.md` | 2 |
| 6 | An agent that returns a verdict | `agents/reviewer.md` | 2 |
| 7 | Ending a session on purpose | `skills/handoff/SKILL.md` | 2 |

## 1. The rules file: `global/CLAUDE.md`

About 85 lines that load into every session and every subagent. Three things to notice:

- **It holds rules, not reasons.** The reasons live in the README. Every line here is paid for
  on every message, so each one has to earn its place. The test: would removing this line
  cause a mistake?
- **The first section is personal.** "How the operator works" says what short phrases mean.
  "Are we good?" means run the go/no-go check, not give an opinion. Yours will say different
  things.
- **Thirteen rules carry a ⛔.** Those are also enforced by a hook. The mark tells the agent
  not to look for another way round a block.

Try: read the file and find one rule that would be wrong for your work.

## 2. A rule that became a hook: `hooks/guard.py`

Open it and search for `def rule_push`. It is 30 lines.

- The first line is a comment naming the incident: pushes that went straight to `develop` and
  `main`.
- It returns `None` to allow, or a rule name, a reason and whether a human may approve it.
- The reason is written for the agent. It says what to do instead: switch to a feature branch
  and push that.

Now look at `rule_prod_data`. Its blocks end in `True`: approvable. The agent must show you the
exact command and wait. If your next message says `prod ok`, that one turn goes through. A
question such as "is prod ok?" does not count, and a subagent never inherits the approval.
This is the kit's answer to "when do I step in?": by what the change touches, not by its size.

At the bottom, `RULES` lists every rule in order. That list is the whole guard.

Try: ask the guard yourself. Claude Code writes the tool call to the hook's stdin as JSON and
reads the decision from its stdout, so you can do the same by hand:

```bash
echo '{"tool_name":"Bash","tool_input":{"command":"git push --force origin feat/x"}}' | python3 hooks/guard.py
```

## 3. The test that keeps the rule honest: `tests/test_hooks.py`

Search for `git push`. Each rule has cases on both sides: commands it must block, and
everyday commands it must leave alone.

The second kind matters more than it looks. A guard that blocks normal work gets switched off
within a day. Before trusting a new rule, `tests/replay_history.py` runs every command from
your own recent sessions through the guard and lists what it would have blocked.

Try: `python3 tests/test_hooks.py | tail -1`.

## 4. Settings that are not code: `policy.json`

Which repositories allow a direct push to `main`. Which forbid force pushes. Which hostnames
count as production. These change more often than the rules do, so they sit in a JSON file
that the guard reads on every call.

Try: find the pattern that decides whether a database is production.

## 5. A loop that became a skill: `skills/verify/SKILL.md`

A skill is a folder with instructions the agent loads when the task fits. This one is 29 lines,
and it replaced a question the author typed about 200 times: "are you confident nothing would
break?"

- The **description** decides when the agent picks it. It lists the phrases that should
  trigger it.
- The lines starting with `!` run a shell command when the skill loads and paste the result
  in. Here `bin/gates.py` finds the project's own test, lint and typecheck commands, so the
  facts are on the page before the agent starts reasoning.
- The **report format** is fixed: one table with real counts, then one word. "Looks good" is
  not an option.

The partner of this skill is `hooks/verify_gate.py`. If the agent edits code and tries to stop
without running anything, the hook sends it back once: verify, or say plainly that the change
is unverified.

Try: after installing, type `/verify` in a project of yours.

## 6. An agent that returns a verdict: `agents/reviewer.md`

Agents exist here for one reason: to keep bulk out of the main conversation. A browser check
or a CI log can be hundreds of kilobytes. The agent reads all of it and returns a short table.

Look at the top of the file:

- `model` and `effort` are pinned. An agent with no model inherits the most expensive one.
- `disallowedTools: Edit, Write`. The reviewer cannot change code. The guard enforces the same
  for its shell commands.
- The checklist further down comes from defects the author's projects really shipped. It is
  the part to replace with your own.

Try: compare it with `agents/qa.md`, which runs on a cheaper model because its job is to look,
not to judge.

## 7. Ending a session on purpose: `skills/handoff/SKILL.md`

Every message re-reads the whole conversation, so a long session costs more per message than a
short one. The kit ends sessions where the work has a natural break: a pull request shipped, a
phase finished.

- `/handoff` writes where things stand to a file outside the repository.
- `/clear` starts fresh.
- `hooks/session_start.py` loads the file into the next session on that branch.

The status line shows the context size the whole time, and `hooks/context_nudge.py` says so
when a session has grown expensive.

Try: after any real piece of work, run `/handoff`, then `/clear`, and read what comes back.

## Where to go next

- Take one piece: [`examples/first-hook`](../examples/first-hook/README.md).
- Everything else, including what was left out and why: the [README](../README.md).
