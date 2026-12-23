- **`opencode-code-review.yml` no longer lets the reviewer search the web or read `.env` files** ([#2682](https://github.com/Morrison-Lab/gha/issues/2682), [#2688](https://github.com/Morrison-Lab/gha/issues/2688)).
  The model writes the search query, so a review of a private repository could send some of its text to an outside search service.
  OpenCode's default for a `.env` read is to ask, and a run with nobody to answer can stop there with no review.
  Both are now denied outright; `.env.example` files stay readable.
