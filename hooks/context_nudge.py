#!/usr/bin/env python3
"""UserPromptSubmit: tell the operator (and Claude) when this session has grown expensive.

Why: 70% of main-session turns (Jun–Sep 2026) ran with >300k tokens of context and 35%
with >600k; every turn re-reads the whole context, so a marathon session costs several
times what the same work costs split into /handoff-sized sessions.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib import STATE_DIR, context_tokens, pick_tier, quota_state, read_input, run_failing_open  # noqa: E402


FRESH_SESSION = 60_000  # measured: the author's short sessions start at ~50–60k (system prompt, CLAUDE.md, tools)
POLICY = {"max": (300_000, 100_000), "saver": (200_000, 75_000)}  # (first nudge, repeat every +N)


def decide_nudge(ctx_tokens: int, last_nudged_at: int | None, tier: str = "max") -> str | None:
    """Return a one-line nudge to show the operator, or None to stay quiet.

    Cost-based: every message re-reads the whole context, so the multiple of a fresh
    session's context is what a message costs. Starts at 300k (200k when usage is ahead
    of pace), repeats only every +100k (+75k), and gets firmer from two steps past the first.
    """
    first, step = POLICY.get(tier, POLICY["max"])
    if ctx_tokens < first:
        return None
    if last_nudged_at is not None and ctx_tokens < last_nudged_at + step:
        return None
    k, x = ctx_tokens // 1000, ctx_tokens / FRESH_SESSION
    if ctx_tokens >= first + 2 * step:
        return f"ctx {k}k: each message now costs ~{x:.0f}× a fresh session. /handoff after this step, then /clear."
    return f"ctx {k}k (~{x:.0f}× a fresh session per message). Good moment for /handoff once this step is done."


def main():
    data = read_input()
    ctx = context_tokens(data.get("transcript_path"))
    if not ctx:
        return
    state_file = STATE_DIR / "nudge" / f"{data.get('session_id', 'unknown')}.json"
    try:
        last = json.loads(state_file.read_text()).get("last")
    except Exception:
        last = None
    if last is not None and ctx < last:  # /compact or /clear shrank it: start over
        last = None
    five, seven, resets = quota_state()
    msg = decide_nudge(ctx, last, pick_tier(five, seven, resets))
    if not msg:
        return
    state_file.parent.mkdir(parents=True, exist_ok=True)
    state_file.write_text(json.dumps({"last": ctx}))
    print(json.dumps({
        "systemMessage": msg,
        "hookSpecificOutput": {
            "hookEventName": "UserPromptSubmit",
            "additionalContext": f"Context is ~{ctx // 1000}k tokens. Finish the current step, then offer "
                                 "the operator a /handoff (don't interrupt work in progress).",
        },
    }))


if __name__ == "__main__":
    run_failing_open(main)
