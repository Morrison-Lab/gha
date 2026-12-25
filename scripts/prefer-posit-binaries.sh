#!/usr/bin/env bash
# Make Posit Public Package Manager, which serves compiled Linux packages, R's
# only repository, in a project with its own .Rprofile too (gha#1174, gha#2863).
#
# setup-r writes ~/.Rprofile with that repository and the user agent that asks
# it for binaries. R reads only one user profile, and a .Rprofile in the working
# directory replaces the one in $HOME. The itds and acc sites have
# such a file, so R fell back to CRAN and compiled every package.
# R reads the site profile that $R_PROFILE names first, whatever the project
# holds, so this puts the same settings there. A profile R would have read as
# its site profile still runs, before them.
#
# Reads RSPM (setup-r exports it), HOME, RUNNER_TEMP and GITHUB_ENV.
set -euo pipefail

if [ -z "${RSPM:-}" ]; then
  echo "RSPM is unset, so R keeps its default repositories."
  exit 0
fi

user_profile="$HOME/.Rprofile"
site_profile="$RUNNER_TEMP/gha-site.Rprofile"
previous_profile="${R_PROFILE:-$(R RHOME)/etc/Rprofile.site}"
# R expands a leading tilde in R_PROFILE; `[ -f ]` does not.
previous_profile="${previous_profile/#\~/$HOME}"

printf '%s\n' 'options(repos = c(CRAN = Sys.getenv("RSPM")))' >> "$user_profile"
# A second call in one job finds this script's own file as the previous profile,
# so build the new one beside it rather than truncate it while it is read.
new_profile="$(mktemp "$RUNNER_TEMP/gha-site.XXXXXX")"
{
  if [ -f "$previous_profile" ]; then
    cat "$previous_profile"
    echo
  fi
  cat "$user_profile"
} > "$new_profile"
mv "$new_profile" "$site_profile"
echo "R_PROFILE=$site_profile" >> "$GITHUB_ENV"
echo "R takes packages from $RSPM."
