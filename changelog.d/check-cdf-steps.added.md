- **`check-cdf-steps`** (Morrison-Lab/ai-config#6734):
  add a diff-scoped composite action and reusable workflow
  that flags the CDF or quantile function of a discrete distribution when its plot has vertical connectors,
  such as `stat_ecdf()`, or `geom_step()` in a chunk that names a CDF.
  A survival curve or another step plot passes.
  It warns by default, and `content-checks` runs it with no new caller.
