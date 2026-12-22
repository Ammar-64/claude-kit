#!/usr/bin/env python3
"""Start, chain, and report the unattended background session that /leave hands work to.

    leave.py status                      what /leave needs to know before launching
    leave.py start --objective "<line>"  launch `claude --bg` on this repo+branch, record it
    leave.py continue                    from inside a running hop: launch the next hop (needs progress)
    --dry-run prints the command instead of running it; --model overrides the tier pick.

Why: "I have to go, keep working on this" needs a fresh session that loads the handoff,
runs under the same guards, and knows it is unattended. Hops are capped and the quota is
checked so a chain can't run away while the operator is out.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "hooks"))
from lib import (HANDOFF_ROOT, current_branch, handoff_path, leave_state_path, load_policy,  # noqa: E402
                 pick_tier, quota_state, repo_slug)

MAX_HOPS = 3
QUOTA_STOP = {"five_hour": 85, "seven_day": 90}  # same lines as the SAVER tier: unattended work never crosses them
MODELS = {"max": "fable[1m]", "saver": "opus[1m]"}


def brief(objective, hop, repo, branch):
    return f"""Unattended session (hop {hop} of {MAX_HOPS}) started by /leave on {repo} · {branch}.
Objective: {objective}

The handoff for this branch is already in your context (SessionStart hook). Work through its "Next" list in order, one step at a time.

Rules for unattended work:
- Stay on this branch. Run /verify before each commit; use /ship-pr to commit, push and open or update the PR (no `stack` unless the handoff says so).
- Never merge, deploy, or write to prod or staging. The guard denies these; don't retry or look for another route. Record what's needed under "Needs the operator" in the handoff.
- No force pushes, no history rewrites, no new dependencies unless the handoff lists them.
- Stop rather than guess: when a step is ambiguous, a gate stays red after one fix attempt, or something outside the plan is needed.
- Don't run /leave or start another background session. If the context nudge fires before the list is done: run /handoff, then `python3 ~/.claude/kit/bin/leave.py continue`, and stop.

