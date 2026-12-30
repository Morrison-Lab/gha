#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
"""Run every diff-scoped content check in this repository from one caller.

gha#1848, gha#1367: a check that merges here should run in every notes
repository after the next tag slide, with no pull request there. Each check
used to need its own caller workflow in each repository, and 59 of 100 had
none (gha#1803).

This script finds the checks itself, from their action.yml files, so adding
a check to this repository is the whole of its wiring. A check is bundled
when its composite action has the uniform shape:

- it declares a ``base-ref`` input (it is diff-scoped);
- its only steps are an optional ``actions/setup-python`` step, an optional
  step that installs this bundle's own ``requirements.txt`` (``INSTALL``
  below), and one ``run:`` step whose command is
  ``python3 [-u] "$GITHUB_ACTION_PATH/<x>.py"``;
- every ``env:`` value of that step is ``${{ inputs.<name> }}``.

For a bundled check the script builds the same environment the action
would, from the input defaults in action.yml, then the caller's
``defaults:``, then the caller's per-check settings, and runs the script
through ``run-check/run-check.sh``, which groups its output and titles its
annotations.

The caller's config file (``.github/content-checks.yml`` by default) is
optional::

    defaults:              # for every check that declares the input
      paths-ignore: '_extensions/**,latex-macros/**'
    checks:
      check-avoided-words: false        # do not run it
      check-prose-symbols:              # set its inputs
        fail: 'false'
        globs: '*.qmd *.md'

A name in ``checks:`` that is not a bundled check, or an input a check does
not declare, is an error, so a typo cannot silently leave a check at its
defaults. A value that is a YAML list or mapping is an error too.

A ``paths-ignore`` under ``defaults:`` adds to a check's own list from its
action.yml. One set for a single check under ``checks:`` replaces that list.

A check that declares an ``exempt`` input is lifted by a pull request label,
as its standalone workflow is (gha#2456). The caller passes the labels (the
``pr-labels`` event input: a JSON array of names, as the reusable workflow
passes from the event payload). With PR_BODY_TOKEN set, the script reads the
current labels from the API instead (check-common/prbody.py), because a re-run
repeats the old payload (gha#3267). It sets ``exempt`` to ``true`` for a check
whose label is among them. The labels are the standalone workflows' defaults
(``EXEMPT_LABELS``), and a top-level ``exempt-labels:`` mapping in the
config renames one::

    exempt-labels:
      check-pr-concerns: mixed-ok

``base-ref`` and ``whole-tree`` come from the command line, never
from the config, and so does ``diff-scoped``, the opposite of ``whole-tree``,
for a check that scans the whole tree by default.

Each check runs with ``CONTENT_CHECKS_BUNDLE=true`` in its environment, so a
check that needs something many callers lack, such as a site sidebar, can skip
there with a log line instead of a warning (gha#2473).

Exit status: 0 when every check passed, 1 when any failed, 2 on a usage or
config error.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import yaml

GHA_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(GHA_ROOT / "check-common"))
import prbody  # noqa: E402

RUN_CHECK = GHA_ROOT / "run-check" / "run-check.sh"
# The one install step a bundled check may have: this script already runs under
# a Python that has these packages.
INSTALL = 'python3 -m pip install --quiet -r "$GITHUB_ACTION_PATH/../content-checks/requirements.txt"'
BUNDLE_ENV = "CONTENT_CHECKS_BUNDLE=true"
RUN_RE = re.compile(r'python3(?: -u)? "\$GITHUB_ACTION_PATH/([\w.-]+\.py)"')
INPUT_RE = re.compile(r"\$\{\{\s*inputs\.([\w-]+)\s*\}\}")
RESERVED = {"base-ref", "whole-tree", "diff-scoped"}
# The label that lifts each check, as in its standalone workflow's
# exempt-label input (gha#2456).
EXEMPT_LABELS = {
    "check-pr-concerns": "mixed-ok",
    "check-pr-size": "size-exempt",
}


class ConfigError(Exception):
    """A config or usage error; exit status 2."""


@dataclass
class Check:
    name: str
    script: Path
    env_inputs: dict[str, str]  # environment variable -> input name
    defaults: dict[str, str] = field(default_factory=dict)  # input -> default

    def environment(self, values: dict[str, str]) -> dict[str, str]:
        """Return the environment the action would set from these inputs."""
        merged = {**self.defaults, **values}
        return {var: merged.get(inp, "") for var, inp in self.env_inputs.items()}


def as_text(value) -> str:
    """Render a YAML scalar the way an Actions input arrives: as a string."""
    if isinstance(value, (list, dict)):
        raise ConfigError(
            f"expected a string, not {value!r}; write several items as one string, "
            "the way the check's own default does ('*.qmd *.md', 'a/**,b/**')")
    if isinstance(value, bool):
        return "true" if value else "false"
    return "" if value is None else str(value)


def parse_labels(text: str) -> list[str]:
    """Return the label names in a pr-labels value.

    The value is a JSON array of names, as ``toJSON`` writes it, so a name
    holding a comma or a bracket stays whole. An empty value or ``null``
    (no pull request) is no labels. Anything else is a usage error rather
    than a guess at another format.
    """
    stripped = text.strip()
    if stripped in ("", "null"):
        return []
    try:
        names = json.loads(stripped)
    except json.JSONDecodeError as err:
        raise ConfigError(f"pr-labels: not a valid JSON array: {err}") from err
    if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
        raise ConfigError("pr-labels: the JSON array must hold only strings")
    return names


def exempt_label_overrides(config: dict, checks: dict[str, Check]) -> dict[str, str]:
    """Return the validated ``exempt-labels:`` mapping of check name to label."""
    renamed = config.get("exempt-labels")
    if renamed is None:
        return {}
    if not isinstance(renamed, dict):
        raise ConfigError("'exempt-labels' must be a mapping")
    keys = sorted(str(k) for k in renamed if not isinstance(k, str))
    if keys:
        raise ConfigError(f"exempt-labels: a key must be a check name: {', '.join(keys)}")
    bad_labels = sorted(
        k for k in renamed if k not in checks or "exempt" not in checks[k].defaults)
    if bad_labels:
        raise ConfigError("exempt-labels: not a bundled check with an exempt input: "
                          + ", ".join(bad_labels))
    not_text = sorted(k for k, v in renamed.items() if not isinstance(v, str))
    if not_text:
        raise ConfigError("exempt-labels: each label must be a string: "
                          + ", ".join(not_text))
    empty = sorted(k for k, v in renamed.items() if not v.strip())
    if empty:
        raise ConfigError(f"exempt-labels: empty label for: {', '.join(empty)}")
    return renamed


def load_check(action: Path) -> Check | None:
    """Return the check an action.yml describes, or None when it is not bundled."""
    data = yaml.safe_load(action.read_text(encoding="utf-8")) or {}
    inputs = data.get("inputs") or {}
    if "base-ref" not in inputs:
        return None
    steps = (data.get("runs") or {}).get("steps") or []
    runs = [s for s in steps if "run" in s and str(s["run"]).strip() != INSTALL]
    others = [s for s in steps if "run" not in s]
    if len(runs) != 1:
        return None
    if any("setup-python" not in str(s.get("uses", "")) for s in others):
        return None
    match = RUN_RE.fullmatch(str(runs[0]["run"]).strip())
    if not match:
        return None
    env_inputs = {}
    for var, value in (runs[0].get("env") or {}).items():
        found = INPUT_RE.fullmatch(str(value).strip())
        if not found or found.group(1) not in inputs:
            return None
        env_inputs[str(var)] = found.group(1)
    defaults = {
        name: as_text((spec or {}).get("default")) for name, spec in inputs.items()
    }
    return Check(
        name=action.parent.name,
        script=action.parent / match.group(1),
        env_inputs=env_inputs,
        defaults=defaults,
    )


def discover(root: Path = GHA_ROOT) -> dict[str, Check]:
    """Return every bundled check under root, by name."""
    checks = {}
    for action in sorted(root.glob("check-*/action.yml")):
        check = load_check(action)
        if check is not None:
            checks[check.name] = check
    if not checks:
        raise ConfigError(f"no bundled check found under {root}")
    return checks


def read_config(path: Path | None) -> dict:
    """Read the caller's config; a missing default file is an empty config."""
    if path is None or not path.exists():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ConfigError(f"{path}: the top level must be a mapping")
    unknown = set(data) - {"defaults", "checks", "exempt-labels"}
    if unknown:
        raise ConfigError(f"{path}: unknown key(s): {', '.join(sorted(unknown))}")
    return data


