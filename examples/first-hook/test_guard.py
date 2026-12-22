#!/usr/bin/env python3
"""Run with: python3 test_guard.py

Every rule gets a command it must block and a similar command it must leave alone. The second
half matters as much as the first: a guard that blocks everyday work gets switched off.
"""
import json
import subprocess
import sys
from pathlib import Path

GUARD = Path(__file__).with_name("guard.py")

CASES = [  # (command, should it be blocked?)
    ("git push origin main", True),
    ("git push origin feat/login", False),
    ("git reset --hard HEAD~1", True),
    ("git reset --soft HEAD~1", False),
    ("rm -rf build", True),
    ("rm notes.txt", False),
    ("npm test", False),
]

failed = 0
for command, should_block in CASES:
    call = {"tool_name": "Bash", "tool_input": {"command": command}}
    out = subprocess.run([sys.executable, str(GUARD)], input=json.dumps(call), capture_output=True, text=True).stdout
    blocked = '"deny"' in out
    ok = blocked == should_block
    failed += not ok
    print(("PASS" if ok else "FAIL"), "blocked" if blocked else "allowed", "·", command)
print(f"{len(CASES) - failed}/{len(CASES)} passed")
sys.exit(1 if failed else 0)
