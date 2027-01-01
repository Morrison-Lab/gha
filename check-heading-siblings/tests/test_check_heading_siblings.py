"""Unit tests for check-heading-siblings: grouping, includes, diff scoping, defaults."""

import importlib.util
import subprocess
from pathlib import Path

_DIR = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "check_heading_siblings", _DIR / "check-heading-siblings.py")
assert _spec is not None and _spec.loader is not None
chs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(chs)


def lines(text):
    return [chs.Source("p.qmd", n, t) for n, t in enumerate(text.split("\n"), 1)]


def sections(n, level=2):
    return "\n\n".join(f"{'#' * level} S{i}\n\ntext" for i in range(n))


def test_default_limit_is_seven():
    assert chs.DEFAULT_MAX == 7


def test_seven_siblings_pass_and_eight_are_flagged():
    seven = chs.headings(lines(sections(7)))
    eight = chs.headings(lines(sections(8)))
    assert chs.crowded_groups(seven, 7) == []
    assert len(chs.crowded_groups(eight, 7)) == 1


def test_same_level_under_different_parents_are_separate_groups():
    text = "# A\n\n" + sections(5, 2) + "\n\n# B\n\n" + sections(5, 2)
    assert chs.crowded_groups(chs.headings(lines(text)), 7) == []


def test_nested_levels_are_not_added_to_the_parents_count():
    text = "\n".join(f"## S{i}\n\n### a\n\n### b\n" for i in range(5))
    assert chs.crowded_groups(chs.headings(lines(text)), 7) == []


def test_eight_children_under_one_parent_are_flagged():
    text = "# P\n\n" + sections(8, 2)
    groups = chs.crowded_groups(chs.headings(lines(text)), 7)
    assert [len(m) for _, m in groups] == [8]


def test_headings_in_code_and_comments_are_ignored():
    text = ("```r\n" + "\n".join(f"# c{i}" for i in range(10)) + "\n```\n"
            "<!--\n" + "\n".join(f"## x{i}" for i in range(10)) + "\n-->\n"
            "## Real\n")
    assert [h.title for h in chs.headings(lines(text))] == ["Real"]


def test_yaml_comments_in_front_matter_are_not_headings():
    text = '---\ntitle: "P"\n# a yaml comment\n---\n\n## Real\n'
    assert [h.title for h in chs.headings(lines(text))] == ["Real"]
    assert chs.headings(lines(text))[0].parent == -1


def test_attributes_are_stripped_from_titles():
    assert chs.headings(lines("## Title {#sec-t .hl}"))[0].title == "Title"


def test_includes_are_expanded_with_origin(tmp_path):
    sub = tmp_path / "_sub.qmd"
    sub.write_text(sections(8) + "\n")
    page = tmp_path / "page.qmd"
    page.write_text('---\ntitle: "P"\n---\n\n{{< include _sub.qmd >}}\n')
    found = chs.headings(chs.expand(str(page), str(tmp_path)))
    assert len(found) == 8 and found[0].path.endswith("_sub.qmd")


def nested_site(tmp_path, body):
    """A page in ``ch/`` whose subfile names another by its path from ``ch/``."""
    (tmp_path / "ch" / "_s" / "u").mkdir(parents=True)
    (tmp_path / "ch" / "p.qmd").write_text('---\ntitle: "P"\n---\n\n{{< include _s/u/_a.qmd >}}\n')
    (tmp_path / "ch" / "_s" / "u" / "_a.qmd").write_text("{{< include _s/u/_b.qmd >}}\n")
    (tmp_path / "ch" / "_s" / "u" / "_b.qmd").write_text(body + "\n")


def test_nested_include_written_from_the_pages_folder_is_expanded(tmp_path, monkeypatch):
    nested_site(tmp_path, sections(8))
    monkeypatch.chdir(tmp_path)
    out = chs.scan_page("ch/p.qmd", str(tmp_path), {"ch/_s/u/_b.qmd": [1]}, 7)
    assert [(f.path, f.count) for f in out] == [("ch/_s/u/_b.qmd", 8)]


