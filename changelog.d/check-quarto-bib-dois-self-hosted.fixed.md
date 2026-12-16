- **`check-quarto-manuscript`, `check-quarto-website`, and `check-quarto-book`
  no longer fail on a self-hosted runner at the bibliography DOI check.**
  They called `check-bibliography-dois` without `preinstalled-toolchain`,
  so `setup-r` ran `sudo apt-get update` on a runner with no passwordless sudo
  and stopped with "sudo: a password is required".
  The three now pass `preinstalled-toolchain` when `runner.environment` is
  `self-hosted`, as `quarto-publish` and `preview` do
  ([gha#2483](https://github.com/Morrison-Lab/gha/issues/2483)).
