- `altdoc-multiversion-docs` now keeps its `deploy` job, whose token can write, apart from what its `build` job wrote.
  The build's artifact no longer unpacks over the checkout, where it could replace `.git/config`,
  the build job no longer chooses the folder that is published,
  and the deploy stops when the build names a site folder other than `dev` or `latest-tag`
  ([gha#3379](https://github.com/Morrison-Lab/gha/issues/3379)).
- The `build` job of `altdoc-multiversion-docs` no longer has `issues: write`, which it never used.
