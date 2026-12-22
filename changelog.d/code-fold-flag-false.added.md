- `check-code-fold` gains `flag-false`.
  Set it to `false` to run only the `require-summary` rule,
  which now also reads a chunk whose options a pull request edits,
  counts options set in the chunk header, and skips a Mermaid or Graphviz diagram
  whose source is hidden (gha#2111).
