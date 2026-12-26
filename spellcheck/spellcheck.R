#!/usr/bin/env Rscript
# check-one-function-per-file: allow-multiple
# Spellcheck an R package with {spelling}, supporting exclusions and fail input.
# Avoids r-spellcheck-action's file deletion bug and 256-word exit code modulo bug (gha#556, gha#560).

suppressPackageStartupMessages({
  if (!requireNamespace("spelling", quietly = TRUE)) {
    stop("Package 'spelling' is not installed.")
  }
})

args <- commandArgs(trailingOnly = TRUE)
pkg_path <- Sys.getenv("INPUT_PATH", ".")
if (length(args) >= 1 && nzchar(args[1])) {
  pkg_path <- args[1]
}

raw_exclude <- Sys.getenv("INPUT_EXCLUDE", "")
if (length(args) >= 2) {
  raw_exclude <- args[2]
}

fail_input <- Sys.getenv("INPUT_FAIL", "true")
if (length(args) >= 3) {
  fail_input <- args[3]
}
should_fail <- tolower(trimws(fail_input)) %in% c("true", "1", "yes")

# Evaluate `expr`, and keep GitHub Actions from running a workflow command in
# what it prints, such as a file name (gha#2930). GitHub ignores every command
# until it reads the token. Warnings and errors go to standard output at once,
# since GitHub reads the two streams separately. This is the R twin of
# `without_commands` in check-common/command_names.sh.
without_commands <- function(expr) {
  random <- file("/dev/urandom", "rb", raw = TRUE)
  token <- paste(readBin(random, "raw", 16), collapse = "")
  close(random)
  cat("::stop-commands::", token, "\n", sep = "")
  old <- options(warn = 1)
  sink(stdout(), type = "message")
  on.exit({
    sink(type = "message")
    options(old)
    cat("\n::", token, "::\n", sep = "")
  })
  expr
}

# Handle exclusions by moving matching files to a hidden directory in the
# package, which {spelling} does not read. The system's temporary directory can
# be on another file system, where R cannot rename a file to (gha#2941).
backup_dir <- tempfile(".spellcheck_exclude_", tmpdir = pkg_path)
excluded_files <- character()

if (nzchar(raw_exclude)) {
  patterns <- trimws(strsplit(raw_exclude, ",")[[1]])
  patterns <- patterns[nzchar(patterns)]

  for (pat in patterns) {
    full_pat <- if (pkg_path == ".") pat else file.path(pkg_path, pat)
    matches <- Sys.glob(full_pat)
    # `.*` also matches the directory itself and its parent.
    matches <- matches[!basename(matches) %in% setdiff(c(".", ".."), basename(pat))]
    excluded_files <- union(excluded_files, matches)
  }
}

backups <- file.path(backup_dir, seq_along(excluded_files))

move_or_stop <- function(from, to) {
  if (!file.rename(from, to)) stop("Could not move '", from, "' to '", to, "'.")
}

exclude_files <- function() {
  if (length(excluded_files) > 0) dir.create(backup_dir)
  for (i in seq_along(excluded_files)) {
    f <- excluded_files[[i]]
    # Skip a file that went with its directory, but not a link whose target went.
    if (file.exists(f) || isTRUE(Sys.readlink(f) != "")) move_or_stop(f, backups[[i]])
  }
}

# Undo the moves, last one first, so that a directory is back before a file
# that was taken out of it. A failure leaves the rest in the backup directory.
restore_exclusions <- function() {
  moved <- basename(backups) %in% list.files(backup_dir)
  for (i in rev(which(moved))) move_or_stop(backups[[i]], excluded_files[[i]])
  unlink(backup_dir, recursive = TRUE, expand = FALSE)
}

finish <- function(status) {
  without_commands(restore_exclusions())
  quit(save = "no", status = status, runLast = FALSE)
}

# Escape the message of a workflow command. `%` goes first.
escape_message <- function(text) {
  text <- gsub("%", "%25", text, fixed = TRUE)
  text <- gsub("\r", "%0D", text, fixed = TRUE)
  gsub("\n", "%0A", text, fixed = TRUE)
}

# Run spell check with error recovery to ensure restoration
words <- without_commands(tryCatch(
  {
    exclude_files()
    spelling::spell_check_package(pkg = pkg_path)
  },
  error = function(e) {
    restore_exclusions()
    stop(e)
  }
))
n_words <- nrow(words)

if (n_words > 0) {
  cat("\n")
  without_commands(print(words))
  cat("\n")

  # Format GitHub Actions annotations
  for (i in seq_len(n_words)) {
    w <- words$word[i]
    found <- paste(words$found[[i]], collapse = ", ")
    cat(sprintf("::warning::Possible misspelled word '%s' in: %s\n", escape_message(w), escape_message(found)))
  }

  msg <- sprintf("Spellcheck found %d potentially misspelled word%s.", n_words, if (n_words == 1) "" else "s")
  if (should_fail) {
    cat(sprintf("::error::%s (fail=true)\n", msg))
    finish(1)
  } else {
    cat(sprintf("::warning::%s (fail=false, check passes with warnings)\n", msg))
    finish(0)
  }
} else {
  cat("Spellcheck clean: 0 misspelled words found.\n")
  finish(0)
}
