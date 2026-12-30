#!/usr/bin/env Rscript

# Unit tests for check-bibliography-dois (gha#982)

options(check_bibliography_dois.testing = TRUE)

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
check_script <- file.path(repo_root, "check-bibliography-dois", "check-bibliography-dois.R")
if (!file.exists(check_script)) {
  # If run from within check-bibliography-dois/tests/
  repo_root <- dirname(dirname(normalizePath(getwd())))
  check_script <- file.path(repo_root, "check-bibliography-dois", "check-bibliography-dois.R")
}

# Find r-test-helpers.R
helpers_path <- NULL
for (p in c(
  file.path(repo_root, ".github", "workflows", "scripts", "tests", "r-test-helpers.R"),
  file.path(getwd(), ".github", "workflows", "scripts", "tests", "r-test-helpers.R"),
  file.path(getwd(), "..", "..", ".github", "workflows", "scripts", "tests", "r-test-helpers.R")
)) {
  if (file.exists(p)) {
    helpers_path <- p
    break
  }
}

if (is.null(helpers_path)) {
  stop("Could not locate r-test-helpers.R")
}

source(helpers_path)
source(check_script)

make_mock_response <- function(status_code) {
  structure(list(status_code = as.integer(status_code)), class = "response")
}

cat("Running check-bibliography-dois unit tests...\n")

# Test 1: 200 OK -> valid immediately
call_count <- 0
mock_get_200 <- function(...) {
  call_count <<- call_count + 1
  make_mock_response(200)
}
res_200 <- validate_doi_url("10.1201/9781315182780", backoff_base_sec = 0, http_get = mock_get_200)
check("200 OK is_valid", res_200$is_valid, TRUE)
check("200 OK warning is NULL", is.null(res_200$warning), TRUE)
check("200 OK error is NULL", is.null(res_200$error), TRUE)
check("200 OK call count", call_count, 1)

# Test 1b: 202 Accepted (some publishers answer this) -> valid immediately
call_count <- 0
mock_get_202 <- function(...) {
  call_count <<- call_count + 1
  make_mock_response(202)
}
res_202 <- validate_doi_url("10.1201/9781315182780", backoff_base_sec = 0, http_get = mock_get_202)
check("202 Accepted is_valid", res_202$is_valid, TRUE)
check("202 Accepted warning is NULL", is.null(res_202$warning), TRUE)
check("202 Accepted error is NULL", is.null(res_202$error), TRUE)
check("202 Accepted call count", call_count, 1)

# Test 2: 403 Forbidden (paywalled) -> valid immediately
call_count <- 0
mock_get_403 <- function(...) {
  call_count <<- call_count + 1
  make_mock_response(403)
}
res_403 <- validate_doi_url("10.1201/9781315182780", backoff_base_sec = 0, http_get = mock_get_403)
check("403 is_valid", res_403$is_valid, TRUE)
check("403 warning is NULL", is.null(res_403$warning), TRUE)
check("403 error is NULL", is.null(res_403$error), TRUE)
check("403 call count", call_count, 1)

# Test 3: 405 Method Not Allowed -> valid immediately
call_count <- 0
mock_get_405 <- function(...) {
  call_count <<- call_count + 1
  make_mock_response(405)
}
res_405 <- validate_doi_url("10.1201/9781315182780", backoff_base_sec = 0, http_get = mock_get_405)
check("405 is_valid", res_405$is_valid, TRUE)
check("405 warning is NULL", is.null(res_405$warning), TRUE)
check("405 error is NULL", is.null(res_405$error), TRUE)
check("405 call count", call_count, 1)

# Test 4: 404 Not Found -> invalid immediately, no retry
call_count <- 0
mock_get_404 <- function(...) {
  call_count <<- call_count + 1
  make_mock_response(404)
}
res_404 <- validate_doi_url("10.1201/9781315182780", backoff_base_sec = 0, http_get = mock_get_404)
check("404 is_valid", res_404$is_valid, FALSE)
check("404 warning is NULL", is.null(res_404$warning), TRUE)
check("404 error message", res_404$error, "DOI URL returned status 404")
# One doi.org request (no retry) plus one Crossref lookup (gha#1017).
check("404 call count (no retry)", call_count, 2)

