#!/usr/bin/env python3
"""Replay past turns through hooks/verify_gate.py: how often would it ask for verification?

  python3 tests/replay_verify.py [--sessions 40] [--show 10]
"""
import argparse
import glob
import json
import os
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "hooks"))
import verify_gate as vg  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--sessions", type=int, default=40)
ap.add_argument("--show", type=int, default=10)
a = ap.parse_args()


def is_human(m):
    if m.get("type") != "user" or m.get("isMeta") or m.get("isSidechain"):
        return False
    c = (m.get("message") or {}).get("content")
    return (isinstance(c, str) and not c.lstrip().startswith(("<command-", "<local-command", "<system-reminder"))) or (
        isinstance(c, list) and not any(isinstance(b, dict) and b.get("type") == "tool_result" for b in c)
        and any(isinstance(b, dict) and b.get("type") == "text" for b in c))


files = sorted(glob.glob(str(Path.home() / ".claude/projects/*/*.jsonl")), key=os.path.getmtime)[-a.sessions:]
turns = edit_turns = blocked = 0
samples = []
for f in files:
    ents = []
    for ln in open(f, errors="ignore"):
        try:
            ents.append(json.loads(ln))
        except Exception:
            pass
    idx = [i for i, m in enumerate(ents) if is_human(m)] + [len(ents)]
    for s, e in zip(idx, idx[1:]):
        turn = ents[s + 1:e]
        turns += 1
        if not any(n in ("Edit", "Write", "MultiEdit") and vg.CODE.search(i.get("file_path", ""))
                   for n, i in vg.tool_uses(turn)):
            continue
        edit_turns += 1
        last = ""
        for m in reversed(turn):
            c = (m.get("message") or {}).get("content") if m.get("type") == "assistant" else None
            t = " ".join(x.get("text", "") for x in c if isinstance(x, dict) and x.get("type") == "text") if isinstance(c, list) else ""
            if t:
                last = t
                break
        u = vg.unverified_edits(turn)
        if u and not vg.ADMITTED.search(last):
            blocked += 1
            samples.append((Path(f).parent.name[-26:], [Path(x).name for x in u][:3], last[-150:].replace("\n", " ")))
print(f"turns={turns}  code-edit turns={edit_turns}  gate would fire={blocked} "
      f"({blocked * 100 / max(edit_turns, 1):.0f}% of code-edit turns, {blocked * 100 / max(turns, 1):.1f}% of all turns)")
random.seed(1)
for smp in random.sample(samples, min(a.show, len(samples))):
    print("  ", smp)
