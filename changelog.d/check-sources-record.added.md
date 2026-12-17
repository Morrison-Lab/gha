- **`check-sources-record`**:
  add a composite action and reusable workflow, diff-scoped and blocking,
  that fails a pull request adding a new notes page
  when the repository's `data/sources.csv` has no row naming it in `covers`,
  so each new page carries the open-materials survey
  that Morrison-Lab/ai-config's survey rule asks for
  ([#2509](https://github.com/Morrison-Lab/gha/issues/2509)).
  It also validates the record's header, `kind`, and `outcome`.
  Its reference page holds the writer and reviewer instructions.
