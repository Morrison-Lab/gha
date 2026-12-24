# Notes: `check-undefined-notation`

## Design

- `check-undefined-notation/` (Python, stdlib only, from Ezra's question of 2026-12-11 in the lds project ("how did the checks and reviews miss this?") about `\Pr(X \in dx)` in Morrison-Lab/pds's definition of expectation) flags a use of a notation form in math on a line a PR adds when no file the globs match introduces the form.
  The forms are regular expressions: the bundled `forms.csv` holds `differential-event` and `measure-differential`, and a caller's `forms-file` can add more.
  The list is a ratchet: a form a review finds used without a definition joins it, with a test for the use and one for a near miss.
  A line introduces a form when the form sits left of a defining relation (`\eqdef`, `\coloneqq`, `\defeq`, `\triangleq`, `:=`) in the same math span, when it is inside a `.notation` div or a file matching `notation-files`, or when its prose says it gives notation ("denotes").
  "We write" does not count, since psw#671 names notation with "denote".
  A `$$` display counts as introduced when the prose line just before it ends with a colon and says it gives notation ("is denoted by:"), as Morrison-Lab/pds#608 writes it.
  A form on the right of `\eqdef` is used, not introduced, which is how the pds case passed every review.
  Introductions are read from the whole tree, and uses only from added lines.
  The exception is a diff that removes the last introduction of a form, or of a semantic macro that opens a definition (`\Nat \eqdef ...`) or a math span in a notation div or page: every remaining use is then reported, added or not (Morrison-Lab/mcs#448, gha#2569).
  Only the base versions of the files the diff touches are read for this, since every other file is the same at both ends, and TeX's own commands (`TEX_COMMANDS`) are never tracked.
  The head is read with a looser rule (a "denotes" sentence, every macro in a notation div), so a rewording can only hide a removal; an update step such as `\vx \eqdef \vx - g` introduces nothing.
  Measured 2026-12-11 with `whole-tree: true`: 5 uses in pds (the motivating ones) and none in lds, mds, sds, mcs, rme, or psw, so it blocks by default (`fail: true`).
  A mode that treats every semantic macro as a form found 50 macros with no introduction in pds.
  Most of them are defined on mcs or mds, so that mode waits until the check can read sibling sites.
  It takes the same diff model as `check-bare-mid`, and its math spans from `check-common/mdmask.py`, so keep `check-common` beside it.
  The allow comment needs a reason: `<!-- check-undefined-notation: allow: <reason> -->`.
  Its reference page holds the writer and reviewer instructions.
  Its env vars use the `CUN_` prefix.
