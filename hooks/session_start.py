#!/usr/bin/env python3
"""SessionStart: load this branch's handoff so a fresh session continues where the last one stopped.

Handoffs live in ~/.claude/handoffs/<owner__repo>/<branch>.md (outside the repo, so nothing
AI-related ever lands in git). Written by the /handoff skill.
"""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib import handoff_path, read_input, run_failing_open  # noqa: E402

MAX_AGE_DAYS = 21
MAX_LINES = 90


def age(p):
    days = (time.time() - p.stat().st_mtime) / 86400
    return f"{days:.0f}d" if days >= 1 else f"{days * 24:.0f}h"


def main():
    data = read_input()
    cwd = data.get("cwd")
    if not cwd:
        return
    path = handoff_path(cwd)
    out = []
    if path.exists() and (time.time() - path.stat().st_mtime) < MAX_AGE_DAYS * 86400:
        lines = path.read_text(errors="ignore").splitlines()
        body = "\n".join(lines[:MAX_LINES]) + ("\n[… truncated]" if len(lines) > MAX_LINES else "")
        out.append(f"<handoff file=\"{path}\" age=\"{age(path)}\">\n{body}\n</handoff>\n"
                   "This is the previous session's handoff for this branch. Verify its branch/HEAD/PR "
                   "claims against the repo before acting; where they disagree the repo wins, so update the file.")
    if path.parent.exists():
        others = sorted((p for p in path.parent.glob("*.md") if p != path
                         and (time.time() - p.stat().st_mtime) < MAX_AGE_DAYS * 86400),
                        key=lambda p: p.stat().st_mtime, reverse=True)[:6]
        if others:
            out.append("Other open handoffs in this repo: " + ", ".join(f"{p.stem} ({age(p)})" for p in others))
    if out:
        result = {"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": "\n".join(out)[:9_800]}}
        # Name the session after the handoff so /resume and the agents list read well. Titles are
        # ignored on clear/compact (docs), and a title the operator set themselves is kept.
        if path.exists() and data.get("source", "startup") in ("startup", "resume", "fork") and not data.get("session_title"):
            first = (path.read_text(errors="ignore").splitlines() or [""])[0].lstrip("# ").strip()
            result["hookSpecificOutput"]["sessionTitle"] = (first or path.stem)[:80]
        print(json.dumps(result))


if __name__ == "__main__":
    run_failing_open(main)
