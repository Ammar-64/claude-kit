#!/usr/bin/env python3
"""Print (and create the folder for) this repo+branch's handoff file. Used by the /handoff skill."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib import handoff_path  # noqa: E402

p = handoff_path(os.getcwd())
p.parent.mkdir(parents=True, exist_ok=True)
print(p)
