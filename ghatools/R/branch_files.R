#' List the Files a Branch Changes, as the Pull Request Files API Does
#'
#' Lets the lint scripts run before a push, when no pull request exists to ask.
#' The comparison starts where the branch left `base`, as a pull request's does,
#' and ends at the working tree, so line numbers match the files on disk and
#' uncommitted edits to tracked files count.
#'
#' Run it from the repository root.
#' It stops anywhere else, because a caller that opens `filename` from a
#' subfolder would find no file there and report nothing.
#'
#' @param base A git revision to compare with, such as `"origin/main"`.
#' @return A list with one element per changed file, each with the fields
#'   `filename`, `status` and `patch` that the API gives. `filename` is relative
#'   to the repository root. A renamed file is listed once, under
#'   its new name, and its patch holds only the lines that differ.
#' @export
branch_files <- function(base) {
  below_root <- git_lines(c("rev-parse", "--show-prefix"))
  if (any(nzchar(below_root))) {
    stop("run this from the repository root, not from ", below_root, call. = FALSE)
  }
  fork <- git_lines(c("merge-base", base, "HEAD"))
  # Fixed prefixes and no external tool, whatever the user's git config says.
  diff <- c("diff", "--no-ext-diff", "--no-textconv",
            "--find-renames", "--no-color", "--src-prefix=a/", "--dst-prefix=b/", fork)
  statuses <- c(A = "added", D = "removed", M = "modified", T = "changed", R = "renamed")
  lapply(git_lines(c(diff, "--name-status")), function(row) {
    fields <- strsplit(row, "\t", fixed = TRUE)[[1]]
    list(
      filename = fields[length(fields)],
      status = statuses[[substr(fields[1], 1, 1)]], # a rename reads `R095`
      # Both names of a renamed file, or git shows the new one as added in full.
      patch = paste(git_lines(c(diff, "--", paste0(":(literal)", fields[-1]))), collapse = "\n")
    )
  })
}
