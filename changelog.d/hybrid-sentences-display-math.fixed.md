- `check-hybrid-sentences`:
  read a `$$` display as part of the sentence it interrupts, even with blank lines around it,
  so a definition such as "A point at which the gradient exists and", a display of the gradient equal to zero,
  and "is a stationary point" is flagged as a hybrid sentence.
  Before, the check split the sentence at the blank lines and blanked out display math,
  so a condition written as a display was never seen
  ([vcods#26](https://github.com/Morrison-Lab/vcods/pull/26)).
