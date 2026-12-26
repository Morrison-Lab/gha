# check-one-function-per-file: allow-multiple
# Helpers for lint-changed-files: choose a lintr scope and, for changed-files,
# build the exclusion list from a pull request's file list.
#
# Three scopes, matching the bespoke copies this capability replaces:
#   changed-files -- lint only files this PR changed (r-lib / win / rpt / qwt)
#   package       -- lintr::lint_package() over the whole package
#   project       -- lintr::lint_dir() over the whole project (qwt / qbt)
#
# changed-files uses lint_package() when path holds a DESCRIPTION (rpt) and
# lint_dir() otherwise (win / qwt), unless `linter_call` names one of them:
# lint_package() reads only a package's own directories, so a Quarto site that
# is also an R package needs lint_dir() for the chunks in its .qmd pages
# (gha#2534). The exclusion list is the r-lib pattern
# (lint everything except files this PR did not change), with two bugs in the
# upstream example closed here:
#   * gh::gh(..., .limit = Inf) so files past the first API page are not
#     dropped (the r-lib / win copies omit .limit).
#   * list.files(all.files = TRUE) so an unchanged dotfile such as `.lintr.R`
#     is excluded rather than linted on every PR (qwt's all.files fix).

VALID_SCOPES <- c("changed-files", "package", "project")
VALID_LINTER_CALLS <- c("auto", "package", "dir")

validate_scope <- function(scope) {
  if (!scope %in% VALID_SCOPES) {
    stop(
      sprintf(
        "Unknown scope %s; must be one of: %s.",
        encodeString(scope, quote = "'"),
        paste(VALID_SCOPES, collapse = ", ")
      ),
      call. = FALSE
    )
  }
  invisible(scope)
}

# The package and project scopes each fix the lintr call, so another choice
# there is an error rather than an input that is silently ignored.
validate_linter_call <- function(linter_call, scope) {
  if (!linter_call %in% VALID_LINTER_CALLS) {
    stop(
      sprintf(
        "Unknown linter-call %s; must be one of: %s.",
        encodeString(linter_call, quote = "'"),
        paste(VALID_LINTER_CALLS, collapse = ", ")
      ),
      call. = FALSE
    )
  }
  if (linter_call != "auto" && scope != "changed-files") {
    stop(
      sprintf(
        "linter-call=%s applies only to scope=changed-files, not scope=%s.",
        linter_call,
        scope
      ),
      call. = FALSE
    )
  }
  invisible(linter_call)
}

normalize_rel_path <- function(path) {
  path <- gsub("\\\\", "/", path)
  path <- sub("^\\./", "", path)
  path <- sub("/+$", "", path)
  if (!nzchar(path) || identical(path, ".")) {
    return(".")
  }
  path
}

# Convert repo-root-relative paths (GitHub "list PR files" filenames) to paths
# relative to `path`. Files outside `path` are dropped.
rel_to_path <- function(repo_paths, path) {
  path <- normalize_rel_path(path)
  if (identical(path, ".")) {
    return(repo_paths)
  }
  prefix <- paste0(path, "/")
  inside <- startsWith(repo_paths, prefix)
  substring(repo_paths[inside], nchar(prefix) + 1L)
}

pr_changed_paths <- function(files) {
  paths <- character()
  for (f in files) {
    if (identical(f$status, "removed")) {
      next
    }
    paths <- c(paths, f$filename)
  }
  paths
}

# Files lintr would see under `path`, including dotfiles (so `.lintr.R` can
# be excluded when unchanged) but not `.git/` (list.files(all.files=TRUE)
# would otherwise dump the object store into the exclusion list).
list_project_files <- function(path) {
  path <- normalize_rel_path(path)
  files <- list.files(
    path,
    recursive = TRUE,
    all.files = TRUE,
    no.. = TRUE
  )
  files[!startsWith(files, ".git/") & files != ".git"]
}

# A symlink gives one file several names: a repository with `mds -> .` lists
# R/a.R again as mds/R/a.R, mds/mds/R/a.R, and so on. lintr resolves the
# symlinks in its exclusions, so excluding any one of those names excludes the
# file itself. Compare the resolved paths, so that every name of a changed file
# stays out of the list (gha#2955).
changed_file_exclusions <- function(all_files, changed, path = ".") {
  resolve <- function(files) {
    normalizePath(file.path(path, files), winslash = "/", mustWork = FALSE)
  }
  as.list(all_files[!resolve(all_files) %in% resolve(changed)])
}

has_description <- function(path) {
  file.exists(file.path(normalize_rel_path(path), "DESCRIPTION"))
}

require_description <- function(path, setting) {
  if (!has_description(path)) {
    stop(
      sprintf(
        "%s requires a DESCRIPTION file at %s.",
        setting,
        encodeString(path, quote = "'")
      ),
      call. = FALSE
    )
  }
  invisible(path)
}

apply_linter_file <- function(linter_file) {
  if (nzchar(linter_file)) {
    options(lintr.linter_file = linter_file)
  }
  invisible(linter_file)
}

empty_lints <- function() {
  structure(list(), class = "lints")
}

# `pr_files` is the list gh::gh() returns for GET .../pulls/{n}/files.
# Required when scope is changed-files; ignored otherwise.
# lintr 3.4.0 joins a relative directory onto each exclusion twice, then drops
# the exclusion because no such file exists, so it needs an absolute path.
lint_directory <- function(path, ...) {
  lints <- lintr::lint_dir(normalizePath(path, winslash = "/"), ...)
  distinct_lints(lints)
}

# lintr lints a file once for each name a symlink gives it, and reports
# the same resolved path each time, so keep the first copy of each lint.
distinct_lints <- function(lints) {
  fields <- c("filename", "line_number", "column_number", "linter", "message")
  keys <- lapply(lints, function(lint) unclass(lint)[fields])
  kept <- lints[!duplicated(keys)]
  attributes(kept) <- attributes(lints)
  kept
}

lint_with_scope <- function(scope,
                            path = ".",
                            pr_files = NULL,
                            linter_file = "",
                            linter_call = "auto") {
  validate_scope(scope)
  validate_linter_call(linter_call, scope)
  apply_linter_file(linter_file)
  path <- normalize_rel_path(path)

  if (identical(scope, "package")) {
    require_description(path, "scope=package")
    return(distinct_lints(lintr::lint_package(path)))
  }
  if (identical(scope, "project")) {
    return(lint_directory(path))
  }

  if (is.null(pr_files)) {
    stop(
      "scope=changed-files requires the pull request's file list.",
      call. = FALSE
    )
  }
  if (identical(linter_call, "package")) {
    require_description(path, "linter-call=package")
  }
  changed <- rel_to_path(pr_changed_paths(pr_files), path)
  if (length(changed) == 0L) {
    return(empty_lints())
  }
  exclusions <- changed_file_exclusions(
    list_project_files(path),
    changed,
    path = path
  )
  if (linter_call != "dir" && has_description(path)) {
    distinct_lints(lintr::lint_package(path, exclusions = exclusions))
  } else {
    lint_directory(path, exclusions = exclusions)
  }
}
