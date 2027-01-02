#!/usr/bin/env python3
"""Self-tests for make_lab_stubs.py: a stub holds the exercises and never a solution.

Most tests inject the inline R evaluator and the macro table,
so they need neither R nor the latex-macros submodule;
the few that need either skip without it.
"""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve()
# gha keeps the script one folder up; a site keeps it in tools/ and this file in tools/tests/.
sys.path.insert(0, str(HERE.parents[1]))
import make_lab_stubs

# A runner can have Rscript but not knitr, and a missing knitr also
# makes the evaluator exit, so a test gated on Rscript alone can pass vacuously.
HAS_KNITR = bool(shutil.which("Rscript")) and subprocess.run(
    ["Rscript", "-e", 'quit(status = !requireNamespace("knitr", quietly = TRUE))'],
    capture_output=True, check=False).returncode == 0

LAB = """---
title: "Toy Lab"
---

{{< include _subfiles/toy/_exr-one.qmd >}}

{{< slidebreak >}}

{{< include _subfiles/toy/_sol-one.qmd >}}
"""
EXERCISE = """::: {#exr-one}

#### Fit a line

Fit it [@james2023introduction, Section 3.6], reuse @sol-one, then see [the chapter](toy.qmd#def-x).
Use all `{r} ncol(toy) - 1` predictors and $M = 0, \\dots, `r ncol(toy)`$ components.
Estimate $\\est{\\varpar}$, but leave `$\\varpar$` in code alone.

:::
"""
SOLUTION = """::: {#sol-one}

```{python}
secret_answer = 42
```

:::
"""
TOY_MACROS = {"varpar": r"\sigma^2", "est": [r"\hat{#1}", 1]}


def fake_evaluate(expressions, cwd, chunks=None):
    """Stand in for Rscript: the value of each expression is its position."""
    fake_evaluate.calls.append((list(expressions), cwd))
    fake_evaluate.chunks = chunks
    return [str(i) for i, _ in enumerate(expressions, 1)]


def toy_site(root, pages="chapters"):
    return make_lab_stubs.Site("https://example.org/toy", Path(root), Path(pages))


def build(page, out, site, **options):
    return make_lab_stubs.build(page, out, TOY_MACROS, site, fake_evaluate, **options)


class MakeLabStubs(unittest.TestCase):
    def setUp(self):
        fake_evaluate.calls = []
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        (root / "chapters/_subfiles/toy").mkdir(parents=True)
        (root / "chapters/toy-lab.qmd").write_text(LAB)
        (root / "chapters/_subfiles/toy/_exr-one.qmd").write_text(EXERCISE)
        (root / "chapters/_subfiles/toy/_sol-one.qmd").write_text(SOLUTION)
        self.out = root / "stubs"
        self.site = toy_site(root)
        self.paths = build(root / "chapters/toy-lab.qmd", self.out, self.site)

    def tearDown(self):
        self.tmp.cleanup()

    def test_writes_four_stubs(self):
        self.assertEqual({p.suffix for p in self.paths}, {".qmd", ".ipynb", ".py", ".R"})

    def test_no_solution_text(self):
        for path in self.paths:
            text = path.read_text()
            self.assertNotIn("secret_answer", text, path.name)
            self.assertNotIn("sol-one", text, path.name)

    def test_exercise_is_standalone(self):
        text = (self.out / "toy-lab-stub.qmd").read_text()
        self.assertIn("Fit a line", text)
        self.assertNotIn("@james2023introduction", text)
        self.assertNotIn("exr-one", text)
        self.assertNotIn("@sol-", text)
        self.assertIn("reuse Exercise 1", text)
        self.assertIn("https://example.org/toy/chapters/toy.html#def-x", text)

    def test_inline_r_is_replaced_by_its_value(self):
        self.assertEqual(fake_evaluate.calls[0][0], ["ncol(toy) - 1", "ncol(toy)"])
        self.assertEqual(fake_evaluate.calls[0][1], Path(self.tmp.name) / "chapters")
        for path in self.paths:
            text = path.read_text()
            self.assertNotIn("{r}", text, path.name)
            self.assertNotIn("`r ", text, path.name)
            self.assertIn("Use all 1 predictors", text, path.name)

    def test_macros_are_expanded_in_math_only(self):
        text = (self.out / "toy-lab-stub.qmd").read_text()
        self.assertIn(r"$\hat{\sigma^2}$", text)
        # The value of the inline R joins the math span, whose macros then expand.
        self.assertIn(r"$M = 0, \dots, 2$", text)
        self.assertIn(r"`$\varpar$`", text)

    def test_notebook_is_valid_json_with_empty_code_cells(self):
        notebook = json.loads((self.out / "toy-lab-stub.ipynb").read_text())
        code = [c for c in notebook["cells"] if c["cell_type"] == "code"]
        self.assertEqual(len(code), 1)
        self.assertEqual(code[0]["source"], "")

    def test_lab_without_exercises_fails(self):
        (Path(self.tmp.name) / "chapters/empty-lab.qmd").write_text('---\ntitle: "E"\n---\n')
        with self.assertRaises(SystemExit):
            build(Path(self.tmp.name) / "chapters/empty-lab.qmd", self.out, self.site)


