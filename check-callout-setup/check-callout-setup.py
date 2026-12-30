#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
"""
Fail a lab callout, such as ``::: {.reading}``, that the site does not set up.

A Watch box (``.videos``) or Read box (``.reading``) is drawn by the
``custom-callout`` extension, from an entry of the same name under
``custom-callout:`` in the site's configuration. With no entry, or without the
extension's filter, Quarto draws the div as plain text and reports nothing
(gha#3248: rme had the shared filter file for these boxes, and neither was set
up in its configuration).

- **Where the setup may be.** Any tracked ``_quarto*.yml`` or ``_metadata.yml``,
  a file it names under ``metadata-files``, an extension it loads, or the front
  matter of any page. A setup found in one place counts for the whole
  repository, since a box often sits in a subfile that several pages include.
- **Diff-scoped.** A div is read when the change adds its opening line,
  a moved line included, since the box may have come from another site.
- **Skip, not fall back.** With no ``_quarto*.yml``, no base ref, or a diff git
  cannot read, the check skips.
- **Failing by default**: whether the setup exists is not a judgment call.

Configuration (environment variables, set by the composite action):
  CALLOUT_SETUP_BASE_REF      Git ref whose merge base with HEAD is compared.
  CALLOUT_SETUP_WHOLE_TREE    "true" reads every matching file in full.
  CALLOUT_SETUP_GLOBS         Space-separated git pathspecs (default: '*.qmd').
  CALLOUT_SETUP_PATHS_IGNORE  Comma/newline-separated globs to skip.
  CALLOUT_SETUP_CLASSES       Space-separated classes; ``class:filter.lua``
                              names one more filter that the class needs.
  CALLOUT_SETUP_FAIL          "false" warns instead of failing.
"""

import os
import re
import sys
from pathlib import Path
from typing import Dict, Iterator, List, NamedTuple, Optional, Set, Tuple

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "check-common"))
import diffscope  # noqa: E402
import mdmask  # noqa: E402
import quarto_filters  # noqa: E402

DEFAULT_GLOBS = "*.qmd"
DEFAULT_CLASSES = "videos reading objectives recall"
_DEFAULT_FAIL = True
# A site lists the extension by name, or its filter file by path.
CALLOUT_FILTERS = {"custom-callout", "customcallout.lua"}

FENCE_RE = re.compile(r"^[ \t>]*(`{3,}|~{3,})(.*)$")
DIV_RE = re.compile(r"^[ \t>]*:{3,}\s*(\{[^}]*\}|[\w-]+)")
CLASS_RE = re.compile(r"(?<=[\s{])\.([\w-]+)")


class Setup(NamedTuple):
    """The callout names that the site configures, and the filters it lists."""

    entries: Set[str]
    filters: Set[str]


def div_classes(lines: List[str]) -> Iterator[Tuple[int, str]]:
    """``(line number, class)`` for each opening div outside code and comments."""
    fence = ""
    in_comment = False
    for number, line in enumerate(lines, 1):
        if not fence:
            line, in_comment = mdmask.mask_markdown_line(line, in_comment)
        mark = FENCE_RE.match(line)
        if fence:
            if mark and mark.group(1).startswith(fence) and not mark.group(2).strip():
                fence = ""
        elif mark:
            fence = mark.group(1)
        elif (div := DIV_RE.match(line)):
            attributes = div.group(1)
            names = CLASS_RE.findall(attributes) if attributes.startswith("{") else [attributes]
            yield from ((number, name) for name in names)


def add_setup(setup: Setup, config: object) -> None:
    """Add what one parsed configuration sets up."""
    for value in quarto_filters.values(config, "custom-callout"):
        if isinstance(value, dict):
            setup.entries.update(str(name) for name in value)
    setup.filters.update(quarto_filters.filter_names(config))


def add_document(setup: Setup, root: Path, document: Path) -> None:
    """Add what a document's configuration files, and the extensions they load, set up."""
    import yaml  # here, so that a change that adds no box needs no package

    try:
        for _, config in quarto_filters.configs(root, document):
            add_setup(setup, config)
            for name in quarto_filters.extension_names(config):
                for folder in quarto_filters.folders(root, document):
                    for extension in quarto_filters.extension_configs(folder, name):
                        add_setup(setup, extension)
    except yaml.YAMLError:
        # The render fails on this file and says why.
        print(f"Not read, since it is not valid YAML: {document.relative_to(root)}")


