- `preview` and `quarto-publish` no longer report Quarto's "OJS block count mismatch" warning.
  Quarto prints it when it has no line number for an `{ojs}` chunk, as for a chunk that a page includes from another file.
  The chunk still renders.
  The log still lists it, and a site can drop its own `allow-render-warnings` line for it
  ([gha#3409](https://github.com/Morrison-Lab/gha/issues/3409)).
