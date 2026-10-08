#!/usr/bin/env python3
"""Status line: model · repo ⎇ branch · PR state · context size · 5h/7d quota · unattended session.

The two numbers that decide the operator's usage — context size and quota burn — are always
visible, so "should I /handoff?" never needs a question.
"""
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "hooks"))
from lib import STATE_DIR, repo_slug  # noqa: E402

AGENTS_CACHE_SECONDS = 20  # `claude agents --json` costs a node start; the status line refreshes far more often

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


def background_sessions():
    """Rows from `claude agents --json`, cached for a few seconds; stale cache beats a slow status line."""
    cache = STATE_DIR / "agents-cache.json"
    try:
        c = json.loads(cache.read_text())
        if time.time() - c.get("ts", 0) < AGENTS_CACHE_SECONDS:
            return c.get("rows", [])
    except Exception:
        c = {}
    try:
        out = subprocess.run(["claude", "agents", "--json"], capture_output=True, text=True, timeout=4).stdout
        rows = json.loads(out)
        rows = rows if isinstance(rows, list) else rows.get("agents", [])
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps({"ts": time.time(), "rows": rows}))
        return rows
    except Exception:
        return c.get("rows", [])


def leave_segment(cwd):
    """`⇢ <id> working 14m` for the unattended session /leave started in this repo, if any."""
    slug = repo_slug(cwd) or Path(cwd).name
    d = STATE_DIR / "leave" / re.sub(r"[^A-Za-z0-9._-]+", "_", slug.replace("/", "__"))
    files = [p for p in d.glob("*.json") if time.time() - p.stat().st_mtime < 7 * 86400] if d.exists() else []
    if not files:
        return None
    try:
        st = json.loads(max(files, key=lambda p: p.stat().st_mtime).read_text())
    except Exception:
        return None
    sid = st.get("id")
    if not sid:
        return None
    info = next((r for r in background_sessions() if r.get("id") == sid), None)
    state = (info or {}).get("state") or (info or {}).get("status") or "ended"
    mins = (time.time() - st.get("started", time.time())) / 60
    age = f"{mins / 60:.1f}h" if mins >= 60 else f"{mins:.0f}m"
    c = G if state in ("working", "busy") else R if state in ("failed", "killed") else D
    return f"{c}⇢ {sid} {state} {age}{X}"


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
    try:
        seg = leave_segment(cwd)
    except Exception:
        seg = None
    if seg:
        parts.append(seg)

    print(f" {D}│{X} ".join(parts))


if __name__ == "__main__":
    main()
