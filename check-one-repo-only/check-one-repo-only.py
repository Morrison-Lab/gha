#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
"""Flag a rule, check, filter or workflow that a pull request puts in one repository only.

ai-config#7498.  The page-free link rule and its check were added to lds alone,
so pds went on asking for the page name.  Agents get the same test earlier, from
hooks at a file write and at a push, but a hook sees one route.  Every change
passes through a pull request, so this check is the gate.

The rules live in one place, Morrison-Lab/ai-config's ``scripts/lib/one_repo.py``,
which the hooks run too.  This script downloads that file and runs it.  A failed
download fails the check, so a missing rule set never reads as a pass.

``repo-only: <why>`` beside a rule, or near the top of a file, passes something
that fits one repository alone.

The downloaded script runs with no tokens in its environment.

Diff-scoped.  With no base ref the check skips.  Blocking by default.

Configuration (environment variables, set by the composite action):
  COR_BASE_REF      Git ref/SHA to diff against; empty => skip.
  COR_PATHS_IGNORE  Comma/newline-separated glob patterns (relative paths) to skip.
  COR_FAIL          "true" => exit 1 on a finding.
"""

import http.client
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

_HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.join(_HERE, os.pardir, "check-common"))
import diffscope  # noqa: E402

_DEFAULT_FAIL = True
RULES_URL = "https://raw.githubusercontent.com/Morrison-Lab/ai-config/main/scripts/lib/one_repo.py"
ATTEMPTS = 4
# What the rules need to run git; the job's tokens stay out.
KEPT_ENV = ("PATH", "HOME", "LANG", "TMPDIR", "LD_LIBRARY_PATH")


def download_rules() -> bytes:
    """The rule script, tried a few times with a growing wait."""
    for attempt in range(1, ATTEMPTS + 1):
        try:
            with urllib.request.urlopen(RULES_URL, timeout=30) as resp:  # noqa: S310
                rules = resp.read()
            if b"def main(" not in rules:
                raise urllib.error.URLError("the file holds no rules")
            return rules
        except (OSError, http.client.HTTPException) as error:
            if attempt == ATTEMPTS or getattr(error, "code", None) == 404:
                raise
            time.sleep(2 ** attempt)
    raise AssertionError("unreachable")


def main() -> int:
    base_ref = os.environ.get("COR_BASE_REF", "").strip()
    if not base_ref:
        print("check-one-repo-only: no base ref, so there is no diff to check. Skipped.")
        return 0
    try:
        rules = download_rules()
    except (OSError, http.client.HTTPException) as error:
        print(f"::error title=check-one-repo-only::Could not download the rules from {RULES_URL} "
              f"({error}), so nothing was checked. Rerun the job, unless the file has moved.")
        return 1
    ignores = diffscope.compile_ignores(
        diffscope.split_list(os.environ.get("COR_PATHS_IGNORE", "")))
    with tempfile.TemporaryDirectory() as folder:
        script = os.path.join(folder, "one_repo.py")
        with open(script, "wb") as handle:
            handle.write(rules)
        command = [sys.executable, "-I", script, "--base", base_ref]
        command += [f"--ignore={pattern.pattern}" for pattern in ignores]
        if diffscope.env_flag("COR_FAIL", _DEFAULT_FAIL):
            command.append("--fail")
        env = {name: os.environ[name] for name in KEPT_ENV if name in os.environ}
        return subprocess.run(command, env=env, check=False).returncode


if __name__ == "__main__":
    sys.exit(main())
