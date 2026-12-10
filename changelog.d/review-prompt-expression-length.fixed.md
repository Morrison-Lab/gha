- `claude-code-review`: the review no longer fails before it starts with "Exceeded max expression length 21000".
  The static review guidance moved out of the prompt template into `run-claude-review-attempt/review-guidance.txt`, which a step reads into an output, so the template stays under GitHub's limit (gha#2394).
