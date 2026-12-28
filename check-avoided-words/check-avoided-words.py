#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag words and phrases that a style source advises against, in prose.

The first three rules each have a source that was read (psw#418),
and the rest are psw's own (psw#427, psw#442) or a lab reviewer's (gha#1402,
gha#1568):

- **position words**: ``above`` or ``below`` used for a place in the
  document, such as "the table above" or "as shown below". Refer to the
  result by its label instead. Source: Google developer documentation style
  guide, word list, entries "above" and "below" ("Don't use to refer to a
  position in a document"). When the noun names code ("the code below",
  "the chunk above"), the message also says how to label the chunk as a
  Quarto listing and cite it with ``@lst-`` (lds#2847).
- **effort words**: ``just``, ``easy``, ``easily``. Source: the same word
  list ("just": "Avoid. Usually, just is a filler word that you can delete
  without affecting your meaning"; "easy, easily": "Try eliminating this
  word").
- **time-relative words**: ``currently``, ``recently``, ``nowadays``, ``at
  present``, ``at the moment``, ``these days``. Source: Google, "Timeless
  documentation" ("Words like now, new, and currently can render such
  documentation inaccurate, outdated, or unmeaningful"). ``now`` and ``new``
  are not flagged because "now" and the term "new observation" are common
  correct uses a regex cannot tell apart; review covers them. ``recently`` is
  psw's own extension, which the guide does not list.
- **generic placeholders**: a domain, codomain, range or sample space named
  by a bare capital letter ("domain A", "range B") or by "some" ("some
  domain"). Name the specific set, such as "the range of X". Source: psw's
  "be as specific as feasible" (psw#427). A regex cannot know whether a
  specific object exists, so a finding only asks the author to check; a
  deliberate abstract use takes the allow comment.

- **back-references to a "setup"**: "the setup of @exr-x", "the same setup
  as". Open the follow-up with "(Continuation of @exr-x.)", or name the
  specific data, variables, or model the part reuses (psw#442).
  A finding only asks the author to check; a deliberate use takes the allow
  comment.

- **vague attributions**: "some authors", "many people", "studies show", "it is
  well known", "experts agree". Name the source with a locator; if the claim has
  none, find one rather than dropping the claim (psw#503, gha#1555).

- **trailing parenthetical links**: a crossref such as "differentiable at $c$
  (@def-differentiable)" after a word, the same with a site prefix such as
  "(@mcs:def-x)", or a "([why](url))" link after a claim.
  Link the term itself, or make the whole claim the link text (gha#1402).
  A parenthetical that holds only a link, as in "gradient descent
  ([Gradient Descent](gd.qmd))", is flagged too (gha#2034).
  "(see @thm-x)" and "(see [the proof](url))" pass, since no word can carry
  that link, but "gradient descent (see [Gradient Descent](gd.qmd))" repeats
  the words before it, which can (gha#2036).
  A sentence that opens "By @thm-x, <claim>" (also @lem, @prp, @cor, with or
  without brackets) is flagged: link the claim's own words instead, as in "The
  difference is [zero only when ...](#thm-x)" (gha#1406). "By @def-x," passes.

- **denial-first sentences** (gha#1992): "The padding is not a convention, it
  is an identity", or "not a convention but an identity". psw's
  "Say what it is before what it is not" asks for the claim first. The second
  half may start the next line.

- **functions named without the word "function"** (gha#1988): "the sigmoid
  turns ..." or a link whose whole text is "softmax". psw's word-choice page
  asks for "the sigmoid function". "The logit of $p$", a value, passes, and so
  does "also called the sigmoid". Warn-only while in trial.

- **function names clipped to a noun** (gha#2693): "a minimizer of the loss",
  "the density is defined for". The names are loss, objective, cost, penalty,
  and density, which can also name a value ("the loss of one observation") or
  an everyday cost, so the rule reads the words around the noun and flags only
  what fits a function. psw's word-choice page asks for "the loss function".
  Warn-only while in trial.

- **definition crossrefs used as nouns**: "a", "an", "the", or a form of "be"
  right before `@def-x`, as in "which is @def-affine-map with ...", which
  renders "which is Definition 3 with ...". Name the term and link it.
  "as in @def-x" passes. Warn-only while the rule is new (Ezra, 2026-11-23).

- **"score" for a linear predictor**: "score" or "scores" on a line that
  also has `\eta`, "linear predictor", "log-odds", "logit", "sigmoid", or
  "logistic function". Write "log-odds" for a logistic regression and "linear
  predictor" for a GLM in general; the statistical score (the gradient of
  the log-likelihood) keeps its name, so "score function", "score equation",
  "score test", "Brier score", "z-score", "F1 score", "component score" and a
  link whose text is "score" or whose line holds `#def-score` pass (Ezra,
  2026-11-07; gha#1568).

- **unconditional optional steps**: a sentence that opens "In another
  language", "In other languages" or "Optionally,", or a bare "(optional)".
  Put the condition first, as "If you use a language other than R, ...",
  and say what a reader who skips the step loses (psw#490, psw#493).
  "Otherwise," is not flagged: in the notes repos it opens the second case
  of a proof (5 of 5 whole-tree hits in mds, 2026-11-11). Warn-only while
  the rule is new.

- **Gaussian, not normal**: "normal distribution", "standard normal",
  "multivariate normal", "bivariate normal", "normally distributed" and
  "normal random variable" and "normal random vector". Not "normal equations", normal vectors or normal
  subgroups. Warn-only while the rule is new (psw#510, gha#1570).

- **"denote", not "write", for notation**: "write $X$ for", "writes $X$ for",
  "writing $X$ for" (and "... to mean", "to denote", "to stand for"), and
  "is written $X$" or "are written as $X$". Name notation with "let $X$
  denote ..." or "$X$ denotes ..."; "write" names a physical act (Ezra,
  2026-11-16; psw#671). "Write the sum as $...$" (express) and "write
  `\predval`" (typing a macro, in a code span) pass. Fails by default, like
  the other rules: only added lines are read, so legacy uses do not trip it.

- **a dataset called random**: "a random dataset", "random training sets", or
  "a random sample" at the end of its phrase, with no source on the line. Say
  what it is randomly sampled from: a population or a data-generating process
  (psw's `say-where-the-randomness-comes-from`; gha#2678). "A random sample
  of 100 patients", "a random sample from the population", "let $X_1$ and
  $X_2$ be a random sample", and a line that
  says "drawn from" or "sampled from" pass. Warn-only while in trial.

- **"hypothesis" for a model**: "hypothesis class", "hypothesis space",
  "hypothesis set", "hypothesis function", or "model hypothesis". The notes
  keep "hypothesis" for a statistical hypothesis, and call the set of models a
  learner chooses from the prediction function family (psw's "Give a technical
  word one meaning"; gha#1138). A line that gives the phrase as another name
  ("also called") passes. Warn-only while in trial.

- **British spellings**: "colour", "behaviour", "normalise", "analyse",
  "centre", "modelling", "labelled" and the rest of an explicit list. The
  notes use American spelling (Ezra, 2026-11-17; gha#2095). Quoted and
  italic text (quotations and cited titles), link targets, URLs,
  crossrefs and citation keys, ids and attribute blocks, inline math and
  blockquote lines are skipped, besides the code the engine masks, so
  ``colour =`` in R and a British book title pass.

- **bare "intercept"**: "intercept" or "intercepts" with nothing saying
  which concept it names. The intercept of a function $f$ is the value
  $f(0)$; the intercept term of an expression is its constant term, such as
  $\beta_0$ in $\beta_0 + \beta_1 x$. The two differ whenever another term
  is nonzero at zero input, as in a model with a centered predictor, so the
  notes always say which one they mean (Ezra, 2026-11-22; psw#701).
  "intercept term(s)", "intercept(s) of", "y-intercept", "x intercept", a
  link to ``#def-intercept`` or ``#def-intercept-term``, a hyphenated
  compound or id ("intercept-only", ``@exr-rss-deriv-intercept``), code,
  math, quotes, italics and blockquote lines pass. Warn-only while the rule
  is new; where annotation-gate runs, the warning still fails the PR.

- **add-and-subtract steps**: "add and subtract", "adding and subtracting",
  "subtract and add", and "adding zero in the form", in prose or in a
  derivation's justification. A term added and subtracted to turn one side
  into the other comes out of nowhere; start from the other side and simplify
  toward this one instead (psw's "Start from the side that simplifies"; Ezra,
  2026-12-02). gha's ``check-derivations`` catches the step itself, under any
  name, in the displays a sidecar names; this rule covers every other page.
  Arithmetic that really adds and subtracts, such as "add and subtract
  fractions", takes the allow comment. Warn-only while the rule is new.

What is flagged is deliberately narrow. ``above`` and ``below`` are flagged
only in the position senses (after a document noun, after "as shown/noted/..."
or at the end of a clause); "above the threshold" passes. ``just`` is not
flagged before ``before``, ``after``, ``as``, ``like``, ``then``, ``enough``,
``in time``, ``once`` or ``now``.

The diff model, Markdown masking (code fences and spans, HTML comments, front
matter), the ``<!-- check-avoided-words: allow -->`` comment, skip-not-fall-back
come from ``check-write-idiom``, whose engine this script reuses; only the
rules below, the failing default and the ``CAW_`` env prefix are its own.
It reports at most one finding per rule per line.

Configuration (environment variables, set by the composite action):
  CAW_BASE_REF, CAW_GLOBS, CAW_PATHS_IGNORE, CAW_FAIL, CAW_WHOLE_TREE
as for ``check-write-idiom`` (see its docstring).
"""

import importlib.util
import re
import sys
from pathlib import Path
from typing import List, NamedTuple, Set, Tuple

_ENGINE_PATH = Path(__file__).resolve().parent.parent / "check-write-idiom" / "check-write-idiom.py"
_spec = importlib.util.spec_from_file_location("check_write_idiom_engine", _ENGINE_PATH)
assert _spec is not None and _spec.loader is not None
engine = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(engine)

DEFAULT_GLOBS = engine.DEFAULT_GLOBS
_DEFAULT_FAIL = True
ALLOW_RE = re.compile(r"<!--\s*check-avoided-words:\s*allow(?:\s*:.*?)?\s*-->")

POSITION_NOUNS = (
    "equation|formula|figure|table|result|theorem|lemma|corollary|definition|"
    "example|exercise|section|derivation|code|text|list|plot|chart|"
    "expression|model|step|line|paragraph|argument|proof|solution|passage|"
    "display|inequality|identity|chunk|output|remark|proposition"
)
ASAS = (
    "shown|noted|stated|discussed|described|seen|mentioned|derived|defined|"
    "proved|explained|computed|given|illustrated|see"
)
POSITION_RE = re.compile(
    r"(?i)\b(?:the|this|that|these|those)\s+(?:\w+\s+)?(?:" + POSITION_NOUNS
    + r")s?\s+(above|below)\b"
    r"|\b(?:" + ASAS + r")\s+(above|below)\b"
    r"|,\s*(above|below)\s*[.,;:)]"
)
EFFORT_RE = re.compile(
    r"(?i)\b(?:just(?!\s+(?:before|after|as|like|then|enough|in\s+time|once|"
    r"now)\b)|easy|easily)\b"
)
TIME_RE = re.compile(
    r"(?i)\b(?:currently|recently|nowadays|at\s+present|at\s+the\s+moment|"
    r"these\s+days)\b"
)
GENERIC_RE = re.compile(
    r"\b(?:(?i:domain|codomain|range|sample\s+space)\s+[A-Z]\b(?![\w$\\(])"
    r"|(?i:some\s+(?:domain|codomain|range|sample\s+space)\b))"
)
BACKREF_RE = re.compile(
    r"(?i)\b(?:(?:the|this)\s+(?:same\s+)?set-?up\s+(?:of|from|in)\b"
    r"|(?:same|identical)\s+set-?up\s+as\b)"
)
GAUSSIAN_RE = re.compile(
    r"(?i)\b(?:normal\s+(?:distribution|random\s+(?:variable|vector))s?\b"
    r"|(?:standard|multivariate|bivariate)\s+normal\b"
    r"(?!\s+(?:equations?|vectors?|subgroups?|forms?)\b)"
    r"|normally\s+distributed\b)"
)
# A sentence start: the line start (after any blockquote or list marker), or
# terminal punctuation and its closers followed by whitespace.
_SENTENCE_START = r"(?:^[\s>]*(?:(?:[-*+]|\d+[.)])\s+)?|[.!?][\"')*_\]]*\s+)"
OPTIONAL_RE = re.compile(
    r"(?:" + _SENTENCE_START
    + r"(?=In\s|Optionally)|(?=\((?i:optional)\)))"
    r"(?P<phrase>In\s+(?:another|other)\s+languages?\b|Optionally,"
    r"|\((?i:optional)\))"
)
THING_RE = re.compile(r"(?i)\bthings?\b")
VAGUE_RE = re.compile(
    r"(?i)\b(?:(?:some|many|several)\s+(?:\w+\s+)?(?:authors|researchers|"
    r"experts|statisticians|scientists|scholars|textbooks)\b"
    r"|(?<!how\s)(?:some|many|several)\s+people\s+(?:call|say|think|argue|"
    r"believe|claim|prefer|define|write|refer|describe|consider|use|find)\b"
    r"|studies\s+(?:have\s+)?(?:show|shown|suggest|found)\b"
    r"|research\s+(?:shows|suggests)\b"
    r"|it\s+is\s+well[\s-]known\b"
    r"|experts\s+agree\b)"
)
# A crossref to another site carries the site before the label, "@mcs:def-x"
# (gha#3071).
_SITE = r"(?:[A-Za-z][\w-]*:)?"
PARENREF_RE = re.compile(
    r"(?i)[^\s(]\s+\(@" + _SITE + r"(?:def|thm|lem|prp|cor)-[\w-]+\)"
    r"|\(\[(?:why|proof|here|details?)\]\([^)\s]+\)\)"
    r"|[^\s(]\s+\(\[[^\]]+\]\([^)\s]+\)\)"
    # A fronted "By @thm-x, <claim>" at a sentence start: the claim's own words
    # can carry the link instead (gha#1406). A definition ("By @def-x,") names
    # the definition as a whole and passes.
    r"|(?:^[\s>*-]*|[.!?]\s+)by\s+\[?@" + _SITE + r"(?:thm|lem|prp|cor)-[\w-]+\]?\s*,"
    # "gradient descent (see [Gradient Descent](gd.qmd))": the link repeats the
    # words before it, up to a plural (gha#2036).
    r"|(?<![\w'-])(?P<named>[\w'-]+(?: [\w'-]+){0,5}?)s?[*_]{0,3},?"
    r"\s+\(see(?: also)?\s+\[(?:an? |the )?(?P=named)s?\]\([^)\s]+\)(?:\{[^}]*\})?\)"
)
# A definition crossref used as a noun phrase, "an @def-x" or "which is
# @def-x with b = 0": it renders "which is Definition 3 with b = 0", where the
# term itself, linked, says what the thing is (Ezra, 2026-11-23). "as in
# @def-x" and "by @def-x" name the definition as a whole and pass.
NOUNREF_RE = re.compile(
    r"(?i)(?<![\w-])(?P<phrase>(?:an?|the|is|are|was|were|be)\s+@" + _SITE + r"def-[\w-]+)"
)
_LP_CONTEXT = (
    r"(?:\\eta\b|\u03b7|linear\s+predictors?|log-?odds|\blogits?\b|sigmoid|"
    r"logistic\s+function)"
)
_LP_SCORE = (
    r"(?<![\[\w-])(?<!brier )(?<!component )(?<!f1 )(?P<phrase>scores?)\b"
    r"(?!\s*\]|\s+(?:function|equation|test|vector|matrix))"
)
LINPRED_SCORE_RE = re.compile(
    r"(?i)^(?!.*#def-score)(?=.*" + _LP_CONTEXT + r").*?" + _LP_SCORE
)
# "write" as the verb that names notation (Ezra, 2026-11-16; psw#671): a math
# span right after write/writes/writing and then "for" (or "to mean/denote/
# stand for"), "write the following for it:" before a display (gha#2425), or a
# passive "is/are/be/been written (as) $". The math span may
# not hold a dollar sign, so the match never spans two spans.
NOTATION_WRITE_RE = re.compile(
    r"(?<![\w-])(?P<phrase>(?i:writ(?:e|es|ing))\s+\$[^$]+\$\s+"
    r"(?:for|to\s+(?:mean|denote|stand\s+for))\b"
    r"|(?i:writ(?:e|es|ing))\s+the\s+following\s+for\s+(?:it|them|this|that)(?=\s*:\s*$)"
    r"|(?:is|are|be|been)\s+written\s+(?:as\s+)?\$)"
)
# British spellings (gha#2095): the word list lives in check-common/spelling.py,
# which diffscope also uses to treat a spelling-only change as unchanged. The
# engine above has put check-common on sys.path.
from spelling import BRITISH_RE  # noqa: E402

# Spans that keep their own spelling: quoted text and cited titles (quotes,
# italics), link targets and bare URLs, crossrefs and citation keys, ids and
# attribute blocks, and inline math.
_BRITISH_MASK_RE = re.compile(
    '"[^"]*"|\u201c[^\u201d]*\u201d|\u2018[^\u2019]*\u2019'
    r"|(?<![\w*])\*(?=\S)(?!\*)[^*]+\*(?!\*)|(?<![\w_])_(?!_)[^_]+_(?!\w)"
    r"|\]\([^)]*\)|https?://\S+|@[\w:.\-]+|#[\w\-]+|\{[^}]*\}|\$[^$]*\$"
)


def _mask_british(masked: str) -> str:
    """Blank what a British spelling may appear in legitimately."""
    if masked.lstrip().startswith(">"):
        return ""
    return _BRITISH_MASK_RE.sub(lambda m: " " * len(m.group(0)), masked)


# A bare "intercept" (Ezra, 2026-11-22): the word with no qualifier saying
# whether it means the intercept of a function, f(0), or the intercept term of
# an expression. A hyphen, id or path character on either side marks a
# compound ("y-intercept", "intercept-only") or an id, so those pass.
INTERCEPT_RE = re.compile(
    r"(?i)(?<![\w\-#@/.])(?<!\b[xy] )(?P<phrase>intercepts?)(?![\w\-])"
    r"(?!\s+(?:terms?|of)\b)"
)
# A link whose target is either definition already says which concept it is.
_INTERCEPT_LINK_RE = re.compile(r"\[[^\]]*\]\([^)]*(?:#|@(?:[A-Za-z][\w-]*:)?)def-intercept(?:-term)?\)")


def _mask_intercept(masked: str) -> str:
    """Blank links to the intercept definitions, then what british blanks."""
    masked = _INTERCEPT_LINK_RE.sub(lambda m: " " * len(m.group(0)), masked)
    return _mask_british(masked)


# A derivation step that adds and subtracts a term (Ezra, 2026-12-02): the
# words that name it, in any order and tense, and "adding zero in the form".
_ADD = r"add(?:s|ed|ing)?"
_SUB = r"subtract(?:s|ed|ing)?"
ADD_SUBTRACT_RE = re.compile(
    r"(?i)\b(?P<phrase>" + _ADD + r"\s+and\s+(?:then\s+)?" + _SUB
    + r"|" + _SUB + r"\s+and\s+(?:then\s+)?" + _ADD
    + r"|" + _ADD + r"\s+zero\s+in\s+the\s+form)\b"
)


# A denial and then the claim it makes way for (gha#1992), read from the start
# of its sentence. A word such as "when" or "because" before the denial makes
# it a condition ("When the matrix is not invertible, it is singular"), so that
# sentence passes. In the "but" form both halves open with an article, so
# "is not tight, but it needs no independence", which states two facts, passes.
_CONDITION = (r"(?:when|whenever|if|because|since|as|although|though|while|unless|until|once"
              r"|where|wherever|whether|that|which|who|whose|for)\b")
DENIAL_RE = re.compile(
    r"(?i)(?:^|(?<=[.!?;:]\s))[\s>*+-]*(?P<phrase>"
    r"(?:(?!\b" + _CONDITION + r")[^.!?;:]){0,120}?\b(?:is|are|was|were) not\s(?:"
    r"[^,;:.!?]{1,70}[,;]\s(?:it|they|this|that|he|she)\s(?:is|are|was|were)\b"
    r"|an?\s[^,;:.!?]{1,70},?\sbut\san?\s)"
    r"|not an?\s[^,;:.!?]{1,70},?\sbut\san?\s)"
)
# A line that opens a block, so the line before it does not run into it.
BLOCK_START_RE = re.compile(r"^\s*(?:#|\||:::|[-*+]\s|\d+[.)]\s)")
_LINK_RE = re.compile(r"\[([^\[\]]*)\]\([^()\s]*\)(?:\{[^}]*\})?")
_MATH_RE = re.compile(r"\$[^$]+\$")
# A named function with no noun after it (gha#1988): "the sigmoid is", or a
# link whose text is only the name. What follows must end the noun phrase, so
# "the softmax output" and "the logit of $p$" pass.
_FUNCTION_NAME = r"(?:expit|logit|logistic|sigmoid|softmax|softplus|tanh|relu|probit|gelu|signum)"
FUNCNAME_RE = re.compile(
    r"(?i)(?<!called )(?<!called the )"
    r"(?P<phrase>\bthe [*_]{0,2}" + _FUNCTION_NAME + r"[*_]{0,2}(?![\w-])"
    r"|\[(?:the )?" + _FUNCTION_NAME + r"\](?:\([^)\s]*\)(?:\{[^}]*\})?|\{[^}]*\}))"
    r"(?!\s*(?:,|and\b|or\b)[^.;:]{1,60}\bfunctions\b)"
    r"(?=\s*(?:$|[.,;:)]|(?:is|are|was|turns?|maps?|gives?|takes?|has|sends?|returns?"
    r"|squashes|approaches|and|or|at|to|that|which|whose|in|on|with|as|by|for)\b))"
)

# The same rule for a name that is also an everyday noun or a value (gha#2693):
# "the loss of 0.3" and "the cost of each mistake" are right as they are. So
# the noun counts only beside words that fit the function and not one value:
# "minimizer of the loss", "the cost is convex", "the penalty has contours".
_THE_NOUN = (
    r"the [*_]{0,2}(?:loss|objective|cost|penalty|density)[*_]{0,2}"
    # Not "the density or mass function", which is the full name of each.
    r"(?!(?:,| and| or)(?: (?!(?:the|an?|of|is)\b)[\w-]+,?){1,4} functions?\b)"
)
# What a function has and a number does not. "Minimum" and "maximum" are left
# out: "the loss has reached its minimum" is about a value.
_FUNCTION_PART = (
    r"(?:gradients?|(?:partial )?derivatives?|Hessians?|minimizers?|maximizers?"
    r"|contours?|level sets?|graph|domain|convexity|curvature|kernel|integral)"
)
_FUNCTION_TRAIT = (
    # "Is a quadratic", since "the cost is quadratic" can be a computing cost.
    r"(?:(?:non-?)?convex|concave|differentiable|continuous(?! variable)|smooth|unimodal"
    r"|paraboloid|a quadratic"
    # Not "the penalty is defined for each day late".
    r"|defined (?:everywhere|(?:for|on|at|over) (?:(?:all|every|any) )?"
    r"(?:M|real|positive|negative|nonnegative)))"
)
CLIPPED_RE = re.compile(
    r"(?i)(?<![\"\u201c\w])(?P<phrase>"
    r"(?:" + _FUNCTION_PART + r" of|differentiat(?:es?|ed|ing)"
    r"|integrat(?:es?|ed|ing)(?= the [*_]{0,2}density)"
    # Not "the definition of the penalty for late work".
    r"|(?:definitions? of|links? to)(?! " + _THE_NOUN + r" for\b)) " + _THE_NOUN +
    # Not "the loss function", "the penalty term", or "the loss of one row".
    r"(?=\s*(?:$|[.,;:)]|M\b|of @|(?:is|are|was|has|and|or|at|to|that|which"
    r"|with|as|by|for|in|on|over|alone|itself|vanishes|equals)\b))"
    r"|" + _THE_NOUN + r"(?: M)? (?:"
    r"(?:is|was|stays|remains) (?:(?:not|also|always|therefore|thus|then|twice"
    r"|both|strictly|strongly|a|an) )*" + _FUNCTION_TRAIT +
    r"|has (?:[\w-]+ ){0,3}" + _FUNCTION_PART + r")\b)"
)
# A dataset called random with no source (gha#2678). What follows must end the
# noun phrase, so "random data point" and "a random sample of 100 patients"
# pass. So does a line that ends right after it, since the notes break lines
# at phrases and "from the population" may open the next one.
# Of each clause, only the first verb is tried against "from": trying each one
# made the time grow with the square of the line (gha#3050). The lookahead that
# captures `verb`, then matches it, is an atomic group that Python 3.9 can read,
# since a lookahead is never entered twice. The CSE cluster runs 3.9.
RANDOM_DATA_RE = re.compile(
    r"(?i)^(?!(?:[^.;]*[.;])*?"
    r"(?=(?P<verb>[^.;]*?\b(?:sampled|drawn|draws?|taken|selected|chosen)\b))(?P=verb)"
    r"[^.;]*\bfrom\b)"
    r"(?:.*?[^\w-])??(?<!\bbe a )(?P<phrase>random (?:(?:training |test |validation )?(?:data ?)?sets?|data"
    r"|samples?))(?![\w-])(?=\s*(?:[.,;:)]|(?:is|are|was|were|has|have|and|or|that|which"
    r"|with|to|by|on|gives?|varies|vary)\b))(?![^.;]{0,80}\bfrom\b)"
)
# "Hypothesis" in its machine-learning sense (gha#1138). An alias passes when its
# own line says that it is one. "The null hypothesis sets the mean to 0" and "the
# hypothesis functions as a default" use a verb, so those pass.
ML_HYPOTHESIS_RE = re.compile(
    r"(?i)^(?!.*\b(?:called|known as|named|termed)\b).*?"
    r"(?<!\bnull )(?<!\balternative )(?<!\bresearch )(?<!\bstatistical )"
    r"(?P<phrase>\b(?:hypothesis (?:class(?:es)?|spaces?|sets?|functions?|famil(?:y|ies))|model hypothes[ie]s)\b)"
    r"(?!(?<=set|ets|ons)\s+(?:the|an?|as|up|out|its|our|this|that|no)\b)"
)
# A quoted phrase is about the words, so "the cost is convex" in quotes passes.
_QUOTED_RE = re.compile(r"[\"\u201c][^\"\u201c\u201d]{1,200}[\"\u201d]")


def _mask_counterexample(masked: str) -> str:
    """Blank a line that a cross mark shows as a counterexample."""
    return "" if "\u274c" in masked else masked


def _plain_sentence(masked: str) -> str:
    """The line with each link read as its text and each formula as one word."""
    return _MATH_RE.sub("M", _LINK_RE.sub(r"\1", _mask_counterexample(masked)))


def _mask_quoted(masked: str) -> str:
    """The plain sentence with each quoted phrase read as one word."""
    return _QUOTED_RE.sub("Q", _plain_sentence(masked))


# Rules that fail the run whatever CAW_FAIL says (gha#1402: Ezra asked for a
# failing check; since gha#1473 every rule fails by default).
ALWAYS_FAIL = frozenset({"parenref", "thing", "vague"})
# Rules in their trial period: a finding is a warning and never fails the run
# (gha#1570: warn-only first; promote after several PRs with no false positive).
WARN_ONLY = frozenset({"gaussian", "optional", "intercept", "nounref", "add-subtract", "funcname", "clipped",
                       "random-data", "ml-hypothesis"})
RULES = (
    ("position", POSITION_RE,
     'Refer to a place in the document by its label, not "above" or "below"; '
     "the same source renders in several formats (psw#418; Google style guide, "
     'word list, entries "above" and "below").'),
    ("effort", EFFORT_RE,
     'Delete "just", "easy" and "easily" unless they carry meaning; they '
     "judge difficulty or add nothing (psw#418; Google style guide, word list)."),
    ("time", TIME_RE,
     "Give a date or a version instead of a time-relative word; it goes stale "
     "(psw#418; Google style guide, Timeless documentation)."),
    ("generic", GENERIC_RE,
     'Name the specific set, such as "the range of X", instead of a '
     "generic placeholder; be as specific as feasible (psw#427)."),
    ("backref", BACKREF_RE,
     'Instead of "the setup of ...", open a follow-up exercise with '
     '"(Continuation of @exr-x.)", or name the data, variables, or model it '
     "reuses (psw#442)."),
    ("thing", THING_RE,
     'Name the object, quantity, step or idea instead of "thing" or "things" '
     '(psw word-choice.qmd, "Say which thing"; Ezra, 2026-11-04; gha#1454). '
     "A deliberate use takes the check-avoided-words allow comment."),
    ("vague", VAGUE_RE,
     "Name the author, book or paper that makes the claim, with a locator, "
     'instead of "some authors", "studies show" and the like. If the claim has '
     "no source, go and find one; do not drop or hedge the claim (psw#503; "
     "Ezra, 2026-11-06; gha#1555). A deliberate use takes the "
     "check-avoided-words allow comment."),
    ("linpred", LINPRED_SCORE_RE,
     'Write "log-odds" for a logistic regression and "linear predictor" for '
     'a GLM in general, not "score"; "score" names the gradient of the '
     "log-likelihood (Ezra, 2026-11-07; gha#1568). A deliberate use takes the "
     "check-avoided-words allow comment."),
    ("gaussian", GAUSSIAN_RE,
     'Write "Gaussian", not "normal", for the distribution; "normal" also '
     "means perpendicular and usual (psw#510; gha#1570). A deliberate use, "
     "such as quoting the old term, takes the check-avoided-words allow "
     "comment."),
    ("optional", OPTIONAL_RE,
     "Phrase an optional step as a condition: state who it applies to first, "
     'as "If you use a language other than R, ...", and say what a reader '
     "who skips it loses or does instead (psw#490, psw#493). A deliberate "
     "use takes the check-avoided-words allow comment."),
    ("notation-write", NOTATION_WRITE_RE,
     'Name notation with "denote", as in "let $L$ denote the number" or '
     '"$L$ denotes the number", not "write $L$ for the number"; "write" names '
     "a physical act (Ezra, 2026-11-16; psw#671). A deliberate use takes the "
     "check-avoided-words allow comment."),
    ("british", BRITISH_RE,
     "Use American spelling, as the notes do: color, behavior, normalize, "
     "analyze, center, modeling, labeled (Ezra, 2026-11-17; gha#2095). Quoted "
     "text, italic titles, code, links and math are skipped; any other "
     "deliberate use takes the check-avoided-words allow comment."),
    ("intercept", INTERCEPT_RE,
     'Say which intercept: "the intercept term" (or "the intercept term '
     '$\\beta_0$") for the constant term of an expression, and "the intercept '
     'of $f$", "$f(0)$", or "the y-intercept" for the value of a function at '
     "zero; they differ whenever another term is nonzero at zero input "
     "(Ezra, 2026-11-22; psw#701). A deliberate use takes the "
     "check-avoided-words allow comment."),
    ("add-subtract", ADD_SUBTRACT_RE,
     "Do not add and subtract a term to turn one side of a derivation into "
     "the other: the term comes out of nowhere. Start from the other side and "
     "simplify toward this one, or solve a definition for the term you want "
     '(psw, "Start from the side that simplifies"; Ezra, 2026-12-02). '
     "Arithmetic that really adds and subtracts, such as adding and "
     "subtracting fractions, takes the check-avoided-words allow comment."),
    ("denial", DENIAL_RE,
     "Say what the subject is before what it is not: state the claim, then the "
     'contrast if a reader needs it, as in "the padding is an identity" (psw, '
     '"Say what it is before what it is not"; gha#1992). A deliberate use takes '
     "the check-avoided-words allow comment."),
    ("funcname", FUNCNAME_RE,
     'Add the word "function", as in "the sigmoid function", when the sentence '
     'is about the function; "the logit of $p$" names a value and passes (psw, '
     "\"Name a function with the word 'function'\"; gha#1988). A deliberate use "
     "takes the check-avoided-words allow comment."),
    ("clipped", CLIPPED_RE,
     'Name the function in full, as in "the loss function" or "the density '
     'function", when the sentence is about the function and not its value at '
     'one input (psw, "Write the full phrase"; gha#2693). A line that names a '
     "value takes the check-avoided-words allow comment."),
    ("random-data", RANDOM_DATA_RE,
     'Say where the randomness comes from, as in "a training set randomly '
     'sampled from the population" (psw, "Say where the randomness comes '
     'from"; gha#2678). A line whose source is stated nearby takes the '
     "check-avoided-words allow comment."),
    ("ml-hypothesis", ML_HYPOTHESIS_RE,
     'Keep "hypothesis" for a statistical hypothesis: write "the prediction '
     'function family" for the set of models a learner chooses from, and "the '
     'prediction function" for one of them (psw, "Give a technical word one '
     'meaning"; gha#1138). A deliberate use takes the check-avoided-words '
     "allow comment."),
    ("parenref", PARENREF_RE,
     "Link the term, or make the whole claim the link text, instead of a "
     'trailing "(@def-x)" crossref, a "([why](url))" link, a '
     '"(see [term](url))" that repeats the term, or a fronted "By @thm-x," '
     'that the claim follows '
     "(Ezra, 2026-11-02; gha#1402). A deliberate use takes the "
     "check-avoided-words allow comment."),
    ("nounref", NOUNREF_RE,
     'Name the defined term and link it, as "which is an [affine map](#def-x) '
     'with ...", instead of using a crossref as a noun ("which is @def-x", '
     '"an @def-x"), which renders as "which is Definition 3" (Ezra, '
     '2026-11-23). "as in @def-x" passes. A deliberate use takes the '
     "check-avoided-words allow comment."),
)


# Rule-specific masking applied before a rule's pattern runs.
_PREMASK = {"british": _mask_british, "intercept": _mask_intercept,
            "denial": _plain_sentence, "funcname": _mask_counterexample,
            "clipped": _mask_quoted, "random-data": _mask_quoted,
            "ml-hypothesis": _mask_quoted}


class Finding(NamedTuple):
    line: int
    rule: str
    phrase: str


def _find(masked: str) -> List[Tuple[str, str]]:
    """``(rule, phrase)`` for the first match of each rule on a masked line."""
    out = []
    for rule, pattern, _message in RULES:
        hit = pattern.search(_PREMASK.get(rule, str)(masked))
        if hit:
            phrase = hit.group("phrase") if "phrase" in pattern.groupindex else hit.group(0)
            out.append((rule, phrase.strip()))
    return out


# Rules that a counterexample may break on purpose.
_COUNTEREXAMPLE_RULES = frozenset({"denial", "funcname", "clipped", "random-data"})
_COUNTEREXAMPLE_START_RE = re.compile(r"^[\s>]*(?:[-*+]\s+)?\u274c")
_QUOTE_PREFIX_RE = re.compile(r"^[\s>]*")


def _counterexample_lines(lines: List[str]) -> Set[int]:
    """Line numbers of each paragraph that a cross mark opens.

    The notes put one sentence on each line, so a counterexample can run past
    the line that holds its mark.
    """
    inside, numbers = False, set()
    for number, line in enumerate(lines, 1):
        text = _QUOTE_PREFIX_RE.sub("", line)
        if _COUNTEREXAMPLE_START_RE.match(line):
            inside = True
        elif not text.strip() or text.startswith(("\u2705", "```", "~~~")) or BLOCK_START_RE.match(text):
            inside = False
        if inside:
            numbers.add(number)
    return numbers


def scan_file(lines: List[str]) -> Tuple[List[Finding], int]:
    """``([Finding, ...], lines examined)`` for a Markdown-family file."""
    hits, examined = engine.scan_markdown(lines, _find, ALLOW_RE)
    found = [Finding(number, rule, phrase) for number, (rule, phrase) in hits]
    # A denial whose claim starts the next line, since the notes break lines at
    # clauses. It is reported on the line that makes the claim.
    kept = dict(engine.scan_markdown(lines, lambda masked: [_plain_sentence(masked)], ALLOW_RE)[0])
    for number, line in kept.items():
        before = kept.get(number - 1, "")
        if not before.strip() or not line.strip() or before.lstrip().startswith(("#", "|", ":::")):
            continue
        if BLOCK_START_RE.match(line) or DENIAL_RE.search(before) or DENIAL_RE.search(line):
            continue
        hit = DENIAL_RE.search(f"{before.rstrip()} {line.lstrip()}")
        if hit:
            found.append(Finding(number, "denial", hit.group("phrase").strip()))
    shown = _counterexample_lines(lines)
    found = [f for f in found if f.line not in shown or f.rule not in _COUNTEREXAMPLE_RULES]
    return sorted(found), examined


# A position word whose noun names code gets a hint on how to label it
# (lds#2847): a chunk is labelled as a Quarto listing and cited with @lst-.
CODE_POSITION_RE = re.compile(r"(?i)\b(?:code|chunk|output)s?\b")
CODE_POSITION_HINT = (
    " For code, give the chunk `#| lst-label: lst-<name>` and `#| lst-cap:`, "
    "or wrap a language tabset in a `::: {#lst-<name>}` div with a caption, "
    "and cite it as @lst-<name>; a chunk that makes a figure is cited by its "
    "fig- label instead (lds#2847)."
)


def format_message(finding: Finding) -> str:
    message = {rule: text for rule, _pattern, text in RULES}[finding.rule]
    if finding.rule == "position" and CODE_POSITION_RE.search(finding.phrase):
        message += CODE_POSITION_HINT
    return f'"{finding.phrase}": {message}'


def main() -> int:
    return engine.main(
        scan=scan_file, prefix="CAW_", name="avoided-words",
        clean="No avoided word or trailing parenthetical link found.",
        summary="use a word a style source advises against.",
        format_finding=format_message,
        always_fail=ALWAYS_FAIL, default_fail=_DEFAULT_FAIL,
        warn_only=WARN_ONLY)


if __name__ == "__main__":
    sys.exit(main())
