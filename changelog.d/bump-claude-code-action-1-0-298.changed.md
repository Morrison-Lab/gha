- Bumped the pinned `anthropics/claude-code-action` from v1.0.269 to v1.0.298
  ([#2068](https://github.com/Morrison-Lab/gha/issues/2068)).
  These changes in the action reach callers:
  - The action now starts in auto mode,
    where a model reviews a tool call that no rule covers.
    Every workflow here passes `--permission-mode default` first, so such a call is still denied.
    A `defaultMode` in a repository's `.claude/settings.json` no longer applies to `claude.yml`.
    Set `--permission-mode` in `claude-args` instead, which wins.
  - The action now skips a fork's pull request by default.
    `claude.yml` keeps answering on one on a GitHub-hosted runner and refusing on a self-hosted one.
  - On a pull request by a bot or by an author without write access,
    Claude can no longer run commands such as `npm`, `python3`, `make`, or `bash`.
  - On such a pull request the action also takes `.npmrc`, `bunfig.toml`, `node_modules/`,
    and the commands in `package.json` from the base branch.
    `claude.yml` puts the pull request's own copies back before its automatic commit.
  - `AGENTS.md` now comes from the base branch during a run, as `CLAUDE.md` does.
  - A session can no longer set variables for later steps through `$GITHUB_ENV`.
