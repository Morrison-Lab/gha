- `check-undefined-notation` now reads a `$$` display as introducing its notation when the prose line just before it ends with a colon and says it gives notation, as in "is denoted by:".
  Morrison-Lab/pds#608 introduced `\Pr(X \in dx)` that way and the check failed it (gha#2425).
