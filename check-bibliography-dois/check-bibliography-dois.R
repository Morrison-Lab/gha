#!/usr/bin/env Rscript
# check-one-function-per-file: allow-multiple
# Check bibliography files for DOI requirements:
# 1. Every book and article must have a DOI field
# 2. Every DOI must resolve to a valid URL
# 3. Reference information must match the document at the DOI URL
# 4. No file may define a key twice, whatever the entry's type
#    (a warning, unless --fail-on-repeated-keys is given)
#
# Keys listed in the BIB_EXCLUDE_KEYS environment variable (space/comma
# separated) are skipped by checks 1 to 3 -- use this for older works that
# have no DOI.

suppressPackageStartupMessages({
  library(bib2df)
  library(httr)
  library(jsonlite)
  library(stringr)
})

# User agent to use for HTTP requests (realistic Chrome browser string)
USER_AGENT <- "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"

# BibTeX keys to skip, read from the environment (space/comma separated).
EXCLUDED_KEYS <- {
  raw <- Sys.getenv("BIB_EXCLUDE_KEYS", "")
  keys <- trimws(unlist(strsplit(raw, "[,[:space:]]+")))
  keys[keys != ""]
}

#' Parse BibTeX file and extract entries
#'
#' @param filepath Path to BibTeX file
#' @return Data frame of bibliography entries
parse_bibtex_file <- function(filepath) {
  tryCatch({
    bib_df <- bib2df(filepath)
    return(bib_df)
  }, error = function(e) {
    cat(sprintf("Error parsing BibTeX file: %s\n", e$message))
    return(NULL)
  })
}

#' Check if entry has a DOI field
#'
#' @param entry Single bibliography entry (row from data frame)
#' @return List with has_doi (logical) and error_message (string or NULL)
check_doi_field <- function(entry) {
  entry_type <- tolower(entry$CATEGORY)
  entry_key <- entry$BIBTEXKEY

  if (entry_type %in% c("book", "article")) {
    if (!("DOI" %in% names(entry)) || is.na(entry$DOI) || entry$DOI == "") {
      return(list(
        has_doi = FALSE,
        error = sprintf("Entry '%s' (%s) is missing DOI field", entry_key, entry_type)
      ))
    }
  }

  return(list(has_doi = TRUE, error = NULL))
}

#' Locate the braces of a BibTeX file
#'
#' @param text The whole file as one string
#' @return Data frame of every unescaped brace: its position `at`, and the `depth`
#'   after it
locate_braces <- function(text) {
  # Pandoc prints an escaped brace, `\{`, as text, so it opens nothing.
  unescaped_brace <- "(?<!\\\\)(?:\\\\\\\\)*[{}]"
  braces <- data.frame(at = str_locate_all(text, unescaped_brace)[[1]][, "end"])
  braces$depth <- cumsum(ifelse(str_sub(text, braces$at, braces$at) == "{", 1, -1))
  braces
}

#' Find where a BibTeX entry closes
#'
#' @param opener Position of the entry's opening brace
#' @param braces Data frame that [locate_braces()] returns
#' @return Position of the closing brace, or NA when the entry never closes
find_entry_end <- function(opener, braces) {
  own_depth <- braces$depth[match(opener, braces$at)]
  braces$at[which(braces$at > opener & braces$depth < own_depth)[1]]
}

#' Locate where each entry of a BibTeX file starts and ends
#'
#' An entry starts on a line whose first visible character is `@`, the rule
#' [bib2df::bib2df()] uses, and runs to the brace that closes it, so an `@`
#' that opens a line inside a value starts no entry. An entry that never closes
#' runs to the next one.
#' An entry in parentheses is not read, since Pandoc rejects a file with one.
#'
#' @inheritParams locate_braces
#' @return Data frame with one row per entry: the positions of its `start` and
#'   `end`
locate_spans <- function(text) {
  heads <- str_locate_all(
    text,
    regex("^\\h*@\\s*[[:alnum:]]+\\s*\\{", multiline = TRUE)
  )[[1]]
  closes <- vapply(heads[, "end"], find_entry_end, numeric(1), braces = locate_braces(text))
  inside_another <- heads[, "start"] < c(0, cummax(ifelse(is.na(closes), 0, closes)))[seq_len(nrow(heads))]
  heads <- heads[!inside_another, , drop = FALSE]
  closes <- closes[!inside_another]
  next_start <- c(heads[-1, "start"] - 1, nchar(text))
  closes[is.na(closes)] <- next_start[is.na(closes)]
  data.frame(start = heads[, "start"], end = closes)
}

