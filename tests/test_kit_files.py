#!/usr/bin/env python3
"""Static checks on agents/ and skills/ against the documented frontmatter (code.claude.com/docs,
fetched 2026-09-14).   python3 tests/test_kit_files.py"""
import re
import sys
from pathlib import Path

KIT = Path(__file__).resolve().parent.parent
AGENT_KEYS = {"name", "description", "tools", "disallowedTools", "model", "permissionMode", "maxTurns", "skills", "omitClaudeMd",
              "mcpServers", "hooks", "memory", "background", "effort", "isolation", "color", "initialPrompt",
              "experimental"}
SKILL_KEYS = {"name", "description", "argument-hint", "arguments", "disable-model-invocation", "user-invocable",
              "allowed-tools", "model", "effort", "context", "agent", "background", "hooks", "when_to_use"}
MODELS = {"sonnet", "opus", "haiku"}  # never fable/inherit for a kit agent
EFFORT = {"low", "medium", "high", "xhigh", "max"}
COLORS = {"red", "blue", "green", "yellow", "purple", "orange", "pink", "cyan"}
fails, n = [], 0


def check(ok, label):
    global n
    n += 1
    if not ok:
        fails.append(label)


def frontmatter(path):
    text = path.read_text()
    m = re.match(r"---\n(.*?)\n---\n", text, re.S)
    keys = {}
    if m:
        for line in m.group(1).splitlines():
            km = re.match(r"([A-Za-z][\w-]*):\s*(.*)", line)
            if km:
                keys[km.group(1)] = km.group(2).strip()
    return keys, text


agents = {}
for p in sorted((KIT / "agents").glob("*.md")):
    fm, _ = frontmatter(p)
    agents[p.stem] = fm
    check(fm.get("name") == p.stem, f"{p.name}: name matches file")
    check(set(fm) <= AGENT_KEYS, f"{p.name}: unknown keys {set(fm) - AGENT_KEYS}")
    check(fm.get("model") in MODELS, f"{p.name}: pinned model ({fm.get('model')})")
    check(fm.get("effort") in EFFORT, f"{p.name}: effort set")
    check(fm.get("color") in COLORS, f"{p.name}: color valid")
    tools = [t.strip() for t in fm.get("tools", "").split(",")]
    check("Agent" not in tools and "Task" not in tools, f"{p.name}: cannot spawn agents")
    check(len(fm.get("description", "")) > 40, f"{p.name}: description says when to use it")

sys.path.insert(0, str(KIT / "hooks"))
import guard  # noqa: E402
import agent_guard  # noqa: E402

writers = {a for a, fm in agents.items() if "Edit" in fm.get("tools", "") and "Edit" not in fm.get("disallowedTools", "")}
check(writers == {"implementer"}, f"only implementer can edit files (got {writers})")
check(set(agents) - {"implementer"} <= guard.READONLY_AGENTS, "every read-only agent is enforced by guard.py")
check(set(agents) <= agent_guard.PINNED, "agent_guard knows every kit agent is pinned")

for d in sorted((KIT / "skills").iterdir()):
    p = d / "SKILL.md"
    fm, text = frontmatter(p)
    check(set(fm) <= SKILL_KEYS, f"skills/{d.name}: unknown keys {set(fm) - SKILL_KEYS}")
    check(len(fm.get("description", "")) > 40, f"skills/{d.name}: description")
    if fm.get("context") == "fork":
        check(fm.get("agent") in agents, f"skills/{d.name}: forks into a kit agent")
    for cmd in re.findall(r"!`([^`]+)`", text):
        safe = "|| " in cmd or "2>/dev/null" in cmd or cmd.startswith("bash ${CLAUDE_SKILL_DIR}/") \
            or cmd.startswith("python3 ~/.claude/kit/")
        check(safe, f"skills/{d.name}: injection can abort the skill on non-zero exit: {cmd[:60]}")
    for ref in re.findall(r"\]\(([\w./-]+\.md)\)", text):
        check((d / ref).exists(), f"skills/{d.name}: link to missing {ref}")

claude_md = (KIT / "global/CLAUDE.md").read_text()
words = len(claude_md.split())
check(words < 1200, f"global CLAUDE.md stays short — every subagent pays for it ({words} words)")

print(f"{n - len(fails)}/{n} checks passed")
for f in fails:
    print("FAIL " + f)
sys.exit(1 if fails else 0)
