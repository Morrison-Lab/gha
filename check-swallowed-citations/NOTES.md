# Notes: `check-swallowed-citations`

## Design

- `check-swallowed-citations/` (Python, stdlib only, from Morrison-Lab/lds#3239) flags an in-text crossref (`@eq-x`, `@fig-x`, and the other Quarto prefixes) followed, with only spaces or one line break between them, by a bracket holding a citation, such as `@eq-x [@key, section 3]`.
  Pandoc reads the bracket as the crossref's suffix, so the pair parses as one `Cite` and the cited source drops out of the page with no warning (checked with `quarto pandoc -t native`, Quarto 1.10).
  Punctuation, a blank line, a link, a crossref inside a bracket, and an ordinary citation followed by a bracket pass.
  A finding sits on the bracket's line and is in scope when that line or the crossref's line is added, so the scanner sets `wants_scope`.
  It loads `check-write-idiom`'s engine like `check-citation-authors`, so keep `check-write-idiom` and `check-common` beside it.
  It blocks by default (`fail: true`), because the defect is silent in the render.
  Measured 2026-11-28 with `whole-tree: true`: 6 hits in lds, 1 each in mds, pds, and mcs, none in sds, psw, or psc, all dropped citations.
  The allow comment needs a reason: `<!-- check-swallowed-citations: allow: <reason> -->`.
  Its env vars use the `CSC_` prefix.

## Tests

`check-swallowed-citations/tests/test_check_swallowed_citations.py` is a pytest suite over
the flagged forms (a citation bracket after a crossref on one line, after one line break, with `[-@key]`, or with `[see @key]`),
the unflagged ones (punctuation, a bracketed crossref, a link, a span, a bracket with no citation, an ordinary citation, a blank line, or an email),
the skips (fences, spans, comments, front matter, and the allow comment, whose reason is required),
the two-line scope (kept when only the crossref line or only the bracket line is added),
`main()`'s exit code with `fail` on (the default) or off, and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
Seven mutations were confirmed to turn a case red, among them dropping the line carry, the crossref-line scope, the link lookahead, and the reason the allow comment needs.
CI runs it in the `swallowed-citations` job in `_selftest-content-checks.yml`, followed by a whole-tree call over this repository and real
`uses: ./check-swallowed-citations` calls over a staged page.
