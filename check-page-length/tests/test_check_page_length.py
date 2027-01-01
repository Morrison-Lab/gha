"""Unit tests for check-page-length: counting, include expansion, scoping, defaults."""

import importlib.util
import re
import subprocess
from pathlib import Path

import pytest

_DIR = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "check_page_length", _DIR / "check-page-length.py")
assert _spec is not None and _spec.loader is not None
cpl = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cpl)


def test_counts_display_and_inline_math():
    assert cpl.count_math("a $x$ and $y$.\n\n$$\nz = 1\n$$\n") == 3


def test_math_in_code_and_comments_is_not_counted():
    text = "```r\nx <- '$a$'\n```\n<!-- $b$ -->\nprice is $5 and $6.\n"
    assert cpl.count_math(text) == 1  # "$5 and $" reads as one inline span


def test_math_like_text_in_inline_code_is_not_counted():
    assert cpl.count_math("Use `$VAR` and `$HOME` in shell, then $x$.") == 1


def test_escaped_dollar_is_not_math():
    assert cpl.count_math(r"costs \$5 and \$6") == 0


@pytest.mark.parametrize("line", [
    r"\newcommand{\E}[1]{\mathbb{E}[#1]}",
    r"\renewcommand{\sb}[1]{[#1]}",
    r"  \providecommand{\est}{\hat}",
    r"\DeclareMathOperator{\Var}{Var}",
    r"\def\nobs{n}",
    r"\gdef\nobs{n}",
    r"\let\eps\varepsilon",
])
def test_macro_definitions_are_not_counted_as_lines(line):
    assert cpl.count_lines(f"Text.\n{line}\nMore text.\n") == 2


@pytest.mark.parametrize("text", [
    r"\left(x\right)",
    r"\default",
    r"Use `\def` to define a macro.",
    "```tex\n\\def\\nobs{n}\n```",
])
def test_shown_lines_that_look_like_macro_definitions_are_counted(text):
    assert cpl.count_lines(text) == len(text.splitlines())


def test_over_limit_reports_math_first():
    assert cpl.over_limit(601, 6000, 600, 5000) == ("math", 601, 600)
    assert cpl.over_limit(10, 5001, 600, 5000) == ("lines", 5001, 5000)
    assert cpl.over_limit(600, 5000, 600, 5000) is None


def test_word_limit_is_off_until_a_caller_sets_it():
    assert cpl.over_limit(1, 1, 600, 5000, 99999) is None
    assert cpl.over_limit(1, 1, 600, 5000, 99999, 0) is None
    assert cpl.over_limit(1, 1, 600, 5000, 11, 10) == ("words", 11, 10)
    assert cpl.over_limit(1, 1, 600, 5000, 10, 10) is None
    assert cpl.over_limit(601, 1, 600, 5000, 11, 10) == ("math", 601, 600)


@pytest.mark.parametrize("text, words", [
    ("One two, three.\n", 3),
    ("Don't split well-known or student\u2019s words.\n", 6),
    ("Na\u00efve \u0394x counts 2 numbers as none.\n", 6),
    ('---\ntitle: "A long title"\n---\n\nBody text.\n', 2),
    ("Before\n```r\nmean(x) # a comment\n```\nafter.\n", 2),
    ("Call `mean(x)` first.\n", 2),
    ("If $x$ then\n\n$$\ny = \\text{some words}\n$$\n", 2),
    ("Text <!-- hidden words --> shown.\n", 2),
    ("See [the page](other-page.qmd#sec-id) now.\n", 4),
    ("::: {.callout-note title='x'}\nBody.\n:::\n", 1),
    ("{{< slidebreak >}}\n\nBody.\n", 1),
    ("A <span class='big'>word</span> at https://example.org/a/b now.\n", 4),
    ("If a < b and c > d, stop.\n", 7),
    ("As shown [@smith2020; -@doe-1999] and @fig-one.\n", 3),
    ("\\newcommand{\\E}{\\mathbb{E}}\nBody.\n", 1),
])
def test_count_words_counts_only_prose(text, words):
    assert cpl.count_words(text) == words


