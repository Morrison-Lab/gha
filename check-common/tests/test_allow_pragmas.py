"""Every check's opt-out comment accepts a reason (gha#2249).

Some checks require one and some do not, but none may ignore a comment that
gives one: a writer who explains the exception must not lose it.
"""

import ast
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
WORDS = ("allow", "ignore", "ignore-file", "opt-out", "disable")
REASON = "the title names two things, so both stay"


def compiled_patterns(path):
    """The patterns a script passes to ``re.compile`` that read an HTML comment."""
    calls = (n for n in ast.walk(ast.parse(path.read_text(encoding="utf-8"))) if isinstance(n, ast.Call))
    texts = [n.args[0].value for n in calls
             if isinstance(n.func, ast.Attribute) and n.func.attr == "compile"
             and n.args and isinstance(n.args[0], ast.Constant) and isinstance(n.args[0].value, str)]
    return [re.compile(text) for text in texts if "<!--" in text]


def bare_comments():
    """``(script, patterns, prefix, name, word)`` for each opt-out read with no reason."""
    for path in sorted(ROOT.glob("check-*/*.py")):
        patterns = compiled_patterns(path)
        names = {name for p in patterns for name in re.findall(r"[a-z]+(?:-[a-z]+)+", p.pattern)}
        for name in sorted(names):
            for word in WORDS:
                for prefix in ("", "> "):
                    if any(p.search(f"{prefix}<!-- {name}: {word} -->") for p in patterns):
                        yield pytest.param(patterns, prefix, name, word, id=f"{path.name} {prefix}{name} {word}")


CASES = list(bare_comments())


def test_the_comments_were_found():
    scripts = {case.id.split()[0] for case in CASES}
    # One per way a script writes its pattern: one line, several lines, a name of its own.
    assert {"check-title-references.py", "check-informal-definitions.py", "check_math_definitions.py",
            "check-literal-math-letters.py"} <= scripts


@pytest.mark.parametrize("patterns,prefix,name,word", CASES)
def test_a_reason_is_accepted(patterns, prefix, name, word):
    assert any(p.search(f"{prefix}<!-- {name}: {word}: {REASON} -->") for p in patterns)
