#!/usr/bin/env python3
"""Round-trip install → reinstall → uninstall against a sandbox copy of ~/.claude.

  python3 tests/test_install.py   (exit 1 on failure; never touches the real ~/.claude)
"""
import filecmp
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

KIT = Path(__file__).resolve().parent.parent
REAL = Path.home() / ".claude"
home = Path(tempfile.mkdtemp(prefix="kit-home-"))
(home / ".claude").mkdir()
for name in ("settings.json", "CLAUDE.md"):
    if (REAL / name).exists():
        shutil.copy2((REAL / name).resolve(), home / ".claude" / name)
# seed a pre-kit state: strip anything the kit itself may have added to the real settings
_s = json.loads((home / ".claude" / "settings.json").read_text())
for ev in list(_s.get("hooks", {})):
    _s["hooks"][ev] = [e for e in _s["hooks"][ev] if not any("/.claude/kit/" in h.get("command", "") for h in e.get("hooks", []))]
    if not _s["hooks"][ev]:
        del _s["hooks"][ev]
if not _s.get("hooks"):
    _s.pop("hooks", None)
if "/.claude/kit/" in _s.get("statusLine", {}).get("command", ""):
    _s.pop("statusLine")
if "/.claude/kit/" in _s.get("subagentStatusLine", {}).get("command", ""):
    _s.pop("subagentStatusLine")
_s.pop("attribution", None)
for k in ("CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH", "CLAUDE_CODE_SUBAGENT_MODEL", "CLAUDE_CODE_SUBAGENT_EFFORT"):
    _s.get("env", {}).pop(k, None)
(home / ".claude" / "settings.json").write_text(json.dumps(_s, indent=2))
original = _s
ZSHRC_ORIGINAL = "export PATH=$HOME/bin:$PATH\nalias ll='ls -la'\n"
(home / ".zshrc").write_text(ZSHRC_ORIGINAL)
env = {**os.environ, "HOME": str(home)}
checks = []


def run(*args):
    return subprocess.run([sys.executable, str(KIT / "install.py"), *args], env=env, capture_output=True, text=True)


def settings():
    return json.loads((home / ".claude" / "settings.json").read_text())


run("--apply", "--shell")
run("--apply", "--shell")  # reinstall must not duplicate hooks or clobber the recorded prior state
s = settings()
kit_hooks = sum(1 for ev in s["hooks"].values() for e in ev for h in e["hooks"] if "/.claude/kit/" in h["command"])
checks.append((kit_hooks == 6, f"6 kit hooks after two installs (got {kit_hooks})"))
# a renamed kit skill leaves a dead link; someone else's dead link is not ours to remove
(home / ".claude/skills/ship").symlink_to(KIT / "skills" / "ship")
(home / ".claude/skills/theirs").symlink_to(home / "nowhere")
run("--apply", "--shell")
checks.append((not (home / ".claude/skills/ship").is_symlink() and (home / ".claude/skills/theirs").is_symlink(),
               "dead kit skill link pruned, foreign dead link kept"))
(home / ".claude/skills/theirs").unlink()
checks.append((s.get("model") == "fable[1m]", "default model fable[1m]"))
checks.append(("Stop" in s["hooks"], "verify gate on Stop"))
rc = (home / ".zshrc").read_text()
checks.append((rc.count("# >>> claude-kit >>>") == 1 and rc.startswith(ZSHRC_ORIGINAL), "zshrc launcher added once, existing lines kept"))

# the launcher, in a real zsh, against a fake `claude` that echoes its args
fakebin = home / "fakebin"
fakebin.mkdir()
(fakebin / "claude").write_text("#!/bin/sh\necho \"ARGS: $*\"\n")
(fakebin / "claude").chmod(0o755)
def zsh(args):
    return subprocess.run(["zsh", "-c", f"source {home / '.zshrc'}; claude {args}"], capture_output=True, text=True,
                          env={**env, "PATH": f"{fakebin}:{os.environ['PATH']}"}).stdout.strip()
out = zsh("'fix the header'")
checks.append((out in ("ARGS: --model fable[1m] fix the header", "ARGS: --model opus[1m] fix the header"),
               f"launcher injects a tiered model ({out})"))
