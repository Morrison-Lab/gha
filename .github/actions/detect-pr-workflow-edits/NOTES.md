# Notes: `.github/actions/detect-pr-workflow-edits`

## Design

- `.github/actions/detect-pr-workflow-edits/` -- wraps
  `scripts/detect-pr-workflow-edits.sh`, which classifies whether a PR's
  changed-file list includes top-level `.github/workflows/*.yml` / `.yaml`
  (not `scripts/` nested under that directory, and not composite
  `action.yml` files).
  `claude-code-review.yml` uses it to restore
  default-branch workflow copies instead of skipping the review (gha#598);
  `dispatch-review.sh` uses it to skip review dispatch so default-branch
  dispatches do not preempt in-flight PR-head reviews or register check-runs
  on the default branch (gha#921).
  A missing `PR_CHANGED_FILES` variable fails closed (exit 2) rather than
  reporting a clean tree.
  Listing the PR's files goes through `list-pr-changed-files.sh`, which
  fails closed when GitHub's files endpoint returns fewer paths than the
  PR's `changed_files` count,
  reaches the 3000-file cap (gha#917;
  that endpoint caps at 3000 files;
  a 200 with a short list is not a complete tree),
  or targets a base branch other than the default branch (a stacked PR, gha#916;
  diffs against a non-default base branch omit workflow changes made in earlier stack layers).

## Tests

`.github/workflows/scripts/tests/run-detect-pr-workflow-edits-tests.sh`
exercises `detect-pr-workflow-edits.sh` (see Design above) offline against
a table of changed-file lists: a top-level workflow, the caller workflow,
a nested `workflows/scripts/` path, a composite `action.yml`, and an
unset `PR_CHANGED_FILES` (must fail closed).
CI runs it as a step in `review-fail-check`, which also calls
`detect-pr-workflow-edits` through a real `uses: ./...` step on
pull_request events for the `github.action_path`-resolution proof.
That e2e asserts the composite's `workflow_edits` matches an independent
classify of the same PR (the scripts the composite wraps), not merely
that the output is the string `true` or `false` --- a detector that
always returned `false` would still pass the boolean-only check on a
workflow-editing PR.

`.github/workflows/scripts/tests/run-workflow-edit-guard-tests.sh`
exercises the inline workflow-edit dispatch guard (gha#915) offline:
it asserts matching for top-level workflow YAML, rejection of nested
`workflows/scripts/` paths and composite `action.yml` files, CRLF handling
via `tr -d '\r'`, and resistance to `set -o pipefail` fail-open under
large changed-file inputs (>100k bytes) across repeated trials.
CI runs it in the same `review-fail-check` job.

`.github/workflows/scripts/tests/run-list-pr-changed-files-tests.sh`
exercises `list-pr-changed-files.sh` against a stub `gh`: a complete
two-file list succeeds, a list shorter than `changed_files` fails
closed, reaching or exceeding the endpoint cap fails closed (gha#917),
targeting a non-default base branch fails closed (stacked PR, gha#916),
and a missing or non-numeric `changed_files` fails closed.
CI runs it in the same `review-fail-check` job.
The truncated-list case is the one to keep if the suite is ever trimmed:
GitHub's files endpoint caps at 3000 and still returns 200, so treating
that response as complete would dispatch `--ref` at an unknown tree.
