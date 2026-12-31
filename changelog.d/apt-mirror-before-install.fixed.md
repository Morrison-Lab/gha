- **A slow Ubuntu mirror no longer stalls the `apt-packages` install.**
  `quarto-publish` chose a fast mirror only after it had installed `apt-packages`,
  so [one publish spent 38 minutes on a download that took 4 seconds in the next attempt](https://github.com/Morrison-Lab/gha/issues/3322) and reached its time limit.
  It now chooses the mirror first, as do `install-packages`, `setup-jags`, `check-pdf-margins`, `check-source-overlap`, and `check-answer-space`.
- `altdoc-multiversion-docs`, `gemini`, `r-cmd-check`, `small-model-agent`, and `update-snapshots` install `apt-packages` through the `install-packages` action, so they choose a mirror too.
  On a runner without passwordless sudo, the first four now continue with a warning that names the missing packages, instead of failing at `sudo`.