def test_word_limit_counts_included_files(repo):
    page, _ = make_page(repo, 20)
    git(repo, "add", "."); git(repo, "commit", "-qm", "base")
    rep = cpl.run_check("", ["*.qmd"], [], True, 600, 5000, 39)
    assert [(rel, f.kind, f.count, f.limit) for rel, f in rep.findings] == [
        ("page.qmd", "words", 40, 39)]
    assert cpl.run_check("", ["*.qmd"], [], True, 600, 5000, 40).findings == []


def test_untouched_wordy_page_is_not_flagged(repo):
    make_page(repo, 20)
    git(repo, "add", "."); git(repo, "commit", "-qm", "base")
    (repo / "other.md").write_text("x")
    git(repo, "add", "."); git(repo, "commit", "-qm", "unrelated")
    assert cpl.run_check("HEAD~1", ["*.qmd"], [], False, 600, 5000, 10).findings == []


def test_message_for_words_does_not_speak_of_rendering():
    text = cpl.format_message(cpl.Finding(1, "words", 11, 10, 3, 4, 11))
    assert "11 words" in text and "limit of 10" in text
    assert "render" not in text and "split the page" in text


def test_main_reads_the_word_limit(repo, monkeypatch, capsys):
    make_page(repo, 20)
    git(repo, "add", "."); git(repo, "commit", "-qm", "base")
    monkeypatch.setenv("CPL_WHOLE_TREE", "true")
    assert cpl.main() == 0
    assert "any number of words" in capsys.readouterr().out
    monkeypatch.setenv("CPL_MAX_WORDS", "39")
    assert cpl.main() == 1
    assert "40 words of prose" in capsys.readouterr().out


@pytest.mark.parametrize("name", ["CPL_MAX_MATH", "CPL_MAX_LINES", "CPL_MAX_WORDS"])
def test_a_limit_that_is_not_a_number_stops_the_check(repo, monkeypatch, name):
    monkeypatch.setenv(name, "10k")
    with pytest.raises(SystemExit, match=f"{name} must be a whole number, not '10k'"):
        cpl.main()


def make_page(tmp_path, n_math, marker=""):
    sub = tmp_path / "_sub.qmd"
    sub.write_text("\n".join(f"Line ${i}$ here." for i in range(n_math)) + "\n")
    page = tmp_path / "page.qmd"
    page.write_text('---\ntitle: "P"\n---\n\n'
                    f'{marker}{{{{< include _sub.qmd >}}}}\n')
    return page, sub


def test_includes_are_expanded(tmp_path):
    page, _ = make_page(tmp_path, 5)
    text, files = cpl.expand(str(page), str(tmp_path))
    assert cpl.count_math(text) == 5 and len(files) == 2


def test_root_relative_includes_are_expanded(tmp_path):
    """Quarto reads `/site/_sub.qmd` from the project root (gha#2402)."""
    (tmp_path / "site").mkdir()
    (tmp_path / "pages").mkdir()
    (tmp_path / "site" / "_sub.qmd").write_text("$a$ and $b$\n")
    page = tmp_path / "pages" / "page.qmd"
    page.write_text("$x$\n\n{{< include /site/_sub.qmd >}}\n")
    text, files = cpl.expand(str(page), str(tmp_path))
    assert cpl.count_math(text) == 3
    assert str(tmp_path / "site" / "_sub.qmd") in files


def test_root_relative_include_does_not_read_beside_the_page(tmp_path):
    (tmp_path / "pages").mkdir()
    (tmp_path / "pages" / "_sub.qmd").write_text("$a$\n")
    page = tmp_path / "pages" / "page.qmd"
    page.write_text("{{< include /_sub.qmd >}}\n")
    assert cpl.count_math(cpl.expand(str(page), str(tmp_path))[0]) == 0


