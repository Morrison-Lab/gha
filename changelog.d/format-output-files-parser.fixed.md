- **`check-format-output-files` now agrees with Quarto on which pages and keys count** (#1299):
  - An `output-file` nested below another key of a format is no longer credited, since Quarto ignores it.
  - A page with no front matter now fails, and so does one that starts with a byte order mark,
    because `quarto render --to` writes both under the default name.
  - Front matter below other text or a comment is read.
  - Any file or directory whose name starts with `_` or `.` is skipped, at any depth, and so is `README.qmd`.
  - A `{...}` mapping may run over several lines.
  - `format: html` gives one finding that says so, not one for each format.
