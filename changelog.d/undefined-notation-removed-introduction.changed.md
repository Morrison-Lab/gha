- `check-undefined-notation` now reports every remaining use of a form or semantic macro whose last introduction the pull request removed, on any line, not only added ones.
  Morrison-Lab/mcs#448 deleted the only definition of `\Nat` while an untouched note kept using it, and no check caught it (gha#2569).
