#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
"""Check that each line of a displayed derivation follows from the line before it.

Moved here from Morrison-Lab/lds (lds#3523, steps 1 to 3); the reference page is
website/reference/check-derivations.qmd.

A derivation is an `aligned` display whose rows are a chain of `&=` steps,
each with its justification after `&&`:

    \\begin{aligned}
    \\Var{\\estmeanf{x}}
    &= \\Expfc{\\trainset}{\\sqf{\\devn(\\estmeanf{x})}} && (\\text{variance}) \\\\
    &= ... && (\\text{deviation from the mean}) .
    \\end{aligned}

A subfile opts in with a sidecar, `<subfile>.derivations.yml` beside it,
which names the displays to check (by `eq-` label, or `display-N` for the
N-th `$$` display of the file, with its first left-hand side as `lhs:` so that
it cannot silently move) and may add notation and rules of its own.
The shared notation (what each macro means to the checker) and the rules
(what each justification lets a step do) live in `derivations/` beside this script,
and a caller may add its own with --notation (CDV_NOTATION).

Each step is checked with SymPy: both sides are rewritten with the rules
the step's justification names, plus plain algebra, and must then agree.
A justification linked with \\href is matched to a rule by its link target;
otherwise by its words, and words that fit several rules are tried with each.
A justification that names no known rule fails,
and so does a step that needs a rule its justification does not name,
which is the "step does not follow from the line before" defect.
A step that adds and subtracts a term the line before does not hold,
as Y = Y - mu + mu, fails whatever it cites, and a rule with `refuse:` names
a justification no step may cite, so (adding and subtracting) fails by name too:
psw's "Start from the side that simplifies" asks for the derivation run the other way.
A step that needs a definition (a rule with `definition: true`) must also cite it as
"definition of X", linked to the definition, and write it in the form the definition gives:
the side it expands into gains the definition's glyphs, such as the squared deviation
in the variance, so (definition of variance) may not go straight to a squared difference (lds#3581).
A sidecar's `definition-exempt` list, pinned like `expect-fail`, holds steps written before that rule.

Every display it checks is also evaluated under the simulated model in
simulate_derivations.py, which expands only definitions: every line must be true there,
whatever rule it cites. A sidecar entry with `identity: true` checks an equation that way alone.

Expectations are function symbols `E(body, *sources)`, where the sources are
the random quantities averaged over (the training set `T`, the new outcome `Y`).
Two normalizations need no rule, since every step may use them:
an expectation drops the sources its body does not depend on,
and an expectation over no remaining source is its body.
Everything else, linearity included, must be named.

Every symbol must be declared random (with its sources) or constant in the notation,
and a macro of the input keeps its argument, so a step that changes the input fails.
A sidecar may list a step as an expected failure (`expect-fail`, with a reason
and the step's right-hand side, which pins the entry to its step), so that a known defect
can be fixed in its own content PR; one that passes is an error, so that list only shrinks.
Usage: python3 check-derivations/check_derivations.py [--root DIR] [--dirs DIRS]
[--notation FILES] [--no-fail] [sidecars or subfiles; default every sidecar under DIRS].
It exits 1 on a failure (0 with warnings under --no-fail), and 2, whatever --no-fail says,
when a sidecar or subfile named on the command line has no sidecar, since a check over nothing must not pass.
"""

from __future__ import annotations

import argparse
import ast
import dataclasses
import itertools
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

import sympy as sp
import yaml

import simulate_derivations as simulate

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                os.pardir, "check-common"))
import diffscope  # noqa: E402

SHARED_DIR = Path(__file__).resolve().parent / "derivations"
SKIPPED_DIRS = {"_site", "_freeze", "_book", "_output", "node_modules"}

E = sp.Function("E")
SRC = sp.Function("src")
TARGET = sp.Function("target")


class ParseError(Exception):
    """A display, sidecar or step the checker cannot read."""



@dataclass
class Macro:
    args: int
    template: str
    function: bool = False  # the template names a function applied to a following (...)
    subscript: bool = False  # takes an optional _{...} subscript, substituted for {sub}


@dataclass
class Rule:
    rule_id: str
    names: list[str]
    anchors: list[str] = field(default_factory=list)
    rewrites: list[tuple[str, str]] = field(default_factory=list)
    uses: list[str] = field(default_factory=list)
    glyphs: list[str] | None = None  # the notation a definition's form shows; None infers it (definition_glyphs)
    restates: str = ""  # the definition rule this one states in another form, so a step may not cite it
    linearity: bool = False
    algebra: bool = False
    definition: bool = False  # the simulation expands these, and no other rule
    refuse: str = ""  # a justification no step may cite, and why


@dataclass
class Notation:
    macros: dict[str, Macro] = field(default_factory=dict)
    sources: dict[str, list[str]] = field(default_factory=dict)
    targets: dict[str, str] = field(default_factory=dict)
    rules: dict[str, Rule] = field(default_factory=dict)
    constants: set[str] = field(default_factory=set)
    operators: set[str] = field(default_factory=set)

    def copy(self) -> Notation:
        return Notation(
            dict(self.macros), dict(self.sources), dict(self.targets), dict(self.rules),
            set(self.constants), set(self.operators),
        )

    def merge(self, data: dict | None) -> None:
        if not data:
            return
        for name, spec in (data.get("macros") or {}).items():
            self.macros[name] = parse_macro(spec)
        for name, srcs in (data.get("sources") or {}).items():
            self.sources[name] = list(srcs)
        for name, target in (data.get("targets") or {}).items():
            self.targets[name] = str(target)
        self.constants |= {str(c) for c in data.get("constants") or []}
        self.operators |= {str(o) for o in data.get("operators") or []}
        for rule_id, spec in (data.get("rules") or {}).items():
            self.rules[rule_id] = parse_rule(rule_id, spec)

    def rules_for(self, name: str, url: str | None) -> list[Rule]:
        """The rules a justification can mean: by its link's target first, then by its words."""
        if url:
            by_anchor = [r for r in self.rules.values() if any(url.endswith(a) for a in r.anchors)]
            if by_anchor:
                return by_anchor
        key = normalize_name(name)
        found = [r for r in self.rules.values() if key in r.names or key == normalize_name(r.rule_id)]
        if says_definition(key):  # "definition of X" also names a definition whose own names hold X alone
            term = definition_term(key)
            found += [r for r in self.rules.values()
                      if r not in found and (r.definition or r.restates)
                      and any(definition_term(n) == term for n in r.names)]
        return found


