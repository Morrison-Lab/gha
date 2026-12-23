"""Whether a page's html would reuse a result that its slides ran."""


def html_loses_code(info):
    """The slides format that hides the html page's code, or None.

    INFO is what `quarto inspect` prints for the page. Quarto runs the formats
    in that order and files a frozen result by output extension, so with
    `freeze` on, html reuses the result of a revealjs format before it. A
    slides run with `echo: false`, its default, holds no code (gha#2621).
    """
    if set(info.get("engines") or []) <= {"markdown"}:
        return None
    runs = [(name, settings.get("execute") or {})
            for name, settings in (info.get("formats") or {}).items()
            if name.endswith(("html", "revealjs"))]
    if not runs or not runs[0][0].endswith("revealjs"):
        return None
    slides, execute = runs[0]
    if not execute.get("freeze") or execute.get("echo") is not False:
        return None
    shown = [name for name, later in runs
             if name.endswith("html") and later.get("echo") is not False]
    return slides if shown else None
