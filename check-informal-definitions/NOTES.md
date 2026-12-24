# Notes: `check-informal-definitions`

## Design

  `check-informal-definitions/` (Python, gha#970) flags technical concepts
  defined in running prose rather than in formal Quarto definition divs
  (`::: {#def-...}`).
  Like `check-typed-output/`, it supports both whole-tree
  and diff-scoped modes, defaulting to whole-tree and warn-only (`fail: false`).

  `check-informal-definitions/` bundles the composite action, parser script, and pytest suite for detecting informal technical definitions in Quarto prose;

- `check-informal-definitions/` (Python, stdlib only) takes its git, diff, and path-ignore helpers from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
  It still lists files with its own `git ls-files`, because that runs in the `path` directory rather than the current one.

## Tests

`check-informal-definitions/tests/test_check_informal_definitions.py` is a pytest
suite over Quarto div stack parsing, bold defining terms, `\eqdef` / `\triangleq`
operators outside def divs, display-math naming sentences, nested section heading
scopes, inline code span exclusions, directive comments, and diff scoping.
CI runs it in the `informal-definitions` job in `_selftest.yml`.

`check-informal-definitions/tests/test_check_informal_definitions.py` is a pytest
suite testing Quarto div stack parsing, bold defining terms, math operators outside def divs, display-math naming sentences, nested section scopes, and diff scoping.
Run it with `python3 -m pytest check-informal-definitions/tests/ -v`.
