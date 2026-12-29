- Every gha job that installs R now uses `.github/actions/setup-r` in place of `r-lib/actions/setup-r`.
  It installs R from a second source when `api.r-hub.io` does not answer (#3169).
