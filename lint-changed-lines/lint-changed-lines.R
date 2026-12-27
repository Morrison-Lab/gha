#!/usr/bin/env Rscript

# Lint only the lines added or modified by the current pull request.
#
# Runs lintr on each changed R file in the checked-out repository, then keeps
# only the lints whose line falls on a line this PR added or modified (parsed
# from the PR's diff hunks via the GitHub "list PR files" API). This supports
# adopting or tightening lint rules incrementally: new and edited code must
# comply, while untouched legacy code in the same file is not flagged.
#
# The repository must be checked out at the PR *head* commit (not the default
# refs/pull/N/merge ref), so on-disk line numbers match the patch's line
# numbers -- the reusable workflow pins `ref: head.sha` for this reason.
#
# Before a push there is no pull request to ask. Set LINT_BASE to a git revision
# and the changed lines come from git instead, uncommitted edits included. Run it
# from the root of the repository to lint:
#   LINT_BASE=origin/main Rscript ../gha/lint-changed-lines/lint-changed-lines.R
#
# Environment:
#   LINT_BASE          compare with this git revision, and ask GitHub nothing
#   GITHUB_REPOSITORY  owner/repo (set automatically by GitHub Actions)
#   PR_NUMBER          the pull request number
#   GITHUB_PAT         a token for the GitHub API (gh::gh)
#   LINT_FAIL          "false" to warn instead of failing (default: fail)
#   LINT_FILE_PATTERN  regex of repo-relative paths to lint (default: R files)
#   LINT_LMS           "true" to lint with lms::default_linters(nested_calls = TRUE)
#   LINT_LMS_DIR       lint with the same linters, read from this copy of the
#                      package's source folder instead of the installed package
#   GITHUB_ACTION_PATH the composite action's path (to source added-lines.R)

action_path <- Sys.getenv("GITHUB_ACTION_PATH")
if (!nzchar(action_path)) {
  # A local run: the helpers sit next to this script.
  script <- grep("^--file=", commandArgs(FALSE), value = TRUE)
  action_path <- dirname(sub("^--file=", "", script[1]))
}
source(file.path(action_path, "added-lines.R"))
source(file.path(action_path, "lms-from-source.R"))

base <- Sys.getenv("LINT_BASE")
repo <- Sys.getenv("GITHUB_REPOSITORY")
pr <- Sys.getenv("PR_NUMBER")
fail <- !identical(tolower(Sys.getenv("LINT_FAIL", "true")), "false")
file_pattern <- Sys.getenv("LINT_FILE_PATTERN", DEFAULT_LINT_FILE_PATTERN)
use_lms <- identical(tolower(Sys.getenv("LINT_LMS", "false")), "true")
lms_dir <- Sys.getenv("LINT_LMS_DIR")
# With lms the lab's linters (including the no-nested-calls rules) replace the
# repository's own linter list; its exclusions in .lintr.R still apply.
linters <- if (nzchar(lms_dir)) {
  lms_from_source(lms_dir)
} else if (use_lms) {
  lms::default_linters(nested_calls = TRUE)
} else {
  NULL # lintr then uses the linters configured in .lintr.R
}
if (nzchar(base)) {
  source(file.path(action_path, "..", "ghatools", "R", "git_lines.R"))
  source(file.path(action_path, "..", "ghatools", "R", "branch_files.R"))
  files <- branch_files(base)
} else if (nzchar(repo) && nzchar(pr)) {
  files <- gh::gh(sprintf("GET /repos/%s/pulls/%s/files", repo, pr), .limit = Inf)
} else {
  stop("Set LINT_BASE, or both GITHUB_REPOSITORY and PR_NUMBER.")
}

changed <- list()
for (f in files) {
  path <- f$filename
  if (!is_lint_target(path, file_pattern)) next
  if (identical(f$status, "removed")) next
  if (!file.exists(path)) next
  lines <- added_lines(f$patch)
  if (length(lines) > 0) {
    changed[[path]] <- lines
  }
}

if (length(changed) == 0) {
  cat("No changed lines to lint.\n")
  quit(status = 0)
}

lints <- list()
for (path in names(changed)) {
  on_changed <- Filter(
    function(l) l$line_number %in% changed[[path]],
    lintr::lint(path, linters = linters)
  )
  lints <- c(lints, on_changed)
}

if (length(lints) == 0) {
  cat("No lints on changed lines.\n")
  quit(status = 0)
}

print(structure(lints, class = "lints"))
if (fail) {
  quit(status = 1)
}
cat("\nLINT_FAIL=false: reporting lints as warnings only.\n")
quit(status = 0)