class FillInlineR(unittest.TestCase):
    def test_fenced_chunk_is_not_inline_r(self):
        fake_evaluate.calls = []
        text = "Use `{r} a`.\n\n```{r}\nx <- 1\n```\n\n```\n`r b`\n```\n\nThen `r c`."
        filled = make_lab_stubs.fill_inline_r([text], Path("."), fake_evaluate)
        self.assertEqual(fake_evaluate.calls[0][0], ["a", "c"])
        self.assertEqual(filled, [text.replace("`{r} a`", "1").replace("`r c`", "2")])

    def test_inline_r_does_not_span_lines(self):
        fake_evaluate.calls = []
        make_lab_stubs.fill_inline_r(["`r a\nb`"], Path("."), fake_evaluate)
        self.assertEqual(fake_evaluate.calls[0][0], [])

    def test_inline_r_shown_in_a_double_backtick_span_is_not_run(self):
        fake_evaluate.calls = []
        text = "Write ``{r} x`` or `` `r x` `` to print x, as `r y` does."
        filled = make_lab_stubs.fill_inline_r([text], Path("."), fake_evaluate)
        self.assertEqual((fake_evaluate.calls[0][0], filled), (["y"], [text.replace("`r y`", "1")]))


class Links(unittest.TestCase):
    """A link works from a download: it names the published page that holds its id."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "_subfiles/ridge").mkdir(parents=True)
        (self.root / "_subfiles/toy").mkdir()
        (self.root / "_quarto.yml").write_text(
            "project:\n  render:\n    - zed.qmd\n    - about.qmd\n    - ridge.qmd\n"
            'website:\n  site-url: &url "https://example.org/toy/"\n')
        (self.root / "_subfiles/ridge/_def-ridge.qmd").write_text(
            "::: {#def-ridge}\n\n#### Ridge regression\n\nA method.\n\n:::\n")
        (self.root / "_subfiles/shared.qmd").write_text("::: {#def-shared}\nText.\n:::\n")
        (self.root / "about.qmd").write_text(
            "{{< include _subfiles/ridge/_def-ridge.qmd >}}\n{{< include _subfiles/shared.qmd >}}\n")
        (self.root / "zed.qmd").write_text("{{< include /_subfiles/shared.qmd >}}\n")
        (self.root / "ridge.qmd").write_text(
            "{{< include _subfiles/ridge/_def-ridge.qmd >}}\n\n```{r}\n#| label: tbl-fit\n1\n```\n")
        self.exercise = self.root / "_subfiles/toy/_exr-x.qmd"
        (self.root / "toy-lab.qmd").write_text("{{< include /_subfiles/toy/_exr-x.qmd >}}\n")
        self.site = toy_site(self.root, ".")

    def tearDown(self):
        self.tmp.cleanup()

    def text(self, body):
        self.exercise.write_text(f"::: {{#exr-x}}\n{body}\n:::\n")
        return make_lab_stubs.exercise_text(
            self.exercise, {"exr-x": 1}, self.site, "toy-lab.qmd", make_lab_stubs.id_targets(self.site))

    def test_include_from_the_root_is_an_exercise_of_the_page(self):
        files = make_lab_stubs.exercise_files(self.root / "toy-lab.qmd", self.root)
        self.assertEqual(files, [self.root / "_subfiles/toy/_exr-x.qmd"])

    def test_id_goes_to_its_home_page(self):
        # about.qmd holds the definition too, and comes first in the configuration.
        self.assertEqual(self.text("[ridge](#def-ridge)"),
                         "[ridge](https://example.org/toy/ridge.html#def-ridge)")
        self.assertEqual(self.text("[ridge](@def-ridge)"),
                         "[ridge](https://example.org/toy/ridge.html#def-ridge)")

    def test_id_with_no_home_goes_to_the_first_page_of_the_configuration(self):
        self.assertEqual(self.text("[s](#def-shared)"), "[s](https://example.org/toy/zed.html#def-shared)")

    def test_chunk_label_is_an_id(self):
        self.assertEqual(self.text("[t](#tbl-fit)"), "[t](https://example.org/toy/ridge.html#tbl-fit)")

    def test_unknown_id_goes_to_the_lab_page(self):
        self.assertEqual(self.text("[n](#note)"), "[n](https://example.org/toy/toy-lab.html#note)")

    def test_page_link(self):
        self.assertEqual(self.text("[r](ridge.qmd#def-ridge) [z](zed.qmd)"),
                         "[r](https://example.org/toy/ridge.html#def-ridge) [z](https://example.org/toy/zed.html)")

    def test_page_link_from_the_root(self):
        self.assertEqual(self.text("[Home](/index.qmd#top)."), "[Home](https://example.org/toy/index.html#top).")

    def test_bare_reference_shows_the_title(self):
        self.assertEqual(
            self.text("Use @def-ridge, @def-shared and `@def-ridge`."),
            "Use [Ridge regression](https://example.org/toy/ridge.html#def-ridge), "
            "[shared](https://example.org/toy/zed.html#def-shared) and `@def-ridge`.")

    def test_reference_to_another_site(self):
        index = {"ids": {"def-bias": "chapters/bias.html"},
                 "xrefs": {"def-bias": {"page": "chapters/bias.html", "title": "Bias"}}}
        sys.path.append(str(HERE.parents[2] / "build-dependency-graph"))
        import build_dependency_graph
        with mock.patch.object(build_dependency_graph, "index_text", return_value=json.dumps(index)):
            self.assertEqual(
                self.text("The [bias](@sds:def-bias), by @sds:def-bias, not @sds:def-gone."),
                "The [bias](https://morrison-lab.github.io/sds/chapters/bias.html#def-bias), "
                "by [Bias](https://morrison-lab.github.io/sds/chapters/bias.html#def-bias), "
                "not [gone](https://morrison-lab.github.io/sds/).")

    def test_reference_to_another_site_names_the_missing_bundle(self):
        with (mock.patch.dict(sys.modules, {"build_dependency_graph": None}),
              self.assertRaisesRegex(SystemExit, "`dependency-graph` bundle")):
            self.text("The [bias](@sds:def-bias).")

    def test_package_name_is_not_a_reference(self):
        self.assertEqual(self.text("Install lab/@def-ridge."), "Install lab/@def-ridge.")

    def test_site_url_is_read_from_the_configuration(self):
        self.assertEqual(make_lab_stubs.site_url(self.root), "https://example.org/toy")
        (self.root / "_quarto.yml").unlink()
        with self.assertRaises(SystemExit):
            make_lab_stubs.site_url(self.root)


class PlainText(unittest.TestCase):
    """A notebook and a script show no Quarto markup that they cannot render."""

    def test_citation_in_the_text_becomes_authors_and_year(self):
        with tempfile.TemporaryDirectory() as tmp:
            bib = Path(tmp) / "references.bib"
            bib.write_text(
                "@article{khan2001,\n  author = {Khan, Javed and Ringn{\\'e}r, M. and Wei, Jun},\n"
                "  year = {2001},\n}\n\n"
                "@book{two2020a,\n  year = \"2020\",\n  author = \"Ann Two and Bo Pair\"\n}\n"
                "@misc{one1999,\n  author = {{The Lab}},\n  year = {1999}\n}\n"
                "@misc{three2001,\n  author = {{Lab, Inc. and Sons} and Ann Two and {The {NASA} Team}},\n"
                "  year = {2001}\n}\n"
                "@misc{four2002,\n  author = {{Lab, Inc. and Sons} and Two, Ann},\n  year = {2002}\n}\n")
            names = make_lab_stubs.short_names(bib)
            self.assertEqual(make_lab_stubs.short_names(Path(tmp) / "none.bib"), {})
        self.assertEqual(names["khan2001"], "Khan et al. (2001)")
        self.assertEqual(names["two2020a"], "Two and Pair (2020)")
        self.assertEqual(names["one1999"], "The Lab (1999)")
        self.assertEqual(names["three2001"], "Lab, Inc. and Sons et al. (2001)")
        self.assertEqual(names["four2002"], "Lab, Inc. and Sons and Two (2002)")
        self.assertEqual(make_lab_stubs.cite_in_text("By @khan2001, not @gone2000.", names),
                         "By Khan et al. (2001), not @gone2000.")

    def test_citation_in_code_or_address_stays(self):
        names = {"khan2001": "Khan et al. (2001)"}
        for kept in ("Type `@khan2001`.", "```\n@khan2001\n```\n",
                     "See <https://example.org/@khan2001>."):
            with self.subTest(text=kept):
                self.assertEqual(make_lab_stubs.cite_in_text(kept, names), kept)

    def test_hint_box_and_comments(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "_exr-h.qmd").write_text(
                "::: {#exr-h}\n\nDo it. <!-- check: allow: a reason -->\n\n"
                "::: {.callout-tip}\n\n#### Hint\n\nTry `<!-- x -->`.\n\n:::\n\n:::\n")
            (root / "h-lab.qmd").write_text('---\ntitle: "H"\n---\n{{< include _exr-h.qmd >}}\n')
            paths = build(root / "h-lab.qmd", root / "out", toy_site(root, "."))
            texts = {p.suffix: p.read_text() for p in paths}
        for suffix, text in texts.items():
            self.assertNotIn("a reason", text, suffix)
            self.assertIn("`<!-- x -->`", text, suffix)
            self.assertEqual(":::" in text, suffix == ".qmd", suffix)
        self.assertIn("# #### Hint\n#\n# Try", texts[".py"])


class PageChunks(unittest.TestCase):
    """The page's R chunks run before the exercise whose inline R reads them (lds#3179)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name) / "chapters"
        (root / "_subfiles/toy").mkdir(parents=True)
        self.page = root / "toy-lab.qmd"
        self.page.write_text(
            '---\ntitle: "Toy"\n---\n\n```{r}\nsetup <- 1\n```\n\n'
            "{{< include _subfiles/toy/_exr-one.qmd >}}\n\n"
            "{{< include _subfiles/toy/_sol-one.qmd >}}\n\n"
            "{{< include _subfiles/toy/_exr-two.qmd >}}\n")
        (root / "_subfiles/toy/_exr-one.qmd").write_text("::: {#exr-one}\nNo inline R.\n:::\n")
        (root / "_subfiles/toy/_sol-one.qmd").write_text(
            "::: {#sol-one}\n```{r}\nx <- 1:3\n```\n\n"
            "```{r}\n#| eval: false\nstop('not run')\n```\n\n"
            "```{python}\nx = 9\n```\n:::\n")
        (root / "_subfiles/toy/_exr-two.qmd").write_text(
            "::: {#exr-two}\nThere are `{r} length(x)` values.\n:::\n")
        self.files = make_lab_stubs.exercise_files(self.page, self.page.parent.parent)

    def tearDown(self):
        self.tmp.cleanup()

    def test_chunks_come_in_page_order_without_unevaluated_ones(self):
        self.assertEqual(make_lab_stubs.chunks_before_exercises(self.page, self.files, self.page.parent.parent),
                         [["setup <- 1\n"], ["x <- 1:3\n"]])

    def test_evaluator_gets_every_chunk_before_the_first_expression(self):
        fake_evaluate.calls = []
        build(self.page, Path(self.tmp.name) / "out", toy_site(self.tmp.name))
        self.assertEqual(fake_evaluate.calls[0][0], ["length(x)"])
        self.assertEqual(fake_evaluate.chunks, [["setup <- 1\n", "x <- 1:3\n"]])

    @unittest.skipUnless(HAS_KNITR, "needs Rscript with knitr")
    def test_expression_reads_a_variable_a_solution_chunk_defines(self):
        make_lab_stubs.build(self.page, Path(self.tmp.name) / "out", TOY_MACROS, toy_site(self.tmp.name))
        text = (Path(self.tmp.name) / "out/toy-lab-stub.qmd").read_text()
        self.assertIn("There are 3 values.", text)