def plan(checks: dict[str, Check], config: dict, base_ref: str, whole_tree: bool,
         event_inputs: dict[str, str] | None = None,
         labels: list[str] | None = None):
    """Return (check, inputs) for each check to run, in name order.

    ``event_inputs`` (from --input) are values the event supplies, such as the
    pull request body; each goes to every check that declares the input, and
    wins over the config. ``labels`` are the pull request's labels; a check
    with an ``exempt`` input gets ``exempt=true`` when its label is among them,
    compared case-insensitively as the standalone workflows do.
    """
    event_inputs = event_inputs or {}
    have = {label.strip().lower() for label in labels or [] if label.strip()}
    exempt_labels = {**EXEMPT_LABELS, **exempt_label_overrides(config, checks)}
    defaults = config.get("defaults") or {}
    per_check = config.get("checks") or {}
    if not isinstance(defaults, dict) or not isinstance(per_check, dict):
        raise ConfigError("'defaults' and 'checks' must be mappings")
    for key in defaults:
        if key in RESERVED:
            raise ConfigError(f"'{key}' comes from the command line, not the config")
    unknown = sorted(set(per_check) - set(checks))
    if unknown:
        raise ConfigError(f"not a bundled check: {', '.join(unknown)}")

    runs = []
    for name, check in sorted(checks.items()):
        setting = per_check.get(name, True)
        if setting is False:
            continue
        if setting is True or setting is None:
            setting = {}
        if not isinstance(setting, dict):
            raise ConfigError(f"{name}: expected false or a mapping of inputs")
        bad = sorted(k for k in setting if k not in check.defaults or k in RESERVED)
        if bad:
            raise ConfigError(f"{name}: not a settable input: {', '.join(bad)}")
        values = {k: as_text(v) for k, v in defaults.items() if k in check.defaults}
        own_ignores = check.defaults.get("paths-ignore", "")
        if own_ignores and "paths-ignore" in values:
            # A shared list adds to a check's own list, rather than replacing it.
            values["paths-ignore"] = f"{own_ignores},{values['paths-ignore']}"
        values.update({k: as_text(v) for k, v in setting.items()})
        values.update({k: v for k, v in event_inputs.items() if k in check.defaults})
        label = exempt_labels.get(name, "").strip().lower()
        if "exempt" in check.defaults and label and label in have:
            values["exempt"] = "true"
        values["base-ref"] = base_ref
        if "whole-tree" in check.defaults:
            values["whole-tree"] = "true" if whole_tree else "false"
        # A check that scans the whole tree unless told otherwise (such as
        # check-informal-definitions) is diff-scoped here like every other,
        # or its findings on old lines fail a caller's annotation gate.
        if "diff-scoped" in check.defaults:
            values["diff-scoped"] = "false" if whole_tree else "true"
        runs.append((check, values))
    return runs


