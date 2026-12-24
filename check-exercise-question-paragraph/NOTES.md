# Notes: `check-exercise-question-paragraph`

## Design

- `check-exercise-question-paragraph/` (Python, stdlib only) takes its git calls and diff parser from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
  It keeps `_flag` as a name for `diffscope.env_flag`, because `check-exercise-ends-with-task` loads it and calls `_flag` and `wanted_lines`.
