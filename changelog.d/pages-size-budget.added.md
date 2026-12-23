- `preview-deploy.yml` and `quarto-publish.yml` fail when the `gh-pages` branch
  is over `max-site-mb` (default 6500), and name the largest previews (gha#2240).
  Past about 7,400 MB GitHub's own Pages build ran out of disk space,
  and the whole site stopped updating while each deploy still reported success.
