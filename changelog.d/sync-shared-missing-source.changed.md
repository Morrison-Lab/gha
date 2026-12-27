- **A file that its source repository no longer has does not stop `sync-shared-fragments.yml`**.
  The other files still sync and the pull request still opens,
  and the run then fails with a message that names the missing file.
  Before, one stale line stopped the whole sync
  ([gha#3009](https://github.com/Morrison-Lab/gha/issues/3009)).
