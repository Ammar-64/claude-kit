---
name: preflight
description: Go/no-go check before merging, promoting develop→main, deploying or running a migration. Use whenever the operator asks "are we good?", "would this break anything?", "safe to merge?", "should I merge/deploy first?", "is 3080 safe to merge?".
argument-hint: "[PR numbers — defaults to this branch's PR]"
---

## Facts (collected by script before you read this)

!`bash ${CLAUDE_SKILL_DIR}/preflight.sh $ARGUMENTS`

## Decide

Turn the facts into a go/no-go. Every row gets ✅ / ❌ / ⚠️ and one line of evidence. Check
what the script can't see:

| Row | What to check |
|---|---|
| CI | Every check passed for the **exact head SHA** above. Pending counts as not green. |
| Review | Unresolved threads handled (spawn `pr-feedback` if you haven't looked this session). |
| Mergeable | `mergeable=MERGEABLE`, not behind in a way that changes the result. |
| Migrations | Order matters. The column/table must exist before code that reads it deploys. Prisma migrations are generated, never hand-written. Drizzle: indexes/CHECKs declared in the schema or `push` drops them. Who runs it on prod, and when? |
| Env / secrets | Each env var in the added lines exists in the **target** env *before* merge. Check names only, never values: `railway variables --json \| jq 'keys'`, `vercel env ls`, or the AWS `app_secrets` keys. On ECS a missing key fails every task. |
| Freezes & gates | Anything in the repo CLAUDE.md or project memory that says "not now": a release freeze, "never deploy during a live import", client sign-off. |
| Blast radius | Other open PRs in the same stack or area; shared libs (`libs/shared`) fan out to everything. |
| Rollback | How to undo it if it goes wrong (revert PR, down-migration, feature flag). |

If the diff touches money, payments, auth, tenant scoping, or data that can't be re-derived,
and nobody has reviewed it this session, spawn `reviewer` on it (model `opus` for money/data
paths) before saying GO.

## Answer

The first line is the verdict: **GO**, **GO after X**, or **NO-GO: reason**. Then the
table. Then the exact next commands in order. Any prod-affecting command goes to the operator,
e.g. "merge #3180 → wait for deploy → `! psql … -f migrations/0149.sql`". Under 250 words.
