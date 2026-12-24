# Notes: `check-lone-subfloats`

## Design

- `check-lone-subfloats/` (Python, stdlib only, gha#2173) flags a figure (`#fig-`) or table (`#tbl-`) float whose reader sees one subfigure or subtable, when a PR adds a line to it (Ezra, 2026-11-20).
  Its subfloats are the same-kind floats directly inside it: a nested float div, a `fig-`/`tbl-` labeled chunk, or a `{#fig-}` image or `{#tbl-}` table caption.
  A chunk with `include`, `output`, or `eval` false is none.
  It flags a float with one subfloat, a float whose subfloats sit one per tab of a tabset (a figure div wrapping a language tabset whose chunks keep their `fig-` labels, so each tab shows a lone "(a)" or "(b)"), and a chunk with a one-entry `fig-subcap` or `tbl-subcap`.
  A tab is a heading at the level of the tabset's first heading.
  A subfloat outside the tabset counts in every tab's view.
  Measured 2026-11-20 over lds: 138 hits, all one per tab, the same 138 a scan of the published HTML finds.
  It takes the same diff model as `check-exm-figures` (moved lines exempt, skip-not-fall-back), blocks by default (`fail: true`), and takes its div and fence parsing from `check-one-div-per-subfile` and its git helpers from `check-common/diffscope.py`, so keep the three directories together.
  The allow comment needs a reason: `<!-- check-lone-subfloats: allow: <reason> -->`.
  Its env vars use the `CLS_` prefix.

## Tests

`check-lone-subfloats/tests/test_check_lone_subfloats.py` is a pytest suite over
each of the three findings for figures and tables,
the clean forms that sit next to them (such as a tabset inside each subfigure),
what is not a subfloat, the allow comment with its required reason,
diff scoping in throwaway git repos, the skip,
and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
CI runs it in the `lone-subfloats` job in `_selftest.yml`, followed by real
`uses: ./check-lone-subfloats` calls over a staged page.
