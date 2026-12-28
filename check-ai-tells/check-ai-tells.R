#!/usr/bin/env Rscript
# check-one-function-per-file: allow-multiple

# Scans Markdown and Quarto prose for AI tell patterns and computes tell density.
# Supports full file scanning or diff-scoped scanning against a base ref (gha#382).

# ── Pattern Catalog ──────────────────────────────────────────────────────────

# The canonical list of AI tells is Principles of Scientific Writing,
# https://morrison-lab.github.io/psw/chapters/avoid-cliches.html
# (source: Morrison-Lab/psw, chapters/avoid-cliches.qmd). This catalog is its
# regex-checkable subset: add a tell to psw first, then here.
# tests/test-check-ai-tells.R checks LEXICAL_TELLS against a psw checkout when
# PSW_AI_TELLS_FILE names that file.

LEXICAL_TELLS <- c(
  "delve", "leverage", "utilize", "seamlessly", "seamless", "robust",
  "holistic", "nuanced", "multifaceted", "intricate", "tapestry",
  "testament", "realm", "landscape", "beacon", "plethora", "myriad",
  "pivotal", "crucial", "paramount", "underscore", "foster", "harness",
  "embark", "unlock", "elevate", "game-changer", "gamechanger",
  "cutting-edge", "state-of-the-art", "ever-evolving", "treasure trove",
  "fast-paced", "in the realm of", "at the heart of", "more than just",
  "shed light", "dive into", "dive in", "deep dive", "actionable",
  "bolster", "meticulous", "groundbreaking", "empower", "streamline",
  "synergy", "pave the way", "at its core", "in essence", "boils down to",
  "key takeaway", "when it comes to", "intersection of"
)

RHETORICAL_PATTERNS <- list(
  list(
    pattern = "(?i)\\b(?:it(?:\\s+is|'s)|this\\s+is)\\s+not\\s+(?:just|only|merely|about)\\b",
    name = "negation-reversal antithesis"
  ),
  list(
    pattern = "(?i)\\b(?:it(?:\\s+is|'s)\\s+worth\\s+noting\\s+that|it(?:\\s+is|'s)\\s+important\\s+to\\s+note|it(?:\\s+is|'s)\\s+essential\\s+to\\s+understand\\s+that)\\b",
    name = "signposting filler"
  ),
  list(
    pattern = "(?i)\\b(?:here(?:'s|\\s+is)\\s+(?:the\\s+thing|why|the\\s+catch)|put\\s+simply|the\\s+short\\s+answer)\\b",
    name = "throat-clearing lead-in"
  ),
  list(
    pattern = "(?i)\\b(?:the|so\\s+the)\\s+(?:result|answer|catch|twist|takeaway|upshot)\\?",
    name = "answered rhetorical question"
  ),
  list(
    pattern = "(?i)\\b(?:let(?:'s|\\s+us)\\s+(?:dive|unpack|explore)|great\\s+question|i\\s+hope\\s+this\\s+helps)\\b",
    name = "assistant chatter"
  ),
  list(
    pattern = "(?i)\\bnot\\s+because\\b[^.!?]*\\bbut\\s+because\\b",
    name = "not-because reframe"
  ),
  list(
    pattern = "(?i)\\bforces?\\s+(?:you|the\\s+reader|us)\\b",
    name = "personified abstraction"
  ),
  list(
    pattern = "(?i),\\s+(?:highlighting|underscoring|showcasing|ensuring\\s+that)\\b",
    name = "editorializing tail"
  ),
  list(
    pattern = "(?i)\\b(?:serves|stands)\\s+as\\s+(?:a|an|the)\\s+(?:bridge|testament|reminder|cornerstone|catalyst|beacon|foundation|gateway|springboard|linchpin)\\b",
    name = "inflated copula"
  ),
  # psw word-choice.qmd, "Avoid vague and metaphorical language": money words
  # and minds for math objects stand in for a precise condition.
  list(
    pattern = "(?i)\\b(?:the\\s+whole\\s+bargain|bargain|pays?\\s+off|pays\\s+for\\s+itself|at\\s+the\\s+(?:price|cost)\\s+of|costs?\\s+(?:us|nothing)|buys?\\s+us|what\\s+(?:it|they|this|that)\\s+(?:costs?|buys?)|(?:strengths|benefits|pros)\\s+and\\s+costs|afford(?:able)?|cheap(?:ly|er)?|that\\s+trade(?![- ]?offs?\\b)|trad(?:e|es|ed|ing)\\s+\\w+\\s+for)\\b",
    name = "commerce metaphor"
  ),
  list(
    pattern = "(?i)\\b(?:derivatives?|gradients?|slopes?|models?|estimators?|approximations?|likelihood|algorithms?|loss)\\s+(?:recommends?|knows?|wants?|believes?|thinks?)\\b",
    name = "personified math object"
  ),
  # A person, a source, or a label can be trustworthy, so only a math object
  # beside the word makes it a tell (gha#2772).
  list(
    pattern = "(?i)\\b(?:derivatives?|gradients?|slopes?|models?|estimators?|estimates?|approximations?|recommendations?|likelihood|algorithms?|loss)\\s+(?:is|are|was|were|becomes?|remains?|stays?)\\s+(?:\\w+\\s+)?trustworthy\\b|\\btrustworthy\\s+(?:derivatives?|gradients?|slopes?|models?|estimators?|estimates?|approximations?|recommendations?|likelihood|algorithms?|loss)\\b",
    name = "personified math object"
  )
)