def nested_page(root, target):
    """chapters/page.qmd, which includes a subfile that includes ``target``."""
    folder = root / "chapters" / "_subfiles" / "topic"
    folder.mkdir(parents=True)
    (folder / "_sec.qmd").write_text(f"$a$\n\n{{{{< include {target} >}}}}\n")
    page = root / "chapters" / "page.qmd"
    page.write_text('---\ntitle: "P"\n---\n\n'
                    "{{< include _subfiles/topic/_sec.qmd >}}\n")
    return page, folder


def test_include_in_a_subfile_is_read_from_the_page_folder(tmp_path):
    """Quarto reads it from chapters/, not beside the subfile (gha#3429)."""
    page, folder = nested_page(tmp_path, "_subfiles/other/_deep.qmd")
    deep = folder.parent / "other" / "_deep.qmd"
    deep.parent.mkdir()
    deep.write_text("$b$ and $c$\n")
    text, files = cpl.expand(str(page), str(tmp_path))
    assert cpl.count_math(text) == 3 and str(deep) in files


def test_page_folder_comes_before_the_subfile_folder(tmp_path):
    page, folder = nested_page(tmp_path, "_x.qmd")
    (folder / "_x.qmd").write_text("beside the subfile\n")
    (page.parent / "_x.qmd").write_text("beside the page\n")
    text, _ = cpl.expand(str(page), str(tmp_path))
    assert "beside the page" in text and "beside the subfile" not in text


def test_page_outside_the_folders_above_the_subfile(tmp_path):
    """slides/ reads a chapters/ subfile, whose include starts from slides/."""
    _, folder = nested_page(tmp_path, "_own.qmd")
    (tmp_path / "slides").mkdir()
    (tmp_path / "slides" / "_own.qmd").write_text("$b$\n")
    deck = tmp_path / "slides" / "deck.qmd"
    deck.write_text("{{< include ../chapters/_subfiles/topic/_sec.qmd >}}\n")
    assert cpl.count_math(cpl.expand(str(deck), str(tmp_path))[0]) == 2


def test_include_cycle_terminates(tmp_path):
    a = tmp_path / "a.qmd"
    a.write_text("{{< include a.qmd >}}\n$x$\n")
    text, _ = cpl.expand(str(a), str(tmp_path))
    assert "$x$" in text


def test_is_page_needs_title(tmp_path):
    assert cpl.is_page('---\ntitle: "T"\n---\nbody')
    assert not cpl.is_page("body only")
    assert not cpl.is_page("---\nfoo: 1\n---\nbody")


def git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path, monkeypatch):
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "config", "user.email", "tester")
    git(tmp_path, "config", "user.name", "t")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_untouched_long_page_is_not_flagged(repo):
    make_page(repo, 20)
    git(repo, "add", "."); git(repo, "commit", "-qm", "base")
    (repo / "other.md").write_text("x")
    git(repo, "add", "."); git(repo, "commit", "-qm", "unrelated")
    rep = cpl.run_check("HEAD~1", ["*.qmd"], [], False, 10, 5000)
    assert rep.findings == [] and not rep.skipped


def test_edit_to_an_included_file_flags_the_page(repo):
    page, sub = make_page(repo, 20)
    git(repo, "add", "."); git(repo, "commit", "-qm", "base")
    sub.write_text(sub.read_text() + "One more $z$.\n")
    git(repo, "add", "."); git(repo, "commit", "-qm", "edit")
    rep = cpl.run_check("HEAD~1", ["*.qmd"], [], False, 10, 5000)
    assert [(r, f.kind) for r, f in rep.findings] == [("page.qmd", "math")]
    assert rep.findings[0][1].line == 1


