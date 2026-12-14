- `content-checks` now sets `diff-scoped` on a check that scans the whole tree by default
  (`check-informal-definitions`, `check-typed-output`),
  so the bundle reports only a pull request's added lines for it, as for every other check.
  The sds pilot (Morrison-Lab/sds#721) got 95 warnings on old lines, which failed its annotation gate.