def parse_macro(spec: dict | str) -> Macro:
    if isinstance(spec, str):
        return Macro(args=0, template=spec)
    return Macro(
        args=int(spec.get("args", 0)),
        template=str(spec["to"]),
        function=bool(spec.get("function", False)),
        subscript=bool(spec.get("subscript", False)),
    )


def parse_rule(rule_id: str, spec: dict) -> Rule:
    return Rule(
        rule_id=rule_id,
        names=[normalize_name(n) for n in spec.get("names", [])],
        anchors=[str(a) for a in spec.get("anchors", [])],
        rewrites=[(str(a), str(b)) for a, b in spec.get("rewrites", [])],
        uses=list(spec.get("uses", [])),
        glyphs=None if spec.get("glyphs") is None else [str(g) for g in spec["glyphs"]],
        restates=str(spec.get("restates", "")),
        linearity=bool(spec.get("linearity", False)),
        algebra=bool(spec.get("algebra", False)),
        definition=bool(spec.get("definition", False)),
        refuse=str(spec.get("refuse", "")),
    )


def normalize_name(name: str) -> str:
    name = name.strip().strip("().,;: ").lower()
    return re.sub(r"\s+", " ", name)


DEFINITION_LABEL_RE = re.compile(r"^(?:the )?definition of ")


def says_definition(name: str) -> bool:
    """Whether a normalized justification says it applies a definition, as "definition of X" does."""
    return bool(DEFINITION_LABEL_RE.match(name))


def definition_term(name: str) -> str:
    """The term a normalized justification names, without "definition of" or a leading article."""
    return re.sub(r"^(?:the|an?) ", "", DEFINITION_LABEL_RE.sub("", name))


def load_yaml(path: Path) -> dict:
    with path.open(encoding="utf-8") as handle:
        return yaml.safe_load(handle) or {}


def load_shared(extra: list[Path] | None = None, shared_dir: Path = SHARED_DIR) -> Notation:
    """The bundled notation and rules, then each caller file in order, later entries winning."""
    notation = Notation()
    for path in [shared_dir / "notation.yml", shared_dir / "rules.yml", *(extra or [])]:
        notation.merge(load_yaml(path))
    return notation



TOKEN_RE = re.compile(r"\\[A-Za-z]+|\\[,;:! ]|[A-Za-z]|\d+(?:\.\d+)?|\s+|.")
IGNORED = {
    "\\,", "\\;", "\\:", "\\!", "\\ ", "\\left", "\\right",
    "\\mathopen", "\\mathclose", "\\quad", "\\qquad",
}
BINARY = {"+", "-", "*", "/", "=", ","}
CLOSERS = {"(": ")", "[": "]", "{": "}"}


def tokenize(text: str) -> list[str]:
    return [t for t in TOKEN_RE.findall(text) if not t.isspace() and t not in IGNORED]


class Translator:
    """Turn the math of one side of a step into a Python expression string.

    A piece is (kind, text), where kind is "op", "operand" or "func";
    two adjacent operands are multiplied, as in LaTeX.
    """

    def __init__(self, notation: Notation):
        self.notation = notation

    def translate(self, text: str) -> str:
        toks = tokenize(text)
        pieces, pos = self.sequence(toks, 0, stop=None)
        if pos != len(toks):
            raise ParseError(f"unbalanced input near {''.join(toks[pos:pos + 5])!r}")
        return join_pieces(pieces)

    def sequence(self, toks: list[str], pos: int, stop: str | None) -> tuple[list, int]:
        pieces: list[tuple[str, str]] = []
        while pos < len(toks) and toks[pos] != stop:
            tok = toks[pos]
            if tok in CLOSERS.values():
                raise ParseError(f"unmatched {tok!r}")
            if tok in BINARY:
                pieces.append(("op", tok))
                pos += 1
            elif tok == "^":
                arg, pos = self.group(toks, pos + 1)
                pieces.append(("op", f"**({arg})"))
            else:
                atom, pos = self.atom(toks, pos)
                pieces.append(atom)
        if stop is not None and pos >= len(toks):
            raise ParseError(f"missing {stop!r}")
        return pieces, pos

    def group(self, toks: list[str], pos: int) -> tuple[str, int]:
        if pos >= len(toks):
            raise ParseError("expected an argument, found the end")
        if toks[pos] == "{":
            pieces, pos = self.sequence(toks, pos + 1, stop="}")
            return join_pieces(pieces), pos + 1
        (_, text), pos = self.atom(toks, pos)
        return text, pos

    def atom(self, toks: list[str], pos: int) -> tuple[tuple[str, str], int]:
        tok = toks[pos]
        if tok in CLOSERS:
            inner, pos = self.sequence(toks, pos + 1, stop=CLOSERS[tok])
            return ("operand", f"({join_pieces(inner)})"), pos + 1
        if tok.startswith("\\"):
            return self.macro(toks, pos)
        if re.fullmatch(r"[A-Za-z]|\d+(?:\.\d+)?", tok):
            return ("operand", tok), pos + 1
        raise ParseError(f"unexpected token {tok!r}")

    def macro(self, toks: list[str], pos: int) -> tuple[tuple[str, str], int]:
        name = toks[pos][1:]
        macro = self.notation.macros.get(name)
        if macro is None:
            raise ParseError(f"no notation for \\{name}; add it to the sidecar, a --notation file, or gha's check-derivations/derivations/notation.yml")
        pos += 1
        sub = ""
        if macro.subscript and pos < len(toks) and toks[pos] == "_":
            sub, pos = self.group(toks, pos + 1)
        text = macro.template.replace("{sub}", sub)
        for i in range(1, macro.args + 1):
            if pos < len(toks) and toks[pos] == "\\sb":  # \Ep_{...}\sb{...}: the bracket is the argument
                pos += 1
            arg, pos = self.group(toks, pos)
            text = text.replace("{" + str(i) + "}", arg)
        return ("func" if macro.function else "operand", text), pos


