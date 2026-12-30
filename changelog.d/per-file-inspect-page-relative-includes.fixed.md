- **`per-file-formats` no longer warns when `quarto inspect` cannot follow an include written from the page's folder** (gha#3251).
  `quarto render` resolves such an include from the page, but `quarto inspect` resolves it from the subfile that holds it,
  and the warnings failed the `annotation-gate` of lds.
  The case is now a plain log line, and any other `quarto inspect` failure is still a warning.
