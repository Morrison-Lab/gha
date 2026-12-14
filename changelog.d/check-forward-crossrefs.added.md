- **`check-forward-crossrefs`**:
  add a diff-scoped, warn-only check, as a composite action with a reusable workflow,
  that flags a use of content the reader has not reached yet in sidebar reading order:
  an exercise or result div citing a label further down its page,
  a citation of a label first defined on a later page,
  and a plain mention of a term whose definition comes later
  ([gha#2453](https://github.com/Morrison-Lab/gha/issues/2453)).
  `build-dependency-graph` gains `expand_numbered`,
  which keeps each expanded line's source line number.
