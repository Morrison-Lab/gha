- **`check-table-captions`**
  (`check-table-captions.yml`): flags a table,
  or a chunk that prints one,
  with no `#tbl-` label and caption (gha#1948).
  It reads only the tables a pull request edits, fails by default,
  and `content-checks` runs it.
