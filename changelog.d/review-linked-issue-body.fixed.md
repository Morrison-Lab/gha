- `claude-code-review`: the reviewer now reads the body of each linked issue.
  Its instructions used `gh issue view --comments`, which prints only the comments outside a terminal,
  so an issue with no comments came back empty
  ([ai-config#7882](https://github.com/Morrison-Lab/ai-config/issues/7882)).
