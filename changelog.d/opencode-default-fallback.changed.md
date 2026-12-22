- **A hung OpenCode review now retries on a second model in public repositories** ([#2642](https://github.com/Morrison-Lab/gha/issues/2642)).
  With `opencode-fallback-model` empty, the retry uses `opencode/nemotron-3-ultra-free`.
  A private repository keeps retrying `opencode-model`, so its diff does not go to a second provider unless the caller names one.
  This repository's own `opencode-review.yml` takes a `model` input, to try a model before relying on it.
