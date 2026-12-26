# The lines a git command prints, or an error when git fails.
# File names come back as they are, not quoted.
git_lines <- function(args) {
  errors <- tempfile()
  on.exit(unlink(errors))
  out <- suppressWarnings(
    system2("git", shQuote(c("-c", "core.quotepath=off", args)), stdout = TRUE, stderr = errors)
  )
  # A failed git must not read as a branch with no changes.
  if (!is.null(attr(out, "status"))) {
    stop("git ", args[1], " failed: ", paste(readLines(errors), collapse = " "), call. = FALSE)
  }
  out
}
