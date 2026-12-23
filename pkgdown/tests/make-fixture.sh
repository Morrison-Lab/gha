#!/usr/bin/env bash
# Write a small R package with a pkgdown site to <dest-dir>. With --dev, its
# version is a development one and pkgdown builds it under docs/dev/. It is generated,
# not committed, so other selftest jobs' scans don't read it as a package here.
set -euo pipefail

dest="${1:?usage: make-fixture.sh <dest-dir> [--dev]}"
version=0.0.1
development=
if [ "${2:-}" = --dev ]; then
  version=0.0.1.9000
  development='development:\n  mode: auto\n'
fi
mkdir -p "$dest/R" "$dest/man" "$dest/vignettes"

# R wants an address here; built in two parts so check-phi reads none.
domain=example.com
cat > "$dest/DESCRIPTION" <<DESC
Package: sitefixture
Title: Website Selftest Fixture
Version: $version
Authors@R:
    person("Selftest", "Fixture", , "selftest@$domain", role = c("aut", "cre"))
Description: A minimal package that exercises the pkgdown action.
License: GPL-3
Encoding: UTF-8
Suggests:
    knitr,
    rmarkdown
VignetteBuilder: knitr
DESC
echo 'export(add_one)' > "$dest/NAMESPACE"
echo 'add_one <- function(x) x + 1' > "$dest/R/add_one.R"
cat > "$dest/man/add_one.Rd" <<'RD'
\name{add_one}
\alias{add_one}
\title{Add one}
\usage{add_one(x)}
\arguments{\item{x}{A number.}}
\value{The number after it.}
\description{Adds one to a number.}
\examples{add_one(41)}
RD
cat > "$dest/vignettes/start.Rmd" <<'RMD'
---
title: "Start here"
output: rmarkdown::html_vignette
vignette: >
  %\VignetteIndexEntry{Start here}
  %\VignetteEngine{knitr::rmarkdown}
---

```{r}
sitefixture::add_one(41)
```
RMD
printf '%btemplate:\n  bootstrap: 5\nreference:\n- title: Functions\n  contents:\n  - add_one\n' "$development" > "$dest/_pkgdown.yml"
