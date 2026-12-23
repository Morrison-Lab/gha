- **`opencode-code-review.yml`: `opencode-fallback-model` now takes a list of models, tried in order** (#2699).
  When the free limit and the weekly OpenCode Go limit were both used up, every review failed and turned the caller's annotation gate red.
  The default now ends with `opencode-go/subq-savant-1.4-free`, a free model that does not count against the Go limits.
  Its provider does not train on requests, but it keeps them and may review them to detect misuse.
  A private repository that should not send its content there sets `opencode-fallback-model: opencode-go/deepseek-v4.1-flash`.
  When every model is at its limit, the failure comment names each one with the reason the CLI gave.
