- `student-copy-render` takes a `batch-size` input: the number of questions
  each `quarto render` gets after the first, which still renders alone.
  Starting Quarto costs about 3 s of processor time against about 0.5 s to
  render one question, so a larger batch saves most of that (gha#2826).
  A batch has the time limit of one question, `fragment-minutes`.
  A batch that fails or runs out of time renders its questions again one at a
  time, so the one at fault is still named.
  The default is 10: in one run each, dlg and mlg finished faster with it than in
  any of their three measured runs without it.
  Set 1 to give each question its own `quarto render`.
