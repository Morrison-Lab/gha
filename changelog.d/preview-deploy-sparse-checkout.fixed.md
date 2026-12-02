- `preview-deploy.yml`: the deploy and remove steps now push from a partial,
  sparse clone of gh-pages that checks out only `pr-preview/pr-<N>/`,
  instead of pr-preview-action's checkout of the whole branch.
  On a site with many open previews that checkout alone took about 9 minutes
  and pushed every deploy past the 10-minute step limit (gha#2226).
  pr-preview-action still supplies the preview URL, run with `action: none`.
  A push is retried only when another deploy moved gh-pages; any other
  rejection fails at once.
