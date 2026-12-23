- **`content-checks` now runs `check-forward-crossrefs`** (#2473),
  in every repository that calls the bundle, as a warning.
  - A site names the sites before it with `prior-repos`
    under `checks: check-forward-crossrefs:` in `.github/content-checks.yml`.
    The composite action has gained that input, and its script clones the sites,
    so the reusable workflow no longer does.
  - A repository with no `_quarto-website.yml` sidebar gets a log line from the bundle, not a warning.
  - A repository that calls `check-forward-crossrefs.yml` itself now runs the check twice:
    move its inputs into the config file and delete the caller, or turn the check off there.
  - An action with a step that installs the bundle's own `requirements.txt` can now be bundled.
