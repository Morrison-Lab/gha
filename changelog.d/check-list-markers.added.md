- **`check-list-markers`**
  (`check-list-markers.yml`): flags a wrapped line of a list item
  that opens with a lettered or roman marker, such as `(C)` (gha#2499).
  Pandoc reads such a line as the start of a new list and renumbers it.
  A lettered list written on purpose passes.
  It is diff-scoped, blocks by default, and `content-checks` runs it.