# "leverage" is a tell as a verb ("to leverage the data"), but a noun in
# statistics ("the leverage of a point", "high-leverage points"). Only
# recognizable noun contexts are exempt, so an unfamiliar context stays flagged:
# a determiner or adjective before it, a link or parenthesis opening before it,
# or a clause end or noun-like continuation after it.
LEVERAGE_NOUN_BEFORE <- paste0(
  "(?i)(?:\\b(?:the|a|an|its|their|each|every|of|high|low|large|larger|largest|",
  "small|smaller|smallest|zero|unit|average|mean|maximum|maximal|leverage)\\s+|[-\\[(\\\\])$"
)
LEVERAGE_NOUN_AFTER <- paste0(
  "(?i)^(?:\\]|\\s*(?:[,.;:)]|$|\\(|(?:values?|points?|scores?|statistics?|",
  "of|h|plot|plots|and\\s+influence|diagnostics?)\\b))"
)

is_noun_leverage <- function(line, start, val) {
  end <- start + nchar(val)
  tolower(val) == "leverage" &&
    (grepl(LEVERAGE_NOUN_BEFORE, substr(line, 1L, start - 1L), perl = TRUE) ||
       grepl(LEVERAGE_NOUN_AFTER, substr(line, end, nchar(line)), perl = TRUE))
}

# "intersection of" is a tell as a metaphor ("the intersection of art and
# technology") but the ordinary name of a set operation (gha#2565). It is exempt
# only when what follows names sets: math, code joined to more code or math, or
# one of the set nouns, after words from a closed list. Anything else stays
# flagged.
SET_WORDS <- paste0(
  "the|a|an|any|all|both|each|every|these|those|its|their|some|two|three|four|",
  "many|several|finitely|countably|infinitely|arbitrary|open|closed|convex|",
  "finite|infinite|nested|empty|nonempty|disjoint|independent"
)
SET_NOUNS <- paste0(
  "sets?|subsets?|supersets?|complements?|unions?|events?|intervals?|",
  "subspaces?|half-?spaces?|hyperplanes?|planes?|lines?|curves?|circles?|",
  "spheres?|balls?|neighborhoods?|sigma-algebras?"
)
# Stand-ins for the math and code that strip_non_prose removes.
MATH_MARK <- "\001"
CODE_MARK <- "\002"
SET_WORD_RUN <- paste0("(?:[\\[*_]*(?:", SET_WORDS, ")[\\]*_]*\\s+)*")
SET_INTERSECTION_AFTER <- paste0(
  "(?i)^\\s+", SET_WORD_RUN, "[\\[*_]*(?:",
  MATH_MARK,
  "|", CODE_MARK, "[\\s\\]*_]*(?:,|\\b(?:and|or|with)\\b)\\s*", SET_WORD_RUN,
  "[\\[*_]*[", MATH_MARK, CODE_MARK, "]",
  "|(?:", CODE_MARK, "\\s+)?(?:", SET_NOUNS, ")\\b(?!-|\\s+that\\b))"
)

