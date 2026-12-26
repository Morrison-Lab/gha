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

Diff-scoped.  With no base ref the check skips.  Blocking by default.

Configuration (environment variables, set by the composite action):
  COR_BASE_REF       Git ref/SHA to diff against; empty => skip.
  COR_AI_CONFIG_REF  Branch, tag or SHA of ai-config to take the rules from.
  COR_FAIL           "true" => exit 1 on a finding.
"""

import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

_HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.join(_HERE, os.pardir, "check-common"))
import diffscope  # noqa: E402

_DEFAULT_REF = "main"
_DEFAULT_FAIL = True
RULES_URL = "https://raw.githubusercontent.com/Morrison-Lab/ai-config/{ref}/scripts/lib/one_repo.py"
ATTEMPTS = 4


def download_rules(url: str) -> bytes:
    """The rule script, tried a few times with a growing wait."""
    for attempt in range(1, ATTEMPTS + 1):
        try:
            with urllib.request.urlopen(url, timeout=30) as resp:  # noqa: S310
                return resp.read()
        except (urllib.error.URLError, TimeoutError):
            if attempt == ATTEMPTS:
                raise
            time.sleep(2 ** attempt)
    raise AssertionError("unreachable")


def main() -> int:
    base_ref = os.environ.get("COR_BASE_REF", "").strip()
    ref = os.environ.get("COR_AI_CONFIG_REF", "").strip() or _DEFAULT_REF
    fail = diffscope.env_flag("COR_FAIL", _DEFAULT_FAIL)
    if not base_ref:
        print("check-one-repo-only: no base ref, so there is no diff to check. Skipped.")
        return 0
    url = RULES_URL.format(ref=urllib.parse.quote(ref))
    try:
        rules = download_rules(url)
    except (urllib.error.URLError, TimeoutError) as error:
        print(f"::error title=check-one-repo-only::Could not download the rules from {url} "
              f"({error}), so nothing was checked. Rerun the job.")
        return 1
    with tempfile.TemporaryDirectory() as folder:
        script = os.path.join(folder, "one_repo.py")
        with open(script, "wb") as handle:
            handle.write(rules)
        command = [sys.executable, "-I", script, "--base", base_ref]
        return subprocess.run(command + (["--fail"] if fail else []), check=False).returncode


if __name__ == "__main__":
    sys.exit(main())
