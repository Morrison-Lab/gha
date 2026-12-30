#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
"""Create the files of a new diff-scoped content check (gha#3245).

    python3 scripts/new-check/new-check.py swapped-quotes \\
        "Flags a sentence that a pull request adds with its quotation marks swapped."

Each file comes from one template in ``templates/``, and the selftest job goes
at the end of the last ``_selftest-content-checks*.yml``.  The new check works
as created: its placeholder rule flags the word REPLACE-ME.  What is left to
write by hand is marked ``TODO(new-check)``, and ``tests/test_new_check.py``
fails while a mark or the word REPLACE-ME is left in a check.

The pinned actions and the major tag are read from check-write-idiom, the check
whose engine a new one loads, and the pytest version from the selftest file, so
that a template holds no copy that can go out of date.
"""

from __future__ import annotations

import argparse
import re
import sys
import textwrap
from pathlib import Path

TEMPLATES = Path(__file__).resolve().parent / "templates"
MODEL = "check-write-idiom"
WIDTH = 79

# template: the file it becomes
FILES = {
    "action.yml.tmpl": "{name}/action.yml",
    "check.py.tmpl": "{name}/{name}.py",
    "test_check.py.tmpl": "{name}/tests/test_{module}.py",
    "workflow.yml.tmpl": ".github/workflows/{name}.yml",
    "example.yml.tmpl": "examples/{name}.yml",
    "reference.qmd.tmpl": "website/reference/{name}.qmd",
    "changelog.md.tmpl": "changelog.d/add-{name}.added.md",
}
SELFTESTS = ".github/workflows/_selftest-content-checks*.yml"
FIELD_RE = re.compile(r"@@([A-Z_]+)@@")


class Refused(Exception):
    """The files cannot be created; the message says why."""


def parse_name(text: str) -> str:
    """The check's full name, from ``foo-bar`` or ``check-foo-bar``."""
    slug = text.removeprefix("check-")
    if not re.fullmatch(r"[a-z][a-z0-9]*(-[a-z0-9]+)*", slug):
        raise Refused(f"{text!r} is not a check name: use lower-case words joined by hyphens")
    return f"check-{slug}"


def parse_description(text: str) -> str:
    """The description, once it can go into every file as it is."""
    text = text.strip()
    if "\n" in text or not text.endswith("."):
        raise Refused("the description must be one line that ends with a period")
    # They would end the script's docstring, start a GitHub expression, or look like an unfilled field.
    for mark in ('"""', "${{", "@@"):
        if mark in text:
            raise Refused(f"the description must not hold {mark}")
    return text


def find(pattern: str, path: Path) -> str:
    """The first group of ``pattern`` in a file."""
    match = re.search(pattern, path.read_text(encoding="utf-8"), re.MULTILINE)
    if match is None:
        raise Refused(f"{path} holds nothing like {pattern}")
    return match.group(1)


def selftest_file(root: Path) -> Path:
    """The selftest file that new jobs go in: the one with the highest number."""
    def number(path: Path) -> int:
        match = re.search(r"-(\d+)$", path.stem)
        return int(match.group(1)) if match else 1

    return max(root.glob(SELFTESTS), key=number)


def fields(root: Path, name: str, description: str) -> dict[str, str]:
    """The value of each ``@@FIELD@@`` a template can hold."""
    slug = name.removeprefix("check-")
    action = root / MODEL / "action.yml"
    workflow = root / ".github" / "workflows" / f"{MODEL}.yml"
    return {
        "NAME": name,
        "SLUG": slug,
        "TITLE": f"Check {slug.replace('-', ' ')}",
        "PREFIX": slug.replace("-", "_").upper(),
        "DESCRIPTION": description,
        "SETUP_PYTHON": find(r"(uses: actions/setup-python@.*)$", action),
        "CHECKOUT": find(r"(uses: actions/checkout@.*)$", workflow),
        "PYTEST": find(r"\b(pytest==[\d.]+)", selftest_file(root)),
        "TAG": find(rf"/{MODEL}\.yml(@v\d+)$", root / "examples" / f"{MODEL}.yml"),
    }


def wrap(text: str, width: int) -> list[str]:
    """The text in lines of at most ``width``, broken after a clause where one fits."""
    lines: list[str] = []
    for clause in re.split(r"(?<=[,;:]) ", text):
        if lines and len(lines[-1]) + 1 + len(clause) <= width:
            lines[-1] += " " + clause
        else:
            lines += textwrap.wrap(clause, width, break_long_words=False, break_on_hyphens=False)
    return lines


def fill(template: str, values: dict[str, str]) -> str:
    """The template with its fields filled in.

    A description on a line of its own is wrapped, and each of its lines
    repeats what stands before the field, such as an indent or a ``# ``.
    """
    lines = []
    for line in template.split("\n"):
        if line.endswith("@@DESCRIPTION@@"):
            lead = line.removesuffix("@@DESCRIPTION@@")
            lines += [lead + part for part in wrap(values["DESCRIPTION"], WIDTH - len(lead))]
        else:
            lines.append(FIELD_RE.sub(lambda match: values[match.group(1)], line))
    return "\n".join(lines)


def new_files(root: Path, name: str, description: str) -> dict[Path, str]:
    """Each file to write, with its whole text."""
    values = fields(root, name, description)
    module = name.replace("-", "_")

    def filled(template: str) -> str:
        return fill((TEMPLATES / template).read_text(encoding="utf-8"), values)

    values["STUB"] = filled("example.yml.tmpl").rstrip("\n")
    texts = {root / path.format(name=name, module=module): filled(template) for template, path in FILES.items()}
    taken = [path for path in (root / name, *texts) if path.exists()]
    if taken:
        raise Refused("already here: " + ", ".join(str(path.relative_to(root)) for path in taken))

    selftest = selftest_file(root)
    jobs = selftest.read_text(encoding="utf-8")
    if re.search(rf"^  {re.escape(values['SLUG'])}:", jobs, re.MULTILINE):
        raise Refused(f"{selftest.relative_to(root)} already has a job {values['SLUG']}")
    texts[selftest] = jobs.rstrip("\n") + "\n" + filled("selftest-job.yml.tmpl")
    return texts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Create the files of a new diff-scoped content check.")
    parser.add_argument("name", help="the check's name, such as swapped-quotes")
    parser.add_argument("description", help="one sentence that says what the check flags")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2],
                        help="the gha checkout to write into (default: this one)")
    args = parser.parse_args(argv)
    try:
        texts = new_files(args.root, parse_name(args.name), parse_description(args.description))
    except Refused as error:
        print(f"new-check: {error}", file=sys.stderr)
        return 2
    for path, text in texts.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        print(f"wrote {path.relative_to(args.root)}")
    print("\nLeft to write:")
    for path, text in texts.items():
        for number, line in enumerate(text.split("\n"), 1):
            if "TODO(new-check)" in line:
                print(f"  {path.relative_to(args.root)}:{number}: {line.strip()}")
    print("\nThen replace each REPLACE-ME, put the design decisions in the check's NOTES.md,"
          "\nand read docs/adding-a-check.md before the first push.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