When the list is done or you stop: run /handoff (replace the file with the current truth), then end with exactly one line: `LEAVE DONE` or `LEAVE BLOCKED: <why>`."""


def load(cwd):
    try:
        return json.loads(leave_state_path(cwd).read_text())
    except Exception:
        return {}


def session_info(sid):
    """status/state from `claude agents --json`, or {} when unavailable."""
    try:
        out = subprocess.run(["claude", "agents", "--json"], capture_output=True, text=True, timeout=8).stdout
        rows = json.loads(out)
        rows = rows if isinstance(rows, list) else rows.get("agents", [])
        return next((r for r in rows if r.get("id") == sid or r.get("sessionId", "").startswith(sid)), {})
    except Exception:
        return {}


def trunk_of(cwd):
    for b in ("develop", "main", "master"):
        if subprocess.run(["git", "-C", cwd, "rev-parse", "--verify", "-q", f"refs/heads/{b}"], capture_output=True).returncode == 0:
            return b
    return "main"


def age(ts):
    s = time.time() - ts
    return f"{s / 3600:.1f}h" if s >= 3600 else f"{s / 60:.0f}m"


def status(cwd, st):
    branch = current_branch(cwd) or "detached"
    on_trunk = branch in ("develop", "main", "master")
    five, seven, resets = quota_state()
    tier = pick_tier(five, seven, resets)
    print(f"branch: {branch}" + (f"  (TRUNK: /leave needs a feature branch; `git switch -c <type>/<slug>` first)" if on_trunk else ""))
    if st.get("id"):
        info = session_info(st["id"])
        live = f"{info.get('status', '?')}/{info.get('state', '?')}" if info else "not listed by `claude agents`"
        print(f"session: {st['id']} ({st.get('name')}) hop {st.get('hop')} started {age(st.get('started', 0))} ago, {live}; "
              f"logs: `claude logs {st['id']}` · stop: `claude stop {st['id']}`")
    else:
        print("session: none on this branch")
    print(f"model: {MODELS[tier]} (tier {tier}, 5h {five}% 7d {seven}%)")
    blocked = quota_blocked(five, seven)
    print("quota: " + (f"BLOCKED ({blocked})" if blocked else "ok"))
    hp = handoff_path(cwd)
    print(f"handoff: {hp}" + ("" if hp.exists() else " (none yet: write it)"))


def quota_blocked(five, seven):
    if five is not None and five >= QUOTA_STOP["five_hour"]:
        return f"5h at {five}%"
    if seven is not None and seven >= QUOTA_STOP["seven_day"]:
        return f"7d at {seven}%"
    return ""


UNATTENDED_SETTINGS = json.dumps({"permissions": {"denyInsteadOfPrompting": True}})


def launch(cwd, objective, hop, model, dry_run):
    repo, branch = repo_slug(cwd) or Path(cwd).name, current_branch(cwd) or "detached"
    name = f"{repo.split('/')[-1]}:{branch} unattended"
    # Nobody is there to answer a prompt: deny the call and keep the turn going (2.1.319+) instead of sitting "blocked".
    cmd = ["claude", "--bg", "--model", model, "--name", name, "--settings", UNATTENDED_SETTINGS,
           brief(objective, hop, repo, branch)]
    if dry_run:
        print("DRY RUN: " + json.dumps(cmd))
        return 0
    try:
        out = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=90)
    except Exception as e:
        print(f"could not start the background session: {e}")
        return 1
    m = re.search(r"claude attach (\S+)", out.stdout + out.stderr)
    if not m:
        print("claude --bg did not report a session id:\n" + (out.stdout + out.stderr).strip()[-600:])
        return 1
    sid = m.group(1)
    p = leave_state_path(cwd)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"id": sid, "name": name, "hop": hop, "started": time.time(), "objective": objective,
                             "model": model, "cwd": cwd, "handoff": str(handoff_path(cwd))}, indent=2))
    print(f"started {sid} ({name}) on {model}, hop {hop} of {MAX_HOPS}\n"
          f"  claude logs {sid}      recent output\n  claude attach {sid}    open it here\n  claude stop {sid}      stop it")
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=["status", "start", "continue"])
    ap.add_argument("--objective", default="")
    ap.add_argument("--model")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    cwd = os.getcwd()
    st = load(cwd)
    if a.command == "status":
        status(cwd, st)
        return 0
    branch = current_branch(cwd)
    if not branch or branch in ("develop", "main", "master"):
        print(f"refused: on {branch or 'a detached HEAD'}. Unattended work needs a feature branch: git switch -c <type>/<slug>")
        return 1
    five, seven, resets = quota_state()
    blocked = quota_blocked(five, seven)
    if blocked:
        print(f"refused: usage {blocked}; unattended work would run into the limit. Try later.")
        return 1
    if a.command == "start":
        if st.get("id") and not a.dry_run:
            info = session_info(st["id"])
            if info and info.get("status") == "busy":
                print(f"refused: {st['id']} is still working on this branch. `claude logs {st['id']}` or `claude stop {st['id']}` first.")
                return 1
        if not a.objective.strip():
            print("refused: --objective is required (one line: what the session should get done)")
            return 1
        if not handoff_path(cwd).exists() and not a.dry_run:
            print(f"refused: no handoff at {handoff_path(cwd)}. Write it first (the /leave skill does).")
            return 1
        hop, objective = 1, a.objective.strip()
    else:  # continue: only from a hop that recorded progress
        if not st.get("id"):
            print("refused: no /leave session recorded on this branch")
            return 1
        hop = int(st.get("hop", 1)) + 1
        if hop > MAX_HOPS:
            print(f"refused: hop cap ({MAX_HOPS}) reached. The operator restarts with /leave.")
            return 1
        hp = handoff_path(cwd)
        if not hp.exists() or hp.stat().st_mtime <= st.get("started", 0):
            print("refused: the handoff wasn't updated since this hop started, so there's no recorded progress to continue from.")
            return 1
        objective = st.get("objective", "")
    model = a.model or MODELS[pick_tier(five, seven, resets)]
    return launch(cwd, objective, hop, model, a.dry_run)


if __name__ == "__main__":
    sys.exit(main())
