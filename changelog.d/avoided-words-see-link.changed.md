- `check-avoided-words` also flags a `(see [term](url))` link that repeats the words before it,
  as in `gradient descent (see [Gradient Descent](gd.qmd))` (gha#2036).
  A link that adds something, such as `(see [the proof](url))`, still passes.
