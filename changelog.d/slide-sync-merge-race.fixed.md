- **The `v3` tag slides again after `selftest` ends**:
  the job that merges sync pull requests starts at the same moment as the slide,
  so the slide held, and nothing started another one for hours.
  The slide now ignores that job, which tests nothing in the commit ([gha#3205](https://github.com/Morrison-Lab/gha/issues/3205)).
