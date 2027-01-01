- `lint-workflows` has a new input, `dependabot-with-submodules`.
  When it is `true`, the check audits `.github/dependabot.yml` in a repository with submodules too.
  Until now it read that file only in a repository with no submodules, and said nothing about the gap.
  It is off by default, so no caller's check starts to fail ([gha#3374](https://github.com/Morrison-Lab/gha/issues/3374)).
- The `lint-workflows` checkout no longer stores the job's token.
