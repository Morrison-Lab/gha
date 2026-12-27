- `claude-code-review.yml`: with `structured-verdict` on,
  a review that ends in an open code fence no longer hides the checked verdict.
  A checked verdict other than `CLEAN` replaces the text's own `review-data`
  blocks,
  and a text that still reads as ready for merge fails the attempt (gha#2998).
