- **`pr-ci-watchdog` can comment on a pull request again** (gha#3302).
  Its job held `pull-requests: read`, and GitHub refused its comment with a 403 although the job also held `issues: write`,
  so a run that had something to report failed.
  The job now asks for `pull-requests: write`.
  **Callers must grant it**: change `pull-requests: read` to `pull-requests: write` in the calling job.
  A caller that still grants `read` fails to start.
