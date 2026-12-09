- **`install-jags` input on `lint-changed-lines.yml`**, defaulting to `false`.
  When `true`, the lint job builds JAGS 5 from source (through a new internal
  `setup-jags` action with pinned SHA-256 checksums) before installing R
  dependencies.
  `rjags` 5 and later need JAGS 5 while Ubuntu's apt `jags` is 4.x, so
  packages that depend on `rjags`, such as `serodynamics` and
  `serocalculator`, could not install their dependencies in the lint job
  ([gha#2364](https://github.com/Morrison-Lab/gha/issues/2364)).
