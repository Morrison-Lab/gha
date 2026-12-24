- `preview-deploy.yml` removes a closed pull request's preview again (gha#2847).
  The gate ran only after a build that concluded `success`,
  but a build whose only job was skipped concludes `skipped`,
  which is how a closed same-repo PR's build ends.
  So no removal ran, and previews piled up until the weekly cleanup
  (mcs passed GitHub Pages' 1 GB limit).
  The gate now runs after a skipped build too.
  When the `workflow_run` event names no pull request, which it often does not,
  the deploy job finds the closed PR whose head repository, branch, and commit match the run.