# Test 4b (gha#1017): the landing page 404s but Crossref knows the DOI ->
# valid with a not-verified warning rather than an error.
urls_seen <- character(0)
mock_get_landing_404_crossref_200 <- function(url, ...) {
  urls_seen <<- c(urls_seen, url)
  if (grepl("^https://api\\.crossref\\.org/works/", url)) {
    make_mock_response(200)
  } else {
    make_mock_response(404)
  }
}
res_landing_404 <- validate_doi_url("10.1017/9781108539890", backoff_base_sec = 0, http_get = mock_get_landing_404_crossref_200)
check("landing 404 + Crossref 200 is_valid", res_landing_404$is_valid, TRUE)
check("landing 404 + Crossref 200 error is NULL", is.null(res_landing_404$error), TRUE)
check("landing 404 + Crossref 200 warns", grepl("registered with Crossref", res_landing_404$warning), TRUE)
check("landing 404 asks Crossref for the same DOI",
      "https://api.crossref.org/works/10.1017/9781108539890" %in% urls_seen, TRUE)

# Test 4c (gha#1017): a Crossref lookup that errors is not evidence either.
mock_get_landing_404_crossref_error <- function(url, ...) {
  if (grepl("crossref", url)) stop("network down")
  make_mock_response(404)
}
res_landing_404_err <- validate_doi_url("10.1017/9781108539890", backoff_base_sec = 0, http_get = mock_get_landing_404_crossref_error)
check("landing 404 + Crossref error is_valid", res_landing_404_err$is_valid, FALSE)
check("landing 404 + Crossref error message", res_landing_404_err$error, "DOI URL returned status 404")

# Test 4d (gha#1017): only a 404 consults Crossref; a 410 still fails at once.
call_count <- 0
mock_get_410 <- function(url, ...) {
  call_count <<- call_count + 1
  make_mock_response(if (grepl("crossref", url)) 200 else 410)
}
res_410 <- validate_doi_url("10.1017/9781108539890", backoff_base_sec = 0, http_get = mock_get_410)
check("410 is_valid", res_410$is_valid, FALSE)
check("410 call count (no Crossref lookup)", call_count, 1)

# Test 4e (Morrison-Lab/mds#958): the landing page answers 406 Not Acceptable
# and Crossref knows the DOI -> valid, with no warning, after one request each.
call_count <- 0
urls_seen <- character(0)
mock_get_406_crossref_200 <- function(url, ...) {
  call_count <<- call_count + 1
  urls_seen <<- c(urls_seen, url)
  is_crossref <- grepl("^https://api\\.crossref\\.org/works/", url)
  make_mock_response(if (is_crossref) 200 else 406)
}
res_406 <- validate_doi_url(
  "10.2307/2344614",
  backoff_base_sec = 0,
  http_get = mock_get_406_crossref_200
)
check("406 + Crossref 200 is_valid", res_406$is_valid, TRUE)
check("406 + Crossref 200 warning is NULL", is.null(res_406$warning), TRUE)
check("406 + Crossref 200 error is NULL", is.null(res_406$error), TRUE)
check("406 + Crossref 200 call count", call_count, 2)
check(
  "406 asks Crossref for the same DOI",
  "https://api.crossref.org/works/10.2307/2344614" %in% urls_seen,
  TRUE
)

# Test 4f (Morrison-Lab/mds#958): a 406 for a DOI Crossref does not know fails.
call_count <- 0
mock_get_406_crossref_404 <- function(url, ...) {
  call_count <<- call_count + 1
  is_crossref <- grepl("^https://api\\.crossref\\.org/works/", url)
  make_mock_response(if (is_crossref) 404 else 406)
}
res_406_unknown <- validate_doi_url(
  "10.2307/0000000",
  backoff_base_sec = 0,
  http_get = mock_get_406_crossref_404
)
check("406 + Crossref 404 is_valid", res_406_unknown$is_valid, FALSE)
check(
  "406 + Crossref 404 error message",
  res_406_unknown$error,
  "DOI URL returned status 406"
)
check(
  "406 + Crossref 404 warning is NULL",
  is.null(res_406_unknown$warning),
  TRUE
)
check("406 + Crossref 404 call count (no retry)", call_count, 2)

# Test 4g (Morrison-Lab/mds#958): a 406 while Crossref answers 503 can neither
# confirm nor deny the DOI -> valid with a not-verified warning, as a 5xx is.
mock_get_406_crossref_503 <- function(url, ...) {
  is_crossref <- grepl("^https://api\\.crossref\\.org/works/", url)
  make_mock_response(if (is_crossref) 503 else 406)
}
res_406_na <- validate_doi_url(
  "10.2307/2344614",
  backoff_base_sec = 0,
  http_get = mock_get_406_crossref_503
)
check("406 + Crossref 503 is_valid", res_406_na$is_valid, TRUE)
check("406 + Crossref 503 error is NULL", is.null(res_406_na$error), TRUE)
check(
  "406 + Crossref 503 warns",
  grepl("not verified", res_406_na$warning),
  TRUE
)

