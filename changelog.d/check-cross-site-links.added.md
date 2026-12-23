- **`check-cross-site-links`**:
  add a diff-scoped composite action and reusable workflow
  that flags a link to a label on another lab site that uses the full address,
  and suggests the short form, such as `[function](@mcs:def-function)`,
  which still works after the label moves to another page.
  It is quiet in a project that does not load the `cross-site-xrefs.lua` filter,
  and it warns by default ([#2758](https://github.com/Morrison-Lab/gha/issues/2758)).
