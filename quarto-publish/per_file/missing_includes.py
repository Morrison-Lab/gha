"""List the files that a failed `quarto inspect` could not read."""
import re


def missing_includes(stderr):
    """Return the paths that STDERR names in its `readfile` errors, in order."""
    plain = re.sub(r"\x1b\[[0-9;]*m", "", stderr)
    return re.findall(r"readfile\s+['\"]?(.+?)['\"]?\s*$", plain, flags=re.MULTILINE)
