- `claude-code-review`: the review prompt now asks for **No blocking issues**
  as the clean verdict instead of **Ready for merge**,
  and tells the reviewer to keep merge wording out of the verdict.
  A merge-worded verdict made ai-config's PR-state hooks demand
  mergeability evidence the review cannot read,
  so reviews closed with "Mergeability is unverified"
  (Morrison-Lab/mcs#278).
  The `gemini-code-review` and `antigravity-code-review` prompts
  ask for the same label.
  `classify-review-verdict` already reads both phrases as clean,
  so reviews from older pins still classify the same way.
