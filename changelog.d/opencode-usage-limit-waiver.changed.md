- **`opencode-code-review.yml` waives a review that reaches the usage limit**
  (psw#908).
  When every attempt stops at the OpenCode account's usage limit,
  with no fallback model left,
  the run posts an `OpenCode review waived:` note quoting the CLI's reason,
  `review / review` passes, and `review / require-review` is skipped,
  as the Claude review does on an exhausted quota.
  The retry onto the fallback model and the waiver are notices rather than
  warnings or errors, so a caller's annotation gate stays green.
  `classify-review-delivery.sh` reads a waived run as not delivered,
  so `ai-code-review.yml` still falls back to another reviewer.
  A run that also hangs or fails another way still fails the check,
  and so does one that runs out of attempts with a fallback model untried.
  Before, every attempt at the limit reddened both checks and the caller's
  annotation gate.
