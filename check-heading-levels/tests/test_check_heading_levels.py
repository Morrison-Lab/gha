"""Unit tests for check-heading-levels.

Covers the three rules (skipped level, page starting too deep, title repeated
as the first heading), what is not counted (fenced divs, code fences, comments,
front matter, the allow marker), include resolution, diff scoping (an untouched
heading is not reflagged, an added one is), the skip-not-fallback guard, and
the defaults the action and the script must agree on.

The script's name has a hyphen, so load it by path.
"""

import importlib.util
import subprocess
from pathlib import Path

import pytest

_DIR = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "check_heading_levels", _DIR / "check-heading-levels.py"
)
assert _spec is not None and _spec.loader is not None
hlv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(hlv)


def page(tmp_path, body, name="page.qmd", title="Newton"):
    path = tmp_path / name
    path.write_text(f'---\ntitle: "{title}"\n---\n\n{body}')
    return str(path)


def kinds(tmp_path, body, **kwargs):
    path = page(tmp_path, body, **kwargs)
    return [(f.kind, f.line) for f in hlv.scan_page(path, str(tmp_path))]


# -- skipped level -----------------------------------------------------------

def test_skipped_level_is_flagged(tmp_path):
    assert kinds(tmp_path, "# A\n\n### B\n") == [("skip", 7)]


def test_next_level_down_is_fine(tmp_path):
    assert kinds(tmp_path, "# A\n\n## B\n\n### C\n\n# D\n") == []


def test_going_back_up_any_distance_is_fine(tmp_path):
    assert kinds(tmp_path, "# A\n\n## B\n\n### C\n\n# D\n") == []


# -- page starts too deep ----------------------------------------------------

def test_page_starting_at_level_two_is_flagged_once(tmp_path):
    assert kinds(tmp_path, "## A\n\n## B\n") == [("deep", 5)]


def test_page_starting_at_level_one_is_fine(tmp_path):
    assert kinds(tmp_path, "# A\n\n# B\n") == []


def test_include_opening_a_page_deep_is_flagged_at_the_include(tmp_path):
    (tmp_path / "_cfg.qmd").write_text("## Configuring R\n")
    found = kinds(tmp_path, "{{< include _cfg.qmd >}}\n\n# A\n")
    assert found == [("deep", 1)]
    path = page(tmp_path, "{{< include _cfg.qmd >}}\n\n# A\n")
    assert hlv.scan_page(path, str(tmp_path))[0].path.endswith("_cfg.qmd")


def test_include_headings_set_the_level_for_the_page(tmp_path):
    (tmp_path / "_cfg.qmd").write_text("# Setup\n")
    assert kinds(tmp_path, "{{< include _cfg.qmd >}}\n\n## A\n") == []


def nested_site(tmp_path, body):
    """A page in ``ch/`` whose subfile names another by its path from ``ch/``."""
    (tmp_path / "ch" / "_s" / "u").mkdir(parents=True)
    (tmp_path / "ch" / "_s" / "u" / "_a.qmd").write_text("{{< include _s/u/_b.qmd >}}\n")
    (tmp_path / "ch" / "_s" / "u" / "_b.qmd").write_text(body + "\n")
    page(tmp_path, "{{< include _s/u/_a.qmd >}}\n", name="ch/p.qmd")


def test_nested_include_written_from_the_pages_folder_is_read(tmp_path, monkeypatch):
    nested_site(tmp_path, "## Deep")
    monkeypatch.chdir(tmp_path)
    found = hlv.scan_page("ch/p.qmd", str(tmp_path))
    assert [(f.kind, Path(f.path).name) for f in found] == [("deep", "_b.qmd")]


def test_the_pages_folder_wins_over_the_subfiles(tmp_path, monkeypatch):
    nested_site(tmp_path, "# Read")
    decoy = tmp_path / "ch" / "_s" / "u" / "_s" / "u"
    decoy.mkdir(parents=True)
    (decoy / "_b.qmd").write_text("# Not read\n")
    monkeypatch.chdir(tmp_path)
    assert [h.text for h, _ in hlv.scan_headings("ch/p.qmd", str(tmp_path))] == ["Read"]


