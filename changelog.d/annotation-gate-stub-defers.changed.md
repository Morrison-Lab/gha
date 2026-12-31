- **`annotation-gate`: the example stub turns on `defer-while-running`.**
  A repository that copies [`examples/annotation-gate-run.yml`](https://github.com/Morrison-Lab/gha/blob/main/examples/annotation-gate-run.yml)
  now gets one full gate per burst of workflow runs, not a new one each time some of them finish (gha#1313).
  A quick failure then shows when the slowest workflow on the commit finishes.
  The input's default stays `false`, so existing callers do not change.