def join_pieces(pieces: list[tuple[str, str]]) -> str:
    out: list[str] = []
    prev = None
    for kind, text in pieces:
        if prev == "operand" and kind in ("operand", "func"):
            out.append("*")
        out.append(text)
        prev = kind
    return " ".join(out)



def is_sum(node: ast.AST) -> bool:
    return isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub))


def sum_terms(node: ast.expr, negate: bool = False) -> list[ast.expr]:
    """The terms of a sum, with a parenthesized sum inside it opened up, each subtracted term as its negative."""
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub) and is_sum(node.operand):
        return sum_terms(node.operand, not negate)
    if not is_sum(node):
        return [ast.UnaryOp(ast.USub(), node) if negate else node]
    return sum_terms(node.left, negate) + sum_terms(node.right, negate != isinstance(node.op, ast.Sub))


def walk_sums(node: ast.AST, found: list, convert) -> None:
    """Append each sum under node, as a list of its converted terms, to found."""
    if is_sum(node):
        parts = sum_terms(node)
        found.append([convert(part) for part in parts])
        for part in parts:
            walk_sums(part, found, convert)
        return
    for child in ast.iter_child_nodes(node):
        walk_sums(child, found, convert)


def sign_free(term: sp.Expr) -> sp.Expr:
    """A term with its sign dropped, so that t and -t compare equal."""
    term = sp.expand(term)
    return -term if term.could_extract_minus_sign() else term


MAX_PARTIAL_PRODUCTS = 256


def partial_products(expr: sp.Expr) -> set[sp.Expr]:
    """The sign-free terms that multiplying out each product or small power in expr produces.

    For (x - y)(x + y) these are x^2, xy and y^2, before any of them cancel.
    """
    found: set[sp.Expr] = set()
    for node in sp.preorder_traversal(expr):
        if node.is_Mul:
            factors = list(node.args)
        elif node.is_Pow and node.base.is_Add and node.exp.is_Integer and 1 < node.exp <= 4:
            factors = [node.base] * int(node.exp)
        else:
            continue
        options = [sp.Add.make_args(factor) for factor in factors]
        count = 1
        for terms in options:
            count *= len(terms)
        if count < 2 or count > MAX_PARTIAL_PRODUCTS:
            continue
        found |= {sign_free(sp.Mul(*combo)) for combo in itertools.product(*options)}
    return found


def is_e(node: sp.Basic) -> bool:
    return isinstance(node, sp.Function) and node.func == E


IDENT_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?=\s*(\()?)")
HELPERS = {"E": E, "src": SRC, "target": TARGET}


def namespace_for(text: str, wilds: bool) -> dict:
    """Every name in the text as a plain SymPy symbol or function, so that
    no letter turns into a SymPy built-in (I, N, S, O, Q); A and B are
    wildcards in rules only."""
    names: dict = dict(HELPERS)
    for match in IDENT_RE.finditer(text):
        name = match.group(0)
        if name in names:
            continue
        if wilds and name in ("A", "B"):
            names[name] = sp.Wild(name)
        elif match.group(1):
            names[name] = sp.Function(name)
        else:
            names[name] = sp.Symbol(name)
    return names