# Which uses of "intersection of" on `line` name a set operation, in order.
# Both lines come from strip_non_prose with the marks; `next_line` lets a
# phrase that wraps after "of" be read whole.
set_intersections <- function(line, next_line = "") {
  pieces <- strsplit(paste(line, next_line, ""), "(?i)\\bintersection of\\b", perl = TRUE)[[1]]
  grepl(SET_INTERSECTION_AFTER, pieces[-1], perl = TRUE)
}

# A reviewed line: `<!-- check-ai-tells: allow: <reason> -->` on the line, or
# alone on the line before it. The reason is required.
ALLOW_RE <- "<!--\\s*check-ai-tells:\\s*allow:\\s*(?!-->)\\S.*?-->"

allowed_lines <- function(raw_lines) {
  text <- gsub("`[^`]+`", " ", raw_lines)
  has_comment <- grepl(ALLOW_RE, text, perl = TRUE)
  alone <- has_comment & !nzchar(trimws(gsub(ALLOW_RE, "", text, perl = TRUE)))
  has_comment | c(FALSE, alone)[seq_along(alone)]
}

# ── Diff Line Extraction ─────────────────────────────────────────────────────

extract_added_lines <- function(patch) {
  if (is.null(patch) || length(patch) == 0L || is.na(patch)) {
    return(integer(0))
  }
  out <- integer(0)
  new_line <- NA_integer_
  for (line in strsplit(patch, "\n", fixed = TRUE)[[1]]) {
    marker <- substr(line, 1, 1)
    if (grepl("^(diff |index |\\+\\+\\+ |--- )", line)) {
      next
    } else if (startsWith(line, "@@")) {
      matched <- regmatches(line, regexec("\\+([0-9]+)", line))[[1]]
      new_line <- as.integer(matched[2])
    } else if (marker == "+") {
      out <- c(out, new_line)
      new_line <- new_line + 1L
    } else if (marker == "-") {
      # Deleted line: no counter advance
    } else if (marker == "\\") {
      # "\ No newline at end of file"
    } else {
      # Context line
      new_line <- new_line + 1L
    }
  }
  out
}

parse_git_diff <- function(diff_lines) {
  if (length(diff_lines) == 0L) return(list())
  
  files_map <- list()
  cur_file <- NULL
  cur_patch <- character(0)

  for (line in diff_lines) {
    if (startsWith(line, "diff --git ")) {
      if (!is.null(cur_file) && length(cur_patch) > 0) {
        files_map[[cur_file]] <- extract_added_lines(paste(cur_patch, collapse = "\n"))
      }
      m <- regmatches(line, regexec("diff --git a/.+ b/(.+)$", line))[[1]]
      if (length(m) >= 2) {
        cur_file <- m[2]
      } else {
        cur_file <- NULL
      }
      cur_patch <- character(0)
    } else if (!is.null(cur_file)) {
      cur_patch <- c(cur_patch, line)
    }
  }

  if (!is.null(cur_file) && length(cur_patch) > 0) {
    files_map[[cur_file]] <- extract_added_lines(paste(cur_patch, collapse = "\n"))
  }

  files_map
}

# ── Prose Extraction ─────────────────────────────────────────────────────────

# The old inline-math pattern put a backslash inside a [^...] class, which is
# literal in a non-perl regex, so a span holding a macro such as \leverage was
# never stripped and its macro name was read as prose.
DISPLAY_MATH_RE <- "(?<!\\\\)\\$\\$.*?(?<!\\\\)\\$\\$"
INLINE_MATH_RE <- "(?<![\\\\$])\\$(?=\\S)[^$]+?(?<=\\S)\\$(?!\\d)"

