- `preview-deploy.yml` prints the name and start time of each phase of the push to `gh-pages`,
  and shows the push's own output while it runs,
  so the log of a deploy that hits the step limit names the phase that hung (gha#2554).
