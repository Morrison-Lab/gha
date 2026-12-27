- **`preview-deploy.yml` marks every preview page `noindex` and removes its Google Analytics loader.**
  A preview copies the live site, Analytics tag included,
  so visits to previews were counted as visits to the site.
  A preview that is already online changes at its next deploy.
