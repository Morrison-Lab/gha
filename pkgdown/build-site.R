#!/usr/bin/env Rscript
# Build a package's pkgdown site into its docs/ directory, with the
# .nojekyll and CNAME files GitHub Pages needs.
#
# Usage: Rscript build-site.R <package-dir>
# The package is already installed, so pkgdown neither installs it again nor
# starts a second R process, as in r-lib/actions' pkgdown.yaml example.

pkgdown::build_site_github_pages(
  commandArgs(TRUE)[[1]],
  new_process = FALSE,
  install = FALSE
)