def test_the_pages_folder_wins_over_the_subfiles(tmp_path, monkeypatch):
    nested_site(tmp_path, "# Read")
    decoy = tmp_path / "ch" / "_s" / "u" / "_s" / "u"
    decoy.mkdir(parents=True)
    (decoy / "_b.qmd").write_text("# Not read\n")
    monkeypatch.chdir(tmp_path)
    found = chs.headings(chs.expand("ch/p.qmd", str(tmp_path)))
    assert [h.title for h in found] == ["Read"]


def test_page_outside_the_folders_above_the_subfile_is_searched(tmp_path, monkeypatch):
    (tmp_path / "slides").mkdir()
    (tmp_path / "ch").mkdir()
    (tmp_path / "slides" / "d.qmd").write_text("{{< include ../ch/_a.qmd >}}\n")
    (tmp_path / "ch" / "_a.qmd").write_text("{{< include _b.qmd >}}\n")
    (tmp_path / "slides" / "_b.qmd").write_text("# Read\n")
    monkeypatch.chdir(tmp_path)
    found = chs.headings(chs.expand("slides/d.qmd", str(tmp_path)))
    assert [h.title for h in found] == ["Read"]


def test_include_cycle_terminates(tmp_path):
    a = tmp_path / "a.qmd"
    a.write_text("{{< include a.qmd >}}\n## X\n")
    assert [h.title for h in chs.headings(chs.expand(str(a), str(tmp_path)))] == ["X"]


def test_allow_marker_exempts_a_page(tmp_path):
    page = tmp_path / "page.qmd"
    page.write_text('---\ntitle: "P"\n---\n<!-- check-heading-siblings: allow -->\n'
                    + sections(9))
    assert chs.scan_page(str(page), str(tmp_path), None, 7) == []


def test_untouched_group_is_not_flagged_but_whole_tree_flags_it(tmp_path):
    page = tmp_path / "page.qmd"
    page.write_text('---\ntitle: "P"\n---\n\n' + sections(9))
    assert chs.scan_page(str(page), str(tmp_path), {}, 7) == []
    assert len(chs.scan_page(str(page), str(tmp_path), None, 7)) == 1


def test_group_with_an_added_heading_is_flagged_on_it(tmp_path):
    page = tmp_path / "page.qmd"
    page.write_text('---\ntitle: "P"\n---\n\n' + sections(9))
    found = chs.headings(chs.expand(str(page), str(tmp_path)))
    target = found[3]
    touched = {target.path: [target.line]}
    out = chs.scan_page(str(page), str(tmp_path), touched, 7)
    assert len(out) == 1 and out[0].line == target.line and out[0].count == 9


def test_added_body_line_does_not_flag(tmp_path):
    page = tmp_path / "page.qmd"
    page.write_text('---\ntitle: "P"\n---\n\n' + sections(9))
    touched = {chs.os.path.normpath(str(page)): [7]}
    assert chs.scan_page(str(page), str(tmp_path), touched, 7) == []


def test_parse_diff_collects_added_lines():
    diff = "+++ b/a.qmd\n@@ -1,0 +2,2 @@\n+## One\n+\n"
    assert chs.parse_diff(diff) == {"a.qmd": [2]}


