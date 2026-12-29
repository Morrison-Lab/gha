- The diff-scoped checks that leave out moved lines also leave out a line that only lost its indent,
  so a list whose items become sections no longer has its old text judged as new.
  `check-tree-lists` and `check-stub-sections` still judge such a line,
  since losing the indent can bring in the fault they look for
  ([#3175](https://github.com/Morrison-Lab/gha/issues/3175)).
