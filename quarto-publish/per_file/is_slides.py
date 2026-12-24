"""Whether a Quarto output format is revealjs slides."""


def is_slides(fmt):
    """True for `revealjs` and for a custom format built on it, `<name>-revealjs`."""
    return fmt == "revealjs" or fmt.endswith("-revealjs")
