# check-one-function-per-file: allow-multiple
r"""Find neighboring code chunks that belong together (gha#1253).

Two chunks are neighbors when only blank lines and HTML comments separate
them.  Morrison-Lab/psw's rule "Keep each step's code in one chunk, and put
parallel chunks in a language tabset" gives two findings:

- **split**: both chunks are in one language, so readers see one step's code
  cut in two for no reason they can see;
- **untabbed**: the chunks are in two languages, outside a tabset, so readers
  see both languages at once.

Both chunks must hold code that is shown and that runs.  What is not reported:

- a second chunk with a label or an option of its own, which psw names as a
  reason to split;
- a first chunk with a cross-reference label, or any option other than its
  label, since that option would then cover the second chunk's code too;
- two languages where one chunk reads the other's objects (``r.x``,
  ``py$x``), which is one computation passed along, not two versions of it;
- two languages in one tab of a ``.panel-tabset``.

``find_pairs()`` reads the chunks that ``check-silent-chunks.py`` collects, so
both of its rules agree on what a chunk is and which chunks readers see.
"""

import re
from typing import Dict, Hashable, List, NamedTuple, Tuple

import diffscope  # check-silent-chunks.py puts check-common on the path

# A label that makes the chunk's output a numbered figure, table, or listing.
FLOAT_LABEL_RE = re.compile(r"^[\"']?(?:fig|tbl|lst)-")
# reticulate's names for the other language's objects.
READS_R_RE = re.compile(r"(?<![\w.\]\)])r(?:\.[A-Za-z_]|\[)")
READS_PYTHON_RE = re.compile(r"(?<![\w.$@])py\$|\breticulate::py\b")
# The code before a line's comment.  A quoted ``#`` opens no comment.
COMMENT_RE = re.compile(
    r"""^((?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|[^#"'])*)#.*""")
READS = {"python": READS_R_RE, "r": READS_PYTHON_RE}
LANGUAGE_NAMES = {"r": "R", "python": "Python", "julia": "Julia"}


class Chunk(NamedTuple):
    """An executable chunk, and what comes between it and the one before."""
    start: int
    end: int
    language: str
    options: Dict[str, str]  # the chunk's own options, header and ``#|`` lines
    body: List[Tuple[int, str]]
    shown: bool
    in_tabset: bool
    adjacent: bool  # only blank lines and comments since the last chunk
    allowed: bool


class Pair(NamedTuple):
    first: Chunk
    second: Chunk
    split: bool  # one language, rather than two


def has_code(chunk: Chunk) -> bool:
    """Whether the chunk holds a line that is neither blank nor an option."""
    return any(text.strip() and not text.lstrip().startswith("#|")
               for _, text in chunk.body)


def stands_alone(chunk: Chunk) -> bool:
    """Whether a chunk's options would wrongly cover code merged in after it."""
    return bool(FLOAT_LABEL_RE.match(chunk.options.get("label", ""))
                or chunk.options.keys() - {"label"})


def reads_the_other(chunk: Chunk) -> bool:
    """Whether a chunk's code uses an object of the other language.

    ``r.x`` or ``r[0]`` counts even when ``r`` is the page's own variable: telling it from
    reticulate's would take Python's scoping rules, and a wrong warning costs
    more than a miss.
    """
    pattern = READS.get(chunk.language)
    return pattern is not None and any(
        pattern.search(COMMENT_RE.sub(r"\1", text)) for _, text in chunk.body)


def find_pairs(chunks: List[Chunk]) -> List[Pair]:
    """Every pair of neighboring chunks that belongs in one chunk or one tabset."""
    found: List[Pair] = []
    for first, second in zip(chunks, chunks[1:]):
        if not second.adjacent or second.allowed:
            continue
        if not all(c.shown and has_code(c) for c in (first, second)):
            continue
        if first.language == second.language:
            if not second.options and not stands_alone(first):
                found.append(Pair(first, second, True))
        elif not second.in_tabset and not (
                reads_the_other(first) or reads_the_other(second)):
            found.append(Pair(first, second, False))
    return found


def pair_key(pair: Pair) -> Hashable:
    """What a pair says, wherever it stands, for ``diffscope.CarriedOver``."""
    return tuple((c.language, diffscope.block_text([text for _, text in c.body]))
                 for c in (pair.first, pair.second))


def format_pair(pair: Pair) -> str:
    """The annotation for one pair, reported at the second chunk."""
    first, second = (LANGUAGE_NAMES[c.language] for c in (pair.first, pair.second))
    if pair.split:
        return (f"This {second} chunk directly follows the {first} chunk on line "
                f"{pair.first.start}. Merge the two, put the text that needs the first "
                "chunk's output between them, or give the second chunk its own "
                "`#| label:` when it is a separate step.")
    return (f"This {second} chunk directly follows the {first} chunk on line "
            f"{pair.first.start}, outside a language tabset. Put the two versions of "
            "one computation in the tabs of a `.panel-tabset`, or put text between "
            "two different computations.")
