#!/usr/bin/env python3
"""Install / uninstall the kit into ~/.claude.

  python3 install.py              # dry run: print what would change
  python3 install.py --apply      # back up, then install (symlinks + settings merge)
  python3 install.py --uninstall  # remove kit links/hooks, restore CLAUDE.md and prior settings values
  add --shell to also install the `claude` launcher in ~/.zshrc (starts on Fable or Opus by usage pace)

Everything is symlinked, so editing files in this repo takes effect immediately. The
settings merge only touches keys the kit owns; your auto-mode config, plugins, model,
and permissions are left as they are.
"""
import argparse
import json
import shutil
import sys
import time
from pathlib import Path

KIT = Path(__file__).resolve().parent
HOME = Path.home() / ".claude"
BACKUPS = HOME / "backups"
PY = sys.executable
MARK = "/.claude/kit/"

AGENTS = sorted(p.stem for p in (KIT / "agents").glob("*.md"))
SKILLS = sorted(p.name for p in (KIT / "skills").iterdir() if (p / "SKILL.md").exists())
ENV = {"CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH": "1", "CLAUDE_CODE_SUBAGENT_MODEL": "sonnet",
       "CLAUDE_CODE_SUBAGENT_EFFORT": "medium"}  # 2.1.316: agents that pin no effort ran at the session's
ATTRIBUTION = {"commit": "", "pr": "", "sessionUrl": False}  # sessionUrl: 2.1.281+; false form keeps older CLIs reading the file
PLAYWRIGHT_PLUGIN = "playwright@claude-plugins-official"
DEFAULT_MODEL = "fable[1m]"  # static default (desktop app, remote); the launcher adapts per session
ZSHRC = Path.home() / ".zshrc"
SHELL_START, SHELL_END = "# >>> claude-kit >>>", "# <<< claude-kit <<<"
SUBCOMMANDS = ("agents attach auth auto-mode doctor gateway import install logs mcp plugin plugins project "
               "respawn rm setup-token stop kill ultrareview update upgrade")
SHELL_BLOCK = f"""{SHELL_START}
# Start each Claude Code session on Fable while usage is on pace, else Opus (see claude-kit/bin/pick_model.py).
claude() {{
  case "$1" in {SUBCOMMANDS.replace(" ", "|")}) command claude "$@"; return;; esac
  case " $* " in *" --model "*|*" --model="*) command claude "$@"; return;; esac
  command claude --model "$({PY} ~/.claude/kit/bin/pick_model.py 2>/dev/null || echo 'fable[1m]')" "$@"
}}
{SHELL_END}
"""
PRIOR = HOME / "kit-state" / "prior-settings.json"  # pre-kit values of the keys the kit owns
ABSENT = "__absent__"


def hook(script, timeout=10, on_failure=None):
    h = {"type": "command", "command": f"{PY} ~/.claude/kit/hooks/{script}", "timeout": timeout}
    if on_failure:  # 2.1.295+: a guard that can't start, times out or prints garbage blocks the call
        h["onFailure"] = on_failure
    return h


HOOKS = {
    "PreToolUse": [{"matcher": "Bash", "hooks": [hook("guard.py", 20, on_failure="block")]},
                   {"matcher": "Agent|Task|Workflow", "hooks": [hook("agent_guard.py", on_failure="block")]}],
    "SessionStart": [{"hooks": [hook("session_start.py")]}],
    "UserPromptSubmit": [{"hooks": [hook("context_nudge.py", 5), hook("model_advisor.py", 5)]}],
    "Stop": [{"hooks": [hook("verify_gate.py")]}],
}
STATUSLINE = {"type": "command", "command": f"{PY} ~/.claude/kit/statusline.py", "padding": 0}


def is_kit_hook(entry):
    return any(MARK in h.get("command", "") for h in entry.get("hooks", []))


