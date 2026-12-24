- **`opencode-code-review.yml`: a model the provider dropped no longer fails the review by itself** (#2810).
  The run moves to the next fallback model.
  When every other model is at its usage limit, the review is waived, and the note names the missing model.
