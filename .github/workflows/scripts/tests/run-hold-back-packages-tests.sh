#!/usr/bin/env bash
# Tests for scripts/hold-back-packages.sh.
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../.." && pwd)"
script="$root/scripts/hold-back-packages.sh"
failed=0

# check <what> <input list> <expected list>
check() {
  local got
  got="$(R_PACKAGES="$2" bash "$script" 2>/dev/null)"
  if [ "$got" != "$3" ]; then
    printf 'FAIL: %s\n  expected: %q\n  got:      %q\n' "$1" "$3" "$got"
    failed=1
  fi
}

check "any::jsonlite is replaced" $'any::jsonlite\nany::rmarkdown' $'jsonlite@2.0.0\nany::rmarkdown'
check "a bare jsonlite is replaced" 'rmarkdown jsonlite' 'rmarkdown jsonlite@2.0.0'
check "cran::jsonlite is replaced" 'cran::jsonlite' 'jsonlite@2.0.0'
check "a pak parameter does not keep 2.1.0" 'any::jsonlite?source' 'jsonlite@2.0.0'
check "commas and spacing are kept" $'  any::jsonlite,  any::xml2\t' $'  jsonlite@2.0.0,  any::xml2\t'
check "comments are kept as written" $'any::jsonlite # any::jsonlite writes the widgets' $'jsonlite@2.0.0 # any::jsonlite writes the widgets'
check "a list without jsonlite gets the hold" 'any::rmarkdown' $'any::rmarkdown\njsonlite@2.0.0'
check "jsonlite named only in a comment is not a spec" $'any::rmarkdown # not jsonlite' $'any::rmarkdown # not jsonlite\njsonlite@2.0.0'
check "a package whose name holds jsonlite is not jsonlite" 'any::jsonliteProgressBar' $'any::jsonliteProgressBar\njsonlite@2.0.0'
check "a caller's version is kept" 'jsonlite@2.1.0' 'jsonlite@2.1.0'
check "a caller's any:: version is kept" 'any::jsonlite@2.1.0' 'any::jsonlite@2.1.0'
check "a caller's repository is kept" 'jeroen/jsonlite' 'jeroen/jsonlite'
check "a caller's repository at a ref is kept" 'github::jeroen/jsonlite@abc123' 'github::jeroen/jsonlite@abc123'
check "a caller's named source is kept" 'jsonlite=url::https://example.org/k.tar.gz' 'jsonlite=url::https://example.org/k.tar.gz'
check "a caller's archive is kept" 'url::https://example.org/jsonlite_2.1.0.tar.gz' 'url::https://example.org/jsonlite_2.1.0.tar.gz'
check "a caller's repository with a parameter is kept" 'jeroen/jsonlite?source' 'jeroen/jsonlite?source'
check "a repository whose name starts with jsonlite is not jsonlite" 'foo/jsonlite.utils' $'foo/jsonlite.utils\njsonlite@2.0.0'
check "the dependencies of a project called jsonlite are not jsonlite" 'deps::./jsonlite' $'deps::./jsonlite\njsonlite@2.0.0'
for source in standard installed bioc CRAN; do
  check "$source::jsonlite is replaced" "$source::jsonlite" 'jsonlite@2.0.0'
done
check "an empty list is left alone" '' ''
check "a comment-only list is left alone" '# renv installs these' '# renv installs these'

if [ "$failed" -ne 0 ]; then
  exit 1
fi
echo "hold-back-packages tests passed"
