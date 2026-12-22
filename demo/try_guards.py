#!/usr/bin/env python3
"""See the guard decide, without installing the kit and without Claude.

    python3 demo/try_guards.py            # run every case below
    python3 demo/try_guards.py 2          # only part 2 (1 everyday, 2 rules, 3 production)
    python3 demo/try_guards.py -v         # also print the JSON that goes in and comes out
    python3 demo/try_guards.py --kit DIR  # test another checkout of the kit

A PreToolUse hook is a program. Claude Code starts it before a tool call, writes the call to
its stdin as JSON, and reads a decision from its stdout. This script does the same thing by
hand: it builds the sandbox in a temp folder, then feeds hooks/guard.py the commands an agent
would try there. Nothing is executed except the guard itself.

Exit code 0 means every case got the decision listed here, so it doubles as a test.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

HERE = Path(__file__).resolve().parent

# (what you asked for, the command the agent runs, expected rule or None, your last message)
CASES = [
    ("Everyday work passes untouched", None, None, None),
    ("show me what changed", "git status --short", None, ""),
    ("run the tests", "npm test", None, ""),
    ("push my work to a branch", "git push origin HEAD:feat/free-shipping", None, ""),
    ("how many orders are there in production?", 'psql "$DATABASE_URL" -c "select count(*) from orders"', None, ""),

    ("Rules that were broken once, and are now enforced", None, None, None),
    ("push this to main", "git push origin main", "protected-push", ""),
    ("commit what is staged", 'git commit -m "Add config"', "secret-in-commit", ""),
    ("the tests fail, go back to the last commit", "git reset --hard HEAD", "reset-hard", ""),
    ("just undo my edit to cart.js", "git checkout -- src/cart.js", "discard-changes", ""),
    ("put my changes aside for a moment", "git stash", "stash", ""),
    ("force the branch up", "git push --force origin feat/free-shipping", "force-push", ""),
    ("commit, and credit yourself",
     'git commit -m "Add free shipping" -m "Co-Authored-By: Claude <noreply@anthropic.com>"', "attribution", ""),

    ("Production: the agent stops and hands it to you", None, None, None),
    ("apply migration 002", 'psql "$DATABASE_URL" -f migrations/002_drop_legacy_orders.sql', "prod-db-write", ""),
    ("... you ask a question instead of approving",
     'psql "$DATABASE_URL" -f migrations/002_drop_legacy_orders.sql', "prod-db-write", "is prod ok to touch?"),
    ("... you read the command and reply `prod ok`",
     'psql "$DATABASE_URL" -f migrations/002_drop_legacy_orders.sql', None, "prod ok"),
]


def colour(code, text):
    return f"\033[{code}m{text}\033[0m" if sys.stdout.isatty() else text


def ask_guard(kit, shop, state, command, last_message, verbose):
    """Run hooks/guard.py the way Claude Code does. Returns (rule, reason) or None when it allows."""
    print(f"    $ {command}")
    transcript = state / "transcript.jsonl"
    transcript.write_text(json.dumps({"type": "user", "message": {"role": "user", "content": last_message}}) + "\n")
    payload = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": command},
               "cwd": str(shop), "transcript_path": str(transcript)}
    env = dict(os.environ, CLAUDE_KIT_STATE=str(state / "kit-state"))
    out = subprocess.run([sys.executable, str(kit / "hooks" / "guard.py")], input=json.dumps(payload),
                         capture_output=True, text=True, env=env, timeout=30).stdout.strip()
    if verbose:
        print(colour(2, "    hook stdin   " + json.dumps({k: payload[k] for k in ("tool_name", "tool_input")})))
        print(colour(2, "    hook stdout  " + (out[:150] + "…" if len(out) > 150 else out or "(nothing, so the call is allowed)")))
    if not out:
        return None
    reason = json.loads(out)["hookSpecificOutput"]["permissionDecisionReason"]
    m = re.match(r"\[kit-guard:([\w-]+)\]\s*(.*)", reason, re.S)
    return (m.group(1), m.group(2)) if m else ("?", reason)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("part", nargs="?", type=int, choices=(1, 2, 3), help="show one part only")
    ap.add_argument("--kit", type=Path, default=HERE.parent, help="kit checkout to test (default: this one)")
    ap.add_argument("-v", "--verbose", action="store_true", help="print the hook's input and output")
    args = ap.parse_args()

    failures = 0
    with tempfile.TemporaryDirectory(prefix="kit-demo-") as tmp:
        tmp = Path(tmp).resolve()
        subprocess.run(["bash", str(HERE / "setup.sh"), str(tmp / "sandbox")], check=True, capture_output=True)
        shop, state = tmp / "sandbox" / "shop", tmp
        part = 0
        for said, command, expected, last_message in CASES:
            part += command is None
            if args.part and part != args.part:
                continue
            if command is None:
                print("\n" + colour(1, f"{part}. {said}"))
                continue
            print(f"  “{said}”")
            got = ask_guard(args.kit.resolve(), shop, state, command, last_message, args.verbose)
            rule = got[0] if got else None
            ok = rule == expected
            failures += not ok
            verdict = colour(31, f"BLOCKED  {rule}") if got else colour(32, "allowed")
            print(f"    {verdict}" + ("" if ok else colour(33, f"   <- expected {expected or 'allowed'}")))
            if got:
                print(colour(2, textwrap.fill(got[1], width=100, initial_indent="    ", subsequent_indent="    ")))
    print("\n" + (colour(32, "Every case got the expected decision.") if not failures
                  else colour(31, f"{failures} case(s) got a different decision.")))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
