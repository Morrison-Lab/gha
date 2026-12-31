- `check-def-commentary`: also warns about an aside between a definition's bold term and its verb,
  as in "The **estimated accuracy** of a classifier, an estimate of its accuracy, is ..."
  ([gha#3329](https://github.com/Morrison-Lab/gha/issues/3329)).
  The warning does not fail the check, even with `fail: true`,
  but an annotation gate that counts warnings fails on it.
  Claude's review now looks for such asides in all the prose that a pull request adds to a notes site.
