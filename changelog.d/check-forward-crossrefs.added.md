- **`check-forward-crossrefs`**:
  add a diff-scoped check, warn-only by default, as a composite action with a reusable workflow,
  that flags a use of content the reader has not reached yet in sidebar reading order:
  an exercise or result div citing a label further down its page,
  a citation of a label first defined on a later page,
  and a plain mention of a term whose definition comes later
  ([gha#2453](https://github.com/Morrison-Lab/gha/issues/2453)).
  It reads the site at HEAD and at the merge base and reports the findings the base lacks,
  so moved or deleted includes, a term renamed in its definition, and a sidebar reorder count,
  while a rename alone reports nothing.
  A merge base with no sidebar skips with a warning,
  and a submodule bump is not seen, since each submodule is read from the head commit's checkout at both ends.
  `build-dependency-graph` gains `expand_numbered` and `expand_traced`,
  which keep each expanded line's source line number and the include lines that brought it in.
