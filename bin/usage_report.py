#!/usr/bin/env python3
"""Before/after report on how the main session is used: context per call, long-session share,
subagent models, browser bulk, skill use, guard denials, handoffs.

    usage_report.py [--install 2026-09-15] [--days 30]

Reads ~/.claude/projects/*/*.jsonl (main sessions) and */<session>/subagents/*.jsonl, plus the
kit's state dir. Read-only. Numbers are per day so the two windows compare.
"""
import argparse
import collections
import glob
import json
import os
import re
import statistics
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "hooks"))
from lib import HANDOFF_ROOT, STATE_DIR  # noqa: E402

ROOT = Path.home() / ".claude" / "projects"
BROWSER = re.compile(r"^mcp__(?:claude-in-chrome|playwright|plugin_playwright_playwright)__")
SKILL = re.compile(r"<command-name>(/[\w-]+)</command-name>|^(/[\w-]+)\b")
FAMILIES = ("fable", "opus", "sonnet", "haiku")


def family(model):
    m = (model or "").lower()
    return next((f for f in FAMILIES if f in m), "other")


def ts(s):
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except Exception:
        return None


class Window:
    def __init__(self, name, start, end):
        self.name, self.start, self.end = name, start, end
        self.days = max((end - start) / 86400, 1e-9)
        self.main_ctx = []            # context tokens per main-session API call
        self.tokens = collections.Counter()   # (main|agent, family) -> context tokens
        self.calls = collections.Counter()
        self.prompts = 0
        self.skills = collections.Counter()
        self.tool_bytes = collections.Counter()  # browser|other -> bytes of tool results in main
        self.sessions = {}            # id -> [first, last, compactions, max_ctx, prompts]
        self.denies = collections.Counter()
        self.handoffs = 0
        self.nudges = 0

    def has(self, t):
        return t is not None and self.start <= t < self.end


def scan(windows):
    main_files = sorted(glob.glob(str(ROOT / "*" / "*.jsonl")))
    agent_files = sorted(glob.glob(str(ROOT / "*" / "*" / "subagents" / "*.jsonl")))
    for path in main_files + agent_files:
        is_agent = "/subagents/" in path
        tool_names = {}
        with open(path, errors="ignore") as fh:
            for line in fh:
                if '"type":"assistant"' not in line and '"type":"user"' not in line:
                    continue
                try:
                    d = json.loads(line)
                except Exception:
                    continue
                t = ts(d.get("timestamp", ""))
                w = next((w for w in windows if w.has(t)), None)
                if w is None:
                    continue
                msg = d.get("message") or {}
                sid = d.get("sessionId", "?")
                if d.get("type") == "assistant":
                    u = msg.get("usage") or {}
                    ctx = (u.get("input_tokens") or 0) + (u.get("cache_read_input_tokens") or 0) + (u.get("cache_creation_input_tokens") or 0)
                    fam = family(msg.get("model"))
                    for c in msg.get("content") or []:
                        if isinstance(c, dict) and c.get("type") == "tool_use":
                            tool_names[c.get("id")] = c.get("name", "")
                    if not ctx or msg.get("model") == "<synthetic>":
                        continue
                    kind = "agent" if (is_agent or d.get("isSidechain")) else "main"
                    w.tokens[(kind, fam)] += ctx
                    w.calls[(kind, fam)] += 1
                    if kind == "main":
                        w.main_ctx.append(ctx)
                        s = w.sessions.setdefault(sid, [t, t, 0, 0, 0])
                        s[0], s[1], s[3] = min(s[0], t), max(s[1], t), max(s[3], ctx)
                else:
                    if is_agent or d.get("isSidechain"):
                        continue
                    if d.get("isCompactSummary"):
                        w.sessions.setdefault(sid, [t, t, 0, 0, 0])[2] += 1
                    content = msg.get("content")
                    if isinstance(content, list):
                        for c in content:
                            if isinstance(c, dict) and c.get("type") == "tool_result":
                                name = tool_names.get(c.get("tool_use_id"), "")
                                w.tool_bytes["browser" if BROWSER.match(name) else "other"] += len(json.dumps(c))
                        texts = [c.get("text", "") for c in content if isinstance(c, dict) and c.get("type") == "text"]
                    else:
                        texts = [content or ""]
                    text = "\n".join(texts).strip()
                    if text and not d.get("isMeta") and not text.startswith("<"):
                        w.prompts += 1
                        w.sessions.setdefault(sid, [t, t, 0, 0, 0])[4] += 1
                    for m in SKILL.finditer("\n".join(texts)):
                        w.skills[m.group(1) or m.group(2)] += 1
    # kit state
    log = STATE_DIR / "guard.log"
    if log.exists():
        for line in log.read_text(errors="ignore").splitlines():
            m = re.match(r"(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) (DENY|APPROVED?) (\S+)", line)
            if not m:
                continue
            t = time.mktime(time.strptime(m.group(1), "%Y-%m-%d %H:%M:%S"))
            for w in windows:
                if w.has(t):
                    w.denies[m.group(3)] += 1
    for w in windows:
        w.handoffs = sum(1 for p in HANDOFF_ROOT.glob("*/*.md") if w.has(p.stat().st_mtime))
        w.nudges = sum(1 for p in (STATE_DIR / "nudge").glob("*.json") if w.has(p.stat().st_mtime)) if (STATE_DIR / "nudge").exists() else 0