class Checker:
    def __init__(self, notation: Notation):
        self.notation = notation
        self.translator = Translator(notation)

    def parse(self, latex: str) -> sp.Expr:
        """Parse one side of a step, refusing what the checker could misread."""
        expr = self.sympify(self.translator.translate(latex), wilds=False)
        for node in sp.preorder_traversal(expr):
            if is_e(node) and (len(node.args) < 2 or not {str(a) for a in node.args[1:]} <= set(sum(self.notation.sources.values(), []))):
                raise ParseError("an expectation names nothing it averages over, or a source not in notation.yml")
        names = {s.name for s in self.body_symbols(expr)} | {type(f).__name__ for f in expr.atoms(sp.Function) if not is_e(f)}
        unknown = sorted(n for n in names if not self.declared(n) and n not in self.notation.operators)
        if unknown:
            raise ParseError(f"{', '.join(unknown)} is neither in notation.yml sources nor in its constants")
        return expr

    def sympify(self, text: str, wilds: bool = True) -> sp.Expr:
        try:
            expr = sp.sympify(text, locals=namespace_for(text, wilds))
        except Exception as exc:  # SymPy raises many kinds of error on bad input
            raise ParseError(f"SymPy cannot read {text!r}: {exc}") from exc
        if not isinstance(expr, sp.Expr):
            raise ParseError(f"{text!r} is not a single expression")
        return expr

    def body_symbols(self, expr: sp.Basic) -> set[sp.Symbol]:
        """The symbols an expression uses, leaving out an expectation's sources."""
        if isinstance(expr, sp.Symbol):
            return {expr}
        args = expr.args[:1] if is_e(expr) else expr.args
        return set().union(*[self.body_symbols(a) for a in args]) if args else set()

    def declared(self, name: str) -> bool:
        return name in self.notation.sources or name in self.notation.constants

    def sources(self, expr: sp.Basic) -> frozenset[sp.Symbol]:
        """The random sources an expression still depends on."""
        if isinstance(expr, sp.Symbol):
            return frozenset(sp.Symbol(s) for s in self.notation.sources.get(expr.name, []))
        if is_e(expr):
            return self.sources(expr.args[0]) - set(expr.args[1:])
        if isinstance(expr, sp.Function) and type(expr).__name__ in self.notation.operators:
            return frozenset()
        found = set()
        if isinstance(expr, sp.Function):
            found |= {sp.Symbol(s) for s in self.notation.sources.get(type(expr).__name__, [])}
        for arg in expr.args:
            found |= self.sources(arg)
        return frozenset(found)

    def resolve_helpers(self, expr: sp.Basic) -> sp.Basic:
        """Replace src(A) in an expectation's sources, and target(A), after a rewrite."""
        def fix_e(node):
            over = set()
            for arg in node.args[1:]:
                over |= self.sources(arg.args[0]) if getattr(arg, "func", None) == SRC else {arg}
            return E(node.args[0], *sorted(over, key=str))

        expr = expr.replace(is_e, fix_e)
        return expr.replace(lambda n: getattr(n, "func", None) == TARGET, lambda n: self.target_of(n.args[0]))

    def target_of(self, expr: sp.Basic) -> sp.Basic:
        """What an estimator estimates, at the same arguments: target(muhat(x)) is mu(x)."""
        is_call = isinstance(expr, sp.Function)
        name = type(expr).__name__ if is_call else getattr(expr, "name", None)
        if name not in self.notation.targets:
            raise ParseError(f"no target (estimand) declared for {expr} in notation.yml targets")
        target = self.notation.targets[name]
        return sp.Function(target)(*expr.args) if is_call else sp.Symbol(target)

    def normalize_e(self, expr: sp.Basic, linear: bool) -> sp.Basic:
        """Apply the free normalizations, and linearity of expectation when it is allowed."""
        if not expr.args:
            return expr
        args = [self.normalize_e(a, linear) for a in expr.args]
        if not is_e(expr):
            return expr.func(*args)
        body = args[0]
        over = [s for s in args[1:] if s in self.sources(body)]
        if not over:
            return body
        if linear:
            return self.split_linear(sp.expand(body), over)
        return E(body, *over)

    def split_linear(self, body: sp.Basic, over: list) -> sp.Basic:
        if isinstance(body, sp.Add):
            return sp.Add(*[self.normalize_e(E(term, *over), True) for term in body.args])
        if isinstance(body, sp.Mul):
            const = [f for f in body.args if not self.sources(f) & set(over)]
            if const:
                rand = [f for f in body.args if f not in const]
                return sp.Mul(*const) * self.normalize_e(E(sp.Mul(*rand), *over), True)
        return E(body, *over)

    def closure(self, rules: list[Rule]) -> list[Rule]:
        """The rules named, with every rule they use."""
        seen: dict[str, Rule] = {}
        stack = list(rules)
        while stack:
            rule = stack.pop()
            if rule.rule_id in seen:
                continue
            seen[rule.rule_id] = rule
            missing = [u for u in rule.uses if u not in self.notation.rules]
            if missing:
                raise ParseError(f"rule {rule.rule_id} uses unknown rule {missing[0]}")
            stack.extend(self.notation.rules[u] for u in rule.uses)
        return list(seen.values())

    def canon(self, expr: sp.Basic, rules: list[Rule]) -> sp.Basic:
        rules = self.closure(rules)
        linear = any(r.linearity for r in rules)
        rewrites = [(self.sympify(a), self.sympify(b)) for r in rules for a, b in r.rewrites]
        for _ in range(25):
            before = expr
            for lhs, rhs in rewrites:
                expr = expr.replace(lhs, rhs)
            expr = self.resolve_helpers(expr)
            expr = sp.expand(self.normalize_e(expr, linear))
            if expr == before:
                break
        return expr

    def sums(self, latex: str) -> list[list[sp.Expr]]:
        """The terms of each sum in one side of a step, sum by sum, read before SymPy cancels anything.

        A sum nested in a sum is opened up, so mu + (Y - mu) and Y - mu + mu are both [Y, -mu, mu];
        a sum inside a product, a power or a function call is a sum of its own.
        """
        try:
            tree = ast.parse(self.translator.translate(latex), mode="eval").body
        except SyntaxError as exc:
            raise ParseError(f"cannot read {latex!r} as a sum: {exc}") from exc
        found: list[list[sp.Expr]] = []
        walk_sums(tree, found, lambda part: self.sympify(ast.unparse(part), wilds=False))
        return found

    def introduced_pair(self, left: str, right: str) -> sp.Expr | None:
        """A term that the right side adds and subtracts in one sum, when the left side had no such term.

        That is the add-and-subtract step that psw's "Start from the side that simplifies"
        rules out: the term comes out of nowhere, and its purpose shows only later.
        Y = Y - mu + mu and Y = mu + (Y - mu) both fail.
        A step whose left side already holds the term passes, such as expanding a definition
        in mu + eps to mu + (Y - mu), regrouping, or cancelling.
        So does multiplying out a product on the left, as (x - y)(x + y) to x^2 + xy - xy - y^2:
        each cross term there is one of the left side's partial products.
        """
        parsed = self.parse(left)
        had = {sign_free(term) for group in self.sums(left) for term in group}
        had.add(sign_free(parsed))
        had |= partial_products(parsed)
        for group in self.sums(right):
            for a, b in itertools.combinations(group, 2):
                if sp.expand(a) != 0 and sp.expand(a + b) == 0 and sign_free(a) not in had:
                    return sign_free(a)
        return None

    def difference(self, left: sp.Basic, right: sp.Basic, rules: list[Rule]) -> sp.Basic:
        """Zero when the two sides agree after the rules."""
        diff = sp.expand(self.canon(left, rules) - self.canon(right, rules))
        return diff if diff == 0 else sp.simplify(diff)



