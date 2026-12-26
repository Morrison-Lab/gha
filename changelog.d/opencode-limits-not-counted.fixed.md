- **`opencode-code-review.yml`: a model at its usage limit no longer uses up an attempt** (gha#2953).
  With the first two default models at their limits, the third got one try, and any one failure of it failed the review.
  An attempt that ends at a usage limit, or on a model the provider dropped, is no longer counted against `opencode-attempts`.
  The reference page now says that a run whose every model is at its limit is waived (gha#2791).
