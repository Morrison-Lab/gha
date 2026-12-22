- `claude-code-review.yml`: several review runs of one pull request now wait in
  the reviewer stash group (`queue: max`) instead of cancelling each other, so a
  newer run keeps its review and an older run still restores its reviewers
  (#2179).
