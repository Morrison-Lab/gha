- **`check-number-sets`**:
  add a diff-scoped composite action and reusable workflow
  that fails a pull request that adds the natural numbers in math,
  in any spelling (`\mathbb{N}`, `\Nat`, `\bbN`, `\mathbb{N}_0`, `\mathbb{N}^*`),
  or the integers with a `+` script (`\mathbb{Z}^+`, `\mathbb{Z}_{+}`),
  and suggests `\nonnegints` or `\posints` from the macros library,
  since sources disagree about whether those sets include 0.
  Only lines a PR adds count, so existing pages never block.