class EvaluateInlineR(unittest.TestCase):
    @unittest.skipUnless(HAS_KNITR, "needs Rscript with knitr")
    def test_chunks_run_in_order_in_one_environment(self):
        values = make_lab_stubs.evaluate_inline_r(
            ["y", "y + z"], Path("."), chunks=[["y <- 2"], ["z <- y * 10"]])
        self.assertEqual(values, ["2", "22"])

    @unittest.skipUnless(HAS_KNITR, "needs Rscript with knitr")
    def test_failed_chunk_is_named_when_an_expression_then_fails(self):
        with self.assertRaises(SystemExit) as raised:
            make_lab_stubs.evaluate_inline_r(["w"], Path("."), chunks=[["stop('boom')"]])
        self.assertIn("object 'w' not found", str(raised.exception))
        self.assertIn("boom", str(raised.exception))

    @unittest.skipUnless(HAS_KNITR, "needs Rscript with knitr")
    def test_failed_chunk_alone_does_not_stop_the_build(self):
        self.assertEqual(
            make_lab_stubs.evaluate_inline_r(["1"], Path("."), chunks=[["stop('boom')"]]), ["1"])

    def test_no_expressions_runs_nothing(self):
        self.assertEqual(make_lab_stubs.evaluate_inline_r([], Path(".")), [])

    @unittest.skipUnless(HAS_KNITR, "needs Rscript with knitr")
    def test_values_print_as_knitr_prints_them(self):
        values = make_lab_stubs.evaluate_inline_r(
            ["1 + 1", "c(1, 2.5)", "pi", "c(0.1234567891, 100)"], Path("."))
        self.assertEqual(values, ["2", "1, 2.5", "3.1415927", "0.1234568, 100"])

    @unittest.skipUnless(HAS_KNITR, "needs Rscript with knitr")
    def test_value_knitr_prints_as_html_fails(self):
        # knitr writes 1e6 as 10<sup>6</sup>, which a .py or .R comment cannot show.
        with self.assertRaises(SystemExit) as raised:
            make_lab_stubs.evaluate_inline_r(["1e6"], Path("."))
        self.assertIn("10<sup>6</sup>", str(raised.exception))
        self.assertEqual(make_lab_stubs.evaluate_inline_r(["format(1e6, scientific = FALSE)"], Path(".")),
                         ["1000000"])

    @unittest.skipUnless(HAS_KNITR, "needs Rscript with knitr")
    def test_each_expression_has_its_own_environment(self):
        with self.assertRaises(SystemExit) as raised:
            make_lab_stubs.evaluate_inline_r(["(y <- 1)", "y"], Path("."))
        self.assertIn("object 'y' not found", str(raised.exception))

    @unittest.skipUnless(HAS_KNITR, "needs Rscript with knitr")
    def test_expression_naming_a_page_variable_fails(self):
        with self.assertRaises(SystemExit) as raised:
            make_lab_stubs.evaluate_inline_r(["1", "ncol(hitters)"], Path("."))
        self.assertIn("ncol(hitters)", str(raised.exception))


if __name__ == "__main__":
    unittest.main()