def test_end_to_end_in_a_git_repo(tmp_path, monkeypatch):
    def git(*args):
        subprocess.run(["git", *args], cwd=tmp_path, check=True,
                       capture_output=True)
    git("init", "-q", "-b", "main")
    git("config", "user.email", "t@example.com")  # phi-allow: synthetic test address
    git("config", "user.name", "t")
    page = tmp_path / "page.qmd"
    page.write_text('---\ntitle: "P"\n---\n\n' + sections(7) + "\n")
    git("add", ".")
    git("commit", "-q", "-m", "base")
    base = subprocess.run(["git", "rev-parse", "HEAD"], cwd=tmp_path, text=True,
                          capture_output=True, check=True).stdout.strip()
    page.write_text(page.read_text() + "\n## Extra\n")
    git("commit", "-qam", "add")
    monkeypatch.chdir(tmp_path)
    report = chs.run_check(base, ["*.qmd"], [], False, 7)
    assert not report.skipped and len(report.findings) == 1
    assert report.findings[0].count == 8
    assert chs.run_check("", ["*.qmd"], [], False, 7).skipped


def test_fails_by_default():
    root = Path(__file__).resolve().parent.parent
    action = (root / "action.yml").read_text()
    workflow = (root.parent / ".github" / "workflows" / "check-heading-siblings.yml").read_text()
    assert "default: 'true'" in action.split("  fail:")[1].split("runs:")[0]
    assert "default: true" in workflow.split("      fail:")[1].split("jobs:")[0]
    assert 'fail = diffscope.env_flag("CHS_FAIL", True)' in (root / "check-heading-siblings.py").read_text()


def test_default_minimum_is_two():
    assert chs.DEFAULT_MIN == 2


def test_lone_top_heading_is_found_even_with_subsections():
    found = chs.headings(lines("# Only\n\ntext\n\n## A\n\n## B\n"))
    assert chs.lone_top_heading(found, 2).title == "Only"


def test_two_top_headings_and_no_headings_are_not_lone():
    two = chs.headings(lines(sections(2, 1)))
    assert chs.lone_top_heading(two, 2) is None
    assert chs.lone_top_heading([], 2) is None


def test_minimum_zero_turns_the_rule_off():
    found = chs.headings(lines("# Only\n"))
    assert chs.lone_top_heading(found, 0) is None


def test_lone_heading_is_flagged_only_when_the_diff_adds_it(tmp_path):
    page = tmp_path / "page.qmd"
    page.write_text('---\ntitle: "P"\n---\n\n# Only\n\ntext\n')
    found = chs.headings(chs.expand(str(page), str(tmp_path)))
    assert chs.scan_page(str(page), str(tmp_path), {}, 7, 2) == []
    touched = {found[0].path: [found[0].line]}
    out = chs.scan_page(str(page), str(tmp_path), touched, 7, 2)
    assert len(out) == 1 and out[0].lone and out[0].line == found[0].line
    assert "only top-level heading" in chs.format_message(out[0])
    assert len(chs.scan_page(str(page), str(tmp_path), None, 7, 2)) == 1
    assert chs.scan_page(str(page), str(tmp_path), None, 7) == []


def test_callout_titles_and_unnumbered_headings_are_not_outline_entries():
    text = ("::: {.callout-note collapse=true}\n# Source\n\ntext\n:::\n\n"
            "# Body\n\n# References {#references .unnumbered}\n")
    assert [h.title for h in chs.headings(lines(text))] == ["Body"]
    assert chs.lone_top_heading(chs.headings(lines(text)), 2).title == "Body"


def test_unnumbered_headings_do_not_count_toward_the_max_rule():
    text = "# Body\n\n" + "\n\n".join(f"## U{i} {{.unnumbered}}" for i in range(9))
    assert chs.crowded_groups(chs.headings(lines(text)), 7) == []


def outline(text):
    return chs.headings(lines(text), outline=True)


def test_lone_numbered_subheading_is_found():
    found = outline("# One\n\n## Only child\n\n# Two\n\n## A\n\n## B\n")
    lone = chs.lone_subheadings(found)
    assert [(found[p].title, h.title) for p, h in lone] == [("One", "Only child")]


def test_two_numbered_children_and_top_level_are_not_lone():
    # A page's single top-level heading is the min rule's, not this one's.
    assert chs.lone_subheadings(outline("# One\n\n## A\n\n## B\n")) == []
    assert chs.lone_subheadings(outline("# Only\n")) == []


