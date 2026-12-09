- `check-source-credits`:
  add a diff-scoped composite action, and a reusable workflow,
  that fails a PR whose description or commit messages name an outside source
  (an external URL, or a name after "adapted from", "based on", "inspired by" and similar)
  that no page it changes credits ([gha#2359](https://github.com/Morrison-Lab/gha/issues/2359)).
  The group's own sites and tool hosts are not sources,
  a bibliography entry with the source's DOI counts as a credit,
  and `source-credit-ok: reason` in the PR body opts out.
  `fail: false` gives warnings only.