DISPLAY_RE = re.compile(r"^\$\$[ \t]*\n(.*?)^\$\$[ \t]*(?:\{#(eq-[\w-]+)\})?", re.S | re.M)
ALIGNED_RE = re.compile(r"\\begin\{aligned\}(.*?)\\end\{aligned\}", re.S)
HREF_TEXT_RE = re.compile(r"\\href\{([^{}]*)\}\{\\text\{([^{}]*)\}\}")
TEXT_RE = re.compile(r"\\text\{([^{}]*)\}")


@dataclass
class Step:
    line: int
    left: str
    right: str
    justification: list[tuple[str, str | None]]  # (name, link target or None)


@dataclass
class Display:
    key: str
    line: int
    steps: list[Step]
    math: str = ""

    def lines(self) -> list[str]:
        """The expressions a display says are equal, in order."""
        if self.steps:
            return [self.steps[0].left] + [step.right for step in self.steps]
        return simulate.split_equation(self.math)


def justification_names(text: str) -> list[tuple[str, str | None]]:
    """The (name, link target) pairs a row's justification gives, split on semicolons."""
    found = [(name, url) for url, name in HREF_TEXT_RE.findall(text)]
    rest = HREF_TEXT_RE.sub(" ", text)
    found += [(name, None) for name in TEXT_RE.findall(rest)]
    names = []
    for item, url in found:
        names += [(normalize_name(part), url) for part in item.split(";") if normalize_name(part)]
    return names


def split_rows(body: str, first_line: int) -> list[tuple[int, str]]:
    """Split an aligned body on \\\\, giving each row's first non-blank line number."""
    rows, start = [], 0
    for match in list(re.finditer(r"\\\\", body)) + [None]:
        end = match.start() if match else len(body)
        row = body[start:end]
        if row.strip():
            lead = len(row) - len(row.lstrip())
            rows.append((first_line + body.count("\n", 0, start + lead), row))
        start = match.end() if match else end
    return rows


def strip_trailing_punct(text: str) -> str:
    return re.sub(r"[\s.,]+$", "", text.strip())


def parse_steps(body: str, first_line: int, path: Path) -> list[Step]:
    steps: list[Step] = []
    previous: str | None = None
    for line, row in split_rows(body, first_line):
        math, _, just = row.partition("&&")
        left, sep, right = math.partition("&=")
        if not sep:
            raise ParseError(f"{path.name}:{line}: a row with no '&=' in an aligned derivation")
        if left.strip():
            previous = strip_trailing_punct(left)
        if previous is None:
            raise ParseError(f"{path.name}:{line}: the first row has no left-hand side")
        right = strip_trailing_punct(right)
        steps.append(Step(line, previous, right, justification_names(just)))
        previous = right
    return steps


def find_displays(path: Path, wanted: set[str] | None = None) -> dict[str, Display]:
    text = path.read_text(encoding="utf-8")
    displays = {}
    for index, match in enumerate(DISPLAY_RE.finditer(text), start=1):
        key = match.group(2) or f"display-{index}"
        line = text.count("\n", 0, match.start()) + 1
        aligned = ALIGNED_RE.search(match.group(1))
        steps = []
        if aligned and (wanted is None or key in wanted):  # parse only the displays a sidecar names
            body_start = match.start(1) + aligned.start(1)
            steps = parse_steps(aligned.group(1), text.count("\n", 0, body_start) + 1, path)
        displays[key] = Display(key, line, steps, match.group(1).strip())
    return displays


@dataclass
class Result:
    path: Path
    line: int
    message: str
    expected: bool = False


MAX_READINGS = 64
ADD_SUBTRACT_ADVICE = (
    "start from the other side and simplify toward this one, "
    "or solve a definition for the term you want "
    '(psw, "Start from the side that simplifies")'
)


def check_step(checker: Checker, step: Step) -> str | None:
    """None when the step follows; otherwise why it does not. Words that fit several rules (with no link
    to pick one) are tried with each in turn, and the step passes if one reading makes it follow."""
    if not step.justification:
        return "has no justification after &&; name the rule it uses, such as (reorder)"
    algebra =[r for r in checker.notation.rules.values() if r.algebra]
    choices = []
    for name, url in step.justification:
        candidates = checker.notation.rules_for(name, url)
        if not candidates:
            return f"the justification {name!r} names no rule in check-derivations/derivations/rules.yml, a --notation file, or the sidecar"
        refused = [r for r in candidates if r.refuse]
        if refused:
            return f"cites {name!r}: {refused[0].refuse}"
        choices.append(candidates)
    readings = list(itertools.islice(itertools.product(*choices), MAX_READINGS))
    try:
        left, right = checker.parse(step.left), checker.parse(step.right)
        # Only a step that plain algebra makes true can be a bare add and subtract:
        # one that expands two definitions sharing a term, as (a - mu) - (b - mu), cites them.
        pair = checker.introduced_pair(step.left, step.right)
        if pair is not None and checker.difference(left, right, algebra) == 0:
            return f"adds and subtracts {sp.sstr(pair)}, which the line before does not hold; {ADD_SUBTRACT_ADVICE}"
        diffs = [checker.difference(left, right, algebra + list(reading)) for reading in readings]
    except ParseError as exc:
        return f"cannot read the step: {exc}"
    if any(diff == 0 for diff in diffs):
        return None
    named = ", ".join(repr(n) for n, _ in step.justification)
    return f"does not follow from the line before by {named}; the two sides still differ by {sp.sstr(diffs[0])}"