checks.append((zsh("mcp list") == "ARGS: mcp list", "launcher leaves subcommands alone"))
checks.append((zsh("--model sonnet -p hi") == "ARGS: --model sonnet -p hi", "launcher respects an explicit --model"))
checks.append((s["attribution"] == {"commit": "", "pr": "", "sessionUrl": False}, "attribution hidden"))
checks.append(("subagentStatusLine" not in s, "removed subagentStatusLine setting is not written"))
sys.path.insert(0, str(KIT))
import install  # noqa: E402  (constants and pure functions only; nothing runs on import)
_old = install.merged_settings({"subagentStatusLine": {"type": "command", "command": "python3 ~/.claude/kit/subagent_statusline.py"}}, False)
_own = install.merged_settings({"subagentStatusLine": {"type": "command", "command": "my-own-line"}}, False)
checks.append(("subagentStatusLine" not in _old and _own["subagentStatusLine"]["command"] == "my-own-line",
               "an older install's subagentStatusLine is dropped, someone else's is kept"))
checks.append((s["env"].get("CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH") == "1", "spawn depth 1"))
checks.append((s["env"].get("CLAUDE_CODE_SUBAGENT_EFFORT") == "medium", "unpinned subagent effort capped at medium"))
_pre = [h for e in s["hooks"]["PreToolUse"] for h in e["hooks"] if "/.claude/kit/" in h.get("command", "")]
checks.append((len(_pre) == 2 and all(h.get("onFailure") == "block" for h in _pre), "both PreToolUse guards fail closed"))
checks.append((any(e.get("matcher") == "Agent|Task|Workflow" for e in s["hooks"]["PreToolUse"]), "agent guard also matches Workflow"))
untouched = [k for k in original if k not in ("env", "hooks", "attribution", "statusLine", "subagentStatusLine", "enabledPlugins", "model")
             and original[k] != s.get(k)]
checks.append((not untouched, f"user-owned keys untouched {untouched}"))
checks.append(((home / ".claude/CLAUDE.md").is_symlink(), "CLAUDE.md linked to kit"))
checks.append(((home / ".claude/agents/reviewer.md").resolve() == KIT / "agents/reviewer.md", "agents linked"))
checks.append(((home / ".claude/skills/handoff/SKILL.md").exists(), "skills linked"))

run("--uninstall")
after = settings()
checks.append((after == original, "settings.json identical to the original after uninstall"
               + ("" if after == original else f": {[k for k in set(after) | set(original) if after.get(k) != original.get(k)]}")))
restored = home / ".claude/CLAUDE.md"
checks.append((restored.exists() and not restored.is_symlink()
               and filecmp.cmp(restored, (REAL / "CLAUDE.md").resolve(), shallow=False)
               if not (REAL / "CLAUDE.md").is_symlink() else True, "CLAUDE.md restored byte-for-byte"))
checks.append((not (home / ".claude/agents/reviewer.md").exists(), "agent links removed"))
checks.append(((home / ".zshrc").read_text() == ZSHRC_ORIGINAL, "zshrc restored exactly"))

# R7a (reviewer's scenario): install → uninstall → edit CLAUDE.md → install → uninstall keeps the edit
(home / ".claude/CLAUDE.md").write_text("v2 edited after uninstall\n")
run("--apply")
run("--uninstall")
checks.append(((home / ".claude/CLAUDE.md").read_text() == "v2 edited after uninstall\n",
               "R7a a later install cycle restores the edited CLAUDE.md, not the first-ever backup"))
# R7b: the linked CLAUDE.md replaced by hand while installed, then reinstalled → uninstall restores the hand edit
run("--apply")
(home / ".claude/CLAUDE.md").unlink()
(home / ".claude/CLAUDE.md").write_text("v3 replaced while installed\n")
run("--apply")
run("--uninstall")
checks.append(((home / ".claude/CLAUDE.md").read_text() == "v3 replaced while installed\n",
               "R7b uninstall restores the newest pre-kit version"))

# R8: fresh machine with only a .zshrc
fresh = Path(tempfile.mkdtemp(prefix="kit-fresh-"))
(fresh / ".zshrc").write_text("alias ll='ls -la'\n")
r8 = subprocess.run([sys.executable, str(KIT / "install.py"), "--apply", "--shell"], capture_output=True, text=True,
                    env={**os.environ, "HOME": str(fresh)})
checks.append((r8.returncode == 0 and "# >>> claude-kit >>>" in (fresh / ".zshrc").read_text(),
               "R8 --shell works on a fresh machine" + ("" if r8.returncode == 0 else f": {r8.stderr[-200:]}")))
shutil.rmtree(fresh)

for ok, name in checks:
    print(("PASS " if ok else "FAIL ") + name)
shutil.rmtree(home)
sys.exit(0 if all(ok for ok, _ in checks) else 1)
