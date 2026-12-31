- `opencode-code-review.yml` runs the OpenCode CLI with `npm_config_offline: 'true'`.
  The CLI no longer downloads a plugin package that reviews do not use, each time it starts (gha#3318).
  If npm's cache on a runner already holds that package, the CLI still installs it from there.
  In local tests with CLI 1.18.21, one of 7 runs with the download grew to 13.6 GB and was killed.
  All 6 runs without it stayed under 600 MB.
