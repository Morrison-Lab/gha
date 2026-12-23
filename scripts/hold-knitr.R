# Put knitr 1.52 back when the installed knitr cannot render a silent chunk
# (gha#2733).
#
# knitr 1.53's engine_output() sets an attribute on its result. For a Python
# chunk with `echo: false` and nothing to print, reticulate passes an empty
# list, the result is NULL, and R 4.6 refuses, which stops the whole site
# build. Older versions of R warn instead, which fails a render that fails on
# warnings.
#
# This runs after the packages are installed, and tries that call rather than
# reading the version. So it also covers a knitr that came in through deps::
# or another package, needs no `knitr@1.52` entry (pak refuses one beside
# `any::knitr`), and does nothing once CRAN has a fixed knitr.
#
# Usage: Rscript hold-knitr.R [<lib>]
#   <lib>  library to install into (default: the first of .libPaths())
# Environment:
#   HOLD_KNITR_SOURCE  knitr 1.52's source, for the tests (default: CRAN's archive)
args <- commandArgs(trailingOnly = TRUE)
if (length(args) > 0L) .libPaths(c(args[[1L]], .libPaths()))
source_url <- Sys.getenv(
  "HOLD_KNITR_SOURCE",
  "https://cloud.r-project.org/src/contrib/Archive/knitr/knitr_1.52.tar.gz"
)

# In a new R process, because a loaded knitr stays loaded after an install.
silent_chunk_renders <- function() {
  code <- paste(
    "options(warn = 2);",
    "o <- knitr::opts_chunk$merge(list(engine = 'python', echo = FALSE, eval = FALSE));",
    "invisible(knitr::engine_output(o, out = list()))"
  )
  # Not system2(env = ): on Windows R passes that to the command as an argument.
  Sys.setenv(R_LIBS = paste(.libPaths(), collapse = .Platform$path.sep))
  status <- system2(
    file.path(R.home("bin"), "Rscript"), c("--no-init-file", "-e", shQuote(code))
  )
  status == 0L
}

installed <- tryCatch(utils::packageVersion("knitr"), error = function(e) NULL)
if (is.null(installed)) {
  message("knitr is not installed; nothing to check.")
} else if (installed <= "1.52" || silent_chunk_renders()) {
  message("knitr ", installed, " renders a silent chunk; keeping it.")
} else {
  message("knitr ", installed, " stops on a silent chunk (gha#2733); installing knitr 1.52 over it.")
  utils::install.packages(source_url, lib = .libPaths()[[1L]], repos = NULL, type = "source")
  now <- utils::packageVersion("knitr")
  if (now != "1.52") {
    message("::warning::could not install knitr 1.52, so knitr ", now,
            " stays, and a page with a Python chunk that shows nothing will stop the render (gha#2733)")
  }
}
