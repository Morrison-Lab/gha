# Notes: `check-quarto-prose`

## Design

  `check-quarto-prose/` (Python, stdlib only) takes `check-typos`'s base-ref
  model for a prose rule set rather than a wrapped binary: skip when there is
  no base-ref or the ref is unreachable, `all` for the whole tree, and a
  finding is in scope when any line of its span is a line the diff adds.
  It has two rules.
  `notes-div-content` tracks div nesting by colon-run length, so a longer
  closing fence ends an unclosed inner div, and a theorem-like div after
  the notes div closed is not read as inside it.
  `banned-idiom` matches a phrase list (`banned-idioms.txt`, or the
  `idioms-file` input) against text in which every unscanned region has been
  replaced by a placeholder character of the same length, so line numbers
  survive and no phrase can match through a code span or math.
  A trailing `*` on a list word matches the rest of that word, so the list
  spells out inflections of stems like "dive" and "pan" that would also match
  "diverges" and "panels".
  A line break inside a phrase is allowed but a blank line is not.
  A diff-scoped run reads files from `HEAD`, not the working tree, and lines
  are counted by newline alone, as git counts them.

- `check-quarto-prose/` (Python, stdlib only) takes its path-ignore helpers from `check-common/diffscope.py` and its code-span pattern from `check-common/mdmask.py` (gha#1856), so keep `check-common` beside it.
  It keeps its own git and diff helpers, because they run in a target directory, raise on a git error, and split git's output on newlines alone so a lone carriage return does not shift line numbers.

## Tests

`check-quarto-prose/tests/test_check_quarto_prose.py` is a pytest suite over
the scanner (called as a module) and the driver (run as a subprocess against
throwaway git repos in `tmp_path`, nothing committed).
The cases to keep if it is trimmed are the negatives, each of which fails
under a named mutation: a phrase inside a four-backtick fence that holds a
three-backtick fence passes while the same phrase after the fence closes is
reported, an `#exm-` div after a closed notes div passes, a longer closing
fence ends an unclosed inner div, an allow comment exempts only the phrase it
names, an empty `base-ref` skips instead of scanning, and a phrase on an
untouched line is not reported while one on an added line is.
Six mutations were confirmed to turn a named case red: closing a fence on any
fence line, matching a closing div fence by innermost-only, disabling the
allow comment, defaulting an empty base-ref to `all`, dropping diff scoping,
and disabling the first-line test.
CI runs it in the `quarto-prose` job in `_selftest-content-checks-2.yml`, which then calls the
local composite over a fixture staged into the index: a clean page, a page
with a banned phrase and a page with an example in a notes div (the last two
must fail), then one call per input a wiring typo would silently drop
(`paths-ignore`, `fail`, `idioms-file`, `allow-file`).
Every call names the fixture in `globs`, because this repo's own docs quote
the banned phrases and a whole-tree call would flag them.
