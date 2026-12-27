- `student-copy-render` takes a `batch-size` input: the number of questions
  each `quarto render` gets after the first, which still renders alone.
  Starting Quarto costs about 3 s of processor time against about 0.5 s to
  render one question, so a larger batch saves most of that (gha#2826).
  A batch may take `fragment-minutes` per question.
  A batch that fails renders its questions again one at a time, so the failing
  one is still named.
  The default, 1, keeps the old behavior until dlg and csci201g have measured a
  better one.