def read_setup(root: Path) -> Optional[Setup]:
    """What the repository sets up, or None when it holds no Quarto project."""
    configs = diffscope.git_paths(["ls-files", "--", *(
        f":(glob)**/{pattern}" for pattern in quarto_filters.CONFIG_GLOBS)]) or []
    projects = [path for path in configs if Path(path).name.startswith("_quarto")]
    if not projects:
        return None
    pages = diffscope.git_paths(["grep", "-l", "-E", "^ *(custom-callout|filters):", "--", "*.qmd"]) or []
    setup = Setup(set(), set())
    for path in [*configs, *pages]:
        add_document(setup, root, root / path)
    return setup


def parse_classes(text: str) -> Dict[str, Set[str]]:
    """Each class, with the filters it needs beside custom-callout's own."""
    needs: Dict[str, Set[str]] = {}
    for item in text.split():
        name, _, filters = item.partition(":")
        needs[name.lstrip(".")] = {f for f in filters.split(",") if f}
    return needs


def missing(name: str, needs: Set[str], setup: Setup) -> List[str]:
    """What the site lacks to draw the class ``name``."""
    listed = {entry.rsplit("/", 1)[-1] for entry in setup.filters}
    gaps = []
    if name not in setup.entries:
        gaps.append(f"a `{name}:` entry under `custom-callout:`")
    if not listed & CALLOUT_FILTERS:
        gaps.append("the custom-callout extension under `filters:`")
    gaps.extend(f"{needed} under `filters:`" for needed in sorted(needs - listed))
    return gaps


def added_lines(base_ref: str, globs: List[str]) -> Optional[Dict[str, Set[int]]]:
    """The lines each file gained since the merge base, or None when git fails."""
    diff = diffscope.run_git(["diff", "-U0", "--no-color", "--no-ext-diff",
                              "--merge-base", base_ref, "--", *globs])
    if diff is None:
        return None
    return {path: set(lines) for path, lines in diffscope.parse_diff(diff)[0].items()}


def main() -> int:
    env = os.environ
    base_ref = env.get("CALLOUT_SETUP_BASE_REF", "").strip()
    globs = env.get("CALLOUT_SETUP_GLOBS", "").split() or [DEFAULT_GLOBS]
    needs = parse_classes(env.get("CALLOUT_SETUP_CLASSES", "").strip() or DEFAULT_CLASSES)
    ignores = diffscope.compile_ignores(
        diffscope.split_list(env.get("CALLOUT_SETUP_PATHS_IGNORE", "")))
    fail = diffscope.env_flag("CALLOUT_SETUP_FAIL", _DEFAULT_FAIL)

    if diffscope.env_flag("CALLOUT_SETUP_WHOLE_TREE", False):
        wanted = dict.fromkeys(diffscope.git_paths(["ls-files", "--", *globs]) or [])
    elif not base_ref:
        print("Skipping the callout-setup check for this run (no base-ref given).")
        return 0
    else:
        wanted = added_lines(base_ref, globs)
        if wanted is None:
            print(f"::warning::Skipping the callout-setup check for this run (could "
                  f"not diff against the merge base of '{base_ref}').")
            return 0

    boxes = [
        (path, number, name)
        for path, lines in sorted(wanted.items())
        if not diffscope.ignored(path, ignores)
        for number, name in div_classes(diffscope.read_lines(path) or [])
        if name in needs and (lines is None or number in lines)
    ]
    # Read the configuration only for a change that adds a box.
    setup = read_setup(Path.cwd()) if boxes else None
    if boxes and setup is None:
        print("Skipping the callout-setup check (no _quarto*.yml in this repository).")
        return 0
    found = [(path, number, name, gaps) for path, number, name in boxes
             if setup and (gaps := missing(name, needs[name], setup))]
    print(f"{len(boxes)} callout(s) read; {len(found)} not set up.")
    severity = "error" if fail else "warning"
    for path, number, name, gaps in found:
        print(f"::{severity} file={diffscope.escape_property(path)},line={number}::"
              f"This .{name} box renders as plain text, because the site lacks "
              f"{' and '.join(gaps)}. Add it to _quarto-website.yml or _quarto.yml, "
              f"or write the box as a .callout-note.")
    return 1 if found and fail else 0


if __name__ == "__main__":
    sys.exit(main())