def test_include_that_starts_with_the_sites_own_name_is_read(tmp_path, monkeypatch):
    (tmp_path / "_s").mkdir()
    (tmp_path / "_s" / "_a.qmd").write_text("{{< include mds/_s/_b.qmd >}}\n")
    (tmp_path / "_s" / "_b.qmd").write_text("# Read\n")
    page(tmp_path, "{{< include mds/_s/_a.qmd >}}\n")
    monkeypatch.chdir(tmp_path)
    assert [h.text for h, _ in hlv.scan_headings("page.qmd", str(tmp_path))] == ["Read"]


# -- title repeated ----------------------------------------------------------

def test_first_heading_repeating_the_title_is_flagged(tmp_path):
    assert kinds(tmp_path, "# Newton {#sec-newton}\n\nText.\n") == [("title", 5)]


def test_title_match_ignores_case_and_attributes(tmp_path):
    assert kinds(tmp_path, "# NEWTON {.unnumbered}\n") == [("title", 5)]


def test_a_later_heading_repeating_the_title_is_fine(tmp_path):
    assert kinds(tmp_path, "# A\n\n# Newton\n") == []


def test_a_level_two_start_is_flagged_as_deep_not_as_a_repeated_title(tmp_path):
    assert kinds(tmp_path, "## Newton\n") == [("deep", 5)]


# -- section numbered 0.x ----------------------------------------------------

def test_numbered_level_two_after_an_unnumbered_top_is_flagged(tmp_path):
    body = "# Overview {.unnumbered}\n\n## A\n\n# B\n\n## C\n"
    assert kinds(tmp_path, body) == [("zero", 7)]


def test_dash_shorthand_counts_as_unnumbered(tmp_path):
    assert kinds(tmp_path, "# Overview {-}\n\n## A\n") == [("zero", 7)]


def test_unnumbered_level_two_before_a_numbered_top_is_fine(tmp_path):
    body = "# Overview {.unnumbered}\n\n## Aside {.unnumbered}\n\n# A\n\n## B\n"
    assert kinds(tmp_path, body) == []


def test_numbered_top_first_is_fine(tmp_path):
    assert kinds(tmp_path, "# A\n\n## B\n\n# R {.unnumbered}\n\n## C\n") == []


def test_unnumbered_class_must_be_a_whole_word(tmp_path):
    body = "# Overview {.unnumbered-ish}\n\n## A\n"
    assert kinds(tmp_path, body) == []


def test_numbered_level_two_from_an_include_is_flagged_at_the_include(tmp_path):
    (tmp_path / "_sec.qmd").write_text("## Bernoulli\n")
    path = page(tmp_path, "# Overview {.unnumbered}\n\n{{< include _sec.qmd >}}\n")
    found = hlv.scan_page(path, str(tmp_path))
    assert [(f.kind, f.line) for f in found] == [("zero", 1)]
    assert found[0].path.endswith("_sec.qmd")


def test_page_with_numbering_off_has_no_zero_section(tmp_path):
    path = tmp_path / "page.qmd"
    path.write_text('---\ntitle: "N"\nnumber-sections: false\n---\n\n'
                    "# Welcome {.unnumbered}\n\n## A\n")
    assert hlv.scan_page(str(path), str(tmp_path)) == []


def test_allow_marker_exempts_a_zero_heading(tmp_path):
    body = "# O {-}\n\n## A <!-- check-heading-levels: allow -->\n"
    assert kinds(tmp_path, body) == []


# -- what is not counted -----------------------------------------------------

def test_div_titles_are_not_headings(tmp_path):
    body = "# A\n\n::: {#def-a}\n### Title\n\nText.\n:::\n\n# B\n"
    assert kinds(tmp_path, body) == []


