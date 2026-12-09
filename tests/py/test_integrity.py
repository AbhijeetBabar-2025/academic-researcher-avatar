import contextlib
import io
import json
import os
import tempfile
import unittest
from unittest import mock

from ara import apa, cli, gates, integrity, ledger, library, paper
from tests.fixtures.draft import record_all, write_paper
from tests.fixtures.integrity import make_golden
from tests.fixtures.ledger import swapped_open
from tests.py.test_gate_research import write_approval
from ara.util import Problem
from tests.py.test_gate_research import ABS_B, RECS, approve, write_csv
from tests.fixtures import rounds
from tests.py.test_review import ReviewCase

SLUG = "my-paper"
IDS = ["REF_VERIFIED", "CITE_MATCHES_REF", "REF_CITED", "QUOTE_IN_SOURCE", "NUMBER_IN_QUOTE", "PARAGRAPH_CITED",
       "GAPS_RESOLVED", "RETRACTED_SOURCE", "DISCLOSURE_PRESENT"]
BROWN = {"doi": "10.1234/ddd", "type": "journal-article", "title": "Hybrid teams", "journal": "Work Journal",
         "volume": "2", "issue": "1", "pages": "5-9", "year": 2019, "authors": [{"given": "Cy", "family": "Brown"}],
         "title_override": None, "retracted": False, "source": "crossref", "verified_at": "2026-01-01"}


class IntegrityTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p = mock.patch.dict(os.environ, {"ARA_WORKSPACE": self.tmp.name, "ARA_TEST_MODE": "1"})
        p.start()
        self.addCleanup(p.stop)
        os.environ.pop("ARA_FIXTURES", None)
        self.d = make_golden()

    # helpers
    def path(self, name):
        return os.path.join(self.d, name)

    def read(self):
        with open(paper.path(SLUG), encoding="utf-8") as f:
            return f.read()

    def edit(self, old, new):
        text = self.read()
        self.assertIn(old, text)
        write_paper(SLUG, text.replace(old, new, 1))
        record_all()

    def report(self):
        return integrity.run_checks(SLUG)

    def failing(self, report=None):
        report = report or self.report()
        return {c["id"] for c in report["checks"] if c["failed"]}

    def only(self, check):
        """The report fails on exactly `check`; returns its failures."""
        report = self.report()
        self.assertEqual(report["verdict"], "FAIL")
        self.assertEqual(self.failing(report), {check}, report["failures"])
        self.assertTrue(all(f["check"] == check for f in report["failures"]))
        return report["failures"]

    def cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def gate(self):
        return gates.run_gate("integrity", SLUG)

    def save_library(self, change):
        lib = library.by_doi(library.load())
        change(lib)
        library.save(lib)

    # the golden fixture
    def test_golden_passes(self):
        report = self.report()
        self.assertEqual([c["id"] for c in report["checks"]], IDS)
        self.assertEqual(report["failures"], [])
        self.assertEqual(report["verdict"], "PASS")
        self.assertTrue(all(c["passed"] > 0 for c in report["checks"]), report["checks"])
        code, out, err = self.cli("integrity", SLUG)
        self.assertEqual(code, 0, out + err)
        self.assertIn("PASS", out)
        self.assertEqual(self.gate(), [])
        code, out, err = self.cli("gate", "integrity", SLUG)
        self.assertEqual(code, 0, err)
        self.assertIn("gate integrity passed for my-paper", out)

    def test_report_files(self):
        self.edit("47% preferred", "48% preferred")
        self.assertEqual(self.cli("integrity", SLUG)[0], 1)
        with open(self.path("integrity-1.json"), encoding="utf-8") as f:
            data = json.load(f)
        for key in ("verdict", "ts", "paper_sha256", "inputs", "checks", "failures", "checker_notes"):
            self.assertIn(key, data)
        self.assertEqual(data["verdict"], "FAIL")
        self.assertEqual(set(data["inputs"]), {"quotes.csv", "outline.md", "screening.csv", "library"})
        self.assertEqual(sorted(data["inputs"]["library"]), ["10.1234/aaa", "10.1234/bbb"])
        f = data["failures"][0]
        self.assertEqual(sorted(f), ["check", "fix", "location", "what", "why"])
        self.assertEqual(f["location"], "Satisfaction ¶2")
        with open(self.path("integrity-1.md"), encoding="utf-8") as fh:
            md = fh.read()
        self.assertIn("FAIL", md.splitlines()[0])
        self.assertIn("| NUMBER_IN_QUOTE | 1 | 1 |", md)
        self.assertIn("- **NUMBER_IN_QUOTE** Satisfaction ¶2: ", md)
        self.assertIn("Checker notes (advisory)", md)
        self.assertLess(md.index("| NUMBER_IN_QUOTE"), md.index("- **NUMBER_IN_QUOTE**"))
        self.assertLess(md.index("- **NUMBER_IN_QUOTE**"), md.index("Checker notes (advisory)"))

    # I3: report and notes are written to a temporary file that then replaces the old one
    def integrity_files(self):
        return sorted(f for f in os.listdir(self.d) if f.startswith("integrity-"))

    def test_report_write_failure_keeps_the_old_report(self):
        self.assertEqual(self.cli("integrity", SLUG)[0], 0)
        before = self.saved()
        self.edit("47% preferred", "48% preferred")
        with mock.patch("ara.util.os.replace", side_effect=OSError("disk full")):
            code, out, err = self.cli("integrity", SLUG)
        self.assertEqual(code, 1, out)
        self.assertIn("disk full", err)
        self.assertIn("FIX:", err)
        self.assertEqual(self.saved(), before)
        self.assertEqual(self.integrity_files(), ["integrity-1.history.jsonl", "integrity-1.json", "integrity-1.md"])

    def test_notes_write_failure_keeps_the_old_report(self):
        self.assertEqual(self.cli("integrity", SLUG)[0], 0)
        before = self.saved()
        notes = [{"location": "Satisfaction ¶1", "judgement": "supported", "note": "x"}]
        with mock.patch("ara.util.os.replace", side_effect=OSError("disk full")):
            code, out, err = self.cli("integrity", "notes", SLUG, self.notes_file(notes))
        self.assertEqual(code, 1, out)
        self.assertIn("disk full", err)
        self.assertEqual(self.saved(), before)
        self.assertEqual(self.integrity_files(), ["integrity-1.history.jsonl", "integrity-1.json", "integrity-1.md"])

    # mutations: each fails on exactly the named check
    def test_changed_word_in_source_text(self):
        with open(library.abstract_path("10.1234/bbb"), "w", encoding="utf-8") as f:
            f.write(ABS_B.replace("linked", "tied") + "\n")
        fails = self.only("QUOTE_IN_SOURCE")
        self.assertEqual(fails[0]["location"], "Isolation ¶1")
        self.assertIn("Q2", fails[0]["what"])

    def test_changed_number(self):
        self.edit("47% preferred", "48% preferred")
        fails = self.only("NUMBER_IN_QUOTE")
        self.assertEqual(len(fails), 1)
        self.assertIn("48%", fails[0]["what"])

    def test_hand_typed_reference(self):
        self.edit("*Work Journal*", "*Work journal*")
        fails = self.only("REF_VERIFIED")
        self.assertEqual(fails[0]["location"], "References line 2")
        self.assertIn(apa.reference(RECS[0]), fails[0]["fix"])

    def test_reference_not_cited(self):
        self.save_library(lambda lib: lib.update({BROWN["doi"]: BROWN}))
        self.edit("## References\n", "## References\n%s\n" % apa.reference(BROWN))
        fails = self.only("REF_CITED")
        self.assertEqual(fails[0]["location"], "References line 1")
        self.assertIn("10.1234/ddd", fails[0]["what"])

    def test_citation_without_reference(self):
        self.edit("hybrid work (Smith, 2020).", "hybrid work (Smith, 2020; Brown, 2019).")
        fails = self.only("CITE_MATCHES_REF")
        self.assertEqual(fails[0]["location"], "Satisfaction ¶2")
        self.assertIn("Brown, 2019", fails[0]["what"])

    def test_middle_paragraph_without_citation(self):
        self.edit("## Conclusion", "Some newcomers felt alone at home.\n\n## Conclusion")
        fails = self.only("PARAGRAPH_CITED")
        self.assertEqual(fails[0]["location"], "Isolation ¶3")

    def test_gap_tag(self):
        self.edit("isolation visible (Jones, 2021).", "isolation visible (Jones, 2021). [Material gap: long-term data]")
        fails = self.only("GAPS_RESOLVED")
        self.assertEqual(fails[0]["location"], "Isolation ¶2")
        self.assertIn("outline", fails[0]["fix"])
        self.assertIn("reapprov", fails[0]["fix"])
        self.assertIn("evidence", fails[0]["fix"])

    def test_gap_tag_in_comment(self):
        self.edit("## Isolation\n", "## Isolation\n<!-- [MATERIAL GAP: no longitudinal studies] -->\n")
        fails = self.only("GAPS_RESOLVED")
        self.assertEqual(len(fails), 1)
        self.assertTrue(fails[0]["location"].startswith("paper.md line "), fails)

    def test_retracted_source(self):
        self.save_library(lambda lib: lib["10.1234/bbb"].update(retracted=True))
        fails = self.only("RETRACTED_SOURCE")
        self.assertIn("10.1234/bbb", fails[0]["what"])

    def test_changed_disclosure(self):
        self.edit("checked against the cited sources.", "checked against some sources.")
        fails = self.only("DISCLOSURE_PRESENT")
        self.assertEqual(fails[0]["location"], paper.DISCLOSURE)
        self.assertTrue(any("AI Use Disclosure" in p.what for p in gates.run_gate("draft", SLUG)))

    def test_inline_quotation_with_changed_word(self):
        self.edit("higher job satisfaction", "greater job satisfaction")
        fails = self.only("QUOTE_IN_SOURCE")
        self.assertEqual(fails[0]["location"], "Satisfaction ¶1")
        self.assertIn("remote workers reported greater job satisfaction", fails[0]["what"])
        self.assertIn("closest passage (ratio 0.", fails[0]["fix"])
        self.assertIn("remote workers reported higher job satisfaction", fails[0]["fix"])

    def test_straight_quotation_marks(self):
        self.edit("“remote workers reported\nhigher job satisfaction”",
                  "\"remote workers reported\nhigher job satisfaction\"")
        self.assertEqual(self.report()["verdict"], "PASS")
        self.edit("\"remote workers reported", "\"remote staff reported")
        self.only("QUOTE_IN_SOURCE")

    def test_apa_comma_or_period_inside_closing_quotation_mark(self):
        # APA puts the citing sentence's comma or period inside the closing mark: it is not the source's word
        self.edit("higher job satisfaction”", "higher job satisfaction,”")
        self.assertEqual(self.report()["verdict"], "PASS")
        self.edit("higher job satisfaction,”", "higher job satisfaction.”")
        self.assertEqual(self.report()["verdict"], "PASS")
        # only at the very end: a comma inside the quotation is still a change to the source's words
        self.edit("“remote workers reported", "“remote workers, reported")
        self.only("QUOTE_IN_SOURCE")

    def test_short_quotation_is_not_checked(self):
        self.edit("found that", "found \"so called\" that")
        self.assertEqual(self.report()["verdict"], "PASS")

    def test_quotation_in_unlinked_paragraph_fails(self):
        self.edit("This review asks", "This review asks \"what changed for workers\" and")
        fails = self.only("QUOTE_IN_SOURCE")
        self.assertEqual(fails[0]["location"], "Introduction ¶2")

    # numbers
    def test_unquoted_numbers(self):
        missing = integrity.unquoted_numbers
        self.assertEqual(missing("Workers were happier (Smith, 2020).", []), [])
        self.assertEqual(missing("Smith (2020) and Brown and Lee (2019, p. 4) agree.", []), [])
        self.assertEqual(missing("The COVID-19 period changed this.", []), [])
        self.assertEqual(missing("Of them, 47% agreed.", ["of them 47 percent agreed in all"]), ["47%"])
        self.assertEqual(missing("Of them, 47% agreed.", ["of them 47% agreed in all"]), [])
        self.assertEqual(missing("A 3.5-point gain in 1,200 staff.", ["a 3.5-point gain among 1,200 staff"]), [])
        self.assertEqual(missing("A 3.5 point gain.", ["a 3.5-point gain"]), ["3.5"])
        self.assertEqual(missing("About 200 staff.", ["about 1,200 staff"]), ["200"])
        self.assertEqual(missing("Ages 5–10 (n = 1200).", ["ages 5-10 with 1200 children"]), [])

    def test_numbers_inside_citations_and_formulas(self):
        missing = integrity.unquoted_numbers
        # each number below is invented (no quote holds it), so each must be reported
        self.assertEqual(missing("Of them n=1,200 agreed.", []), ["1,200"])
        self.assertEqual(missing("Of them N = 900 agreed.", []), ["900"])
        self.assertEqual(missing("Staff agreed (n = 1,500; Smith, 2020).", []), ["1,500"])
        self.assertEqual(missing("Managers agreed (Smith, 2020, 63% of managers).", []), ["63%"])
        self.assertEqual(missing("Smith (2020, 63% of managers) agreed.", []), ["63%"])
        self.assertEqual(missing("The effect was significant, p<.001.", []), [".001"])
        self.assertEqual(missing("Each laptop cost US$4,000.", []), ["4,000"])
        self.assertEqual(missing("Most were hybrid/47% remote.", []), ["47%"])
        # the same numbers pass when a linked quote holds them
        self.assertEqual(missing("Of them n=1,200 agreed.", ["a sample of 1,200 staff"]), [])
        self.assertEqual(missing("Staff agreed (n = 1,500; Smith, 2020).", ["n = 1,500 staff"]), [])
        self.assertEqual(missing("The effect was significant, p<.001.", ["significant at p < .001"]), [])
        # names, citation years and locators stay exempt
        self.assertEqual(missing("Q3, H1, Study2, COVID-19 and CO2 differ.", []), [])
        self.assertEqual(missing("As Smith (2020, p. 3) and others (Jones, 2021, pp. 4-5; Lee, 2019a) said.", []), [])

    def test_invented_number_inside_a_citation_fails(self):
        self.edit("hybrid work (Smith, 2020).", "hybrid work (Smith, 2020, 63% of managers).")
        fails = self.only("NUMBER_IN_QUOTE")
        self.assertIn("63%", fails[0]["what"])

    def test_year_in_citation_is_not_a_number(self):
        self.edit("hybrid work (Smith, 2020).", "hybrid work (see Smith, 2020, p. 3).")
        self.assertEqual(self.report()["verdict"], "PASS")

    def test_covid_19_is_not_a_number(self):
        self.assertIn("COVID-19", self.read())
        self.assertEqual(self.report()["verdict"], "PASS")

    def test_number_in_paragraph_without_link(self):
        self.edit("This review asks", "In 2019 this review asks")
        fails = self.only("NUMBER_IN_QUOTE")
        self.assertEqual(fails[0]["location"], "Introduction ¶2")
        self.assertIn("2019", fails[0]["what"])

    def test_numbers_outside_body_paragraphs_are_not_checked(self):
        self.edit("## Isolation\n", "## Isolation\n### 3.1 Newcomers in 2020\n")
        self.assertEqual(self.report()["verdict"], "PASS")

    # freshness
    def test_paper_edit_after_report_is_stale(self):
        self.assertEqual(self.cli("integrity", SLUG)[0], 0)
        self.edit("lowered wellbeing", "lowered the wellbeing")
        whats = [p.what for p in self.gate()]
        self.assertIn("paper.md changed after integrity-1.json was written (the report is stale)", whats)
        self.assertEqual(self.cli("gate", "integrity", SLUG)[0], 1)

    def test_quotes_edit_after_report_is_stale(self):
        self.assertEqual(self.cli("integrity", SLUG)[0], 0)
        with open(self.path("quotes.csv"), "a", encoding="utf-8") as f:
            f.write("Q4,10.1234/bbb,,%s,findings\n" % ABS_B)
        whats = [p.what for p in self.gate()]
        self.assertIn("quotes.csv changed after integrity-1.json was written (the report is stale)", whats)

    def test_library_record_edit_after_report_is_stale(self):
        self.assertEqual(self.cli("integrity", SLUG)[0], 0)
        self.save_library(lambda lib: lib["10.1234/aaa"].update(retracted=True))
        whats = [p.what for p in self.gate()]
        self.assertIn("the library record of 10.1234/aaa changed after integrity-1.json was written (the report is stale)",
                      whats)

    def test_gate_without_report(self):
        whats = [p.what for p in self.gate()]
        self.assertEqual(len(whats), 1, whats)
        self.assertIn("integrity-1.json", whats[0])

    def test_gate_with_invalid_report(self):
        with open(self.path("integrity-1.json"), "w", encoding="utf-8") as f:
            f.write("{not json")
        whats = [p.what for p in self.gate()]
        self.assertEqual(len(whats), 1, whats)
        self.assertIn("not valid JSON", whats[0])

    def test_gate_lists_each_failure(self):
        self.edit("47% preferred", "48% preferred")
        self.edit("higher job satisfaction", "greater job satisfaction")
        self.assertEqual(self.cli("integrity", SLUG)[0], 1)
        whats = [p.what for p in self.gate()]
        self.assertEqual(len(whats), 2, whats)
        self.assertTrue(whats[0].startswith("QUOTE_IN_SOURCE Satisfaction ¶1: "), whats)
        self.assertTrue(whats[1].startswith("NUMBER_IN_QUOTE Satisfaction ¶2: "), whats)

    # I2: the gate recomputes the checks; the stored verdict alone never passes it
    def test_forged_pass_report_fails_the_gate(self):
        self.edit("47% preferred", "48% preferred")
        self.assertEqual(self.cli("integrity", SLUG)[0], 1)
        with open(self.path("integrity-1.json"), encoding="utf-8") as f:
            data = json.load(f)
        data["verdict"], data["failures"] = "PASS", []
        for c in data["checks"]:
            c["failed"] = 0
        with open(self.path("integrity-1.json"), "w", encoding="utf-8") as f:
            json.dump(data, f)
        whats = [p.what for p in self.gate()]
        self.assertEqual(len(whats), 1, whats)
        self.assertTrue(whats[0].startswith("NUMBER_IN_QUOTE Satisfaction ¶2: "), whats)
        self.assertEqual(self.cli("gate", "integrity", SLUG)[0], 1)

    def test_source_text_changed_after_pass_fails_the_gate(self):
        self.assertEqual(self.cli("integrity", SLUG)[0], 0)
        with open(library.abstract_path("10.1234/bbb"), "w", encoding="utf-8") as f:
            f.write(ABS_B.replace("linked", "tied") + "\n")
        whats = [p.what for p in self.gate()]
        self.assertTrue(any(w.startswith("QUOTE_IN_SOURCE Isolation ¶1: ") for w in whats), whats)

    def test_stored_fail_with_passing_checks_still_fails_the_gate(self):
        self.assertEqual(self.cli("integrity", SLUG)[0], 0)
        with open(self.path("integrity-1.json"), encoding="utf-8") as f:
            data = json.load(f)
        data["verdict"] = "FAIL"
        with open(self.path("integrity-1.json"), "w", encoding="utf-8") as f:
            json.dump(data, f)
        whats = [p.what for p in self.gate()]
        self.assertEqual(whats, ["integrity-1.json has verdict FAIL"])

    def test_gate_requires_draft_gate(self):
        self.assertEqual(self.cli("integrity", SLUG)[0], 0)
        write_paper(SLUG, self.read().replace("lowered wellbeing", "lowered the wellbeing"))  # not recorded
        whats = [p.what for p in self.gate()]
        self.assertTrue(any(w.startswith("draft gate: ") for w in whats), whats)

    # history
    def test_three_fails_on_three_hashes_print_stop(self):
        outs = []
        for n in ("48", "49", "50"):
            self.edit("%d%% preferred" % (int(n) - 1), "%s%% preferred" % n)
            code, out, err = self.cli("integrity", SLUG)
            self.assertEqual(code, 1, err)
            outs.append(out + err)
        self.assertEqual(integrity.failures_in_a_row(SLUG), 3)
        self.assertNotIn("STOP", outs[1])
        self.assertIn("STOP", outs[2])
        self.assertIn("ask the user", outs[2])
        with open(self.path("integrity-1.history.jsonl"), encoding="utf-8") as f:
            self.assertEqual(len(f.read().splitlines()), 3)

    def test_same_hash_counts_once(self):
        self.edit("47% preferred", "48% preferred")
        for _ in range(3):
            code, out, err = self.cli("integrity", SLUG)
            self.assertEqual(code, 1)
            self.assertNotIn("STOP", out + err)
        self.assertEqual(integrity.failures_in_a_row(SLUG), 1)

    def test_pass_resets_the_count(self):
        for n in ("48", "49"):
            self.edit("%d%% preferred" % (int(n) - 1), "%s%% preferred" % n)
            self.cli("integrity", SLUG)
        self.edit("49% preferred", "47% preferred")
        self.assertEqual(self.cli("integrity", SLUG)[0], 0)
        self.assertEqual(integrity.failures_in_a_row(SLUG), 0)

    def history(self, *entries):
        """Write integrity-1.history.jsonl from (ts, paper hash, verdict) triples (a fixture, not a real run)."""
        with open(self.path("integrity-1.history.jsonl"), "w", encoding="utf-8") as f:
            for ts, sha, verdict in entries:
                f.write(json.dumps({"ts": ts, "paper_sha256": sha, "verdict": verdict}) + "\n")

    THREE_FAILS = (("2026-02-01T10:00:00Z", "a", "FAIL"), ("2026-02-02T10:00:00Z", "b", "FAIL"),
                   ("2026-02-03T10:00:00Z", "c", "FAIL"))

    def test_fails_before_a_newer_plan_approval_do_not_count(self):
        approve(self.d, "plan", ts="2026-03-01T00:00:00Z")
        self.history(*self.THREE_FAILS)
        self.assertEqual(integrity.failures_in_a_row(SLUG), 0)

    def test_fails_after_the_plan_approval_count(self):
        approve(self.d, "plan", ts="2026-01-15T00:00:00Z")
        self.history(*self.THREE_FAILS)
        self.assertEqual(integrity.failures_in_a_row(SLUG), 3)

    def test_only_fails_since_the_plan_approval_count(self):
        approve(self.d, "plan", ts="2026-02-02T10:00:00Z")
        self.history(*self.THREE_FAILS)
        self.assertEqual(integrity.failures_in_a_row(SLUG), 2)

    def test_plan_ts_ignored_when_unrecorded(self):
        """A plan approval the ledger does not record cannot reset the count (a forged later ts): fail closed."""
        approve(self.d, "plan", ts="2026-02-02T10:00:00Z")
        self.history(*self.THREE_FAILS)
        self.assertEqual(integrity.failures_in_a_row(SLUG), 2)
        os.remove(ledger.entry_path(SLUG, "plan"))
        self.assertEqual(integrity.failures_in_a_row(SLUG), 3)

    def test_plan_ts_from_a_swapped_read_ignored(self):
        """_plan_approved_at hashes the bytes it takes the ts from: a forged later ts seen by it, while the recorded
        bytes are what the ledger's own read finds, does not reset the count."""
        approve(self.d, "plan", ts="2026-01-15T00:00:00Z")
        path = self.path(os.path.join("approvals", "plan.json"))
        with open(path, "rb") as f:
            genuine = f.read()
        write_approval(self.d, "plan", ts="2026-03-01T00:00:00Z")
        with open(path, "rb") as f:
            forged = f.read()
        with open(path, "wb") as f:
            f.write(genuine)
        self.history(*self.THREE_FAILS)
        with swapped_open(integrity, path, forged):
            self.assertEqual(integrity.failures_in_a_row(SLUG), 3)

    def test_missing_or_unreadable_plan_approval_counts_all(self):
        self.history(*self.THREE_FAILS)
        plan = self.path(os.path.join("approvals", "plan.json"))
        os.remove(plan)
        self.assertEqual(integrity.failures_in_a_row(SLUG), 3)
        with open(plan, "w", encoding="utf-8") as f:
            f.write("{not json")
        self.assertEqual(integrity.failures_in_a_row(SLUG), 3)
        approve(self.d, "plan", ts=None)
        self.assertEqual(integrity.failures_in_a_row(SLUG), 3)

    def test_plan_approval_ts_that_is_not_a_timestamp_counts_all(self):
        self.history(*self.THREE_FAILS)
        for bad in ("9999", "zzz", "2026-03-01", "2026-03-01 00:00:00", 20260301):
            approve(self.d, "plan", ts=bad)
            self.assertEqual(integrity.failures_in_a_row(SLUG), 3, bad)

    def test_stop_after_a_newer_plan_approval_needs_three_new_fails(self):
        self.history(*self.THREE_FAILS)
        approve(self.d, "plan", ts="2026-03-01T00:00:00Z")
        self.edit("47% preferred", "48% preferred")
        code, out, err = self.cli("integrity", SLUG)
        self.assertEqual(code, 1, err)
        self.assertNotIn("STOP", out + err)
        self.assertEqual(integrity.failures_in_a_row(SLUG), 1)

    # upstream
    def test_no_report_while_draft_gate_fails(self):
        write_paper(SLUG, self.read().replace("lowered wellbeing", "lowered the wellbeing"))  # not recorded
        code, out, err = self.cli("integrity", SLUG)
        self.assertEqual(code, 1)
        self.assertIn("draft gate: ", err)
        self.assertFalse(os.path.exists(self.path("integrity-1.json")))
        self.assertFalse(os.path.exists(self.path("integrity-1.history.jsonl")))

    def test_gap_only_draft_problems_still_report(self):
        self.edit("isolation visible (Jones, 2021).",
                  "isolation visible (Jones, 2021). [MATERIAL GAP: no longitudinal studies]")
        self.assertTrue(gates.run_gate("draft", SLUG))
        code, out, err = self.cli("integrity", SLUG)
        self.assertEqual(code, 1, err)
        with open(self.path("integrity-1.json"), encoding="utf-8") as f:
            data = json.load(f)
        self.assertEqual([f["location"] for f in data["failures"] if f["check"] == "GAPS_RESOLVED"],
                         ["Isolation ¶2", "draft gate"])

    def test_outline_gap_silently_filled_is_not_pass(self):
        with open(self.path("outline.md"), encoding="utf-8") as f:
            text = f.read()
        with open(self.path("outline.md"), "w", encoding="utf-8") as f:
            f.write(text.replace("- Isolation at home lowered wellbeing [Q2]\n", "- Isolation at home lowered wellbeing "
                                 "[Q2]\n- Long-term effects are unknown [MATERIAL GAP: no longitudinal studies]\n"))
        approve(self.d, "plan")
        whats = [p.what for p in gates.run_gate("draft", SLUG)]
        self.assertEqual(len(whats), 1, whats)
        self.assertIn("has 0 [MATERIAL GAP: ...] tag(s)", whats[0])
        code, out, err = self.cli("integrity", SLUG)
        self.assertEqual(code, 1)
        self.assertNotIn("integrity PASS", out)
        self.assertIn("draft gate: ", err)
        history = self.path("integrity-1.history.jsonl")
        if os.path.exists(history):
            with open(history, encoding="utf-8") as f:
                self.assertNotIn('"PASS"', f.read())

    def test_draft_problems_let_through_force_fail(self):
        report = integrity.with_draft_problems(self.report(), [
            Problem("paper.md 'Isolation' has the gap tag [MATERIAL GAP: x], which is not a gap of its outline section",
                    "why", "fix")])
        self.assertEqual(report["verdict"], "FAIL")
        self.assertEqual(report["failures"][-1]["location"], "draft gate")
        self.assertIn("draft gate: ", report["failures"][-1]["what"])
        self.assertEqual([c["failed"] for c in report["checks"] if c["id"] == "GAPS_RESOLVED"], [1])

    # checker pairs and notes (the sub-agent's advisory judgements)
    def notes_file(self, notes):
        path = os.path.join(self.tmp.name, "checker-notes.json")
        with open(path, "w", encoding="utf-8") as f:
            f.write(notes if isinstance(notes, str) else json.dumps(notes))
        return path

    def saved(self):
        with open(self.path("integrity-1.json"), encoding="utf-8") as f:
            return json.load(f)

    def test_pairs(self):
        code, out, err = self.cli("integrity", "pairs", SLUG)
        self.assertEqual(code, 0, err)
        pairs = json.loads(out)
        self.assertEqual([p["location"] for p in pairs],
                         ["Introduction ¶1", "Satisfaction ¶1", "Satisfaction ¶2", "Isolation ¶1", "Isolation ¶2",
                          "Conclusion ¶1"])
        first = pairs[1]
        self.assertEqual(sorted(first), ["location", "paragraph", "quotes"])
        self.assertNotIn("<!--", first["paragraph"])
        self.assertIn("Smith (2020) found that", first["paragraph"])
        self.assertEqual(first["quotes"], [{"id": "Q1", "doi": "10.1234/aaa", "quote": integrity._quotes(SLUG)["Q1"][1]}])
        self.assertEqual(pairs[2]["quotes"][0]["id"], "Q3")

    def test_notes_unsupported_leave_pass_as_pass(self):
        self.assertEqual(self.cli("integrity", SLUG)[0], 0)
        before = self.saved()
        notes = [{"location": "Satisfaction ¶1", "judgement": "unsupported", "note": "the quote is about another group"},
                 {"location": "Isolation ¶2", "judgement": "partial", "note": "COVID-19 is not in the quote"}]
        code, out, err = self.cli("integrity", "notes", SLUG, self.notes_file(notes))
        self.assertEqual(code, 0, out + err)
        after = self.saved()
        self.assertEqual(after["checker_notes"], notes)
        for key in ("verdict", "ts", "paper_sha256", "inputs", "checks", "failures"):
            self.assertEqual(after[key], before[key], key)
        self.assertEqual(after["verdict"], "PASS")
        with open(self.path("integrity-1.md"), encoding="utf-8") as f:
            md = f.read()
        self.assertIn("**Verdict: PASS**", md)
        self.assertIn("- Satisfaction ¶1 (unsupported): the quote is about another group", md)
        with open(self.path("integrity-1.history.jsonl"), encoding="utf-8") as f:
            self.assertEqual(len(f.read().splitlines()), 1)
        self.assertEqual(self.gate(), [])
        self.assertEqual(self.cli("gate", "integrity", SLUG)[0], 0)

    def test_notes_leave_fail_as_fail(self):
        self.edit("47% preferred", "48% preferred")
        self.assertEqual(self.cli("integrity", SLUG)[0], 1)
        before = self.saved()
        notes = [{"location": "Satisfaction ¶2", "judgement": "supported", "note": "the quote gives the share"}]
        self.assertEqual(self.cli("integrity", "notes", SLUG, self.notes_file(notes))[0], 0)
        after = self.saved()
        self.assertEqual(after["verdict"], "FAIL")
        self.assertEqual(after["failures"], before["failures"])
        self.assertTrue(self.gate())

    def test_notes_invalid_judgement(self):
        self.assertEqual(self.cli("integrity", SLUG)[0], 0)
        before = self.saved()
        notes = [{"location": "Satisfaction ¶1", "judgement": "fine", "note": "x"}]
        code, out, err = self.cli("integrity", "notes", SLUG, self.notes_file(notes))
        self.assertEqual(code, 1)
        self.assertIn("judgement", err)
        self.assertEqual(self.saved(), before)

    def test_notes_unknown_location(self):
        self.assertEqual(self.cli("integrity", SLUG)[0], 0)
        before = self.saved()
        notes = [{"location": "Satisfaction ¶9", "judgement": "supported", "note": "x"}]
        code, out, err = self.cli("integrity", "notes", SLUG, self.notes_file(notes))
        self.assertEqual(code, 1)
        self.assertIn("Satisfaction ¶9", err)
        self.assertEqual(self.saved(), before)

    def test_notes_bad_shape(self):
        self.assertEqual(self.cli("integrity", SLUG)[0], 0)
        before = self.saved()
        for bad in ("{not json", {"location": "Satisfaction ¶1"},
                    [{"location": "Satisfaction ¶1", "judgement": "supported"}],
                    [{"location": "Satisfaction ¶1", "judgement": "supported", "note": "x", "verdict": "FAIL"}],
                    [{"location": "Satisfaction ¶1", "judgement": "supported", "note": "  "}],
                    [{"location": ["Satisfaction ¶1"], "judgement": "supported", "note": "x"}],
                    [{"location": {"section": "Satisfaction"}, "judgement": "supported", "note": "x"}],
                    [{"location": "Satisfaction ¶1", "judgement": ["supported"], "note": "x"}],
                    [{"location": "Satisfaction ¶1", "judgement": {"j": 1}, "note": "x"}],
                    [{"location": "Satisfaction ¶1", "judgement": "supported", "note": ["x"]}]):
            code, out, err = self.cli("integrity", "notes", SLUG, self.notes_file(bad))
            self.assertEqual(code, 1, bad)
            self.assertIn("WHAT:", err, bad)
        self.assertEqual(self.saved(), before)

    def test_notes_without_report(self):
        notes = [{"location": "Satisfaction ¶1", "judgement": "supported", "note": "x"}]
        code, out, err = self.cli("integrity", "notes", SLUG, self.notes_file(notes))
        self.assertEqual(code, 1)
        self.assertIn("integrity-1.json", err)
        self.assertFalse(os.path.exists(self.path("integrity-1.json")))

    def test_integrity_subcommand_usage_errors_exit_2(self):
        for argv in (["integrity", "pairs"], ["integrity", "notes", SLUG], ["integrity", "a", "b"]):
            with self.assertRaises(SystemExit) as cm, contextlib.redirect_stderr(io.StringIO()):
                cli.main(argv)
            self.assertEqual(cm.exception.code, 2, argv)

    def test_ts_is_utc_seconds(self):
        self.assertRegex(self.report()["ts"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")

    def test_usage_error_exits_2(self):
        with self.assertRaises(SystemExit) as cm, contextlib.redirect_stderr(io.StringIO()):
            cli.main(["integrity"])
        self.assertEqual(cm.exception.code, 2)


class HistoryModeTest(ReviewCase):
    """Ruling D6: once paper.md has been revised, integrity gate 1 is judged on review-1/paper.md."""
    def test_integrity_gate1_history_mode(self):
        rounds.responded(SLUG)
        copy = os.path.join(self.d, "review-1", "paper.md")
        self.assertNotEqual(integrity._sha_file(paper.path(SLUG)), integrity._sha_file(copy))
        self.assertEqual(gates.run_gate("integrity", SLUG), [])
        with mock.patch("ara.integrity.run_checks", side_effect=AssertionError("history mode runs no checks")):
            self.assertEqual(gates.run_gate("integrity", SLUG), [])
        path = os.path.join(self.d, integrity.REPORT)
        with open(path, encoding="utf-8") as f:
            good = json.load(f)
        self.assertEqual(good["paper_sha256"], integrity._sha_file(copy))
        with open(path, "w", encoding="utf-8") as f:
            json.dump(dict(good, verdict="FAIL"), f)
        whats = [p.what for p in gates.run_gate("integrity", SLUG)]
        self.assertTrue(any("verdict FAIL" in w for w in whats), whats)
        # once round 1 is decided the current inputs are not compared (fix round 1 ruling): gate 2 re-runs the checks
        with open(path, "w", encoding="utf-8") as f:
            json.dump(dict(good, inputs=dict(good["inputs"], **{"quotes.csv": "0" * 64})), f)
        self.assertEqual(gates.run_gate("integrity", SLUG), [])
        os.remove(path)
        whats = [p.what for p in gates.run_gate("integrity", SLUG)]
        self.assertTrue(any("has no integrity-1.json" in w for w in whats), whats)
        # a copy that is not the paper round 1 judged is no history: the report is stale for paper.md
        with open(path, "w", encoding="utf-8") as f:
            json.dump(good, f)
        with open(copy, "a", encoding="utf-8") as f:
            f.write("\ntampered\n")
        whats = [p.what for p in gates.run_gate("integrity", SLUG)]
        self.assertTrue(any("paper.md changed after integrity-1.json" in w for w in whats), whats)


if __name__ == "__main__":
    unittest.main()
