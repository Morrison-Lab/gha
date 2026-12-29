- `check-links` no longer fails a pull request on a 404 from a site that is down as a whole
  ([#3201](https://github.com/Morrison-Lab/gha/issues/3201)).
  When a link is a 404, it asks the host for its home page.
  If that is a 404 too, the link fails only a pull request that adds it, and is otherwise a warning.
