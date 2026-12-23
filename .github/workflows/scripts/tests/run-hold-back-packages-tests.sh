#!/usr/bin/env bash
# Tests for scripts/hold-back-packages.sh.
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../.." && pwd)"
script="$root/scripts/hold-back-packages.sh"
failed=0

# check <what> <input list> <expected list>
# The jsonlite hold is appended to every list that holds a package, so the
# knitr cases compare with it added.
check() {
  if [ -n "$3" ] && [[ "$3" != "#"* ]]; then
    check_exact "$1" "$2" "$3"$'\njsonlite@2.0.0'
  else
    check_exact "$1" "$2" "$3"
  fi
}

check_exact() {
  local got
  got="$(R_PACKAGES="$2" bash "$script" 2>/dev/null)"
  if [ "$got" != "$3" ]; then
    printf 'FAIL: %s\n  expected: %q\n  got:      %q\n' "$1" "$3" "$got"
    failed=1
  fi
}

check "any::knitr is replaced" $'any::knitr\nany::rmarkdown' $'knitr@1.52\nany::rmarkdown'
check "a bare knitr is replaced" 'rmarkdown knitr' 'rmarkdown knitr@1.52'
check "cran::knitr is replaced" 'cran::knitr' 'knitr@1.52'
check "a pak parameter does not keep 1.53" 'any::knitr?source' 'knitr@1.52'
check "commas and spacing are kept" $'  any::knitr,  any::xml2\t' $'  knitr@1.52,  any::xml2\t'
check "comments are kept as written" $'any::knitr # any::knitr runs the chunks' $'knitr@1.52 # any::knitr runs the chunks'
check "a list without knitr gets the hold" 'any::rmarkdown' $'any::rmarkdown\nknitr@1.52'
check "knitr named only in a comment is not a spec" $'any::rmarkdown # not knitr' $'any::rmarkdown # not knitr\nknitr@1.52'
check "a package whose name holds knitr is not knitr" 'any::knitrProgressBar' $'any::knitrProgressBar\nknitr@1.52'
check "a caller's version is kept" 'knitr@1.51' 'knitr@1.51'
check "a caller's any:: version is kept" 'any::knitr@1.51' 'any::knitr@1.51'
check "a caller's repository is kept" 'yihui/knitr' 'yihui/knitr'
check "a caller's repository at a ref is kept" 'github::yihui/knitr@abc123' 'github::yihui/knitr@abc123'
check "a caller's named source is kept" 'knitr=url::https://example.org/k.tar.gz' 'knitr=url::https://example.org/k.tar.gz'
check "a caller's archive is kept" 'url::https://example.org/knitr_1.53.tar.gz' 'url::https://example.org/knitr_1.53.tar.gz'
check "a caller's repository with a parameter is kept" 'yihui/knitr?source' 'yihui/knitr?source'
check "a repository whose name starts with knitr is not knitr" 'foo/knitr.utils' $'foo/knitr.utils\nknitr@1.52'
check "the dependencies of a project called knitr are not knitr" 'deps::./knitr' $'deps::./knitr\nknitr@1.52'
for source in standard installed bioc CRAN; do
  check "$source::knitr is replaced" "$source::knitr" 'knitr@1.52'
done
check "an empty list is left alone" '' ''
check "a comment-only list is left alone" '# renv installs these' '# renv installs these'

check_exact "both packages are replaced" $'any::knitr\nany::jsonlite' $'knitr@1.52\njsonlite@2.0.0'
check_exact "a caller's jsonlite is kept" $'any::knitr\njsonlite@2.1.0' $'knitr@1.52\njsonlite@2.1.0'

if [ "$failed" -ne 0 ]; then
  exit 1
fi
echo "hold-back-packages tests passed"
