# Notes: `check-citation-locators`

## Design

- `check-citation-locators/` (Python, stdlib only, from Morrison-Lab/lds#3923) flags a citation locator, not in braces, that holds "and" or "&", such as `[@key, Sections 1.1 and 4.1]`.
  Pandoc ends a locator at the first word, so a numeric style prints `[4, Sec. 1.1] and 4.1`, with the tail outside the citation and its link (checked with Quarto's Pandoc 3.10, `numeric-author.csl`, and `numeric-citations.lua`).
  A braced locator, "and" in a prefix or between citations, a link, and a span pass.
  A bracket that spans a line break is not matched.
  It loads `check-write-idiom`'s engine like `check-swallowed-citations`, so keep `check-write-idiom` and `check-common` beside it.
  It blocks by default (`fail: true`), because the stray text shows only in the render.
  Measured 2026-12-12 with `whole-tree: true`: 8 hits in lds, none in gha.
  With `whole-locator` (off by default, gha#2683) it flags any other unbraced locator Pandoc does not read whole: an unknown label (`Appendix B`, `equation 4`), or text after the numbers (`Section 3.4, equation 3.41`).
  `WHOLE_RE` lists what Pandoc does read, so extend it when Pandoc reads a form it lacks, and check the form with `quarto pandoc --citeproc` first.
  It is off by default because an author-date style prints the same text inside the parentheses.
  Measured 2026-12-22 with both `true`: 402 hits among 1,093 locators in ten notes repositories, each one printed outside its citation by Pandoc.
  With `web-parts` (off by default, gha#2476) it warns, whatever `fail` says, about an external link with no fragment in a sentence that names a section of that page, and about a link whose only fragment is `#:~:text=`.
  It is off by default because no course repository was measured, and `annotation-gate` turns a warning into a failure.
  `PART_RE` lists the wordings that name a part.
  The allow comment needs a reason: `<!-- check-citation-locators: allow: <reason> -->`.
  Its env vars use the `CCL_` prefix.

## Tests

`check-citation-locators/tests/test_check_citation_locators.py` is a pytest suite over
the flagged forms (the lds#3923 cases, "&", `[-@key]`, a prefix, and one citation of several),
the unflagged ones (a braced locator, a list, "and" in a prefix or between citations, a word holding "and", a link, a span, and a bracket spanning a line break),
the locators Pandoc does and does not read whole under `whole-locator`, and that they pass without it,
the web links that `web-parts` warns about and the ones it passes,
the skips (fences, spans, comments, front matter, and the allow comment, whose reason is required),
`main()`'s exit code with `fail` on (the default) or off, the diff scoping, and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
CI runs it in the `citation-locators` job in `_selftest-content-checks.yml`, followed by a whole-tree call over this repository and real
`uses: ./check-citation-locators` calls over a staged page.
