---
name: ops
description: Check production/staging health and logs in an isolated read-only ops agent (Railway, Vercel, AWS, Sentry) and get back status, timeline, top errors and likely cause. Use for "check the logs", "how is the live app doing", "I got AWS alert emails", "it redeployed, check it".
argument-hint: "[what happened / which env / time window]"
context: fork
agent: ops
background: false
---

Project directory: ${CLAUDE_PROJECT_DIR}

Investigate: $ARGUMENTS

If nothing specific was asked: check prod, then staging, over the last 24h, with extra
attention to the window around the most recent deploy.
