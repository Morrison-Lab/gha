- **`check-results-in-remarks` also warns about a remark with two or more paragraphs** (#2020),
  since a remark makes one point ([psw#614](https://github.com/Morrison-Lab/psw/issues/614)).
  This rule never fails the run, also with `fail: true`.
  `<!-- one-point-remark-ok: reason -->` in the remark exempts it.
