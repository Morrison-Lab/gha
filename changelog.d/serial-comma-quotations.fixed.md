- `check-serial-comma` no longer reads a blockquote or the words inside quotation marks,
  since a quotation keeps its source's punctuation.
  A quoted "and" or "or" now counts as a list item instead of the list's conjunction,
  and a pair such as "expressions, inline or displayed (...)" is no longer read as a list (#2533, #2552).
