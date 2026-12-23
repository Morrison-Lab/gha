- The example callers of diff-scoped checks no longer run on a push to `main`,
  where the check has no base and only skipped.
  Starting one by hand now scans the whole tree.
  `check-new-line-breaks`, `check-removed-content`, and `check-source-credits` cannot scan a whole tree,
  so their examples run on pull requests only.
  `check-merge-drops` cannot either, so its example no longer offers a manual run.
  To pick this up, copy the `on:` and `with:` blocks into your own caller
  ([#2583](https://github.com/Morrison-Lab/gha/issues/2583)).
