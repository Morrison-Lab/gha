#!/usr/bin/env Rscript

# Offline unit tests for check-ai-tells scanning, extraction, and diff logic (gha#382).

script_dir <- tryCatch({
  args <- commandArgs(trailingOnly = FALSE)
  file_arg <- grep("^--file=", args, value = TRUE)
  if (length(file_arg) > 0) {
    dirname(normalizePath(sub("^--file=", "", file_arg)))
  } else {
    getwd()
  }
}, error = function(e) getwd())

repo_root <- dirname(dirname(script_dir))
check_script <- file.path(repo_root, "check-ai-tells", "check-ai-tells.R")

source(check_script)

check <- function(label, condition, actual = NULL, expected = NULL) {
  if (!condition) {
    if (!is.null(actual)) {
      stop(sprintf("FAIL: %s (actual: %s, expected: %s)", label, deparse(actual), deparse(expected)))
    }
    stop(sprintf("FAIL: %s", label))
  }
  cat(sprintf("ok - %s\n", label))
}

# Test 1: Non-prose stripping
sample_qmd <- c(
  "---",
  "title: Sample",
  "---",
  "Paragraph one with text.",
  "```r",
  "# code with delve",
  "```",
  "Paragraph two with `code span delve` and $math delve$."
)

clean <- strip_non_prose(sample_qmd)
check("YAML header stripped", clean[1] == "" && clean[2] == "" && clean[3] == "")
check("Code block stripped", clean[5] == "" && clean[6] == "" && clean[7] == "")
check("Inline code stripped", !grepl("code span", clean[8]) && !grepl("`", clean[8]))
check("Inline math stripped", !grepl("math delve", clean[8]) && !grepl("\\$", clean[8]))

# Test 2: Negative control produces zero findings
neg_file <- file.path(script_dir, "negative-control.md")
res_neg <- scan_file_prose(neg_file)
check("Negative control has positive word count", res_neg$word_count > 20)
check("Negative control has 0 findings", length(res_neg$findings) == 0L)

# Test 3: Positive control detects lexical and rhetorical tells
pos_file <- file.path(script_dir, "positive-control.md")
res_pos <- scan_file_prose(pos_file)
check("Positive control has findings", length(res_pos$findings) >= 5L)

tells_found <- sapply(res_pos$findings, function(x) x$tell)
check("Found fast-paced", "fast-paced" %in% tells_found)
check("Found testament", "testament" %in% tells_found)
check("Found delve", "delve" %in% tells_found)
check("Found unlock", "unlock" %in% tells_found)
check("Found holistic", "holistic" %in% tells_found)
check("Found elevate", "elevate" %in% tells_found)
check("Found foster", "foster" %in% tells_found)
check("Found landscape", "landscape" %in% tells_found)
check("Found antithesis", "negation-reversal antithesis" %in% tells_found)
check("Found signposting", "signposting filler" %in% tells_found)
personified <- sum(tells_found == "personified math object")
check("Found a trustworthy recommendation and a trustworthy estimator", personified == 3L, personified, 3L)
for (tell in c("throat-clearing lead-in", "answered rhetorical question",
               "assistant chatter", "not-because reframe",
               "personified abstraction", "editorializing tail",
               "inflated copula", "commerce metaphor",
               "personified math object")) {
  check(paste("Found", tell), tell %in% tells_found)
}

# "what it costs" and "strengths and costs" are commerce metaphors too
# (psw#416; missed on Morrison-Lab/mcs#302).
cost_file <- tempfile(fileext = ".md")
writeLines(c(
  "The page says why to use recursion and what it costs.",
  "The section weighs the strengths and costs of recursion.",
  "Here is what they buy you in practice."
), cost_file)
res_cost <- scan_file_prose(cost_file)
cost_lines <- vapply(
  Filter(function(x) x$tell == "commerce metaphor", res_cost$findings),
  function(x) as.integer(x$line), integer(1)
)
check("Cost phrasings are commerce metaphors",
      identical(sort(unique(cost_lines)), 1:3), cost_lines, 1:3)

# Near-misses for the rhetorical patterns must not fire (gha AI-cliche list).
near_miss <- tempfile(fileext = ".md")
writeLines(c(
  "The result is a faster fit, and the answer was checked by hand.",
  "It failed because the input was empty, but the retry succeeded.",
  "The value stands at four, and the server works as a cache.",
  "Here is the table of results for each run.",
  "This file serves as the operator manual for the repository.",
  "The bias-variance trade-off and that trade-off curve are shown below.",
  "The cost function is minimized, and the computational cost is linear.",
  "The edge costs are summed, and what it computes is the cheapest-path length.",
  "The derivative is zero at the minimum, and the model decides the class by a threshold."
), near_miss)
res_near <- scan_file_prose(near_miss)
check("Near-miss sentences have 0 findings", length(res_near$findings) == 0L,
      sapply(res_near$findings, function(x) x$tell), character(0))

