#!/usr/bin/env python3
"""PreToolUse(Bash) guard.

Blocks only the commands that have actually hurt the author's repos (each rule cites the
incident behind it); everything else passes untouched. Calibrated by replaying
20,673 real Bash commands from Jun–Sep 2026 transcripts (see README).

Auto mode ignores "ask", so rules deny with a reason that tells Claude what to do instead.
Prod-class rules are *approvable*: when the operator's latest message in the main session
says "prod ok" as an answer (not in a question), they pass for that turn. Claude can't write the operator's messages, so it
can't approve itself; subagents never inherit the approval.
"""
import json
import os
import re
import shlex
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import secrets as kit_secrets  # noqa: E402
from lib import (current_branch, deny, git, load_policy, log, read_input, repo_root,  # noqa: E402
                 repo_slug, run_failing_open)

READONLY_AGENTS = {"qa", "ci-doctor", "pr-feedback", "ops", "reviewer", "Explore", "Plan"}
APPROVAL = re.compile(r"\bprod ok\b", re.I)
NOT_APPROVAL = re.compile(r"\b(?:is|isn'?t|if|whether|not|check|make sure|confirm)\W+(?:\w+\W+){0,2}$", re.I)


def is_approval(text):
    """`prod ok` as an affirmation ("yes, prod ok"), never inside a question ("is prod ok?")."""
    for m in APPROVAL.finditer(text or ""):
        start = max(text.rfind(c, 0, m.start()) for c in ".!?\n") + 1
        ends = [i for i in (text.find(c, m.end()) for c in ".!?\n") if i != -1]
        end = min(ends) if ends else len(text)
        if end < len(text) and text[end] == "?":
            continue
        if NOT_APPROVAL.search(text[start:m.start()]):
            continue
        return True
    return False


ASK = (" Ask the operator with the exact command and what it changes; if they reply `prod ok`, "
       "retry it. (They can also run it themselves as `! <command>`.)")
NO_OVERRIDE = " the operator can run it themselves as `! <command>` if it's really intended."

# Command position: start, or after a separator; optionally behind wrappers / VAR=value.
PRE = (r"(?:^|[;&|({\n]|\$\(|`)\s*"
       r"(?:(?:sudo|command|exec|time|env|nohup|bash|sh|zsh|npx|pnpx|bunx)\s+|pnpm\s+(?:exec|dlx)\s+"
       r"|[A-Za-z_][A-Za-z0-9_]*=(?:'[^']*'|\"[^\"]*\"|\S*)\s+)*")
W = r"(?=\s|$|[;&|)])"  # end of a command word (so `aws-actions/…` is not `aws`)
GIT = r"git(?:\s+-[Cc]\s+\S+|\s+--no-pager)*"
SEP = re.compile(r"&&|\|\||;|\||\n")
HEREDOC = re.compile(r"<<-?\s*(['\"]?)(\w+)\1[^\n]*\n.*?\n\s*\2\s*(?=\n|$|\))", re.S)
COMMENT_LINE = re.compile(r"(?m)^[ \t]*#.*$")

ATTRIBUTION = re.compile(
    r"co-authored-by:[^\n]*(?:claude|anthropic)|generated with \[?claude|🤖 generated"
    r"|claude-session:|\bclaude code\b|noreply@anthropic\.com", re.I)
PUBLISHING = (GIT + r"\s+(?:commit|tag|notes)\b|gh\s+(?:pr|issue)\s+(?:create|edit|comment|review)\b"
              r"|gh\s+api\b|gh\s+release\s+(?:create|edit)\b")
SQL_WRITE = re.compile(
    r"\b(?:insert\s+into|update\s+[\w\".]+\s+set|delete\s+from|alter\s+(?:table|type|schema)"
    r"|drop\s+(?:table|schema|index|database|type|view|column|constraint)|truncate\b"
    r"|create\s+(?:table|unique|index|type|schema|extension|view)|grant\s|revoke\s)"
    r"|\\copy\b|\bcopy\s+[\w\".]+(?:\s*\([^)]*\))?\s+from\b", re.I)
DB_TOOLS = (r"prisma\s+(?:migrate\s+(?:deploy|reset|dev)|db\s+(?:push|execute|seed))"
            r"|drizzle-kit\s+(?:push|migrate)"
            r"|(?:pnpm|npm|yarn)(?:\s+--filter\s+\S+)?\s+(?:run\s+)?"
            r"(?:db:push|db:migrate|db:seed|migrate|migration:run|seed)(?![\w-])")
