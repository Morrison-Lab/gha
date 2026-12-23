"""Tests for check-format-output-files."""

import importlib.util
import os
import subprocess

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, os.pardir, "check-format-output-files.py")
spec = importlib.util.spec_from_file_location("check_format_output_files", SCRIPT)
cfo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cfo)

REQ = ["revealjs", "pdf", "docx"]

FULL = """---
title: "A"
format:
  html: default
  revealjs:
    output-file: a-slides.html
  pdf:
    output-file: a-handout.pdf
  docx:
    output-file: a.docx
---
body
"""

REVEAL = "  revealjs:\n    output-file: a-slides.html\n"


def check(text, required=REQ):
    return cfo.check_page("a.qmd", text.splitlines(), required)


def test_full_front_matter_passes():
    assert check(FULL) == []


def test_missing_revealjs_fails():
    # The mds linear-algebra.qmd case: --to revealjs wrote linear-algebra.html.
    findings = check(FULL.replace(REVEAL, ""))
    assert len(findings) == 1 and "omits revealjs" in findings[0].message


def test_inline_default_has_no_output_file():
    findings = check(FULL.replace(REVEAL, "  revealjs: default\n"))
    assert len(findings) == 1 and "no `output-file`" in findings[0].message
    assert findings[0].line == 5


def test_no_format_key_fails():
    assert len(check('---\ntitle: "A"\n---\nbody\n')) == 1


@pytest.mark.parametrize("text", ["just text\n", "", "text\n\n---\n\nmore\n\n---\n",
                                  "---\ntitle: never closed\n",
                                  "```yaml\n\n" + FULL + "```\n",
                                  "<!--\n\n" + FULL + "-->\n", "<!-- a --> <!-- b\n" + FULL + "-->\n"])
def test_a_page_with_no_front_matter_fails(text):
    findings = check(text)
    assert len(findings) == 1 and findings[0].message.startswith("no front matter")


@pytest.mark.parametrize("before", ["\n\n", "<!-- note -->\n\n", "```r\nx\n```\n\n", "<!-- note -->\n",
                                    "<!--\nnote\n-->\n", "text\n", "```\n<!--\n```\n"])
def test_front_matter_below_other_text_is_read(before):
    assert check(before + FULL) == []
    findings = check(before + FULL.replace(REVEAL, "  revealjs: default\n"))
    assert [f.line for f in findings] == [5 + before.count("\n")]


def test_a_byte_order_mark_fails():
    # Quarto 1.8.25 wrote bom.html for such a page, not its output-file.
    findings = check("\ufeff" + FULL)
    assert len(findings) == 1 and "byte order mark" in findings[0].message


def test_an_output_file_below_another_key_is_not_credited():
    # Quarto 1.8.25 wrote nested.html, not nested-slides.html.
    nested = "  revealjs:\n    metadata:\n      output-file: a-slides.html\n"
    assert [f.line for f in check(FULL.replace(REVEAL, nested))] == [5]
    flow = "  revealjs: {metadata: {output-file: a-slides.html}}\n"
    assert [f.line for f in check(FULL.replace(REVEAL, flow))] == [5]
    after = "  revealjs:\n    metadata:\n      x: 1\n    output-file: a-slides.html\n"
    assert check(FULL.replace(REVEAL, after)) == []


@pytest.mark.parametrize("entry", [
    "  revealjs:\n    output-file: # none\n",
    "  revealjs:\n    output-file: null\n",
    "  revealjs:\n    # output-file: a-slides.html\n    theme: moon\n",
    "  revealjs: {theme: moon, output-file: }\n",
    "  revealjs: # output-file: a-slides.html\n    theme: moon\n",
    "  revealjs:\n    footer: |\n      output-file: a-slides.html\n",
])
def test_an_output_file_with_no_value_is_not_credited(entry):
    assert [f.message[:8] for f in check(FULL.replace(REVEAL, entry))] == ["revealjs"]


@pytest.mark.parametrize("entry", [
    '  "revealjs" :\n    "output-file" : a-slides.html\n',
    "  revealjs: # the deck\n    output-file: a-slides.html # its name\n",
    "  revealjs: {theme: [moon, a.scss],\n    output-file: 'a, b.html'} # note\n",
    "  revealjs:\n    {output-file: a-slides.html}\n",
    "  revealjs: &deck\n    output-file: a-slides.html\n",
    "  revealjs: &deck # shared\n    output-file: &name a-slides.html\n",
    "  revealjs: &deck {output-file: a-slides.html}\n",
])
def test_other_ways_to_write_an_entry_pass(entry):
    # Quarto 1.8.25 used the output-file in each kind.
    assert check(FULL.replace(REVEAL, entry)) == []


def test_an_anchor_on_format_is_not_its_value():
    assert check(FULL.replace("format:\n", "format: &all\n")) == []
    text = FULL.replace("format:\n", "format: &all\n").replace(REVEAL, "")
    assert [f.message[:9] for f in check(text)] == ["`format:`"]


def test_flow_style_format_over_several_lines_passes():
    text = ("---\nformat: {html: default, revealjs: {output-file: a.html}, # note\n"
            "  pdf: {output-file: a.pdf},\n  docx: {output-file: a.docx}}\n---\n")
    assert check(text) == []


@pytest.mark.parametrize("value", ["html", '"html"', "html # only"])
def test_a_scalar_format_is_named(value):
    findings = check('---\ntitle: "A"\nformat: %s\n---\nbody\n' % value)
    assert len(findings) == 1 and findings[0].line == 3
    assert "`format: html` names one format and no options" in findings[0].message


