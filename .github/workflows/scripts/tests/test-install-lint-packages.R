# check-one-function-per-file: allow-multiple
# Tests for scripts/install-lint-packages.R (gha#2721). Run from the
# repository root with
# `Rscript .github/workflows/scripts/tests/test-install-lint-packages.R`.
# The installs use tiny source packages in a local repository.

script <- normalizePath("scripts/install-lint-packages.R")
source(script)

stopifnot(
  identical(requested_packages(""), c("gh", "lintr")),
  identical(
    requested_packages("any::cyclocomp, lintr\nbox"),
    c("gh", "lintr", "cyclocomp", "box")
  )
)

rspm <- "https://packagemanager.posit.co/cran/__linux__/resolute/latest"
stopifnot(
  # setup-r's binaries win over the repositories it also configures.
  identical(choose_repos(rspm, c(RSPM = rspm, CRAN = cran)), c(CRAN = rspm)),
  # A runner's own mirror is kept.
  identical(choose_repos("", c(CRAN = "https://m.example")), c(CRAN = "https://m.example")),
  # R's placeholder, or nothing, is no repository.
  identical(choose_repos("", c(CRAN = "@CRAN@"), rspm), c(CRAN = rspm)),
  identical(choose_repos("", NULL, rspm), c(CRAN = rspm)),
  identical(choose_repos("", c(CRAN = "@CRAN@"), NULL), c(CRAN = cran))
)

os_release <- tempfile()
writeLines(c("NAME=\"Ubuntu\"", "VERSION_CODENAME=\"resolute\""), os_release)
linux <- Sys.info()[["sysname"]] == "Linux"
stopifnot(
  identical(posit_binaries(os_release), if (linux) rspm),
  is.null(posit_binaries(tempfile()))
)
writeLines("NAME=\"Arch Linux\"", os_release)
stopifnot(is.null(posit_binaries(os_release)))

# A local repository: gh and lintr install, `ghafails` never does, and
# `ghaflaky` fails the first time.
work <- tempfile("install-lint-")
contrib <- file.path(work, "repo", "src", "contrib")
dir.create(contrib, recursive = TRUE)
flag <- file.path(work, "tried")

add_package <- function(name, configure = NULL, imports = NULL) {
  dir <- file.path(work, name)
  unlink(dir, recursive = TRUE)
  dir.create(dir)
  writeLines(c(
    paste("Package:", name), "Version: 99.0", "Title: Fixture", "License: MIT",
    if (!is.null(imports)) paste("Imports:", imports)
  ), file.path(dir, "DESCRIPTION"))
  writeLines("", file.path(dir, "NAMESPACE"))
  if (!is.null(configure)) {
    writeLines(c("#!/bin/sh", configure), file.path(dir, "configure"))
    Sys.chmod(file.path(dir, "configure"), "755")
  }
  old_dir <- setwd(work)
  on.exit(setwd(old_dir))
  tar(file.path(contrib, paste0(name, "_99.0.tar.gz")), name, "gzip", tar = "tar")
}
# Replace a package in the repository with its binary, as Posit serves it.
make_binary <- function(name) {
  build_lib <- file.path(work, "build-lib")
  dir.create(build_lib, showWarnings = FALSE)
  old_dir <- setwd(build_lib)
  on.exit(setwd(old_dir))
  tarball <- file.path(contrib, paste0(name, "_99.0.tar.gz"))
  status <- system2(
    file.path(R.home("bin"), "R"),
    c("CMD", "INSTALL", "--build", "-l", shQuote(build_lib), shQuote(tarball)),
    stdout = FALSE, stderr = FALSE, env = paste0("R_LIBS=", shQuote(build_lib))
  )
  binary <- Sys.glob(paste0(name, "_99.0_R_*.tar.gz"))
  stopifnot(status == 0, file.copy(binary, tarball, overwrite = TRUE))
}
add_package("gh")
add_package("lintr")
add_package("ghafails", "exit 1")
add_package("ghaflaky", sprintf("[ -e '%s' ] || { touch '%s'; exit 1; }", flag, flag))
tools::write_PACKAGES(contrib, type = "source")

