"""Tests for quote-mentions.py (gha#2656)."""

import importlib.util
import time
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "quote-mentions.py"
spec = importlib.util.spec_from_file_location("quote_mentions", SCRIPT)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
quote = module.quote_mentions


def code(name):
    return f"<code>{name}</code>"


@pytest.mark.parametrize(
    "name",
    [
        "@mcs:thm-append-length",  # the reference that prompted the issue
        "@mcs",
        "@hastie2009esl",
        "@exm-noise-poisson",
        "@types/node",
        "@v3",
        "@a@b",
        "@claude/worker",
        "@claude-x",
    ],
)
def test_name_in_prose_is_put_in_code(name):
    assert quote(f"See {name} for more.\n") == f"See {code(name)} for more.\n"


@pytest.mark.parametrize(
    "text, expected",
    [
        ("[@key, p. 3]", "[<code>@key</code>, p. 3]"),
        ("(@mcs:thm-a).", "(<code>@mcs:thm-a</code>)."),
        ("**@mcs**", "**<code>@mcs</code>**"),
        # The backslash would escape the tag.
        (r"\@mcs", "<code>@mcs</code>"),
        (r"\\@mcs", r"\\<code>@mcs</code>"),
        ("## About @mcs\n", "## About <code>@mcs</code>\n"),
        ("- @mcs:a\n  and @mcs:b\n", "- <code>@mcs:a</code>\n  and <code>@mcs:b</code>\n"),
        ("> @mcs:a\n", "> <code>@mcs:a</code>\n"),
        ("| `x` | @mcs |\n", "| `x` | <code>@mcs</code> |\n"),
        ("<summary>Uses @mcs:a</summary>\n", "<summary>Uses <code>@mcs:a</code></summary>\n"),
        ("<!-- x --> @mcs\n", "<!-- x --> <code>@mcs</code>\n"),
        ("a stray ` and @mcs\n", "a stray ` and <code>@mcs</code>\n"),
        # A code span ends with its paragraph, so neither backtick opens one.
        ("one `\n\n@mcs `\n", "one `\n\n<code>@mcs</code> `\n"),
        ("```\ncode\n```\n@mcs\n", "```\ncode\n```\n<code>@mcs</code>\n"),
        ("- ```\n  code\n@mcs\n", "- ```\n  code\n<code>@mcs</code>\n"),
        ("> ```\n> code\n@mcs\n", "> ```\n> code\n<code>@mcs</code>\n"),
        ("- item\n<details>\n\n  ```\n@mcs\n```\n@mcs\n",
         "- item\n<details>\n\n  ```\n@mcs\n```\n<code>@mcs</code>\n"),
        # Raw HTML goes on under a tag alone on its line, so these backticks are only characters.
        ("<hr>\n`@mcs`\n", "<hr>\n`<code>@mcs</code>`\n"),
        ("<br>\n`@mcs`\n", "<br>\n`<code>@mcs</code>`\n"),
        ("- a\n<br>\n`@mcs`\n", "- a\n<br>\n`<code>@mcs</code>`\n"),
        ("> a\n<br>\n`@mcs`\n", "> a\n<br>\n`<code>@mcs</code>`\n"),
        ("\ta\n<br>\n`@mcs`\n", "\ta\n<br>\n`<code>@mcs</code>`\n"),
        # The bar ends the cell, so its backtick opens no span.
        ("| a | b |\n|---|---|\n| `x | @mcs` |\n", "| a | b |\n|---|---|\n| `x | <code>@mcs</code>` |\n"),
        ("[@mcs:a](x/@types/node)\n", "[<code>@mcs:a</code>](x/<code>@types/node</code>)\n"),
        ("no link](x/@mcs)\n", "no link](x/<code>@mcs</code>)\n"),
        # Four spaces are not code while a list, a footnote or a paragraph can hold the line.
        ("- a\n    - b\n        - c\n\n    @mcs\n", "- a\n    - b\n        - c\n\n    <code>@mcs</code>\n"),
        ("- a\n\n\tb\n\n    @mcs\n", "- a\n\n\tb\n\n    <code>@mcs</code>\n"),
        ("[^1]: note\n\n    @mcs\n", "[^1]: note\n\n    <code>@mcs</code>\n"),
        ("text\n    @mcs\n", "text\n    <code>@mcs</code>\n"),
        ("|---|---|\n    @mcs\n", "|---|---|\n    <code>@mcs</code>\n"),
    ],
)
def test_where_names_are_found(text, expected):
    assert quote(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "See `@mcs:thm-append-length`.\n",
        "See ``a ` @mcs``.\n",
        "See `a span\nthat holds @mcs`.\n",
        "<code>@mcs</code>\n",
        "```r\n@mcs:thm-a\n```\n",
        "~~~\n@mcs\n```\n@mcs\n~~~\n",
        "````diff\n ```\n+@mcs\n ```\n````\n",
        "> ```\n> @mcs\n> ```\n",
        "1. text\n\n   ```\n   @mcs\n   ```\n",
        "<!-- review-data:\n{\"message\": \"@mcs\"}\n-->\n",
        "someone@example.com and actions/checkout@v7\n",  # phi-allow
        "https://www.npmjs.com/package/@types/node\n",
        "Comment `@claude review`, or ask @claude to review; @Codex too.\n",
        "an @ sign alone\n",
        "[types](node_modules/@types/node) and ![i](a/@b/c.png)\n",
        "Text.\n\n    @decorator\n    def f():\n\n        @inner\n\nText.\n",
        "- a\n\nText.\n\n    @decorator\n",
        "| a | b |\n|---|---|\n| `x \\| @mcs` | y |\n",
        "a line<br>\n`@mcs`\n",
        "",
    ],
)
def test_left_alone(text):
    assert quote(text) == text


REVIEW = """**Findings**

- `_subfiles/_thm.qmd`: @mcs:thm-append-length is cited twice.

### Verdict

**Ready for merge**

<!-- review-data:
{"schema_version": "1.1", "verdict": "CLEAN", "findings": ["@mcs"]}
-->

```json
{"schema_version": "1.1", "verdict": "CLEAN", "findings": ["@mcs"]}
```
"""


def test_whole_review_changes_only_the_reference():
    assert quote(REVIEW) == REVIEW.replace(
        "@mcs:thm-append-length", code("@mcs:thm-append-length")
    )


def test_second_pass_changes_nothing():
    once = quote(REVIEW + "\\@mcs and [@key]\n")
    assert quote(once) == once


def test_main_rewrites_the_file_and_keeps_its_line_endings(tmp_path):
    file = tmp_path / "review.txt"
    file.write_bytes("r\u00e9sum\u00e9 @mcs\r\n```\r\n@mcs\r\n```\r\n".encode() + b"\xff")
    assert module.main(["quote-mentions.py", str(file)]) == 0
    expected = "r\u00e9sum\u00e9 <code>@mcs</code>\r\n```\r\n@mcs\r\n```\r\n".encode() + b"\xff"
    assert file.read_bytes() == expected


def test_main_needs_one_file(capsys):
    assert module.main(["quote-mentions.py"]) == 2
    assert "usage" in capsys.readouterr().err


@pytest.mark.parametrize("piece", ["`", "` ``", "@a", "@a.", "\\", "<code>", "> ", "- ", "| ", "<div>\n<code>", "[", "[a](b/"])
def test_long_text_takes_little_time(piece):
    start = time.monotonic()
    quote(piece * (65536 // len(piece)))
    assert time.monotonic() - start < 5
