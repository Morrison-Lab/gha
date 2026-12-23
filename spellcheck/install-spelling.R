# Install {spelling} on a runner that already has R, and pass on where R looks
# for packages (gha#1247).
#
# A self-hosted runner's user library is often named in ~/.Renviron. The
# spellcheck runs with --vanilla by default, which skips that file, so it could
# not find a package in that library. R_LIBS in the environment is read even
# with --vanilla, so the action sets it to these paths.
if (!requireNamespace("spelling", quietly = TRUE)) {
  pak::pkg_install("spelling")
}
libraries <- paste(.libPaths(), collapse = .Platform$path.sep)
cat("r-libs=", libraries, "\n", sep = "", file = Sys.getenv("GITHUB_OUTPUT"), append = TRUE)
