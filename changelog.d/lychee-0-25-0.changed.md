- `check-links` now installs lychee 0.25.0, up from 0.24.2 (gha#3136).
  It retries a 5xx answer before it reports the link.
  It finds links that 0.24.2 missed after an inline script in an HTML page,
  and in the `.qmd` files of a directory named in `lychee-args`,
  so a run can report dead links that it did not report before.
  lychee no longer accepts `--base`, `--exclude-file`, or `exclude_file` in a config file.
  Use `--base-url` instead of `--base`,
  and move the URL patterns of an exclude file to a file named `.lycheeignore`.
  In Quarto and R Markdown files, it still checks every full web address,
  and `check-quarto-links` checks the relative links.
  `check-links` now sets lychee's `--preprocess` option, so a caller cannot use its own.
