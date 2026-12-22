- **`student-copy-render` stops a question that never finishes rendering, and names it**
  ([mlg#492](https://github.com/Morrison-Lab/mlg/issues/492)).
  A Python chunk that crashed could leave forked workers that held Quarto's output open,
  so the whole check ran until the job's time limit and named no question.
  Each question rendered alone now has `fragment-minutes` (default 20),
  and a question that fails or runs out of time gets its own error annotation.
  The step also stops any process the question's render leaves behind.
