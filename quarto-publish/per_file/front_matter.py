"""The YAML mapping at the top of a page."""
import pathlib


def front_matter(path):
    """The page's front matter as a dict, or an empty one."""
    import yaml  # a caller that never reads a page does not need PyYAML
    try:
        lines = pathlib.Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:  # such as a broken symlink
        return {}
    if not lines or lines[0].rstrip() != "---":
        return {}
    for end, line in enumerate(lines[1:], 1):
        if line.rstrip() in ("---", "..."):
            try:
                # BaseLoader keeps every scalar a string: safe_load stops with
                # a ValueError on a date such as 2026-02-30.
                meta = yaml.load("\n".join(lines[1:end]), Loader=yaml.BaseLoader)
            except yaml.YAMLError:
                return {}
            return meta if isinstance(meta, dict) else {}
    return {}