def test_edit_behind_a_site_name_symlink_flags_the_page(repo):
    """The notes sites include `/site/_sub.qmd` through a `site -> .` link."""
    page, sub = make_page(repo, 20)
    (repo / "site").symlink_to(".")
    page.write_text(page.read_text().replace("_sub.qmd", "/site/_sub.qmd"))
    git(repo, "add", "."); git(repo, "commit", "-qm", "base")
    sub.write_text(sub.read_text() + "One more $z$.\n")
    git(repo, "add", "."); git(repo, "commit", "-qm", "edit")
    rep = cpl.run_check("HEAD~1", ["*.qmd"], [], False, 10, 5000)
    assert [(r, f.kind) for r, f in rep.findings] == [("page.qmd", "math")]


def test_retargeting_a_symlinked_include_flags_the_page(repo):
    page, sub = make_page(repo, 20)
    (repo / "_short.qmd").write_text("Short.")
    (repo / "_link.qmd").symlink_to("_short.qmd")
    page.write_text(page.read_text().replace("_sub.qmd", "_link.qmd"))
    git(repo, "add", "."); git(repo, "commit", "-qm", "base")
    (repo / "_link.qmd").unlink()
    (repo / "_link.qmd").symlink_to("_sub.qmd")
    git(repo, "add", "."); git(repo, "commit", "-qm", "retarget")
    rep = cpl.run_check("HEAD~1", ["*.qmd"], [], False, 10, 5000)
    assert [(r, f.kind) for r, f in rep.findings] == [("page.qmd", "math")]


def test_edit_to_a_page_relative_nested_include_flags_the_page(repo):
    _, folder = nested_page(repo, "_subfiles/topic/_deep.qmd")
    deep = folder / "_deep.qmd"
    deep.write_text("$x$\n" * 20)
    assert findings_after(repo, lambda: deep.write_text("$x$\n" * 21)) == [
        "chapters/page.qmd"]


def test_nested_include_repointed_at_another_file_is_flagged(repo):
    """The old file is still there, found from the page's folder."""
    _, folder = nested_page(repo, "_subfiles/a/_x.qmd")
    for name in ("a", "b"):
        (folder.parent / name).mkdir()
        (folder.parent / name / "_x.qmd").write_text("$x$\n" * 20)
    assert findings_after(repo, lambda: rewrite(
        folder / "_sec.qmd", "_subfiles/a/", "_subfiles/b/")) == ["chapters/page.qmd"]


def same_name_twice(repo, target):
    """A subfile that includes _x.qmd: short beside the page, long beside it."""
    page, folder = nested_page(repo, target)
    (page.parent / "_x.qmd").write_text("$x$\n")
    (folder / "_x.qmd").write_text("$x$\n" * 20)
    return folder / "_sec.qmd"


def test_nested_include_repointed_at_a_same_named_longer_file_is_flagged(repo):
    """Quarto read the short file, which stands beside the page, before."""
    sub = same_name_twice(repo, "_x.qmd")
    assert findings_after(repo, lambda: rewrite(
        sub, "_x.qmd", "_subfiles/topic/_x.qmd")) == ["chapters/page.qmd"]


def test_included_file_without_an_underscore_is_not_read_as_a_page(repo):
    (repo / "parts").mkdir()
    (repo / "page.qmd").write_text(
        '---\ntitle: "P"\n---\n\n{{< include parts/sec.qmd >}}\n')
    sec = repo / "parts" / "sec.qmd"
    sec.write_text("{{< include x.qmd >}}\n")
    (repo / "x.qmd").write_text("$x$\n")
    (repo / "parts" / "x.qmd").write_text("$x$\n" * 20)
    assert findings_after(repo, lambda: rewrite(sec, "x.qmd", "parts/x.qmd")) == [
        "page.qmd"]


def test_nested_include_path_written_another_way_is_not_flagged(repo):
    sub = same_name_twice(repo, "_subfiles/topic/_x.qmd")
    assert findings_after(repo, lambda: rewrite(
        sub, "_subfiles/topic/_x.qmd", "/chapters/_subfiles/topic/_x.qmd")) == []


