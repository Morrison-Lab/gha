- **`quarto-publish` no longer saves a truncated frozen result** (#2360, #2444).
  The parallel-formats merge job downloaded every format's freeze part into one
  directory at once, and the parts overlap, so a page's `execute-results` JSON
  could be saved half-written.
  Every later preview restored it and Quarto warned that it "may be corrupt",
  which fails the annotation gate.
  The merge job now downloads each part on its own and copies them in the same
  order as the site parts, and drops any result that does not parse before
  saving the cache.
  `preview/prune-stale-freeze.py` also drops an unparsable result after a
  restore, so caches saved before this fix stop failing previews.
