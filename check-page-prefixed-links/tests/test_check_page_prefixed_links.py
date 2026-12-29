"""Unit tests for check-page-prefixed-links, over throwaway git sites.

The script's name has hyphens, so load it by path.
"""

import importlib.util
import subprocess
from pathlib import Path

import pytest
import yaml

_DIR = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "check_page_prefixed_links", _DIR / "check-page-prefixed-links.py")
assert _spec is not None and _spec.loader is not None
cpp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cpp)

QWX = "filters:\n  - Morrison-Lab/qwx\n"
LDS = "format:\n  html:\n    filters:\n      - filters/site-xrefs.lua\n"
HANDOUT = "format:\n  {}:\n    filters:\n      - _extensions/Morrison-Lab/qwx/cross-page-refs.lua\n"
PAGES = "project:\n  render:\n    - ideas.qmd\n    - page.qmd\n"
RISK = "::: {#def-risk}\n#### Risk\nA mean loss.\n:::\n"
LINK = "See [risk](ideas.qmd#def-risk).\n"


def _git(cwd, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=cwd, check=True,
                   stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def _write(root, files):
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


@pytest.fixture
def check(tmp_path, monkeypatch):
    """Commit ``before``, commit ``after`` on top, and run main() over the second commit."""
    monkeypatch.chdir(tmp_path)
    for name in ("BASE_REF", "GLOBS", "PATHS_IGNORE", "FAIL", "WHOLE_TREE"):
        monkeypatch.delenv(f"CPP_{name}", raising=False)
    _git(tmp_path, "init", "-q", "-b", "main")

    def go(after, before=None, config=QWX, **settings):
        _write(tmp_path, {"_quarto.yml": config, "ideas.qmd": RISK, "page.qmd": "Text.\n", **(before or {})})
        _git(tmp_path, "add", "-A")
        _git(tmp_path, "commit", "-q", "-m", "base")
        _write(tmp_path, after)
        _git(tmp_path, "add", "-A")
        _git(tmp_path, "commit", "-q", "--allow-empty", "-m", "change")
        for name, value in {"BASE_REF": "HEAD^1", **settings}.items():
            monkeypatch.setenv(f"CPP_{name}", value)
        return cpp.main()
    return go


def test_an_added_link_is_flagged(check, capsys):
    assert check({"page.qmd": LINK}) == 1
    out = capsys.readouterr().out
    assert "::error file=page.qmd,line=1::" in out
    assert "[text](#def-risk) or @def-risk" in out


def test_fail_false_only_warns(check, capsys):
    assert check({"page.qmd": LINK}, FAIL="false") == 0
    assert "::warning file=page.qmd,line=1::" in capsys.readouterr().out


@pytest.mark.parametrize("config", [
    QWX, LDS, "filters:\n  - cross-page-refs.lua\n",
    "filters:\n  - _extensions/Morrison-Lab/qwx/cross-page-refs.lua\n",
    'filters:\n  - "Morrison-Lab/qwx"  # links\n',
    "filters:\n  - path: cross-page-refs.lua\n    at: pre-quarto\n",
    "filters:\n  - path: slidebreak\n    at: pre-quarto\n  - cross-page-refs.lua\n",
    "filters:\n- cross-page-refs.lua\n",
    HANDOUT.format("html"), HANDOUT.format('"html"'),
    HANDOUT.format("pdf") + "  html:\n    filters:\n      - Morrison-Lab/qwx\n",
    HANDOUT.format("pdf") + "filters:\n  - Morrison-Lab/qwx\n"])
def test_a_site_with_a_resolver_is_checked(check, config):
    assert check({"page.qmd": LINK}, config=config + PAGES) == 1


@pytest.mark.parametrize("config", [
    "filters:\n  - cross-site-xrefs.lua\n",
    "filters:\n  - _extensions/Morrison-Lab/qwx/label-first.lua\n",
    "# filters/site-xrefs.lua is lds's\nfilters: []\n",
    HANDOUT.format("pdf"), HANDOUT.format("docx"), LDS.replace("html", "pdf"),
    "format:\n  html:\n    toc: true\n  \"pdf\":\n    filters:\n      - cross-page-refs.lua\n",
    "format:\n  html:\n    toc: true\n  gfm+emoji:\n    filters:\n      - cross-page-refs.lua\n",
    "filters:\n  - slidebreak\n" + HANDOUT.format("pdf") + "  html:\n    filters:\n      - custom-callout\n",
    "format:\n  html:\n    filters:\n      - slidebreak\n  docx:\n    filters:\n    - cross-page-refs.lua\n"])
def test_a_site_without_one_is_skipped(check, capsys, config):
    assert check({"page.qmd": LINK}, config=config) == 0
    assert "Skipped" in capsys.readouterr().out


@pytest.mark.parametrize("text", [
    "See [risk](#def-risk) and @def-risk.\n",
    "See [the page](ideas.qmd).\n",
    "See [risk](https://example.org/ideas.html#def-risk).\n",
    "See [reading](ideas.qmd#further-reading).\n",
    "Write `[risk](ideas.qmd#def-risk)`.\n",
    "<!-- [risk](ideas.qmd#def-risk) -->\n",
    "<!--\n[risk](ideas.qmd#def-risk)\n-->\n",
    "```markdown\n[risk](ideas.qmd#def-risk)\n```\n",
    "````\n```\n[risk](ideas.qmd#def-risk)\n```\n````\n",
    "```{r}\n# [risk](ideas.qmd#def-risk)\n```\n",
    "<!-- check-page-prefixed-links: allow: a quoted example -->\n" + LINK])
def test_these_pass(check, text):
    assert check({"page.qmd": text}) == 0


@pytest.mark.parametrize("text", [
    "See [risk](ideas.html#def-risk).\n",
    'See [risk](ideas.qmd#def-risk "Risk").\n',
    "See [risk](../chapters/old.qmd#def-risk).\n",
    "See [risk][r].\n\n[r]: ideas.qmd#def-risk\n",
    "```\ncode\n```\n" + LINK,
    "<!-- check-page-prefixed-links: allow: -->\n" + LINK])
def test_these_are_flagged(check, text):
    assert check({"page.qmd": text}) == 1


def test_an_id_two_pages_hold_keeps_its_page(check):
    assert check({"page.qmd": LINK}, {"other.qmd": RISK}) == 0


def test_an_id_no_page_holds_is_left_to_the_link_checker(check):
    assert check({"page.qmd": LINK.replace("risk)", "gone)")}) == 0


def test_a_second_holder_counts_with_its_id_after_a_class(check):
    other = '::: {.callout title="# One" #def-risk}\nText.\n:::\n'
    assert check({"page.qmd": LINK}, {"other.qmd": other}) == 0


def test_an_id_after_a_class_is_found(check):
    files = {"ideas.qmd": "::: {.reading #read-risk}\nText.\n:::\n\n## Loss {.unnumbered #sec-loss}\n"}
    page = {"page.qmd": "[a](ideas.qmd#read-risk)\n[b](ideas.qmd#sec-loss)\n"}
    assert check(page, files, FAIL="true") == 1


@pytest.mark.parametrize("target", ["labs/b.qmd", "mds/functions.qmd", "_draft.qmd"])
def test_a_link_out_of_the_sites_pages_passes(check, target):
    files = {"labs/b.qmd": RISK, "_draft.qmd": RISK}
    assert check({"page.qmd": f"See [risk]({target}#def-risk).\n"}, files) == 0


def test_a_link_in_a_subfile_is_read_from_its_page(check):
    files = {"chapters/new.qmd": RISK, "ideas.qmd": "Text.\n"}
    link = {"chapters/_subfiles/a/_rem-x.qmd": "See [risk](new.qmd#def-risk).\n"}
    assert check(link, files) == 1


def test_a_commented_include_does_not_count(check):
    files = {"other.qmd": "<!-- {{< include /_def.qmd >}} -->\n", "_def.qmd": RISK}
    assert check({"page.qmd": LINK}, files) == 1


def test_a_root_include_counts(check):
    files = {"chapters/other.qmd": "{{< include /_def.qmd >}}\n", "_def.qmd": RISK}
    assert check({"page.qmd": LINK}, files) == 0


def test_a_moved_anchor_is_not_a_holder(check):
    files = {"old.qmd": "[]{#def-risk}\n"}
    assert check({"page.qmd": LINK}, files, config=LDS + PAGES + "    - old.qmd\n") == 1


def test_a_page_lds_does_not_render_holds_nothing(check):
    assert check({"page.qmd": LINK}, {"draft.qmd": RISK, "ideas.qmd": "Text.\n"}, config=LDS + PAGES) == 0


@pytest.mark.parametrize("source", ["README.qmd", "old.qmd"])
def test_a_file_the_site_does_not_render_is_not_read(check, source):
    config = QWX + "project:\n  render:\n    - \"!old.qmd\"\n"
    assert check({source: LINK}, config=config) == 0


def test_a_file_lds_does_not_render_is_not_read(check):
    assert check({"draft.qmd": LINK}, config=LDS + PAGES) == 0


def test_one_deleted_link_excuses_one_copy(check, capsys):
    assert check({"page.qmd": "Now " + LINK + "\n" + LINK}, {"page.qmd": "Was " + LINK}) == 1
    assert "1 link(s)" in capsys.readouterr().out


def test_an_excluded_page_does_not_count(check):
    config = QWX + "project:\n  render:\n    - \"!old.qmd\"\n"
    assert check({"page.qmd": LINK}, {"old.qmd": RISK}, config=config) == 1


def test_an_included_id_belongs_to_the_page(check, capsys):
    files = {"ideas.qmd": "{{< include _subfiles/_def-risk.qmd >}}\n", "_subfiles/_def-risk.qmd": RISK}
    assert check({"_subfiles/_rem-loss.qmd": LINK}, files) == 1
    assert "which is ideas.qmd" in capsys.readouterr().out


def test_an_equation_counts_only_where_the_filter_finds_it(check):
    files = {"ideas.qmd": "$$\nx = 1\n$$ {#eq-one}\n\n```{r}\n#| label: fig-one\nplot(1)\n```\n"}
    page = {"page.qmd": "See [it](ideas.qmd#eq-one) and [this](ideas.qmd#fig-one).\n"}
    assert check(page, files) == 0


def test_an_equation_counts_on_lds(check, capsys):
    files = {"ideas.qmd": "$$\nx = 1\n$$ {#eq-one}\n\n```{r}\n#| label: fig-one\nplot(1)\n```\n"}
    page = {"page.qmd": "See [it](ideas.qmd#eq-one) and [this](ideas.qmd#fig-one).\n"}
    assert check(page, files, config=LDS + PAGES) == 1
    assert "2 link(s)" in capsys.readouterr().out


def test_a_section_heading_counts(check):
    files = {"ideas.qmd": "## Risk {#sec-risk}\n"}
    assert check({"page.qmd": "See [it](ideas.qmd#sec-risk).\n"}, files) == 1


def test_a_reflowed_link_is_not_new(check):
    assert check({"page.qmd": "Now " + LINK}, {"page.qmd": LINK}) == 0


def test_whole_tree_counts_old_links(check, capsys):
    assert check({}, {"page.qmd": LINK}, WHOLE_TREE="true", BASE_REF="", FAIL="false") == 0
    assert "1 link(s)" in capsys.readouterr().out


def test_paths_ignore(check):
    assert check({"page.qmd": LINK}, PATHS_IGNORE="page.qmd") == 0


def test_no_base_skips(check, capsys):
    assert check({"page.qmd": LINK}, BASE_REF="") == 0
    assert "Skipped" in capsys.readouterr().out


def test_an_unknown_base_skips_with_a_warning(check, capsys):
    assert check({"page.qmd": LINK}, BASE_REF="nope") == 0
    assert "::warning::" in capsys.readouterr().out


def test_defaults_agree():
    action = yaml.safe_load((_DIR / "action.yml").read_text(encoding="utf-8"))["inputs"]
    workflow = yaml.safe_load(
        (_DIR.parent / ".github/workflows/check-page-prefixed-links.yml").read_text(encoding="utf-8"))
    inputs = workflow[True]["workflow_call"]["inputs"]
    assert action["globs"]["default"] == inputs["globs"]["default"] == cpp.DEFAULT_GLOBS
    assert action["fail"]["default"] == str(inputs["fail"]["default"]).lower() == str(cpp._DEFAULT_FAIL).lower()
    assert action["whole-tree"]["default"] == str(inputs["whole-tree"]["default"]).lower() == "false"
