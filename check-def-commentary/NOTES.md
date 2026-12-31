# Notes: `check-def-commentary`

## Design

- `check-def-commentary/` (Python, stdlib only) takes its git, diff, and file helpers from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
- An aside before a definition's verb (gha#3329) is a rule of this check, not a check of its own:
  an aside is commentary, the div walk is the same, and every notes site that calls this check gets the rule with no new caller.
- An aside is a warning even with `fail: true`, so its false alarms can be counted first.
  Whole-tree runs on 2026-12-31 over lds, sds, mcs, dsc, ifp, itds, acc, cie, dds, rme, win, psc, pdv, qwt, mds, pds, psw, lads, vcods, and csci201
  found four asides in about 2,900 definitions, and all four were real:
  `_def-accuracy.qmd` and `_def-error-rate.qmd` in lds, `_append_def.qmd` in mcs, and `_def-responsibility.qmd` in pds.
- An aside must start with "a", "an", "the", "which", "who", or "whose",
  because most other phrases before the verb are names ("also called ..."), symbols ("denoted by ..."), or conditions ("given ..."), which may stay.
- The text between the term and the aside holds no "if" or "when", and no form of "be" or "have".
  Otherwise the subject of the verb found could be another noun, as in "is **weak** if the association, the denominator, is small".
  Another verb there can still fool the rule.
  "An **outlier** lies far from the rest, which, if kept, has a large effect" passes only because a comma follows "which".
