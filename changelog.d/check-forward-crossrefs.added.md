- **`check-forward-crossrefs`**:
  add a diff-scoped, warn-only check, as a composite action with a reusable workflow,
  that flags a use of content the reader has not reached yet in sidebar reading order:
  an exercise or result div citing a label further down its page,
  a citation of a label first defined on a later page,
  and a plain mention of a term whose definition comes later
  ([gha#2453](https://github.com/Morrison-Lab/gha/issues/2453)).
  A moved include line, a renamed subfile, and a sidebar change are in scope too.
  `build-dependency-graph` gains `expand_numbered` and `expand_traced`,
  which keep each expanded line's source line number and the include lines that brought it in.
