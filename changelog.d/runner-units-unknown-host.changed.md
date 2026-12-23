- `scripts/check-runner-units.sh` now warns when a runner unit is pinned to a
  host it does not know, such as the typo `cf463-2`,
  because that unit would start on no host.
  `RUNNER_HOSTS` replaces its list of hosts
  ([#2550](https://github.com/Morrison-Lab/gha/issues/2550)).
