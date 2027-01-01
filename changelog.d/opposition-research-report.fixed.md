- `opposition-research.yml` writes its report to the run summary from a step of its own,
  and it fails when Claude ran and wrote no report ([#3394](https://github.com/Morrison-Lab/gha/issues/3394)).
  Claude had to write the summary with `tee`, and nothing checked that it did.
