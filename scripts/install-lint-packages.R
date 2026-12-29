# check-one-function-per-file: allow-multiple
# Install the R packages a lint action needs, and fail when one is missing
# (gha#2721). lint-changed-files and lint-changed-lines run it as
#
#   bash scripts/with-r-install-lock.sh Rscript scripts/install-lint-packages.R [--all]
#
# It installs gh, lintr, and the packages in EXTRA_PACKAGES (separated by
# spaces or commas) that are not installed yet; `--all` installs them all.
# It fails when gh or lintr is missing at the end, or cannot load because a
# package it imports is missing, and with `--all` when that is so of any
# package. Without `--all` another missing package is a warning, because
# EXTRA_PACKAGES may name one that CRAN lacks (`github::owner/repo`).
#
# install.packages() only warns about a package it could not install, so the
# step stayed green and the lint failed later on the missing package.

cran <- "https://cloud.r-project.org"

requested_packages <- function(extra) {
  extra <- strsplit(extra, "[[:space:],]+")[[1]]
  unique(c("gh", "lintr", sub("^.*::", "", extra[nzchar(extra)])))
}

# Posit's binaries for this Linux release, which need no system headers
# (curl, openssl, xml2), or NULL.
posit_binaries <- function(os_release = "/etc/os-release") {
  if (Sys.info()[["sysname"]] != "Linux" || !file.exists(os_release)) {
    return(NULL)
  }
  release <- grep("^VERSION_CODENAME=", readLines(os_release), value = TRUE)
  codename <- gsub("^VERSION_CODENAME=|[\"']", "", release)
  if (length(codename) != 1 || !nzchar(codename)) {
    return(NULL)
  }
  sprintf("https://packagemanager.posit.co/cran/__linux__/%s/latest", codename)
}

# The one repository to install from: what setup-r put in RSPM, else the
# repositories R is configured with, else Posit's binaries, else CRAN.
# RSPM is used alone, because install.packages() takes the newest version
# among several repositories, which is often CRAN's source package.
choose_repos <- function(rspm, configured, posit = posit_binaries()) {
  if (nzchar(rspm)) {
    return(c(CRAN = rspm))
  }
  if (length(configured) > 0 && !"@CRAN@" %in% configured) {
    return(configured)
  }
  c(CRAN = if (is.null(posit)) cran else posit)
}

# The packages in `pkgs`, and those they need to load, that are not installed.
# R installs a binary package even when a package it imports could not be
# downloaded, so `pkgs` alone can all be there and still not load (gha#3217).
missing_packages <- function(pkgs) {
  installed <- installed.packages(noCache = TRUE)
  needed <- tools::package_dependencies(
    pkgs, db = installed, which = c("Depends", "Imports"), recursive = TRUE
  )
  setdiff(c(pkgs, unlist(needed)), rownames(installed))
}

# Say which packages are missing. Returns the exit status.
report_missing <- function(missing, required) {
  fatal <- any(missing %in% required)
  cat("::", if (fatal) "error" else "warning", "::could not install ",
      toString(missing), "; the messages above say why\n", sep = "")
  as.integer(fatal)
}

main <- function(args) {
  pkgs <- requested_packages(Sys.getenv("EXTRA_PACKAGES"))
  todo <- if ("--all" %in% args) pkgs else missing_packages(pkgs)
  if (length(todo) == 0) {
    message("Already installed: ", toString(pkgs))
    return(invisible())
  }
  repos <- choose_repos(Sys.getenv("RSPM"), getOption("repos"))
  # Posit serves binaries only to this user agent, R's own default format.
  options(HTTPUserAgent = sprintf(
    "R/%s R (%s)", getRversion(),
    paste(getRversion(), R.version$platform, R.version$arch, R.version$os)
  ))
  install.packages(todo, repos = repos)
  # One download that fails takes every package that needs it along, so try
  # the missing ones again, from CRAN too in case the first repository lacks
  # them.
  todo <- missing_packages(pkgs)
  if (length(todo) > 0) {
    message("Trying again: ", toString(todo))
    install.packages(todo, repos = unique(c(repos, cran)))
    todo <- missing_packages(pkgs)
  }
  if (length(todo) > 0) {
    required <- if ("--all" %in% args) pkgs else c("gh", "lintr")
    quit(status = report_missing(todo, missing_packages(required)))
  }
}

if (sys.nframe() == 0L) {
  main(commandArgs(trailingOnly = TRUE))
}
