# Notes: `check-estimand-definitions`

## Design

- It loads `check-result-definition-links` for the definition links, and through it `check-definition-equations` for the div reader and the diff scoping,
  so keep both directories, `check-write-idiom/`, and `check-common/` beside it.
- It was written for gha#3310, after a definition `\mathrm{BAcc} \eqdef \Est{\TPR}_{\mathrm{macro}}` passed every check and three reviews.
- An equation is split at its first `=` when it has no `\eqdef`,
  because the notes sites still hold definitions with a plain `=`, the motivating one among them.
- The words that excuse a term as computed from data (`DATA_WORD_RE`) were chosen by counting on 2026-12-31,
  over the 2958 definitions of 18 sites:
  acc, cie, dds, dsc, ifp, itds, lads, lds, mcs, mds, pds, pdv, psc, psw, rme, sds, vcods, and win.
  Without them, the first rule reported 57 definitions,
  and most were test statistics, residuals, intervals, and deviances.
  With them, it reports 12, and the second rule reports 8.
  A later count differs as the sites change.
- "test", "predict", "sample", and "train" excuse a term only in a phrase such as "test set" or "sample mean",
  or when the title names a test.
  The bare words also describe population quantities,
  as in "the sensitivity of a test" and "positive predictive value".
  Adding one back changes few counts on the sites, so the site counts do not show that miss.
- A hat on an outcome does not make the right side an estimate, but it does mark the left side:
  `\eoutvar(\vx) \eqdef \argmax_k \est{\delta}_k(\vx)` is a prediction defined from estimates.
  So `mark_names` returns two sets.
- "Estimate" is not one of those words:
  the F-measure's own definition says "the estimates of precision and recall", and the issue wants it flagged.
- It warns by default, because about half of those findings are right as they stand,
  such as the AIC or an inverse probability weight.

## Tests

- Run `python3 -m pytest check-estimand-definitions/tests/`.
- Keep the balanced accuracy cases, with `\eqdef` and with `=`: the issue names both.
- CI also runs the composite on a staged page, once per input.
