# Notes: `check-csv-width`

## Design

- `check-csv-width/` (Python, stdlib only, gha#1801, from a five-field row under a four-column header in Morrison-Lab/lds#2220) flags a CSV row whose field count differs from the header's.
  It reads each CSV file a PR changes in full, not only the added lines, because an edit to the header changes what every row should hold.
  A CSV file cannot hold a comment, so `paths-ignore` is the only exemption.
  It reads only names ending in `.csv`, whatever `globs` says, because `content-checks` can pass one shared `globs` to every check.
  It takes its git helpers from `check-common/diffscope.py`, so keep `check-common` beside it.
  Its reference page holds the writer and reviewer instructions.
  Its env vars use the `CSVW_` prefix.

## Tests

`check-csv-width/tests/test_check_csv_width.py` is a pytest suite over
rows of the wrong width, quoted commas, line ends inside a field, blank rows, an unclosed quote, a byte order mark,
the scope in throwaway git repos, and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
CI runs it in the `csv-width` job in `_selftest-content-checks.yml`, followed by real
`uses: ./check-csv-width` calls over a staged file.
