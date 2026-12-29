- New composite action `.github/actions/setup-r`.
  It installs R with `r-lib/actions/setup-r`.
  When the version service that action asks (`api.r-hub.io`) does not answer,
  it installs the same package from Posit's own list (#3169).
  It also gives R 300 seconds for each download instead of 60 (#3150).
