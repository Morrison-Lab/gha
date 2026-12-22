- **`prune-keep-pages` input on `preview`** names pages that
  `prune-unchanged-pages` never drops, besides `index.html`.
  A page whose HTML stays the same while a data file it fetches changes,
  such as a dependency tree, was dropped from the preview,
  so its link led to the published page and data (gha#2475).
