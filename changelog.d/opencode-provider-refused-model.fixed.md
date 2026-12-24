- `opencode-code-review.yml` skips a model whose provider refuses the conversation
  ("cannot preserve this message field across protocols"), as it skips a model
  the CLI no longer knows, so a run whose other models all reached the usage
  limit is waived instead of failed, and the waiver names the refused model (#2836).