def parse_inputs(pairs: list[str], file_pairs: list[str]) -> dict[str, str]:
    """Parse --input NAME=VALUE and --input-file NAME=PATH."""
    out = {}
    for pair, from_file in [(p, False) for p in pairs] + [(p, True) for p in file_pairs]:
        name, sep, value = pair.partition("=")
        if not sep or not name:
            raise ConfigError(f"expected NAME=VALUE, got: {pair}")
        if name in RESERVED:
            raise ConfigError(f"'{name}' has its own option")
        out[name] = Path(value).read_text(encoding="utf-8") if from_file else value
    return out


def run(check: Check, values: dict[str, str], env: dict[str, str] | None = None) -> int:
    env_args = [f"{k}={v}" for k, v in check.environment(values).items()]
    cmd = ["bash", str(RUN_CHECK), check.name, *env_args, BUNDLE_ENV, "--",
           sys.executable, "-u", str(check.script)]
    return subprocess.run(cmd, check=False, env=env).returncode


def run_all(runs: list[tuple[Check, dict[str, str]]]) -> list[str]:
    """Run every check, and return the names of those that failed.

    run-check.sh writes one table row per check to the job summary, so a check
    that wrote its own section there would cut the table in two. Each check
    writes to a separate file instead, which goes after the finished table.
    """
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if not summary:
        return [c.name for c, v in runs if run(c, v) != 0]
    with tempfile.TemporaryDirectory() as folder:
        sections = Path(folder) / "sections.md"
        env = {**os.environ, "GITHUB_STEP_SUMMARY": str(sections),
               "RUN_CHECK_SUMMARY": os.environ.get("RUN_CHECK_SUMMARY") or summary}
        failed = [c.name for c, v in runs if run(c, v, env) != 0]
        if sections.exists():
            with open(summary, "a", encoding="utf-8") as handle:
                handle.write("\n" + sections.read_text(encoding="utf-8"))
    return failed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base-ref", default="",
                        help="ref to diff against (empty: each check skips)")
    parser.add_argument("--whole-tree", action="store_true",
                        help="scan every file instead of the diff")
    parser.add_argument("--config", type=Path,
                        default=Path(".github/content-checks.yml"))
    parser.add_argument("--only", action="append", default=[],
                        help="run only this check (repeatable)")
    parser.add_argument("--input", action="append", default=[], metavar="NAME=VALUE",
                        help="an event value, such as pr-body, for every check that declares it")
    parser.add_argument("--input-file", action="append", default=[], metavar="NAME=PATH",
                        help="as --input, reading the value from a file")
    parser.add_argument("--list", action="store_true",
                        help="print the checks that would run, and stop")
    args = parser.parse_args(argv)
    try:
        event_inputs = parse_inputs(args.input, args.input_file)
        labels = prbody.current_labels(parse_labels(event_inputs.pop("pr-labels", "")))
        checks = discover()
        runs = plan(checks, read_config(args.config), args.base_ref, args.whole_tree,
                    event_inputs, labels)
        if args.only:
            unknown = sorted(set(args.only) - set(checks))
            if unknown:
                raise ConfigError(f"--only names no bundled check: {', '.join(unknown)}")
            off = sorted(set(args.only) - {c.name for c, _ in runs})
            if off:
                print(f"::notice title=content-checks::turned off by the config: {', '.join(off)}")
            runs = [(c, v) for c, v in runs if c.name in args.only]
    except (ConfigError, yaml.YAMLError, OSError) as err:
        print(f"::error title=content-checks::{err}")
        return 2

    skipped = len(checks) - len(runs)
    print(f"content-checks: {len(runs)} check(s) to run, "
          f"{skipped} turned off or not selected, of {len(checks)} bundled.")
    if args.list:
        for check, _ in runs:
            print(check.name)
        return 0
    failed = run_all(runs)
    if failed:
        print(f"::error title=content-checks::{len(failed)} check(s) failed: "
              + ", ".join(failed))
        return 1
    print(f"content-checks: all {len(runs)} check(s) passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
