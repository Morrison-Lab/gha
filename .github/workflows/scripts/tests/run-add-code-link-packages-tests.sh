#!/usr/bin/env bash
# Tests for scripts/add-code-link-packages.sh (gha#2372).
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../.." && pwd)"
script="$root/scripts/add-code-link-packages.sh"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

fail() { echo "FAIL: $*"; exit 1; }

run() { # run <project> <packages>
  PROJECT_PATH="$1" R_PACKAGES="$2" GITHUB_OUTPUT="" bash "$script" 2>/dev/null
}

# A project that sets code-link in its website profile.
site="$tmp/site"
mkdir -p "$site"
printf 'format:\n  html:\n    code-link: true\n' >"$site/_quarto-website.yml"

out="$(run "$site" $'any::knitr\nany::rmarkdown')"
[ "$out" = $'any::knitr\nany::rmarkdown\nany::downlit\nany::xml2' ] \
  || fail "packages not added: $out"

# The caller's text passes through unchanged; the packages are appended.
out="$(run "$site" 'any::knitr, any::rmarkdown')"
[ "$out" = $'any::knitr, any::rmarkdown\nany::downlit\nany::xml2' ] \
  || fail "comma list: $out"

# Comments are kept as written and never read as package names.
out="$(run "$site" $'any::knitr # downlit is not here\n# for xml2 pages\nany::rmarkdown')"
[ "$out" = $'any::knitr # downlit is not here\n# for xml2 pages\nany::rmarkdown\nany::downlit\nany::xml2' ] \
  || fail "comments: $out"

# Without code-link the text is returned byte for byte, comments included.
nolink="$tmp/nolink"
mkdir -p "$nolink"
printf 'format: html\n' >"$nolink/_quarto.yml"
out="$(run "$nolink" $'any::knitr # core\n# note')"
[ "$out" = $'any::knitr # core\n# note' ] || fail "text changed without code-link: $out"

# Spec forms whose name is not the last path segment.
out="$(run "$site" $'r-lib/downlit@feature/x\nxml2=url::https://e.org/xml2_1.3.6.tar.gz')"
[ "$out" = $'r-lib/downlit@feature/x\nxml2=url::https://e.org/xml2_1.3.6.tar.gz' ] \
  || fail "ref with slash or name= spec: $out"
out="$(run "$site" $'url::https://e.org/downlit_0.4.4.tar.gz\ngithub::r-lib/xml2@v1.3.6')"
[ "$out" = $'url::https://e.org/downlit_0.4.4.tar.gz\ngithub::r-lib/xml2@v1.3.6' ] \
  || fail "url tarball or github:: spec: $out"

out="$(run "$site" $'git::https://github.com/r-lib/xml2.git\nurl::https://github.com/r-lib/downlit/archive/refs/tags/v0.4.4.tar.gz')"
[ "$out" = $'git::https://github.com/r-lib/xml2.git\nurl::https://github.com/r-lib/downlit/archive/refs/tags/v0.4.4.tar.gz' ] \
  || fail "git:: or archive URL spec: $out"
out="$(run "$site" $'url::https://e.org/xml2_1.3.6.zip\nlocal::./vendor/downlit/')"
[ "$out" = $'url::https://e.org/xml2_1.3.6.zip\nlocal::./vendor/downlit/' ] \
  || fail "zip or local spec: $out"

out="$(run "$site" $'github::r-lib/downlit/sub@v1\nr-lib/xml2/pkg')"
[ "$out" = $'github::r-lib/downlit/sub@v1\nr-lib/xml2/pkg' ] \
  || fail "owner/repo/subdir spec: $out"

# Flow-style YAML and other capitalizations of true count.
flow="$tmp/flow"
mkdir -p "$flow"
printf 'format:\n  html: {toc: true, code-link: True}\n' >"$flow/_quarto.yml"
out="$(run "$flow" 'any::knitr')"
[ "$out" = $'any::knitr\nany::downlit\nany::xml2' ] || fail "flow style: $out"

# R Markdown front matter counts.
rmd="$tmp/rmd"
mkdir -p "$rmd"
printf -- '---\ncode-link: TRUE\n---\n' >"$rmd/a.Rmd"
out="$(run "$rmd" 'any::knitr')"
[ "$out" = $'any::knitr\nany::downlit\nany::xml2' ] || fail "Rmd: $out"

# A package the caller already names, in any spec form, is not added again.
out="$(run "$site" $'any::knitr\ndownlit@0.4.4\nr-lib/xml2')"
[ "$out" = $'any::knitr\ndownlit@0.4.4\nr-lib/xml2' ] || fail "duplicate added: $out"
out="$(run "$site" $'cran::xml2\nany::knitr')"
[ "$out" = $'cran::xml2\nany::knitr\nany::downlit' ] || fail "partial: $out"

# A name that only contains a target is not a match.
out="$(run "$site" 'any::xml2tools')"
[ "$out" = $'any::xml2tools\nany::downlit\nany::xml2' ] || fail "substring matched: $out"

# An empty list is left empty: the caller installs no R packages this way.
out="$(run "$site" '')"
[ -z "$out" ] || fail "empty list extended: $out"

# Page front matter counts too.
page="$tmp/page"
mkdir -p "$page/chapters"
printf -- '---\ntitle: x\ncode-link: true\n---\n' >"$page/chapters/a.qmd"
out="$(run "$page" 'any::knitr')"
[ "$out" = $'any::knitr\nany::downlit\nany::xml2' ] || fail "front matter: $out"

# code-link: false, a commented line, and build output do not count.
off="$tmp/off"
mkdir -p "$off/_site" "$off/_freeze"
printf 'format:\n  html:\n    code-link: false\n    # code-link: true\n' >"$off/_quarto.yml"
printf 'code-link: true\n' >"$off/_site/_quarto.yml"
printf 'code-link: true\n' >"$off/_freeze/x.qmd"
out="$(run "$off" 'any::knitr')"
[ "$out" = 'any::knitr' ] || fail "false positive: $out"

# Adding the packages is logged as a plain line, never as a workflow
# command: a caller's annotation gate fails on notice annotations too.
log="$(PROJECT_PATH="$site" R_PACKAGES='any::knitr' GITHUB_OUTPUT="" bash "$script" 2>&1 >/dev/null)"
printf '%s\n' "$log" | grep -qF 'any::downlit was added' || fail "no log line: $log"
if printf '%s\n' "$log" | grep -q '^::'; then fail "annotation emitted: $log"; fi

# A missing project path fails rather than reporting no code-link.
if run "$tmp/missing" 'any::knitr' >/dev/null; then fail "missing path passed"; fi

# The multi-line output reaches GITHUB_OUTPUT.
gho="$tmp/gho"
: >"$gho"
PROJECT_PATH="$site" R_PACKAGES='any::knitr' GITHUB_OUTPUT="$gho" bash "$script" >/dev/null 2>&1
delim="$(sed -n 's/^packages<<//p' "$gho")"
[ -n "$delim" ] || fail "no output written"
body="$(sed -n "/^packages<</,/^$delim\$/p" "$gho" | sed '1d;$d')"
[ "$body" = $'any::knitr\nany::downlit\nany::xml2' ] || fail "GITHUB_OUTPUT body: $body"

echo "add-code-link-packages tests passed"
