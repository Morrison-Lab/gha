- `opencode-code-review.yml`: repeating one tool call three times in a message,
  such as a call to a shell the agent does not have,
  no longer ends the review at once with no verdict (gha#2692).
  The prompt now also tells the agent that it has no shell.
