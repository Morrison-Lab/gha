- `preview-deploy.yml`: the deploy and remove steps now stop after 10 minutes,
  so a hung push to gh-pages fails with a readable log instead of holding the
  runner and the preview for the whole 45-minute job limit (gha#2222).