def test_nested_include_that_read_a_deleted_file_is_flagged(repo):
    """The target finds the long file only since the short one is gone."""
    sub = same_name_twice(repo, "_x.qmd")

    def edit():
        (repo / "chapters" / "_x.qmd").unlink()
        rewrite(sub, "_x.qmd", "_subfiles/topic/_x.qmd")

    assert findings_after(repo, edit) == ["chapters/page.qmd"]


def test_missing_include_cannot_write_a_workflow_command():
    lines = cpl.missing_lines({("a.qmd", "::stop-commands::t"),
                               ("##[error]a.qmd", "x##[error]y")}, ".")
    assert lines[1:] == ["  x# #[error]y (in # #[error]a.qmd)",
                         "  : :stop-commands: :t (in a.qmd)"]


def test_include_that_names_no_file_is_listed_in_the_log(repo, monkeypatch, capsys):
    page, folder = nested_page(repo, "_gone.qmd")
    rewrite(page, "---\n\n", "---\n\n{{< include _gone.qmd >}}\n\n")
    (repo / "other.qmd").write_text(
        '---\ntitle: "O"\n---\n\n{{< include _untouched.qmd >}}\n')
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "base")
    page.write_text(page.read_text() + "More.\n")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "edit")
    monkeypatch.setenv("CPL_BASE_REF", "HEAD~1")
    assert cpl.main() == 0
    out = capsys.readouterr().out
    assert ("name no file, so their text is not counted:\n"
            "  _gone.qmd (in chapters/_subfiles/topic/_sec.qmd and 1 more)\n") in out
    assert "_untouched.qmd" not in out and "::" not in out


def test_short_page_is_not_flagged_when_touched(repo):
    page, sub = make_page(repo, 3)
    git(repo, "add", "."); git(repo, "commit", "-qm", "base")
    sub.write_text(sub.read_text() + "More $z$.\n")
    git(repo, "add", "."); git(repo, "commit", "-qm", "edit")
    assert cpl.run_check("HEAD~1", ["*.qmd"], [], False, 10, 5000).findings == []


def test_link_only_edit_to_a_long_page_is_not_flagged(repo):
    page, sub = make_page(repo, 20)
    sub.write_text(sub.read_text() + "See [a term](https://example.org/x.html#def-a).\n")
    git(repo, "add", "."); git(repo, "commit", "-qm", "base")
    sub.write_text(sub.read_text().replace("https://example.org/x.html#def-a",
                                           "#def-a"))
    git(repo, "add", "."); git(repo, "commit", "-qm", "repoint")
    assert cpl.run_check("HEAD~1", ["*.qmd"], [], False, 10, 5000).findings == []


def test_moved_line_on_a_long_page_is_not_flagged(repo):
    page, sub = make_page(repo, 20)
    git(repo, "add", "."); git(repo, "commit", "-qm", "base")
    lines = sub.read_text().splitlines()
    sub.write_text("\n".join(lines[1:] + lines[:1]) + "\n")
    git(repo, "add", "."); git(repo, "commit", "-qm", "move")
    assert cpl.run_check("HEAD~1", ["*.qmd"], [], False, 10, 5000).findings == []


def repoint_include(repo, page):
    """Commit the page with its include read from shared/ instead."""
    page.write_text(page.read_text().replace("_sub.qmd", "shared/_sub.qmd"))
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "repoint")


def test_include_of_a_moved_file_is_not_flagged(repo):
    """The page includes the same file from its new folder (gha#2624)."""
    page, sub = make_page(repo, 20)
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "base")
    (repo / "shared").mkdir()
    sub.rename(repo / "shared" / "_sub.qmd")
    repoint_include(repo, page)
    assert cpl.run_check("HEAD~1", ["*.qmd"], [], False, 10, 5000).findings == []


