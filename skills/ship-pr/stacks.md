# GitHub native stacked pull requests (public preview since 2026-07-30)

Moved here from `~/.claude/CLAUDE.md` so it loads only when stacking. It needs GitHub CLI
≥ 2.90 and the `gh-stack` extension (`gh extension install github/gh-stack`). Installed on
this machine: gh 2.97.0, gh-stack v0.1.0.

- A stack is an ordered series of PRs where each PR targets the layer below. The bottom PR
  targets the trunk. GitHub shows the stack in the PR UI and keeps upper layers
  rebased/retargeted.
- **Adopt existing PRs/branches into a stack** (no local tracking needed):
  `gh stack link --base <trunk> <bottom-pr> <next-pr> … <top-pr>` (PR numbers, URLs, or
  branch names, bottom → top).
  **Always pass `--base`** when the trunk isn't the repo's default branch (e.g. `develop`).
  - Without it, the bottom PR is silently retargeted to `main`.
  - GitHub then refuses `gh pr edit --base` on any PR in a stack ("Cannot change the base
    branch because the pull request is part of a stack").
  - Fix: `gh stack unstack <stack#>` and re-link with `--base`.
- New stacks from scratch:
  - `gh stack init [branches…]` adopts existing branches; `--base` sets the trunk
  - `gh stack add <branch>`
  - `gh stack submit` creates/updates all PRs
  - `gh stack sync`, `gh stack view`
- **Merging:** `gh stack merge [<stack#> | <pr#>]` merges everything up to and including the
  chosen PR into the trunk as one atomic, all-or-nothing operation. If any PR can't merge,
  none do.
  - PRs above the chosen one stay open and are rebased and retargeted automatically.
  - Options: an interactive picker chooses the merge method; `--yes` skips prompts;
    `--squash` squashes.
  - Branch protection and required checks still apply. Merge-queue support is rolling out.
    Bypassing rules isn't supported for stacks.
  - Merge only when the operator says so.
- `gh stack unstack <stack#>` removes the stack grouping (metadata only; PRs and branches survive).
- Stack numbers and PR numbers never overlap. A numeric first argument to `link` that matches
  a stack number appends the remaining args to that stack.
- Some repos forbid force pushes (`no_force_push` in policy.json). If a stack operation would need one, stop and ask.

Sources: https://github.blog/changelog/2026-07-30-stacked-pull-requests-are-now-in-public-preview/ ,
`gh stack --help`.
