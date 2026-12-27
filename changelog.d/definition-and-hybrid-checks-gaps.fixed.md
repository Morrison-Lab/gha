- **`check-definition-equations`**, and the checks that load it, find more definitions and equations (gha#1347).
  - They read a definition that nothing closes, and one after a code fence that nothing closes.
    They skip a definition inside an HTML comment.
  - They read `equation`, `gather`, `multline`, `alignat`, `flalign`, and `displaymath` environments as display equations.
- **`check-hybrid-sentences`** reads more relations: `\lt`, `\gt`, `\preceq`, `\succeq`, `\propto`, `\perp`, and `\to` (gha#1347).
  - It no longer counts a citation in brackets or a web address as words, and it counts words in any alphabet.
  - A finding names the line where its sentence starts, not the line where the paragraph starts.
