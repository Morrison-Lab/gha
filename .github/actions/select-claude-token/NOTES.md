# Notes: `.github/actions/select-claude-token`

## Design

- `.github/actions/select-claude-token/` -- wraps
  `scripts/select-claude-token.sh`, which picks the first usable Claude OAuth
  token from an ordered list (gha#2297).
  `claude-code-review.yml` and `claude.yml` call it before any model call,
  with `CLAUDE_CODE_OAUTH_TOKEN` (which may hold several tokens, one per line)
  followed by the optional `CLAUDE_CODE_OAUTH_TOKEN_2` to `_5`.
  Two rules constrain any change to it.
  **It must not be able to block a run that would have worked without it.**
  One candidate is returned with no probe, and when no candidate answers, the
  first is returned, so the worst case is the behavior from before it existed.
  **It reads `api_error_status`, not `.is_error // ...`.**
  jq's `//` treats `false` as empty, so that form read every successful probe
  as missing (caught by the suite's first run, the gha#511 trap again).
  The probe runs the Claude Code CLI itself, in an empty home directory, so it
  reads no settings and cannot collide on a shared runner home (gha#1704).
