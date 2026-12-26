test_that("branch_files lists what a branch changes, committed or not", {
  repo <- tempfile("branch-files")
  dir.create(file.path(repo, "sub"), recursive = TRUE)
  old <- setwd(repo)
  on.exit(setwd(old))
  git <- function(...) {
    who <- c("-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false") # phi-allow
    invisible(system2("git", shQuote(c(who, ...)), stdout = TRUE))
  }
  git("init", "-q", "-b", "main")
  writeLines(c("a <- 1", "b <- 2"), "keep.R")
  writeLines("x", "gone.R")
  writeLines("same <- TRUE", "sub/old name.R")
  git("add", "-A")
  git("commit", "-qm", "base")
  git("checkout", "-qb", "work")
  file.remove("gone.R")
  file.rename("sub/old name.R", "sub/new name.R")
  writeLines(c("a <- 1", "new <- 0", "b <- 2"), "keep.R")
  git("add", "-A")
  git("commit", "-qm", "work")
  # main moves on: its own change is not the branch's.
  git("checkout", "-q", "main")
  writeLines("other", "main-only.R")
  git("add", "-A")
  git("commit", "-qm", "main moves")
  git("checkout", "-q", "work")
  writeLines(c("a <- 1", "new <- 0", "b <- 2", "late <- 3"), "keep.R")

  # The paths are relative to the root from a subfolder too.
  for (from in c(".", "sub")) {
    setwd(file.path(repo, from))
    files <- branch_files("main")
    statuses <- vapply(files, function(f) f$status, "")
    names(statuses) <- vapply(files, function(f) f$filename, "")
    expect_equal(
      statuses[order(names(statuses))],
      c("gone.R" = "removed", "keep.R" = "modified",
        "sub/new name.R" = "added", "sub/old name.R" = "removed")
    )
    keep <- files[[which(names(statuses) == "keep.R")]]
    expect_equal(added_lines(keep$patch), c(2L, 4L))
  }
})

test_that("branch_files stops on a revision git does not know", {
  expect_error(branch_files("no-such-revision"), "git merge-base failed")
})
