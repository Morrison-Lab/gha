- **The preview cleanup no longer cancels a running GitHub Pages build** (#3414).
  `cleanup-pr-previews.yml` now waits for it first, in a job of its own, with the action that `preview-deploy.yml` now uses too.
  Its push without `compact-history` also tries again when a deploy got there first.
