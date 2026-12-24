- **`opencode-code-review.yml`: the free fallback model can read files again** (#2836).
  Its provider rejected every request after the first tool call,
  so each review that reached this model failed.
