#!/usr/bin/env python3
"""Print this repo's auto-memory folder (worktrees resolve to the main checkout's)."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib import memory_dir  # noqa: E402

print(memory_dir(os.getcwd()))