def test_unnumbered_and_unlisted_siblings_do_not_count_but_parent():
    text = ("# One\n\n## A\n\n## Notes {.unnumbered}\n\n## Hidden {.unlisted}\n\n"
            "# Reading {.unnumbered}\n\n### Lone under unnumbered\n")
    found = outline(text)
    lone = [(found[p].title, h.title) for p, h in chs.lone_subheadings(found)]
    assert lone == [("One", "A"), ("Reading", "Lone under unnumbered")]


def test_lone_unnumbered_child_is_not_flagged():
    assert chs.lone_subheadings(outline("# One\n\n## Notes {.unnumbered}\n")) == []


def test_headings_inside_divs_are_not_outline_entries():
    text = ("# One\n\n## A\n\n::: {#def-x}\n#### Term\n\ntext\n:::\n\n"
            "::: {.panel-tabset}\n### R\n\n### Python\n:::\n\n## B\n")
    found = outline(text)
    assert [h.title for h in found] == ["One", "A", "B"]
    assert chs.lone_subheadings(found) == []


def test_div_titles_and_tabs_do_not_count_for_the_max_rule(tmp_path):
    tabs = "\n\n".join(f"### Tab {i}" for i in range(9))
    page = tmp_path / "page.qmd"
    page.write_text('---\ntitle: "P"\n---\n\n# A\n\n## X\n\n'
                    "::: {.panel-tabset}\n" + tabs + "\n:::\n\n## Y\n\n# B\n")
    assert chs.scan_page(str(page), str(tmp_path), None, 7, 2, True) == []


def test_numbered_children_of_an_unnumbered_parent_are_grouped_under_it():
    text = ("# Body\n\n## A\n\n## B\n\n# Exercises {.unnumbered}\n\n"
            + "\n\n".join(f"## E{i}" for i in range(8)))
    groups = chs.crowded_groups(outline(text), 7)
    assert [len(m) for _, m in groups] == [8]


def test_lone_subheading_is_flagged_when_it_or_its_parent_is_touched(tmp_path):
    page = tmp_path / "page.qmd"
    page.write_text('---\ntitle: "P"\n---\n\n# A\n\n## Only\n\n# B\n\n## X\n\n## Y\n')
    path = chs.os.path.normpath(str(page))
    args = (str(tmp_path), )
    assert chs.scan_page(str(page), *args, {}, 7, 0, True) == []
    for line in (5, 7):  # the parent, then the lone heading itself
        out = chs.scan_page(str(page), *args, {path: [line]}, 7, 0, True)
        assert len(out) == 1 and out[0].subheading and out[0].line == 7
        message = chs.format_message(out[0])
        assert "only numbered heading" in message
        assert "add another sibling heading or promote a child" in message
    # A touched sibling group elsewhere does not flag it.
    assert chs.scan_page(str(page), *args, {path: [13]}, 7, 0, True) == []
    assert len(chs.scan_page(str(page), *args, None, 7, 0, True)) == 1
    assert chs.scan_page(str(page), *args, None, 7, 0, False) == []


def test_lone_rule_is_on_by_default():
    root = Path(__file__).resolve().parent.parent
    action = (root / "action.yml").read_text()
    workflow = (root.parent / ".github" / "workflows" / "check-heading-siblings.yml").read_text()
    assert "default: 'true'" in action.split("  lone:")[1].split("  fail:")[0]
    assert "default: true" in workflow.split("      lone:")[1].split("      fail:")[0]
    assert 'diffscope.env_flag("CHS_LONE", True)' in (root / "check-heading-siblings.py").read_text()


