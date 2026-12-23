- `opencode-code-review.yml`: a review no longer ends without a verdict when the agent
  repeats one tool call three times, such as a call to a shell it does not have (gha#2692).
  The prompt now also tells the agent that it has no shell.
