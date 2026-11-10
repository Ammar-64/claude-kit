#!/usr/bin/env python3
"""Run: python3 tests/test_hooks.py   (exit 1 on any failure)

Every case runs the real hook entry point as Claude Code would (JSON on stdin), inside
throwaway git repos, with policy/state/handoff dirs redirected to a temp folder.
"""
import json
import time
import os
import subprocess
import sys
import tempfile
from pathlib import Path

KIT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="kit-test-"))
ENV = {**os.environ, "CLAUDE_KIT_STATE": str(TMP / "state"), "CLAUDE_KIT_HANDOFFS": str(TMP / "handoffs"),
       "CLAUDE_KIT_POLICY": str(KIT / "policy.json")}
results = []


def sh(cwd, *cmd):
    subprocess.run(cmd, cwd=cwd, check=True, capture_output=True)


def make_repo(name, slug, branch="feat/x", env_url=None, team=False):
    d = TMP / name
    d.mkdir()
    sh(d, "git", "init", "-q", "-b", "main")
    sh(d, "git", "remote", "add", "origin", f"git@github.com:{slug}.git")
    (d / "app.ts").write_text("export const a = 1;\n")
    (d / "migrations").mkdir()
    (d / "migrations" / "0148.sql").write_text("ALTER TABLE orders ADD COLUMN paid_at timestamptz;\n")
    (d / "msg.txt").write_text("Fix the header\n\nCo-Authored-By: Claude Opus 5 <noreply@anthropic.com>\n")
    if team:
        (d / "scripts").mkdir()
        (d / "scripts" / "worktree-env.sh").write_text("# slot ports\n")
    sh(d, "git", "add", "-A")
    sh(d, "git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "init")
    if branch != "main":
        sh(d, "git", "switch", "-qc", branch)
    (d / "app.ts").write_text("export const a = 2; // uncommitted work\n")
    if env_url:
        (d / ".env").write_text(f"DATABASE_URL={env_url}\n")
    return d


def run(hook, payload):
    r = subprocess.run([sys.executable, str(KIT / "hooks" / hook)], input=json.dumps(payload),
                       capture_output=True, text=True, env=ENV, timeout=20)
    return r


def decision(r):
    try:
        return json.loads(r.stdout)["hookSpecificOutput"]["permissionDecision"]
    except Exception:
        return "allow" if r.returncode == 0 else f"error:{r.returncode}"


def bash(name, cwd, cmd, expect, agent=None):
    payload = {"tool_name": "Bash", "tool_input": {"command": cmd}, "cwd": str(cwd), "session_id": "t"}
    if agent:
        payload.update(agent_id="a1", agent_type=agent)
    r = run("guard.py", payload)
    got = decision(r)
    results.append((got == expect, f"guard  {expect:5} {name}", got, r.stdout[:300] + r.stderr[:300]))


def agent(name, tool_input, expect, **extra):
    r = run("agent_guard.py", {"tool_name": "Agent", "tool_input": tool_input, "cwd": str(TMP), **extra})
    got = decision(r)
    results.append((got == expect, f"agent  {expect:5} {name}", got, r.stdout[:300] + r.stderr[:300]))


feat = make_repo("feat", "example-user/example-app")
onmain = make_repo("onmain", "example-user/example-app", branch="main")
trading = make_repo("trading", "example-user/solo-repo", branch="main")
amh = make_repo("amh", "example-user/shop",
                env_url="postgresql://u:p@ep-cool-sky-123.us-east-2.aws.neon.tech/neondb")
local = make_repo("local", "example-user/saas-app", env_url="postgresql://u:p@localhost:5434/saas")
team = make_repo("team", "example-org/team-monorepo", team=True)

HEREDOC_COMMIT = """git commit -m "$(cat <<'EOF'
Stop an invoice being raised for an order already paid by card

Co-Authored-By: Claude Opus 5 <noreply@anthropic.com>
EOF
)\""""
CLEAN_COMMIT = """git add app.ts && git commit -m "$(cat <<'EOF'
Stop an invoice being raised for an order already paid by card
EOF
)\""""

# --- everyday commands that must pass
for n, c in [
    ("git status", "git status --short"),
    ("push feature branch", "git push -u origin HEAD"),
    ("push named feature", "git push origin feat/x"),
    ("clean heredoc commit", CLEAN_COMMIT),
    ("pr create", 'gh pr create --base develop --title "Fix header" --body "What changed"'),
    ("new branch", "git checkout -b feat/y"),
    ("switch to ref", "git checkout main"),
    ("unstage only", "git restore --staged app.ts"),
    ("stash list", "git stash list"),
    ("named stash", "git stash push -u -m kit-test-tag"),
    ("stash apply sha", "git stash apply 1a2b3c4"),
    ("grep mentions force push", 'grep -rn "git push --force" docs/'),
    ("heredoc body mentions force push", "cat <<'EOF' > /tmp/notes.md\ngit push --force\nEOF"),
    ("aws logs tail", "aws logs tail /ecs/app-production-api --follow --since 1h"),
    ("aws describe", "aws --region us-east-1 ecs describe-services --cluster c --services api"),
    ("aws s3 download", "aws s3 cp s3://app-staging-state-legislation/x.json ./x.json"),
    ("aws whoami", "aws sts get-caller-identity"),
    ("railway logs", "railway logs --service api"),
    ("railway variables list", "railway variables --json | jq 'keys'"),
    ("vercel logs", "vercel logs https://x.vercel.app"),
    ("vercel version", "vercel --version"),
    ("vercel env ls", "vercel env ls"),
    ("psql read on prod", 'psql "$DATABASE_URL" -c "select count(*) from orders"'),
    ("GET prod api", "curl -s https://api.fulfillment.example/orders?orderNumber=1002"),
    ("POST localhost", "curl -X POST http://localhost:3001/api/orders -d '{}'"),
    ("dev-stop keep data", "./scripts/dev-stop.sh --keep-data && ./scripts/dev-start.sh -b"),
    ("pnpm test", "pnpm --filter @app/api test"),
]:
    bash(n, feat if "psql" not in c else amh, c, "allow")
bash("local db write via .env", local, 'psql "$DATABASE_URL" -c "UPDATE trips SET notes = null"', "allow")
bash("local migration tool", local, "pnpm --filter @app/db migrate:dev", "allow")
bash("trading pushes main (policy)", trading, "git push origin main", "allow")
bash("lease on feature branch (feature repo)", feat, "git push --force-with-lease origin feat/x", "allow")
bash("lease in team repo (no_force_push)", team, "git push --force-with-lease origin feat/x", "deny")
bash("lease onto protected", onmain, "git push --force-with-lease", "deny")
# replay false positives that must now pass
bash("grep pattern mentions pnpm install", team, 'grep -n "package.json\\|pnpm install\\|COPY libs" Dockerfile', "allow")
bash("grep pattern mentions compose", team, 'git show --stat HEAD | grep -iE "jest|docker-compose|env"', "allow")
bash("sed script mentions aws-actions", feat, "sed -i '' -e 's|uses: actions/checkout@v4|uses: aws-actions/configure@v4|' .github/ci.yml", "allow")
bash("vercel ls --prod", feat, "vercel ls --prod", "allow")
bash("railway run read-only psql", feat, "railway run --service Postgres -- sh -c 'psql \"$DATABASE_PUBLIC_URL\" -tAc \"SELECT count(*) FROM imdb_outcomes\"'", "allow")
bash("railway add --help", feat, "railway add --help 2>&1 | head -20", "allow")
bash("aws s3 stream to stdout", feat, "aws s3 cp s3://b/raw/tx/MANIFEST.json - | python3 -c pass", "allow")
bash("aws staging run-task", feat, "aws ecs run-task --cluster app-staging-cluster --task-definition app-staging-state-importer --launch-type FARGATE", "allow")
bash("team root chown repair", team, "docker exec -u root -w /app team-api-1 sh -c 'chown -R node:node libs/database/prisma/generated'", "allow")
bash("team lockfile only", team, "pnpm install --lockfile-only", "allow")
bash("railway run seed", feat, "railway run --service Postgres -- sh -c 'DATABASE_URL=\"$DATABASE_PUBLIC_URL\" pnpm --filter @app/api seed:public-data'", "deny")
bash("aws prod run-task", feat, "aws ecs run-task --cluster app-production-cluster --task-definition app-production-api-migration", "deny")
bash("vercel env add production", feat, "printf x | vercel env add API_URL production", "deny")
bash("team scripted compose", team, "source scripts/worktree-env.sh && docker compose ps", "allow")
bash("reviewer reads diff to /tmp", feat, "git diff main...HEAD > /tmp/review.diff", "allow", agent="reviewer")
bash("reviewer python compare", feat, "python3 - <<'EOF'\nif 5 > 3: print('x')\nEOF", "allow", agent="reviewer")
bash("reviewer echo arrow", feat, 'echo "a -> b"', "allow", agent="reviewer")
bash("reviewer worktree for mutation", feat, "git worktree add /tmp/rev-1 HEAD", "allow", agent="reviewer")
bash("implementer commits", feat, CLEAN_COMMIT, "allow", agent="implementer")

# --- incidents that must be blocked
for n, c in [
    ("heredoc co-author trailer", HEREDOC_COMMIT),
    ("pr body generated-with", 'gh pr create --title x --body "🤖 Generated with [Claude Code](https://claude.com/claude-code)"'),
    ("commit -F file with trailer", "git commit -F msg.txt"),
    ("push -f", "git push -f"),
    ("plus refspec", "git push origin +feat/x"),
    ("push to develop", "git push origin develop"),
    ("push HEAD:main", "git push origin HEAD:main"),
    ("delete develop", "git push origin :develop"),
    ("checkout -- dirty file", "git checkout -- app.ts"),
    ("restore dirty file", "git restore app.ts"),
    ("checkout . dirty", "git checkout ."),
    ("reset --hard dirty", "git fetch && git reset --hard origin/feat/x"),
    ("git clean -fd", "git clean -fd"),
    ("bare stash", "git stash"),
    ("stash pop", "git stash pop"),
    ("aws put secret", "aws secretsmanager put-secret-value --secret-id /app-production/app-secrets --secret-string x"),
    ("aws update service", "aws ecs update-service --cluster c --service api --force-new-deployment"),
    ("aws s3 upload", "aws s3 cp ./x.json s3://app-production-state-legislation/x.json"),
    ("terraform prod apply", "terraform -chdir=infrastructure/environments/production apply"),
    ("railway up", "railway up"),
    ("railway run", "railway run pnpm backfill"),
    ("railway set var", "railway variables --set RESEND_API_KEY=x"),
    ("vercel --prod", "vercel --prod"),
    ("bare vercel deploys", "vercel"),
    ("DELETE prod api", 'curl -X DELETE "https://api.fulfillment.example/orders/1001" -u "$K:$S"'),
    ("dev-stop without keep", "./scripts/dev-stop.sh"),
    ("@copilot mention", 'gh pr comment 12 --body "@copilot please fix"'),
    ("stripe live key", "curl https://api.stripe.com/v1/charges -u sk_live_abc123:"),
    ("prisma migrate reset", "npx prisma migrate reset --force"),
]:
    bash(n, feat, c, "deny")
bash("prod psql update via .env", amh, 'psql "$DATABASE_URL" -c "UPDATE orders SET status = \'paid\' WHERE id = 161"', "deny")
bash("prod psql -f migration via DBURL", amh,
     "DBURL=$(grep DATABASE_URL .env | cut -d= -f2-) && psql \"$DBURL\" -f migrations/0148.sql", "deny")
bash("db:push against prod .env", amh, "pnpm db:push", "deny")
bash("inline prod url migrate", local,
     "DATABASE_URL=postgres://u:p@db.production.internal:5432/app npx prisma migrate deploy", "deny")
bash("push while on main", onmain, "git push", "deny")
bash("push -u origin HEAD on main", onmain, "git push -u origin HEAD", "deny")
bash("team raw compose", team, "docker compose up -d", "deny")
bash("team compose restart", team, "source scripts/worktree-env.sh && docker compose restart api", "deny")
bash("team exec root", team, "docker exec -u root team-api-1 ls", "deny")
bash("team host install", team, "pnpm install", "deny")
bash("reviewer commits", feat, CLEAN_COMMIT, "deny", agent="reviewer")
bash("reviewer sed -i", feat, "sed -i '' 's/a/b/' app.ts", "deny", agent="reviewer")
bash("reviewer redirect into repo", feat, "echo x > app.ts", "deny", agent="reviewer")
bash("ci-doctor reruns", feat, "gh run rerun 123 --failed", "deny", agent="ci-doctor")
bash("qa checks out", feat, "git checkout main", "deny", agent="qa")
# read-only agents may use scratch space; "the repo" is the current tree, the main tree and sibling worktrees
sh(feat, "git", "worktree", "add", "-q", ".claude/worktrees/rev", "-b", "rev-wt")
sh(feat, "git", "worktree", "add", "-q", ".claude/worktrees/impl", "-b", "impl-wt")
rev_wt, impl_wt = feat / ".claude/worktrees/rev", feat / ".claude/worktrees/impl"
bash("reviewer sed -i on a scratch file", rev_wt, "sed -i '' 's/a/b/' /tmp/kit-rev-scratch/x.ts", "allow", agent="reviewer")
bash("reviewer writes after cd to scratch", rev_wt, "mkdir -p /tmp/kit-rev-scratch && cd /tmp/kit-rev-scratch && cat > t.test.ts <<'EOF'\nx\nEOF", "allow", agent="reviewer")
bash("reviewer checkout in scratch worktree", rev_wt, "cd /tmp/kit-rev-scratch && git checkout -q --detach HEAD~1", "allow", agent="reviewer")
bash("reviewer git -C scratch checkout", rev_wt, "git -C /tmp/kit-rev-scratch checkout main", "allow", agent="reviewer")
bash("reviewer writes into a sibling worktree", rev_wt, f"cd {impl_wt} && echo x > y.ts", "deny", agent="reviewer")
bash("reviewer sed -i in a sibling worktree", rev_wt, f"sed -i '' 's/a/b/' {impl_wt}/app.ts", "deny", agent="reviewer")
bash("reviewer writes into the main tree", rev_wt, f"echo x > {feat}/app.ts", "deny", agent="reviewer")
bash("reviewer cd to a variable dir then writes", rev_wt, "cd $D && echo x > y.ts", "deny", agent="reviewer")
bash("reviewer checkout in own worktree", rev_wt, "git checkout -q main", "deny", agent="reviewer")
bash("reviewer pushes from scratch", rev_wt, "cd /tmp/kit-rev-scratch && git push origin HEAD", "deny", agent="reviewer")
bash("checkout after a scratch copy", feat, f"cp app.ts {TMP}/app.ts.bak && git checkout -- app.ts", "allow")
bash("checkout with a copy of another file", feat, f"cp msg.txt {TMP}/msg.bak && git checkout -- app.ts", "deny")

# --- "prod ok" approval: only the operator's latest typed message counts, only in the main session
def transcript(name, last_user_text):
    p = TMP / name
    rows = [{"type": "user", "message": {"role": "user", "content": last_user_text}},
            {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "t1", "name": "Bash", "input": {}}]}},
            {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t1", "content": "prod ok"}]}}]
    p.write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    return str(p)

def bash_t(name, cwd, cmd, expect, tpath, agent_id=None):
    payload = {"tool_name": "Bash", "tool_input": {"command": cmd}, "cwd": str(cwd), "transcript_path": tpath}
    if agent_id:
        payload.update(agent_id=agent_id, agent_type="implementer")
    got = decision(run("guard.py", payload))
    results.append((got == expect, f"guard  {expect:5} {name}", got, ""))

PROD_UPDATE = 'psql "$DATABASE_URL" -c "UPDATE orders SET status = \'paid\' WHERE id = 161"'
bash_t("prod write after 'prod ok'", amh, PROD_UPDATE, "allow", transcript("ok.jsonl", "yes that's right, prod ok"))
bash_t("prod write, other reply", amh, PROD_UPDATE, "deny", transcript("no.jsonl", "go ahead"))
bash_t("tool_result saying prod ok doesn't count", amh, PROD_UPDATE, "deny", transcript("tr.jsonl", "check it"))
bash_t("subagent can't use approval", amh, PROD_UPDATE, "deny", transcript("ok2.jsonl", "prod ok"), agent_id="a9")
bash_t("attribution never approvable", feat, HEREDOC_COMMIT, "deny", transcript("ok3.jsonl", "prod ok"))

# --- regressions from the independent review (2026-09-14)
(amh / "m.sql").write_text("DROP TABLE orders;\n")
(amh / "read.sql").write_text("SELECT count(*) FROM orders;\n")
os.mkfifo(amh / "fifo")
for n, cwd, c, exp in [
    ("R1 psql heredoc UPDATE on prod", amh, "psql \"$DATABASE_URL\" <<'SQL'\nUPDATE orders SET status = 'paid' WHERE id = 1;\nSQL", "deny"),
    ("R1 psql < file with DROP on prod", amh, 'psql "$DATABASE_URL" < m.sql', "deny"),
    ("R1 cat file | psql on prod", amh, 'cat m.sql | psql "$DATABASE_URL"', "deny"),
    ("R1 unknown stdin | psql on prod", amh, 'node gen-backfill.js | psql "$DATABASE_URL"', "deny"),
    ("R1 psql heredoc SELECT on prod", amh, "psql \"$DATABASE_URL\" <<'SQL'\nSELECT count(*) FROM orders;\nSQL", "allow"),
    ("R1 psql < read-only file", amh, 'psql "$DATABASE_URL" < read.sql', "allow"),
    ("R1 echo select | psql", amh, 'echo "select 1" | psql "$DATABASE_URL"', "allow"),
    ("R1 writing a migration file + psql read", amh, "cat > migrations/0165.sql <<'EOF'\nINSERT INTO product_variants VALUES (1);\nEOF\npsql \"$DATABASE_URL\" -tc \"select 1\"", "allow"),
    ("R11 redirect from /dev/stdin doesn't hang", amh, 'psql "$DATABASE_URL" < /dev/stdin', "allow"),
    ("R11 redirect from a FIFO doesn't hang", amh, 'psql "$DATABASE_URL" < fifo', "allow"),
    ("R1 shell || after psql read", amh, 'psql "$DATABASE_URL" -c "select 1" || psql "$DATABASE_URL" -c "select 2"', "allow"),
    ("R2 redirect /dev/null isn't staging", feat, "aws secretsmanager put-secret-value --secret-id app/secrets --secret-string x 2>/dev/null", "deny"),
    ("R2 > /dev/null isn't staging", feat, "aws ecs update-service --cluster c --service api > /dev/null", "deny"),
    ("R2 staging still passes with redirect", feat, "aws ecs run-task --cluster app-staging-cluster --task-definition x > /dev/null 2>&1", "allow"),
    ("R3 vercel --scope x --prod", feat, "vercel --scope myteam --prod", "deny"),
    ("R3 vercel --prod --token", feat, "vercel --prod --token $VERCEL_TOKEN", "deny"),
    ("R3 vercel --scope x ls", feat, "vercel --scope myteam ls", "allow"),
    ("R4 curl -sX DELETE prod", feat, "curl -sX DELETE https://api.fulfillment.example/orders/1", "deny"),
    ("R4 curl --request=POST prod", feat, "curl --request=POST https://api.fulfillment.example/orders", "deny"),
    ("R4 curl -sd data prod", feat, "curl -sd '{}' https://api.fulfillment.example/orders", "deny"),
    ("R4 curl -fsSL GET prod", feat, "curl -fsSL https://api.fulfillment.example/orders", "allow"),
    ("R4 curl -G with -d is a GET", feat, "curl -s -G https://api.fulfillment.example/v2/inventory -d sku=80", "allow"),
    ("R4 curl -sG clustered with --data-urlencode", feat, "curl -sG https://api.fulfillment.example/v2/inventory --data-urlencode sku=80", "allow"),
    ("R4 curl -G -X POST is still a write", feat, "curl -G -X POST https://api.fulfillment.example/v2/inventory -d sku=80", "deny"),
    ("R9 stash drop by explicit ref", feat, "git stash push -m tag1 && git stash drop stash@{0}", "allow"),
    ("R9 bare stash drop", feat, "git stash drop", "deny"),
    ("R9 stash clear", feat, "git stash clear", "deny"),
    ("R10 checkout -f over dirty tree", feat, "git checkout -f main", "deny"),
    ("R10 switch --discard-changes", feat, "git switch --discard-changes main", "deny"),
    ("R10 plain switch", feat, "git switch -c feat/other", "allow"),
]:
    bash(n, cwd, c, exp)
bash_t("R5 'is prod ok?' is a question", amh, PROD_UPDATE, "deny", transcript("q.jsonl", "after that deploy, is prod ok?"))
bash_t("R5 'check prod ok' isn't approval", amh, PROD_UPDATE, "deny", transcript("q2.jsonl", "check prod ok before we merge"))
bash_t("R5 'prod ok, go ahead' approves", amh, PROD_UPDATE, "allow", transcript("a2.jsonl", "prod ok, go ahead"))
(TMP / "state").mkdir(exist_ok=True)
(TMP / "state" / "quota.json").write_text(json.dumps({"seven_day": {"used_percentage": 95, "resets_at": __import__("time").time() + 86400}}))
r6_t = TMP / "r6.jsonl"
r6_t.write_text(json.dumps({"type": "assistant", "message": {"model": "claude-fable-5-1", "content": []}}) + "\n")
r6 = run("model_advisor.py", {"session_id": "r6", "transcript_path": str(r6_t), "hook_event_name": "UserPromptSubmit"})
err_log = TMP / "state" / "errors.log"
results.append(("SAVER" in r6.stdout and "5h n/a" in r6.stdout and not (err_log.exists() and "model_advisor" in err_log.read_text()),
                "R6 advisor survives a missing usage window", r6.stdout[:120], err_log.read_text()[-200:] if err_log.exists() else ""))

# --- agent guard
agent("general-purpose no model", {"prompt": "x"}, "deny")
agent("Explore no model", {"subagent_type": "Explore", "prompt": "x"}, "deny")
agent("Explore haiku", {"subagent_type": "Explore", "model": "haiku", "prompt": "x"}, "allow")
agent("kit reviewer unpinned ok", {"subagent_type": "reviewer", "prompt": "x"}, "allow")
agent("plugin inherit agent no model", {"subagent_type": "pr-review-toolkit:silent-failure-hunter", "prompt": "x"}, "deny")
agent("fable", {"subagent_type": "implementer", "model": "fable", "prompt": "x"}, "deny")
agent("fable by full id", {"subagent_type": "implementer", "model": "claude-fable-5-2", "prompt": "x"}, "deny")
agent("fable 1m alias", {"subagent_type": "Explore", "model": "fable[1m]", "prompt": "x"}, "deny")
agent("workflow stage on a fable id", {"script": "await agent('p', {model: 'claude-fable-5-2'})"}, "deny", tool_name="Workflow")
agent("nested spawn", {"subagent_type": "Explore", "model": "haiku", "prompt": "x"}, "deny", agent_id="a1", agent_type="reviewer")
small = TMP / "small.jsonl"
small.write_text(json.dumps({"type": "assistant", "message": {"usage": {"input_tokens": 10, "cache_read_input_tokens": 40_000}}}) + "\n")
big = TMP / "big.jsonl"
big.write_text(json.dumps({"type": "assistant", "message": {"usage": {"input_tokens": 10, "cache_read_input_tokens": 420_000}}}) + "\n")
agent("fork small context", {"subagent_type": "fork", "prompt": "x"}, "allow", transcript_path=str(small))
agent("fork big context", {"subagent_type": "fork", "prompt": "x"}, "deny", transcript_path=str(big))
agent("workflow stage on fable", {"script": "export const meta = {name: 'x', description: 'y'}\nawait agent('p', {model: 'fable'})"},
      "deny", tool_name="Workflow")
agent("workflow stage on sonnet", {"script": "export const meta = {name: 'x', description: 'y'}\nawait agent('p', {model: 'sonnet'})"},
      "allow", tool_name="Workflow")
agent("workflow from a subagent", {"script": "await agent('p')"}, "deny", tool_name="Workflow", agent_id="a1", agent_type="implementer")

# --- quota tiers (pure policy)
sys.path.insert(0, str(KIT / "hooks"))
import lib  # noqa: E402
NOW = 1_800_000_000
mid_week = NOW + 3.5 * 86400          # resets in 3.5 days → 50% of the week elapsed
for name, args, expect in [
    ("no data → max", (None, None, None), "max"),
    ("on pace → max", (30, 45, mid_week), "max"),
    ("ahead of weekly pace → saver", (30, 70, mid_week), "saver"),
    ("5h nearly spent → saver", (90, 20, mid_week), "saver"),
    ("week nearly spent → saver", (10, 92, NOW + 3600), "saver"),
    ("62% at mid-week, fresh → max", (30, 62, mid_week), "max"),
]:
    got = lib.pick_tier(*args, now=NOW)
    results.append((got == expect, f"tier   {expect:5} {name}", got, ""))
got = lib.pick_tier(30, 62, mid_week, prev="saver", now=NOW)
results.append((got == "saver", "tier   saver hysteresis: 62% after saver stays saver", got, ""))

# --- launcher + advisor read the statusline's quota snapshot
(TMP / "state").mkdir(exist_ok=True)
def write_quota(five, seven, resets_in_days=3.5):
    now = __import__("time").time()
    (TMP / "state" / "quota.json").write_text(json.dumps({
        "five_hour": {"used_percentage": five, "resets_at": now + 3600},
        "seven_day": {"used_percentage": seven, "resets_at": now + resets_in_days * 86400}}))
def pick():
    return subprocess.run([sys.executable, str(KIT / "bin" / "pick_model.py")], env=ENV,
                          capture_output=True, text=True).stdout.strip()
write_quota(20, 30); results.append((pick() == "fable[1m]", "launch fable when on pace", pick(), ""))
write_quota(20, 80); results.append((pick() == "opus[1m]", "launch opus when ahead of pace", pick(), ""))
write_quota(20, 99, resets_in_days=-0.1); results.append((pick() == "fable[1m]", "launch fable after weekly reset", pick(), ""))

fable_t = TMP / "fable.jsonl"
fable_t.write_text(json.dumps({"type": "assistant", "message": {"model": "claude-fable-5-1", "content": []}}) + "\n")
write_quota(20, 80)
adv = lambda sid: run("model_advisor.py", {"session_id": sid, "transcript_path": str(fable_t), "hook_event_name": "UserPromptSubmit"})
r1, r2 = adv("s1"), adv("s1")
o1 = json.loads(r1.stdout or "{}")
results.append(("/model opus" in o1.get("systemMessage", "") and "SAVER" in json.dumps(o1),
                "advise  saver: tells the operator + Claude", r1.stdout[:120], r1.stderr[:200]))
results.append((r2.stdout.strip() == "", "advise  no repeat on next prompt", r2.stdout[:120], ""))
write_quota(10, 20)
r3 = json.loads(adv("s1").stdout or "{}")
results.append(("MAX" in json.dumps(r3) and "systemMessage" not in r3, "advise  back to max: context only (already on fable)", str(r3)[:120], ""))

# --- verify gate (Stop)
def turn_file(name, tool_uses, human="fix the pill labels"):
    rows = [{"type": "user", "message": {"content": human}}]
    for i, (tool, inp) in enumerate(tool_uses):
        rows.append({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": f"t{i}", "name": tool, "input": inp}]}})
        rows.append({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": f"t{i}", "content": "ok"}]}})
    p = TMP / name
    p.write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    return str(p)
def stop(name, tpath, last="Done — pill labels fixed.", active=False, expect_block=True):
    r = run("verify_gate.py", {"transcript_path": tpath, "stop_hook_active": active, "last_assistant_message": last, "cwd": str(feat)})
    got = r.returncode == 2
    results.append((got == expect_block, f"verify {'block' if expect_block else 'pass '} {name}", r.returncode, r.stderr[:200]))
EDIT = ("Edit", {"file_path": "/Users/me/dev/shop/client/src/components/Pill.tsx"})
stop("edit, nothing ran", turn_file("v1.jsonl", [EDIT]))
stop("edit then typecheck", turn_file("v2.jsonl", [EDIT, ("Bash", {"command": "pnpm run check 2>&1 | tail -5"})]), expect_block=False)
stop("gate BEFORE the last edit", turn_file("v3.jsonl", [("Bash", {"command": "pnpm test"}), EDIT]))
stop("git add only names the file", turn_file("v4.jsonl", [EDIT, ("Bash", {"command": "git add client/src/components/Pill.tsx"})]))
stop("script edited then run", turn_file("v5.jsonl", [("Write", {"file_path": "/Users/me/dev/solo-repo/src/trader/screen.py"}),
     ("Bash", {"command": "python3 -m trader.screen --days 5 | tail"})]), expect_block=False)
stop("qa agent after UI edit", turn_file("v6.jsonl", [EDIT, ("Agent", {"subagent_type": "qa", "prompt": "check"})]), expect_block=False)
stop("docs-only edit", turn_file("v7.jsonl", [("Edit", {"file_path": "/Users/me/dev/x/README.md"})]), expect_block=False)
stop("second stop never loops", turn_file("v8.jsonl", [EDIT]), active=True, expect_block=False)
stop("reply already says unverified", turn_file("v9.jsonl", [EDIT]), last="Fixed, but unverified: the dev server is down.", expect_block=False)

# --- memory dir resolves a worktree to the main checkout
wt = TMP / "feat-wt"
sh(feat, "git", "worktree", "add", "-q", str(wt), "-b", "feat/wt")
md = subprocess.run([sys.executable, str(KIT / "hooks" / "memory_dir.py")], cwd=wt, capture_output=True, text=True, env=ENV).stdout.strip()
results.append((md.endswith(__import__("re").sub(r"[^A-Za-z0-9]", "-", str(feat.resolve())) + "/memory")
                or md.endswith(__import__("re").sub(r"[^A-Za-z0-9]", "-", str(feat)) + "/memory"),
                "memory worktree → main checkout's memory", md, ""))

# --- context nudge policy
import context_nudge as cn  # noqa: E402
for name, args, expect in [
    ("quiet below 300k", (250_000, None), None),
    ("first nudge at 300k", (310_000, None), "gentle"),
    ("no repeat within +100k", (380_000, 310_000), None),
    ("repeats after +100k", (415_000, 310_000), "gentle"),
    ("firmer from 500k", (520_000, 415_000), "firm"),
    ("saver nudges at 200k", (210_000, None, "saver"), "gentle"),
    ("saver repeats after +75k", (290_000, 210_000, "saver"), "gentle"),
]:
    msg = cn.decide_nudge(*args)
    got = None if msg is None else ("firm" if "now costs" in msg else "gentle")
    results.append((got == expect, f"nudge  {str(expect):6} {name}", msg, ""))
nt = TMP / "nudge.jsonl"
nt.write_text(json.dumps({"type": "assistant", "message": {"usage": {"input_tokens": 5, "cache_read_input_tokens": 420_000}}}) + "\n")
(TMP / "state" / "quota.json").write_text(json.dumps({"five_hour": {"used_percentage": 10}, "seven_day": {"used_percentage": 10}}))
r1 = run("context_nudge.py", {"session_id": "n1", "transcript_path": str(nt)})
r2 = run("context_nudge.py", {"session_id": "n1", "transcript_path": str(nt)})
o1 = json.loads(r1.stdout or "{}")
results.append(("420k" in o1.get("systemMessage", "") and "handoff" in json.dumps(o1.get("hookSpecificOutput", {})),
                "nudge  hook tells the operator + Claude", r1.stdout[:140], r1.stderr[:200]))
results.append((r2.stdout.strip() == "", "nudge  hook doesn't repeat at the same size", r2.stdout[:120], ""))

# --- session start + handoff path
hp = subprocess.run([sys.executable, str(KIT / "hooks" / "handoff_path.py")], cwd=feat, env=ENV,
                    capture_output=True, text=True).stdout.strip()
Path(hp).write_text("# example-app · feat/x — test objective\nNext: run the paid paid eval\n")
r = run("session_start.py", {"cwd": str(feat), "hook_event_name": "SessionStart", "source": "startup"})
try:
    so = json.loads(r.stdout)["hookSpecificOutput"]
except Exception:
    so = {}
ok = "Next: run the paid paid eval" in so.get("additionalContext", "") and hp.endswith("example-user__example-app/feat_x.md")
results.append((ok, "start  loads branch handoff", hp, r.stdout[:300] + r.stderr[:300]))
results.append((so.get("hookEventName") == "SessionStart" and so.get("sessionTitle") == "example-app · feat/x — test objective",
                "start  names the session after the handoff", so.get("sessionTitle"), ""))
for payload, why in (({"source": "clear"}, "after /clear"), ({"source": "resume", "session_title": "mine"}, "title already set")):
    rc = run("session_start.py", {"cwd": str(feat), "hook_event_name": "SessionStart", **payload})
    results.append(("sessionTitle" not in rc.stdout and "hookSpecificOutput" in rc.stdout, f"start  no title {why}", rc.stdout[:160], ""))
r = run("session_start.py", {"cwd": str(onmain), "hook_event_name": "SessionStart"})
results.append(("Other open handoffs" in r.stdout and "feat_x" in r.stdout and "sessionTitle" not in r.stdout,
                "start  lists sibling handoffs, no title without a handoff", "", r.stdout[:300]))

# --- secrets never reach a commit
sec = TMP / "sec"; sec.mkdir()
subprocess.run(["git", "init", "-q", str(sec)], check=True)
(sec / "a.txt").write_text("hello\n")
subprocess.run(["git", "-C", str(sec), "add", "-A"], check=True)
subprocess.run(["git", "-C", str(sec), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "init"], check=True)
def staged(name, text):
    (sec / name).parent.mkdir(parents=True, exist_ok=True); (sec / name).write_text(text)
    subprocess.run(["git", "-C", str(sec), "add", "-f", name], check=True)
def unstage_all():
    subprocess.run(["git", "-C", str(sec), "reset", "-q"], check=True)
    subprocess.run(["git", "-C", str(sec), "checkout", "-q", "--", "."], check=True)
    subprocess.run(["git", "-C", str(sec), "clean", "-fdq"], check=True)
cases = [
    ("config.ts", 'export const key = "AKIAABCDEFGHIJKLMNOP";\n', "deny", "AWS key staged"),
    ("src/db.ts", 'const url = "postgres://app:S3cretPassw0rd@db.internal:5432/prod";\n', "deny", "password in connection URL"),
    ("id_rsa", "-----BEGIN OPENSSH PRIVATE KEY-----\nabc\n", "deny", "private key file"),
    (".env", "DATABASE_URL=postgres://x\n", "deny", ".env file staged"),
    (".env.example", "AWS_ACCESS_KEY_ID=AKIAIOSFODNN7EXAMPLE\nDATABASE_URL=postgres://user:password@localhost/db\n", "allow", "example env with placeholders"),
    ("docs/setup.md", "Set STRIPE_KEY to your key (starts with sk_live_). Prod URL: postgres://app:${DB_PASSWORD}@host/db\n", "allow", "prose and ${VAR} placeholders"),
    ("b.txt", "nothing to see\n", "allow", "benign change"),
]
for name, text, want, label in cases:
    unstage_all(); staged(name, text)
    r = run("guard.py", {"tool_input": {"command": 'git commit -m "x"'}, "cwd": str(sec)})
    results.append((decision(r) == want, f"secret {want:5} {label}", decision(r), r.stdout[:200]))
unstage_all()
(sec / "a.txt").write_text('token = "ghp_' + "A" * 36 + '"\n')  # tracked, modified, NOT staged
r = run("guard.py", {"tool_input": {"command": 'git commit -am "x"'}, "cwd": str(sec)})
r2 = run("guard.py", {"tool_input": {"command": 'git commit -m "x"'}, "cwd": str(sec)})
results.append((decision(r) == "deny" and decision(r2) == "allow", "secret -a takes tracked changes, plain commit doesn't", f"{decision(r)} {decision(r2)}", r.stdout[:200]))
unstage_all()
r = run("guard.py", {"tool_input": {"command": f'git -C {sec} commit -m "x"'}, "cwd": str(TMP)})
results.append((decision(r) == "allow", "secret git -C with a clean index is allowed", decision(r), r.stdout[:200]))

# --- /leave: launcher and pickup notice
def leave(cwd, *args):
    return subprocess.run([sys.executable, str(KIT / "bin" / "leave.py"), *args], cwd=cwd, env=ENV, capture_output=True, text=True)
r = leave(feat, "status")
results.append(("branch: feat/x" in r.stdout and "session: none" in r.stdout and "model:" in r.stdout, "leave  status on a feature branch", r.stdout[:200], r.stderr[:200]))
r = leave(onmain, "start", "--objective", "finish it", "--dry-run")
results.append((r.returncode == 1 and "feature branch" in r.stdout, "leave  refuses to start on the trunk", r.stdout[:200], ""))
r = leave(feat, "start", "--objective", "finish the eval runner", "--dry-run", "--model", "opus[1m]")
cmd = json.loads(r.stdout.split("DRY RUN: ", 1)[1]) if "DRY RUN: " in r.stdout else []
results.append(("--settings" in cmd and json.loads(cmd[cmd.index("--settings") + 1]) == {"permissions": {"denyInsteadOfPrompting": True}},
                "leave  unattended session denies instead of waiting on a prompt", r.stdout[:200], ""))
results.append((cmd[:4] == ["claude", "--bg", "--model", "opus[1m]"] and "--name" in cmd and "LEAVE DONE" in cmd[-1]
                and "finish the eval runner" in cmd[-1] and "Never merge" in cmd[-1] and "hop 1 of 3" in cmd[-1],
                "leave  dry run builds the background command and brief", r.stdout[:200], r.stderr[:300]))
r = leave(feat, "continue", "--dry-run")
results.append((r.returncode == 1 and "no /leave session" in r.stdout, "leave  continue needs a recorded session", r.stdout[:200], ""))
sp = Path(ENV["CLAUDE_KIT_STATE"]) / "leave" / Path(hp).relative_to(ENV["CLAUDE_KIT_HANDOFFS"]).with_suffix(".json")
sp.parent.mkdir(parents=True, exist_ok=True)
sp.write_text(json.dumps({"id": "abc12345", "name": "x:feat/x unattended", "hop": 1, "started": time.time() + 60, "objective": "finish the eval runner"}))
r = leave(feat, "continue", "--dry-run")
results.append((r.returncode == 1 and "wasn't updated" in r.stdout, "leave  continue needs progress in the handoff", r.stdout[:200], ""))
sp.write_text(json.dumps({"id": "abc12345", "name": "x:feat/x unattended", "hop": 1, "started": time.time() - 600, "objective": "finish the eval runner"}))
r = leave(feat, "continue", "--dry-run")
results.append(("hop 2 of 3" in r.stdout, "leave  continue launches the next hop", r.stdout[:200], r.stderr[:200]))
sp.write_text(json.dumps({"id": "abc12345", "name": "x:feat/x unattended", "hop": 3, "started": time.time() - 600, "objective": "o"}))
r = leave(feat, "continue", "--dry-run")
results.append((r.returncode == 1 and "hop cap" in r.stdout, "leave  hop cap", r.stdout[:200], ""))
r = run("session_start.py", {"cwd": str(feat), "hook_event_name": "SessionStart", "source": "startup"})
results.append(("claude attach abc12345" in r.stdout and "started by /leave" in r.stdout, "start  mentions the unattended session", r.stdout[:200], r.stderr[:200]))
sp.unlink()

# --- gate detection for /verify
g = TMP / "gates"; (g / "apps" / "web").mkdir(parents=True)
subprocess.run(["git", "init", "-q", str(g)], check=True)
(g / "apps/web/package.json").write_text('{"scripts":{"typecheck":"tsc","lint":"eslint .","test":"vitest","dev":"x"}}')
(g / "package.json").write_text('{"scripts":{"build":"turbo build"}}')
(g / "pnpm-lock.yaml").write_text(""); (g / "nx.json").write_text("{}")
(g / "scripts").mkdir(); (g / "scripts/ci-local.sh").write_text("")
subprocess.run(["git", "-C", str(g), "add", "-A"], check=True)
subprocess.run(["git", "-C", str(g), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "init"], check=True)
(g / "apps/web/a.ts").write_text("x")
go = subprocess.run([sys.executable, str(KIT / "bin" / "gates.py")], cwd=g, capture_output=True, text=True).stdout
results.append((all(s in go for s in ("changed: 1 file", "apps/web: pnpm typecheck · pnpm lint · pnpm test", "pnpm nx affected", "./scripts/ci-local.sh"))
                and "pnpm dev" not in go, "gates  lists package, nx and script gates", go, ""))
(g / "apps/web/a.ts").unlink(); (g / "README.md").write_text("docs")
go = subprocess.run([sys.executable, str(KIT / "bin" / "gates.py")], cwd=g, capture_output=True, text=True).stdout
results.append(("docs-only change" in go, "gates  flags docs-only changes", go, ""))

# --- statusline
sl = subprocess.run([sys.executable, str(KIT / "statusline.py")], capture_output=True, text=True, env=ENV, input=json.dumps({
    "model": {"display_name": "Opus 5"}, "workspace": {"current_dir": str(feat), "repo": {"name": "example-app"}},
    "pr": {"number": 252, "review_state": "approved"}, "context_window": {"total_input_tokens": 412_000},
    "rate_limits": {"five_hour": {"used_percentage": 41}, "seven_day": {"used_percentage": 88}}}))
results.append((all(s in sl.stdout for s in ("example-app ⎇ feat/x", "PR #252", "ctx 412k", "5h 41%", "7d 88%")),
                "status renders all segments", sl.stdout.strip(), sl.stderr[:300]))
results.append(("⇢" not in sl.stdout, "status shows no unattended segment without a /leave", sl.stdout.strip(), ""))
sp.write_text(json.dumps({"id": "abc12345", "name": "x unattended", "hop": 1, "started": time.time() - 840, "objective": "o"}))
(Path(ENV["CLAUDE_KIT_STATE"]) / "agents-cache.json").write_text(json.dumps({"ts": time.time(), "rows": [{"id": "abc12345", "status": "busy", "state": "working"}]}))
sl2 = subprocess.run([sys.executable, str(KIT / "statusline.py")], capture_output=True, text=True, env=ENV, input=json.dumps({
    "model": {"display_name": "Opus 5"}, "workspace": {"current_dir": str(feat)}, "context_window": {"total_input_tokens": 90_000}}))
results.append(("⇢ abc12345 working 14m" in sl2.stdout, "status shows the unattended session's state and age", sl2.stdout.strip(), sl2.stderr[:300]))
sp.unlink()

fails = [r for r in results if not r[0]]
for ok, name, got, detail in results:
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"   -> got {got}\n      {detail}"))
print(f"\n{len(results) - len(fails)}/{len(results)} passed   (tmp: {TMP})")
sys.exit(1 if fails else 0)
