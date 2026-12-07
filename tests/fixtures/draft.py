"""A complete draft-stage run for the tests: the plan fixture (OUTLINE of tests/py/test_gate_plan on make_run) with its
research and plan approvals, a paper.md whose draft gate passes, and a provenance line per outline section.

  make_draft()            builds it in the current ARA_WORKSPACE and returns the run folder
  draft_text(budgets)     paper.md text; budgets maps a section to its word count (default: the outline's Words:)
  refs_paper(slug)        what `python3 -m ara refs <slug> --paper` prints
"""
import contextlib
import io
import itertools
import os
import re
from unittest import mock

from ara import cli, paper, paths, provenance, run
from tests.py.test_gate_plan import OUTLINE
from tests.py.test_gate_research import approve, make_run

TITLE = "Remote work and wellbeing"
BUDGETS = {"Introduction": 500, "Satisfaction": 1000, "Isolation": 1000, "Conclusion": 500}  # = OUTLINE Words:
# each section's paragraphs; padding words are added to the first one (it is cited, so rule 6 holds)
SECTIONS = [
    ("Introduction", ["Remote work changed how people schedule their days (Smith, 2020). <!-- q:Q1 -->",
                      "This review asks what that change did to the wellbeing of workers."]),
    ("Satisfaction", ["Workers who chose their schedules were more satisfied (Smith, 2020). <!-- q:Q1 -->"]),
    ("Isolation", ["Isolation at home lowered wellbeing among new employees (Jones, 2021). <!-- q:Q2 -->",
                   "Long-term effects are unknown. [MATERIAL GAP: no longitudinal studies of remote newcomers]"]),
    ("Conclusion", ["The gains depend on who chooses the schedule (Jones, 2021; Smith, 2020). <!-- q:Q1 --> "
                    "<!-- q:Q2 -->",
                    "Future work should follow newcomers over several years."]),
]
_PAD = "across the reviewed samples the reported pattern held for most workers in each setting".split()


def pad(n):
    """Exactly n words of plain prose (no citation, no capitalised name)."""
    return (" ".join(itertools.islice(itertools.cycle(_PAD), n)) + ".") if n > 0 else ""


def _words(paragraphs):
    return paper.parse("# T\n\n## S\n" + "\n\n".join(paragraphs) + "\n").sections[0].words


def draft_text(budgets=None, refs="", statement=run.DEFAULT_STATEMENT, sections=None):
    budgets = dict(BUDGETS, **(budgets or {}))
    out = ["# %s" % TITLE, ""]
    for name, paras in sections or SECTIONS:
        paras = list(paras)
        n = budgets[name] - _words(paras)
        if n < 0:
            raise ValueError("budget %d for %s is below its base text" % (budgets[name], name))
        if n:
            paras[0] = paras[0] + "\n" + pad(n)
        out += ["## %s" % name] + [x for p in paras for x in (p, "")]
    out += ["## %s" % paper.DISCLOSURE, statement, "", "## %s" % paper.REFERENCES, refs, ""]
    return "\n".join(out)


def refs_paper(slug="my-paper"):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(["refs", slug, "--paper"])
    if code:
        raise AssertionError("ara refs --paper failed: %s" % err.getvalue())
    return out.getvalue().strip()


def write_paper(slug, text):
    with open(paper.path(slug), "w", encoding="utf-8") as f:
        f.write(text)


def record_all(slug="my-paper", author="ai"):
    """One provenance line per outline section, the way `ara draft record --all` writes them."""
    names = re.findall(r"^## (.+)$", OUTLINE, re.M)
    with mock.patch("ara.provenance._terminal_answer", return_value="y"):  # --author user: the user answers y
        return provenance.record_many(slug, names, author)


def make_draft(slug="my-paper", budgets=None):
    """The complete draft run (its draft gate passes). Returns its folder."""
    d = make_run(slug)
    approve(d, "research")
    with open(os.path.join(d, "outline.md"), "w", encoding="utf-8") as f:
        f.write(OUTLINE)
    approve(d, "plan")
    write_paper(slug, draft_text(budgets))
    write_paper(slug, draft_text(budgets, refs=refs_paper(slug)))
    record_all(slug)
    assert paths.run_dir(slug) == d
    return d
