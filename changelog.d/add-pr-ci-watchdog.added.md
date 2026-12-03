- `pr-ci-watchdog`:
  add a scheduled reusable workflow that starts the CI that never started on an open pull request's head
  ([#2293](https://github.com/Morrison-Lab/gha/issues/2293)).
  GitHub sometimes delivers no `pull_request` event for a push, and a run that does not exist cannot be re-run.
  For each open, non-draft PR whose head was pushed long enough ago,
  it dispatches each named workflow with no started run on the head, on the PR's branch with the PR's number as `pr_number`,
  and comments once per head.
  It dispatches only workflows that declare that input,
  and never for a fork, a bot's PR, an outside author's PR, a PR that edits a workflow file, or a conflicting PR.
  Those are reported in the comment instead, and a failed read stops the run.
