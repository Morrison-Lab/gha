# Notes: `check-typed-output`

## Design

  `check-typed-output/` (Python, gha#959) reuses that diff-scoping --
  merge-base anchor, skip-not-fallback, moved-not-new exemption,
  working-tree-aware local runs -- but only on request (`diff-scoped`).
  The exemption matches a finding's whole span as one contiguous deleted
  run (for an output block, from the code fence it follows), not line by
  line, because a printed value such as `1` or `TRUE` collides with
  unrelated deletions far more often than a prose sentence does.
  Its default is not diff-scoped:
  it is a whole-tree scan, warn-only, because measuring how much
  typed output a corpus carries is half of what it is for, and a warning
  over legacy occurrences reddens nothing.

- `check-typed-output/` (Python, stdlib only) takes its git, listing, and path-ignore helpers from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
  It keeps its own diff parser, because that also collects the deleted runs the moved-span exemption matches, and its own boolean flag reader, which warns on a bad value.

## Tests

`check-typed-output/tests/test_check_typed_output.py` is a pytest suite over
the fence parser, both detectors, and both scopes (throwaway git repos in
`tmp_path`, nothing committed).
CI runs it in the `typed-output` job in `_selftest.yml`, followed by real
`uses: ./check-typed-output` calls: a blocking run over this repo's own
`*.md *.qmd` (which carry no typed output), a blocking diff-scoped run over
the PR, a blocking run over a staged page with typed output that must fail,
a diff-scoped run against `HEAD` that must also fail (proving `base-ref`
arrives) and one with no base that must skip (proving `diff-scoped` does),
and three more over that page that must pass, one per input a wiring typo
would silently drop (`paths-ignore`, `patterns`, `globs`).
An invalid `patterns` expression exits 2 even in warn-only mode, rather than
being dropped, so a typo cannot switch the comment detector off.
The cases to keep if the suite is ever trimmed are the ones pinning a
Pandoc attribute-form fence (`{#lst-id .python ...}`) as a python fence --
the first draft read only a leading class and missed two of
`Morrison-Lab/mln`'s occurrences -- and the merge-base anchor, which is
the one mutation no other case caught.
