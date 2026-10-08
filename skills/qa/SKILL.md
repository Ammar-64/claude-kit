---
name: qa
description: Run browser QA on a page or flow in an isolated qa agent and get back a verdict table plus screenshot paths, without screenshots landing in this conversation. Use for "check the page", "does it look right", "test the flow", "is it live".
argument-hint: "<url or page> <what to check>"
context: fork
agent: qa
background: false
---

Project directory: ${CLAUDE_PROJECT_DIR}

Check: $ARGUMENTS

If no URL is given, find the local dev server for this project (see your instructions). If
the request names staging or prod, use the deployed URL from the repo docs or project memory.
