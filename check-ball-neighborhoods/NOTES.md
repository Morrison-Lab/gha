# Notes: `check-ball-neighborhoods`

## Design

- `check-ball-neighborhoods/` (Python, stdlib only, gha#2156, from psw#684) flags math on a line a PR adds that writes a neighborhood as a norm inequality (`\norm{\vx - \vx^*} < \delta`, `\abs{x - c} < \delta`, `|x - a| < \delta`), and suggests membership in a ball, `\vx \in \ball{\vx^*}{\delta}`.
  It anchors on each `<`, `\lt`, `\le`, `\leq`, or `\leqslant`, then looks left for a norm or absolute value (`\norm{}`, `\abs{}`, `\|`, `|`, `\lVert`, `\lvert`, with `\left`, `\right`, sizing, and a subscript) whose content holds a top-level binary minus.
  A bare `|` pairs with the nearest `|` before it at the same group depth, so a conditioning bar earlier in the span does not mislead it.
  A right-hand side holding another norm (the triangle inequality, a Lipschitz bound), a difference whose first operand is a number (a step-size condition `\abs{1 - \steplen} < 1`), a norm with no difference, and a difference of two symbols bounded by a plain number (`\abs{\prob_i - \outvar_i} < 1`, gha#2202) pass.
  Measured 2026-11-20 over lds, mds, pds, sds, mcs, and psw: 49 hits, of which 45 are neighborhoods.
  Two of the rest are the ball's own definition, so it blocks by default (`fail: true`).
  The allow comment needs a reason: `<!-- check-ball-neighborhoods: allow: <reason> -->`.
  It takes the same diff model as `check-iterate-subscripts` and its math spans from `check-common/mdmask.py`, so keep `check-common` beside it.
  Its env vars use the `CBN_` prefix.

## Tests

`check-ball-neighborhoods/tests/test_check_ball_neighborhoods.py` is a pytest suite over
the flagged forms (every norm and absolute-value spelling, `\left`/`\right`, a subscript, `\lt`, `\le`, `\leq`),
the unflagged ones (no difference, a leading minus, two distances compared, `>`, `\ge`, `=`, a number first operand, a difference inside a group, a conditioning bar),
the skips (fences, spans, comments, front matter, the `allow: <reason>` comment), the diff scoping with moved lines,
`main()`'s blocking default, and its `CBN_FAIL=false` warn mode.
CI runs it in the `ball-neighborhoods` job in `_selftest.yml`, followed by real
`uses: ./check-ball-neighborhoods` calls over a staged page.
