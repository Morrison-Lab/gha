- **`opencode-code-review.yml` has a `show-answers` input, off by default.**
  It lets the reviewer read the pull request comments that open with `Suggestions answered:`,
  so that it can check an answer instead of repeating a finding that was shown to be wrong.
  The prompt asks for a list of the findings dropped because of an answer,
  and the workflow links every answer the reviewer could read
  ([gha#3180](https://github.com/Morrison-Lab/gha/issues/3180)).
