# Notes: `check-equation-labels`

## Design

- `check-equation-labels/` (Python, stdlib only, moved from Morrison-Lab/ids#201) flags a `$$ ... $$` display equation with no `{#eq-...}` label on the line of its closing `$$`, when a PR adds a line to it, because the `equation-anchors` filter gives a permalink only to a labeled equation.
  It skips `$$` in fences, code spans, and HTML comments, and a backslash escapes a `$`; a `$$` that opens no equation ends at the next blank line, as Pandoc ends display math there.
  It takes the diff model of `check-lone-subfloats`: an equation is reported when a PR adds any of its lines, moved lines are exempt, and with no base it skips rather than falling back.
  It blocks by default (`fail: true`).
  A fully labeled repository (ids) calls it with `whole-tree: true`.
  It takes its git helpers from `check-common/diffscope.py` and its masking from `check-common/mdmask.py`, so keep `check-common` beside it.
  The allow comment needs a reason, on the opening line or the line before: `<!-- check-equation-labels: allow: <reason> -->`.
  Its env vars use the `CEL_` prefix.

## Tests

`check-equation-labels/tests/test_check_equation_labels.py` is a pytest suite over
labeled versus unlabeled equations, on one line or several lines,
what does not count (fences, code spans, comments, an escaped dollar, inline math),
the blank-line guard against a stray `$$`, adjacent inline math, a removed label, the allow comment with its required reason,
diff scoping in throwaway git repos, the skip,
and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
CI runs it in the `equation-labels` job in `_selftest-content-checks.yml`,
followed by a whole-tree call over this repository and real
`uses: ./check-equation-labels` calls over a staged page.
