- `opencode-code-review.yml` now runs the next model in `opencode-fallback-model`
  when a review of a long diff is clean but OpenCode summarized its session
  ([#3183](https://github.com/Morrison-Lab/gha/issues/3183)).
  Before, that review was refused and a re-run started on the same model,
  so a pull request with a long diff could fail its review every time.