def test_required_formats_are_configurable():
    text = FULL.replace("  docx:\n    output-file: a.docx\n", "")
    assert check(text) and check(text, ["revealjs", "pdf"]) == []


@pytest.mark.parametrize("name", ["_extensions/x/a.qmd", "sub/_extensions/x/a.qmd", "sub/_drafts/a.qmd",
                                  ".hidden/a.qmd", "README.qmd", "sub/README.qmd"])
def test_files_quarto_leaves_out_of_a_project_are_skipped(tmp_path, monkeypatch, name):
    monkeypatch.chdir(tmp_path)
    for path in (tmp_path / name, tmp_path / "sub" / "my_page.qmd"):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("---\ntitle: x\n---\n")
    subprocess.run(["git", "init", "-q", "."], check=True)
    subprocess.run(["git", "add", "."], check=True)
    assert [f.path for f in cfo.run(["*.qmd"], [], REQ)] == ["sub/my_page.qmd"]


def test_subfiles_are_skipped(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "_sub.qmd").write_text("---\ntitle: x\n---\n")
    (tmp_path / "page.qmd").write_text("---\ntitle: x\n---\n")
    subprocess.run(["git", "init", "-q", "."], check=True)
    subprocess.run(["git", "add", "."], check=True)
    findings = cfo.run(["*.qmd"], [], REQ)
    assert [f.path for f in findings] == ["page.qmd"]


def test_inline_flow_entry_with_output_file_passes():
    text = FULL.replace(REVEAL, "  revealjs: {output-file: a-slides.html}\n")
    assert check(text) == []


def test_flow_style_format_mapping_passes():
    text = ("---\nformat: {html: default, revealjs: {output-file: a.html}, "
            "pdf: {output-file: a.pdf}, docx: {output-file: a.docx}}\n---\n")
    assert check(text) == []


def test_flow_style_format_mapping_missing_output_file_fails():
    text = ("---\nformat: {revealjs: default, pdf: {output-file: a.pdf}, "
            "docx: {output-file: a.docx}}\n---\n")
    findings = check(text)
    assert len(findings) == 1 and "revealjs" in findings[0].message


def test_quoted_format_key_passes():
    text = FULL.replace("  revealjs:\n", '  "revealjs":\n')
    assert check(text) == []


def _repo(tmp_path, monkeypatch, front):
    import subprocess
    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "init", "-q"], check=True)
    (tmp_path / "page.qmd").write_text(front)
    subprocess.run(["git", "add", "page.qmd"], check=True)


BAD = "---\ntitle: T\nformat:\n  html: default\n---\n"


def test_main_fails_by_default(tmp_path, monkeypatch):
    _repo(tmp_path, monkeypatch, BAD)
    monkeypatch.delenv("CFO_FAIL", raising=False)
    assert cfo.main() == 1


def test_main_warns_when_fail_is_false(tmp_path, monkeypatch, capsys):
    _repo(tmp_path, monkeypatch, BAD)
    monkeypatch.setenv("CFO_FAIL", "false")
    assert cfo.main() == 0
    assert "::warning" in capsys.readouterr().out


def test_main_honors_paths_ignore(tmp_path, monkeypatch):
    _repo(tmp_path, monkeypatch, BAD)
    monkeypatch.setenv("CFO_PATHS_IGNORE", "page.qmd")
    assert cfo.main() == 0


def test_defaults_agree_across_script_action_and_workflow():
    import pathlib
    root = pathlib.Path(__file__).resolve().parents[2]
    for path in ("check-format-output-files/action.yml",
                 ".github/workflows/check-format-output-files.yml"):
        text = (root / path).read_text()
        assert "'revealjs pdf docx'" in text, path
        assert "'*.qmd'" in text, path
    assert cfo.DEFAULT_FORMATS == "revealjs pdf docx"


STUB = """---
title: "A"
redirect-stub: true
format:
  html: default
---
body
"""


def test_redirect_stub_html_only_passes():
    assert check(STUB) == []


def test_redirect_stub_below_other_text_still_fails():
    # quarto-publish/redirect-stubs.py reads the first line only, so it renders this page.
    assert len(check("\n" + STUB)) == 3


def test_redirect_stub_false_still_fails():
    assert len(check(STUB.replace("true", "false"))) == 3


def test_html_only_page_passes():
    assert check(STUB.replace("redirect-stub", "html-only")) == []


def test_html_only_false_still_fails():
    page = STUB.replace("redirect-stub: true", "html-only: false")
    assert len(check(page)) == 3


def test_page_name_with_a_quote_is_listed(tmp_path, monkeypatch):
    # git quotes such a name in a plain ls-files listing (gha#1923).
    import subprocess
    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "init", "-q"], check=True)
    (tmp_path / 'say"hi.qmd').write_text(BAD)
    subprocess.run(["git", "add", "--", 'say"hi.qmd'], check=True)
    found = cfo.run(["*.qmd"], [], ["revealjs"])
    assert {f.path for f in found} == {'say"hi.qmd'}


def test_bare_directory_ignore_skips_its_contents(tmp_path, monkeypatch):
    import subprocess
    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "init", "-q"], check=True)
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "page.qmd").write_text(BAD)
    subprocess.run(["git", "add", "docs/page.qmd"], check=True)
    assert cfo.run(["*.qmd"], ["docs"], ["revealjs"]) == []
    assert cfo.run(["*.qmd"], [], ["revealjs"]) != []
