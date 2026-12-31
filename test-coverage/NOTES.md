# Notes: `test-coverage`

## Tests

The `coverage` job in `_selftest-r-packages.yml` exercises the new composite inputs
(`coverage-type`, `comment-donttest`, `comment-dontrun`, `min-coverage`,
`upload-coverage`, `failure-artifact-name`) rather than only the happy
path.
It cannot exercise the reusable workflow's `examples-coverage` input:
that layer calls `Morrison-Lab/gha/test-coverage@v2`, which does not
resolve the new keys until `@v2` slides (the same bootstrapping gap
`dependabot-review` and `failure-issue` record).
The fixture exports `add()` (unit-tested) plus `from_donttest()`
and `from_dontrun()` (covered only by those Rd example wrappers).
A `min-coverage: '100'` call on the default tests type must fail;
otherwise the threshold is a no-op.
A `coverage-type: 'examples,vignettes'` call
with both `comment-donttest`/`comment-dontrun` set false and the same
100% bar must pass.
That is the only combination that actually executes those blocks.
There is no `vignettes/` directory in the fixture:
`type=examples,vignettes` here proves the comma-split and the examples
comment flags, not vignette execution.
The fail-path assertion greps
`${RUNNER_TEMP}/min-coverage-failure.txt` for `below the required`, so a
composite crash that merely reddens `outcome` does not count as pinning
the threshold.
Parser-level cases (empty `min-coverage` disables the
threshold, comma-separated types, invalid values) live in
`test-coverage/tests/test-coverage-helpers.R` and run after the first
composite call, once `setup-r` has put `Rscript` on `PATH`.

## A private repository with no token

`warn-refused-upload.sh` warns before the upload instead of reading the upload's result (gha#2971).
Codecov always refuses that upload, so the answer is known in advance.
Reading the result would need the upload step to fail with `continue-on-error`,
and GitHub writes a failure annotation for such a step,
which an annotation gate then counts against the pull request even when a public repository's upload only flaked.
The cluster job repeats the test inline, since it runs no composite of ours that holds the script.

## OIDC is an input of the action only

`use-oidc` is not an input of the reusable workflow (gha#2971).
GitHub checks a called workflow's `permissions:` before any job runs,
and refuses the run when the caller grants less.
So `id-token: write` on the `test-coverage` job would stop every current caller,
whether or not it turned the input on.
A repository that wants OIDC calls the composite action from a job of its own,
as the reference page shows.
That needs no second workflow with its own copy of the inputs.
