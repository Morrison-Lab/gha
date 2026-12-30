- `merge-sync-prs.yml` also starts the shared-file sync in each Morrison-Lab site whose copy of a shared file is out of date,
  at most once in 24 hours,
  so a change no longer waits for the site's Monday run
  ([gha#3234](https://github.com/Morrison-Lab/gha/issues/3234)).