def squeeze(latex: str) -> str:
    return re.sub(r"\s+", "", latex)


def expected_failures(qmd: Path, display: Display, spec: dict,
                      key: str = "expect-fail") -> tuple[dict[int, str], list[Result]]:
    """The sidecar's expect-fail (or definition-exempt) entries, each pinned to its step by the step's
    right-hand side, so that inserting or removing a row cannot move an entry onto another step."""
    expect, problems = {}, []
    for raw, entry in (spec.get(key) or {}).items():
        number = raw if type(raw) is int and raw > 0 else 0
        entry = entry if isinstance(entry, dict) else {}
        if not number or not entry.get("reason") or not entry.get("rhs"):
            problems.append(Result(qmd, display.line, f"{display.key} {key} {raw!r} needs a step number, a reason and the step's rhs"))
        elif number > len(display.steps):
            problems.append(Result(qmd, display.line, f"{display.key} has no step {number} for its {key} entry"))
        elif squeeze(str(entry["rhs"])) != squeeze(display.steps[number - 1].right):
            problems.append(Result(qmd, display.steps[number - 1].line,
                                   f"{display.key} step {number} is no longer the step its {key} entry names"))
        else:
            expect[number] = str(entry["reason"])
    return expect, problems


# Definition steps (lds#3581; Ezra, 2026-12-02): a step that applies a definition says so,
# as "definition of X" linked to the definition, and writes the definition in the form
# the notes give it, such as the variance as the expectation of a squared deviation,
# with the deviation glyph, rather than a squared difference.

HEAD_RE = re.compile(r"^\s*([A-Za-z_]\w*)\s*\(")
CALL_RE = re.compile(r"([A-Za-z_]\w*)\s*\(")


def rule_head(rule: Rule) -> str | None:
    """The notation a rule defines: the function its first rewrite rewrites, such as Var."""
    match = HEAD_RE.match(rule.rewrites[0][0]) if rule.rewrites else None
    return match.group(1) if match else None


def definition_glyphs(notation: Notation, rule: Rule) -> list[str]:
    """The notation a definition's form shows: its `glyphs`, or else each function its rewrite
    writes that another definition defines, such as dev in Var(A) = E(dev(A)**2, src(A))."""
    if rule.glyphs is not None:
        return rule.glyphs
    heads = {rule_head(r) for r in notation.rules.values() if r.definition and r is not rule} - {None, rule_head(rule)}
    found = [name for _, rhs in rule.rewrites for name in CALL_RE.findall(rhs)]
    return list(dict.fromkeys(n for n in found if n in heads))


def count_notation(expr: sp.Basic, name: str) -> int:
    """How many times a function (or symbol) of that name appears in an expression."""
    return sum(1 for node in sp.preorder_traversal(expr)
               if type(node).__name__ == name or getattr(node, "name", None) == name)


def glyph_macros(notation: Notation, glyph: str) -> str:
    """The macros that print a glyph, such as \\devn for dev, for a message."""
    names = [f"\\{m}" for m, spec in notation.macros.items() if HEAD_RE.match(spec.template + "(")
             and HEAD_RE.match(spec.template + "(").group(1) == glyph]
    return " or ".join(names) if names else glyph


def links_to(url: str, anchor: str) -> bool:
    """Whether a link's target is the anchor, as a whole path segment: x/pds/... but not x/xpds/..."""
    return url == anchor or url.endswith("/" + anchor)


def term_of(rule: Rule) -> str:
    return definition_term(rule.names[0]) if rule.names else rule.rule_id


def passing_readings(checker: Checker, step: Step, left: sp.Expr, right: sp.Expr) -> list[tuple[Rule, ...]]:
    """The readings of a step's justification under which the step follows, as check_step tries them."""
    algebra = [r for r in checker.notation.rules.values() if r.algebra]
    choices = [checker.notation.rules_for(name, url) for name, url in step.justification]
    readings = itertools.islice(itertools.product(*choices), MAX_READINGS)
    return [reading for reading in readings if checker.difference(left, right, algebra + list(reading)) == 0]


def exposed_ids(checker: Checker, reading: tuple[Rule, ...]) -> set[str]:
    """The rules of the reading, and the rules a definition or restatement among them uses, transitively."""
    seen: set[str] = set()
    stack = list(reading)
    while stack:
        rule = stack.pop()
        if rule.rule_id in seen:
            continue
        seen.add(rule.rule_id)
        if rule.definition or rule.restates:
            stack.extend(checker.notation.rules[u] for u in rule.uses)
    return seen


