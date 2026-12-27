# Notes: `check-equation-runs`

## Design

- `check-equation-runs/` (Python, stdlib only, Ezra's question of 2026-12-17 about a solution on Morrison-Lab/csci201's prerequisite self-test) flags a sentence on a line a PR adds that lists `min-equations` (default 3) or more inline equations one after another, joined only by commas, semicolons, "and", or "or", since psw's "One equals sign per line" puts them in a display, one equation on each row.
  An equation is an inline math span holding `=` or a code span holding ` = `; `==`, `<=`, `>=`, `!=`, and `:=` are not, and equations with other words between them are an argument, not a run.
  It skips fences, display math, comments, front matter, headings, and tables, reads list items as separate sentences, exempts moved lines, and skips rather than falling back when there is no base.
  Measured 2026-12-17 with `whole-tree: true`: 45 hits in mcsg, 15 in mcs, 9 in csci201, 7 in dsc, and 1 each in ifp and psw.
  It found none in afl or dsa.
  It reads only added lines, so it blocks by default (`fail: true`), and a run that reads well in a sentence takes an allow comment; its reference page holds the writer and reviewer instructions.
  The allow comment needs a reason, on one of the sentence's lines or the line before its paragraph: `<!-- check-equation-runs: allow: <reason> -->`.
  It takes its git, diff, and file helpers from `check-common/diffscope.py` and its masking from `check-common/mdmask.py`, so keep `check-common` beside it.
  Its env vars use the `CER_` prefix.
- Chains (gha#1037): `equation_chains.py` finds a row of inline or display math with two or more equals signs, the case psw's "One equals sign per line" names first.
  It counts `=` outside braces, parentheses, and brackets only, and a comma, `\quad`, `\text`, an implication, or a column break `&` with no relation after it ends a chain, so `x = 1, \quad y = 2` and a `cases` row pass.
  `\eqdef` and `:=` do not count, so a definition may still end in one equality.
  Measured 2026-12-27 with `whole-tree: true`: 144 in mcs, 123 in lds, 88 in pds, 43 in sds, 20 in mds, and 5 in psw (the rule's own examples).
  Every one of the 85 read by hand was a real chain.
  It warns by default (`chains: warn`), because a warning already blocks a merge where the annotation gate is required, and a caller without the gate sees it first.