# Test 3b: every lexical tell is in psw's canonical list, when a psw
# checkout is available (psw is private, so CI may not have one).
psw_file <- Sys.getenv("PSW_AI_TELLS_FILE")
if (nzchar(psw_file)) {
  psw_text <- tolower(paste(readLines(psw_file, warn = FALSE), collapse = " "))
  not_in_psw <- LEXICAL_TELLS[!vapply(
    LEXICAL_TELLS, function(w) grepl(w, psw_text, fixed = TRUE), logical(1)
  )]
  check("Every lexical tell is in psw avoid-cliches", length(not_in_psw) == 0L,
        not_in_psw, character(0))
} else {
  cat("Skipping psw sync check: PSW_AI_TELLS_FILE is not set\n")
}

# Test 4: Unified diff parsing and multi-line additions
sample_diff <- c(
  "diff --git a/doc.md b/doc.md",
  "index 1234567..89abcdef 100644",
  "--- a/doc.md",
  "+++ b/doc.md",
  "@@ -10,3 +10,5 @@",
  " existing line",
  "+first added line with delve",
  "+second added line with robust",
  " existing end line"
)

diff_map <- parse_git_diff(sample_diff)
check("Diff parsed file name", "doc.md" %in% names(diff_map))
check("Parsed multi-line added lines", identical(diff_map[["doc.md"]], c(11L, 12L)))

# Test 5: Diff-scoped scanning word count and findings scoping
res_diff_scoped <- scan_file_prose(pos_file, added_lines_only = c(3L, 4L))
check("Diff-scoped word count only counts scoped lines", res_diff_scoped$word_count < res_pos$word_count)
check("Diff-scoped only reports tells on scoped lines", all(sapply(res_diff_scoped$findings, function(x) x$line %in% c(3L, 4L))))

# Test 6: Ignore tells parsing and filtering
res_comma <- parse_ignore_tells("robust, landscape")
check("Parse comma-separated ignore-tells", identical(res_comma, c("robust", "landscape")), res_comma, c("robust", "landscape"))

res_rhet <- parse_ignore_tells("robust, negation-reversal antithesis")
check("Parse multi-word rhetorical tell in ignore-tells", identical(res_rhet, c("robust", "negation-reversal antithesis")), res_rhet, c("robust", "negation-reversal antithesis"))

res_space <- parse_ignore_tells("robust landscape")
check("Parse space-separated ignore-tells", identical(res_space, c("robust", "landscape")), res_space, c("robust", "landscape"))

res_single_mw <- parse_ignore_tells("signposting filler")
check("Parse single multi-word tell without comma", identical(res_single_mw, c("signposting filler")), res_single_mw, c("signposting filler"))

res_mw_space <- parse_ignore_tells("robust signposting filler landscape")
check("Parse multi-word tell mixed in space-separated list", identical(res_mw_space, c("signposting filler", "robust", "landscape")), res_mw_space, c("signposting filler", "robust", "landscape"))

res_mw_newline <- parse_ignore_tells("signposting filler\nrealm delve")
check("Parse multi-word tell mixed in newline-separated list", identical(res_mw_newline, c("signposting filler", "realm", "delve")), res_mw_newline, c("signposting filler", "realm", "delve"))

res_empty <- parse_ignore_tells("")
check("Parse empty ignore-tells", length(res_empty) == 0L, length(res_empty), 0L)

ignored_set <- parse_ignore_tells("delve, elevate, signposting filler")
filtered_pos <- Filter(function(x) !(tolower(x$tell) %in% ignored_set), res_pos$findings)
tells_filtered <- sapply(filtered_pos, function(x) x$tell)
check("Ignored delve suppressed", !("delve" %in% tells_filtered), "delve" %in% tells_filtered, FALSE)
check("Ignored elevate suppressed", !("elevate" %in% tells_filtered), "elevate" %in% tells_filtered, FALSE)
check("Ignored signposting filler suppressed", !("signposting filler" %in% tells_filtered), "signposting filler" %in% tells_filtered, FALSE)
check("Unignored holistic remains", "holistic" %in% tells_filtered, "holistic" %in% tells_filtered, TRUE)

