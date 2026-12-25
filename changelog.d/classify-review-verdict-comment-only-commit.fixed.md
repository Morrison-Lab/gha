- `classify-review-verdict.sh` no longer reads "no code changed" as a claim that a review saw no diff
  when the review says the new commit changed only a non-code kind of text
  (a comment, docs, prose, wording, whitespace, a typo, a changelog fragment, a README, or notes)
  and its payload names the head commit
  (gha#2871, seen on Morrison-Lab/lds#4310).
  Every other no-diff phrase still fails closed.
  So does "no code changed" in a review without both of those.
