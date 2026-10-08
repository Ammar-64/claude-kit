"""Shared helpers for the kit's hooks. Stdlib only.

Every hook must fail open: a bug in a guard must never block the operator's work, so each
entry point wraps its logic and exits 0 on any unexpected exception (logged to
~/.claude/kit-state/errors.log).
"""
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

KIT_DIR = Path(__file__).resolve().parent.parent
STATE_DIR = Path(os.environ.get("CLAUDE_KIT_STATE", Path.home() / ".claude" / "kit-state"))
POLICY_PATH = Path(os.environ.get("CLAUDE_KIT_POLICY", KIT_DIR / "policy.json"))
HANDOFF_ROOT = Path(os.environ.get("CLAUDE_KIT_HANDOFFS", Path.home() / ".claude" / "handoffs"))


def read_input():
    try:
        return json.load(sys.stdin)
    except Exception:
        return {}


def load_policy():
    try:
        return json.loads(POLICY_PATH.read_text())
    except Exception:
        return {}


def log(name, line):
    try:
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        with open(STATE_DIR / name, "a") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {line}\n")
    except Exception:
        pass


def git(cwd, *args):
    try:
        r = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, timeout=4)
        return r.stdout.strip() if r.returncode == 0 else ""
    except Exception:
        return ""


def repo_root(cwd):
    return git(cwd, "rev-parse", "--show-toplevel")


def repo_slug(cwd):
    """GitHub owner/name from origin, else the repo directory name, else ''."""
    url = git(cwd, "remote", "get-url", "origin")
    m = re.search(r"github\.com[:/](.+?)(?:\.git)?/?$", url)
    if m:
        return m.group(1)
    top = repo_root(cwd)
    return Path(top).name if top else ""


def current_branch(cwd):
    return git(cwd, "branch", "--show-current")


def handoff_path(cwd):
    """~/.claude/handoffs/<owner__repo>/<branch>.md — outside every repo on purpose."""
    slug = repo_slug(cwd) or Path(cwd).name
    branch = current_branch(cwd) or "detached"
    safe = lambda s: re.sub(r"[^A-Za-z0-9._-]+", "_", s)
    return HANDOFF_ROOT / safe(slug.replace("/", "__")) / f"{safe(branch)}.md"


def context_tokens(transcript_path, tail_bytes=3_000_000):
    """Context size (input + cache) of the latest main-thread assistant turn."""
    if not transcript_path:
        return 0
    try:
        with open(transcript_path, "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - tail_bytes))
            lines = f.read().decode("utf-8", "ignore").splitlines()
    except Exception:
        return 0
    for ln in reversed(lines):
        if '"usage"' not in ln:
            continue
        try:
            m = json.loads(ln)
        except Exception:
            continue
        if m.get("type") != "assistant" or m.get("isSidechain"):
            continue
        u = (m.get("message") or {}).get("usage") or {}
        return (u.get("input_tokens", 0) + u.get("cache_read_input_tokens", 0)
                + u.get("cache_creation_input_tokens", 0))
    return 0


def deny(reason, rule="kit"):
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": f"[kit-guard:{rule}] {reason}",
    }}))
    sys.exit(0)


def run_failing_open(main):
    try:
        main()
    except SystemExit:
        raise
    except Exception as e:  # never block on a guard bug
        log("errors.log", f"{Path(sys.argv[0]).name}: {type(e).__name__}: {e}")
    sys.exit(0)


# ---------------------------------------------------------------- quota tiers
# statusline.py snapshots rate_limits into QUOTA_PATH on every refresh; the launcher
# (bin/pick_model.py) and hooks/model_advisor.py read it.
QUOTA_PATH = STATE_DIR / "quota.json"
WEEK = 7 * 86400


def quota_state(now=None):
    """(five_hour_pct, seven_day_pct, seven_day_resets_at) with windows that already reset read as 0."""
    now = now or time.time()
    try:
        q = json.loads(QUOTA_PATH.read_text())
    except Exception:
        return None, None, None
    out = []
    for key in ("five_hour", "seven_day"):
        w = q.get(key) or {}
        pct, resets = w.get("used_percentage"), w.get("resets_at")
        if pct is not None and resets and now >= resets:
            pct = 0.0
        out.append(pct)
    return out[0], out[1], (q.get("seven_day") or {}).get("resets_at")


def week_elapsed(resets_at, now=None):
    """Fraction of the current 7-day window already used up in time (0..1), or None."""
    if not resets_at:
        return None
    now = now or time.time()
    return min(1.0, max(0.0, 1 - (resets_at - now) / WEEK))


def pick_tier(five, seven, resets_at, prev=None, now=None):
    """'max' = Fable main + opus agents; 'saver' = Opus main + sonnet agents.

    Fable while the week is on pace: switch to saver when the 5-hour window is nearly
    spent, the week is nearly spent, or weekly usage runs ahead of the time elapsed.
    A 5-point margin on the way back stops the tier flapping around a threshold.
    """
    if five is None and seven is None:
        return "max"  # no data yet: quality first
    m = 5 if prev == "saver" else 0
    elapsed = week_elapsed(resets_at, now)
    if (five or 0) >= 85 - m or (seven or 0) >= 90 - m:
        return "saver"
    if elapsed is not None and (seven or 0) > elapsed * 100 + 15 - m:
        return "saver"
    return "max"


def memory_dir(cwd):
    """Auto-memory folder for this repo. Worktrees share the main checkout's memory."""
    out = git(cwd, "worktree", "list", "--porcelain")
    main = out.splitlines()[0].removeprefix("worktree ").strip() if out.startswith("worktree ") else ""
    base = main or repo_root(cwd) or str(cwd)
    return Path.home() / ".claude" / "projects" / re.sub(r"[^A-Za-z0-9]", "-", base) / "memory"


def leave_state_path(cwd):
    """~/.claude/kit-state/leave/<owner__repo>/<branch>.json — the unattended session /leave started here."""
    return STATE_DIR / "leave" / handoff_path(cwd).relative_to(HANDOFF_ROOT).with_suffix(".json")
