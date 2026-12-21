- **`check-figure-keys`**:
  add a diff-scoped check, warn-only by default,
  that flags a Mermaid flowchart whose styles carry meaning with no key:
  dashed or thick links, nodes in different colors, or bold labels,
  with no word for the style in the caption or the text before it
  ([gha#2568](https://github.com/Morrison-Lab/gha/issues/2568)).