#' Read the entries of a BibTeX file
#'
#' `@string`, `@preamble` and `@comment` hold no key, so they are left out.
#'
#' @inheritParams parse_bibtex_file
#' @return Data frame with one row per entry: its `key`, the `line` it starts
#'   on, and its `text` with every run of white space written as one space
locate_entries <- function(filepath) {
  # A byte that is not UTF-8, as in a Latin-1 file, becomes its code.
  lines <- iconv(readLines(filepath, warn = FALSE), "UTF-8", "UTF-8", sub = "byte")
  # In a locale that is not UTF-8, readLines() keeps a byte order mark.
  lines <- str_remove(lines, "^\\x{feff}")
  text <- paste(lines, collapse = "\n")
  line_starts <- cumsum(c(1, nchar(lines) + 1))

  spans <- locate_spans(text)
  bodies <- str_squish(str_sub(text, spans$start, spans$end))
  parts <- str_match(bodies, "^@\\s*([[:alnum:]]+)\\s*\\{\\s*([^,\\s]+)\\s*,")
  has_key <- !is.na(parts[, 3]) &
    !(tolower(parts[, 2]) %in% c("string", "preamble", "comment"))
  data.frame(
    key = parts[has_key, 3],
    line = findInterval(spans$start[has_key], line_starts),
    text = bodies[has_key]
  )
}

#' Describe each key that a BibTeX file defines more than once
#'
#' Pandoc shows the last copy and says nothing about the others, so an edit to
#' an earlier copy never reaches the page. Keys are compared as Pandoc compares
#' them: `Smith2020` and `smith2020` are two keys.
#'
#' @inheritParams parse_bibtex_file
#' @return Character vector with one message per repeated key
find_repeated_keys <- function(filepath) {
  entries <- locate_entries(filepath)
  repeated <- unique(entries$key[duplicated(entries$key)])
  vapply(repeated, function(key) {
    copies <- entries[entries$key == key, ]
    same <- length(unique(copies$text)) == 1
    sprintf(
      "Key '%s' is defined %d times in %s, on lines %s. %s",
      key, nrow(copies), filepath, paste(copies$line, collapse = ", "),
      if (same) {
        "The copies are the same: delete all but one."
      } else {
        "The copies differ, and Pandoc uses the last: keep the correct one."
      }
    )
  }, character(1), USE.NAMES = FALSE)
}