def merged_settings(s, force_statusline):
    s = json.loads(json.dumps(s))
    s.setdefault("env", {}).update(ENV)
    s["attribution"] = dict(ATTRIBUTION)
    hooks = s.setdefault("hooks", {})
    for event, entries in HOOKS.items():
        hooks[event] = [e for e in hooks.get(event, []) if not is_kit_hook(e)] + entries
    if force_statusline or "statusLine" not in s or MARK in s.get("statusLine", {}).get("command", ""):
        s["statusLine"] = STATUSLINE
    if MARK in s.get("subagentStatusLine", {}).get("command", ""):
        s.pop("subagentStatusLine")  # Claude Code 2.1.323 removed the setting; drop the entry older installs wrote
    s.setdefault("enabledPlugins", {})[PLAYWRIGHT_PLUGIN] = False  # the qa agent brings its own browser
    s["model"] = DEFAULT_MODEL
    return s


def link(target, link_path, actions, apply):
    if link_path.is_symlink() and link_path.resolve() == target.resolve():
        return
    actions.append(f"link  {link_path} -> {target}")
    if apply:
        if link_path.is_symlink() or link_path.is_file():
            link_path.unlink()
        elif link_path.is_dir():
            shutil.rmtree(link_path)
        link_path.parent.mkdir(parents=True, exist_ok=True)
        link_path.symlink_to(target)


def install(apply, force_statusline, shell=False):
    actions = []
    backup = BACKUPS / f"claude-kit-{time.strftime('%Y%m%d-%H%M%S')}-{time.time_ns() % 10**9:09d}"
    to_backup = [HOME / "CLAUDE.md", HOME / "settings.json"]
    to_backup += [HOME / "agents" / f"{a}.md" for a in AGENTS] + [HOME / "skills" / s for s in SKILLS]
    existing = [p for p in to_backup if p.exists() and not (p.is_symlink() and str(p.resolve()).startswith(str(KIT)))]
    if existing:
        actions.append(f"backup {len(existing)} item(s) -> {backup}")
        if apply:
            for p in existing:
                dest = backup / p.relative_to(HOME)
                dest.parent.mkdir(parents=True, exist_ok=True)
                (shutil.copytree if p.is_dir() and not p.is_symlink() else shutil.copy2)(p, dest)

    link(KIT, HOME / "kit", actions, apply)
    link(KIT / "global" / "CLAUDE.md", HOME / "CLAUDE.md", actions, apply)
    for a in AGENTS:
        link(KIT / "agents" / f"{a}.md", HOME / "agents" / f"{a}.md", actions, apply)
    for s in SKILLS:
        link(KIT / "skills" / s, HOME / "skills" / s, actions, apply)
    for d in (HOME / "skills", HOME / "agents"):  # a renamed or removed kit skill/agent leaves a dead link
        for p in sorted(d.iterdir()) if d.is_dir() else []:
            if p.is_symlink() and not p.exists() and str(Path(p.readlink())).startswith(str(KIT)):
                actions.append(f"remove stale link {p}")
                if apply:
                    p.unlink()

    settings_path = HOME / "settings.json"
    current = json.loads(settings_path.read_text()) if settings_path.exists() else {}
    new = merged_settings(current, force_statusline)
    if apply and not PRIOR.exists():  # first install only: remember what the kit replaces
        PRIOR.parent.mkdir(parents=True, exist_ok=True)
        PRIOR.write_text(json.dumps({
            "env": {k: current.get("env", {}).get(k, ABSENT) for k in ENV},
            "attribution": current.get("attribution", ABSENT),
            "statusLine": current.get("statusLine", ABSENT),
            "subagentStatusLine": current.get("subagentStatusLine", ABSENT),
            "playwright": current.get("enabledPlugins", {}).get(PLAYWRIGHT_PLUGIN, ABSENT),
            "model": current.get("model", ABSENT),
        }, indent=2))
    if new != current:
        changed = sorted(k for k in set(new) | set(current) if new.get(k) != current.get(k))
        actions.append(f"merge settings.json keys: {', '.join(changed)}")
        if apply:
            settings_path.write_text(json.dumps(new, indent=2, ensure_ascii=False) + "\n")
    if shell:
        rc = ZSHRC.read_text() if ZSHRC.exists() else ""
        if SHELL_START not in rc:
            actions.append(f"append claude() launcher to {ZSHRC}")
            if apply:
                if ZSHRC.exists():
                    BACKUPS.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(ZSHRC, BACKUPS / f"{backup.name}.zshrc")
                ZSHRC.write_text(rc + ("\n" if rc and not rc.endswith("\n") else "") + SHELL_BLOCK)
    for p in list((KIT / "hooks").glob("*.py")) + list((KIT / "bin").glob("*.py")) + [
            KIT / "statusline.py", KIT / "skills/preflight/preflight.sh"]:
        if apply:
            p.chmod(0o755)

    print(("APPLIED" if apply else "DRY RUN (use --apply)") + f" — {len(actions)} change(s)")
    for a in actions:
        print("  " + a)
    if apply and existing:
        print(f"\nBackup: {backup}\nUndo:   python3 {KIT / 'install.py'} --uninstall")


