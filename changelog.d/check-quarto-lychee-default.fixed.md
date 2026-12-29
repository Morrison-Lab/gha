- **`check-quarto-website`, `check-quarto-book`, and `check-quarto-manuscript`
  no longer pass lychee an option it refuses** (#3140).
  Their `lychee-args` default was `--exclude-mail`, which lychee 0.24.2 and
  0.25.0 reject, so `check-links` found no report and failed.
  The default is now empty, so `check-links` uses its own file globs.
  lychee leaves mail addresses out unless `--include-mail` is given.
  A selftest step now runs lychee with each action's and workflow's
  `lychee-args` default.