# `math` and `code` replace each inline span of math or code.
strip_non_prose <- function(lines, math = " ", code = " ") {
  # Strips YAML header, code chunks, math blocks, div blocks, and inline code/math
  in_yaml <- FALSE
  in_code_block <- FALSE
  in_math_block <- FALSE
  cleaned <- character(length(lines))

  for (i in seq_along(lines)) {
    line <- lines[i]

    # YAML front matter
    if (i == 1L && grepl("^---\\s*$", line)) {
      in_yaml <- TRUE
      cleaned[i] <- ""
      next
    }
    if (in_yaml) {
      if (grepl("^---\\s*$", line) || grepl("^\\.\\.\\.\\s*$", line)) {
        in_yaml <- FALSE
      }
      cleaned[i] <- ""
      next
    }

    # Fenced code block (``` or ~~~)
    if (grepl("^(```|~~~)", line)) {
      in_code_block <- !in_code_block
      cleaned[i] <- ""
      next
    }
    if (in_code_block) {
      cleaned[i] <- ""
      next
    }

    # Display math ($$): a block runs from a line that opens one (a line
    # with an odd number of $$ once whole $$...$$ spans are removed) to the
    # next line holding $$, so text before an opener is still prose.
    # A blank line ends a block too, as in Pandoc, so a stray $$ cannot hide
    # the rest of the file. Inline code is masked first, so a code span that
    # mentions $$ opens nothing.
    if (in_math_block) {
      if (!nzchar(trimws(line)) || grepl("$$", line, fixed = TRUE)) {
        in_math_block <- FALSE
      }
      cleaned[i] <- ""
      next
    }
    line <- gsub("`[^`]+`", code, line)
    line <- gsub(DISPLAY_MATH_RE, math, line, perl = TRUE)
    if (grepl("$$", line, fixed = TRUE)) {
      in_math_block <- TRUE
      cleaned[i] <- sub("\\$\\$.*$", " ", line, perl = TRUE)
      next
    }

    # Div fences (::: ...)
    if (grepl("^:::\\s*", line)) {
      cleaned[i] <- ""
      next
    }

    # Strip inline code `...`
    line_clean <- gsub("`[^`]+`", code, line)
    # Strip link targets and attribute blocks: only the link text is prose
    line_clean <- gsub("\\]\\([^)]*\\)", "]", line_clean, perl = TRUE)
    line_clean <- gsub("\\{[#.][^}]*\\}", " ", line_clean, perl = TRUE)
    # Strip inline math $...$ (Pandoc rule: no space inside the dollar signs,
    # and no digit right after the closing one, so currency is left alone)
    line_clean <- gsub(INLINE_MATH_RE, math, line_clean, perl = TRUE)
    # Strip allow comments whole, then HTML tags
    line_clean <- gsub(ALLOW_RE, " ", line_clean, perl = TRUE)
    line_clean <- gsub("<[^>]+>", " ", line_clean)

    cleaned[i] <- line_clean
  }

  cleaned
}

count_words <- function(lines) {
  text <- paste(lines, collapse = " ")
  words <- unlist(strsplit(text, "[[:space:][:punct:]]+"))
  length(words[nchar(words) > 0L])
}

# ── Scanner ──────────────────────────────────────────────────────────────────

scan_file_prose <- function(file_path, added_lines_only = NULL) {
  if (!file.exists(file_path)) return(NULL)
  raw_lines <- readLines(file_path, warn = FALSE)
  prose_lines <- strip_non_prose(raw_lines)
  marked_lines <- c(strip_non_prose(raw_lines, MATH_MARK, CODE_MARK), "")
  allowed <- allowed_lines(raw_lines)

  lines_to_check <- if (!is.null(added_lines_only)) {
    intersect(seq_along(prose_lines), added_lines_only)
  } else {
    seq_along(prose_lines)
  }

  # Scope word count denominator consistently with checked lines
  word_count <- if (!is.null(added_lines_only)) {
    count_words(prose_lines[lines_to_check])
  } else {
    count_words(prose_lines)
  }

  findings <- list()
  lex_pattern <- paste0("(?i)\\b(", paste(LEXICAL_TELLS, collapse = "|"), ")\\b")

  for (line_idx in lines_to_check) {
    line <- prose_lines[line_idx]
    if (nchar(trimws(line)) == 0L || allowed[line_idx]) next

    # Check lexical tells
    matches <- gregexpr(lex_pattern, line, perl = TRUE)[[1]]
    if (matches[1] != -1) {
      match_lens <- attr(matches, "match.length")
      are_sets <- set_intersections(marked_lines[line_idx], marked_lines[line_idx + 1L])
      n_intersections <- 0L
      for (k in seq_along(matches)) {
        start <- matches[k]
        len <- match_lens[k]
        val <- substr(line, start, start + len - 1L)
        if (is_noun_leverage(line, start, val)) next
        if (tolower(val) == "intersection of") {
          n_intersections <- n_intersections + 1L
          if (isTRUE(are_sets[n_intersections])) next
        }
        findings[[length(findings) + 1L]] <- list(
          file = file_path,
          line = line_idx,
          type = "lexical",
          tell = tolower(val),
          context = trimws(line)
        )
      }
    }

    # Check rhetorical patterns
    for (rp in RHETORICAL_PATTERNS) {
      if (grepl(rp$pattern, line, perl = TRUE)) {
        findings[[length(findings) + 1L]] <- list(
          file = file_path,
          line = line_idx,
          type = "rhetorical",
          tell = rp$name,
          context = trimws(line)
        )
      }
    }
  }

  list(
    file = file_path,
    word_count = word_count,
    findings = findings
  )
}