#' Validate that a DOI resolves to a valid URL
#'
#' @param doi DOI string
#' @param retry_on_network_error Whether to retry on network errors (default TRUE)
#' @param max_attempts Maximum number of attempts (default 3 if retry_on_network_error, else 1)
#' @param backoff_base_sec Base wait time in seconds for exponential backoff (default 2)
#' @param http_get HTTP GET function to use (default httr::GET)
#' @return List with is_valid, warning, error, and status_code
validate_doi_url <- function(doi,
                             retry_on_network_error = TRUE,
                             max_attempts = if (retry_on_network_error) 3 else 1,
                             backoff_base_sec = 2,
                             http_get = GET) {
  # Clean up DOI
  doi <- trimws(doi)

  # Extract just the DOI identifier
  doi_match <- str_extract(doi, "10\\.\\d+/[^\\s]+")

  if (is.na(doi_match)) {
    return(list(
      is_valid = FALSE,
      warning = NULL,
      error = sprintf("Invalid DOI format: %s", doi),
      status_code = NULL
    ))
  }

  doi_identifier <- doi_match
  doi_url <- sprintf("https://doi.org/%s", doi_identifier)

  last_status_code <- NULL
  last_error_message <- NULL

  for (attempt in 1:max_attempts) {
    if (attempt > 1) {
      if (backoff_base_sec > 0) {
        # Exponential backoff: 2, 4 seconds (for default base=2)
        wait_time <- 2^(attempt - 2) * backoff_base_sec
        cat(sprintf("    Retrying after %d seconds (attempt %d/%d)...\n", wait_time, attempt, max_attempts))
        Sys.sleep(wait_time)
      } else {
        cat(sprintf("    Retrying (attempt %d/%d)...\n", attempt, max_attempts))
      }
    }

    step_status_code <- NULL
    step_error_message <- NULL

    step_result <- tryCatch({
      response <- http_get(
        doi_url,
        timeout(30),
        user_agent(USER_AGENT)
      )

      code <- status_code(response)
      step_status_code <- code

      if (code >= 200 && code <= 299) {
        # Any 2xx means the DOI resolved (some publishers answer 202).
        return(list(
          is_valid = TRUE,
          warning = NULL,
          error = NULL,
          status_code = code
        ))
      } else if (code == 403 || code == 405) {
        # 403: DOI resolved but publisher requires authentication (paywalled).
        # 405: Publisher rejects the GET method for bot requests.
        # Both mean the DOI is valid -- treat as success.
        return(list(
          is_valid = TRUE,
          warning = NULL,
          error = NULL,
          status_code = code
        ))
      } else if (code == 406) {
        # Issue 958 in Morrison-Lab/mds. The landing page refused the
        # runner's request with 406 Not Acceptable (JSTOR did this for
        # 10.2307/2344614 from 2026-12-04, while a cloud session got 200 for
        # the same DOI). Unlike 403 and 405, a 406 passes only on evidence
        # that the DOI is real: Crossref knowing it passes cleanly, Crossref
        # answering 429 or 5xx passes with the not-verified warning a 5xx
        # gets, and Crossref denying it fails.
        registered <- crossref_registered(doi_identifier, http_get)
        if (isTRUE(registered)) {
          return(list(
            is_valid = TRUE,
            warning = NULL,
            error = NULL,
            status_code = code
          ))
        }
        if (is.na(registered)) {
          return(list(
            is_valid = TRUE,
            warning = paste(
              "DOI URL returned status 406 and Crossref could not be",
              "reached to confirm the DOI (not verified)"
            ),
            error = NULL,
            status_code = code
          ))
        }
        return(list(
          is_valid = FALSE,
          warning = NULL,
          error = sprintf("DOI URL returned status %d", code),
          status_code = code
        ))
      } else if (code == 429 || (code >= 500 && code <= 599)) {
        # 429 (rate-limited) or 5xx (resolver/publisher server error): transient
        NULL
      } else if (code == 404 && isTRUE(crossref_registered(doi_identifier, http_get))) {
        # gha#1017: doi.org redirected, but the publisher's landing page
        # answered 404 (Cambridge University Press did this intermittently
        # for registered books). Crossref knowing the DOI is the evidence it
        # is real, so this is the same not-verified warning as a 5xx. A DOI
        # Crossref does not know still fails below.
        return(list(
          is_valid = TRUE,
          warning = "DOI is registered with Crossref, but its landing page returned status 404 (publisher page unavailable, not verified)",
          error = NULL,
          status_code = code
        ))
      } else {
        # 404 or other 4xx (client error): non-transient, fail immediately without retry
        return(list(
          is_valid = FALSE,
          warning = NULL,
          error = sprintf("DOI URL returned status %d", code),
          status_code = code
        ))
      }
    }, error = function(e) {
      step_error_message <<- e$message
      NULL
    })

    if (!is.null(step_result)) {
      return(step_result)
    }

    last_status_code <- step_status_code
    last_error_message <- step_error_message
  }

  # All attempts exhausted
  if (!is.null(last_status_code) &&
        (last_status_code == 429 || (last_status_code >= 500 && last_status_code <= 599))) {
    # If it's still a 5xx or a 429 after retries, report as a warning rather
    # than failure: a rate limit says nothing about whether the DOI is real
    # (psw#369 failed twice on one, in a file the PR did not touch).
    return(list(
      is_valid = TRUE,
      warning = if (last_status_code == 429) {
        sprintf("DOI URL returned status %d after %d attempts (rate-limited, not verified)", last_status_code, max_attempts)
      } else {
        sprintf("DOI URL returned status %d after %d attempts (resolver unavailable, not verified)", last_status_code, max_attempts)
      },
      error = NULL,
      status_code = last_status_code
    ))
  }

  if (!is.null(last_status_code)) {
    return(list(
      is_valid = FALSE,
      warning = NULL,
      error = sprintf("DOI URL returned status %d", last_status_code),
      status_code = last_status_code
    ))
  }

  if (!is.null(last_error_message)) {
    # A persistent transport error (timeout, DNS, TLS) says the resolver or
    # publisher host is unreachable, not that the DOI is wrong. Crossref
    # knowing the DOI is the evidence it is real, so this is the same
    # not-verified warning as a persistent 5xx. A DOI Crossref denies (404 or
    # another 4xx, or a transport error) still fails, so an unreachable network
    # never passes a bad DOI. Crossref answering 429 or 5xx (NA) can neither
    # confirm nor deny the DOI, so that is a not-verified warning too.
    registered <- crossref_registered(doi_identifier, http_get)
    if (isTRUE(registered)) {
      return(list(
        is_valid = TRUE,
        warning = sprintf("DOI is registered with Crossref, but doi.org was unreachable after %d attempts (%s; not verified)", max_attempts, last_error_message),
        error = NULL,
        status_code = NULL
      ))
    }
    if (is.na(registered)) {
      # Crossref answered 429 or 5xx, so it cannot confirm or deny the DOI.
      return(list(
        is_valid = TRUE,
        warning = sprintf("doi.org was unreachable after %d attempts (%s) and Crossref was rate-limited or unavailable (not verified)", max_attempts, last_error_message),
        error = NULL,
        status_code = NULL
      ))
    }
    return(list(
      is_valid = FALSE,
      warning = NULL,
      error = sprintf("Error accessing DOI: %s", last_error_message),
      status_code = NULL
    ))
  }

  return(list(
    is_valid = FALSE,
    warning = NULL,
    error = "Failed after multiple attempts",
    status_code = NULL
  ))
}

