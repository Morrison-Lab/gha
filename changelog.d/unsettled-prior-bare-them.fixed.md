- `claude-code-review`: `classify-review-verdict.sh` no longer reads
  "I did not re-read them" as leaving earlier findings unsettled
  when the same sentence names something else for "them" to mean,
  such as the PR description and the issue.
  A bare "them" can be the PR description and the issue,
  so a CLEAN review that said so failed as `unsettled-prior-findings`
  on every round (measured on Morrison-Lab/qwx#7).
  A "them" with no such antecedent in its own sentence still fails closed,
  so a review that states findings in one sentence
  and says it did not re-check them in the next still fails.