# ── Ignore Tells Parsing ──────────────────────────────────────────────────────

# Derived from the catalog so a new multi-word tell or pattern name is never
# split into single words by a space-separated ignore list. Longest first, so a
# name that contains another is matched before it.
MULTI_WORD_TELLS <- local({
  names <- c(
    vapply(RHETORICAL_PATTERNS, function(rp) rp$name, character(1)),
    grep(" ", LEXICAL_TELLS, value = TRUE, fixed = TRUE)
  )
  unique(names[order(-nchar(names))])
})

parse_ignore_tells <- function(raw_arg) {
  if (is.null(raw_arg) || !nzchar(raw_arg)) return(character(0))
  raw_arg <- trimws(raw_arg)
  if (!nzchar(raw_arg)) return(character(0))

  if (grepl(",", raw_arg, fixed = TRUE)) {
    tokens <- strsplit(raw_arg, ",", fixed = TRUE)[[1]]
    tokens <- tolower(trimws(tokens))
    tokens <- tokens[nzchar(tokens)]
    return(unname(as.character(unique(tokens))))
  }

  lines <- strsplit(raw_arg, "\n", fixed = TRUE)[[1]]
  lines <- trimws(lines)
  lines <- lines[nzchar(lines)]

  results <- character(0)
  for (line in lines) {
    for (mwt in MULTI_WORD_TELLS) {
      pattern <- paste0("(?i)(?:^|\\s)", gsub("-", "\\\\-", mwt), "(?:$|\\s)")
      if (grepl(pattern, line, perl = TRUE)) {
        results <- c(results, mwt)
        line <- sub(pattern, " ", line, perl = TRUE)
      }
    }
    rem_tokens <- scan(text = line, what = character(), quiet = TRUE)
    results <- c(results, tolower(trimws(rem_tokens)))
  }

  results <- results[nzchar(results)]
  unname(as.character(unique(results)))
}

# Markdown and Quarto files git tracks under the working directory, or
# character(0) outside a git work tree. core.quotepath=false keeps non-ASCII
# names unquoted; a name git still quotes (one holding a quote, backslash or
# control character) loses its leading quote, so the hidden-path test below
# still sees its first path segment.
tracked_prose_files <- function() {
  out <- tryCatch(
    suppressWarnings(system2(
      "git", c("-c", "core.quotepath=false", "ls-files", "--",
               "*.md", "*.qmd", "*.Rmd"),
      stdout = TRUE, stderr = FALSE
    )),
    error = function(e) character(0)
  )
  if (!is.null(attr(out, "status"))) return(character(0))
  out <- sub('^"', "", out)
  out[nzchar(out)]
}

# ── Main Entrypoint ──────────────────────────────────────────────────────────

# Escape a value for a property of a workflow command, such as `file=`: GitHub
# ends a property at a comma and the properties at a colon (gha#1931).
# `%` goes first, or it would escape the escapes.
escape_property <- function(value) {
  codes <- c("%" = "%25", "\r" = "%0D", "\n" = "%0A", ":" = "%3A", "," = "%2C")
  for (char in names(codes)) {
    value <- gsub(char, codes[[char]], value, fixed = TRUE)
  }
  value
}

# End the run when a name holds `::` or `##[`, which GitHub Actions can run as a
# command when this script prints the name (gha#2918).
refuse_command_names <- function(files) {
  bad <- grep("::|##\\[", files, value = TRUE)
  if (length(bad) == 0) return(invisible())
  cat(sprintf(
    "::error file=%s::Rename this file: its name holds '::' or '##[', %s\n", escape_property(bad[[1]]),
    "which GitHub Actions can run as a command when a check prints the name."
  ))
  quit(status = 1)
}

