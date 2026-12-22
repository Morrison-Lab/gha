- `claude-code-review`: the structured review data gains
  `prior_findings` (`NONE`, `SETTLED`, or `UNSETTLED`), which the verdict
  classifier reads instead of guessing what "I did not re-check them" refers
  to, so a clean review is no longer failed over link targets or definitions
  it did not re-read (#2319, #2374, #2528).
