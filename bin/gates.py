#!/usr/bin/env python3
"""List the gate commands (typecheck, lint, test, build) that apply to the files changed since HEAD.

Used by /verify. Detection only, nothing runs here: package.json scripts (per workspace package in a
monorepo), Nx affected targets, the repo's own gate scripts, Makefile targets, Python tooling. Output is one command per line,
prefixed by the directory to run it in.
"""
import json
import re
import subprocess
import sys
from pathlib import Path

GATE_SCRIPTS = ("typecheck", "type-check", "tsc", "check", "lint", "test", "test:unit", "build")
PY_TOOLS = {"pytest": "pytest -q", "ruff": "ruff check .", "mypy": "mypy .", "pyright": "pyright"}


def sh(*args):
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=5).stdout
    except Exception:
        return ""


def changed_files(root):
    out = sh("git", "-C", str(root), "diff", "--name-only", "HEAD") + sh("git", "-C", str(root), "ls-files", "--others", "--exclude-standard")
    return [root / f for f in out.split() if f]


def runner(root):
    for lock, cmd in (("pnpm-lock.yaml", "pnpm"), ("yarn.lock", "yarn"), ("bun.lockb", "bun"), ("bun.lock", "bun"), ("package-lock.json", "npm run")):
        if (root / lock).exists():
            return cmd
    return "npm run"


def package_dirs(root, files):
    """Nearest package.json above each changed file (the root one if nothing nearer)."""
    dirs = set()
    for f in files:
        d = f.parent
        while d != root.parent:
            if (d / "package.json").exists():
                dirs.add(d)
                break
            if d == root:
                break
            d = d.parent
    return sorted(dirs) or ([root] if (root / "package.json").exists() else [])


def main():
    root = Path(sh("git", "rev-parse", "--show-toplevel").strip() or ".").resolve()
    files = changed_files(root)
    scope = [a for a in sys.argv[1:] if a]
    if scope:
        files = [f for f in files if any(str(f.relative_to(root)).startswith(s.rstrip("/")) for s in scope)]
    print(f"changed: {len(files)} file(s) since HEAD" + (f" (scoped to {' '.join(scope)})" if scope else ""))
    run = runner(root)
    seen = set()
    for d in package_dirs(root, files):
        try:
            scripts = json.loads((d / "package.json").read_text()).get("scripts", {})
        except Exception:
            continue
        rel = d.relative_to(root) or Path(".")
        gates = [s for s in GATE_SCRIPTS if s in scripts]
        if gates:
            print(f"{rel}: " + " · ".join(f"{run} {g}" for g in gates))
            seen.update(gates)
    if (root / "nx.json").exists():
        print(f".: {run.split()[0]} nx affected -t typecheck lint test   (CI scope; add --base=<trunk> on a branch)")
    for script in ("scripts/ci-local.sh", "scripts/lint-changed-files.mjs", "scripts/typecheck.sh", "scripts/lint.sh", "scripts/test.sh"):
        if (root / script).exists():
            print(f".: {'node ' if script.endswith('.mjs') else './'}{script}")
    mk = root / "Makefile"
    if mk.exists():
        targets = [t for t in re.findall(r"^([a-z][\w-]*):", mk.read_text(errors="ignore"), re.M) if t in GATE_SCRIPTS]
        if targets:
            print(".: " + " · ".join(f"make {t}" for t in targets))
    py = root / "pyproject.toml"
    if py.exists() or any(f.suffix == ".py" for f in files):
        cfg = py.read_text(errors="ignore") if py.exists() else ""
        tools = [cmd for tool, cmd in PY_TOOLS.items() if tool in cfg] or (["pytest -q"] if (root / "tests").exists() else [])
        if tools:
            print(".: " + " · ".join(tools))
    kinds = {f.suffix for f in files}
    if files and kinds <= {".md", ".mdx", ".txt", ".png", ".jpg", ".svg"}:
        print("docs-only change: no gate needed")


if __name__ == "__main__":
    main()
