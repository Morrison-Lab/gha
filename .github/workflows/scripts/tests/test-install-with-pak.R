# check-one-function-per-file: allow-multiple
# Tests for scripts/install-with-pak.R (gha#3336). Run from the repository
# root with
# `Rscript .github/workflows/scripts/tests/test-install-with-pak.R`.
# A stand-in for pak prints the mirror and the packages it was given, and
# fails for the mirrors that BROKEN_MIRRORS names.

source(".github/workflows/scripts/tests/r-test-helpers.R")
script <- normalizePath("scripts/install-with-pak.R")
work <- tempfile("install-with-pak")
lib <- file.path(work, "lib")
dir.create(file.path(work, "pak", "R"), recursive = TRUE)
dir.create(lib)
writeLines(
  c("Package: pak", "Version: 99.0", "Title: Stand-In", "Description: Prints.", "License: GPL-3"),
  file.path(work, "pak", "DESCRIPTION")
)
writeLines("export(pkg_install)", file.path(work, "pak", "NAMESPACE"))
writeLines(
  c(
    "pkg_install <- function(pkg) {",
    "  mirror <- getOption('repos')[['CRAN']]",
    "  cat('asked', mirror, 'for', pkg, fill = 1000)",
    "  cat('other repositories:', setdiff(names(getOption('repos')), 'CRAN'), fill = 1000)",
    "  if (mirror %in% strsplit(Sys.getenv('BROKEN_MIRRORS'), ' ')[[1L]]) stop('dependency conflict')",
    "}"
  ),
  file.path(work, "pak", "R", "pak.R")
)
installed <- system2(
  file.path(R.home("bin"), "R"),
  c("CMD", "INSTALL", "-l", shQuote(lib), shQuote(file.path(work, "pak"))),
  stdout = FALSE, stderr = FALSE
)
check("the stand-in installs", installed, 0L)

cloud <- "https://cloud.r-project.org"
posit <- "https://packagemanager.posit.co/cran/latest"

# Run the script with `repos_code` as the runner's R profile.
run <- function(packages, repos_code, broken = character()) {
  profile <- tempfile("Rprofile")
  writeLines(repos_code, profile)
  output <- suppressWarnings(system2(
    file.path(R.home("bin"), "Rscript"), shQuote(script),
    stdout = TRUE, stderr = TRUE,
    env = c(
      paste0("R_PACKAGES=", shQuote(packages)),
      paste0("R_PROFILE_USER=", shQuote(profile)),
      paste0("BROKEN_MIRRORS=", shQuote(paste(broken, collapse = " "))),
      paste0("R_LIBS=", shQuote(lib))
    )
  ))
  status <- attr(output, "status")
  list(
    status = if (is.null(status)) 0L else status,
    asked = grep("^asked ", output, value = TRUE),
    others = grep("^other repositories:", output, value = TRUE)
  )
}
unset <- "options(repos = c(CRAN = '@CRAN@'))"

no_mirror <- run("httr, jsonlite@2.0.0\nany::knitr", unset)
check("no mirror set: status", no_mirror$status, 0L)
check(
  "no mirror set: cloud.r-project.org, with the list split",
  no_mirror$asked, paste("asked", cloud, "for httr jsonlite@2.0.0 any::knitr")
)
check(
  "no repository named CRAN: cloud.r-project.org",
  run("httr", "options(repos = 'https://example.org')")$asked,
  paste("asked", cloud, "for httr")
)

own <- run("httr", "options(repos = c(CRAN = 'https://example.org', EXTRA = 'https://extra.example'))")
check("the runner's own mirror is kept", own$asked, "asked https://example.org for httr")
check("its other repositories are kept", trimws(own$others), "other repositories: EXTRA")

second <- run("httr", unset, broken = cloud)
check("a failed install is tried from a second mirror", second$status, 0L)
check(
  "the two mirrors, in order",
  second$asked, paste("asked", c(cloud, posit), "for httr")
)
check(
  "the runner's own mirror fails: cloud.r-project.org is second",
  run("httr", "options(repos = c(CRAN = 'https://example.org'))", "https://example.org")$asked,
  paste("asked", c("https://example.org", cloud), "for httr")
)
check("both mirrors fail: the step fails", run("httr", unset, c(cloud, posit))$status, 1L)

empty <- run(" ", unset)
check("an empty list fails", empty$status, 1L)
check("an empty list asks pak for nothing", empty$asked, character())
