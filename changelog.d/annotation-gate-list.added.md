- `annotation-gate` now lists every annotation on the head, allowed or not,
  as a table in its check run's details and in the job summary
  ([#2295](https://github.com/Morrison-Lab/gha/issues/2295)).
  Each row gives the check-run id, level, job, location, message, and gate result,
  with an empty column for the owner's disposition.
  The last line gives the check-run ids in the form `check-pr-fully-clean.py --annotations-read` takes,
  so the owner no longer polls for annotations before a merge.
  It needs no new permission.
