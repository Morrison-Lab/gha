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
#'   to the repository root. A renamed file counts as removed and added.
#' @export
branch_files <- function(base) {
  below_root <- git_lines(c("rev-parse", "--show-prefix"))
  if (any(nzchar(below_root))) {
    stop("run this from the repository root, not from ", below_root, call. = FALSE)
  }
  fork <- git_lines(c("merge-base", base, "HEAD"))
  # Fixed prefixes and no external tool, whatever the user's git config says.
  diff <- c("diff", "--no-ext-diff", "--no-textconv",
            "--no-renames", "--no-color", "--src-prefix=a/", "--dst-prefix=b/", fork)
  statuses <- c(A = "added", D = "removed", M = "modified", T = "changed")
  lapply(git_lines(c(diff, "--name-status")), function(row) {
    fields <- strsplit(row, "\t", fixed = TRUE)[[1]]
    list(
      filename = fields[2],
      status = statuses[[fields[1]]],
      patch = paste(git_lines(c(diff, "--", paste0(":(literal)", fields[2]))), collapse = "\n")
    )
  })
}
