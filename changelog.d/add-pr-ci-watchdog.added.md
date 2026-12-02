- `pr-ci-watchdog`:
  add a scheduled reusable workflow that starts the CI that never started on an open pull request's head
  ([#2293](https://github.com/Morrison-Lab/gha/issues/2293)).
  GitHub sometimes delivers no `pull_request` event for a push, and a run that does not exist cannot be re-run.
  For each open, non-draft PR whose head is old enough, it dispatches each named workflow with no started run on the head, on the PR's branch, and comments once per head.
  A fork branch or a workflow with no `workflow_dispatch` trigger is reported in the comment instead, and a failed read stops the run.
