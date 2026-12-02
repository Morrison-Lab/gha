- **New `check-answer-space` composite action** fails an exam whose rendered
  student PDF leaves too little room to write after a question:
  less than `min-space` (default `2in`),
  or less than `ratio` (default 1.5) times the length of that question's
  answer in the answer-key PDF.
  It reads the PDFs with poppler rather than the source,
  because LaTeX drops a `\vspace` at a page break.
  Run it after the renders, in the workflow that makes them (gha#2266).
