- **A full preview now runs a page again when a file declared in `incremental-page-dependencies` changed**
  (gha#2541).
  Only the incremental plan read those pairs, so a pull request that also changed a file needing a full render
  kept the page's frozen results and showed the old page.
  `prune-stale-freeze.py` now reads the same pairs.
  `quarto-publish.yml` had the same gap with `freeze-cache`, so it gains a `page-dependencies` input that takes the same pairs.