def uninstall():
    backups = sorted(BACKUPS.glob("claude-kit-*"))  # this install cycle only (older cycles are renamed)
    for p in [HOME / "kit", HOME / "CLAUDE.md"] + [HOME / "agents" / f"{a}.md" for a in AGENTS] + \
             [HOME / "skills" / s for s in SKILLS]:
        if p.is_symlink() and str(p.resolve()).startswith(str(KIT)):
            p.unlink()
            print(f"removed link {p}")
            # newest backup holding it = the file as it was just before the kit last replaced it
            src = next((b / p.relative_to(HOME) for b in reversed(backups) if (b / p.relative_to(HOME)).exists()), None)
            if src:
                (shutil.copytree if src.is_dir() else shutil.copy2)(src, p)
                print(f"restored   {p} from {src.relative_to(BACKUPS).parts[0]}")
    sp = HOME / "settings.json"
    if sp.exists():
        s = json.loads(sp.read_text())
        prior = json.loads(PRIOR.read_text()) if PRIOR.exists() else {}
        for event in list(s.get("hooks", {})):
            s["hooks"][event] = [e for e in s["hooks"][event] if not is_kit_hook(e)]
            if not s["hooks"][event]:
                del s["hooks"][event]
        if not s.get("hooks"):
            s.pop("hooks", None)

        def restore(container, key, value):
            if value == ABSENT:
                container.pop(key, None)
            else:
                container[key] = value

        if MARK in s.get("statusLine", {}).get("command", ""):
            restore(s, "statusLine", prior.get("statusLine", ABSENT))
        if MARK in s.get("subagentStatusLine", {}).get("command", ""):
            restore(s, "subagentStatusLine", prior.get("subagentStatusLine", ABSENT))
        for k in ENV:
            restore(s.setdefault("env", {}), k, prior.get("env", {}).get(k, ABSENT))
        restore(s, "attribution", prior.get("attribution", ABSENT))
        restore(s.setdefault("enabledPlugins", {}), PLAYWRIGHT_PLUGIN, prior.get("playwright", ABSENT))
        if s.get("model") == DEFAULT_MODEL:
            restore(s, "model", prior.get("model", ABSENT))
        sp.write_text(json.dumps(s, indent=2, ensure_ascii=False) + "\n")
        print("settings.json: kit keys removed, prior values restored")
    PRIOR.unlink(missing_ok=True)
    for b in backups:  # this cycle is done; a later install must restore from its own backups
        b.rename(b.with_name("restored-" + b.name))
    if ZSHRC.exists() and SHELL_START in ZSHRC.read_text():
        rc = ZSHRC.read_text()
        start, end = rc.index(SHELL_START), rc.index(SHELL_END) + len(SHELL_END)
        ZSHRC.write_text(rc[:start].rstrip("\n") + ("\n" if rc[:start].strip() else "") + rc[end:].lstrip("\n"))
        print(f"removed claude() launcher from {ZSHRC}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--uninstall", action="store_true")
    ap.add_argument("--force-statusline", action="store_true", help="replace an existing non-kit statusLine")
    ap.add_argument("--shell", action="store_true", help="also add the Fable/Opus `claude` launcher to ~/.zshrc")
    a = ap.parse_args()
    uninstall() if a.uninstall else install(a.apply, a.force_statusline, a.shell)
