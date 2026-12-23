"""Escape a value for a property of a workflow annotation."""


def escape_property(value):
    """VALUE as `::warning file=VALUE::` needs it, so a comma does not end it."""
    for char, code in (("%", "%25"), ("\r", "%0D"), ("\n", "%0A"), (":", "%3A"), (",", "%2C")):
        value = value.replace(char, code)
    return value
