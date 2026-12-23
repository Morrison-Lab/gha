- **New `check-orphaned-submodules.yml` check** ([#2671](https://github.com/Morrison-Lab/gha/issues/2671)).
  It fails when a repository tracks a submodule that `.gitmodules` gives no address for.
  `git add` of a folder that is itself a clone leaves one, and it stops every checkout with submodules.