def test_include_of_a_same_named_other_file_is_flagged(repo):
    """The old file is still there, so the page now includes another one."""
    page, sub = make_page(repo, 20)
    (repo / "shared").mkdir()
    (repo / "shared" / "_sub.qmd").write_text(sub.read_text())
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "base")
    repoint_include(repo, page)
    rep = cpl.run_check("HEAD~1", ["*.qmd"], [], False, 10, 5000)
    assert [r for r, _ in rep.findings] == ["page.qmd"]


def findings_after(repo, edit):
    """Pages flagged once ``edit`` runs on the committed tree and is committed."""
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "base")
    edit()
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "edit")
    rep = cpl.run_check("HEAD~1", ["*.qmd"], [], False, 10, 5000)
    return [r for r, _ in rep.findings]


def rewrite(path, old, new):
    """Replace ``old`` in a file, failing when it is not there."""
    text = path.read_text()
    assert old in text
    path.write_text(text.replace(old, new))


def page_in_folder(repo, target):
    """A long page in chapters/ that includes ``target``, and a root _sub.qmd."""
    make_page(repo, 20)
    (repo / "chapters").mkdir()
    page = repo / "chapters" / "page.qmd"
    (repo / "page.qmd").rename(page)
    rewrite(page, "_sub.qmd", target)
    return page


@pytest.mark.parametrize("old, new", [
    ("_sub.qmd", "/_sub.qmd"), ("/_sub.qmd", "_sub.qmd"),
    ("site/_sub.qmd", "/site/_sub.qmd"), ("site/_sub.qmd", "/_sub.qmd"),
    ("../_sub.qmd", "/_sub.qmd")])
def test_include_path_written_another_way_is_not_flagged(repo, old, new):
    """The page includes the same file by another path (gha#2685)."""
    page = page_in_folder(repo, old)
    (repo / "site").symlink_to(".")
    assert findings_after(repo, lambda: rewrite(page, old, new)) == []


def test_leading_slash_that_names_another_file_is_flagged(repo):
    page = page_in_folder(repo, "_sub.qmd")
    (repo / "chapters" / "_sub.qmd").write_text("Short.\n")
    assert findings_after(repo, lambda: rewrite(page, "_sub.qmd", "/_sub.qmd")) == [
        "chapters/page.qmd"]


def test_page_include_is_read_from_the_page_folder_when_respelled(repo):
    """A page's own include is certain, whatever the folders above hold."""
    page = page_in_folder(repo, "_sub.qmd")
    (repo / "chapters" / "_sub.qmd").write_text("$x$\n" * 20)
    assert findings_after(repo, lambda: rewrite(
        page, "_sub.qmd", "/chapters/_sub.qmd")) == []


def test_old_path_that_named_a_deleted_file_is_flagged(repo):
    """The old path finds the root file only since the nearer one is gone."""
    page = page_in_folder(repo, "_sub.qmd")
    near = repo / "chapters" / "_sub.qmd"
    near.write_text("Short.\n")

    def edit():
        near.unlink()
        rewrite(page, "_sub.qmd", "/_sub.qmd")

    assert findings_after(repo, edit) == ["chapters/page.qmd"]


def test_including_the_file_once_more_is_flagged(repo):
    page = page_in_folder(repo, "_sub.qmd")
    new = "{{< include /_sub.qmd >}}"
    assert findings_after(repo, lambda: rewrite(
        page, "{{< include _sub.qmd >}}", f"{new}\n\n{new}")) == ["chapters/page.qmd"]


def test_a_moved_include_uses_up_its_own_deletion(repo):
    """Line 9 moves the include, so line 5 includes the file once more."""
    (repo / "_sub.qmd").write_text("$x$\n")
    diff = ("--- a/page.qmd\n+++ b/page.qmd\n"
            "@@ -7 +4,0 @@\n-{{< include _sub.qmd >}}\n"
            "@@ -8,0 +5 @@\n+{{< include /_sub.qmd >}}\n"
            "@@ -11,0 +9 @@\n+{{< include _sub.qmd >}}\n")
    assert cpl.parse_diff(diff) == {"page.qmd": [5]}


