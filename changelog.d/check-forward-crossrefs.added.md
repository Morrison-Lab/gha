- **`check-forward-crossrefs`**:
  add a diff-scoped check, warn-only by default, as a composite action with a reusable workflow,
  that flags a use of content the reader has not reached yet in sidebar reading order:
  an exercise, example, solution, definition, or result div citing a label defined further down its page, outside that div,
  an `@id` citation of, or link to, a label first defined on a later page,
  and a plain mention of a term whose definition comes later
  ([gha#2453](https://github.com/Morrison-Lab/gha/issues/2453)).
  It reads the site at HEAD and at the merge base and reports the findings the base lacks,
  so a moved or deleted line or include, a term renamed in its definition, or a sidebar reorder is reported
  when it creates a forward reference the base did not have,
  while renaming a file alone reports nothing.
  In diff-scoped mode, a merge base with no sidebar skips with a warning,
  and a submodule bump is not seen, since each submodule is read from the head commit's checkout at both ends.
  `build-dependency-graph` gains `expand_numbered`, which keeps each expanded line's source line number,
  and `expand_traced`, which also keeps the include lines that brought it in.