SIDEBAR = """website:
  navbar:
    left:
      - text: "Home"
        href: index.qmd
      - text: "Intro"  # one page
        menu:
          - intro.qmd
      - text: "Parts"
        menu:
          - a.qmd
          - b.qmd
  sidebar:
    contents:
      - text: "Home"
        href: index.qmd
      - section: "1. Introduction"
        contents:
          - chapters/intro.qmd
      - section: "2. Parts"
        contents:
          - chapters/a.qmd
          - section: "2.1 Nested"
            contents:
              - chapters/b.qmd
              - chapters/c.qmd
      - section: "Flow"
        contents: [chapters/x.qmd]
      - section: "Auto"
        contents: auto
      - section: "Glob"
        contents:
          - chapters/*.qmd
      - section: "Compact"
        contents:
        - chapters/y.qmd
        - chapters/z.qmd
"""


def test_nav_groups_count_direct_entries_only():
    groups = {g.title: g.count for g in chs.nav_groups(SIDEBAR.split("\n"))}
    assert groups["Intro"] == 1
    assert groups["Parts"] == 2
    assert groups["1. Introduction"] == 1
    assert groups["2. Parts"] == 2
    assert groups["2.1 Nested"] == 2
    assert groups["Flow"] == 1
    assert groups["Compact"] == 2


def test_auto_and_glob_contents_have_no_fixed_size():
    groups = {g.title: g.count for g in chs.nav_groups(SIDEBAR.split("\n"))}
    assert groups["Auto"] is None
    assert groups["Glob"] is None


def test_direct_entries_are_not_groups():
    titles = [g.title for g in chs.nav_groups(SIDEBAR.split("\n"))]
    assert "Home" not in titles


def test_one_member_groups_are_flagged_whole_tree(tmp_path, monkeypatch):
    (tmp_path / "_quarto.yml").write_text(SIDEBAR)
    monkeypatch.chdir(tmp_path)
    found = chs.scan_config("_quarto.yml", None)
    assert sorted((f.nav, f.parent) for f in found) == [
        ("navbar menu", "Intro"),
        ("sidebar section", "1. Introduction"),
        ("sidebar section", "Flow"),
    ]
    assert "link the page directly" in chs.format_message(found[0])


def test_untouched_group_is_not_flagged(tmp_path, monkeypatch):
    (tmp_path / "_quarto.yml").write_text(SIDEBAR)
    monkeypatch.chdir(tmp_path)
    # Line 21 is a line of "2. Parts", which holds two entries.
    assert chs.scan_config("_quarto.yml", {"_quarto.yml": [21]}) == []
    # Line 19 is the one entry of "1. Introduction".
    found = chs.scan_config("_quarto.yml", {"_quarto.yml": [19]})
    assert [f.parent for f in found] == ["1. Introduction"]


def test_sidebar_end_to_end_in_a_git_repo(tmp_path, monkeypatch):
    def git(*args):
        subprocess.run(["git", *args], cwd=tmp_path, check=True,
                       capture_output=True)
    git("init", "-q", "-b", "main")
    git("config", "user.email", "t@example.com")  # phi-allow: synthetic test address
    git("config", "user.name", "t")
    config = tmp_path / "_quarto-website.yml"
    config.write_text("website:\n  sidebar:\n    contents:\n"
                      "      - section: \"A\"\n        contents:\n"
                      "          - a.qmd\n          - b.qmd\n")
    git("add", ".")
    git("commit", "-q", "-m", "base")
    base = subprocess.run(["git", "rev-parse", "HEAD"], cwd=tmp_path, text=True,
                          capture_output=True, check=True).stdout.strip()
    config.write_text(config.read_text().replace("          - b.qmd\n", ""))
    git("commit", "-qam", "drop b")
    monkeypatch.chdir(tmp_path)
    globs = chs.DEFAULT_SIDEBAR_GLOBS.split()
    # Deleting the second entry adds no line, yet leaves the section lone.
    report = chs.run_check(base, ["*.qmd"], [], False, 7, 0, False, globs)
    assert [f.nav for f in report.findings] == ["sidebar section"]
    assert chs.run_check(base, ["*.qmd"], [], False, 7, 0, False, None).findings == []


