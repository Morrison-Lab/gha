- `preview`: a changed math expression no longer shows as raw TeX when it stands in ordinary text,
  such as a table cell or a list item, instead of in a Pandoc `math` element
  ([#1065](https://github.com/Morrison-Lab/gha/issues/1065)).
  The change highlighter now marks a whole `\(...\)`, `\[...\]`, or `$$...$$` expression, or none of it.
  An expression that was there before and gained new terms is marked as changed (yellow), not as added (green).