AWS_READ_OP = re.compile(r"^(?:describe|get|list|tail|filter|lookup|search|head|wait|batch-get|scan|query"
                         r"|validate|estimate|simulate|start-query|stop-query|test-)")
STAGING = re.compile(r"(^|[^a-z])(staging|stage|stg|dev|preview)([^a-z]|$)", re.I)
PROD = re.compile(r"(^|[^a-z])(prod|production)([^a-z]|$)", re.I)


# ---------------------------------------------------------------- parsing helpers

def mask_quotes(s):
    """Same-length copy of s with quoted contents blanked, so text inside quotes
    (grep patterns, sed scripts, commit messages) is never mistaken for a command."""
    out, i, n = list(s), 0, len(s)
    while i < n:
        ch = s[i]
        if ch == "\\":
            i += 2
            continue
        if ch in ("'", '"'):
            j = i + 1
            while j < n and s[j] != ch:
                j += 2 if (ch == '"' and s[j] == "\\") else 1
            if j >= n:
                return s  # unbalanced (apostrophe in prose): don't guess
            for k in range(i + 1, j):
                out[k] = "_"
            i = j + 1
            continue
        i += 1
    return "".join(out)


class Cmd:
    def __init__(self, full):
        self.full = full
        code = HEREDOC.sub(lambda m: "<<" + "_" * (len(m.group(0)) - 2), full)  # keep length
        self.code = COMMENT_LINE.sub(lambda m: " " * len(m.group(0)), code)
        self.masked = mask_quotes(self.code)

    def has(self, pattern):
        return re.search(PRE + "(?:" + pattern + ")", self.masked) is not None

    def invocations(self, pattern):
        """Yield (matched_prefix, args) per command-position invocation of pattern."""
        for m in re.finditer(PRE + "(" + pattern + ")", self.masked):
            end = SEP.search(self.masked, m.end())
            seg = self.code[m.end(): end.start() if end else len(self.code)]
            try:
                args = shlex.split(seg, comments=False)
            except ValueError:
                args = seg.split()
            yield self.code[m.start(1):m.end(1)], args


class Ctx:
    def __init__(self, data):
        self.cwd = data.get("cwd") or os.getcwd()
        self.agent_type = data.get("agent_type") if data.get("agent_id") else None
        self.transcript = None if data.get("agent_id") else data.get("transcript_path")
        self.policy = load_policy()
        self._root = self._main_root = self._approved = None

    @property
    def root(self):
        if self._root is None:
            self._root = repo_root(self.cwd)
        return self._root

    @property
    def main_root(self):
        """Root of the main working tree. In a worktree, `root` is the worktree itself; the main tree
        (and every other worktree under <repo>/.claude/worktrees/) is still "the repo"."""
        if self._main_root is None:
            common = git(self.cwd, "rev-parse", "--git-common-dir")
            p = Path(os.path.expanduser(common)) if common else None
            self._main_root = str((p if p.is_absolute() else Path(self.cwd) / p).resolve().parent) if p else ""
        return self._main_root

    def repo_policy(self, d=None):
        return self.policy.get("repos", {}).get(repo_slug(d or self.cwd), {})

    @property
    def approved(self):
        if self._approved is None:
            self._approved = is_approval(last_human_prompt(self.transcript))
        return self._approved


