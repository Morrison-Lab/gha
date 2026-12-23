"""Format names of a Quarto mapping, in the order they are written."""


def ordered_formats(meta):
    """The names under `format:` in `meta`, in order; [] when there are none."""
    value = meta.get("format") if isinstance(meta, dict) else None
    if isinstance(value, dict):
        return [str(name) for name in value]
    if isinstance(value, list):
        return [str(name) for item in value
                for name in (item if isinstance(item, dict) else [item])]
    return [value] if isinstance(value, str) else []
