- `check-avoided-words` can also read the unchanged lines of a paragraph a pull request edits:
  set `paragraphs` to `warn` or `fail`.
  It is off by default, because an annotation gate fails on a warning too
  ([#2269](https://github.com/Morrison-Lab/gha/issues/2269)).
