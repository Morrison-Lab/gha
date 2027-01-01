- The review workflows and the `claude-code-review.yml` and `antigravity-code-review.yml` examples
  split the `--ref` flag with `read -ra` instead of an unquoted expansion.
  shellcheck flagged that expansion (SC2206) in a repository that copied an example (gha#3369).