# Test 5: 503 Service Unavailable on attempt 1, 200 on attempt 2 -> retries and succeeds
call_count <- 0
mock_get_503_then_200 <- function(...) {
  call_count <<- call_count + 1
  if (call_count == 1) {
    make_mock_response(503)
  } else {
    make_mock_response(200)
  }
}
res_retry_503 <- validate_doi_url("10.1201/9781315182780", backoff_base_sec = 0, http_get = mock_get_503_then_200)
check("503-then-200 is_valid", res_retry_503$is_valid, TRUE)
check("503-then-200 warning is NULL", is.null(res_retry_503$warning), TRUE)
check("503-then-200 error is NULL", is.null(res_retry_503$error), TRUE)
check("503-then-200 call count", call_count, 2)

# Test 6: 429 Too Many Requests on attempt 1, 200 on attempt 2 -> retries and succeeds
call_count <- 0
mock_get_429_then_200 <- function(...) {
  call_count <<- call_count + 1
  if (call_count == 1) {
    make_mock_response(429)
  } else {
    make_mock_response(200)
  }
}
res_retry_429 <- validate_doi_url("10.1201/9781315182780", backoff_base_sec = 0, http_get = mock_get_429_then_200)
check("429-then-200 is_valid", res_retry_429$is_valid, TRUE)
check("429-then-200 warning is NULL", is.null(res_retry_429$warning), TRUE)
check("429-then-200 error is NULL", is.null(res_retry_429$error), TRUE)
check("429-then-200 call count", call_count, 2)

# Test 6b: Persistent 429 across all attempts -> a rate limit is a warning, not a failure
call_count <- 0
mock_get_persistent_429 <- function(...) {
  call_count <<- call_count + 1
  make_mock_response(429)
}
res_persistent_429 <- validate_doi_url("10.1201/9781315182780", backoff_base_sec = 0, http_get = mock_get_persistent_429)
check("persistent 429 is_valid (downgraded to warning)", res_persistent_429$is_valid, TRUE)
check("persistent 429 error is NULL", is.null(res_persistent_429$error), TRUE)
check("persistent 429 has warning", !is.null(res_persistent_429$warning), TRUE)
check("persistent 429 call count", call_count, 3)

# Test 6c: doi.org unreachable (error) and Crossref rate-limited -> warning, not failure
mock_get_doi_error_crossref_429 <- function(url, ...) {
  if (grepl("api.crossref.org", url, fixed = TRUE)) make_mock_response(429) else stop("connection refused")
}
res_doi_error_crossref_429 <- validate_doi_url("10.1201/9781315182780", backoff_base_sec = 0, http_get = mock_get_doi_error_crossref_429)
check("doi.org error + Crossref 429 is_valid (warning)", res_doi_error_crossref_429$is_valid, TRUE)
check("doi.org error + Crossref 429 has warning", !is.null(res_doi_error_crossref_429$warning), TRUE)

# Test 6d: doi.org 404 with Crossref rate-limited still fails (Crossref cannot confirm the DOI)
mock_get_404_crossref_429 <- function(url, ...) {
  if (grepl("api.crossref.org", url, fixed = TRUE)) make_mock_response(429) else make_mock_response(404)
}
res_404_crossref_429 <- validate_doi_url("10.1201/9781315182780", backoff_base_sec = 0, http_get = mock_get_404_crossref_429)
check("doi.org 404 + Crossref 429 is_valid", res_404_crossref_429$is_valid, FALSE)

# Test 7: Persistent 503 across all 3 attempts -> downgraded to warning!
call_count <- 0
mock_get_persistent_503 <- function(...) {
  call_count <<- call_count + 1
  make_mock_response(503)
}
res_persistent_503 <- validate_doi_url("10.1201/9781315182780", backoff_base_sec = 0, http_get = mock_get_persistent_503)
check("persistent 503 is_valid (downgraded to warning)", res_persistent_503$is_valid, TRUE)
check("persistent 503 error is NULL", is.null(res_persistent_503$error), TRUE)
check("persistent 503 has warning", !is.null(res_persistent_503$warning), TRUE)
check("persistent 503 warning text",
      res_persistent_503$warning,
      "DOI URL returned status 503 after 3 attempts (resolver unavailable, not verified)")
