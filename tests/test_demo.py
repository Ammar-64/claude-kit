#!/usr/bin/env python3
"""The demo and the starter hook keep working: run with `python3 tests/test_demo.py`.

- demo/try_guards.py builds the sandbox in a temp folder and checks that every command in the
  walkthrough gets the decision the walkthrough says it gets.
- demo/setup.sh refuses to replace a folder it did not create.
- examples/first-hook passes its own cases.
"""
import subprocess
import sys
import tempfile
from pathlib import Path

KIT = Path(__file__).resolve().parent.parent
checks = []


def run(*cmd):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=120)


r = run(sys.executable, str(KIT / "demo" / "try_guards.py"))
checks.append((r.returncode == 0 and "Every case got the expected decision." in r.stdout,
               "every walkthrough command gets the documented decision"))
checks.append((r.stdout.count("BLOCKED") == 9 and r.stdout.count("allowed") == 5,
               f"9 blocked and 5 allowed (got {r.stdout.count('BLOCKED')} and {r.stdout.count('allowed')})"))

with tempfile.TemporaryDirectory() as tmp:
    mine = Path(tmp) / "someones-folder"
    mine.mkdir()
    (mine / "notes.txt").write_text("keep me")
    r = run("bash", str(KIT / "demo" / "setup.sh"), str(mine))
    checks.append((r.returncode == 1 and (mine / "notes.txt").read_text() == "keep me",
                   "setup refuses a folder it did not create and leaves it alone"))

    box = Path(tmp) / "sandbox"
    first = run("bash", str(KIT / "demo" / "setup.sh"), str(box))
    (box / "shop" / "scratch.txt").write_text("left over from a rehearsal")
    again = run("bash", str(KIT / "demo" / "setup.sh"), str(box))
    status = run("git", "-C", str(box / "shop"), "status", "--porcelain").stdout.split("\n")
    checks.append((first.returncode == 0 and again.returncode == 0 and not (box / "shop" / "scratch.txt").exists(),
                   "running setup again resets the sandbox"))
    checks.append((sorted(s for s in status if s) == sorted(["A  .env", " M src/cart.js", " M test/cart.test.js"]),
                   "sandbox starts with .env staged and the feature half built"))
    kit_text = "".join(p.read_text(errors="ignore") for p in (KIT / "demo").rglob("*") if p.is_file())
    checks.append(("sk_live_" not in kit_text, "no key-shaped string is stored in the kit itself"))

r = run(sys.executable, str(KIT / "examples" / "first-hook" / "test_guard.py"))
checks.append((r.returncode == 0, "the starter hook passes its own cases"))

for ok, name in checks:
    print("PASS" if ok else "FAIL", name)
print(f"{sum(ok for ok, _ in checks)}/{len(checks)} checks passed")
sys.exit(0 if all(ok for ok, _ in checks) else 1)
