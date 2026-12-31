# Notes: `.github/actions/setup-r`

## Design

- `.github/actions/setup-r/` installs R for every job that needs it.
  It wraps `r-lib/actions/setup-r`.
- That action asks `api.r-hub.io` which package to download, for a pinned version too.
  It stops the job when the service does not answer (gha#3169).
- `resolve_r.py` asks the service first.
  When it gets no answer in three tries, it reads Posit's list of R versions
  and prints the address of the same package.
- `install-r.sh` installs that package and sets the job up as `setup-r` does.
  When the pinned `setup-r` changes what it exports or writes to `~/.Rprofile`, change this script too.
- The lookup runs before `setup-r` rather than after a failed one,
  because a failed step leaves an error annotation that fails the caller's annotation gate.
- On Linux it runs `scripts/pick-apt-mirror.sh` first, because both routes install system packages (gha#3322).
  A caller's own mirror step before this action is not needed.
- Only Linux has the second source.
  macOS and Windows runners go straight to `setup-r`.
- The last step raises R's limit for one download from 60 to 300 seconds (gha#3150).
  A caller that sets `R_DEFAULT_INTERNET_TIMEOUT` keeps its own value.
- A selftest job sets `SETUP_R_LOOKUP_URL` to a port where nothing listens and installs R for real.
