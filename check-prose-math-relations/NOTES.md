# Notes: `check-prose-math-relations`

## Design

- `check-prose-math-relations/` (Python, stdlib only, psw's "Make the prose say what the formula says", from Ezra's question of 2026-12-02 about Morrison-Lab/lds's `thm-bayes-rule-classifier`) flags the sentence that runs into a `$$` display when its last clause names a relation ("proportional to", "approximately", "at most", "less than", "equals") whose symbols neither the display nor the sentence's inline math shows.
  A result div's title gets the same test against the div's math.
  The passes are its judgment, and each has a test.
  They cover a display with no relation symbol, a negated phrase, a counting phrase, a phrase that inline math completes, a bold term, and a difference ("by which").
  Macros whose body is one relation symbol (`\dsim`, `\eqdef`) are read from `macros-file`, so its workflow checks out the macros submodule as `check-fform-paren`'s does.
  Measured 2026-12-02 with `whole-tree: true` over 5,150 displays: 3 hits in lds, all real, and none in mds, pds, or sds.
  It is warn-only by default (`fail: false`) until more pull requests have run it.
  It takes the same diff model as `check-double-inequalities`, except that a finding is in scope when a PR adds any line of its sentence or display.
  The allow comment needs a reason: `<!-- check-prose-math-relations: allow: <reason> -->`.
  Its env vars use the `CPMR_` prefix.
