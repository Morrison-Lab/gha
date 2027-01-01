- `opposition-research.yml` and `claude-manage-project.yml` pass `github_token` to `claude-code-action`.
  Without it, every run stopped while asking for an OIDC token.
  `claude-manage-project.yml` also names the repository for `gh`, and accepts issues from the bots in `trusted-bot-logins`.
  The `model` input of `opposition-research.yml` now takes effect.
  The `claude-manage-project` example pins `@v3`, since `v2` gets no fixes ([#3389](https://github.com/Morrison-Lab/gha/issues/3389)).
