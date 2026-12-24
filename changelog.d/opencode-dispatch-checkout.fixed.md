- `opencode-code-review.yml`: a dispatched review now checks out the pull request's head.
  It used to read the branch it was dispatched from, usually the default branch, and reported the pull request's own new files as missing
  ([ai-config#7207](https://github.com/Morrison-Lab/ai-config/issues/7207)).
