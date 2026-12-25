- `bump-dev-version.yml` can now run on a self-hosted runner.
  It takes a `runs-on` input, and it skips `setup-r` there,
  because that action needs `sudo` and the lab's runners already have R.
  The example stub now pins `@v3`, since `v2` no longer moves.