def last_human_prompt(transcript_path, tail_bytes=2_000_000):
    """Text of the operator's most recent typed message (not tool results, not injected meta)."""
    if not transcript_path:
        return ""
    try:
        with open(transcript_path, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - tail_bytes))
            lines = f.read().decode("utf-8", "ignore").splitlines()
    except OSError:
        return ""
    for ln in reversed(lines):
        if '"type":"user"' not in ln.replace(" ", ""):
            continue
        try:
            m = json.loads(ln)
        except Exception:
            continue
        if m.get("type") != "user" or m.get("isMeta") or m.get("isCompactSummary") or m.get("isSidechain"):
            continue
        content = (m.get("message") or {}).get("content")
        if isinstance(content, str):
            if content.lstrip().startswith(("<command-", "<local-command", "<system-reminder")):
                continue
            return content
        if isinstance(content, list):
            if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content):
                continue
            texts = [b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text"]
            if texts:
                return "\n".join(texts)
    return ""


def git_dir(ctx, prefix):
    m = re.search(r"-C\s+(\S+)", prefix)
    if not m:
        return ctx.cwd
    p = Path(os.path.expanduser(m.group(1).strip("'\"")))
    return str(p if p.is_absolute() else Path(ctx.cwd) / p)


def positionals(args):
    return [a for a in args if not a.startswith("-")]


def dirty(cwd, paths=None):
    return bool(git(cwd, "status", "--porcelain", "--untracked-files=no", "--", *(paths or ["."])))


def matches_any(patterns, text):
    return any(re.search(p, text or "", re.I) for p in patterns)


def inside_repo(ctx, path):
    """True when path is in this repo: the current working tree or the main one (so another
    agent's worktree under <repo>/.claude/worktrees/ counts). /tmp and the scratchpad are not."""
    rp = str(Path(path).resolve())
    for r in (ctx.root, ctx.main_root):
        if r:
            r = str(Path(r).resolve())
            if rp == r or rp.startswith(r + os.sep):
                return True
    return False


def segments(c, ctx):
    """(code, masked, cwd) per `&&` / `;` / `|` separated segment, following `cd <dir>` between
    them. cwd is None after a `cd` the guard can't resolve (a variable or a substitution)."""
    out, cur, pos = [], ctx.cwd, 0
    for m in list(SEP.finditer(c.masked)) + [None]:
        end = m.start() if m else len(c.masked)
        code, masked = c.code[pos:end], c.masked[pos:end]
        out.append((code, masked, cur))
        cd = re.match(r"\s*cd\s+(\S+)", code)
        if cd:
            target = cd.group(1).strip("'\"")
            if "$" in target or "`" in target:
                cur = None
            else:
                p = Path(os.path.expanduser(target))
                cur = str(p) if p.is_absolute() else (str(Path(cur) / p) if cur else None)
        pos = m.end() if m else end
    return out


def read_rel(ctx, f, limit):
    """Contents of a regular file named in the command. Never opens devices, FIFOs or
    /dev/stdin: reading those can block forever and would stall every Bash call."""
    p = Path(os.path.expanduser(f.strip("'\"")))
    p = p if p.is_absolute() else Path(ctx.cwd) / p
    try:
        if str(p).startswith("/dev/") or not p.is_file():
            return ""
        with open(p, "r", errors="ignore") as fh:
            return "\n" + fh.read(limit)
    except OSError:
        return ""


def dotenv_value(dirs, key):
    for d in dirs:
        for name in (".env.local", ".env"):
            try:
                for line in (Path(d) / name).read_text(errors="ignore").splitlines():
                    m = re.match(rf"\s*(?:export\s+)?{key}\s*=\s*['\"]?([^'\"\s#]+)", line)
                    if m:
                        return m.group(1)
            except (OSError, TypeError):
                continue
    return None


# ---------------------------------------------------------------- rules
# Each returns None, or (rule_id, reason, approvable).

def rule_attribution(c, ctx):
    # memory: no-ai-attribution-github (undoing it once took a filter-branch + force-push)
    if not c.has(PUBLISHING):
        return None
    text = c.full + "".join(read_rel(ctx, f, 200_000)
                            for f in re.findall(r"(?:\s-F|--file|--body-file)[=\s]+(\S+)", c.code))
    if ATTRIBUTION.search(text):
        return ("attribution", "This commit/PR/comment carries AI attribution. the operator's rule: nothing that "
                "reaches GitHub mentions Claude/AI authorship. Remove the trailer/footer and retry.", False)
    return None


def rule_secrets(c, ctx):
    # incidents: local .env files pointed at PROD; prod API keys sat in working trees. A commit is when they'd leave.
    for prefix, args in c.invocations(GIT + r"\s+commit" + W):
        m = re.search(r"-[Cc]\s+(\S+)", prefix)
        cwd = os.path.join(ctx.cwd, os.path.expanduser(m.group(1))) if m else ctx.cwd
        all_tracked = any(a in ("-a", "--all") or (re.fullmatch(r"-[a-zA-Z]+", a) and "a" in a) for a in args)
        hits = kit_secrets.scan_repo(cwd, all_tracked)
        if hits:
            return ("secret-in-commit", "This commit would include what looks like a secret: " + "; ".join(hits[:4])
                    + ". Move the value to an env var or secret store, unstage the file, then commit." + NO_OVERRIDE, False)
    return None


def rule_push(c, ctx):
    # incidents: pushes straight to develop/main; a team rule of no force push, not even --force-with-lease
    protected = set(ctx.policy.get("protected_branches", ["develop", "main", "master"]))
    for prefix, args in c.invocations(GIT + r"\s+push" + W):
        d = git_dir(ctx, prefix)
        rp = ctx.repo_policy(d)
        pos, flags = positionals(args), [a for a in args if a.startswith("-")]
        lease = any(a.startswith(("--force-with-lease", "--force-if-includes")) for a in flags)
        hard = any(a == "--force" or re.fullmatch(r"-[a-zA-Z]*f[a-zA-Z]*", a) for a in flags) \
            or any(a.startswith("+") for a in pos[1:])
        if {"--mirror", "--all"} & set(flags):
            return ("push-all", "`git push --all/--mirror` rewrites every remote branch." + NO_OVERRIDE, False)
        if (lease or hard) and rp.get("no_force_push"):
            return ("force-push", "This repo forbids force pushes, including --force-with-lease. For a branch "
                    "behind its base, merge the base in instead of rebasing." + NO_OVERRIDE, False)
        if hard and not lease:
            return ("force-push", "Plain --force can overwrite commits you haven't fetched. "
                    "Use `--force-with-lease` (feature branches only).", False)
        allowed = set(rp.get("direct_push", []))
        branch = current_branch(d)
        targets = []
        for ref in pos[1:] or ["HEAD"]:
            dst = ref.lstrip("+").split(":", 1)[-1]
            dst = branch if dst in ("HEAD", "@", "") else dst
            targets.append(dst.removeprefix("refs/heads/"))
        hit = [t for t in targets if t in protected - allowed]
        if hit:
            what = "Force-pushing" if (lease or hard) else "Pushing"
            return ("protected-push", f"{what} to `{hit[0]}` directly. Work lands on {hit[0]} through a PR from a "
                    "feature branch (`git switch -c <type>/<slug>`, then push that).", False)
    return None


def rule_git_destroy(c, ctx):
    # memory: operations-that-report-success-while-destroying (`git checkout --` wiped four fixes)
    for prefix, args in c.invocations(GIT + r"\s+reset" + W):
        if "--hard" in args and dirty(git_dir(ctx, prefix)):
            return ("reset-hard", "`git reset --hard` over uncommitted changes destroys them and exits 0. "
                    "Commit a WIP (or copy the files to the scratchpad) first.", False)
    for prefix, args in c.invocations(GIT + r"\s+clean" + W):
        if any(a == "--force" or re.fullmatch(r"-[a-zA-Z]*f[a-zA-Z]*", a) for a in args):
            return ("git-clean", "`git clean -f` deletes untracked files for good, and that can include real "
                    "work. List them with `git clean -n` and remove specific paths." + NO_OVERRIDE, False)
    for prefix, args in c.invocations(GIT + r"\s+(?:checkout|switch)" + W):
        if ({"-f", "--force", "--discard-changes"} & set(args)) and dirty(git_dir(ctx, prefix)):
            return ("discard-changes", "A forced checkout/switch discards every uncommitted edit and reports "
                    "success. Commit a WIP (or copy the files to the scratchpad) first.", False)
    for prefix, args in c.invocations(GIT + r"\s+(?:checkout|restore)" + W):
        d = git_dir(ctx, prefix)
        sub = "restore" if prefix.rstrip().endswith("restore") else "checkout"
        if sub == "restore":
            if "--staged" in args and not ({"--worktree", "-W"} & set(args)):
                continue
            paths = [a for a in args if not a.startswith("-")]
        elif "--" in args:
            paths = args[args.index("--") + 1:]
        else:  # `git checkout <file>`: only args that are paths and not refs
            paths = [a for a in positionals(args) if (Path(d) / a).exists()
                     and not git(d, "rev-parse", "--verify", "-q", a)]
        if paths and dirty(d, paths):
            # a `cp <file> <somewhere>` earlier in the same command is the backup the message asks for
            if all(re.search(PRE + r"cp\s+(?:-\w+\s+)*" + re.escape(p) + r"\s+\S+", c.code) for p in paths):
                continue
            return ("discard-changes", f"`git {sub}` would discard uncommitted edits in {', '.join(paths[:3])} "
                    "and report success. Copy the file(s) to the scratchpad first (`cp <file> <scratch> && git "
                    f"{sub} …` in one command passes), then restore from the copy.", False)
    for prefix, args in c.invocations(GIT + r"\s+stash" + W):
        sub = args[0] if args and not args[0].startswith("-") else "push"
        named = any(a in ("-m", "--message") or a.startswith("--message=") for a in args)
        explicit_ref = len(positionals(args)) >= 2  # e.g. `drop stash@{2}`, found by its tag
        if sub in ("pop", "clear") or (sub == "drop" and not explicit_ref) or (sub in ("push", "save") and not named):
            return ("stash", "The stash is shared by every worktree and every Claude session, so a bare stash "
                    "or `stash pop` can take someone else's entry. Use a WIP commit, or "
                    "`git stash push -u -m <unique-tag>`, then `git stash apply <sha>` and drop by tag.", False)
    return None


def rule_dev_stack(c, ctx):
    # dev-stack rules for repos that ship scripts/worktree-env.sh; dev-stop.sh without --keep-data wipes data
    for _, args in c.invocations(r"(?:\S*/)?dev-stop\.sh" + W):
        if "--keep-data" not in args:
            return ("dev-stop", "`dev-stop.sh` without `--keep-data` deletes the Postgres/Redis volumes "
                    "(restored staging corpus, paid enrichment data). Add `--keep-data`.", False)
    if not ctx.root or not (Path(ctx.root) / "scripts" / "worktree-env.sh").exists():
        return None
    compose = r"docker(?:\s+compose|-compose)" + W
    if c.has(compose) and "worktree-env.sh" not in c.code:
        return ("raw-compose", "In this repo docker compose only runs through `./scripts/dev-start.sh` or after "
                "`source scripts/worktree-env.sh` (worktree slot ports).", False)
    if c.has(compose + r"[^\n;&|]*\srestart\b"):
        return ("compose-restart", "`docker compose restart` races the volume mount (EACCES /app/dist). "
                "Use HMR or `./scripts/dev-start.sh -b`.", False)
    for _, args in c.invocations(r"docker\s+exec" + W):
        root = any(a in ("-uroot", "--user=root", "-u0") for a in args) or any(
            a in ("-u", "--user") and i + 1 < len(args) and args[i + 1] in ("root", "0") for i, a in enumerate(args))
        if root and not re.search(r"\bchown\s+(?:-R\s+)?node:node\b", c.code):
            return ("exec-root", "`docker exec -u root` leaves root-owned files that break `git worktree remove`. "
                    "Use `-u node` (root is only for a `chown -R node:node` repair).", False)
    for _, args in c.invocations(r"pnpm\s+(?:install|i)" + W):
        if "--lockfile-only" not in args:
            return ("host-install", "Host `pnpm install` is wrong in this repo; the host node_modules is throwaway. "
                    "Use `pnpm install --lockfile-only` for the lockfile, then `./scripts/dev-start.sh -b`.", False)
    return None


REDIRECT_TOKEN = re.compile(r"^(?:\d*[<>]|&>|/dev/)")


def env_args(args):
    return " ".join(a for a in args if not REDIRECT_TOKEN.match(a))


def env_of(text):
    """'prod' | 'staging' | None from names in the command (cluster, secret id, bucket, host)."""
    if PROD.search(text):
        return "prod"
    if STAGING.search(text):
        return "staging"
    return None


def rule_cloud(c, ctx):
    # autoMode soft_deny (prod secrets / terraform) + memory: ECS secret-key ordering incident
    for _, args in c.invocations(r"aws" + W):
        pos, skip = [], False
        for a in args:
            if skip:
                skip = False
            elif a.startswith("--") and "=" not in a and a not in (
                    "--no-cli-pager", "--debug", "--recursive", "--dryrun", "--follow", "--no-paginate",
                    "--no-sign-request", "--no-verify-ssl", "--force", "--quiet", "--force-new-deployment"):
                skip = True
            elif not a.startswith("-") or a == "-":  # "-" = stdin/stdout
                pos.append(a)
        if len(pos) < 2 or pos[0] in ("configure", "sso", "sts", "help") or "help" in pos:
            continue
        service, op = pos[0], pos[1]
        if service == "s3" and (op in ("ls", "presign") or (op in ("cp", "sync") and not pos[-1].startswith("s3://"))):
            continue
        if service != "s3" and AWS_READ_OP.match(op):
            continue
        if env_of(env_args(args)) == "staging":
            continue  # staging writes are routine (one-off Fargate tasks, importer runs)
        return ("aws-write", f"`aws {service} {op}` changes production (or an unlabelled) cloud resource.", True)
    for _, args in c.invocations(r"terraform" + W):
        pos = positionals(args)
        writes = pos[:1] in (["apply"], ["destroy"], ["import"], ["taint"], ["force-unlock"]) or pos[:2] in (
            ["state", "rm"], ["state", "mv"], ["state", "push"])
        if writes and env_of(ctx.cwd + " " + env_args(args)) == "prod":
            return ("terraform-prod", "Terraform write against production.", True)
    for _, args in c.invocations(r"railway" + W):
        if {"--help", "-h", "help"} & set(args):
            continue
        pos = positionals(args)
        op = pos[0] if pos else ""
        if op in ("run", "connect", "shell", "ssh"):
            inner = " ".join(args[1:])
            if op == "run" and re.search(r"\bpsql\b", inner) and not SQL_WRITE.search(inner) \
                    and not re.search(DB_TOOLS, inner):
                continue  # read-only query with injected credentials
            return ("railway-write", f"`railway {op}` injects the environment's live credentials and the command "
                    "isn't a read-only psql query.", True)
        if op in ("up", "deploy", "redeploy", "down", "delete", "add", "init", "volume", "restart", "scale") or (
                op == "variables" and ({"--set", "-s", "set", "delete"} & set(args))):
            return ("railway-write", f"`railway {op}` changes a live Railway project.", True)
    for _, args in c.invocations(r"vercel" + W):
        pos, skip = [], False
        for a in args:
            if skip:
                skip = False
            elif a in VERCEL_VALUE_FLAGS:
                skip = True
            elif not a.startswith("-"):
                pos.append(a)
        if not pos and ({"--version", "-v", "--help", "-h"} & set(args)):
            continue
        op = pos[0] if pos else "deploy"
        deploys = op in ("deploy", "redeploy", "promote", "rollback", "remove", "rm", "alias") or (
            "--prod" in args and op not in VERCEL_READ_OPS)
        settings = op in ("env", "domains", "dns", "certs", "project") and len(pos) > 1 and pos[1] in (
            "add", "rm", "remove", "update", "move")
        if deploys or settings:
            return ("vercel-write", f"`vercel {' '.join(pos[:2]) or '--prod'}` changes a live Vercel project.", True)
    return None


PSQL_HEREDOC = re.compile(r"psql\b[^\n]*<<-?\s*(['\"]?)(\w+)\1[^\n]*\n(.*?)\n\s*\2\s*(?=\n|$|\))", re.S)
VERCEL_VALUE_FLAGS = {"--scope", "-S", "--token", "-t", "--cwd", "--team", "-T", "--local-config", "-A",
                      "--global-config", "-Q", "--env", "-e", "--build-env", "-b", "--meta", "-m",
                      "--regions", "--archive", "--target"}
VERCEL_READ_OPS = {"ls", "list", "logs", "inspect", "whoami", "link", "pull", "build", "dev", "env", "domains",
                   "project", "projects", "teams", "help"}


def rule_prod_data(c, ctx):
    # incidents: a local .env pointed at PROD; drizzle push dropped a prod CHECK; local API keys were prod keys
    markers = ctx.policy.get("prod_db_markers", [r"(^|[.@/_:-])(prod|production)([.@/_:-]|$)"])
    if re.search(r"\b(?:sk|rk)_live_[A-Za-z0-9]", c.code):
        return ("stripe-live", "A live Stripe key is on the command line.", True)
    psql = c.has(r"(?:psql|pg_restore)" + W)
    tool = c.has(DB_TOOLS)
    if psql or tool:
        if re.search(r"prisma\s+migrate\s+reset", c.code):
            return ("db-reset", "`prisma migrate reset` drops the whole database.", True)
        files = re.findall(r"(?:\s-f|--file)[=\s]+(\S+)", c.code)
        files += re.findall(r"(?<![<\d])<\s*([^\s<>&|;]+)", c.masked)        # psql … < file.sql
        files += re.findall(r"\bcat\s+([^\s|;&]+)\s*\|\s*psql\b", c.code)   # cat file.sql | psql
        heredocs = "".join("\n" + m.group(3) for m in PSQL_HEREDOC.finditer(c.full))  # only psql's own stdin
        sql = c.code + heredocs + "".join(read_rel(ctx, f, 500_000) for f in files)
        piped = re.search(r"([^|;&\n]*)(?<!\|)\|(?!\|)[ \t]*psql\b", c.masked)
        unknown_stdin = bool(piped) and not re.match(r"\s*(?:cat|echo|printf)\b", piped.group(1))
        if tool or unknown_stdin or SQL_WRITE.search(sql):
            targets = re.findall(r"postgres(?:ql)?://[^\s'\"]+", c.code)
            targets += re.findall(r"(?:\s-h|--host)[=\s]+([^\s'\"]+)", c.code)
            if not targets and (tool or re.search(r"\$\{?\w*(?:URL|DB|DATABASE)\w*", c.code)):
                targets += [dotenv_value([ctx.cwd, ctx.root], "DATABASE_URL")]
            prod = [t for t in targets if t and matches_any(markers, t)]
            if prod:
                host = re.sub(r"^.*@", "", prod[0]).split("/")[0].split("?")[0][:60]
                return ("prod-db-write", f"Write to a production database ({host}). Reads are fine; writes "
                        "(DDL/DML, migrations, db push, seeds) need the operator's OK.", True)
    hosts = ctx.policy.get("prod_api_hosts", [])
    for _, args in c.invocations(r"(?:curl|wget|http|https|xh)" + W):
        method = "GET"
        # curl -G/--get sends -d as the query string: a read (guard log: an inventory lookup was denied as a write)
        get_forced = any(a == "--get" or re.fullmatch(r"-[a-zA-Z]*G[a-zA-Z]*", a) for a in args)
        for i, a in enumerate(args):
            short = re.fullmatch(r"-([a-zA-Z]*)X(\S*)", a)
            if a in ("-X", "--request") and i + 1 < len(args):
                method = args[i + 1].upper()
            elif a.startswith("--request="):
                method = a.split("=", 1)[1].upper()
            elif short:
                method = (short.group(2) or (args[i + 1] if i + 1 < len(args) else "GET")).upper()
            elif method == "GET" and not get_forced and re.fullmatch(r"-[a-zA-Z]*[dFT][a-zA-Z]*", a):
                method = "POST"
            elif method == "GET" and not get_forced and (
                    a in ("--data", "--data-raw", "--data-binary", "--data-urlencode", "--json",
                          "-F", "--form", "-T", "--upload-file") or re.match(r"-d(?!-)", a)):
                method = "POST"
            elif i == 0 and a.upper() in ("POST", "PUT", "PATCH", "DELETE"):
                method = a.upper()  # httpie: http POST url
        if method in ("GET", "HEAD", "OPTIONS"):
            continue
        for a in args:
            m = re.match(r"https?://([^/:\s]+)", a)
            if m and matches_any(hosts, m.group(1)):
                return ("prod-api-write", f"{method} to a production API ({m.group(1)}).", True)
    return None


def rule_github_etiquette(c, ctx):
    # incident: `@copilot` in a PR comment triggers the Copilot agent, which can push
    if c.has(r"gh\s+(?:pr|issue)\s+(?:comment|review|create|edit)" + W) and re.search(r"@copilot\b", c.code, re.I):
        return ("at-copilot", "`@copilot` in a PR/issue triggers the Copilot coding agent, which can push. "
                "Drop the mention.", False)
    return None


READONLY_REMOTE = [  # side effects beyond any working tree: never from a read-only agent
    GIT + r"\s+push" + W,
    r"gh\s+pr\s+(?:create|merge|edit|comment|review|close|reopen|ready)" + W,
    r"gh\s+(?:run\s+(?:rerun|cancel)|workflow\s+run|stack\s+\w+)" + W,
    r"gh\s+api\b[^\n;&|]*(?:-X|--method)\s*(?:POST|PATCH|PUT|DELETE)",
    r"(?:npm|pnpm|yarn)\s+(?:install|add|remove|i)" + W,
]
GIT_MUTATION = GIT + r"\s+(?:commit|merge|rebase|reset|cherry-pick|revert|am|tag|stash|switch|checkout|branch\s+-[dDmM])" + W
SCRATCH = (" Scratch work is fine: write under /tmp or the scratchpad, or `git worktree add /tmp/<name> <sha>` "
           "for a mutation check. Never the repo or another agent's worktree.")


def rule_readonly_agent(c, ctx):
    # incident: a reviewer spawned forks that raced the lead's commits; read-only must be real, not a request.
    # A month of guard logs then showed reviewers retrying probes under /tmp a dozen times, so scratch
    # writes are allowed and only the repo (current tree + main tree + sibling worktrees) is protected.
    if ctx.agent_type not in READONLY_AGENTS:
        return None
    who = f"The {ctx.agent_type} agent"
    for p in READONLY_REMOTE:
        if c.has(p):
            return ("readonly-agent", f"{who} is read-only: it reports, the lead changes things. "
                    "Put the change in your report (mutation checks go in REQUESTED MUTATIONS).", False)
    for code, masked, cwd in segments(c, ctx):
        for m in re.finditer(PRE + "(" + GIT_MUTATION + ")", masked):
            mc = re.search(r"-C\s+(\S+)", code[m.start(1):m.end(1)])
            if mc:
                p = Path(os.path.expanduser(mc.group(1).strip("'\"")))
                d = str(p) if p.is_absolute() else (str(Path(cwd) / p) if cwd else None)
            else:
                d = cwd
            if d is None or inside_repo(ctx, d):
                return ("readonly-agent", f"{who} is read-only in the repo: it reports, the lead changes things."
                        + SCRATCH, False)
        for m in re.finditer(PRE + r"(?:sed|perl)\s+(?:-\w+\s+)*-i", masked):
            try:
                args = shlex.split(code[m.end():], comments=False)
            except ValueError:
                args = code[m.end():].split()
            targets = []
            for a in args:
                if not a or a.startswith("-"):
                    continue
                p = Path(os.path.expanduser(a))
                if p.is_absolute():
                    targets.append(p)
                elif cwd is None:
                    targets.append(None)
                elif (Path(cwd) / p).exists():
                    targets.append(Path(cwd) / p)
            if not targets or any(t is None or inside_repo(ctx, t) for t in targets):
                return ("readonly-agent", f"{who} must not edit files in the repo in place." + SCRATCH, False)
        for target in re.findall(r"(?<![0-9&=\-])>>?\s*([^\s&|;<>]+)", masked):
            t = os.path.expanduser(target)
            if t.startswith(("/dev/", "&")) or "$" in t or "_" * 3 in t:
                continue
            p = Path(t)
            if not p.is_absolute():
                if cwd is None:
                    return ("readonly-agent", f"{who} must not write into the repo ({t}: the guard can't tell "
                            "where that lands)." + SCRATCH, False)
                p = Path(cwd) / p
            if inside_repo(ctx, p):
                return ("readonly-agent", f"{who} must not write into the repo ({t})." + SCRATCH, False)
    return None


RULES = [rule_attribution, rule_secrets, rule_push, rule_git_destroy, rule_dev_stack, rule_cloud, rule_prod_data,
         rule_github_etiquette, rule_readonly_agent]


def check(data):
    """Return (rule_id, reason) when the command must be blocked, else None."""
    full = (data.get("tool_input") or {}).get("command") or ""
    if not full.strip():
        return None
    c, ctx = Cmd(full), Ctx(data)
    for rule in RULES:
        hit = rule(c, ctx)
        if not hit:
            continue
        rule_id, reason, approvable = hit
        if approvable and ctx.approved:
            log("guard.log", f"APPROVED {rule_id} cwd={ctx.cwd} :: {full[:160]!r}")
            continue
        return rule_id, reason + (ASK if approvable else "")
    return None


def main():
    data = read_input()
    if data.get("tool_name") not in (None, "Bash"):
        return
    hit = check(data)
    if hit:
        rule, reason = hit
        cmd = (data.get("tool_input") or {}).get("command", "")
        log("guard.log", f"DENY {rule} agent={data.get('agent_type') or '-'} cwd={data.get('cwd')} :: {cmd[:160]!r}")
        deny(reason, rule)


if __name__ == "__main__":
    run_failing_open(main)
