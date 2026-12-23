- `examples/preview.yml` now sets `formats: default`.
  A site that copies it gets every format of `_quarto.yml` in previews, with slide decks and Word (gha#1027).
  Set `skip-formats: docx` to leave Word out.
  With no `formats`, `preview` still renders HTML only unless a label asks for more.
