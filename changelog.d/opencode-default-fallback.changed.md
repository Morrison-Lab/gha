- **An OpenCode review that reaches a usage limit now switches models at once** ([#2642](https://github.com/Morrison-Lab/gha/issues/2642)).
  The CLI waits for the limit to reset and reports it only in its own log, so the review looked hung for up to 15 minutes and failed with no reason.
  The workflow now reads that log, stops the attempt, and retries on `opencode-fallback-model`, whose default is now `opencode-go/deepseek-v4.1-flash`.
  When no attempt works, the pull request comment gives the CLI's reason, and it names the model that ran last.
  This repository's own `opencode-review.yml` takes a `model` input, to try a model before relying on it.