def test_config_touched_marks_both_sides_of_a_deletion():
    diff = ("diff --git a/_quarto.yml b/_quarto.yml\n--- a/_quarto.yml\n"
            "+++ b/_quarto.yml\n@@ -7 +6,0 @@\n-          - b.qmd\n"
            "@@ -9 +9 @@\n-x\n+y\n")
    assert chs.config_touched(diff) == {"_quarto.yml": [6, 7, 9]}


def test_untouched_config_is_not_flagged_in_a_git_repo(tmp_path, monkeypatch):
    def git(*args):
        subprocess.run(["git", *args], cwd=tmp_path, check=True,
                       capture_output=True)
    git("init", "-q", "-b", "main")
    git("config", "user.email", "t@example.com")  # phi-allow: synthetic test address
    git("config", "user.name", "t")
    (tmp_path / "_quarto.yml").write_text(SIDEBAR)
    (tmp_path / "page.qmd").write_text('---\ntitle: "P"\n---\n\ntext\n')
    git("add", ".")
    git("commit", "-q", "-m", "base")
    base = subprocess.run(["git", "rev-parse", "HEAD"], cwd=tmp_path, text=True,
                          capture_output=True, check=True).stdout.strip()
    (tmp_path / "page.qmd").write_text('---\ntitle: "P"\n---\n\nmore text\n')
    git("commit", "-qam", "edit page")
    monkeypatch.chdir(tmp_path)
    globs = chs.DEFAULT_SIDEBAR_GLOBS.split()
    assert chs.run_check(base, ["*.qmd"], [], False, 7, 0, False, globs).findings == []
    assert len(chs.run_check("", ["*.qmd"], [], True, 7, 0, False, globs).findings) == 3


def test_sidebar_rule_is_on_by_default():
    root = Path(__file__).resolve().parent.parent
    action = (root / "action.yml").read_text()
    workflow = (root.parent / ".github" / "workflows" / "check-heading-siblings.yml").read_text()
    assert "default: 'true'" in action.split("  sidebar:")[1].split("  sidebar-globs:")[0]
    assert "default: true" in workflow.split("      sidebar:")[1].split("      sidebar-globs:")[0]
    assert 'diffscope.env_flag("CHS_SIDEBAR", True)' in (root / "check-heading-siblings.py").read_text()


LONG = "word " * 600


def test_long_page_with_no_headings_is_flagged_when_any_line_is_touched(tmp_path):
    page = tmp_path / "page.qmd"
    page.write_text(f'---\ntitle: "P"\n---\n\n{LONG}\n')
    path = str(page)
    assert chs.scan_page(path, str(tmp_path), {}, 7, 2, True, 500) == []
    out = chs.scan_page(path, str(tmp_path), {path: [5]}, 7, 2, True, 500)
    assert [(f.line, f.count, f.words) for f in out] == [(1, 0, 600)]
    assert "no section headings" in chs.format_message(out[0])
    assert chs.scan_page(path, str(tmp_path), {path: [5]}, 7, 2, True, 0) == []


def test_section_count():
    def count(text):
        return chs.section_count(outline(text))
    assert count("text") == 0
    assert count("# One\n\n# References {.unnumbered}\n") == 1
    assert count("# One\n\n## A\n\n## B\n") == 2
    assert count("# One\n\n# Two\n") == 2
    assert count("# One\n\n## A\n\n## References\n") == 1
    assert count("# A {.unlisted}\n\n# B {.unlisted}\n") == 0
    assert count("### Aside\n\n# Only\n") == 1
    assert count("# Welcome {.unnumbered}\n\n# Use {.unnumbered}\n") == 2


