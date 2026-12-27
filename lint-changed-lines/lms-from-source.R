# The lab's `lms` linters, read from a checkout of the package's folder.
#
# `path` holds the package source (its `R/` folder), such as `lms/` in a clone
# of Morrison-Lab/psc at the commit CI installs. Nothing is installed, so a
# local run can match CI's `lms-ref` without changing the R library. The
# package calls lintr, xml2 and rex by name, and one lintr linter needs
# cyclocomp, so those must be installed. The files load in alphabetical order,
# not a DESCRIPTION `Collate` order, which `lms` does not set.
lms_from_source <- function(path) {
  files <- list.files(file.path(path, "R"), pattern = "[.][Rr]$", full.names = TRUE)
  if (length(files) == 0) {
    stop("LINT_LMS_DIR holds no R/ folder with R files: ", path)
  }
  # As in the installed package, a name not defined there comes from base R or
  # an attached package.
  package <- new.env(parent = globalenv())
  for (file in files) {
    sys.source(file, envir = package)
  }
  package$default_linters(nested_calls = TRUE)
}
