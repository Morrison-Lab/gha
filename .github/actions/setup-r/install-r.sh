#!/usr/bin/env bash
# Install R from the Posit package at $R_URL, and set the job up as r-lib's
# setup-r does: the same packages, links, library folder, variables and
# repositories (gha#3169).
# Needs $R_URL and $R_VERSION from resolve_r.py.
set -euo pipefail

echo "The R version service does not answer; installing R $R_VERSION from $R_URL"
deb="$RUNNER_TEMP/$(basename "$R_URL")"
curl -fLSs --retry 5 --retry-connrefused -o "$deb" "$R_URL"
sudo apt-get update -y
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y \
  "$deb" qpdf devscripts ghostscript
for tool in R Rscript; do
  sudo ln -sf "/opt/R/$R_VERSION/bin/$tool" "/usr/local/bin/$tool"
done

codename=$(. /etc/os-release && echo "$VERSION_CODENAME")
rspm="${RSPM:-https://packagemanager.posit.co/cran/__linux__/$codename/latest}"
library="$RUNNER_TEMP/Library"
mkdir -p "$library"
{
  echo "R_LIBS_USER=$library"
  echo "TZ=UTC"
  echo "_R_CHECK_SYSTEM_CLOCK_=FALSE"
  echo "NOT_CRAN=${NOT_CRAN:-true}"
  echo "RSPM=$rspm"
  echo "RENV_CONFIG_REPOS_OVERRIDE=$rspm"
} >> "$GITHUB_ENV"

# The user agent tells the package manager which R asks,
# so that it sends compiled packages.
cat > "$HOME/.Rprofile" <<EOF
Sys.setenv("PKGCACHE_HTTP_VERSION" = "2")
options(
  repos = c(RSPM = "$rspm", CRAN = "${CRAN:-https://cran.rstudio.com}"),
  Ncpus = 1,
  HTTPUserAgent = sprintf(
    "R/%s R (%s) on GitHub Actions",
    getRversion(),
    paste(getRversion(), R.version\$platform, R.version\$arch, R.version\$os)
  )
)
EOF
