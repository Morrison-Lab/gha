- **`install-jags` input on `altdoc-multiversion-docs.yml`**, defaulting to `false`.
  When `true`, the build job installs JAGS 5 through the internal `setup-jags`
  action before installing R dependencies, as `lint-changed-lines.yml` does.
  `serocalculator`'s docs build could not install `rjags` 5 against
  Ubuntu's apt `jags` 4.x.
- **`setup-jags` installs `curl` on Linux**, so it also works in containers
  without it, such as `rocker/tidyverse` (serocalculator's spellcheck job).
