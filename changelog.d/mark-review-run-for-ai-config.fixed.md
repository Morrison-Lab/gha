- **`claude-code-review` tells the ai-config plugin that its session is a review**
  ([ai-config#7913](https://github.com/Morrison-Lab/ai-config/issues/7913)).
  The review step sets `AI_CONFIG_REVIEW_RUN`,
  and the plugin then skips six hooks whose request does not fit a review,
  such as installing a missing tool or reading the merge state.
  The `@claude` bot keeps them.