#' Whether Crossref has a record for a DOI
#'
#' @param doi_identifier Bare DOI, such as `10.1017/9781108539890`
#' @inheritParams validate_doi_url
#' @return TRUE when the Crossref works endpoint answers 200, NA when it
#'   answers 429 or 5xx (it cannot say either way), FALSE otherwise
crossref_registered <- function(doi_identifier, http_get = GET) {
  api_url <- sprintf("https://api.crossref.org/works/%s", doi_identifier)
  tryCatch({
    code <- status_code(http_get(api_url, timeout(30), user_agent(USER_AGENT)))
    if (code == 200) TRUE else if (code == 429 || (code >= 500 && code <= 599)) NA else FALSE
  # A Crossref timeout or transport error stays FALSE (not registered): the
  # conservative reading, so an unreachable network never passes a bad DOI.
  }, error = function(e) FALSE)
}

#' Get DOI metadata from CrossRef API
#'
#' @inheritParams validate_doi_url
#' @return Metadata list or NULL if failed
get_doi_metadata <- function(doi, http_get = GET) {
  doi <- trimws(doi)
  doi_match <- str_extract(doi, "10\\.\\d+/[^\\s]+")

  if (is.na(doi_match)) {
    return(NULL)
  }

  doi_identifier <- doi_match
  api_url <- sprintf("https://api.crossref.org/works/%s", doi_identifier)

  tryCatch({
    response <- http_get(
      api_url,
      timeout(30),
      user_agent(USER_AGENT)
    )

    if (status_code(response) == 200) {
      data <- fromJSON(content(response, as = "text", encoding = "UTF-8"))
      return(data$message)
    }
  }, error = function(e) {
    # Failed to fetch metadata
  })

  return(NULL)
}

#' Normalize string for comparison
#'
#' @param s String to normalize
#' @return Normalized string
normalize_string <- function(s) {
  if (is.na(s) || s == "") {
    return("")
  }

  # Convert to lowercase, remove punctuation, remove extra whitespace
  s <- tolower(s)
  s <- str_replace_all(s, "[^a-zA-Z0-9\\s]", "")
  s <- str_replace_all(s, "\\s+", " ")
  return(trimws(s))
}

