# Install the R packages of an r-packages list with pak, on a runner that
# brings its own R (`preinstalled-toolchain: true`).
#
# pak looks for an old version, such as the jsonlite@2.0.0 that
# hold-back-packages.sh asks for, in the archive of one CRAN mirror: the one R
# is set to, or cran.rstudio.com when R is set to none. When that mirror does
# not serve the file, pak takes the newest version instead, and then stops,
# because the newest version is not the one asked for. The error names every
# package in the list as a "dependency conflict" (gha#3336).
#
# So a runner that names no mirror gets cloud.r-project.org, which
# install-cluster-r-packages.R uses too, and an install that fails is tried
# once more from a second mirror.
#
# Usage: Rscript install-with-pak.R
# Environment:
#   R_PACKAGES  the packages, separated by spaces, commas or newlines
cloud <- "https://cloud.r-project.org"
posit <- "https://packagemanager.posit.co/cran/latest"

configured <- unname(getOption("repos")["CRAN"])
names_a_mirror <- length(configured) == 1L && !is.na(configured) &&
  nzchar(configured) && configured != "@CRAN@"
mirrors <- if (names_a_mirror) unique(c(configured, cloud, posit))[1:2] else c(cloud, posit)

packages <- strsplit(trimws(Sys.getenv("R_PACKAGES")), "[[:space:],]+")[[1L]]
packages <- packages[nzchar(packages)]
if (length(packages) == 0L) stop("R_PACKAGES names no package")

install_from <- function(mirror) {
  repos <- getOption("repos")
  others <- repos[setdiff(names(repos), "CRAN")]
  options(repos = c(CRAN = mirror, others))
  message("Installing with pak; CRAN is ", mirror)
  pak::pkg_install(packages)
}

tryCatch(
  install_from(mirrors[[1L]]),
  error = function(e) {
    message(conditionMessage(e))
    message("The install failed; trying once more from another mirror.")
    install_from(mirrors[[2L]])
  }
)