# On pull_request, HEAD is GitHub's merge ref, built on the base branch's tip,
# while the event's base commit can be older. A diff from it blames the base's
# newer lines on the pull request, so a commit that the merge ref's first parent
# already holds is replaced by that parent (gha#3103). The other checks read the
# commit from the event with diffscope.current_base; base R has no JSON reader.
current_base <- function(base_ref, github_ref) {
  is_commit <- grepl("^[0-9a-f]{40}$", base_ref)
  if (!is_commit || !grepl("^refs/pull/[0-9]+/merge$", github_ref)) {
    return(base_ref)
  }
  parents <- suppressWarnings(
    system2("git", c("rev-parse", "HEAD^@"), stdout = TRUE, stderr = FALSE)
  )
  if (length(parents) != 2L) {
    return(base_ref)
  }
  ancestry <- c("merge-base", "--is-ancestor", base_ref, parents[1L])
  status <- system2("git", ancestry, stdout = FALSE, stderr = FALSE)
  if (status == 0L) parents[1L] else base_ref
}

main <- function() {
  args <- commandArgs(trailingOnly = TRUE)
  
  paths_arg <- Sys.getenv("AIT_PATHS", "")
  paths_ignore_arg <- Sys.getenv("AIT_PATHS_IGNORE", "")
  base_ref <- current_base(
    base_ref = Sys.getenv("AIT_BASE_REF", ""),
    github_ref = Sys.getenv("GITHUB_REF", "")
  )
  ignore_tells_arg <- Sys.getenv("AIT_IGNORE_TELLS", "")
  fail_on_high <- tolower(Sys.getenv("AIT_FAIL", "false")) %in% c("true", "1")
  threshold <- as.numeric(Sys.getenv("AIT_THRESHOLD", "10"))
  if (is.na(threshold)) threshold <- 10

  ignore_tells <- parse_ignore_tells(ignore_tells_arg)

  raw_files <- if (length(args) > 0) {
    args
  } else if (nzchar(paths_arg)) {
    unlist(strsplit(paths_arg, "[,\\s]+", perl = TRUE))
  } else {
    list.files(pattern = "\\.(md|qmd|Rmd)$", recursive = TRUE, full.names = TRUE)
  }

  hidden_path_re <- "(^|/)\\.[^/]+"
  raw_files <- raw_files[!grepl(hidden_path_re, raw_files)]
  # What the whole-tree search found, before paths-ignore and the existence
  # test narrow it; the incomplete-checkout test below compares this count.
  searched_tree <- length(args) == 0L && !nzchar(paths_arg)
  searched_count <- length(raw_files)

  # as.character() keeps an empty raw_files as character(0): unlist(list())
  # is NULL, and file.exists(NULL) stops with "invalid 'file' argument"
  # before the empty-list notice below can run.
  # Only caller-given paths are glob patterns; a name the tree search found,
  # such as notes[1].md, is a literal file and must not be re-expanded.
  files <- as.character(unlist(lapply(raw_files, function(p) {
    if (!searched_tree && grepl("[*?[]", p)) {
      expanded <- Sys.glob(p)
      if (length(expanded) > 0) expanded else character(0)
    } else {
      p
    }
  })))

  files <- files[file.exists(files)]

  # Apply paths-ignore if provided
  if (nzchar(paths_ignore_arg)) {
    ignore_patterns <- unlist(strsplit(paths_ignore_arg, "[,\\s]+", perl = TRUE))
    for (pat in ignore_patterns) {
      norm_pat <- sub("^\\./", "", pat)
      files <- files[!grepl(glob2rx(norm_pat), sub("^\\./", "", files)) &
                     !startsWith(sub("^\\./", "", files), norm_pat)]
    }
  }

  if (length(files) == 0L) {
    # A whole-tree search that finds nothing, before any filter of ours,
    # while git tracks non-hidden prose files here means the working tree is
    # not the checkout it should be, so the check did not run; say so instead
    # of passing (Morrison-Lab/lds#3306). Files that paths-ignore or the
    # hidden-path rule remove are an ordinary empty scan, not this case.
    tracked <- if (searched_tree && searched_count == 0L) {
      tracked_prose_files()
    } else {
      character(0)
    }
    tracked <- tracked[!grepl(hidden_path_re, tracked)]
    if (length(tracked) > 0L) {
      cat(sprintf(
        "::error::Found no markdown or Quarto files in %s, but git tracks %d there (for example %s); the working tree is incomplete, so nothing was scanned.\n",
        getwd(), length(tracked), tracked[[1]]
      ))
      quit(status = 1)
    }
    cat(sprintf("No markdown or Quarto files found to scan in %s.\n", getwd()))
    quit(status = 0)
  }

  # Diff filtering if base_ref provided
  diff_map <- list()
  if (nzchar(base_ref)) {
    if (!grepl("^[a-zA-Z0-9_./@~^ -]+$", base_ref)) {
      cat(sprintf("::error::Invalid base-ref format '%s'.\n", base_ref))
      quit(status = 1)
    }
    diff_res <- tryCatch(
      system2("git", c("diff", "--unified=3", "--no-color", paste0(base_ref, "...HEAD")), stdout = TRUE, stderr = TRUE),
      error = function(e) character(0)
    )
    diff_status <- attr(diff_res, "status")
    if (!is.null(diff_status) && diff_status != 0) {
      cat(sprintf("::warning::Could not compute diff against base ref '%s'; skipping diff-scoped AI tells check.\n", base_ref))
      quit(status = 0)
    }
    diff_map <- parse_git_diff(diff_res)
    if (length(diff_map) == 0L) {
      cat(sprintf("No modified files found in diff against base ref '%s'.\n", base_ref))
      quit(status = 0)
    }
  }

  total_words <- 0L
  all_findings <- list()
  scanned_files <- 0L

  for (f in files) {
    norm_f <- sub("^\\./", "", f)
    added_lines <- if (nzchar(base_ref)) diff_map[[norm_f]] else NULL
    if (nzchar(base_ref) && is.null(added_lines)) {
      # File not touched in diff
      next
    }

    refuse_command_names(norm_f)
    res <- scan_file_prose(f, added_lines)
    if (!is.null(res)) {
      scanned_files <- scanned_files + 1L
      total_words <- total_words + res$word_count
      all_findings <- c(all_findings, res$findings)
    }
  }

  active_findings <- list()
  suppressed_findings <- list()

  for (item in all_findings) {
    if (tolower(item$tell) %in% ignore_tells) {
      suppressed_findings[[length(suppressed_findings) + 1L]] <- item
    } else {
      active_findings[[length(active_findings) + 1L]] <- item
    }
  }

  total_tells <- length(active_findings)
  density <- if (total_words > 0) (total_tells / total_words) * 1000 else 0
  suppressed_count <- length(suppressed_findings)

  suppressed_msg <- ""
  if (suppressed_count > 0) {
    unique_ignored <- sort(unique(sapply(suppressed_findings, function(x) x$tell)))
    suppressed_msg <- sprintf(" (ignored %d tell(s) via ignore-tells: %s)",
                              suppressed_count, paste(unique_ignored, collapse = ", "))
  }

  cat(sprintf("Scanned %d file(s) (%d prose words). Found %d AI tell(s) (density: %.1f / 1000 words)%s.\n\n",
              scanned_files, total_words, total_tells, density, suppressed_msg))

  if (total_tells > 0) {
    cat(sprintf("%-35s %-6s %-25s %s\n", "File", "Line", "Tell", "Snippet"))
    cat(paste(rep("-", 80), collapse = ""), "\n")
    for (item in active_findings) {
      snip <- substr(item$context, 1, 40)
      cat(sprintf("%-35s %-6d %-25s %s\n", item$file, item$line, item$tell, snip))
      cat(sprintf("::warning file=%s,line=%d::AI tell '%s' found: \"%s\"\n",
                  escape_property(item$file), item$line, item$tell, snip))
    }
    cat("\n")
  }

  if (fail_on_high && density > threshold) {
    cat(sprintf("::error::AI tell density (%.1f/1000 words) exceeds threshold (%.1f/1000 words).\n",
                density, threshold))
    quit(status = 1)
  }

  quit(status = 0)
}

# Only run main() when directly executed as top-level script, not when sourced
if (sys.nframe() == 0L) {
  main()
}
