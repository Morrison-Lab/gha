- **Cross-site references count as links in four content checks.**
  `check-result-definition-links`, `check-corollary-sources`,
  `check-restated-results`, and `check-avoided-words` (its `intercept` rule)
  now accept an optional site name, as in `[subspace](@mds:def-subspace)`,
  `@mds:def-subspace`, and `[@mds:thm-x]`.
  `check-cross-site-links` asks writers for exactly that form, so following it
  used to trip these checks
  ([gha#2806](https://github.com/Morrison-Lab/gha/issues/2806)).