def test_code_fences_and_comments_hold_no_headings(tmp_path):
    body = "# A\n\n```r\n### not a heading\n```\n\n<!--\n### nor this\n-->\n"
    assert kinds(tmp_path, body) == []


def test_allow_marker_exempts_a_heading(tmp_path):
    body = "# A\n\n### B <!-- check-heading-levels: allow -->\n"
    assert kinds(tmp_path, body) == []


# -- files without a title are includes ---------------------------------------

def test_titleless_file_is_not_a_page(tmp_path):
    path = tmp_path / "exm-fragment.qmd"
    path.write_text("### Example\n\nText.\n")
    assert not hlv.is_page(str(path))


def test_underscore_file_is_not_a_page(tmp_path):
    path = tmp_path / "_sub.qmd"
    path.write_text('---\ntitle: "x"\n---\n')
    assert not hlv.is_page(str(path))


def test_first_heading_of_an_include_has_no_predecessor(tmp_path):
    path = tmp_path / "_sub.qmd"
    path.write_text("### Deep\n\n## Up\n")
    assert hlv.scan_subfile(str(path)) == []


def test_skip_inside_an_include_is_flagged(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    path = tmp_path / "_sub.qmd"
    path.write_text("# A\n\n### Deep\n")
    assert [(f.kind, f.line) for f in hlv.scan_subfile(str(path))] == [("skip", 3)]


# -- diff scoping ------------------------------------------------------------

def _git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path, monkeypatch):
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "config", "user.email", "t@example.com")  # phi-allow: synthetic
    _git(tmp_path, "config", "user.name", "T")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_untouched_bad_heading_is_not_reflagged(repo):
    (repo / "page.qmd").write_text('---\ntitle: "T"\n---\n\n# A\n\n### Deep\n')
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "base")
    (repo / "other.qmd").write_text('---\ntitle: "O"\n---\n\n# Fine\n')
    _git(repo, "add", ".")
    report = hlv.run_check("HEAD", ["*.qmd"], [], False)
    assert report.findings == [] and not report.skipped


def test_added_bad_heading_is_flagged(repo):
    (repo / "page.qmd").write_text('---\ntitle: "T"\n---\n\n# A\n')
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "base")
    (repo / "page.qmd").write_text('---\ntitle: "T"\n---\n\n# A\n\n### Deep\n')
    _git(repo, "add", ".")
    report = hlv.run_check("HEAD", ["*.qmd"], [], False)
    assert [(f.path, f.line, f.kind) for f in report.findings] == [("page.qmd", 7, "skip")]


def test_bad_heading_in_an_untouched_include_is_not_reflagged(repo):
    (repo / "_cfg.qmd").write_text("## Configuring R\n")
    (repo / "page.qmd").write_text('---\ntitle: "T"\n---\n\n{{< include _cfg.qmd >}}\n')
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "base")
    (repo / "page.qmd").write_text('---\ntitle: "T"\n---\n\n{{< include _cfg.qmd >}}\n\nMore.\n')
    _git(repo, "add", ".")
    report = hlv.run_check("HEAD", ["*.qmd"], [], False)
    assert report.findings == []


def test_whole_tree_flags_the_include_without_a_diff(repo):
    (repo / "_cfg.qmd").write_text("## Configuring R\n")
    (repo / "page.qmd").write_text('---\ntitle: "T"\n---\n\n{{< include _cfg.qmd >}}\n')
    _git(repo, "add", ".")
    report = hlv.run_check("", ["*.qmd"], [], True)
    assert [(f.path, f.kind) for f in report.findings] == [("_cfg.qmd", "deep")]


def test_no_base_ref_skips_rather_than_scanning(repo):
    (repo / "page.qmd").write_text('---\ntitle: "T"\n---\n\n### Deep\n')
    _git(repo, "add", ".")
    report = hlv.run_check("", ["*.qmd"], [], False)
    assert report.skipped and report.findings == []


# -- defaults the action and the script must agree on -------------------------

