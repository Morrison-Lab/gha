- `check-generated-files.yml` now sets up Python before it runs the caller's `setup` commands,
  so `python3 -m pip install ...` there reaches the `python3` the generator runs under.
  Before, the check set up its own Python after `setup`,
  which put a Python without those packages first on `PATH`,
  and the example's `apt-get install python3-yaml` installed into a Python the generator did not use.
