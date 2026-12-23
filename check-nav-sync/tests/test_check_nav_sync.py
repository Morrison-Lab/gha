"""Tests for check-nav-sync. Run: python3 -m pytest check-nav-sync/tests/ -q"""

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "check-nav-sync.py"
spec = importlib.util.spec_from_file_location("check_nav_sync", SCRIPT)
cns = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cns)

NAVBAR = """website:
  title: Notes
  navbar:
    left:
      - href: index.qmd
        text: Home
      - text: Sets
        menu:
          - chapters/sets.qmd
          - text: Maps
            href: chapters/maps.qmd
      - text: Limits
        menu:
          - text: "---"
          - chapters/limits.qmd
          - text: Another site
            href: https://example.org/a.html
    right:
      - icon: github
        href: https://github.com/x/y
"""
SIDEBAR = """  sidebar:
    contents:
      - index.qmd
      - section: Sets
        contents:
          - href: ./chapters/sets.qmd
            text: What a set is
          - chapters/maps.qmd
      - section: Limits
        contents:
          - chapters/limits.qmd
"""


def run(tmp_path, text, name="_quarto-website.yml", **env):
    (tmp_path / name).write_text(text)
    done = subprocess.run([sys.executable, str(SCRIPT)], cwd=tmp_path, capture_output=True, text=True,
                          env={**os.environ, **env}, check=False)
    return done.returncode, done.stdout + done.stderr


def test_two_lists_that_agree_pass(tmp_path):
    code, out = run(tmp_path, NAVBAR + SIDEBAR)
    assert code == 0 and "Compared 3 page(s)" in out and "::" not in out


@pytest.mark.parametrize("old, new, message", [
    ("          - chapters/maps.qmd\n", "",
     "line=10::chapters/maps.qmd is in the navbar menu 'Sets' but in no sidebar section"),
    ("          - chapters/limits.qmd\n          - text: Another", "          - text: Another",
     "chapters/limits.qmd is in the sidebar section 'Limits' but in no navbar menu"),
    ("section: Limits", "section: Limit theorems",
     "is in the sidebar section 'Limit theorems' but in the navbar menu 'Limits'"),
    # The same page in one more section is a page in a section of another name.
    ("      - section: Limits\n        contents:\n",
     "      - section: Limits\n        contents:\n          - chapters/maps.qmd\n",
     "chapters/maps.qmd is in the sidebar section 'Limits' but in the navbar menu 'Sets'"),
    ("    contents:\n      - index.qmd\n", "    contents: []\n    contents:\n      - index.qmd\n",
     "the key 'contents' is also on line"),
    ("        contents:\n          - chapters/limits.qmd\n", "        contents: auto\n",
     "'Limits' lists its pages with 'auto'"),
    ("          - chapters/limits.qmd\n          - text: Another", "          - auto: 'chapters/l*.qmd'\n          - text: Another",
     "'Limits' lists its pages with 'chapters/l*.qmd'"),
    ("        contents:\n          - chapters/limits.qmd\n", "        contents:\n          - chapters/l*.qmd\n",
     "'Limits' lists its pages with 'chapters/l*.qmd'"),
])
def test_each_difference_is_found(tmp_path, old, new, message):
    whole = NAVBAR + SIDEBAR
    assert whole.count(old) == 1
    code, out = run(tmp_path, whole.replace(old, new))
    assert code == 1 and message in out
    assert out.count("::error") == 1


def test_another_order_is_found_once(tmp_path):
    swapped = SIDEBAR.replace("          - href: ./chapters/sets.qmd\n            text: What a set is\n", "").replace(
        "          - chapters/maps.qmd\n", "          - chapters/maps.qmd\n          - chapters/sets.qmd\n")
    code, out = run(tmp_path, NAVBAR + swapped)
    assert code == 1 and out.count("::error") == 1
    assert "the sidebar lists chapters/maps where the navbar's menus list chapters/sets" in out


def test_nested_sections_and_several_sidebars_are_read(tmp_path):
    sidebar = """  sidebar:
    - id: one
      contents:
        - section: Sets
          contents:
            - section: Basics
              contents:
                - chapters/sets.qmd
            - section: chapters/maps.qmd
    - id: two
      contents:
        - section: chapters/limits.qmd
"""
    code, out = run(tmp_path, NAVBAR + sidebar)
    assert code == 0, out
    code, out = run(tmp_path, NAVBAR + sidebar + "          contents: []\n")
    assert code == 0, out


