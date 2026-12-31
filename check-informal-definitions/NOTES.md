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

- `commentary_rules.py` holds the two rules for examples, exercises, solutions, and remarks (gha#3161).
  `scan_file_lines` skips every theorem-type div, so until then nothing read those blocks.
  `term-in-commentary` flags an emphasized name after "called", "known as", or "termed", unless the name is a link,
  and a bold name followed by its condition ("is **perfect** if ...").
  `rule-in-commentary` flags a sentence that opens with "A", "An", "Any", or "Every" and gives a truth condition:
  "... is ... when ..., and ... otherwise", or "... is ... exactly when ...".
  It reads examples and remarks only (gha#3164):
  the notes ask for a rule in an exercise and derive it in the solution, before the definition or result that states it,
  and the check cannot tell such an exercise from one that leaves the rule with no block of its own.
  `term-in-result` flags a new term in a theorem, lemma, corollary, or proposition,
  which may state a rule or name itself ("the **handshake lemma**") but may not introduce a term.
  The opt-out comment inside the div exempts the whole div, because a paragraph can wrap.
  The rules recognize these wordings only, so a rule phrased another way still depends on the reviewer.
  Measured 2026-12-28 over whole trees: 5 findings in mcs, 4 in dsc (one in a theorem), 3 in acc, and none in ifp, csci201, or psw.

- A recall div (`::: {.recall}`) is skipped as a def div is (gha#3338).
  It restates another page's definition,
  so moving its `\eqdef` into a def div would create the second definition that the div exists to avoid.
  The exemption covers all four rules for running prose, since a restatement may bold the term as well,
  and the rules in `commentary_rules.py`, for a recall div inside an example or a remark.
  It does not test for a link: `check-recall-links` owns that rule, and a second report would repeat it.
  That check reads only the recall divs a pull request touches, unless its `whole-tree` input is true.
- Any closing fence closes the innermost div, as in Pandoc.
  The check once matched fence lengths, so a `::::` div closed by `:::` stayed open and hid the rest of the page.

## Tests

`check-informal-definitions/tests/test_check_informal_definitions.py` is a pytest
suite over Quarto div stack parsing, bold defining terms, `\eqdef` / `\triangleq`
operators outside def divs, display-math naming sentences, nested section heading
scopes, inline code span exclusions, directive comments, and diff scoping.
CI runs it in the `informal-definitions` job in `_selftest.yml`.

`check-informal-definitions/tests/test_check_informal_definitions.py` is a pytest
suite testing Quarto div stack parsing, bold defining terms, math operators outside def divs, display-math naming sentences, nested section scopes, and diff scoping.
Run it with `python3 -m pytest check-informal-definitions/tests/ -v`.