def test_word_count_skips_what_a_reader_does_not_see():
    text = '---\ntitle: "A long title"\n---\n\n\\newcommand{\\a}[1]{b c}\n\\def\\ba{\\begin{aligned} x}\none two\n\n```{r}\nx y z\n```\n<!-- not\n```\nthis --> four\n::: notes\n{{< slidebreak >}}\n:::\nthree\n$$\na + b\n$$ {#eq-a}\n| a | b |\n[five](#def b) $x + y$\n'
    assert chs.word_count(lines(text)) == 6


def test_word_count_skips_html_tags_but_not_their_text():
    text = '<div class="moved anchors" hidden>\n<span id="def-a"></span>\n</div>\n<b>one</b> two<br/>three\n'
    assert chs.word_count(lines(text)) == 3
    assert chs.word_count(lines("a < b and c > d\n")) == 7
    assert chs.word_count(lines("$a <b$ and $c> d$\n")) == 3
    assert chs.word_count(lines("if i<n then we have x -> y\n")) == 8
    assert chs.word_count(lines("where s<p holds\n\nso we stop\n\n> quoted words\n")) == 9
    assert chs.word_count(lines("the `a <b> c` tag\n")) == 5
    assert chs.word_count(lines('one<span\n  title="x > y"\n>two</span>\n')) == 2


def test_root_includes_through_a_self_symlink_map_to_the_diff_path(tmp_path, monkeypatch):
    (tmp_path / "_sub").mkdir()
    (tmp_path / "_sub" / "_a.qmd").write_text("{{< include /site/_sub/_b.qmd >}}\n")
    (tmp_path / "_sub" / "_b.qmd").write_text(LONG + "\n")
    (tmp_path / "site").symlink_to(".")
    (tmp_path / "p.qmd").write_text('---\ntitle: "P"\n---\n\n{{< include site/_sub/_a.qmd >}}\n')
    monkeypatch.chdir(tmp_path)
    paths = {s.path for s in chs.expand("p.qmd", str(tmp_path))}
    assert "_sub/_b.qmd" in paths
    out = chs.scan_page("p.qmd", str(tmp_path), {"_sub/_b.qmd": [1]}, 7, 2, True, 500)
    assert [f.path for f in out] == ["p.qmd"]


def test_adding_an_include_or_deleting_a_heading_changes_the_page(tmp_path, monkeypatch):
    def git(*args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
                       cwd=tmp_path, check=True, capture_output=True)
    front = '---\ntitle: "P"\n---\n\n'
    (tmp_path / "_l.qmd").write_text(LONG + "\n")
    (tmp_path / "a.qmd").write_text(front + "Short.\n")
    (tmp_path / "b.qmd").write_text(front + f"# A\n\n{LONG}\n\n# B\n\nEnd.\n")
    (tmp_path / "c.qmd").write_text(front + LONG + "\n")
    (tmp_path / "d.qmd").write_text(front + "Short.\n")
    git("init", "-q")
    git("add", "-A")
    git("commit", "-qm", "base")
    git("tag", "base")
    (tmp_path / "a.qmd").write_text(front + "Short.\n\n{{< include _l.qmd >}}\n")
    (tmp_path / "b.qmd").write_text(front + f"{LONG}\n\nEnd.\n")
    (tmp_path / "d.qmd").write_text(front + "Short.\n\n<!-- {{< include _l.qmd >}} -->\n")
    git("commit", "-qam", "change")
    monkeypatch.chdir(tmp_path)
    report = chs.run_check("base", ["*.qmd"], [], False, 7, 2, True, None, 500)
    assert sorted(f.path for f in report.findings) == ["a.qmd", "b.qmd"]


