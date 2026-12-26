# Run code in a throwaway repository, with a function that calls git there.
in_repo <- function(code) {
  repo <- tempfile("branch-files")
  dir.create(file.path(repo, "sub"), recursive = TRUE)
  old <- setwd(repo)
  on.exit(setwd(old))
  code(function(...) {
    who <- c("-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false") # phi-allow
    invisible(system2("git", shQuote(c(who, ...)), stdout = TRUE))
  })
}

test_that("branch_files lists what a branch changes, committed or not", {
  in_repo(function(git) {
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

    # A caller opens these paths from the working directory.
    setwd("sub")
    expect_error(branch_files("main"), "from the repository root, not from sub/")
  })
})

test_that("branch_files stops on a revision git does not know", {
  in_repo(function(git) {
    git("init", "-q", "-b", "main")
    expect_error(branch_files("no-such-revision"), "git merge-base failed")
  })
})
