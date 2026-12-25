- **`check-slide-overflow` also reports content that runs past a slide's right edge**
  ([gha#2879](https://github.com/Morrison-Lab/gha/issues/2879)).
  It measured only how tall a slide is, so a formula wider than the slide passed.
  A formula, table, or image in a column that scrolls sideways is measured against the column.
  With a baseline, it reports only a slide that newly runs past the edge or runs past it by `growth` pixels more.
  The `count` output is now the number of findings, so a slide past both edges counts twice.
  The check now waits for MathJax or KaTeX.
  It reports a deck as not measured when none of its formulas is typeset or MathJax has not finished, and as partly checked when some are left as TeX.
  Slides with `fade-up`, `fade-down`, or `zoom-in` fragments can get a new height, measured as the fragment is shown.