def test_action_and_script_agree_on_defaults():
    action = (_DIR / "action.yml").read_text()
    assert "default: 'true'" in action
    assert hlv._DEFAULT_FAIL is True
    assert hlv.DEFAULT_GLOBS == "*.qmd"
    assert "HLV_FAIL" in action and "HLV_BASE_REF" in action


# -- review findings -----------------------------------------------------------

def test_include_inside_a_fenced_div_is_not_counted(tmp_path):
    (tmp_path / "_in.qmd").write_text("### Inside\n")
    body = "# A\n\n::: {#exm-a}\n{{< include _in.qmd >}}\n:::\n\n## B\n"
    assert kinds(tmp_path, body) == []


def test_include_cycle_back_to_the_page_stops(tmp_path):
    (tmp_path / "_loop.qmd").write_text("# Loop\n\n{{< include page.qmd >}}\n")
    path = page(tmp_path, "{{< include _loop.qmd >}}\n")
    assert hlv.scan_page(path, str(tmp_path)) == []


def test_include_through_a_symlink_cycle_stops(tmp_path):
    (tmp_path / "_a.qmd").write_text("# A\n\n{{< include sub/_a.qmd >}}\n")
    (tmp_path / "sub").symlink_to(tmp_path)
    path = page(tmp_path, "{{< include _a.qmd >}}\n")
    assert hlv.scan_page(path, str(tmp_path)) == []


def test_trailing_hash_without_space_is_part_of_the_text(tmp_path):
    path = page(tmp_path, "# Learning C#\n")
    first = hlv.scan_headings(path, str(tmp_path))[0][0]
    assert first.text == "Learning C#"


def test_closing_hashes_after_a_space_are_dropped(tmp_path):
    path = page(tmp_path, "# Newton ##\n")
    assert hlv.scan_headings(path, str(tmp_path))[0][0].text == "Newton"
    assert kinds(tmp_path, "# Newton ##\n") == [("title", 5)]


def test_folded_multiline_title_is_read(tmp_path):
    path = tmp_path / "page.qmd"
    path.write_text("---\ntitle: >-\n  Newton's\n  method\nformat: html\n---\n\n# Newton's method\n")
    assert hlv.page_title(hlv.read_lines(str(path))) == "Newton's method"
    assert [(f.kind) for f in hlv.scan_page(str(path), str(tmp_path))] == ["title"]


def test_read_lines_sees_a_rewritten_file(tmp_path):
    path = tmp_path / "f.qmd"
    path.write_text("one\n")
    assert hlv.read_lines(str(path)) == ["one"]
    path.write_text("one\ntwo\n")
    assert hlv.read_lines(str(path)) == ["one", "two"]


def test_moved_heading_is_flagged_like_a_new_one(repo):
    # The long block under "# A" keeps git from treating it as the moved one,
    # so the moved line is "## X", whose text is unchanged.
    prose = "\n".join(f"line {n}" for n in range(1, 6))
    front = '---\ntitle: "T"\n---\n\n'
    (repo / "page.qmd").write_text(f"{front}## A\n\n{prose}\n\n## X\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "base")
    (repo / "page.qmd").write_text(f"{front}### X\n\n# A\n\n{prose}\n")
    _git(repo, "add", ".")
    report = hlv.run_check("HEAD", ["*.qmd"], [], False)
    assert [(f.line, f.kind) for f in report.findings] == [(5, "deep")]


def test_an_added_bad_heading_in_a_quoted_file_name_is_flagged(repo):
    # ls-files quotes a name holding a double quote unless run with -z (gha#1923).
    (repo / "page.qmd").write_text('---\ntitle: "T"\n---\n\n# A\n')
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "base")
    (repo / 'q"u.qmd').write_text('---\ntitle: "Q"\n---\n\n# A\n\n### Deep\n')
    _git(repo, "add", ".")
    report = hlv.run_check("HEAD", ["*.qmd"], [], False)
    assert [(f.path, f.line, f.kind) for f in report.findings] == [('q"u.qmd', 7, "skip")]
