- **`scripts/install-runner-systemd-unit.sh` can now cap the memory of all runners on a host together.**
  Set `RUNNER_TOTAL_MEMORY_MAX` (such as `4G`), and optionally `RUNNER_TOTAL_MEMORY_HIGH`, which defaults to 7/8 of the max.
  The installer then writes `gha-runner-memory-cap-<host>.service`, pinned to that host with `ConditionHost`.
  The unit sets the limits on `app-gha\x2drunner.slice` at runtime, so the cap needs no runner restart and does not reach the other host that shares the home.
  Each runner's own `MemoryHigh=3G` did not stop twelve runners plus a browser from filling cf463-02's RAM and swap and freezing it.
