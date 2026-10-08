---
name: leave
description: Hand the current work to an unattended background session so the code keeps moving while the operator is away. Writes the handoff as a step-by-step plan, launches a fresh session that loads it under the same guards, and shows how to watch or stop it. Use for "I have to go, keep working on this", "continue without me", "finish this while I'm out".
argument-hint: "[what to get done while away]"
---

## Where we are

!`python3 ~/.claude/kit/bin/leave.py status 2>&1 || true`
- HEAD and tree: !`git log --oneline -1 2>/dev/null; git status --short 2>/dev/null | wc -l | xargs echo "dirty files:"`
- PR: !`gh pr view --json number,state,url -q '"#\(.number) \(.state) \(.url)"' 2>/dev/null || echo "none"`

## Steps

1. **Stop early** if the status says so: a session is still working here (tell the operator the
   logs/stop commands), usage is blocked, or we're on the trunk. On the trunk, create the
   branch first (`git switch -c <type>/<slug>`; uncommitted work comes along) and go on.
2. **Write the handoff** at the path above, using the `/handoff` template, replacing any
   old one. The objective is `$ARGUMENTS` if given, else the current work. "Next" is the
   unattended plan: 3–8 numbered steps, each with its done condition and the gate that
   proves it; then a **Stop if** list (anything that needs the operator, a client, or a prod
   change). Durable facts go to project memory as usual.
3. **Launch**: `python3 ~/.claude/kit/bin/leave.py start --objective "<one line>"`. It
   picks the model from the usage tier, names the session `<repo>:<branch> unattended`,
   and records it so the next session on this branch (and the operator) knows it exists.
4. **Reply in at most 8 lines**: what it will do (the steps), what it won't (merge, deploy,
   prod), the three commands from the launcher (`logs` / `attach` / `stop`), and: "This
   session can be closed or `/clear`ed; the handoff is saved and reloads anywhere."

The background session stops on its own at the first ambiguity or red gate, writes the
handoff, and ends with `LEAVE DONE` or `LEAVE BLOCKED: <why>`. It may chain at most
two more hops when its context fills, and never when usage is near the limit.
