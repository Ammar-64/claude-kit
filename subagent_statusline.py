#!/usr/bin/env python3
"""Subagent status line: one row per running subagent as `type · model · ctx · what it's doing`.

Why: 4.2B subagent tokens ran on Opus/Fable before the kit pinned models. The model and context
size of every subagent are shown while it runs, so a wrong model is visible immediately.
Input (stdin): {"columns": N, "tasks": [{id, name?, agentType, status, label, model?, effort?,
contextWindowSize?, tokenCount}, ...]}. Output: one JSON line per row, {"id", "content"}.
"""
import json
import re
import sys

G, Y, R, D, X = "\033[32m", "\033[33m", "\033[31m", "\033[2m", "\033[0m"


def short_model(model_id):
    if not model_id:
        return "model?"
    m = re.sub(r"^claude-", "", model_id)
    m = re.sub(r"-\d{8}$", "", m)  # date suffix
    m = re.sub(r"-(\d)-(\d)$", r" \1.\2", m)  # fable-5-1 -> fable 5.1
    return m


def model_color(model_id):
    m = (model_id or "").lower()
    return R if "fable" in m or "mythos" in m else Y if "opus" in m else G if m else D


def row(task, columns):
    label = task.get("agentType") or task.get("name") or "agent"
    if task.get("name") and task.get("name") != label:
        label = f"{label}:{task['name']}"
    model = task.get("model")
    parts = [f"{model_color(model)}{label} · {short_model(model)}{X}"]
    if task.get("effort"):
        parts.append(f"{D}{task['effort']}{X}")
    tokens = task.get("tokenCount") or 0
    size = task.get("contextWindowSize")
    pct = f" {tokens * 100 // size}%" if size else ""
    parts.append(f"{tokens // 1000}k{pct}")
    status = task.get("status", "")
    if status and status != "running":
        parts.append(f"{R if status in ('failed', 'killed') else D}{status}{X}")
    head = " · ".join(parts)
    text = task.get("label") or task.get("description") or ""
    visible = len(re.sub(r"\033\[[0-9;]*m", "", head))
    room = max(0, (columns or 120) - visible - 3)
    if text and room > 8:
        head += f" {D}{text[:room - 1] + '…' if len(text) > room else text}{X}"
    return head


def main():
    try:
        d = json.load(sys.stdin)
    except Exception:
        return
    columns = d.get("columns") or 120
    for task in d.get("tasks") or []:
        if task.get("id"):
            print(json.dumps({"id": task["id"], "content": row(task, columns)}))


if __name__ == "__main__":
    main()
