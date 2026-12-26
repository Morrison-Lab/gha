- `opencode-code-review.yml` stops an attempt when the OpenCode CLI uses more than 5,000 MB of memory, and tries again.
  The CLI had grown to 15 GB in two minutes, which shut the hosted runner down with no review (gha#2904).
