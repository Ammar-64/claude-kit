#!/usr/bin/env python3
"""Print the model a new session should start on: fable[1m] while usage is on pace, else opus[1m].

Used by the `claude` shell function that `install.py --shell` adds to ~/.zshrc. The quota
snapshot comes from the status line of your last session; windows that have reset since
count as empty. `--explain` prints the reasoning instead.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "hooks"))
from lib import pick_tier, quota_state, week_elapsed  # noqa: E402

MODELS = {"max": "fable[1m]", "saver": "opus[1m]"}

five, seven, resets = quota_state()
tier = pick_tier(five, seven, resets)
if "--explain" in sys.argv:
    el = week_elapsed(resets)
    print(f"tier={tier} model={MODELS[tier]} 5h={five}% 7d={seven}% week_elapsed="
          f"{'?' if el is None else f'{el * 100:.0f}%'}")
else:
    print(MODELS[tier])
