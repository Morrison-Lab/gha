# check-one-function-per-file: allow-multiple
"""What a Quarto document's configuration holds, and whether it loads a Lua filter.

Quarto gathers a document's filters from its front matter and from the
``_metadata.yml`` and ``_quarto*.yml`` files in its folder and the folders
above it, each of which can name more files under ``metadata-files``. A filter
is a file, or an extension that contributes filters; a custom format or project
type is an extension too, and brings its own.

Every ``filters`` key counts, whatever format or profile it is under, so a
document that loads the filter for one format counts as loading it.
"""

import os
from pathlib import Path
from typing import Iterator, List, Set, Tuple

CONFIG_GLOBS = ("_quarto*.yml", "_quarto*.yaml", "_metadata.yml", "_metadata.yaml")


def parse(text: str) -> object:
    """The YAML value of ``text``, with a Quarto tag such as ``!expr`` read as no value."""
    import yaml  # here, so that a run with nothing to look up needs no package

    class Loader(yaml.SafeLoader):
        """A safe loader that accepts any tag."""

    Loader.add_multi_constructor("!", lambda loader, suffix, node: None)
    return yaml.load(text, Loader=Loader)


def front_matter(page: Path) -> str:
    """The text of the page's front matter, or an empty string."""
    lines = page.read_text(encoding="utf-8", errors="replace").splitlines()
    # Before a blank line, `---` is a slide break, as in Pandoc.
    if len(lines) < 2 or lines[0].rstrip() != "---" or not lines[1].strip():
        return ""
    for number, line in enumerate(lines[1:], 1):
        if line.strip() in ("---", "..."):
            return "\n".join(lines[1:number])
    return ""


def values(config: object, key: str) -> Iterator[object]:
    """Each value under ``key``, in ``config`` or a mapping in it; a list's items one by one."""
    if isinstance(config, dict):
        for name, value in config.items():
            if name == key:
                yield from value if isinstance(value, list) else [value]
            yield from values(value, key)


def filter_names(config: object) -> Set[str]:
    """The filters ``config`` lists: ``a.lua``, or ``{path: a.lua, at: ...}``."""
    entries = (v.get("path") if isinstance(v, dict) else v for v in values(config, "filters"))
    return {entry for entry in entries if isinstance(entry, str)}


def extension_names(config: object) -> Set[str]:
    """The extensions ``config`` may use: as a filter, a format, or a project type."""
    names = filter_names(config)
    for value in values(config, "format"):
        formats = value if isinstance(value, dict) else [value]
        # The format "lab-html" is the "html" format of the extension "lab".
        names.update(str(name).rpartition("-")[0] for name in formats)
    names.update(v["type"] for v in values(config, "project")
                 if isinstance(v, dict) and isinstance(v.get("type"), str))
    return names - {""}


def configs(root: Path, page: Path) -> Iterator[Tuple[Path, object]]:
    """``(folder, YAML value)`` for the front matter and each config file of ``page``."""
    queue: List[Tuple[Path, object]] = [(page.parent, parse(front_matter(page)))]
    seen: Set[Path] = set()

    def read(path: Path) -> None:
        # os.path.isfile, since a link can dangle and a name can be too long.
        if os.path.isfile(path) and path not in seen:
            seen.add(path)
            queue.append((path.parent, parse(path.read_text(encoding="utf-8", errors="replace"))))

    for folder in folders(root, page):
        for pattern in CONFIG_GLOBS:
            for path in sorted(folder.glob(pattern)):
                read(path)
    while queue:
        folder, config = queue.pop()
        yield folder, config
        for name in values(config, "metadata-files"):
            if isinstance(name, str):
                read(root / name.lstrip("/") if name.startswith("/") else folder / name)


def folders(root: Path, page: Path) -> List[Path]:
    """The folder of ``page`` and each folder above it, up to ``root``."""
    return [folder for folder in page.parents if folder == root or root in folder.parents]


def extension_configs(folder: Path, name: str) -> List[object]:
    """The parsed ``_extension.yml`` of ``name`` in ``folder``'s ``_extensions``, if it is there.

    Quarto finds ``qwx`` in ``_extensions/qwx`` or in any owner's folder, such
    as ``_extensions/Morrison-Lab/qwx``.
    """
    top = folder / "_extensions"
    homes = [top, *(p for p in top.iterdir() if p.is_dir())] if top.is_dir() else []
    files = [home / name / f"_extension.{end}" for home in homes for end in ("yml", "yaml")]
    return [parse(path.read_text(encoding="utf-8", errors="replace"))
            for path in files if os.path.isfile(path)]


def loads_filter(root: Path, page: Path, wanted: str) -> bool:
    """Whether ``page``, a document under ``root``, loads the filter file ``wanted``.

    A config file that is not valid YAML raises ``yaml.YAMLError``.
    """
    names: Set[str] = set()
    extensions: Set[str] = set()
    for _, config in configs(root, page):
        names |= filter_names(config)
        extensions |= extension_names(config)
    for folder in folders(root, page):
        for extension in extensions:
            for config in extension_configs(folder, extension):
                names |= filter_names(config)
    return any(name.rsplit("/", 1)[-1] == wanted for name in names)
