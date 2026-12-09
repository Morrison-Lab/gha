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
# through r-packages (renv, or no R at all) is left alone. The caller's text
# is passed through unchanged, comments included, and the two packages are
# appended on lines of their own, so every consumer of the list reads the
# caller's entries exactly as before.
#
# Environment:
#   PROJECT_PATH  Quarto project directory to search (default: .)
#   R_PACKAGES    the caller's r-packages input (newline, space or comma separated)
#   GITHUB_OUTPUT when set, `packages` is written there as a multi-line output
#
# Prints the resulting list on standard output.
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

# The caller's specs, one per line, with `#` comments (whole-line or
# trailing) and blanks dropped. Used only to read names; never emitted.
specs="$(printf '%s\n' "$packages" | sed 's/#.*$//' | tr ', \t' '\n\n\n' | sed '/^$/d')"

if [ -z "$specs" ]; then
  emit "$packages"
  exit 0
fi

if [ ! -d "$project" ]; then
  echo "::error::add-code-link-packages: project path '$project' is not a directory." >&2
  exit 1
fi

# A Quarto config, directory metadata file, or page front matter that sets
# code-link: true, in block style (`code-link: true`) or flow style
# (`{code-link: true}`), with any capitalization YAML reads as true.
# Build outputs and vendored trees are skipped.
#
# grep exits 1 when nothing matches, which is an answer, and 2 on an error
# with no match, which is not.
status=0
grep -rqiE \
  --include='_quarto*.yml' --include='_quarto*.yaml' \
  --include='_metadata.yml' --include='_metadata.yaml' \
  --include='*.qmd' --include='*.Rmd' --include='*.rmd' --include='*.md' \
  --exclude-dir=.git --exclude-dir=_site --exclude-dir=_freeze \
  --exclude-dir=.quarto --exclude-dir=renv --exclude-dir=node_modules \
  '(^|[{,])[[:space:]]*code-link:[[:space:]]*true([[:space:]]|[#,}]|$)' "$project" \
  || status=$?
case "$status" in
  0) ;;
  1)
    emit "$packages"
    exit 0
    ;;
  *)
    echo "::error::add-code-link-packages: searching '$project' for code-link failed (grep status $status)." >&2
    exit 1
    ;;
esac

# The bare package name of a pak spec:
# - `name=spec` names the package before the `=`;
# - otherwise drop a `type::` prefix, then an `@ref` (which may hold a
#   slash, so it goes before the repository prefix);
# - a GitHub `owner/repo[/subdir]` names `repo`;
# - a URL or a local path names its last segment, after dropping a GitHub
#   `/archive/...` tail;
# - then drop a `.git` suffix and an archive's `_version.ext` or `.ext`.
names="$(printf '%s\n' "$specs" | sed -E '
  /^[A-Za-z0-9.]+=/ { s/=.*$//; b; }
  s/^[A-Za-z]+:://
  /:\/\// ! {
    /^[^.\/~][^\/]*\// {
      s/@.*$//
      s#^[^/]*/##
      s#/.*$##
      b ext
    }
  }
  s/@.*$//
  s#/archive/.*$##
  s#/+$##
  s#^.*/##
  :ext
  s/\.git$//
  s/_[0-9][^_]*\.(tar\.gz|tgz|tar\.bz2|tar\.xz|zip)$//
  s/\.(tar\.gz|tgz|tar\.bz2|tar\.xz|zip)$//
')"

result="$packages"
for pkg in downlit xml2; do
  if ! printf '%s\n' "$names" | grep -qxF "$pkg"; then
    result="$(printf '%s\nany::%s' "$result" "$pkg")"
    echo "::notice::code-link is set, so any::$pkg was added to the r-packages list." >&2
  fi
done

emit "$result"
