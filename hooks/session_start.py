#!/usr/bin/env python3
"""SessionStart: load this branch's handoff so a fresh session continues where the last one stopped.

Handoffs live in ~/.claude/handoffs/<owner__repo>/<branch>.md (outside the repo, so nothing
AI-related ever lands in git). Written by the /handoff skill.
"""
import json
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib import handoff_path, leave_state_path, read_input, run_failing_open  # noqa: E402

MAX_AGE_DAYS = 21
MAX_LINES = 90


def age(p):
    days = (time.time() - p.stat().st_mtime) / 86400
    return f"{days:.0f}d" if days >= 1 else f"{days * 24:.0f}h"


def leave_notice(cwd):
    """Mention the unattended session /leave started on this branch, with its live state when cheap to get."""
    try:
        st = json.loads(leave_state_path(cwd).read_text())
    except Exception:
        return []
    if not st.get("id") or (time.time() - st.get("started", 0)) > 7 * 86400:
        return []
    live = ""
    try:
        rows = json.loads(subprocess.run(["claude", "agents", "--json"], capture_output=True, text=True, timeout=5).stdout)
        rows = rows if isinstance(rows, list) else rows.get("agents", [])
        info = next((r for r in rows if r.get("id") == st["id"]), None)
        live = f"{info.get('status')}/{info.get('state')}" if info else "no longer listed"
    except Exception:
        live = "state unknown"
    started = time.strftime("%Y-%m-%d %H:%M", time.localtime(st.get("started", 0)))
    return [f"An unattended session started by /leave is on this branch: {st['id']} ({st.get('name')}), hop {st.get('hop')}, "
            f"started {started}, now {live}. Objective: {st.get('objective', '')}. Logs: `claude logs {st['id']}` · "
            f"attach: `claude attach {st['id']}` · stop: `claude stop {st['id']}`. If this session *is* that one, "
            "carry on with the handoff's Next list. Otherwise don't duplicate its work: read its handoff and check with the operator."]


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
    out += leave_notice(cwd)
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
