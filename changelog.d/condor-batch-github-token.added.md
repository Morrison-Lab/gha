- **`condor-batch` takes a `github-token` input**, which the job's steps get as `GITHUB_PAT` (gha#2306).
  The cluster jobs of `r-cmd-check.yml`, `test-coverage.yml`, `pkgdown.yml`, `preview.yml`, and `quarto-publish.yml` pass `github.token`,
  so an R package install there no longer fails when the cluster has used up GitHub's 60 anonymous requests an hour.
