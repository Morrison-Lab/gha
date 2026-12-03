- **`claude-code-review` and `claude` now fall back across several Claude OAuth tokens** (#2297).
  `CLAUDE_CODE_OAUTH_TOKEN` may hold several tokens, one per line, in priority order,
  and the optional `CLAUDE_CODE_OAUTH_TOKEN_2` to `CLAUDE_CODE_OAUTH_TOKEN_5` secrets add more after them.
  A new `select-claude-token` composite action probes each token in order with a one-word Haiku request
  through the Claude Code CLI,
  and the run uses the first that answers,
  so a token at its usage limit no longer stops every review until someone swaps the secret by hand.
  With one token it probes nothing, and it never fails a job:
  when no token answers, it uses the first, as before.
