#!/usr/bin/env bash
# Tests for check-package-path.sh: which paths it takes, and what it writes.
set -uo pipefail

script="$(cd "$(dirname "$0")/.." && pwd)/check-package-path.sh"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
mkdir -p "$work/r/pkg"
touch "$work/DESCRIPTION" "$work/r/pkg/DESCRIPTION"
failures=0

# expect <label> <wanted exit code> <wanted outputs> <path> <cluster> <image>
expect() {
  local out="$work/outputs" rc
  : > "$out"
  (cd "$work" && PKG_PATH="$4" CLUSTER="$5" IMAGE="$6" GITHUB_OUTPUT="$out" bash "$script") > /dev/null
  rc=$?
  if [ "$rc" = "$2" ] && [ "$(paste -sd' ' "$out")" = "$3" ]; then
    echo "ok - $1"
  else
    echo "::error::FAIL: $1 (exit $rc, wrote '$(paste -sd' ' "$out")')"
    failures=$((failures + 1))
  fi
}

root='package=. site=docs'
sub='package=r/pkg site=r/pkg/docs'
expect 'the repository root' 0 "$root" . false ''
expect 'an empty path is the root' 0 "$root" '' false ''
expect 'a folder' 0 "$sub" r/pkg false ''
expect 'a folder written another way' 0 "$sub" ./r/pkg/ false ''
expect 'a folder with no DESCRIPTION' 1 '' r false ''
expect 'a path that leaves the checkout' 1 '' r/../../x false ''
expect 'an absolute path' 1 '' "$work" false ''
expect 'a path with a shell character' 1 '' 'r/pkg; ls' false ''
expect 'a cluster build with an image' 0 "$root" . true rpkg-ci.sif
expect 'a cluster build with no image' 1 '' . true ''

echo "$failures failure(s)"
[ "$failures" -eq 0 ]