def pct(xs, k):
    return 100 * sum(1 for x in xs if x > k) / len(xs) if xs else 0


def fmt_tokens(n):
    return f"{n / 1e9:.2f}B" if n >= 1e9 else f"{n / 1e6:.0f}M" if n >= 1e6 else f"{n / 1e3:.0f}k"


def report(windows):
    rows = []
    def row(label, f, note=""):
        rows.append((label, *(f(w) for w in windows), note))
    row("days in window", lambda w: f"{w.days:.0f}")
    row("main-session API calls / day", lambda w: f"{len(w.main_ctx) / w.days:.0f}")
    row("main context tokens / day", lambda w: fmt_tokens(sum(w.main_ctx) / w.days), "the 82%")
    row("median context per main call", lambda w: fmt_tokens(statistics.median(w.main_ctx)) if w.main_ctx else "-")
    row("main calls with ctx > 300k", lambda w: f"{pct(w.main_ctx, 300_000):.0f}%", "was 70%")
    row("main calls with ctx > 600k", lambda w: f"{pct(w.main_ctx, 600_000):.0f}%", "was 35%")
    row("subagent context tokens / day", lambda w: fmt_tokens(sum(v for (k, f), v in w.tokens.items() if k == "agent") / w.days))
    row("  of which on fable/opus", lambda w: (lambda a, b: f"{100 * a / b:.0f}%" if b else "-")(
        sum(v for (k, f), v in w.tokens.items() if k == "agent" and f in ("fable", "opus")),
        sum(v for (k, f), v in w.tokens.items() if k == "agent")), "was 70%")
    row("subagent tokens fable / opus / sonnet / haiku", lambda w: " / ".join(fmt_tokens(w.tokens[("agent", f)]) for f in FAMILIES), "fable must be 0 after install")
    row("main tokens on fable / opus / sonnet", lambda w: " / ".join(fmt_tokens(w.tokens[("main", f)]) for f in ("fable", "opus", "sonnet")))
    row("prompts typed / day", lambda w: f"{w.prompts / w.days:.0f}")
    row("main tokens per prompt", lambda w: fmt_tokens(sum(w.main_ctx) / w.prompts) if w.prompts else "-", "cost of one of your messages")
    row("sessions touched", lambda w: f"{len(w.sessions)}")
    row("median session span", lambda w: (lambda xs: f"{statistics.median(xs) / 86400:.1f}d" if xs else "-")([s[1] - s[0] for s in w.sessions.values() if s[1] > s[0]]))
    row("compactions", lambda w: f"{sum(s[2] for s in w.sessions.values())}")
    row("browser tool output into main / day", lambda w: f"{w.tool_bytes['browser'] / w.days / 2**20:.1f}MB", "was ~1MB/day")
    row("all tool output into main / day", lambda w: f"{w.tool_bytes['other'] / w.days / 2**20:.1f}MB")
    row("skills used", lambda w: ", ".join(f"{k} {v}" for k, v in w.skills.most_common(8)) or "-")
    row("guard denials", lambda w: ", ".join(f"{k} {v}" for k, v in w.denies.most_common(6)) or "-")
    row("handoffs written", lambda w: f"{w.handoffs}")
    width = max(len(r[0]) for r in rows)
    print(f"{'metric':<{width}}  " + "  ".join(f"{w.name:<22}" for w in windows) + "  note")
    for r in rows:
        wide = r[0] in ("skills used", "guard denials")
        print(f"{r[0]:<{width}}  " + "  ".join((str(v) if wide else f"{str(v)[:22]:<22}") if i < len(windows) else str(v) for i, v in enumerate(r[1:])))
    long_after = sorted(windows[-1].sessions.items(), key=lambda kv: -kv[1][3])[:5]
    if long_after:
        print(f"\nLargest sessions since install (max ctx · prompts · span):")
        for sid, s in long_after:
            print(f"  {sid[:8]}  {fmt_tokens(s[3]):>6} · {s[4]:>3} prompts · {(s[1] - s[0]) / 86400:.1f}d")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--install", default="2026-09-15")
    ap.add_argument("--days", type=int, default=30, help="length of the before window")
    a = ap.parse_args()
    inst = time.mktime(time.strptime(a.install, "%Y-%m-%d"))
    now = time.time()
    windows = [Window(f"before ({a.days}d)", inst - a.days * 86400, inst), Window("since install", inst, now)]
    scan(windows)
    report(windows)


if __name__ == "__main__":
    main()