#' Compare BibTeX entry with DOI metadata
#'
#' @param entry Bibliography entry
#' @param metadata CrossRef metadata
#' @return List with match (logical) and warnings (character vector)
compare_metadata <- function(entry, metadata) {
  warnings <- c()

  # Check title
  if (!is.na(entry$TITLE) && !is.null(metadata$title)) {
    bib_title <- normalize_string(entry$TITLE)

    crossref_title <- metadata$title
    if (is.list(crossref_title) && length(crossref_title) > 0) {
      crossref_title <- crossref_title[[1]]
    }
    crossref_title <- normalize_string(as.character(crossref_title))

    # Check word overlap (at least 50%)
    if (bib_title != "" && crossref_title != "") {
      bib_words <- str_split(bib_title, "\\s+")[[1]]
      crossref_words <- str_split(crossref_title, "\\s+")[[1]]

      if (length(bib_words) > 0 && length(crossref_words) > 0) {
        overlap <- length(intersect(bib_words, crossref_words))
        total <- min(length(bib_words), length(crossref_words))

        if (total > 0 && overlap / total < 0.5) {
          warnings <- c(warnings, sprintf(
            "Title mismatch: BibTeX='%s' vs DOI='%s'",
            entry$TITLE, metadata$title
          ))
        }
      }
    }
  }

  # Check author (basic check)
  if (!is.na(entry$AUTHOR) && !is.null(metadata$author)) {
    bib_author <- normalize_string(entry$AUTHOR)

    crossref_authors <- metadata$author
    if (is.data.frame(crossref_authors) && nrow(crossref_authors) > 0) {
      family_names <- crossref_authors$family[!is.na(crossref_authors$family)]

      if (length(family_names) > 0) {
        found_match <- FALSE
        for (name in family_names) {
          norm_name <- normalize_string(name)
          if (norm_name != "" && grepl(norm_name, bib_author)) {
            found_match <- TRUE
            break
          }
        }

        if (!found_match) {
          warnings <- c(warnings, sprintf(
            "Author mismatch: BibTeX='%s' vs DOI authors",
            entry$AUTHOR
          ))
        }
      }
    }
  }

  # Check year
  if (!is.na(entry$YEAR)) {
    bib_year <- as.character(entry$YEAR)

    # Try published-print first, then published-online
    crossref_year <- NULL
    if (!is.null(metadata$`published-print`$`date-parts`)) {
      date_parts <- metadata$`published-print`$`date-parts`
      if (length(date_parts) > 0 && length(date_parts[[1]]) > 0) {
        crossref_year <- as.character(date_parts[[1]][1])
      }
    }

    if (is.null(crossref_year) && !is.null(metadata$`published-online`$`date-parts`)) {
      date_parts <- metadata$`published-online`$`date-parts`
      if (length(date_parts) > 0 && length(date_parts[[1]]) > 0) {
        crossref_year <- as.character(date_parts[[1]][1])
      }
    }

    if (!is.null(crossref_year) && bib_year != crossref_year) {
      warnings <- c(warnings, sprintf(
        "Year mismatch: BibTeX='%s' vs DOI='%s'",
        bib_year, crossref_year
      ))
    }
  }

  return(list(match = TRUE, warnings = warnings))
}

#' Check bibliography file for DOI requirements
#'
#' @param filepath Path to bibliography file
#' @param verify_metadata Whether to verify metadata (default TRUE)
#' @param fail_on_repeated_keys Whether a repeated key is an error rather than
#'   a warning (default FALSE)
#' @inheritParams validate_doi_url
#' @return List with checked_count, errors_count, errors, warnings_count, and warnings
check_bibliography_file <- function(filepath,
                                    verify_metadata = TRUE,
                                    fail_on_repeated_keys = FALSE,
                                    http_get = GET,
                                    backoff_base_sec = 2) {
  cat(sprintf("\nChecking %s...\n", filepath))

  # Exclusion list: BibTeX keys that don't have DOIs
  # (e.g., older books where DOIs aren't available); supplied via BIB_EXCLUDE_KEYS.
  excluded_keys <- EXCLUDED_KEYS

  bib_df <- parse_bibtex_file(filepath)
  if (is.null(bib_df)) {
    return(list(
      checked_count = 0,
      errors_count = 1,
      errors = c("Failed to parse BibTeX file"),
      warnings_count = 0,
      warnings = character(0)
    ))
  }

  repeated <- find_repeated_keys(filepath)
  cat(sprintf("  %s %s\n", if (fail_on_repeated_keys) "❌" else "⚠️ ", repeated), sep = "")
  errors <- if (fail_on_repeated_keys) repeated
  warnings <- if (!fail_on_repeated_keys) repeated
  checked_count <- 0

  for (i in seq_len(nrow(bib_df))) {
    entry <- bib_df[i, ]
    entry_type <- tolower(entry$CATEGORY)

    # Only check books and articles
    if (!(entry_type %in% c("book", "article"))) {
      next
    }

    # Skip excluded entries
    if (entry$BIBTEXKEY %in% excluded_keys) {
      cat(sprintf("  Skipping %s '%s' (in exclusion list)...\n", entry_type, entry$BIBTEXKEY))
      next
    }

    checked_count <- checked_count + 1
    cat(sprintf("  Checking %s '%s'...\n", entry_type, entry$BIBTEXKEY))

    # Add delay before checking to avoid rate limiting
    if (checked_count > 1 && backoff_base_sec > 0) {
      Sys.sleep(1)
    }

    # Check 1: DOI field exists
    doi_check <- check_doi_field(entry)
    if (!doi_check$has_doi) {
      errors <- c(errors, doi_check$error)
      cat(sprintf("    ❌ %s\n", doi_check$error))
      next
    }

    doi <- entry$DOI
    cat(sprintf("    DOI: %s\n", doi))

    # Check 2: DOI URL is valid
    url_check <- validate_doi_url(
      doi,
      http_get = http_get,
      backoff_base_sec = backoff_base_sec
    )
    if (!url_check$is_valid) {
      error_msg <- sprintf("Entry '%s': %s", entry$BIBTEXKEY, url_check$error)
      errors <- c(errors, error_msg)
      cat(sprintf("    ❌ %s\n", error_msg))
      next
    } else if (!is.null(url_check$warning)) {
      warning_msg <- sprintf("Entry '%s': %s", entry$BIBTEXKEY, url_check$warning)
      warnings <- c(warnings, warning_msg)
      cat(sprintf("    ⚠️  %s\n", warning_msg))
    } else {
      cat(sprintf("    ✓ DOI URL is valid (status %d)\n", url_check$status_code))
    }

    # Check 3: Metadata matches (if enabled)
    if (verify_metadata) {
      cat("    Fetching DOI metadata...\n")
      metadata <- get_doi_metadata(doi, http_get = http_get)

      if (!is.null(metadata)) {
        comparison <- compare_metadata(entry, metadata)
        if (length(comparison$warnings) > 0) {
          for (warning in comparison$warnings) {
            warning_msg <- sprintf("Entry '%s': %s", entry$BIBTEXKEY, warning)
            warnings <- c(warnings, warning_msg)
            cat(sprintf("    ⚠️  %s\n", warning))
          }
        } else {
          cat("    ✓ Metadata appears consistent\n")
        }
      } else {
        warning_msg <- sprintf("Entry '%s': Could not fetch metadata from CrossRef API", entry$BIBTEXKEY)
        warnings <- c(warnings, warning_msg)
        cat("    ⚠️  Could not fetch metadata from CrossRef API\n")
      }

      # Small delay to be nice to the API
      if (backoff_base_sec > 0) {
        Sys.sleep(0.5)
      }
    }
  }

  return(list(
    checked_count = checked_count,
    errors_count = length(errors),
    errors = errors,
    warnings_count = length(warnings),
    warnings = warnings
  ))
}

