"""Tests for link-terms.py: it links what check-term-links flags, on the site that publishes each definition."""

import importlib.util
import json
import os
import subprocess
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "link-terms.py"
CHECK = Path(__file__).resolve().parents[1] / "check-term-links.py"
spec = importlib.util.spec_from_file_location("link_terms", SCRIPT)
lt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lt)

SET_DEF = """\
::: {#def-set}

#### Set

A **set** is a collection of objects.

:::
"""

# A subfile written in the first site's sources and published on the second.
CLASS_DEF = """\
::: {#def-equivalence-class}

#### Equivalence class

The **equivalence class** of an element is the set of elements related to it.

:::
"""


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def make_sites(tmp_path: Path):
    """Two sites: `a` defines both terms in its sources, `b` publishes the class page."""
    write(tmp_path / "a" / "sets.qmd", SET_DEF)
    write(tmp_path / "a" / "_subfiles" / "_class_def.qmd", CLASS_DEF)
    write(tmp_path / "b" / "index.qmd", "# Relations\n")
    a_index = write(tmp_path / "a.json", json.dumps({"ids": {"def-set": "sets.html"}}))
    b_index = write(tmp_path / "b.json", json.dumps({"ids": {"def-equivalence-class": "classes.html"}}))
    return [
        f"{tmp_path / 'a'}=https://example.org/a={a_index}",
        f"{tmp_path / 'b'}=https://example.org/b={b_index}",
    ]


def run(tmp_path: Path, page: str, extra=()):
    work = tmp_path / "work"
    target = write(work / "hw.qmd", page)
    sites = make_sites(tmp_path)
    argv = [a for s in sites for a in ("--site", s)] + list(extra) + [str(target)]
    cwd = os.getcwd()
    os.chdir(work)
    try:
        lt.main(argv)
    finally:
        os.chdir(cwd)
    return target.read_text(encoding="utf-8")


def test_links_first_use_only(tmp_path):
    out = run(tmp_path, "::: {#exr-a}\n\nIs this set a set?\n\n:::\n")
    assert out.count("](https://example.org/a/sets.html#def-set)") == 1
    assert "[set](https://example.org/a/sets.html#def-set) a set?" in out


def test_definition_goes_to_the_site_that_publishes_it(tmp_path):
    out = run(tmp_path, "::: {#exr-a}\n\nFind the equivalence class of 3.\n\n:::\n")
    assert "[equivalence class](https://example.org/b/classes.html#def-equivalence-class)" in out


def test_scope_leaves_other_paths_alone(tmp_path):
    config = write(tmp_path / "config.json", json.dumps({"scopes": {"set": ["topics/**"]}}))
    out = run(tmp_path, "::: {#exr-a}\n\nA set.\n\n:::\n", ["--config", str(config)])
    assert "](https" not in out


def test_allow_file_words_stay_plain(tmp_path):
    allow = write(tmp_path / "allow.txt", "set\n")
    out = run(tmp_path, "::: {#exr-a}\n\nA set.\n\n:::\n", ["--allow-file", str(allow)])
    assert "](https" not in out


def test_publish_only_site_places_ids_but_teaches_no_terms(tmp_path):
    write(tmp_path / "c.json", json.dumps({"ids": {"def-power": "algebra.html"}}))
    page = "::: {#exr-a}\n\nSee the [power](https://example.org/c/algebra.html#def-power) of a set.\n\n:::\n"
    out = run(tmp_path, page, ["--site", f"=https://example.org/c={tmp_path / 'c.json'}"])
    assert "[set](https://example.org/a/sets.html#def-set)" in out


def test_existing_links_code_and_math_are_untouched(tmp_path):
    page = "::: {#exr-a}\n\nThe `set` and $set$ and [set](#def-set).\n\n:::\n"
    out = run(tmp_path, page)
    assert out == page


def test_output_passes_the_check(tmp_path):
    out = run(tmp_path, "::: {#exr-a}\n\nEvery set has an equivalence class.\n\n:::\n")
    work = tmp_path / "work"
    subprocess.run(["git", "init", "-q"], cwd=work, check=True)
    subprocess.run(["git", "add", "hw.qmd"], cwd=work, check=True)
    env = dict(os.environ, TERM_LINKS_WHOLE_TREE="true", TERM_LINKS_GLOBS="*.qmd",
               TERM_LINKS_TERMS_DIRS=f"{tmp_path / 'a'} {tmp_path / 'b'}", TERM_LINKS_FAIL="true")
    res = subprocess.run(["python3", str(CHECK)], cwd=work, env=env, capture_output=True, text=True)
    assert res.returncode == 0, res.stdout + res.stderr
    assert "](https" in out


def test_an_alias_name_links_to_its_published_alias_id(tmp_path):
    index = write(tmp_path / "n.json", json.dumps(
        {"ids": {"def-nonnegative-integers": "sets.html", "def-natural-numbers": "sets.html"}}))
    write(tmp_path / "n" / "sets.qmd",
          '::: {#def-nonnegative-integers aliases="def-natural-numbers"}\n\n'
          "#### Non-negative integers, natural numbers\n\n:::\n")
    out = run(tmp_path, "::: {#exr-a}\n\nThe natural numbers and the non-negative integers.\n\n:::\n",
              ["--site", f"{tmp_path / 'n'}=https://example.org/n={index}"])
    assert "[natural numbers](https://example.org/n/sets.html#def-natural-numbers)" in out
    assert "[non-negative integers](https://example.org/n/sets.html#def-nonnegative-integers)" in out
