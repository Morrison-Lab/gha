- `lint-markdown`'s list-item splice check no longer blames a PR for lines the base branch gained after the PR was opened,
  when the caller passes the event's `pull_request.base.sha` (gha#3037).
