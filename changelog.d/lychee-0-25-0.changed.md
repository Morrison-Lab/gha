- `check-links` now installs lychee 0.25.0, up from 0.24.2 (gha#3136).
  It retries a 5xx answer before it reports the link.
  lychee no longer has the `--base` and `--exclude-file` options or the `exclude_file` setting,
  so a caller that uses one must remove it.
  Quarto and R Markdown files are read as before:
  every full web address is checked, and `check-quarto-links` checks the relative links.
  `check-links` now sets lychee's `--preprocess` option, so a caller cannot use its own.
