"""Pick the yamllint config file for run-yamllint.py."""

import os
from pathlib import Path


def resolve_config(action_path: Path) -> Path:
    """Return the caller's YAMLLINT_CONFIG_FILE if it exists, else the bundled default."""
    override = os.environ.get("YAMLLINT_CONFIG_FILE", "").strip()
    if override and os.path.isfile(override):
        print(f"Using caller-provided yamllint config: {override}")
        return Path(override)
    default = action_path / ".yamllint.default.yml"
    print("Using bundled default yamllint config")
    return default