# Main execution
run_doi_validation <- function(args = commandArgs(trailingOnly = TRUE)) {
  # Parse arguments
  no_metadata_check <- "--no-metadata-check" %in% args
  fail_on_repeated_keys <- "--fail-on-repeated-keys" %in% args
  files <- args[!grepl("^--", args)]

  if (length(files) == 0) {
    cat("Usage: check-bibliography-dois.R [--no-metadata-check] [--fail-on-repeated-keys] <file1.bib> [file2.bib ...]\n")
    quit(status = 1)
  }

  total_checked <- 0
  total_warnings <- 0
  all_warnings <- c()
  total_errors <- 0
  all_errors <- c()

  for (filepath in files) {
    if (!file.exists(filepath)) {
      cat(sprintf("Error: File %s does not exist\n", filepath))
      quit(status = 1)
    }

    result <- check_bibliography_file(
      filepath,
      verify_metadata = !no_metadata_check,
      fail_on_repeated_keys = fail_on_repeated_keys
    )
    total_checked <- total_checked + result$checked_count
    total_warnings <- total_warnings + result$warnings_count
    all_warnings <- c(all_warnings, result$warnings)
    total_errors <- total_errors + result$errors_count
    all_errors <- c(all_errors, result$errors)
  }

  # Print summary
  cat("\n")
  cat(paste(rep("=", 70), collapse = ""), "\n")
  cat("SUMMARY\n")
  cat(paste(rep("=", 70), collapse = ""), "\n")
  cat(sprintf("Total entries checked: %d\n", total_checked))
  cat(sprintf("Warnings found: %d\n", total_warnings))
  cat(sprintf("Errors found: %d\n", total_errors))

  if (total_warnings > 0) {
    cat("\nWARNINGS:\n")
    for (warning in all_warnings) {
      cat(sprintf("  • %s\n", warning))
    }
  }

  if (total_errors > 0) {
    cat("\nERRORS:\n")
    for (error in all_errors) {
      cat(sprintf("  • %s\n", error))
    }
    quit(status = 1)
  } else {
    cat("\n✓ All checks passed!\n")
    quit(status = 0)
  }
}

# Only run main execution when directly executed as top-level script, not when sourced
if (sys.nframe() == 0L && !isTRUE(getOption("check_bibliography_dois.testing"))) {
  run_doi_validation()
}
