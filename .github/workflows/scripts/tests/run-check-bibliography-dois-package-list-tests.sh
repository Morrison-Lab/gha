#!/usr/bin/env bash
# The preinstalled-toolchain step of check-bibliography-dois installs the same
# R packages as the setup-r-dependencies step; nothing else keeps the two
# lists in step (gha#1208).
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../.." && pwd)"
action="$root/check-bibliography-dois/action.yml"

from_setup=$(grep -oE 'any::[A-Za-z0-9.]+' "$action" | sed 's/^any:://' | sort)
from_pak=$(sed -n 's/^ *R_PACKAGES: //p' "$action" | tr ' ' '\n' | sort)

if [ -z "$from_setup" ] || [ -z "$from_pak" ]; then
  echo "::error::could not read a package list from $action" >&2
  exit 1
fi
if [ "$from_setup" != "$from_pak" ]; then
  echo "::error::package lists differ: setup-r-dependencies has [$from_setup], pak has [$from_pak]" >&2
  exit 1
fi
# The site builds share the library, so the same versions are held (gha#2807).
if ! grep -q 'R_PACKAGES="$(bash .*/scripts/hold-back-packages.sh")"' "$action"; then
  echo "::error::the pak step of $action does not run hold-back-packages.sh" >&2
  exit 1
fi
echo "Both steps install: $(echo "$from_pak" | tr '\n' ' ')"
