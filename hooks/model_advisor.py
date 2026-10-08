#!/usr/bin/env python3
"""UserPromptSubmit: keep the model tier matched to usage headroom.

Hooks can't switch models (and rate limits never trigger fallbackModel), so this does
the next best thing: it tells Claude the tier its subagents should use, and tells the operator
when a `/model` switch is due. It only speaks when something changed.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib import STATE_DIR, pick_tier, quota_state, read_input, run_failing_open, week_elapsed  # noqa: E402

AGENTS = {"max": "Tier MAX: you run on Fable; implementer and reviewer run on opus (their default).",
          "saver": "Tier SAVER (usage ahead of pace): pass model \"sonnet\" to implementer and reviewer "
                   "unless the change is money- or data-integrity-critical."}


def pct(v):
    """Claude Code omits a usage window it has no data for."""
    return "n/a" if v is None else f"{v:.0f}%"


def current_model(transcript_path):
    try:
        with open(transcript_path, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 1_000_000))
            lines = f.read().decode("utf-8", "ignore").splitlines()
    except Exception:
        return ""
    for ln in reversed(lines):
        if '"model"' in ln and '"assistant"' in ln:
            try:
                m = json.loads(ln)
            except Exception:
                continue
            model = (m.get("message") or {}).get("model", "")
            if m.get("type") == "assistant" and model.startswith("claude-"):
                return model
    return ""


def main():
    data = read_input()
    five, seven, resets = quota_state()
    if five is None and seven is None:
        return
    state_file = STATE_DIR / "advisor" / f"{data.get('session_id', 'unknown')}.json"
    try:
        st = json.loads(state_file.read_text())
    except Exception:
        st = {}
    tier = pick_tier(five, seven, resets, prev=st.get("tier"))
    model = current_model(data.get("transcript_path"))
    on_fable = "fable" in model
    out, hso = {}, {"hookEventName": "UserPromptSubmit"}

    if tier != st.get("tier"):
        el = week_elapsed(resets)
        pace = f"5h {pct(five)}, 7d {pct(seven)}" + (f" at {el * 100:.0f}% of the week" if el is not None else "")
        hso["additionalContext"] = f"[kit] {pace}. {AGENTS[tier]}"
    advice = None
    if model and tier == "saver" and on_fable:
        advice = "saver"
    elif model and tier == "max" and not on_fable:
        advice = "max"
    if advice and advice != st.get("advised"):
        out["systemMessage"] = (
            f"Usage is ahead of pace (5h {pct(five)}, 7d {pct(seven)}). `/model opus[1m]` stretches the week; "
            "Fable comes back when there's headroom." if advice == "saver" else
            "Usage headroom is back. `/model fable[1m]` for maximum quality.")
    st.update(tier=tier, advised=advice)  # same advice isn't repeated; a switch clears it
    state_file.parent.mkdir(parents=True, exist_ok=True)
    state_file.write_text(json.dumps(st))
    if len(hso) > 1:
        out["hookSpecificOutput"] = hso
    if out:
        print(json.dumps(out))


if __name__ == "__main__":
    run_failing_open(main)
