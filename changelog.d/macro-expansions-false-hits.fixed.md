- `check-macro-expansions`: a match no longer runs across two math spans on a
  line (#2145) or splits a two-argument macro such as `\devof{a}{b}` (#2047).
  `\iterpoint` is suggested only for the iteration indices `t` and `\iter`, so a
  layer or class superscript such as `\matr{W}^{(1)}` passes, and the allow
  comment may carry a reason (#2030).
