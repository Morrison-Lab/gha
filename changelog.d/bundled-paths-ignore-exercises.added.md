- `paths-ignore` input for the last five bundled checks that lacked it, so the
  shared `defaults: paths-ignore` of `content-checks` now reaches every bundled
  check: `check-exercise-background`, `check-exercise-ends-with-task`,
  `check-exercise-question-paragraph`, `check-key-equations-displayed`, and
  `check-removed-content` (gha#2493, gha#2502).
