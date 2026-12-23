- The automatic slide of `v3` now always looks at the newest commit on `main`.
  Before, a run for an older commit could push out the waiting run for the newest one and then hold,
  so `v3` stayed behind on busy days ([#2782](https://github.com/Morrison-Lab/gha/issues/2782)).