check("persistent 503 call count", call_count, 3)

# Test 8: Persistent 500 across all 3 attempts -> downgraded to warning!
call_count <- 0
mock_get_persistent_500 <- function(...) {
  call_count <<- call_count + 1
  make_mock_response(500)
}
res_persistent_500 <- validate_doi_url("10.1201/9781315182780", backoff_base_sec = 0, http_get = mock_get_persistent_500)
check("persistent 500 is_valid (downgraded to warning)", res_persistent_500$is_valid, TRUE)
check("persistent 500 error is NULL", is.null(res_persistent_500$error), TRUE)
check("persistent 500 has warning", !is.null(res_persistent_500$warning), TRUE)
check("persistent 500 warning text",
      res_persistent_500$warning,
      "DOI URL returned status 500 after 3 attempts (resolver unavailable, not verified)")
check("persistent 500 call count", call_count, 3)

# Test 9: Network timeout across all 3 attempts, Crossref also unreachable
# -> error (fail closed: nothing confirms the DOI)
call_count <- 0
mock_get_timeout <- function(...) {
  call_count <<- call_count + 1
  stop("Connection timed out after 30 seconds")
}
res_timeout <- validate_doi_url("10.1201/9781315182780", backoff_base_sec = 0, http_get = mock_get_timeout)
check("timeout is_valid", res_timeout$is_valid, FALSE)
check("timeout warning is NULL", is.null(res_timeout$warning), TRUE)
check("timeout has error", grepl("Connection timed out", res_timeout$error), TRUE)
check("timeout call count (3 doi.org + 1 Crossref)", call_count, 4)

# Test 9b: Persistent timeout on doi.org, Crossref knows the DOI -> warning
call_count <- 0
mock_get_timeout_crossref_200 <- function(url, ...) {
  call_count <<- call_count + 1
  if (grepl("api.crossref.org", url, fixed = TRUE)) {
    make_mock_response(200)
  } else {
    stop("Connection timed out after 30 seconds")
  }
}
res_timeout_cr <- validate_doi_url("10.1214/aoms/1177732360", backoff_base_sec = 0, http_get = mock_get_timeout_crossref_200)
check("timeout+Crossref-200 is_valid", res_timeout_cr$is_valid, TRUE)
check("timeout+Crossref-200 error is NULL", is.null(res_timeout_cr$error), TRUE)
check("timeout+Crossref-200 warning text",
      grepl("registered with Crossref, but doi.org was unreachable after 3 attempts", res_timeout_cr$warning),
      TRUE)
check("timeout+Crossref-200 call count", call_count, 4)

# Test 9c: Persistent timeout on doi.org, Crossref answers 404 -> error
mock_get_timeout_crossref_404 <- function(url, ...) {
  if (grepl("api.crossref.org", url, fixed = TRUE)) {
    make_mock_response(404)
  } else {
    stop("Connection timed out after 30 seconds")
  }
}
res_timeout_cr404 <- validate_doi_url("10.1214/aoms/1177732360", backoff_base_sec = 0, http_get = mock_get_timeout_crossref_404)
check("timeout+Crossref-404 is_valid", res_timeout_cr404$is_valid, FALSE)
check("timeout+Crossref-404 has error", grepl("Connection timed out", res_timeout_cr404$error), TRUE)

# Test 10: Network error on attempt 1, 200 on attempt 2 -> retries and succeeds
call_count <- 0
mock_get_error_then_200 <- function(...) {
  call_count <<- call_count + 1
  if (call_count == 1) {
    stop("Resolving timed out")
  } else {
    make_mock_response(200)
  }
}
res_retry_error <- validate_doi_url("10.1201/9781315182780", backoff_base_sec = 0, http_get = mock_get_error_then_200)
check("error-then-200 is_valid", res_retry_error$is_valid, TRUE)
check("error-then-200 warning is NULL", is.null(res_retry_error$warning), TRUE)
check("error-then-200 error is NULL", is.null(res_retry_error$error), TRUE)
check("error-then-200 call count", call_count, 2)

