- `preview.yml` and the `preview` action take a `pr_number` input, so a `workflow_dispatch` run can build a pull request's preview.
  `pr-ci-watchdog.yml` can then start a preview that GitHub never started (#2987).
