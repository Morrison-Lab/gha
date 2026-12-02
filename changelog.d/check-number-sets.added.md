- **`check-number-sets`**:
  add a diff-scoped composite action and reusable workflow
  that fails a pull request that adds the natural numbers in math,
  in any common spelling (`\mathbb{N}`, `\Bbb N`, `\Nat`, `\bbN`, `\mathbb{N}_0`, `\mathbb{N}^*`),
  the integers with a `+` script (`\mathbb{Z}^+`, `\mathbb{Z}_{+}`),
  or a spelled-out lower bound of 0 or 1 (`\mathbb{Z}_{\geq 0}`),
  and suggests `\nonnegints` or `\posints` from the macros library,
  since sources disagree about whether the first two include 0.
  Only lines a PR adds count, so existing pages never block.
