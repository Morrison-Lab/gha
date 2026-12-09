#!/usr/bin/env bash
# Add the R packages that Quarto's `code-link: true` needs (downlit and xml2)
# to an r-packages list, when the project sets code-link and the list does not
# already name them (gha#2372).
#
# Without them every knitr render prints "The downlit and xml2 packages are
# required for code linking", and since renders fail on warnings (gha#2352)
# that fails the build. `code-link: true` comes from the qwt template, so the
# fix belongs here rather than in each caller.
#
# Only a non-empty list is extended: a caller that installs no R packages
# through r-packages (renv, or no R at all) is left alone.
#
# Environment:
#   PROJECT_PATH  Quarto project directory to search (default: .)
#   R_PACKAGES    the caller's r-packages input (newline, space or comma separated)
#   GITHUB_OUTPUT when set, `packages` is written there as a multi-line output
#
# Prints the resulting list, one package per line, on standard output.
set -euo pipefail

project="${PROJECT_PATH:-.}"
packages="${R_PACKAGES:-}"

emit() {
  local list="$1"
  printf '%s\n' "$list"
  if [ -n "${GITHUB_OUTPUT:-}" ]; then
    local delim
    delim="EOF_$(od -An -N8 -tx1 /dev/urandom | tr -d ' \n')"
    {
      printf 'packages<<%s\n' "$delim"
      printf '%s\n' "$list"
      printf '%s\n' "$delim"
    } >>"$GITHUB_OUTPUT"
  fi
}

# Normalize the list to one package per line, dropping blanks.
normalized="$(printf '%s\n' "$packages" | tr ', \t' '\n\n\n' | sed '/^$/d')"

if [ -z "$normalized" ]; then
  emit ""
  exit 0
fi

if [ ! -d "$project" ]; then
  echo "::error::add-code-link-packages: project path '$project' is not a directory." >&2
  exit 1
fi

# A Quarto config, directory metadata file, or page front matter that sets
# code-link: true. Build outputs and vendored trees are skipped.
#
# grep exits 1 when nothing matches, which is an answer, and 2 on an error
# with no match, which is not.
status=0
grep -rqE \
  --include='_quarto*.yml' --include='_quarto*.yaml' \
  --include='_metadata.yml' --include='_metadata.yaml' --include='*.qmd' \
  --exclude-dir=.git --exclude-dir=_site --exclude-dir=_freeze \
  --exclude-dir=.quarto --exclude-dir=renv --exclude-dir=node_modules \
  '^[[:space:]]*code-link:[[:space:]]*true([[:space:]]|#|$)' "$project" \
  || status=$?
case "$status" in
  0) ;;
  1)
    emit "$normalized"
    exit 0
    ;;
  *)
    echo "::error::add-code-link-packages: searching '$project' for code-link failed (grep status $status)." >&2
    exit 1
    ;;
esac

# The bare package name of a pak spec: drop a `type::` prefix, an
# `owner/` repository prefix, and an `@version` or `=version` suffix.
names="$(printf '%s\n' "$normalized" | sed -E 's/^[A-Za-z]+:://; s#^.*/##; s/[@=].*$//')"

result="$normalized"
for pkg in downlit xml2; do
  if ! printf '%s\n' "$names" | grep -qxF "$pkg"; then
    result="$(printf '%s\nany::%s' "$result" "$pkg")"
    echo "::notice::code-link is set, so any::$pkg was added to the R packages." >&2
  fi
done

emit "$result"
