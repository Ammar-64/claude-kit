#!/usr/bin/env python3
"""Your first guard: a PreToolUse hook for Claude Code in about 40 lines.

Claude Code runs this before every Bash command. It writes the tool call to stdin as JSON.
To block the call, print a "deny" decision with a reason; the agent reads the reason and
changes course. To allow it, print nothing.

Each rule is one line: a pattern, and a reason that names the mistake behind it and says what
to do instead. Add a rule when something goes wrong, and add its case to test_guard.py.
"""
import json
import re
import sys

RULES = [
    (r"\bgit\s+push\b.*\b(main|master)\b",
     "Pushing straight to main skipped review once. Push a feature branch and open a pull request."),
    (r"\bgit\s+reset\s+--hard\b",
     "`git reset --hard` deleted uncommitted work once. Commit a WIP first, then reset."),
    (r"\brm\s+-[a-zA-Z]*r[a-zA-Z]*f|\brm\s+-[a-zA-Z]*f[a-zA-Z]*r",
     "`rm -rf` removed the wrong folder once. Name the files, or ask me to run it."),
]


def decide(command):
    """Return the reason to block this command, or None to allow it."""
    for pattern, reason in RULES:
        if re.search(pattern, command):
            return reason
    return None


if __name__ == "__main__":
    try:
        call = json.load(sys.stdin)
        reason = decide((call.get("tool_input") or {}).get("command") or "")
    except Exception:
        reason = None  # a broken guard must not stop your work
    if reason:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": "[guard] " + reason,
        }}))
