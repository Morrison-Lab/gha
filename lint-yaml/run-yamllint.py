#!/usr/bin/env python3
"""
Run yamllint over the caller repo's tracked YAML files.

Configuration (all via environment variables, set by the composite action):
  YAMLLINT_CONFIG_FILE  Path (in the caller repo) to a yamllint config file.
                         Falls back to the bundled .yamllint.default.yml when
                         empty or the file does not exist.
  YAMLLINT_PATHS_IGNORE  Comma/newline-separated glob patterns to skip.
  YAMLLINT_FAIL          "true" (default) => exit 1 when yamllint reports an
                          error; otherwise warn (yamllint's own report is
                          still printed) but exit 0.
  YAMLLINT_STRICT        "true" => run yamllint with --strict, so a warning
                          fails the run too (exit 2). Default "false".
"""

import os
import subprocess
import sys
from pathlib import Path

from _config import resolve_config
from _pathspec import compile_ignores, split_list, tracked_files


def main() -> int:
    action_path = Path(os.environ["GITHUB_ACTION_PATH"])
    ignores = compile_ignores(split_list(os.environ.get("YAMLLINT_PATHS_IGNORE", "")))
    fail = os.environ.get("YAMLLINT_FAIL", "true").strip().lower() != "false"
    strict = os.environ.get("YAMLLINT_STRICT", "false").strip().lower() == "true"

    files = tracked_files(["*.yml", "*.yaml"], ignores)
    if not files:
        print("No tracked .yml/.yaml files to lint.")
        return 0

    config = resolve_config(action_path)
    args = [sys.executable, str(Path(__file__).with_name("_yamllint_one_line.py")), "-c", str(config)]
    if strict:
        args.append("--strict")
    result = subprocess.run([*args, "--", *files], stderr=subprocess.PIPE, text=True, errors="replace")
    # An error can quote the config file, so no line of it may read as a
    # workflow command (gha#2930).
    for line in result.stderr.splitlines():
        print("yamllint: " + line.replace("##[", "# #["), file=sys.stderr)

    if result.returncode != 0 and not fail:
        print("yamllint reported problems above, but fail=false; continuing.")
        return 0
    return result.returncode


if __name__ == "__main__":
    sys.exit(main())
