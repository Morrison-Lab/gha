#!/usr/bin/env python3
"""Self-tests for math_macros.py: definitions are read, and expanded as TeX expands them."""

import sys
import tempfile
import unittest
from pathlib import Path

# gha keeps the script one folder up; a site keeps it in tools/ and this file in tools/tests/.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import math_macros

TOY_MACROS = {"varpar": r"\sigma^2", "est": [r"\hat{#1}", 1]}


class ExpandMacros(unittest.TestCase):
    def test_nested_and_argument_macros(self):
        macros = {"a": r"\b x", "b": r"\mathbf", "f": [r"g(#1, #2)", 2]}
        self.assertEqual(math_macros.expand_macros(r"\a + \f{\a}y", macros), r"\mathbf x + g(\mathbf x, y)")

    def test_self_reference_keeps_the_builtin(self):
        macros = {"exp": [r"{\operatorname{exp}\cb{#1}}", 1], "cb": [r"\left\{#1\right\}", 1]}
        self.assertEqual(math_macros.expand_macros(r"\exp{x}", macros),
                         r"{\operatorname{exp}\left\{x\right\}}")

    def test_control_word_does_not_run_into_a_letter(self):
        self.assertEqual(math_macros.expand_macros(r"\v x", {"v": r"\alpha"}), r"\alpha x")
        self.assertEqual(math_macros.expand_macros(r"\v{}x", {"v": r"\alpha"}), r"\alpha{}x")

    def test_control_symbol_is_expanded(self):
        # The lab's macros define \' as a transpose and \~ as "approximately".
        macros = math_macros.parse_macros("\\def\\'{^{\\top}}\n\\def\\~{\\approx}\n")
        self.assertEqual(math_macros.expand_macros(r"x\' A \~b \, c", macros), r"x^{\top} A \approx b \, c")

    def test_body_holding_a_dollar_is_kept(self):
        kept = set()
        macros = {"under": [r"\underset{\text{$\sim$}}{#1}", 1]}
        text = r"\under{\mu}_k"
        self.assertEqual(math_macros.expand_macros(text, macros, kept=kept), text)
        self.assertEqual(kept, {"under"})

    def test_boxed_symbol_is_expanded_without_a_dollar(self):
        for box in (r"\raise.3ex\hbox{$\scriptstyle\sim$}", r"\hbox{$\scriptstyle\sim$}"):
            with self.subTest(box=box):
                kept = set()
                macros = {"vecf": [rf"\underset{{{box}}}{{#1}}", 1]}
                self.assertEqual(
                    math_macros.expand_macros(r"\vecf{\mu}_k", macros, kept=kept),
                    r"\underset{{\scriptstyle\sim}}{\mu}_k")
                self.assertEqual(kept, set())

    def test_alias_takes_its_arguments_from_what_follows(self):
        macros = {"Var": r"\var", "var": [r"\operatorname{Var}(#1)", 1]}
        self.assertEqual(math_macros.expand_macros(r"\Var{\vx}", macros), r"\operatorname{Var}(\vx)")

    def test_control_word_does_not_run_into_an_expansion(self):
        self.assertEqual(math_macros.expand_macros(r"\cdot\nobs", {"nobs": "n"}), r"\cdot n")

    def test_unclosed_argument_fails(self):
        with self.assertRaises(ValueError):
            math_macros.expand_macros(r"\est{x", TOY_MACROS)

    def test_argument_holding_a_brace_group_is_read_whole(self):
        # A body with text after #1, so an argument cut at the inner } reads differently.
        self.assertEqual(math_macros.expand_macros(r"\f{\hat{x}^2}", {"f": [r"f(#1)", 1]}), r"f(\hat{x}^2)")

    def test_extra_closing_brace_as_argument_fails(self):
        with self.assertRaises(ValueError):
            math_macros.expand_macros(r"{\est}", TOY_MACROS)

    def test_kept_macro_keeps_an_unbraced_argument(self):
        macros = {"under": [r"\underset{\text{$\sim$}}{#1}", 1]}
        self.assertEqual(math_macros.expand_macros(r"\under x", macros), r"\under{x}")
        # Its argument still expands, also when the kept macro comes from another body.
        macros |= {"um": r"\under{\m}", "m": r"\mu"}
        self.assertEqual(math_macros.expand_macros(r"\um", macros), r"\under{\mu}")

    def test_math_crosses_one_line_break_only(self):
        text = "$a +\n\\varpar$ and $\\varpar\n\n$ and $5 \\varpar$5"
        self.assertEqual(math_macros.expand_math(text, TOY_MACROS),
                         "$a +\n\\sigma^2$ and $\\varpar\n\n$ and $5 \\varpar$5")

    def test_mutual_recursion_stops(self):
        self.assertEqual(math_macros.expand_macros(r"\a", {"a": r"\b", "b": r"\a"}), r"\a")

    def test_expansion_size_is_bounded(self):
        # Eight levels of four copies each is over 20,000 expansions, past MAX_EXPANSIONS.
        names = "abcdefghi"
        macros = {n: ("\\" + names[k + 1] + " ") * 4 for k, n in enumerate(names[:-1])}
        with self.assertRaises(ValueError):
            math_macros.expand_macros(r"\a", macros)


class Macros(unittest.TestCase):
    def test_definitions_are_read(self):
        source = "% a comment\n\\def\\a{x}\n\\newcommand{\\b}[2]{#1 +\n  #2}\n\\def\\sumi1n{y}\n"
        self.assertEqual(math_macros.parse_macros(source), {"a": "x", "b": ["#1 +\n#2", 2]})

    def test_macros_load_from_a_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "macros.qmd"
            source.write_text("\\def\\a{x}\n")
            self.assertEqual(math_macros.load_macros(source), {"a": "x"})

    def test_missing_macros_file_stops_the_build(self):
        with self.assertRaises(SystemExit):
            math_macros.load_macros(Path("no-such-macros.qmd"))


if __name__ == "__main__":
    unittest.main()
