- `opencode-code-review.yml` leaves the lines of generated files out of a diff that is over its size limit,
  so a pull request with a large generated file can get a clean verdict.
  Only marks in the base branch's `.gitattributes` count
  ([#3100](https://github.com/Morrison-Lab/gha/issues/3100)).