def test_text_added_beside_a_respelled_include_is_flagged(repo):
    page = page_in_folder(repo, "_sub.qmd")
    assert findings_after(repo, lambda: rewrite(
        page, "{{< include _sub.qmd >}}",
        "{{< include /_sub.qmd >}} More $z$.")) == ["chapters/page.qmd"]


def test_include_dropped_from_another_page_does_not_excuse_one(repo):
    page = page_in_folder(repo, "_sub.qmd")
    rewrite(page, "{{< include _sub.qmd >}}", "$x$")
    other = repo / "other.qmd"
    other.write_text("{{< include _sub.qmd >}}\n")

    def edit():
        other.write_text("Gone.\n")
        rewrite(page, "$x$", "{{< include /_sub.qmd >}}")

    assert findings_after(repo, edit) == ["chapters/page.qmd"]


@pytest.mark.parametrize("target, flagged", [
    ("/chapters/_near.qmd", []), ("/notes/_near.qmd", ["notes/page.qmd"])])
def test_include_of_a_renamed_page_is_read_from_its_old_folder(repo, target, flagged):
    """A page that moves to another folder leaves its old neighbor behind."""
    page = page_in_folder(repo, "_near.qmd")
    rewrite(page, "---\n\n", "---\n\n" + "".join(f"Same line {i}.\n" for i in range(30)))
    (repo / "notes").mkdir()
    for folder in ("chapters", "notes"):
        (repo / folder / "_near.qmd").write_text((repo / "_sub.qmd").read_text())
    moved = repo / "notes" / "page.qmd"

    def edit():
        page.rename(moved)
        rewrite(moved, "_near.qmd", target)

    assert findings_after(repo, edit) == flagged


COMMENT_PAGE = """---
title: "P"
---

{{< include _sub.qmd >}}

Old text with `code`.

<!-- hidden

Hidden text.

still hidden -->

```r
x <- 1
```
"""


def comment_edit(repo, old, new):
    """Pages flagged once ``old`` becomes ``new`` on a long page."""
    page, _ = make_page(repo, 20)
    page.write_text(COMMENT_PAGE)
    return findings_after(repo, lambda: rewrite(page, old, new))


@pytest.mark.parametrize("old, new", [
    ("Old text", "<!-- check-x: allow: reason -->\nOld text"),
    ("Old text", "  <!-- one --> <!-- two -->\nOld text"),
    ("Old text", "<!-- first\nsecond\nthird -->\nOld text"),
    ("Old text", "<!-- first\n\n```r\nsecond\n\nthird -->\n\nOld text"),
    ("with `code`.", "with `code`. <!-- check-x: allow: reason -->"),
    ("with `code`.", "with `code`. <!-- first\nsecond -->"),
    ("with `code`.", "with `code`. <!-- first\n\nsecond -->"),
    ("x <- 1\n```\n", "x <- 1\n```\n<!-- first\n\nsecond -->\n"),
    ("Hidden text.", "Hidden text.\nMore hidden text."),
    ("still hidden -->", "still hidden, reworded -->"),
    ("Old text with `code`.", "<!--\nOld text with `code`.\n-->"),
])
def test_added_comment_is_not_flagged(repo, old, new):
    """A comment shows nothing, so it does not lengthen the page (gha#2746)."""
    assert comment_edit(repo, old, new) == []


@pytest.mark.parametrize("old, new", [
    ("Old text", "<!-- x --> New text.\nOld text"),
    ("Old text", "New text. <!-- x -->\nOld text"),
    ("Old text", "<!-- first\nsecond --> New text.\nOld text"),
    ("x <- 1", "x <- 1\n<!-- code -->"),
    ("Old text", "`<!-- code -->`\nOld text"),
    ("Old text", "<!-- x --> `code`\nOld text"),
    ("x <- 1\n```\n", "x <- 1\n```\n\n<!-- never closed\n"),
    ("Hidden text.", "-->\n\nHidden text.\n\n<!--"),
    ("<!-- hidden", "<!-- hidden -->"),
])
def test_text_beside_a_comment_and_text_it_uncovers_are_flagged(repo, old, new):
    assert comment_edit(repo, old, new) == ["page.qmd"]


