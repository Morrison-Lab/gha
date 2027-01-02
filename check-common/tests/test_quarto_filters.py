"""Tests for check-common/quarto_filters.py."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import quarto_filters  # noqa: E402


@pytest.mark.parametrize("text, expected", [
    ("---\nfilters: [a.lua]\n---\nProse.\n", "filters: [a.lua]"),
    ("---\nfilters: [a.lua]\n\ntitle: b\n...\n", "filters: [a.lua]\n\ntitle: b"),
    # Pandoc reads `---` before a blank line as a horizontal rule.
    ("---\n\nfilters: [a.lua]\n\n---\n\nMore.\n", ""),
    ("---\n  \nfilters: [a.lua]\n---\n", ""),
    ("---\n", ""),
    ("---\ntitle: never closed\n", ""),
    ("Prose.\n", ""),
    ("", ""),
])
def test_front_matter(tmp_path, text, expected):
    page = tmp_path / "a.qmd"
    page.write_text(text, encoding="utf-8")
    assert quarto_filters.front_matter(page) == expected