def test_an_entry_with_text_and_contents_is_a_section(tmp_path):
    code, out = run(tmp_path, NAVBAR + SIDEBAR.replace("section: Sets", "text: Sets"))
    assert code == 0, out


@pytest.mark.parametrize("contents, shown", [
    ("auto", "auto"), ("'chapters/*.qmd'", "chapters/*.qmd"),
    ("\n      - auto: chapters", "chapters"), ("\n      - chapters/*.qmd", "chapters/*.qmd"),
])
def test_a_sidebar_that_quarto_fills_cannot_be_compared(tmp_path, contents, shown):
    code, out = run(tmp_path, NAVBAR + f"  sidebar:\n    contents: {contents}\n")
    assert code == 1 and out.count("::error") == 1
    assert f"'the sidebar' lists its pages with '{shown}'" in out


def test_a_page_listed_twice_has_no_order(tmp_path):
    quick = NAVBAR.replace("      - text: Sets\n",
                           "      - text: Quick\n        menu:\n          - chapters/maps.qmd\n      - text: Sets\n")
    code, out = run(tmp_path, quick + SIDEBAR)
    assert code == 0, out


def test_a_section_with_its_own_page(tmp_path):
    navbar = NAVBAR.replace("          - chapters/limits.qmd\n",
                            "          - chapters/index.qmd\n          - chapters/limits.qmd\n")
    sidebar = SIDEBAR.replace("section: Limits\n", "section: Limits\n        href: chapters/\n")
    code, out = run(tmp_path, navbar + sidebar)
    assert code == 0, out


def test_ignore_takes_pages_and_names(tmp_path):
    extra = NAVBAR + SIDEBAR + "          - chapters/extra.qmd\n      - section: Drafts\n        contents: auto\n"
    assert run(tmp_path, extra)[0] == 1
    assert run(tmp_path, extra, NAVS_IGNORE="Drafts")[0] == 1
    code, out = run(tmp_path, extra, NAVS_IGNORE="Drafts, chapters/extra.qmd")
    assert code == 0, out


def test_a_site_with_one_list_only(tmp_path):
    assert run(tmp_path, "website:\n  navbar:\n    left:\n      - index.qmd\n" + SIDEBAR)[1].count("::error") == 3
    code, out = run(tmp_path, "website:\n  title: x\n")
    assert code == 0 and "Compared 0 page(s)" in out


def test_the_first_config_that_defines_a_website_is_read(tmp_path):
    (tmp_path / "_quarto-website.yml").write_text("format: html\n")
    code, out = run(tmp_path, NAVBAR, name="_quarto.yml")
    assert code == 1 and "file=_quarto.yml" in out
    code, out = run(tmp_path, NAVBAR + SIDEBAR, name="site.yml", NAVS_CONFIG="site.yml")
    assert code == 0 and "site.yml" in out


def test_a_config_it_cannot_read_fails(tmp_path):
    code, out = run(tmp_path, "website: [\n")
    assert code == 1 and "could not read the YAML" in out
    code, out = run(tmp_path, "format: html\n")
    assert code == 1 and "No website is defined" in out


def test_a_byte_order_mark_and_tags_are_read(tmp_path):
    code, out = run(tmp_path, "\ufeff" + NAVBAR + SIDEBAR + "date: !expr Sys.Date()\n")
    assert code == 0, out


def test_fail_false_warns(tmp_path):
    code, out = run(tmp_path, NAVBAR, NAVS_FAIL="false")
    assert code == 0 and "::warning" in out and "::error" not in out


def test_declared_defaults_agree():
    root = HERE.parent.parent
    for path in ("check-nav-sync/action.yml", ".github/workflows/check-nav-sync.yml"):
        text = (root / path).read_text()
        assert f"default: '{cns.DEFAULT_CONFIG}'" in text, path
        fail = text.split("\n      fail:\n" if "workflows" in path else "\n  fail:\n")[1]
        default = next(x for x in fail.splitlines() if x.strip().startswith("default:"))
        assert default.split(":")[1].strip().strip("'") == str(cns._DEFAULT_FAIL).lower(), path
