import contextlib
import io
import json
import os
import tempfile
import unittest
from unittest import mock

from ara import cli, citecheck, gates, integrity, library, paper, screening
from tests.fixtures.draft import record_all, write_paper
from tests.fixtures.integrity import make_golden
from tests.py.test_gate_research import RECS, write_csv

SLUG = "my-paper"
MARKER = "<!-- ara:method -->"
ABSTRACTS = "Only the abstracts of the included papers were read; no full text was read."
WINDOW = ["from_publication_date:2015-01-01", "to_publication_date:2024-12-31"]
SEARCH = ("Records were identified by searching OpenAlex with 1 search query that contributed records to screening, "
          "for work published from 2015 to 2024.")
SCREEN = ("Of 3 records identified, 0 duplicates were removed; 3 were screened on title and abstract, of which 1 was "
          "excluded (off topic, 1) and 2 were included.")


class MethodTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p = mock.patch.dict(os.environ, {"ARA_WORKSPACE": self.tmp.name})
        p.start()
        self.addCleanup(p.stop)
        os.environ.pop("ARA_FIXTURES", None)
        self.d = make_golden()
        self.raw("Q1-1", "one")  # the golden screening.csv has its three search rows under Q1

    # helpers
    def raw(self, name, query, window=WINDOW, source="OpenAlex"):
        """A raw search file as `ara search --run` writes it (cli.cmd_search, openalex.search filters)."""
        filters = ["type:article", "has_doi:true", "title_and_abstract.search:" + query] + list(window)
        with open(os.path.join(self.d, "raw", name + ".json"), "w", encoding="utf-8") as f:
            json.dump({"source": source, "query": query, "filters": filters, "retrieved": "2026-01-01",
                       "total_matches": 3, "results": []}, f)

    def brief(self, old, new):
        path = os.path.join(self.d, "rq-brief.md")
        with open(path, encoding="utf-8") as f:
            text = f.read()
        self.assertIn(old, text)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text.replace(old, new, 1))

    def add_rows(self, *rows):
        """Excluded search rows (decision exclude with the given reason codes)."""
        out = screening.load(SLUG)
        for i, code in enumerate(rows):
            out.append({"doi": "10.9999/x%d" % i, "title": "Extra %d" % i, "year": "2019", "origin": "search",
                        "query_id": "Q1", "decision": "exclude", "reason_code": code, "note": "n"})
        screening.save(SLUG, out)

    def render(self):
        from ara import method
        return method.render(SLUG)

    def read(self):
        with open(paper.path(SLUG), encoding="utf-8") as f:
            return f.read()

    def paste(self, before, text=None, marker=MARKER):
        """Put the method paragraph (and its marker) under '### Method' just before the '## <before>' heading."""
        text = self.render() if text is None else text
        block = "### Method\n%s\n%s\n\n" % (text, marker) if marker else "### Method\n%s\n\n" % text
        doc = self.read()
        self.assertIn("## %s\n" % before, doc)
        write_paper(SLUG, doc.replace("## %s\n" % before, block + "## %s\n" % before, 1))
        record_all()

    def matrix(self, values):
        """screening.csv and matrix.csv with one included search row per evidence_from value."""
        recs = []
        for i, ev in enumerate(values):
            r = dict(RECS[0], doi="10.9999/m%d" % i, title="Paper %d" % i)
            recs.append((r, ev))
        library.save(list(library.load()) + [r for r, _ in recs])
        rows = [{"doi": r["doi"], "title": r["title"], "year": str(r["year"]), "origin": "search", "query_id": "Q1",
                 "decision": "include", "reason_code": "", "note": ""} for r, _ in recs]
        screening.save(SLUG, rows)
        mrows = []
        for r, ev in recs:
            m = {c: "x" for c in citecheck.MATRIX_COLUMNS}
            m.update(doi=r["doi"], evidence_from=ev, peer_review_confirmed="unknown")
            mrows.append(m)
        write_csv(os.path.join(self.d, "matrix.csv"), citecheck.MATRIX_COLUMNS, mrows)

    def failing(self):
        return {c["id"] for c in integrity.run_checks(SLUG)["checks"] if c["failed"]}

    def cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    # facts and render
    def test_facts_shape(self):
        from ara import method
        f = method.facts(SLUG)
        self.assertEqual(f["sources"], ["OpenAlex"])
        self.assertEqual(f["query_ids"], ["Q1"])  # the screened query ids, each with its raw/ file
        self.assertEqual((f["year_from"], f["year_to"]), (2015, 2024))
        self.assertEqual((f["inclusion"], f["exclusion"]), (["a"], ["a"]))
        self.assertEqual(f["prisma"], screening.counts(SLUG))
        self.assertEqual(f["evidence"], {"full-text": 0, "abstract": 2, "none": 0})
        self.assertEqual(method.MARK, "ara:method")

    def test_render_states_run_facts(self):
        text = self.render()
        with open(os.path.join(self.d, "prisma.json"), encoding="utf-8") as f:
            pr = json.load(f)
        self.assertEqual((pr["identified"]["search"], pr["duplicates_removed"], pr["screened"], pr["included"]),
                         (3, 0, 3, 2))
        self.assertEqual(pr["excluded_by_reason"], {"OFF_TOPIC": 1})
        self.assertTrue(text.startswith(SEARCH), text)
        self.assertIn(" Inclusion criteria: a. Exclusion criteria: a. ", text)
        self.assertIn(" %s " % SCREEN, text)
        self.assertNotIn("\n", text)

    def problem(self):
        from ara import method
        from ara.util import Problem
        with self.assertRaises(Problem) as cm:
            method.render(SLUG)
        return cm.exception

    def requery(self, *qids):
        """Give the golden search rows these query ids (render tests only: screening.csv is an approval input)."""
        rows = screening.load(SLUG)
        for r, q in zip(rows, qids):
            r["query_id"] = q
        screening.save(SLUG, rows)

    def test_query_count_is_the_screened_query_ids(self):
        self.brief("- three\n", "- three\n- four\n- five\n")  # brief phrases are not the count
        self.raw("Q1-2", "one again")  # a re-run of a query id is one query
        self.assertTrue(self.render().startswith(SEARCH), self.render())
        self.requery("Q1", "Q2", "Q3")
        self.raw("Q2-1", "two")
        self.raw("Q3-1", "three")
        self.assertIn("OpenAlex with 3 search queries that contributed records to screening, for work", self.render())

    def test_zero_yield_raw_file_is_ignored(self):
        self.raw("Q9-1", "every result already recorded")  # a real search that added no screening rows
        self.assertTrue(self.render().startswith(SEARCH), self.render())

    def test_zero_yield_raw_file_is_still_checked(self):
        self.raw("Q9-1", "x", source="OpenAlex, which showed that 47% of remote workers report burnout,")
        self.assertIn("Q9-1.json", self.problem().what)
        self.raw("Q9-1", "x", window=["from_publication_date:2010-01-01", "to_publication_date:2024-12-31"])
        self.assertIn("Q9-1.json", self.problem().what)

    def test_search_problems_never_say_to_move_or_delete_files(self):
        self.raw("extra-search", "one")
        fixes = [self.problem().fix]
        os.remove(os.path.join(self.d, "raw", "extra-search.json"))
        self.requery("Q1", "Q2", "Q1")
        fixes.append(self.problem().fix)
        for fix in fixes:
            for word in ("move", "delete", "remove"):
                self.assertNotIn(word, fix.lower())

    def test_missing_raw_file_is_a_problem(self):
        self.requery("Q1", "Q2", "Q1")
        p = self.problem()
        self.assertIn("Q2", p.what)

    def test_hand_named_raw_file_is_a_problem(self):
        self.raw("extra-search", "one")
        self.assertIn("extra-search.json", self.problem().what)

    def test_unknown_source_is_a_problem(self):
        for source in ("fixture", "OpenAlex, which showed that 47% of remote workers report burnout,"):
            self.raw("Q1-1", "one", source=source)
            p = self.problem()
            self.assertIn("source", p.what)
            self.assertIn("OpenAlex", p.why)

    def test_injected_source_cannot_reach_the_exempt_paragraph(self):
        self.paste("Satisfaction")
        self.raw("Q1-1", "one", source="OpenAlex, which showed that 47% of remote workers report burnout,")
        hits = [p for p in gates.gate_draft(SLUG) if "method paragraph" in p.what]
        self.assertEqual(len(hits), 1)
        self.assertIn("NUMBER_IN_QUOTE", self.failing())

    def test_search_window_must_be_the_intake_window(self):
        for window in (["from_publication_date:2010-01-01", "to_publication_date:2024-12-31"],
                       ["from_publication_date:2015-03-01", "to_publication_date:2024-12-31"],
                       ["from_publication_date:2015-01-01"], []):
            self.raw("Q1-1", "one", window)
            p = self.problem()
            self.assertIn("Q1-1.json", p.what)
            self.assertIn("2015", p.why)

    def test_empty_raw_is_a_problem(self):
        from ara import method
        from ara.util import Problem
        for name in os.listdir(os.path.join(self.d, "raw")):
            os.remove(os.path.join(self.d, "raw", name))
        with self.assertRaises(Problem) as cm:
            method.render(SLUG)
        self.assertIn("Q1", cm.exception.what)

    def test_unreadable_raw_file_is_a_problem(self):
        from ara import method
        from ara.util import Problem
        with open(os.path.join(self.d, "raw", "Q9-1.json"), "w", encoding="utf-8") as f:
            f.write("{not json")
        with self.assertRaises(Problem) as cm:
            method.render(SLUG)
        self.assertIn("Q9-1.json", cm.exception.what)  # read before it is matched to screening.csv

    def test_metadata_exclusions_are_not_screened_on_title_and_abstract(self):
        self.add_rows("NOT_PEER_REVIEWED_VENUE", "NOT_PEER_REVIEWED_VENUE", "NO_DOI", "LANGUAGE", "OFF_TOPIC")
        self.assertIn("Of 8 records identified, 0 duplicates were removed and 3 were excluded on their metadata"
                      " (not a peer-reviewed journal article, 2; no DOI, 1); 5 were screened on title and "
                      "abstract, of which 3 were excluded (off topic, 2; language not covered, 1) and 2 were "
                      "included.", self.render())

    def test_every_reason_code_has_a_label(self):
        from ara import method
        for code in screening.REASON_CODES:
            self.assertIn(code, method.LABELS)
            self.assertTrue(method.LABELS[code][0].islower(), code)  # plain prose, not an enum code
        self.assertLessEqual(set(method.AUTO_CODES), set(screening.REASON_CODES))
        for code in screening.REASON_CODES:
            self.assertNotIn(code, self.render())

    def test_brief_items_keep_their_case_with_en_dash_ranges(self):
        self.brief("## Inclusion criteria\n- a\n",
                   "## Inclusion criteria\n- Peer-reviewed studies published 2015-2024.\n- RCT designs\n"
                   "- English-language papers\n")
        self.assertIn("Inclusion criteria: Peer-reviewed studies published 2015–2024; RCT designs; English-language "
                      "papers.",
                      self.render())

    def test_render_has_no_method_label(self):
        self.assertFalse(self.render().startswith("Method."), self.render())  # the ### Method heading labels it

    def test_render_abstracts_only(self):
        self.assertTrue(self.render().endswith(" " + ABSTRACTS), self.render())

    def test_render_mixed_evidence(self):
        self.matrix(["full-text"] * 2 + ["abstract"] * 3 + ["none"])
        self.assertTrue(self.render().endswith(
            " The full text was read for 2 of the 6 included papers, only the abstract for 3, and 1 was included on "
            "its title alone."), self.render())

    def test_render_no_full_text_with_title_only_rows(self):
        self.matrix(["abstract"] * 4 + ["none"] * 2)
        self.assertTrue(self.render().endswith(
            " No full text was read: only the abstract was read for 4 of the 6 included papers, and 2 were included "
            "on their titles alone."), self.render())

    def test_render_all_full_text(self):
        self.matrix(["full-text"] * 3)
        self.assertTrue(self.render().endswith(" The full text of all 3 included papers was read."), self.render())

    def test_render_refuses_an_included_paper_without_evidence(self):
        from ara import method
        from ara.util import Problem
        self.matrix(["abstract", ""])
        with self.assertRaises(Problem) as cm:
            method.render(SLUG)
        self.assertIn("10.9999/m1", cm.exception.what)

    def test_stale_method_problem_names_the_render_failure(self):
        self.paste("Satisfaction")
        self.matrix(["abstract", ""])
        hits = [p for p in gates.gate_draft(SLUG) if "method paragraph" in p.what]
        self.assertEqual(len(hits), 1)
        self.assertIn("10.9999/m1", hits[0].why)

    def test_render_corpus_origin(self):
        rows = screening.load(SLUG)
        rows.append({"doi": "", "title": "own.pdf", "year": "", "origin": "corpus", "query_id": "",
                     "decision": "exclude", "reason_code": "NO_DOI", "note": "file: own.pdf"})
        screening.save(SLUG, rows)
        self.assertIn("from 2015 to 2024, and 1 PDF supplied by the author.", self.render())
        rows = [dict(r, origin="corpus", query_id="") for r in screening.load(SLUG)]
        screening.save(SLUG, rows)
        for name in os.listdir(os.path.join(self.d, "raw")):
            os.remove(os.path.join(self.d, "raw", name))  # no search was run, so raw/ is empty
        text = self.render()
        self.assertIn("Records were identified from 4 PDFs supplied by the author.", text)
        self.assertNotIn("OpenAlex", text)

    def test_attached_full_text_adds_no_record_and_counts_from_the_matrix(self):
        # R13: a PDF of a screened paper is its full text, so identification is unchanged; the full-text count comes
        # from matrix.csv evidence_from, not from the PDFs in sources/
        from ara import corpus
        before = self.render()
        src = os.path.join(self.d, "sources")
        os.makedirs(src, exist_ok=True)
        with open(os.path.join(src, "smith.pdf"), "wb") as f:
            f.write(b"%PDF-1.4 the user's copy")
        with mock.patch.object(corpus.pdf, "extract", return_value=["Remote work and satisfaction doi: 10.1234/aaa"]):
            corpus.scan(SLUG)
        self.assertTrue(os.path.exists(os.path.join(src, "10-1234-aaa.txt")))
        self.assertEqual(self.render(), before)  # the matrix still says abstract for both papers
        self.assertTrue(before.endswith(" " + ABSTRACTS), before)
        path = os.path.join(self.d, "matrix.csv")
        with open(path, encoding="utf-8") as f:
            text = f.read()
        self.assertEqual(text.count(",abstract,"), 2, text)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text.replace(",abstract,", ",full-text,", 1))
        text = self.render()
        self.assertIn(" %s " % SCREEN, text)
        self.assertNotIn("author", text)
        self.assertTrue(text.endswith(" The full text was read for 1 of the 2 included papers, and only the abstract "
                                      "for 1."), text)

    def test_render_has_no_quotation_marks(self):
        path = os.path.join(self.d, "rq-brief.md")
        with open(path, encoding="utf-8") as f:
            brief = f.read()
        with open(path, "w", encoding="utf-8") as f:
            f.write(brief.replace("## Exclusion criteria\n- a\n", '## Exclusion criteria\n- "grey literature"\n')
                    .replace("## Inclusion criteria\n- a\n", "## Inclusion criteria\n- studies of “hybrid work”\n"))
        text = self.render()
        for mark in ('"', "“", "”"):
            self.assertNotIn(mark, text)
        self.assertIn("Inclusion criteria: studies of hybrid work. Exclusion criteria: grey literature.", text)

    # the marked paragraph in the gates
    def test_marked_paragraph_passes_draft_and_integrity(self):
        self.paste("Satisfaction")
        doc = paper.read(SLUG)
        marked = [p for p in doc.section("Introduction").paragraphs if p.method]
        self.assertEqual(len(marked), 1)
        self.assertEqual(gates.gate_draft(SLUG), [])
        report = integrity.run_checks(SLUG)
        self.assertEqual(report["verdict"], "PASS", report["failures"])

    def test_marked_paragraph_in_a_middle_section_passes(self):
        self.paste("Isolation")
        self.assertEqual(gates.gate_draft(SLUG), [])
        report = integrity.run_checks(SLUG)
        self.assertEqual(report["verdict"], "PASS", report["failures"])

    def test_edited_method_paragraph_fails(self):
        text = self.render()
        self.assertIn("2 were included", text)
        self.paste("Satisfaction", text.replace("2 were included", "5 were included"))
        problems = gates.gate_draft(SLUG)
        hits = [p for p in problems if "method paragraph" in p.what]
        self.assertEqual(len(hits), 1, [p.what for p in problems])
        self.assertIn("python3 -m ara method %s" % SLUG, hits[0].fix)
        self.assertIn("NUMBER_IN_QUOTE", self.failing())

    def test_edited_middle_method_paragraph_loses_both_exemptions(self):
        self.paste("Isolation", self.render().replace("3 were screened", "4 were screened"))
        whats = [p.what for p in gates.gate_draft(SLUG)]
        self.assertTrue(any("neither an in-text citation" in w for w in whats), whats)
        self.assertTrue({"NUMBER_IN_QUOTE", "PARAGRAPH_CITED"} <= self.failing())

    def test_rewrapped_method_paragraph_is_current(self):
        self.paste("Satisfaction", self.render().replace(" Of ", "\nOf ", 1))
        self.assertEqual(gates.gate_draft(SLUG), [])

    def test_unmarked_copy_gets_no_exemption(self):
        self.paste("Satisfaction", marker="")
        self.assertIn("NUMBER_IN_QUOTE", self.failing())

    def test_paragraph_goes_stale_when_run_data_changes(self):
        self.paste("Satisfaction")
        with open(os.path.join(self.d, "rq-brief.md"), encoding="utf-8") as f:
            brief = f.read()
        with open(os.path.join(self.d, "rq-brief.md"), "w", encoding="utf-8") as f:
            f.write(brief.replace("## Inclusion criteria\n- a\n", "## Inclusion criteria\n- b\n"))
        whats = [p.what for p in gates.gate_draft(SLUG)]
        self.assertTrue(any("method paragraph" in w for w in whats), whats)

    def test_freeze_takes_a_current_method_paragraph_numbers_from_the_render(self):
        # run data changed after the final decision: the draft gate demands the new render, so the freeze must allow it
        from ara import delta
        self.paste("Satisfaction")
        before, old = self.read(), self.render()
        self.add_rows("OFF_TOPIC")
        new = self.render()
        self.assertNotEqual(old, new)
        self.assertEqual(delta.freeze_problems(SLUG, before, before.replace(old, new)), [])
        # a marked paragraph that is not the fresh render keeps its numbers frozen
        stale = before.replace(old, old.replace("2 were included", "5 were included"))
        whats = [p.what for p in delta.freeze_problems(SLUG, before, stale)]
        self.assertEqual(len(whats), 1, whats)
        self.assertIn("numbers", whats[0])

    def test_two_method_markers_is_a_problem(self):
        self.paste("Satisfaction")
        self.paste("Isolation")
        doc = paper.read(SLUG)
        self.assertTrue(any("ara:method" in p.what for p in doc.problems), [p.what for p in doc.problems])
        self.assertTrue(any("ara:method" in p.what for p in gates.gate_draft(SLUG)))

    def test_marker_with_spaces_attaches(self):
        doc = paper.parse("# T\n\n## S\nSome text.\n<!--   ara:method  -->\n\nOther text.\n")
        self.assertEqual([p.method for p in doc.sections[0].paragraphs], [True, False])
        self.assertEqual(doc.problems, [])

    def test_cli_method_prints_paragraph_then_marker(self):
        code, out, err = self.cli("method", SLUG)
        self.assertEqual(code, 0, err)
        lines = out.rstrip("\n").split("\n")
        self.assertEqual(lines, [self.render(), MARKER])


if __name__ == "__main__":
    unittest.main()