# Test 11: Invalid DOI format -> immediate error, no HTTP call
call_count <- 0
mock_get_should_not_call <- function(...) {
  call_count <<- call_count + 1
  make_mock_response(200)
}
res_invalid_format <- validate_doi_url("not-a-valid-doi", backoff_base_sec = 0, http_get = mock_get_should_not_call)
check("invalid DOI format is_valid", res_invalid_format$is_valid, FALSE)
check("invalid DOI format warning is NULL", is.null(res_invalid_format$warning), TRUE)
check("invalid DOI format error", res_invalid_format$error, "Invalid DOI format: not-a-valid-doi")
check("invalid DOI format call count", call_count, 0)

# Test 12: check_doi_field checks
entry_book_with_doi <- list(CATEGORY = "book", BIBTEXKEY = "dobson4e", DOI = "10.1201/9781315182780")
check("book with DOI has_doi", check_doi_field(entry_book_with_doi)$has_doi, TRUE)

entry_book_missing_doi <- list(CATEGORY = "book", BIBTEXKEY = "dobson4e", DOI = "")
check("book missing DOI has_doi", check_doi_field(entry_book_missing_doi)$has_doi, FALSE)

entry_misc_without_doi <- list(CATEGORY = "misc", BIBTEXKEY = "misc_entry")
check("misc without DOI has_doi", check_doi_field(entry_misc_without_doi)$has_doi, TRUE)

# Test 13 (gha#3244): a key defined twice in one file is reported.
write_bib <- function(...) {
  path <- tempfile(fileext = ".bib")
  writeLines(c(...), path)
  path
}
wiki <- c("@misc{wiki_bayes,", "  title = {Bayes},", "  year = {2026}", "}")

