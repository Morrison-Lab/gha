"""The Quarto profiles a render with no `--profile` uses."""
import os
import pathlib

from per_file.load_yaml import load_yaml
from per_file.merge_config import merge_config


def active_profiles(project, config=None):
    """The profiles in QUARTO_PROFILE, else the `profile: default:` of `_quarto.yml`.

    This is Quarto's rule when no `--profile` is given. `config` is the
    already-read `_quarto.yml`; without it the file is read here, which needs
    PyYAML and raises ImportError without it.
    """
    profiles = [p for p in os.environ.get("QUARTO_PROFILE", "").split(",") if p]
    if profiles:
        return profiles
    if config is None:
        config = {}
        base = pathlib.Path(project)
        for name in ("_quarto.yml", "_quarto.yaml"):
            if (base / name).exists():
                merge_config(config, load_yaml(base / name))
    default = (config.get("profile") or {}).get("default") or []
    return [default] if isinstance(default, str) else list(default)
