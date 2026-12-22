- `check-removed-content` and `check-source-credits`
  read the pull request body when they run instead of from the event,
  so an opt-out added to the body clears the check on a re-run (gha#2462).
  The bundled `check-pr-size` in `content-checks` does the same.
  A private repository, whose job token cannot read the body, still gets the event's copy.