# 13a: identical copies, written with different spacing and a comment between.
same_copies <- write_bib(
  wiki, "", "% an old note", "@misc{wiki_bayes, title = {Bayes},   year = {2026} }"
)
check(
  "identical copies are named with both lines",
  find_repeated_keys(same_copies),
  paste0(
    "Key 'wiki_bayes' is defined 2 times in ", same_copies, ", on lines 1, 7. ",
    "The copies are the same: delete all but one."
  )
)
# 13b: copies that differ only in a field's second line, after an `@` that
# starts no entry.
long_title <- function(end) {
  c("@misc{wiki_bayes,", "  note = {talk @ JSM},", "  title = {Bayes", paste0("    ", end, "}"), "}")
}
different_copies <- write_bib(long_title("theorem"), long_title("rule"))
check(
  "different copies are reported as different",
  grepl("on lines 1, 6\\. The copies differ", find_repeated_keys(different_copies)),
  TRUE
)
# 13c: the same key in two separate files is allowed.
check("one copy in each of two files", find_repeated_keys(write_bib(wiki)), character(0))
# 13d: these repeat a word after the brace, but none repeats a key.
no_repeat <- write_bib(
  "@string{jasa={JASA, US}}", "@string{jasa={JASA, US}}",
  "@comment{wiki_bayes, old}", "@comment{wiki_bayes, old}",
  "@preamble{a, b}", "@preamble{a, b}",
  wiki, "% @misc{wiki_bayes,", "@misc{Wiki_Bayes, note = {see @misc{wiki_bayes, x}}}"
)
check("strings, comments and case do not repeat a key", find_repeated_keys(no_repeat), character(0))
check("a file with no entries", find_repeated_keys(write_bib("% empty")), character(0))
# 13d2: an `@` that opens a line inside a value starts no entry, so the titles
# after it are compared.
note_first <- function(note, title) {
  c("@misc{wiki_bayes,", note, paste0("  title = {", title, "}"), "}")
}
posts <- list(
  c("  note = {Posted by", "@user on X},"),
  c("  note = {Copied from", "@misc{other, x}},")
)
for (post in posts) {
  check(
    paste("copies that differ after the line", post[2]),
    grepl("The copies differ", find_repeated_keys(write_bib(note_first(post, "One"), note_first(post, "Two")))),
    TRUE
  )
}
# 13d2b: an escaped brace closes nothing, so the titles after it are compared.
escaped <- c("  note = {a \\} b},")
check(
  "copies that differ after an escaped brace",
  grepl("The copies differ", find_repeated_keys(write_bib(note_first(escaped, "One"), note_first(escaped, "Two")))),
  TRUE
)
# 13d3: text between two copies is not part of either.
check(
  "a comment with braces between identical copies",
  grepl("same", find_repeated_keys(write_bib(wiki, "% added by {Ann} (2024)", wiki))),
  TRUE
)
# 13d4: a parenthesis opens no entry, in or out of a value.
for (mention in list(c("@misc{thanks, note = {Thanks to", "@ann (for help}}"), "@ann (for help")) {
  check(
    paste("copies between", mention[length(mention)], "and a later parenthesis"),
    grepl("defined 2 times", find_repeated_keys(write_bib(mention, wiki, wiki, "@misc{other, title = {(x)}}"))),
    TRUE
  )
}
check(
  "a key after a parenthesis is not a copy",
  find_repeated_keys(write_bib("@misc(wiki_bayes, title = {x})", wiki)),
  character(0)
)
# 13d5: a copy inside a comment block does not count, and Pandoc skips it too.
check(
  "a copy inside a comment block",
  find_repeated_keys(write_bib("@comment{", wiki, "}", wiki)),
  character(0)
)
# 13d6: an entry that never closes does not hide the ones after it.
check(
  "an entry that never closes",
  grepl("on lines 3, 7", find_repeated_keys(write_bib("@misc{open,", "  title = {Open", wiki, wiki))),
  TRUE
)
open_entry <- c("@misc{open,", "  title = {Open},")
check(
  "an entry that never closes ends at the next one",
  grepl("The copies are the same", find_repeated_keys(write_bib(open_entry, wiki, open_entry))),
  TRUE
)
# 13d7: a Latin-1 file, whose bytes are not UTF-8.
latin1_copies <- function(first, second) {
  path <- tempfile(fileext = ".bib")
  entry <- function(byte) c(charToRaw("@misc{muller, author = {M"), as.raw(byte), charToRaw("ller}}\n"))
  writeBin(c(entry(first), entry(second)), path)
  find_repeated_keys(path)
}
check("a Latin-1 file", grepl("on lines 1, 2\\. The copies are the same", latin1_copies(0xfc, 0xfc)), TRUE)
check("copies that differ in a Latin-1 letter", grepl("The copies differ", latin1_copies(0xfc, 0xf6)), TRUE)
# 13d8: a byte order mark or a no-break space before an entry, in each locale,
# since readLines() drops the mark in a UTF-8 one only.
old_locale <- Sys.getlocale("LC_CTYPE")
for (locale in c("C", "C.UTF-8")) {
  invisible(Sys.setlocale("LC_CTYPE", locale))
  for (before in list(c(0xef, 0xbb, 0xbf), c(0xc2, 0xa0))) {
    marked <- tempfile(fileext = ".bib")
    writeBin(c(as.raw(before), charToRaw("@misc{a, t={x}}\n@misc{a, t={x}}\n")), marked)
    check(
      paste("before the entry:", paste(as.hexmode(before), collapse = " "), "in", locale),
      grepl("on lines 1, 2\\.", find_repeated_keys(marked)),
      TRUE
    )
  }
}
invisible(Sys.setlocale("LC_CTYPE", old_locale))
# 13e: three copies are one message.
check(
  "three copies",
  grepl("defined 3 times .* on lines 1, 5, 9", find_repeated_keys(write_bib(wiki, wiki, wiki))),
  TRUE
)
# 13f: the whole-file check counts the repeated key, for an entry type whose DOI
# it does not read, as a warning, or as an error when asked. It makes no request.
call_count <- 0
for (fail in c(FALSE, TRUE)) {
  res_repeated <- check_bibliography_file(
    same_copies,
    fail_on_repeated_keys = fail,
    http_get = mock_get_should_not_call,
    backoff_base_sec = 0
  )
  mode <- if (fail) "failing" else "warning"
  check(paste("errors when", mode), res_repeated$errors_count, as.integer(fail))
  check(paste("warnings when", mode), res_repeated$warnings_count, as.integer(!fail))
}
check("a repeated key needs no request", call_count, 0)
check(
  "a repeated key only warns by default",
  check_bibliography_file(same_copies)$errors_count,
  0L
)
# 13g: the script exits 1 for a repeated key only with the flag.
this_script <- sub("^--file=", "", grep("^--file=", commandArgs(), value = TRUE))
exit_status <- function(...) {
  suppressWarnings(system2(
    file.path(R.home("bin"), "Rscript"),
    c(shQuote(file.path(dirname(this_script), "..", "check-bibliography-dois.R")), ..., shQuote(same_copies)),
    stdout = FALSE
  ))
}
check("exit status by default", exit_status(), 0L)
check("exit status with the flag", exit_status("--fail-on-repeated-keys"), 1L)

cat("All check-bibliography-dois R unit tests passed!\n")
