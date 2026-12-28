- `claude-code-review.yml` gains a `structured-verdict` input (default `true`; it was `false` until 2026-12-27).
  When it is on, the reviewer also returns its verdict as JSON checked against a schema,
  through the Claude Code CLI's `--json-schema`,
  and that JSON is appended to the posted review as its last review-data payload.
  The verdict classifier then reads a checked value instead of one scraped from prose (gha#2494).
  The JSON can only tighten the verdict:
  a structured `CLEAN` is not appended when the prose does not classify clean.
