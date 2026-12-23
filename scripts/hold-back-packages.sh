#!/usr/bin/env bash
# Hold back R packages whose newest CRAN version stops a Quarto render or puts
# warnings in its pages, in an r-packages list. Each hold is temporary: remove
# it from `holds` once CRAN has a fix, and remove this script and its two calls
# with the last one.
#
# - knitr 1.52: knitr 1.53's engine_output() ends in
#   structure(res, chunk_opts = options). For a Python chunk with
#   `echo: false` and nothing to print, such as one with `eval: false`,
#   reticulate hands it an empty list, `res` is NULL, and R 4.6 stops with
#   "attempt to set an attribute on NULL" (gha#2733).
# - jsonlite 2.0.0: jsonlite 2.1.0 warns "No method asJSON S3 class: formula"
#   in the page, once for each formula in a plotly figure, such as `x = ~a`
#   (gha#2737).
#
# For each held package `pkg`:
#
# - A `pkg` with no version, bare or with a source such as `any::` or `cran::`,
#   and with or without a pak parameter such as `?source`, becomes
#   `pkg@version`. It is replaced rather than added to, since pak refuses
#   `any::pkg` beside `pkg@version` as a conflict.
# - A list that does not name it gets `pkg@version` on a line of its own, since
#   another package would otherwise bring in the newest version.
# - A caller that already names a version, a repository or an archive keeps it.
#   `deps::<path>` installs what a project needs and not the project, so it
#   does not count as naming `pkg`, whatever the path is called.
#
# An empty list is left alone (renv, or no R at all).
#
# Environment:
#   R_PACKAGES  the caller's r-packages input (newline, space or comma separated)
#
# Prints the resulting list on standard output.
set -euo pipefail

holds='knitr@1.52 jsonlite@2.0.0'
packages="${R_PACKAGES:-}"

# The specs, one per line, without comments. Used only to read; never printed.
specs="$(printf '%s\n' "$packages" | sed 's/#.*$//' | tr ', \t' '\n\n\n' | sed '/^$/d')"

if [ -z "$specs" ]; then
  printf '%s\n' "$packages"
  exit 0
fi

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
names="$(sed '/^deps::/d' <<<"$specs" | bash "$here/r-package-names.sh")"
# A package from a repository that pak picks, at whatever version it has.
any_version='((any|cran|CRAN|bioc|standard|installed)::)?'

for hold in $holds; do
  pkg="${hold%@*}"
  if grep -qxF "$pkg" <<<"$names" && ! grep -qxE "$any_version$pkg([?].*)?" <<<"$specs"; then
    # The caller's own choice: knitr@1.51, yihui/knitr, knitr=url::..., and so on.
    continue
  fi
  echo "$pkg is held at ${hold#*@}; scripts/hold-back-packages.sh in Morrison-Lab/gha says why." >&2
  if ! grep -qxF "$pkg" <<<"$names"; then
    packages="$(printf '%s\n%s' "$packages" "$hold")"
    continue
  fi
  # Replace whole specs only, and nothing after a `#`.
  packages="$(printf '%s\n' "$packages" | awk -v unversioned="^$any_version$pkg([?].*)?\$" -v hold="$hold" '
    {
      comment = ""
      at = index($0, "#")
      text = $0
      if (at > 0) {
        text = substr($0, 1, at - 1)
        comment = substr($0, at)
      }
      out = ""
      while (match(text, /[^ ,\t]+/)) {
        spec = substr(text, RSTART, RLENGTH)
        if (spec ~ unversioned) spec = hold
        out = out substr(text, 1, RSTART - 1) spec
        text = substr(text, RSTART + RLENGTH)
      }
      print out text comment
    }
  ')"
done

printf '%s\n' "$packages"
