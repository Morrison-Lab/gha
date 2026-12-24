- **`opencode-code-review.yml`: the default free fallback model is now `opencode-go/iceman-contributor-free`** (#2810).
  OpenCode dropped the previous one, `opencode-go/subq-savant-1.4-free`, so reviews had no free model to move to once the other limits were used up.
  The new model's provider trains on requests, so the workflow runs it only in public repositories, as it did the old one.
