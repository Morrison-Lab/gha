- **A workflow file over GitHub's size limit now fails a check**
  ([#2891](https://github.com/Morrison-Lab/gha/pull/2891)):
  GitHub starts no job of a workflow file over 500 KB, and the pull request still looks green.
  `audit_workflow_size.py` fails such a file,
  and new content checks' selftest jobs go in `_selftest-content-checks-2.yml`.
