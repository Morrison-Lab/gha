# Notes: `check-deleted-files`

## Design

- `check-deleted-files/` (Python, stdlib only, from csci201g#452) fails when a change deletes a file that `globs` names as kept and the ledger has no row for it.
  It generalizes csci201g's `tools/check_deleted_exercises.py`, which kept question-bank fragments (`exercises/*/_exr-*.qmd`) and read `exercises/DELETED.md`.
- A deletion is a `D` line of `git diff --name-status -M --merge-base <base-ref>`, or an `R` line whose new path `globs` does not match.
  A rename that stays matched (a new slug or folder) keeps the file.
- The diff runs against the working tree, which a CI checkout leaves at HEAD.
  So a local run also counts a deletion that is not yet committed, and the selftest can stage one without a commit.
- A ledger row is a Markdown table row whose first cell is the path, in backticks or not, and whose second cell is not empty.
  The ledger is read as it stands in the working tree.
- `paths-ignore` (patterns compiled by `check-common/diffscope.py`'s `compile_ignores`) applies to a kept file's old path, so an ignored file's deletion or rename out of `globs` is not checked.
- It is opt-in: with no `globs`, it examines nothing.
  The content-checks bundle runs every check with a `base-ref` input, so a default glob would start failing deletions in every repository that runs the bundle.
- It fails by default, as diff-scoped checks here do.
- Its env vars use the `CDF_` prefix.

## Tests

`check-deleted-files/tests/test_check_deleted_files.py` is a pytest suite.
It covers:

- deletions, and renames in both directions;
- the pathspec-style `*`;
- ledger rows whose path is in backticks or bare;
- a row with an empty reason;
- an uncommitted deletion;
- the three skips (no globs, no base, an unreadable base) and `fail: false`;
- the defaults of the script, `action.yml`, and the reusable workflow.

CI runs it in the `deleted-files` job in `_selftest-content-checks-2.yml`, followed by real `uses: ./check-deleted-files` calls on a staged deletion.
