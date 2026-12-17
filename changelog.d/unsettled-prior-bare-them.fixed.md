- `claude-code-review`: `classify-review-verdict.sh` no longer reads
  "I did not re-read them" as leaving earlier findings unsettled
  unless the same sentence names findings.
  A bare "them" can be the PR description and the issue,
  so a CLEAN review that said so failed as `unsettled-prior-findings`
  on every round (measured on Morrison-Lab/qwx#7).
  A sentence such as "the earlier findings are listed above, and I did not re-check them"
  still fails closed.
