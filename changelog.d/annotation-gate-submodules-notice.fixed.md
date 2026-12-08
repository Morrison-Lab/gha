- `annotation-gate` allows `checkout-submodules`' "SUBMODULES_TOKEN is empty"
  notice by default, so a repository with a public submodule and no token
  no longer fails the gate on every pull request (gha#2347).