def applied_rules(checker: Checker, reading: tuple[Rule, ...], left: sp.Expr, right: sp.Expr) -> list[Rule]:
    """The definitions (and restatements of one) a step needs: without the rule, it no longer follows.

    A definition the reading reaches through another rule's `uses`, such as the deviation
    the variance uses, counts too, so citing the variance does not excuse expanding the deviation.
    A definition reached only through a theorem's `uses` is not tested: citing the theorem
    applies it, and its proof, not the step, applies the definitions it uses.
    """
    algebra = [r for r in checker.notation.rules.values() if r.algebra]
    full = checker.closure(list(reading))
    exposed = exposed_ids(checker, reading)
    needed = []
    for rule in full:
        if not (rule.definition or rule.restates) or rule.rule_id not in exposed:
            continue
        # The closure already taken, minus this rule, with no `uses` left to bring it back.
        rest = [dataclasses.replace(r, uses=[]) for r in full if r.rule_id != rule.rule_id]
        if checker.difference(left, right, algebra + rest) != 0:
            needed.append(rule)
    return needed


def rule_problem(checker: Checker, step: Step, rule: Rule, left: sp.Expr, right: sp.Expr) -> str | None:
    """Why a step applies one definition wrongly, every reason at once, or None."""
    notation = checker.notation
    canonical = notation.rules.get(rule.restates) if rule.restates else rule
    term = term_of(canonical or rule)
    where = f" linked to {canonical.anchors[0]}" if canonical and canonical.anchors else ""
    if rule.restates:
        return (f"applies the definition of {term} in a form other than the one its definition gives; "
                f"cite (definition of {term}){where}, and write the definition as given")
    problems = []
    cited = [(name, url) for name, url in step.justification if rule in notation.rules_for(name, url)]
    if not any(says_definition(name) for name, _ in cited):
        problems.append(f"applies the definition of {term}, so its justification should say (definition of {term}){where}")
    elif rule.anchors and not any(url and any(links_to(url, a) for a in rule.anchors) for _, url in cited):
        problems.append(f"applies the definition of {term}, so link (definition of {term}) to {rule.anchors[0]}")
    head = rule_head(rule)
    for glyph in definition_glyphs(notation, rule):
        # The side the definition expands into (the one with fewer of what it defines) must gain the glyph;
        # a step that also expands the glyph, as Var(A) to E((A - E(A))**2), skips the form.
        folds = head is not None and count_notation(left, head) < count_notation(right, head)
        before, after = (right, left) if folds else (left, right)
        if count_notation(after, glyph) <= count_notation(before, glyph):
            problems.append(f"applies the definition of {term} without the form its definition gives: "
                            f"write it with {glyph_macros(notation, glyph)} first, and expand that in a step of its own")
    return "; and it ".join(problems) or None


def definition_problem(checker: Checker, step: Step) -> str | None:
    """None when every definition the step applies is cited as one, linked, and written in its own form.
    A step whose justification can be read several ways passes when one reading meets the rule."""
    try:
        left, right = checker.parse(step.left), checker.parse(step.right)
        readings = passing_readings(checker, step, left, right)
        problems = []
        for reading in readings:
            found = [rule_problem(checker, step, rule, left, right) for rule in applied_rules(checker, reading, left, right)]
            found = [p for p in found if p]
            if not found:
                return None
            problems.append("; and it ".join(found))
    except ParseError:
        return None  # check_step reports a step it cannot read
    return problems[0] if problems else None


_EVALUATOR = None


def simulation_failure(checker: Checker, display: Display) -> str | None:
    """None when every line of the display agrees under the simulated model."""
    global _EVALUATOR
    if _EVALUATOR is None:
        _EVALUATOR = simulate.Evaluator(simulate.Model())
    lines = display.lines()
    try:
        values = simulate.line_values(checker, lines, _EVALUATOR)
        bad = simulate.first_disagreement(values)
    except (ParseError, ValueError) as exc:
        return f"cannot simulate: {exc}"
    if bad is None:
        return None
    return (
        f"line {bad + 1} is false under the simulated model in check-derivations/simulate_derivations.py: "
        f"it is {simulate.describe(values[bad])}, and the line before it {simulate.describe(values[bad - 1])}"
    )


def check_display(checker: Checker, qmd: Path, display: Display, spec: dict) -> tuple[list[Result], int]:
    results = []
    if spec.get("simulate", True):
        failure = simulation_failure(checker, display)
        if failure:
            results.append(Result(qmd, display.line, f"{display.key}: {failure}"))
    if spec.get("identity"):
        return results, 0
    expect, problems = expected_failures(qmd, display, spec)
    exempt, exempt_problems = expected_failures(qmd, display, spec, key="definition-exempt")
    results += problems + exempt_problems
    for number, step in enumerate(display.steps, start=1):
        failure = check_step(checker, step)
        where = f"{display.key}, step {number}"
        if number in expect and failure is None:
            results.append(Result(qmd, step.line, f"{where} passes now; remove it from expect-fail in the sidecar"))
        elif number in expect:
            results.append(Result(qmd, step.line, f"{where}: {failure} (known: {expect[number]})", expected=True))
        elif failure is not None:
            results.append(Result(qmd, step.line, f"{where}: {failure}"))
        if failure is not None:
            continue  # a step that does not follow is reported once, by the check above
        problem = definition_problem(checker, step)
        if number in exempt and problem is None:
            results.append(Result(qmd, step.line, f"{where} applies its definitions as given now; remove it from definition-exempt in the sidecar"))
        elif number in exempt:
            results.append(Result(qmd, step.line, f"{where}: {problem} (known: {exempt[number]})", expected=True))
        elif problem is not None:
            results.append(Result(qmd, step.line, f"{where}: {problem}"))
    return results, len(display.steps)


