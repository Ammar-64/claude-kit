#!/usr/bin/env python3
"""PreToolUse(Agent) guard: every subagent runs on a model someone chose on purpose.

Evidence (Jun–Sep 2026 transcripts): 4.2B of the 6B subagent tokens ran on Opus/Fable,
mostly general-purpose agents spawned without a model and plugin agents declared
`model: inherit` — so they ran on the main session's model.
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib import context_tokens, deny, log, read_input, run_failing_open  # noqa: E402

# Agents whose frontmatter pins a non-inherit model (kit agents + verified plugin agents).
PINNED = {"qa", "ci-doctor", "pr-feedback", "ops", "reviewer", "implementer",
          "feature-dev:code-explorer", "feature-dev:code-architect", "feature-dev:code-reviewer"}
FORK_CONTEXT_LIMIT = 150_000


def main():
    data = read_input()
    tool = data.get("tool_name")
    if tool not in ("Agent", "Task", "Workflow"):
        return
    inp = data.get("tool_input") or {}
    kind = inp.get("subagent_type") or ("workflow" if tool == "Workflow" else "general-purpose")
    model = (inp.get("model") or "").lower()

    def block(rule, reason):
        log("guard.log", f"DENY {rule} type={kind} model={model or '-'}")
        deny(reason, rule)

    if data.get("agent_id"):
        block("nested-agent", "Subagents don't spawn subagents. Do the work yourself or put the "
              "request in your report for the lead.")
    if tool == "Workflow":  # workflow stages follow the subagent model order; only an explicit fable needs catching
        script = inp.get("script") or ""
        if not script and inp.get("scriptPath"):
            try:
                script = Path(inp["scriptPath"]).read_text(errors="ignore")
            except OSError:
                script = ""
        if re.search(r"model\s*:\s*['\"][^'\"]*(?:fable|mythos)", script, re.I):
            block("fable-subagent", "A workflow stage names model 'fable'. Workflow agents follow the subagent "
                  "rules: sonnet by default, haiku to locate, opus only for hard logic.")
        return
    if kind == "fork":
        ctx = context_tokens(data.get("transcript_path"))
        if ctx > FORK_CONTEXT_LIMIT:
            block("fork-context", f"A fork copies this whole conversation (~{ctx // 1000}k tokens) onto the "
                  "main model. Brief a pinned agent (implementer/reviewer/Explore with a model) instead.")
        return
    if "fable" in model or "mythos" in model:  # alias, `fable[1m]`, or a full id such as claude-fable-5-2
        block("fable-subagent", "Never run a subagent on fable. Use sonnet (default), haiku (locating), "
              "or opus (logic on money/data-integrity paths).")
    if not model and kind not in PINNED:
        block("unpinned-model", f"`{kind}` has no pinned model: Explore and Plan would inherit the main session's "
              "model, other agents fall back to CLAUDE_CODE_SUBAGENT_MODEL. Choose on purpose and pass `model`: "
              "haiku to locate files, sonnet by default, opus only for hard logic.")


if __name__ == "__main__":
    run_failing_open(main)
