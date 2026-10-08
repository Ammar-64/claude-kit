#!/usr/bin/env python3
"""Replay every Bash command from recent Claude Code transcripts through the guard.

  python3 tests/replay_history.py [--sessions 40] [--show 6] [--rule prod-db-write]

Read-only: it parses ~/.claude/projects/*/*.jsonl and calls guard.check() in-process.
Use it after editing policy.json or guard.py to see what would now be blocked.
Caveat: branch-based rules (protected-push) use each repo's *current* branch, not the
branch at the time, so treat those counts as approximate.
"""
import argparse
import collections
import glob
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "hooks"))
import guard  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--sessions", type=int, default=40)
ap.add_argument("--show", type=int, default=6)
ap.add_argument("--rule")
a = ap.parse_args()

files = sorted(glob.glob(str(Path.home() / ".claude/projects/*/*.jsonl")), key=os.path.getmtime)[-a.sessions:]
n, hits, t0 = 0, collections.defaultdict(list), time.time()
for f in files:
    for ln in open(f, errors="ignore"):
        if '"Bash"' not in ln:
            continue
        try:
            m = json.loads(ln)
        except Exception:
            continue
        if m.get("type") != "assistant":
            continue
        cwd = m.get("cwd") if os.path.isdir(m.get("cwd") or "") else str(Path.home())
        content = (m.get("message") or {}).get("content")
        for c in content if isinstance(content, list) else []:
            if c.get("type") == "tool_use" and c.get("name") == "Bash":
                n += 1
                cmd = c["input"].get("command", "")
                hit = guard.check({"tool_input": {"command": cmd}, "cwd": cwd})
                if hit:
                    hits[hit[0]].append((Path(cwd).name, cmd.replace("\n", " ⏎ ")[:220]))
dt = time.time() - t0
total = sum(len(v) for v in hits.values())
print(f"replayed {n} commands from {len(files)} sessions in {dt:.0f}s ({dt / max(n, 1) * 1000:.1f} ms/cmd); "
      f"would deny {total} ({total * 100 / max(n, 1):.1f}%)")
print({k: len(v) for k, v in sorted(hits.items(), key=lambda x: -len(x[1]))})
for rule, lst in sorted(hits.items(), key=lambda x: -len(x[1])):
    if a.rule and rule != a.rule:
        continue
    print(f"\n== {rule}: {len(lst)}")
    for cwd, c in lst[:a.show]:
        print(f"   [{cwd[:22]}] {c}")
