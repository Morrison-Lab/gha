- `check-quarto-links` also reports an `include` of a file that git does not hold,
  such as a generated file that is git-ignored:
  the page renders where the generator has run, and fails on a fresh checkout
  ([ai-config#4848](https://github.com/Morrison-Lab/ai-config/issues/4848)).
