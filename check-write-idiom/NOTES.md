# Notes: `check-write-idiom`

## Design

  `check-write-idiom/` (Python, stdlib only, gha#1121, from psw#297) flags a line a PR adds in a `.qmd` or `.md` file that opens, after an optional list marker and label such as `(a)`, with `Write` followed by `the`, `a` or `an`,
  because "Write ..." hides whether to derive, express, state or give.
  It takes its diff model and Markdown masking from `check-common` (added lines only, moved lines exempt, skip-not-fall-back, fails by default), and its env vars use the `CWI_` prefix.

  `Write $...$ for ...` (notation) and `Write down` pass, as do fences, spans, comments and front matter;

## Tests

`check-write-idiom/tests/test_check_write_idiom.py` is a pytest suite over
the flagged forms (list markers, labels, the three phrases), the unflagged ones
(notation, `Write down`, mid-line use), the skips (fences, spans, comments, front
matter, the `allow` comment), the diff scoping with moved lines, `main()`'s warn
and fail modes, and the defaults the script, `action.yml` and the reusable
workflow must agree on.
CI runs it in the `write-idiom` job in `_selftest-content-checks-2.yml`, followed by real
`uses: ./check-write-idiom` calls over a staged page.