# New multi-word pattern names survive a space-separated ignore list.
res_new_mw <- parse_ignore_tells("inflated copula delve when it comes to")
check("Parse new multi-word names from a space-separated list",
      setequal(res_new_mw, c("inflated copula", "when it comes to", "delve")),
      res_new_mw, c("inflated copula", "when it comes to", "delve"))

# Test: "leverage" is flagged as a verb only, not as the statistical noun
leverage_hits <- function(text) {
  tmp <- tempfile(fileext = ".md")
  writeLines(text, tmp)
  length(scan_file_prose(tmp)$findings)
}
check("Noun leverage (definition) is not flagged",
      leverage_hits("The leverage of an observation is the diagonal entry of the hat matrix.") == 0L)
check("Noun leverage (hyphenated, modified) is not flagged",
      leverage_hits("Points with high leverage and a large leverage value pull the fit.") == 0L)
check("Noun leverage in a link is not flagged",
      leverage_hits("Find the car with the largest [leverage](linear-regression.qmd#def-leverage).") == 0L)
check("Verb leverage after 'to' is flagged",
      leverage_hits("We want to leverage the data to build a model.") == 1L)
check("Verb leverage after a modal is flagged",
      leverage_hits("Teams can leverage existing tools here.") == 1L)
check("Verb leverage after a plural subject is flagged",
      leverage_hits("Researchers leverage large language models.") == 1L)
check("Verb leverage after 'and' is flagged",
      leverage_hits("The team reads the logs and leverage the results.") == 1L)
check("Verb leverage after an adverb is flagged",
      leverage_hits("We want to better leverage the data.") == 1L)
check("Negated verb leverage is flagged",
      leverage_hits("The method does not leverage the structure.") == 1L)
check("Noun leverage at the end of a clause is not flagged",
      leverage_hits("Plot the residuals against leverage.") == 0L)

# Test: math, macro names, link targets and plurals are never prose-checked
finding_count <- function(lines) {
  tmp <- tempfile(fileext = ".qmd")
  writeLines(lines, tmp)
  length(scan_file_prose(tmp)$findings)
}
check("Plural leverages in link text is not flagged",
      finding_count("The [leverages](linear-regression.qmd#def-leverage) satisfy a bound.") == 0L)
check("Plural leverages in prose is not flagged",
      finding_count("The leverages satisfy a bound.") == 0L)
check("A leverage macro inside inline math is not flagged",
      finding_count("Here $\\leverage{i} = \\hatmat_{ii}$ is the hat matrix diagonal.") == 0L)
check("A leverage macro inside one-line display math is not flagged",
      finding_count("$$\\leverage{i} = \\hatmat_{ii}$$") == 0L)
check("A leverage macro inside a multi-line display block is not flagged",
      finding_count(c("$$", "\\leverage{i} = \\hatmat_{ii}", "$$ {#eq-leverage}")) == 0L)
check("A leverage macro in an opener-line display block is not flagged",
      finding_count(c("$$\\leverage{i} = \\hatmat_{ii}", "\\leverage{j}", "$$")) == 0L)
check("A bare leverage macro name is not flagged",
      finding_count("The macro \\leverage names the diagonal entry.") == 0L)
check("Prose after display math is still checked",
      finding_count(c("$$", "x", "$$", "We want to leverage the data.")) == 1L)
check("Prose before an opener line is still checked",
      finding_count(c("We want to leverage this. $$", "x", "$$")) == 1L)
check("A code span mentioning $$ opens no math block",
      finding_count(c("Use `$$` for display math.", "We want to leverage this.")) == 1L)
check("A stray $$ ends at the next blank line",
      finding_count(c("A stray $$ here.", "", "We want to leverage this.")) == 1L)
check("Currency is not read as math that hides a verb",
      finding_count("It costs $5 and we want to leverage it for $6.") == 1L)
check("A link target holding a tell word is not prose",
      finding_count("See [the notes](robust-leverage-notes.md) for more.") == 0L)

