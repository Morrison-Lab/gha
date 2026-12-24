# Notes: `check-source-credits`

## Design

- `check-source-credits/` (Python, stdlib only, gha#2359) fails a PR whose description or commit messages name an outside source (an external URL, or a name after "adapted from" and similar) that no changed page credits.
  It reads the PR body like `check-removed-content`, and the PR's commits with `git log`, so its workflow checks out full history.
  It takes its git, diff, and path-ignore helpers from `check-common/diffscope.py`.
  It takes its comment and code-span masking from `check-common/mdmask.py`.
  It loads the own-works parser from `check-self-credits`, so keep the three directories together.
  Its env vars use the `CSRC_` prefix.
