- `annotation-gate` now allows the warnings GitHub's Copilot review service emits
  about review settings it does not recognize
  (`CCR setting for "<key>" does not exist and will be ignored.`).
  No repository file sets those keys,
  so the warnings failed instruction-file-only PRs that no author could fix
  (gha#2258, seen on Morrison-Lab/mcs#217).
