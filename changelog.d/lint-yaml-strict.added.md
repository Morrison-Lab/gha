- `lint-yaml` gains a `strict` input (default `false`) that makes yamllint warnings fail the run, and gha's own selftest now lints with it.
  GitHub shows at most ten annotations per step, which hid 793 warnings in this repository's YAML.
  Those are fixed, including two `check-quarto-links.yml` input descriptions that YAML had truncated at a ` #fragment` comment ([#2209](https://github.com/Morrison-Lab/gha/issues/2209)).
