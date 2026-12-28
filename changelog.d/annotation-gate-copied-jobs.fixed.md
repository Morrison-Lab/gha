- `annotation-gate` no longer passes a warning in a job that passed when only the failed jobs are re-run:
  GitHub copies such a job without its annotations, and the gate now reads them from the original ([#3126](https://github.com/Morrison-Lab/gha/issues/3126)).
