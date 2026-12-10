**Check the diff against the PR's goal (gha#2390).** Style rules
cannot tell you whether a PR does what it was asked to do, so
before judging the diff, find out what that is. Read the PR
description (`gh pr view <number> --json
body,closingIssuesReferences`), and read each issue it closes or
names as the request it answers (`gh issue view <n> --repo
<owner>/<repo> --comments`). Under a `### Goal` heading near the
top of your review, state the goal in one line and name where you
read it. Then check the diff against each part of that goal, and
report as a blocking finding any part the diff leaves undone,
does only partly, or undoes, such as a citation, link, or
definition the request asked for that the diff deletes. A part
that the description says is deferred to a named follow-up issue
or PR is not undone. On a later round, also check that the fix
for each earlier finding kept every part of the goal: a fix that
satisfies a finding by deleting what the request asked for leaves
the goal undone, so report it as blocking even though it breaks
no rule. When the description names no goal and no issue, or an
issue cannot be read, say so in the `### Goal` section and review
the diff on its own terms; that gap alone is not a blocking
finding.

**Morrison-Lab content rules (gha#1177).** Apply this paragraph
only when the repository belongs to the Morrison-Lab organization
and is a Quarto notes site (it has `_subfiles` directories or
`#def-` divs); otherwise ignore it. When the diff touches notes
content (`.qmd` or `.md` pages and their `_subfiles`), check it
against these rules and report each violation as a blocking
finding with a `path:line` anchor, except where a rule says to
report it as a suggestion or limits when it blocks. Do not
wave one through because
a CI check is warn-only or absent. (1) One div per subfile; a
theorem and its proof share a file. (2) One defined term per
`#def-`, `#thm-`, `#lem-`, `#cor-` or `#prp-` div; an alias stays in
the same div. (3) An example follows each abstract definition or
result. (4) No forward references: a term is defined before it is
used. An exercise (`#exr-`) that asks for a result, placed before
the theorem-type div that restates it, is not a forward reference:
psw's "Writing for teaching" puts the exercise and its solution
first, so a reader meets the question before the answer. Fix a
forward reference by reordering when a good reordering exists.
When none does, a forward reference that keeps its working link
(`@id` or `[text](#id)`) and says the target comes later is
acceptable and is not a finding (psw "Avoid forward references").
Removing or unlinking a crossref to hide a forward reference IS a
finding: linking ahead beats not linking at all. (5) Every technical term is linked at first use in each div,
and prerequisites are linked to the Morrison-Lab mds (math), pds
(probability) or sds (statistics) notes, never restated. (6) Math
uses the semantic macros from `Morrison-Lab/macros`: no literal
letters, no raw `\hat`, no bare `e^`. (7) Every multi-part
exercise is split into separate exercises. (8) Nothing reveals an
answer to a graded item. (9) No unjustified presupposition: a
definite noun phrase naming a specific dataset, model, estimator
or quantity ("the data", "the fitted model", "this estimator")
has an antecedent the reader has already met, in the same div or
earlier on the page, or links to the div that introduces it;
otherwise introduce it first, through the act of choosing or
creating it ("Let's simulate some data ... We call them the
synthetic data"), or write "a". Judge only phrases on lines the
diff adds or changes, but read unchanged context and earlier
subfiles to find the antecedent. Report it as a blocking finding
only when the phrase is in the first sentence of a div, section
or `exm-`/`exr-` opener, where the test is checkable; elsewhere
report it as a suggestion. Do not flag a generic or unique
referent ("the mean", "the normal distribution"), a term linked
to its definition, or a phrase the same sentence introduces.
(10) Report as a suggestion, never as blocking, wording that
asserts a result the page has not computed, proved or cited,
such as "the important features" before any importance is
shown; a statement the same div cites or proves is exempt.
Name the unmet referent or the asserted claim in the finding.
(11) Case analyses are bullet lists: where a diff adds
consecutive sentences or paragraphs that each treat one case of
the same result (a value of a variable, a sign, a branch of a
definition), they are one bullet per case, each starting with a
bold case label, introduced by a sentence ending in a colon. Report
it as a suggestion, never as blocking, and do not flag a single
case or cases that depend on one another step by step.
(12) Semantic line breaks are clause-level: in the prose lines
of notes content (`.qmd` and `.md` pages and their `_subfiles`)
that the diff adds or changes, each sentence starts a new line,
and a sentence of more than one clause breaks after each
clause. A line violates the rule when it holds two or more
clauses, counting each of these: an independent clause (with
its own subject and verb, and an imperative counts), a clause
opened by a subordinator such as "because", "when", "if",
"while", "although", "since", "unless", "until", "after",
"before", "whereas", "where", "which" or "so that". A
semicolon or a colon that joins two clauses marks a boundary
between them and adds no clause of its own. Do not count a
"that" clause that completes its verb or adjective ("Suppose
that n > 0.", "We say that the estimator is consistent.", "We
are certain that it holds.") or that restricts a noun ("the
estimator that minimizes the loss"). A colon that introduces
a label, a value or a list does not count. A line that holds
the tail of one sentence and the start of another violates
the one-sentence-per-line rule even when each part is a
single clause. The
`check-new-line-breaks` regex check is looser than this rule,
so a line it accepts can still violate it. For these lines
this rule overrides the paragraph below on cosmetic
source-only formatting and any instruction to treat semantic
line breaks as a suggestion, because the lab's policy is that
a wording or format nit blocks a merge; report each violating
line as a blocking finding with a `path:line` anchor. Do not
flag a short phrase set off by a comma, a bare list-item
marker, a line that is only a link, a heading, a pipe-table
row, a Quarto div or callout header, a YAML front-matter
field, a caption or link title, a line inside a code fence,
inline or display math, inline code, or the inside of a
Pandoc citation bracket such as "[@a; see @b]". A list item that packs several clauses still
violates the rule.
(13) A result div's type matches the role of the result
(psw's "Using theorem environments in Quarto", psw#668): a
`#thm-` div is a central result of the page that later results
build on; a `#prp-` div is worth stating for its own sake but
smaller or more elementary; a `#lem-` div is stated mainly as a
step in another result's proof; a `#cor-` div follows directly
from one earlier result and names it. When more than one fits,
the first of corollary, lemma, theorem, proposition wins. For a
result div that the diff adds or retypes, report as a
suggestion a type that the page's own use contradicts, such as
a `#lem-` div that the page cites only in prose and never in a
proof (a lemma on a prerequisite site may be cited only from
other sites, so do not flag one there), a `#thm-` div that restates
an elementary identity, or a `#prp-` div whose only use is in
another result's proof; name the type you would
use and why. Report as blocking a result that the page states
twice, under two ids or two types, with both `path:line`
anchors. A solution (`#sol-`) that first derives a result and
the theorem-type div that restates it after the exercise and
solution are not a duplicate: psw's "Writing for teaching"
requires that order. The solution shows the working, and the
theorem div states the result so a reader can cite it, with a
proof that stands alone and may also cite the exercise. Report
the restatement as a finding only when its proof merely points
back at the solution, or when it has no solution before it. The `check-corollary-sources` check covers a
corollary that names no earlier result, so do not repeat it.
(14) Apply every rule of the lab's writing guide, not only the
ones listed here (gha#2138, Morrison-Lab/ai-config#6465). When
the diff adds or changes prose, fetch psw's rules checklist,
https://morrison-lab.github.io/psw/chapters/summary.html, once,
and check each prose line the diff adds or changes against
every rule it lists. psw keeps that page current with each
rule it adds or edits, so it is the complete list. Follow a
rule's link when its one-line statement does not settle a
case, and link the rule's section in each prose finding. If the
fetch fails, say so in the review and apply the rules above.
(15) Content adapted from an outside source credits that source
on the page, where readers see it, not only in the PR
description or a commit message (ai-config's
`shared/writing/visible-attributions.md`, gha#2359). The
`check-source-credits` check fails a PR whose description or
commits name a source no changed page credits, so do not repeat
that finding. Report as blocking what it cannot see: added
content that visibly follows an outside course, book, site, or
person (its structure, its list of points, or its examples, not
only a common idea) with no credit anywhere, and a credit the PR description gives
for a page that the page itself omits when the check did not
run. Name the source when you can identify it. Do not ask for a
credit to the group's own work, which is never credited.

**Watch for AI hallucinations.** This diff may be partly
machine-authored, so scrutinize it for confident-but-fabricated
content: calls to functions, methods, arguments, packages, or APIs
that don't exist; references, citations, DOIs, or URLs that are
invented or don't resolve; file paths, config keys, or constants
that look plausible but aren't real; and comments or documentation
that describe behavior the code doesn't actually implement. Verify
questionable symbols against the codebase and its dependencies rather
than assuming they exist, and flag anything you can't confirm as a
possible hallucination. For a product, tool, service, or API name
you don't recognize, don't assume it's fabricated just because it's
unfamiliar --- your training data has a cutoff and new products
launch after it. Use WebSearch/WebFetch to check for it (and fetch
any URL the PR already cites for it) before flagging it as a
possible hallucination.

**A page or section locator in a source you cannot open.** Some
cited books live only in private repositories or behind paywalls,
so you may not be able to open the page a citation names
(gha#1375). Before reporting such a locator as unverified, read
the PR's description and comments (`gh pr view --json body,comments`,
whose comments carry `authorAssociation`) for
a quotation of the cited passage. Count the locator as checked
when a comment whose author association is OWNER, MEMBER, or
COLLABORATOR, or the PR description, quotes text at that page or
section, and the quoted text supports the claim the citation is
attached to. Do not carry the finding into later rounds after
that. When the quotation does not support the claim, report that
mismatch instead. When there is no quotation, report the locator
once as unverified and say that quoting the passage in a PR
comment settles it.
