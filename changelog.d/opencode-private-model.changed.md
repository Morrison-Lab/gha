- **`opencode-code-review.yml`: private repositories now start on `opencode-go/deepseek-v4.1-flash`** (#2709).
  The old default, the free `opencode/big-pickle`, may be trained on what it is sent.
  Public repositories keep it, and a caller that sets `opencode-model` keeps its choice.
  Reviews of private repositories now need an OpenCode Go subscription and count against its limits from the first attempt.
  The only default fallback model that runs there is the same one, so they fail without the subscription or while its limit is used up,
  unless the caller sets `opencode-model` or `opencode-fallback-model`.