# Test: "intersection of" names a set operation or is a metaphor (gha#2565)
for (text in c(
  "Compare the complement of a union with the intersection of the complements", # mcs#447
  "## Intersection of two events",
  "The intersection of $A$ and $B$ is empty.",
  "The intersection of the $A_i$ is empty.",
  "The intersection of all $n$ sets is empty.",
  "The intersection of `a` and `b` is a set.",
  "The intersection of the `a` and $B$ is a set.",
  "The intersection of the $A_i$ is at the intersection of $C$ and $D$.",
  "The intersection of finitely many open sets is open.",
  "The intersection of the two [half-spaces](x.qmd#def-half-space) is a wedge.",
  "The intersection of **sets** is commutative.",
  "The solution is the intersection of the two lines."
)) {
  check(paste("Set intersection is not flagged:", text), finding_count(text) == 0L)
}
for (text in c(
  "She works at the intersection of art and technology.",
  "She works at the intersection of <em>art</em> and technology.",
  "She works at the intersection of the arts and $n$ sciences.",
  "This sits at the intersection of two worlds.",
  "This sits at the intersection of statistics and sets of rules.",
  "This sits at the intersection of event-driven design and testing.",
  "This sits at the intersection of all the disciplines.",
  "This sits at the intersection of  art and science.",
  "This sits at the intersection of `R` and public health.",
  "This sits at the intersection of the events that shaped history.",
  "This sits at the intersection of"
)) {
  check(paste("Metaphorical intersection is flagged:", text), finding_count(text) == 1L)
}
check("A wrapped set intersection is not flagged",
      finding_count(c("Find the intersection of", "the complements.")) == 0L &&
        finding_count(c("Find the intersection of", "$A$ and $B$.")) == 0L)
check("One metaphor beside a set intersection is flagged",
      finding_count("At the intersection of art and math, the intersection of $A$ and $B$.") == 1L)
for (wrapped in list(
  c("- A lab at the intersection of", "  art and science."),
  c("A lab at the intersection of  ", "art and science.")
)) {
  check(paste("A wrapped metaphor is flagged:", wrapped[2]), finding_count(wrapped) == 1L)
}
check("A wrapped metaphor is flagged",
      finding_count(c("It sits at the intersection of", "art and technology.")) == 1L)

# Test: an allow comment with a reason exempts its own line, or the next line
# when it stands alone.
allow <- "<!-- check-ai-tells: allow: quoted title -->"
check("An allow comment on the line exempts it",
      finding_count(paste("The robust fit.", allow)) == 0L)
check("An allow comment alone exempts the next line only",
      finding_count(c(allow, "The robust fit.", "A robust fit.")) == 1L)
check("An allow comment after prose does not exempt the next line",
      finding_count(c(paste("A fit.", allow), "The robust fit.")) == 1L)
check("An allow comment with no reason exempts nothing",
      finding_count("The robust fit. <!-- check-ai-tells: allow: -->") == 1L &&
        finding_count("The robust fit. <!-- check-ai-tells: allow -->") == 1L)
check("An allow comment in a code span exempts nothing",
      finding_count(paste0("The robust fit takes `", allow, "`.")) == 1L)

# Test: a directory holding no Markdown or Quarto file exits 0 with a notice.
# unlist(list()) is NULL, and file.exists(NULL) used to stop the script with
# "invalid 'file' argument" before the empty-list notice could run.
empty_dir <- tempfile("ai-tells-empty-")
dir.create(empty_dir)
rscript <- file.path(R.home("bin"), "Rscript")
empty_out <- local({
  old <- setwd(empty_dir)
  on.exit(setwd(old))
  suppressWarnings(system2(rscript, check_script, stdout = TRUE, stderr = TRUE))
})
empty_status <- attr(empty_out, "status")
check("Empty directory exits 0", is.null(empty_status) || empty_status == 0L,
      empty_status, 0L)
check("Empty directory prints the no-files notice",
      any(grepl("No markdown or Quarto files found to scan", empty_out)),
      empty_out, "No markdown or Quarto files found to scan in <dir>.")

# Test: a checkout whose tracked prose files are missing from the working
# tree fails with an error, because nothing was scanned.
broken_dir <- tempfile("ai-tells-broken-")
dir.create(broken_dir)
broken_out <- local({
  old <- setwd(broken_dir)
  on.exit(setwd(old))
  system2("git", c("init", "-q"))
  writeLines("A paragraph.", "notes.md")
  system2("git", c("add", "notes.md"))
  system2("git", c("-c", "user.name=t", "-c", "user.email=t@example.invalid", # phi-allow
                   "commit", "-q", "-m", "init"))
  unlink("notes.md")
  suppressWarnings(system2(rscript, check_script, stdout = TRUE, stderr = TRUE))
})
broken_status <- attr(broken_out, "status")
check("Incomplete checkout exits 1", identical(broken_status, 1L),
      broken_status, 1L)
check("Incomplete checkout names the tracked count",
      any(grepl("but git tracks 1 there", broken_out, fixed = TRUE)),
      broken_out, "... but git tracks 1 there ...")

