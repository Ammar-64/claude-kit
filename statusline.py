#!/usr/bin/env python3
"""Status line: model · repo ⎇ branch · PR state · context size · 5h/7d quota.

The two numbers that decide the operator's usage — context size and quota burn — are always
visible, so "should I /handoff?" never needs a question.
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

G, Y, R, D, X = "\033[32m", "\033[33m", "\033[31m", "\033[2m", "\033[0m"


def color(value, warn, bad):
    return R if value >= bad else Y if value >= warn else G


def snapshot_quota(rl):
    """Share the live rate limits with the launcher (bin/pick_model.py) and hooks/model_advisor.py."""
    try:
        state = Path(os.environ.get("CLAUDE_KIT_STATE", Path.home() / ".claude" / "kit-state"))
        state.mkdir(parents=True, exist_ok=True)
        tmp = state / f"quota.json.{os.getpid()}"
        tmp.write_text(json.dumps({**rl, "written_at": time.time()}))
        tmp.replace(state / "quota.json")
    except Exception:
        pass


def main():
    try:
        d = json.load(sys.stdin)
    except Exception:
        print("claude")
        return
    parts = [(d.get("model") or {}).get("display_name", "?")]

    ws = d.get("workspace") or {}
    cwd = ws.get("current_dir") or d.get("cwd") or "."
    repo = (ws.get("repo") or {}).get("name") or cwd.rstrip("/").split("/")[-1]
    try:
        branch = subprocess.run(["git", "-C", cwd, "branch", "--show-current"],
                                capture_output=True, text=True, timeout=1).stdout.strip()
    except Exception:
        branch = ""
    parts.append(f"{repo} ⎇ {branch}" if branch else repo)

    pr = d.get("pr") or {}
    if pr.get("number"):
        state = pr.get("review_state") or ""
        c = G if state == "approved" else R if state == "changes_requested" else D
        parts.append(f"{c}PR #{pr['number']}{' ' + state if state else ''}{X}")

    cw = d.get("context_window") or {}
    ctx = cw.get("total_input_tokens") or 0
    if ctx:
        parts.append(f"{color(ctx, 200_000, 400_000)}ctx {ctx // 1000}k{X}")

    rl = d.get("rate_limits") or {}
    if rl:
        snapshot_quota(rl)
    quota = []
    for key, label in (("five_hour", "5h"), ("seven_day", "7d")):
        pct = (rl.get(key) or {}).get("used_percentage")
        if pct is not None:
            quota.append(f"{color(pct, 60, 85)}{label} {pct:.0f}%{X}")
    if quota:
        parts.append(" ".join(quota))

    print(f" {D}│{X} ".join(parts))


if __name__ == "__main__":
    main()
