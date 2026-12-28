- `check-ai-tells`, `check-typos`, and `check-informal-definitions` no longer blame the base branch's
  newer lines on a pull request when a caller passes `github.event.pull_request.base.sha` as the base:
  they use the first parent of the pull request's merge commit instead, as `lint-markdown` does
  ([#3103](https://github.com/Morrison-Lab/gha/issues/3103)).
