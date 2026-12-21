- **A runner unit with no `ConditionHost=` drop-in no longer starts on every host** --
  the shared home let a hand-enabled `gha-runner@submit-only-1` start on csci-lab-head and cf463-01 as well as cf463-02.
  `scripts/run-runner-exclusive.sh` now refuses, with exit 78, a systemd instance that has no such drop-in,
  and the unit keeps that refusal failed instead of restarting it.
  The new `scripts/check-runner-units.sh` names every enabled instance without a drop-in and a stale installed template,
  and `scripts/install-runner-systemd-unit.sh` runs it after installing
  ([#2244](https://github.com/Morrison-Lab/gha/issues/2244)).
