- `claude-code-review`: the reviewer is told to run a gha check with CI's own settings, on the lines the pull request adds.
  A whole-tree run on an edited copy had led it to call needed `check-term-links: allow` comments stale (gha#2321).