def test_long_stretch_before_the_first_section_is_flagged(tmp_path):
    page = tmp_path / "page.qmd"
    path = str(page)

    def flagged(body, limit=500):
        page.write_text(f'---\ntitle: "Matrices"\n---\n\n{body}')
        return [(f.line, f.count, f.words) for f in
                chs.scan_page(path, str(tmp_path), {path: [5]}, 7, 2, True, limit)
                if f.words]
    tail = "\n\n# Transpose\n\nx\n\n# Inverse\n\nx\n"
    assert flagged(LONG + tail) == [(1, 2, 600)]
    assert flagged(LONG + tail, 0) == []
    assert flagged("# Definition\n\n" + LONG + tail) == []
    assert flagged("# Preface {.unlisted}\n\n" + LONG + tail)
    assert flagged("::: {#def-a}\n#### Name\n" + LONG + "\n:::" + tail)
    # A heading that repeats the title is dropped from the render (lads#30).
    out = flagged("# Matrices\n\n" + LONG + "\n\n## Transpose\n\nx\n\n## Inverse\n\nx\n")
    assert [(line, count) for line, count, _ in out] == [(1, 2)]
    page.write_text(f'---\ntitle: "Matrices"\n---\n\n{LONG}{tail}')
    found = chs.scan_page(path, str(tmp_path), {path: [5]}, 7, 2, True, 500)
    assert "before its first section heading" in chs.format_message(found[0])
    # Only a level-1 heading is dropped, and "References" is no section.
    assert flagged("## Matrices\n\n" + LONG + "\n\n## B\n\nx\n") == []
    assert flagged("# References\n\n" + LONG + tail)
    assert flagged("# Preface {.unnumbered}\n\n" + LONG + tail) == []
    # The dropped heading is not one of the two sections either.
    assert [count for _, count, _ in
            flagged("# Matrices\n\nx\n\n# Further reading\n\n" + LONG)] == [1]


def test_stretch_ends_at_the_heading_a_reader_sees(tmp_path):
    """Not at an earlier copy of the same subfile inside a div, nor at the
    same line number of another file."""
    (tmp_path / "_s.qmd").write_text("# Section\n\nx\n")
    page = tmp_path / "page.qmd"
    page.write_text('---\ntitle: P\n---\n\n::: {#def-a}\n{{< include _s.qmd >}}\n:::\n\n'
                    + LONG + "\n\n{{< include /_s.qmd >}}\n\n# B\n")
    out = chs.scan_page(str(page), str(tmp_path), None, 7, 2, True, 500)
    assert [f.words for f in out if f.words] == [603]


def test_page_title_and_heading_are_compared_as_read():
    def title(value):
        return chs.page_title(f"---\n{value}\nformat: html\n---\n")
    assert title("title: Matrices") == "Matrices"
    assert title("title: Matrices # note") == "Matrices"
    assert title('title: "Matrices" # note') == "Matrices"
    assert title("title: >-\n  Matrices\n  and vectors") == "Matrices and vectors"
    assert title("title: 'Bayes'' rule'") == "Bayes' rule"
    assert title("title: 'What is \"risk\"'") == 'What is "risk"'
    assert chs.plain_text("The `lm` *function*") == "the lm function"
    assert chs.plain_text("Bayes\u2019 rule") == "bayes' rule"


def test_pages_that_prompted_the_rules_are_flagged():
    """The Transposes and Matrices pages of lads#30 at 9b27bac, expanded,
    without blank lines,
    and with Matrices cut to its opening and its section headings."""
    fixtures = Path(__file__).resolve().parent / "fixtures"
    for name, sections in (("lads-30-transposes.txt", 0), ("lads-30-matrices.txt", 4)):
        path = str(fixtures / name)
        out = chs.scan_page(path, str(fixtures), None, 7, 2, True, 500)
        assert [f.count for f in out if f.words] == [sections], name


def test_section_words_default_is_the_same_everywhere():
    root = Path(__file__).resolve().parent.parent
    action = (root / "action.yml").read_text()
    workflow = (root.parent / ".github" / "workflows" / "check-heading-siblings.yml").read_text()
    assert chs.DEFAULT_SECTION_WORDS == 500
    assert "default: '500'" in action.split("  section-words:")[1].split("  lone:")[0]
    assert "default: '500'" in workflow.split("      section-words:")[1].split("      lone:")[0]
