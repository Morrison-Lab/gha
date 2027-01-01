# Notes: `check-hardcoded-values`

## Design

- `check-hardcoded-values/` (Python, stdlib only, gha#2334) flags a number typed into the prose of a page whose code could compute it, on a line a PR adds, since such a number belongs in the prose as inline code.
  Rule `typed-result` reports a decimal with `min-significant-digits` (default 3) or more significant digits outside math, on a page that runs code: the file or a file in its include tree holds an `{r}`, `{python}`, or `{julia}` chunk.
  Rule `assigned-literal` reports a number equal to a literal the code assigns at the start of a statement, read from the chunks of the file, of the files it includes and of the files that include it, the files those chunks `source()`, and `#| file:` files.
  A sibling's code is not read, and a value with one significant digit or an integer below `min-integer` (default 10) is not compared: the first design read both and gave 492 findings in lds, most of them coincidences.
  Measured 2026-12-21 with `whole-tree: true` over lds `chapters/`: 30 `typed-result` and 46 `assigned-literal` findings in 40 files, mostly real but each a judgment call, so it is warn-only by default (`fail: false`).
  A sentence with a citation holds no `typed-result`, because such a number is most often the source's own, and many allow comments on the sites said so (gha#2556).
  `assigned-literal` still reads such a sentence: the one finding there, in rme, was a real repeat of the page's simulated sample size.
  A sentence ends at a stop before a space, except after an abbreviation such as "p.", or at the end of its paragraph, list item, table row, or footnote, in a block quote too.
  A comment on its own line does not end a paragraph.
  A quantile's level, as in "the 0.975 quantile", is read by neither rule.
  The sites' allow comments gave that reason often too.
  The allow comment needs a reason, on the line or the line before: `<!-- check-hardcoded-values: allow: <reason> -->`.
  It takes its git, diff, and file helpers from `check-common/diffscope.py` and its masking and math spans from `check-common/mdmask.py`, so keep `check-common` beside it.
  Its env vars use the `CHV_` prefix.