def display_problem(key: str, display: Display | None, spec: dict) -> str | None:
    """Why a sidecar entry cannot be checked, or None.

    An unlabeled display is named by position, so its entry must also give the
    display's first left-hand side: a display inserted above it then fails the check
    instead of silently taking its place.
    """
    if display is None:
        return f"there is no display {key}"
    if not display.steps and not spec.get("identity"):
        return f"{key} is not an aligned chain of '&=' steps (an equation to simulate takes identity: true)"
    if len(display.lines()) < 2:
        return f"{key} has no '=' to check"
    if key.startswith("display-"):
        lhs = spec.get("lhs")
        if not lhs:
            return f"{key} has no eq- label, so its sidecar entry needs lhs: its first left-hand side"
        if squeeze(str(lhs)) != squeeze(display.lines()[0]):
            return f"{key} is no longer the display the sidecar names (its first left-hand side changed)"
    return None


def check_sidecar(sidecar: Path, shared: Notation) -> tuple[list[Result], int]:
    spec = load_yaml(sidecar)
    qmd = sidecar.with_name(sidecar.name.removesuffix(".derivations.yml") + ".qmd")
    if not qmd.exists():
        return [Result(sidecar, 1, f"no subfile {qmd.name} beside this sidecar")], 0
    notation = shared.copy()
    notation.merge(spec)
    checker = Checker(notation)
    try:
        displays = find_displays(qmd, set(spec.get("displays") or {}))
    except ParseError as exc:
        return [Result(qmd, 1, str(exc))], 0
    results: list[Result] = []
    steps = 0
    for key, dspec in (spec.get("displays") or {}).items():
        display = displays.get(key)
        problem = display_problem(key, display, dspec or {})
        if problem:
            results.append(Result(qmd, display.line if display else 1, problem))
            continue
        found, count = check_display(checker, qmd, display, dspec or {})
        results += found
        steps += count
    return results, steps


def search_sidecars(top: Path) -> list[Path]:
    """Every sidecar under a directory, leaving out hidden and build directories."""
    found = []
    for path in top.rglob("*.derivations.yml"):
        parts = path.relative_to(top).parts[:-1]
        if not any(p.startswith(".") or p in SKIPPED_DIRS for p in parts):
            found.append(path)
    return diffscope.refuse_command_names(found)


def find_sidecars(root: Path, paths: list[str], dirs: list[str]) -> tuple[list[Path], list[str]]:
    """The sidecars to check, and each named path that has none (an error, not a silent skip)."""
    if not paths:
        return sorted({s for d in dirs for s in search_sidecars(root / d)}), []
    found, missing = set(), []
    for raw in paths:
        path = Path(raw) if Path(raw).is_absolute() else root / raw
        side = path if path.name.endswith(".derivations.yml") else path.with_name(path.stem + ".derivations.yml")
        if side.exists():
            found.add(side)
        else:
            missing.append(raw)
    return sorted(found), missing


def report(results: list[Result], root: Path, fail: bool = True) -> tuple[int, int]:
    failures = expected = 0
    level = "error" if fail else "warning"
    for result in results:
        rel = result.path.relative_to(root) if result.path.is_relative_to(root) else result.path
        if result.expected:
            expected += 1
            print(f"known failure: {rel}:{result.line}: {result.message}")
        else:
            failures += 1
            print(f"::{level} file={diffscope.escape_property(rel)},line={result.line}::{result.message}")
    return failures, expected


def env_flag(name: str, default: bool) -> bool:
    value = os.environ.get(name, "").strip().lower()
    if not value:
        return default
    if value not in ("true", "false"):
        print(f"::warning::{name}={value!r} is neither true nor false; using {str(default).lower()}")
        return default
    return value == "true"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("paths", nargs="*", help="sidecars or subfiles; default: every sidecar under --dirs")
    parser.add_argument("--root", default=os.environ.get("CDV_ROOT", "."), help="repository root (default: .)")
    parser.add_argument(
        "--dirs", default=os.environ.get("CDV_DIRS", "."),
        help="space-separated directories, relative to the root, searched for sidecars (default: .)",
    )
    parser.add_argument(
        "--notation", default=os.environ.get("CDV_NOTATION", ""),
        help="space-separated YAML files of notation and rules, relative to the root, merged over the bundled ones",
    )
    parser.add_argument("--no-fail", dest="fail", action="store_false", default=env_flag("CDV_FAIL", True),
                        help="report failures as warnings and exit 0")
    args = parser.parse_args(argv)
    root = Path(args.root).resolve()
    extra = [root / n for n in args.notation.split()]
    absent = [str(p) for p in extra if not p.is_file()]
    if absent:
        print(f"::error::check-derivations: no notation file {', '.join(absent)}")
        return 2
    shared = load_shared(extra)
    sidecars, missing = find_sidecars(root, args.paths, args.dirs.split() or ["."])
    if missing:
        print(f"::error::check-derivations: no sidecar for {', '.join(missing)}")
        return 2
    if not sidecars:
        print("::notice::check-derivations: no *.derivations.yml sidecar found, so no derivation was checked")
    results, steps = [], 0
    for sidecar in sidecars:
        try:
            found, count = check_sidecar(sidecar, shared)
        except Exception as exc:  # a malformed sidecar, or SymPy failing on it, is reported, never a crash
            found, count = [Result(sidecar, 1, f"malformed sidecar, or one SymPy cannot check: {exc!r}")], 0
        results += found
        steps += count
    failures, expected = report(results, root, args.fail)
    print(f"check_derivations: {steps} steps in {len(sidecars)} sidecars; {failures} failed, {expected} known failures")
    return 1 if failures and args.fail else 0


if __name__ == "__main__":
    sys.exit(main())
