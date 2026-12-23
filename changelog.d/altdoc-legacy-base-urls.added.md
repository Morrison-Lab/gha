- **`altdoc-multiversion-docs.yml` can replace a site's former address in its rendered pages** ([#2344](https://github.com/Morrison-Lab/gha/issues/2344)).
  List the old addresses in the new `legacy-base-urls` input.
  It is for a site that moved: the sources of an old release tag still link to the old address, and a tag cannot change.
  The input is empty by default, so no caller changes.
