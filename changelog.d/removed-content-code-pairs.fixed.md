- `check-removed-content` no longer reports moved text as removed
  when the added lines hold an R `<-` or an unclosed brace
  that paired with a `>` or `}` on a later line (gha#2525).
