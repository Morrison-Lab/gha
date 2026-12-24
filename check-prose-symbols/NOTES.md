# Notes: `check-prose-symbols`

## Design

- `check-prose-symbols/` (Python, stdlib only, from Ezra's "psw:" rule of 2026-12-02, Morrison-Lab/psw#748) flags a quantity noun named in prose with no symbol in a definition or result div (`prefixes`, default `def thm lem prp cor`), on a line a PR adds, as in lds's "the variance of the prediction of the fitted model at `$x$`".
  A noun is paired by math after it, after a copula, or before it, by an `of` phrase that ends in a symbol, or by a symbol in apposition after an argument.
  Math after a preposition ("at `$x$`") names the argument and pairs nothing.
  A noun after "that" or "this" refers back and is never reported, and each unpaired noun is reported once per div.
  Div titles, blockquotes, code, comments, and front matter are skipped.
  Measured 2026-12-03 with `whole-tree: true` over lds: 150 findings, mostly real, so it is warn-only by default (`fail: false`).
  It takes the same diff model as `check-bare-mid`, and its math spans from `check-common/mdmask.py`, so keep `check-common` beside it.
  The allow comment needs a reason: `<!-- check-prose-symbols: allow: <reason> -->`.
  Its env vars use the `CPSY_` prefix.
