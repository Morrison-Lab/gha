# Notes: `check-table-captions`

## Design

- `check-table-captions/` (Python, stdlib only, gha#1948) flags a pipe table, a grid table, or a chunk that calls a table-printing function when it has no `#tbl-` label and caption.
  A captioned `#tbl-` or `#fig-` div around the table, a `: Caption {#tbl-x}` line beside it, or a chunk's `tbl-` label with a `tbl-cap` satisfies it.
  It reads one file at a time, so a subfile's table inside a div of the page that includes it takes the allow comment.
  It takes its diff model from `check-write-idiom`'s engine (with `wants_scope`, since a table is reported when any of its lines is added) and its float parsing from `check-self-contained-captions`, so keep both directories, `check-one-div-per-subfile`, and `check-common` beside it.
  Measured 2026-12-22 with `whole-tree: true`: 250 tables in 12 of 18 notes repositories, and the ones read by hand had no caption, so it blocks by default (`fail: true`).
  The allow comment needs a reason: `<!-- check-table-captions: allow: <reason> -->`.
  Its reference page holds the writer and reviewer instructions.
  Its env vars use the `CTC_` prefix.

## Tests

`check-table-captions/tests/test_check_table_captions.py` is a pytest suite over
the flagged tables (pipe, grid, indented, quoted, and printed by a chunk),
each way to caption one, the forms that are not tables,
the allow comment, whose reason is required,
the scope, `main()`'s exit code, and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
CI runs it in the `table-captions` job in `_selftest-content-checks.yml`, followed by real
`uses: ./check-table-captions` calls over a staged page.
