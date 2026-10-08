#!/usr/bin/env python3
"""Find secrets in what a commit would include. Used by guard.py (deny `git commit`) and /verify.

    secrets.py [--all]   # --all: tracked working-tree changes too (what `git commit -a` would take)

Why: the local .env of more than one repo points at PROD, and prod API keys have sat in
working trees. A commit is the moment they would leave the machine. Patterns are specific
(key prefixes, private-key headers, passwords in connection URLs); placeholders are skipped.
"""
import re
import subprocess
import sys

PATTERNS = [
    ("AWS access key", r"\bAKIA[0-9A-Z]{16}\b"),
    ("Stripe live key", r"\b[sr]k_live_[0-9a-zA-Z]{16,}\b"),
    ("Anthropic key", r"\bsk-ant-[A-Za-z0-9_-]{20,}"),
    ("OpenAI key", r"\bsk-(?:proj-)?[A-Za-z0-9_-]{10,}T3BlbkFJ[A-Za-z0-9_-]{10,}"),
    ("GitHub token", r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}\b|\bgithub_pat_[A-Za-z0-9_]{40,}"),
    ("Slack token", r"\bxox[baprs]-[A-Za-z0-9-]{10,}"),
    ("Google API key", r"\bAIza[0-9A-Za-z_-]{35}\b"),
    ("SendGrid key", r"\bSG\.[A-Za-z0-9_-]{16,}\.[A-Za-z0-9_-]{16,}\b"),
    ("private key", r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP )?PRIVATE KEY"),
    ("password in connection URL", r"\b(?:postgres(?:ql)?|mysql|mongodb(?:\+srv)?|redis|amqp)://[^:/\s]+:[^@\s]{8,}@[^\s/]+"),
]
PLACEHOLDER = re.compile(r"EXAMPLE|placeholder|your[-_ ]?(?:key|token|secret|password)|xxx|changeme|<[^>]+>|\$\{?[A-Z_]{3,}|\*{3,}|\.\.\.|password@|user:pass@|:secret@", re.I)
ENV_FILE = re.compile(r"(?:^|/)\.env(?:\.[\w.-]+)?$")
ENV_OK = re.compile(r"\.(?:example|sample|template|dist|test|defaults?)$|\.vault$|\.enc$")


def git(cwd, *args):
    try:
        return subprocess.run(["git", "-C", cwd, *args], capture_output=True, text=True, timeout=8).stdout
    except Exception:
        return ""


def scan_diff(diff):
    """Return findings as 'kind in path (prefix…)' for added lines of a unified diff."""
    hits, path = [], "?"
    for line in diff.splitlines():
        if line.startswith("+++ "):
            path = line[4:].strip()
            path = path[2:] if path.startswith("b/") else path
            continue
        if not line.startswith("+") or line.startswith("+++"):
            continue
        body = line[1:]
        if PLACEHOLDER.search(body):
            continue
        for kind, pat in PATTERNS:
            m = re.search(pat, body)
            if m:
                hits.append(f"{kind} in {path} ({m.group(0)[:6]}…)")
                break
    return hits


def scan_repo(cwd, all_tracked=False):
    if not git(cwd, "rev-parse", "--show-toplevel").strip():
        return []
    files = git(cwd, "diff", "--cached", "--name-only", "--diff-filter=AM")
    diff = git(cwd, "diff", "--cached", "-U0", "--no-color")
    if all_tracked:
        files += git(cwd, "diff", "HEAD", "--name-only", "--diff-filter=AM")
        diff += git(cwd, "diff", "HEAD", "-U0", "--no-color")
    hits = [f"env file {f} (use .env.example for the shape, never the values)" for f in dict.fromkeys(files.split())
            if ENV_FILE.search(f) and not ENV_OK.search(f)]
    return hits + scan_diff(diff)


if __name__ == "__main__":
    import os
    found = scan_repo(os.getcwd(), "--all" in sys.argv)
    print("\n".join(found) if found else "none")
