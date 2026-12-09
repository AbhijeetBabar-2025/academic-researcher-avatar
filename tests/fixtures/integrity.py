"""A golden gap-free draft run for the integrity tests, built on the milestone 3 draft fixture (tests/fixtures/draft.py).

The milestone 3 outline has a gap claim in Isolation; the golden outline drops it (the user's second route: drop the
claim, reapprove the plan, redraft). Smith's stored abstract gains a sentence with numbers, quoted as Q3, so the paper
can carry numbers (1,200 and 47%), an inline quotation across a line break, a narrative citation and COVID-19.

  make_golden()   builds it in the current ARA_WORKSPACE (its draft gate passes) and returns the run folder
  golden_text()   paper.md text (with References when refs is given)
  write_raw()     a raw/<name>.json search file; method.facts needs one per screened query id
"""
import json
import os

from ara import library, paths
from tests.fixtures.draft import SECTIONS, draft_text, record_all, refs_paper, write_paper
from tests.py.test_gate_plan import OUTLINE
from tests.py.test_gate_research import ABS_A, ABS_B, approve, make_run, write_csv

WINDOW = ["from_publication_date:2015-01-01", "to_publication_date:2024-12-31"]
NUMBERS = "In a sample of 1,200 employees, 47% preferred hybrid work"
GAP_CLAIM = "- Long-term effects are unknown [MATERIAL GAP: no longitudinal studies of remote newcomers]\n"
GOLDEN_OUTLINE = OUTLINE.replace(GAP_CLAIM, "").replace(
    "- Workers who chose their schedules were more satisfied [Q1]\n",
    "- Workers who chose their schedules were more satisfied [Q1]\n- Most employees preferred hybrid work [Q3]\n")
INLINE = "“remote workers reported\nhigher job satisfaction”"
GOLDEN_SECTIONS = [
    SECTIONS[0],
    ("Satisfaction", ["Smith (2020) found that %s when they chose their own schedules. <!-- q:Q1 -->" % INLINE,
                      "In one sample of 1,200 employees, 47% preferred hybrid work (Smith, 2020). <!-- q:Q3 -->"]),
    ("Isolation", ["Isolation at home lowered wellbeing among new employees (Jones, 2021). <!-- q:Q2 -->",
                   "The COVID-19 period made this isolation visible (Jones, 2021). <!-- q:Q2 -->"]),
    SECTIONS[3],
]
QUOTES = [
    {"id": "Q1", "doi": "10.1234/aaa", "page": "", "quote": ABS_A, "used_for": "findings"},
    {"id": "Q2", "doi": "10.1234/bbb", "page": "", "quote": ABS_B, "used_for": "findings"},
    {"id": "Q3", "doi": "10.1234/aaa", "page": "", "quote": NUMBERS, "used_for": "findings"},
]


def golden_text(refs=""):
    return draft_text(refs=refs, sections=GOLDEN_SECTIONS)


def write_raw(d, name, query, window=WINDOW, source="OpenAlex"):
    """A raw search file as `ara search --run` writes it (cli.cmd_search, openalex.search filters)."""
    filters = ["type:article", "has_doi:true", "title_and_abstract.search:" + query] + list(window)
    with open(os.path.join(d, "raw", name + ".json"), "w", encoding="utf-8") as f:
        json.dump({"source": source, "query": query, "filters": filters, "retrieved": "2026-01-01",
                   "total_matches": 3, "results": []}, f)


def make_golden(slug="my-paper"):
    """The golden run: research and plan approved, paper.md drafted and recorded, no gap anywhere."""
    d = make_run(slug)
    with open(library.abstract_path("10.1234/aaa"), "w", encoding="utf-8") as f:
        f.write("%s. %s.\n" % (ABS_A, NUMBERS))
    write_csv(os.path.join(d, "quotes.csv"), ["id", "doi", "page", "quote", "used_for"], QUOTES)
    approve(d, "research")
    with open(os.path.join(d, "outline.md"), "w", encoding="utf-8") as f:
        f.write(GOLDEN_OUTLINE)
    approve(d, "plan")
    write_paper(slug, golden_text())
    write_paper(slug, golden_text(refs=refs_paper(slug)))
    record_all(slug)
    assert paths.run_dir(slug) == d
    return d