# Test: a healthy repo emptied only by our own filters still passes, both when
# paths-ignore covers every prose file and when the prose is all hidden.
filtered_run <- function(files, env = character(0)) {
  dir <- tempfile("ai-tells-filtered-")
  dir.create(dir)
  old <- setwd(dir)
  on.exit(setwd(old))
  system2("git", c("init", "-q"))
  for (f in files) {
    dir.create(dirname(f), recursive = TRUE, showWarnings = FALSE)
    writeLines("A paragraph.", f)
  }
  system2("git", c("add", "-A"))
  system2("git", c("-c", "user.name=t", "-c", "user.email=t@example.invalid", # phi-allow
                   "commit", "-q", "-m", "init"))
  suppressWarnings(system2(rscript, check_script, stdout = TRUE,
                           stderr = TRUE, env = env))
}
exit_ok <- function(out) {
  status <- attr(out, "status")
  is.null(status) || status == 0L
}
no_files_notice <- function(out) {
  any(grepl("No markdown or Quarto files found to scan", out, fixed = TRUE))
}
ignored_out <- filtered_run("docs/notes.md", "AIT_PATHS_IGNORE=docs/**")
check("paths-ignore covering every file exits 0", exit_ok(ignored_out),
      attr(ignored_out, "status"), 0L)
check("paths-ignore covering every file prints the no-files notice",
      no_files_notice(ignored_out), ignored_out, "No markdown or Quarto files found to scan in <dir>.")
hidden_out <- filtered_run(".github/notes.md")
check("Hidden-only prose exits 0", exit_ok(hidden_out),
      attr(hidden_out, "status"), 0L)

# Test: git quotes a non-ASCII name by default; a hidden one must still read
# as hidden, not as tracked prose missing from the tree.
quoted_out <- filtered_run(".github/notes-é.md")
check("Hidden-only prose with a non-ASCII name exits 0", exit_ok(quoted_out),
      attr(quoted_out, "status"), 0L)

# Test: a name the tree search found is a literal file, not a glob, so
# notes[1].md is scanned rather than expanded to nothing.
bracket_out <- filtered_run("notes[1].md")
check("A bracketed file name exits 0", exit_ok(bracket_out),
      attr(bracket_out, "status"), 0L)
check("A bracketed file name is scanned", !no_files_notice(bracket_out),
      bracket_out, "a scan, not the no-files notice")

# Test: a name that GitHub Actions could run as a command is refused (gha#2918).
for (name in c("::warning::INJECTED.md", "a##[warning]INJECTED.md")) {
  command_out <- filtered_run(name)
  check("A command in a file name exits 1", identical(attr(command_out, "status"), 1L),
        attr(command_out, "status"), 1L)
  check("A command in a file name is escaped", any(grepl("::Rename this file", command_out, fixed = TRUE)) &&
          !any(startsWith(command_out, "::warning::INJECTED")), command_out, "one ::error line")
}

# Test: the event's base commit, which can be stale, is swapped for the merge
# ref's first parent (gha#3103).
stale_dir <- tempfile("stale-base-")
dir.create(stale_dir)
git_in <- function(...) {
  identity <- c("-c", "user.name=t", "-c", "user.email=t@example.com") # phi-allow
  system2("git", c("-C", stale_dir, identity, ...), stdout = TRUE, stderr = FALSE)
}
commit_file <- function(name) {
  writeLines(name, file.path(stale_dir, name))
  git_in("add", "-A")
  git_in("commit", "-q", "-m", name)
  git_in("rev-parse", "HEAD")
}
git_in("init", "-q", "-b", "main")
stale_sha <- commit_file("one.md")
git_in("checkout", "-q", "-b", "pr")
head_sha <- commit_file("pr.md")
git_in("checkout", "-q", "main")
tip_sha <- commit_file("two.md")
git_in("merge", "-q", "--no-ff", "-m", "merge", "pr")
old_wd <- setwd(stale_dir)
merge_ref <- "refs/pull/1/merge"
check("The event's base commit becomes the merge ref's first parent",
      identical(current_base(stale_sha, merge_ref), tip_sha))
for (ref in c("main~1", "HEAD^1", "", head_sha)) {
  check(sprintf("The ref '%s' is used as given", substr(ref, 1L, 7L)),
        identical(current_base(ref, merge_ref), ref))
}
check("On a push the ref is used as given",
      identical(current_base(stale_sha, "refs/heads/main"), stale_sha))
git_in("checkout", "-q", "pr")
check("Off the merge ref the ref is used as given",
      identical(current_base(stale_sha, merge_ref), stale_sha))
setwd(old_wd)
unlink(stale_dir, recursive = TRUE)

cat("\nAll check-ai-tells tests passed successfully.\n")
