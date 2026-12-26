# Notes: `.github/actions/save-pr-diff`

## Tests

`.github/workflows/scripts/tests/run-save-pr-diff-tests.sh` exercises
`save-pr-diff.sh` offline against stubbed `gh` outcomes, asserting successful diff
saving, empty diff handling, command failure, and partial output cleanup;
mutation tests verify `rm -f` and non-empty `-s` checks are load-bearing.
CI runs it as the `save-pr-diff` job in `_selftest.yml`, calling the
`.github/actions/save-pr-diff` composite action through a real `uses:` step
and asserting a non-empty saved diff path (gha#568).
`run-append-submodule-diffs-tests.py`, in the same job, covers the submodule
section (Morrison-Lab/ai-config#6543) against a stub `gh`.

## Submodule bumps

The section is added to the diff file rather than passed as a new input,
because the reviewer already reads that file in full.
A range the token cannot read gets a line saying so and never fails the review.
The job token reads public repositories and the caller's own,
so a bump of a private submodule in another repository stays unreadable.
