# Your first guard

The smallest useful piece of this kit: one hook, three rules, about 40 lines. Copy it into a
project of yours and grow it from there.

A rules file (`CLAUDE.md`) asks the agent to behave. A hook checks. Start with the rules file,
and move a rule into a hook the first time the agent breaks it.

## Install it in one project

```bash
mkdir -p .claude/hooks
cp guard.py .claude/hooks/guard.py
cp settings.json .claude/settings.json     # or merge the "hooks" block into the one you have
```

Start a new Claude Code session in that project and ask it to run `git push origin main`.
The call is blocked, and the agent sees the reason you wrote.

## How it works

1. Before every Bash command, Claude Code starts `guard.py` and writes the call to its stdin:
   `{"tool_name": "Bash", "tool_input": {"command": "git push origin main"}, ...}`
2. `decide()` checks the command against each rule.
3. To block, the script prints a `deny` decision with a reason. To allow, it prints nothing.

You can run it by hand, which is also how you debug it:

```bash
echo '{"tool_input": {"command": "git push origin main"}}' | python3 guard.py
```

## Add your own rule

Think of the last time your agent did something you had to undo. Then:

1. Add one line to `RULES`: a pattern, and a reason.
2. Add two lines to `CASES` in `test_guard.py`: a command the rule must block, and a similar
   command it must leave alone.
3. Run `python3 test_guard.py`.

Write the reason for the agent, since the agent is who reads it. Say what went wrong and what
to do instead. "Not allowed" teaches nothing; "push a feature branch and open a pull request"
gets you the right next step.

## When you outgrow it

A pattern on the whole command line is a blunt tool. It cannot tell `git push origin main` from
`echo "never git push origin main"`, and it does not know which branch you are on. The kit's
real guard (`hooks/guard.py`) parses the command, reads the repository state, keeps per-repo
settings in `policy.json`, and has a few hundred test cases. Read it when a rule of yours
starts blocking things it should not.