@pytest.mark.parametrize("new, flagged", [
    ("See [it](new.qmd#a), <!-- check-x: allow: reason -->\n", []),
    ("See [it](new.qmd#a), and more. <!-- x -->\n", ["page.qmd"]),
])
def test_comment_after_a_line_that_ended_in_a_space(repo, new, flagged):
    """The space before the comment is not a change to the text (gha#2850)."""
    page, _ = make_page(repo, 20)
    page.write_text(COMMENT_PAGE + "\nSee [it](old.qmd#a), \n")
    assert findings_after(
        repo, lambda: rewrite(page, "See [it](old.qmd#a), \n", new)) == flagged


def test_comment_in_a_new_included_file_is_not_flagged(repo):
    page, _ = make_page(repo, 20)
    rewrite(page, "---\n\n", "---\n\n{{< include _new.qmd >}}\n\n")
    assert findings_after(repo, lambda: (repo / "_new.qmd").write_text(
        "<!-- a note -->\n")) == []


def test_shown_lines_keeps_line_numbers_and_code():
    text = "a `<!--` b\n<!-- x\ny --> c\n~~~\n<!-- z -->\n~~~"
    assert [line.strip() for line in cpl.shown_lines(text)] == [
        "a `<!--` b", "", "c", "~~~", "<!-- z -->", "~~~"]


@pytest.mark.parametrize("before, hidden", [
    ("", True), ("Text.\n", True), ("- item\n", True), ("$$\nx\n$$\n", True),
    ("<!-- a -->\n", True), ("::: {.x}\n", True), ("> Old quote.\n\n", True),
    ("> Quote.\n", False), ("> Quote.\nMore.\n", False), ("> ", False),
    ("Term\n: Meaning.\n", False)])
def test_blank_line_in_a_comment(before, hidden):
    """Pandoc 3.6.3 prints the comment only in a quote and in a definition."""
    shown = cpl.shown_lines(f"{before}<!-- first\n\nlast -->")
    assert ("last" not in shown[-1]) == hidden


def test_allow_marker_exempts_the_page(repo):
    page, sub = make_page(repo, 20, marker="<!-- check-page-length: allow -->\n")
    git(repo, "add", "."); git(repo, "commit", "-qm", "base")
    sub.write_text(sub.read_text() + "More $z$.\n")
    git(repo, "add", "."); git(repo, "commit", "-qm", "edit")
    assert cpl.run_check("HEAD~1", ["*.qmd"], [], False, 10, 5000).findings == []


def test_no_base_ref_skips_instead_of_scanning(repo):
    make_page(repo, 20)
    git(repo, "add", "."); git(repo, "commit", "-qm", "base")
    assert cpl.run_check("", ["*.qmd"], [], False, 10, 5000).skipped


def test_whole_tree_measures_every_page(repo):
    make_page(repo, 20)
    git(repo, "add", "."); git(repo, "commit", "-qm", "base")
    rep = cpl.run_check("", ["*.qmd"], [], True, 10, 5000)
    assert len(rep.findings) == 1


def test_action_defaults_match_script():
    text = (_DIR / "action.yml").read_text()

    def default(name):
        m = re.search(rf"^  {name}:\n(?:    .*\n)*?    default: '?([^'\n]*)'?$",
                      text, re.MULTILINE)
        assert m, name
        return m.group(1)

    assert default("max-math") == str(cpl.DEFAULT_MAX_MATH)
    assert default("max-lines") == str(cpl.DEFAULT_MAX_LINES)
    assert default("max-words") == str(cpl.DEFAULT_MAX_WORDS) == "0"
    assert default("fail") == "true"
