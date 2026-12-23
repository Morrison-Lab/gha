#!/usr/bin/env bash
# Hold knitr at 1.52 in an r-packages list, because knitr 1.53 (on CRAN since
# 2026-12-23) stops every render that reaches a hidden Python chunk with no
# output (gha#2733).
#
# knitr 1.53's engine_output() ends in structure(res, chunk_opts = options).
# For a chunk with `echo: false` and nothing to print, such as one with
# `eval: false`, reticulate hands it an empty list, `res` is NULL, and R 4.6
# stops with "attempt to set an attribute on NULL". The notes sites use such
# chunks for the print version of every interactive figure.
#
# Remove this script and its two calls once CRAN has a fixed knitr.
#
# - A bare `knitr`, `any::knitr` or `cran::knitr`, with or without a pak
#   parameter such as `?source`, becomes `knitr@1.52`. It is
#   replaced rather than added to, since pak refuses `any::knitr` beside
#   `knitr@1.52` as a conflict.
# - A list that names no knitr gets `knitr@1.52` on a line of its own, since
#   rmarkdown would otherwise bring in 1.53.
# - A caller that already names a version or a repository keeps it.
# - An empty list is left alone (renv, or no R at all).
#
# Environment:
#   R_PACKAGES  the caller's r-packages input (newline, space or comma separated)
#
# Prints the resulting list on standard output.
set -euo pipefail

hold='knitr@1.52'
packages="${R_PACKAGES:-}"

# The specs, one per line, without comments. Used only to read; never printed.
specs="$(printf '%s\n' "$packages" | sed 's/#.*$//' | tr ', \t' '\n\n\n' | sed '/^$/d')"

if [ -z "$specs" ]; then
  printf '%s\n' "$packages"
  exit 0
fi

# A caller's own choice: knitr@1.51, yihui/knitr, knitr=url::..., and so on.
if grep -qE '(^|/|::)knitr[@=]|/knitr([@/.]|$)' <<<"$specs"; then
  printf '%s\n' "$packages"
  exit 0
fi

echo "knitr is held at 1.52, because 1.53 stops on hidden Python chunks with no output." >&2

if ! grep -qxE '((any|cran)::)?knitr([?].*)?' <<<"$specs"; then
  printf '%s\n%s\n' "$packages" "$hold"
  exit 0
fi

# Replace whole specs only, and nothing after a `#`.
printf '%s\n' "$packages" | awk -v hold="$hold" '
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
      if (spec ~ /^((any|cran)::)?knitr([?].*)?$/) spec = hold
      out = out substr(text, 1, RSTART - 1) spec
      text = substr(text, RSTART + RLENGTH)
    }
    print out text comment
  }
'
