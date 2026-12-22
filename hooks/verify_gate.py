#!/usr/bin/env python3
"""Stop hook: code edited since the operator's last message must be verified before Claude stops.

"Verified" means a test, typecheck, lint, or build ran after the last code edit, or a QA
check (qa agent / browser tools) for UI work. Otherwise Claude gets one more turn to run
the gate or say plainly that the change is unverified. It never loops: a second stop
(stop_hook_active) or a reply that already admits "unverified" passes.

Why: "are you confident nothing would break?" is one of the operator's most repeated questions,
and one team repo's docs list tests that "passed" only because nothing ran them.
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib import log, read_input  # noqa: E402

CODE = re.compile(r"\.(tsx?|jsx?|mjs|cjs|py|sql|prisma|go|rs|java|kt|swift|rb|php|vue|svelte|css|scss|sh)$"
                  r"|(^|/)(package|tsconfig[\w.-]*)\.json$|(^|/)Dockerfile[\w.-]*$|\.ya?ml$")
SKIP_PATHS = re.compile(r"^(/tmp/|/private/|/var/folders/)|/\.claude/")
GATE = re.compile(
    r"\b(?:pnpm|npm|yarn|npx|bun|nx|turbo)\b[^\n;&|]*\b(?:test|tests|lint|typecheck|type-check|check|build|tsc|vitest"
    r"|jest|eslint|e2e)\b|(?:^|[\s;&|(])(?:vitest|jest|pytest|tsc|eslint|mypy|ruff|go\s+test|cargo\s+test"
    r"|playwright\s+test)\b|(?:typecheck|unit-test|e2e|ci-local|dev-start)\.sh\b|python3?\s+-m\s+pytest"
    r"|docker(?:\s+compose)?\s+build\b")
QA_TOOLS = re.compile(r"^mcp__(?:playwright|plugin_playwright_playwright|claude-in-chrome)__")
ADMITTED = re.compile(r"\bunverified\b|\bnot (?:yet )?(?:verified|tested|run)\b|didn'?t run|haven'?t run|no tests? (?:ran|run)", re.I)


def turn_entries(transcript_path, tail_bytes=4_000_000):
    """Main-thread entries since the most recent human-typed message."""
    try:
        with open(transcript_path, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - tail_bytes))
            lines = f.read().decode("utf-8", "ignore").splitlines()
    except (OSError, TypeError):
        return []
    entries = []
    for ln in lines:
        try:
            entries.append(json.loads(ln))
        except Exception:
            continue
    for i in range(len(entries) - 1, -1, -1):
        m = entries[i]
        if m.get("type") != "user" or m.get("isMeta") or m.get("isSidechain"):
            continue
        c = (m.get("message") or {}).get("content")
        human = (isinstance(c, str) and not c.lstrip().startswith(("<command-", "<local-command", "<system-reminder"))) \
            or (isinstance(c, list) and not any(isinstance(b, dict) and b.get("type") == "tool_result" for b in c)
                and any(isinstance(b, dict) and b.get("type") == "text" for b in c))
        if human:
            return entries[i + 1:]
    return entries


def tool_uses(entries):
    for m in entries:
        if m.get("type") != "assistant" or m.get("isSidechain"):
            continue
        c = (m.get("message") or {}).get("content")
        for b in c if isinstance(c, list) else []:
            if isinstance(b, dict) and b.get("type") == "tool_use":
                yield b.get("name", ""), b.get("input") or {}


NON_EXEC = re.compile(r"^\s*(?:git|gh|cat|sed|grep|rg|ls|head|tail|wc|diff|echo|printf|cp|mv|rm|chmod|open|cd|find|awk|jq)\b")


def exercised(path, command):
    """A later command that runs the edited file (script run, CLI subcommand) exercised it;
    one that only names it (git add, cat, grep) did not."""
    name = Path(path).name
    stem = name.split(".")[0]
    runs = " ".join(seg for seg in re.split(r"&&|\|\||;|\||\n", command) if not NON_EXEC.match(seg))
    return name in runs or (len(stem) > 3 and re.search(rf"\b{re.escape(stem)}\b", runs) is not None)


def unverified_edits(entries):
    pending = {}
    for name, inp in tool_uses(entries):
        if name in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
            path = inp.get("file_path") or inp.get("notebook_path") or ""
            if CODE.search(path) and not SKIP_PATHS.search(path):
                pending[path] = True
        elif name == "Bash":
            cmd = inp.get("command", "")
            if GATE.search(cmd):
                pending.clear()
            else:
                for path in [p for p in pending if exercised(p, cmd)]:
                    del pending[path]
        elif (name in ("Agent", "Task") and inp.get("subagent_type") in ("qa", "reviewer", "implementer")) \
                or (name == "Skill" and str(inp.get("skill", "")).split(":")[-1] in ("qa", "preflight", "ship", "ship-pr", "pr")) \
                or QA_TOOLS.match(name):
            pending.clear()
    return sorted(pending)


def main():
    data = read_input()
    if data.get("stop_hook_active") or data.get("agent_id"):
        return
    if ADMITTED.search(data.get("last_assistant_message") or ""):
        return
    files = unverified_edits(turn_entries(data.get("transcript_path")))
    if not files:
        return
    shown = ", ".join(Path(f).name for f in files[:4]) + (f" +{len(files) - 4}" if len(files) > 4 else "")
    log("guard.log", f"VERIFY-GATE cwd={data.get('cwd')} files={shown}")
    print(f"[kit-verify] You changed code ({shown}) and nothing checked it afterwards. Run the "
          "repo's gate for the touched packages (typecheck/test/lint, or /qa for UI) and report the "
          "real result, or tell the operator plainly that the change is unverified and why.", file=sys.stderr)
    sys.exit(2)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as e:
        log("errors.log", f"verify_gate: {type(e).__name__}: {e}")
    sys.exit(0)