run <- function(extra, lib, args = character()) {
  dir.create(lib, showWarnings = FALSE)
  output <- suppressWarnings(system2(
    file.path(R.home("bin"), "Rscript"), c(shQuote(script), args),
    stdout = TRUE, stderr = TRUE,
    env = c(
      paste0("EXTRA_PACKAGES=", shQuote(extra)), paste0("R_LIBS=", shQuote(lib)),
      # Hide a real gh or lintr that this machine has.
      "R_LIBS_USER=/nonexistent", "R_LIBS_SITE=/nonexistent",
      paste0("RSPM=", shQuote(paste0("file://", file.path(work, "repo"))))
    )
  ))
  list(status = attr(output, "status") %||% 0L, output = output)
}
`%||%` <- function(x, y) if (is.null(x)) y else x
says <- function(result, text) any(grepl(text, result$output, fixed = TRUE))

lib <- file.path(work, "lib")
first <- run("", lib, "--all")
stopifnot(first$status == 0, all(dir.exists(file.path(lib, c("gh", "lintr")))))

again <- run("", lib)
stopifnot(again$status == 0, says(again, "Already installed: gh, lintr"))
all_again <- run("", lib, "--all")
stopifnot(all_again$status == 0, says(all_again, "DONE (lintr)"))

flaky <- run("ghaflaky", lib)
stopifnot(
  flaky$status == 0, says(flaky, "Trying again: ghaflaky"),
  dir.exists(file.path(lib, "ghaflaky"))
)

broken <- run("any::ghafails", lib)
stopifnot(
  broken$status == 0, says(broken, "::warning::could not install ghafails;")
)
broken_all <- run("any::ghafails", lib, "--all")
stopifnot(
  broken_all$status == 1,
  says(broken_all, "::error::could not install ghafails;")
)

# An extra package without one it imports: a warning, and with `--all` an error.
add_package("ghaneed")
make_binary("ghaneed")
add_package("ghaextra", imports = "ghaneed")
make_binary("ghaextra")
add_package("ghaneed", "exit 1")
tools::write_PACKAGES(contrib, type = "source")
no_need <- run("ghaextra", lib)
no_need_all <- run("ghaextra", lib, "--all")
stopifnot(
  dir.exists(file.path(lib, "ghaextra")),
  no_need$status == 0, says(no_need, "::warning::could not install ghaneed;"),
  no_need_all$status == 1, says(no_need_all, "::error::could not install ghaneed;")
)

# Without gh or lintr no lint can run.
add_package("lintr", "exit 1")
tools::write_PACKAGES(contrib, type = "source")
no_lintr <- run("", file.path(work, "lib2"))
stopifnot(
  no_lintr$status == 1, says(no_lintr, "::error::could not install lintr;"),
  dir.exists(file.path(work, "lib2", "gh"))
)

# A binary lintr installs even when a package it imports does not, so that
# package is tried again, and the script fails without it (gha#3217).
add_package("ghadep")
make_binary("ghadep")
add_package("lintr", imports = "ghadep")
make_binary("lintr")
dep_flag <- file.path(work, "tried-dep")
add_package("ghadep", sprintf("[ -e '%s' ] || { touch '%s'; exit 1; }", dep_flag, dep_flag))
tools::write_PACKAGES(contrib, type = "source")
flaky_dep <- run("", file.path(work, "lib3"))
stopifnot(
  flaky_dep$status == 0, says(flaky_dep, "Trying again: ghadep"),
  dir.exists(file.path(work, "lib3", "ghadep"))
)

add_package("ghadep", "exit 1")
tools::write_PACKAGES(contrib, type = "source")
no_dep <- run("", file.path(work, "lib4"))
stopifnot(
  no_dep$status == 1, says(no_dep, "::error::could not install ghadep;"),
  dir.exists(file.path(work, "lib4", "lintr"))
)

unlink(work, recursive = TRUE)
cat("install-lint-packages.R: all tests passed\n")
