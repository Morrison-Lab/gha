# Notes: `check-quarto-links`

## Design

  `check-quarto-links/` (Python, gha#960) exists because `check-links` cannot
  do its job: lychee picks a parser by extension and reads a `.qmd` as plain
  text, so a relative `[x](renamed.qmd)` is never extracted (lychee 0.24.2,
  measured 2026-09-28), while Quarto only warns about it.
  It is whole-tree like `check-junk-files`, and include-aware:
  a link in a `{{< include >}}`d subfile must resolve from the directory of
  every top-level page that renders it (nested includes resolve from the
  top-level page, as `student-qmd` measured), and an unincluded
  `_`-prefixed file is skipped, since there is no directory to resolve its
  links from;

- `check-quarto-links/` (Python) takes its git and path-ignore helpers from `check-common/diffscope.py` and its code-span pattern from `check-common/mdmask.py` (gha#1856), so keep `check-common` beside it.

## Tests

`check-quarto-links/tests/` and `check-orphaned-images/tests/` are pytest
suites over throwaway git repositories built in `tmp_path`, never committed,
since a committed dead link or unused image would be swept into this repo's
own dogfood of both checks.
The cases to keep are the negative ones: code blocks (fenced or indented),
code spans and HTML comments are not links while a list item's indented
continuation is, a nested subfile resolves from the top-level page and not
from its own directory, an escaped include
includes nothing, an unresolvable `base-ref` skips rather than widening, and
each way a source names an image counts as a use.
Each also pins its long-line cost, because the first draft of the image
tokenizer used a lazy pattern that went quadratic on an inlined data URI.
CI runs both as the `quarto-links-orphaned-images` job in `_selftest-content-checks-2.yml`,
then calls both composites over this repo's own tree and over a staged dead
link and unused image.

**Both checks' staged fixtures were invisible to them at first, each for
the reason the check exists.**
The fixture directory began with `_`, so `check-quarto-links` skipped its
page as one Quarto never renders.
The fixture image's name was written in `_selftest.yml`, which
`check-orphaned-images` reads as a source, so the image counted as used.
The fixture now lives in an unprefixed directory, and the image's name is
built at run time --- the same self-implicating shape the `merge-drops`
fixture records.
The job's reference page met a third form: Quarto expands a shortcode even
inside a code span, so an example `include` or `meta` shortcode on a page
must be escaped as `{{</* include ... */>}}`, or the site render fails.
