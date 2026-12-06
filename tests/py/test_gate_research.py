import contextlib
import csv
import hashlib
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

from ara import apa, cli, citecheck, gates, library, paths, run, screening

ABS_A = "Remote workers reported higher job satisfaction when they chose their own schedules"
ABS_B = "Isolation at home was linked to lower wellbeing among new employees in the sample"
RECS = [
    {"doi": "10.1234/aaa", "type": "journal-article", "title": "Remote work and satisfaction", "journal": "Work Journal",
     "volume": "1", "issue": "2", "pages": "1-10", "year": 2020, "authors": [{"given": "Ann", "family": "Smith"}],
     "title_override": None, "retracted": False, "source": "crossref", "verified_at": "2026-01-01"},
    {"doi": "10.1234/bbb", "type": "journal-article", "title": "Isolation and wellbeing", "journal": "Health Review",
     "volume": "3", "issue": "4", "pages": "11-20", "year": 2021, "authors": [{"given": "Bo", "family": "Jones"}],
     "title_override": None, "retracted": False, "source": "crossref", "verified_at": "2026-01-01"},
]


def write_csv(path, cols, rows):
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


class GateResearchTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p = mock.patch.dict(os.environ, {"ARA_WORKSPACE": self.tmp.name})
        p.start()
        self.addCleanup(p.stop)
        run.new("my-paper", {"topic": "remote work", "year_from": 2015, "year_to": 2024})
        self.d = paths.run_dir("my-paper")
        library.save(RECS)
        os.makedirs(paths.abstracts_dir())
        for doi, text in (("10.1234/aaa", ABS_A), ("10.1234/bbb", ABS_B)):
            with open(os.path.join(paths.abstracts_dir(), doi.replace("/", "-").replace(".", "-") + ".txt"),
                      "w", encoding="utf-8") as f:
                f.write(text + "\n")
        with open(os.path.join(self.d, "rq-brief.md"), "w", encoding="utf-8") as f:
            f.write("## Question\nx\n## Sub-questions\n- a\n## Inclusion criteria\n- a\n## Exclusion criteria\n- a\n"
                    "## Search phrases\n- one\n- two\n- three\n## Years\n2015-2024\n")
        self.approve("research-plan")
        rows = [{"doi": r["doi"], "title": r["title"], "year": str(r["year"]), "origin": "search", "query_id": "Q1",
                 "decision": "include", "reason_code": "", "note": ""} for r in RECS]
        rows.append({"doi": "10.1234/ccc", "title": "Off topic", "year": "2019", "origin": "search", "query_id": "Q1",
                     "decision": "exclude", "reason_code": "OFF_TOPIC", "note": ""})
        screening.save("my-paper", rows)
        screening.prisma("my-paper")
        mrows = []
        for r in RECS:
            m = {c: "x" for c in citecheck.MATRIX_COLUMNS}
            m.update(doi=r["doi"], evidence_from="abstract", peer_review_confirmed="unknown")
            mrows.append(m)
        write_csv(os.path.join(self.d, "matrix.csv"), citecheck.MATRIX_COLUMNS, mrows)
        write_csv(os.path.join(self.d, "quotes.csv"), ["id", "doi", "page", "quote", "used_for"], [
            {"id": "Q1", "doi": "10.1234/aaa", "page": "", "quote": ABS_A, "used_for": "findings"},
            {"id": "Q2", "doi": "10.1234/bbb", "page": "", "quote": ABS_B, "used_for": "findings"}])
        self.brief()

    def sha(self):
        with open(os.path.join(self.d, "run.json"), "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()

    def file_sha(self, name):
        with open(os.path.join(self.d, name), "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()

    def approve(self, name, by="human", **over):
        data = {"stage": name, "approved_by": by, "ts": "2026-01-01T00:00:00Z", "note": "", "run_sha256": self.sha(),
                "inputs": {n: self.file_sha(n) for n in run.APPROVAL_INPUTS[name]}}
        data.update(over)
        with open(os.path.join(self.d, "approvals", name + ".json"), "w", encoding="utf-8") as f:
            json.dump(data, f)

    def brief(self, findings=None, method=None, refs=None, gaps="No long-term studies."):
        refs = refs if refs is not None else "\n".join(apa.reference(r) for r in sorted(RECS, key=apa.sort_key))
        findings = findings or ("Workers with flexible schedules were more satisfied (Smith, 2020) [Q1].\n\n"
                                "Isolation lowered wellbeing (Jones, 2021) [Q2].")
        method = method or "Searched OpenAlex; 3 records were screened and 2 included."
        with open(os.path.join(self.d, "brief.md"), "w", encoding="utf-8") as f:
            f.write("## Question\nDoes remote work help?\n\n## Method\n%s\n\n## Findings\n%s\n\n"
                    "## Gaps\n%s\n\n## References\n%s\n" % (method, findings, gaps, refs))

    def gate(self):
        return gates.run_gate("research", "my-paper")

    def text(self):
        return " | ".join("%s %s %s" % (p.what, p.why, p.fix) for p in self.gate())

    def test_complete_run_passes(self):
        self.assertEqual([p.what for p in self.gate()], [])

    def test_missing_approval_fails(self):
        os.remove(os.path.join(self.d, "approvals", "research-plan.json"))
        self.assertIn("research-plan", self.text())

    def test_approval_not_by_human_fails(self):
        os.remove(os.path.join(self.d, "approvals", "research-plan.json"))
        self.approve("research-plan", by="agent")
        self.assertIn("human", self.text())

    def test_mutated_quote_fails(self):
        write_csv(os.path.join(self.d, "quotes.csv"), ["id", "doi", "page", "quote", "used_for"], [
            {"id": "Q1", "doi": "10.1234/aaa", "page": "",
             "quote": ABS_A.replace("higher", "lower"), "used_for": "findings"},
            {"id": "Q2", "doi": "10.1234/bbb", "page": "", "quote": ABS_B, "used_for": "findings"}])
        self.assertIn("Q1", self.text())

    def test_included_doi_without_matrix_row_fails(self):
        write_csv(os.path.join(self.d, "matrix.csv"), citecheck.MATRIX_COLUMNS, [
            dict({c: "x" for c in citecheck.MATRIX_COLUMNS}, doi="10.1234/aaa", evidence_from="abstract",
                 peer_review_confirmed="unknown")])
        self.assertIn("10.1234/bbb", self.text())

    def test_stale_prisma_fails_with_fix(self):
        path = os.path.join(self.d, "prisma.json")
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        d["included"] = 5
        with open(path, "w", encoding="utf-8") as f:
            json.dump(d, f)
        self.assertTrue(any("python3 -m ara prisma my-paper" in p.fix for p in self.gate()))

    def test_missing_prisma_fails(self):
        os.remove(os.path.join(self.d, "prisma.json"))
        self.assertIn("python3 -m ara prisma my-paper", self.text())

    def test_undecided_screening_fails(self):
        rows = screening.load("my-paper")
        rows[2]["decision"] = ""
        rows[2]["reason_code"] = ""
        screening.save("my-paper", rows)
        self.assertIn("undecided", self.text())

    def test_findings_paragraph_without_qid_fails(self):
        self.brief(findings="Workers were satisfied (Smith, 2020) [Q1].\n\nIsolation hurt (Jones, 2021).")
        problems = self.gate()
        self.assertEqual(len(problems), 1)
        self.assertIn("Findings", problems[0].what)

    def test_findings_qid_must_exist(self):
        self.brief(findings="Workers were satisfied (Smith, 2020) [Q1].\n\nIsolation hurt (Jones, 2021) [Q9].")
        self.assertIn("Q9", self.text())

    def test_missing_brief_fails(self):
        os.remove(os.path.join(self.d, "brief.md"))
        self.assertIn("brief.md", self.text())

    def test_missing_section_fails(self):
        path = os.path.join(self.d, "brief.md")
        with open(path, encoding="utf-8") as f:
            t = f.read().replace("## Gaps", "## Holes")
        with open(path, "w", encoding="utf-8") as f:
            f.write(t)
        self.assertIn("## Gaps", self.text())

    def test_method_without_prisma_numbers_fails(self):
        self.brief(method="We searched some databases.")
        self.assertIn("Method", self.text())

    def test_hand_typed_reference_fails(self):
        path = os.path.join(self.d, "brief.md")
        with open(path, encoding="utf-8") as f:
            t = f.read().replace("Work Journal", "Wrok Journal")
        with open(path, "w", encoding="utf-8") as f:
            f.write(t)
        self.assertIn("APA-7", self.text())

    # R26: the approval belongs to this run
    def test_approval_zeroed_sha_fails(self):
        self.approve("research-plan", run_sha256="0" * 64)
        self.assertIn("approve %s research-plan" % "my-paper", self.text())

    def test_approval_with_only_approved_by_fails(self):
        with open(os.path.join(self.d, "approvals", "research-plan.json"), "w", encoding="utf-8") as f:
            json.dump({"approved_by": "human"}, f)
        self.assertIn("stage.sh approve my-paper research-plan", self.text())

    def test_approval_for_another_stage_fails(self):
        self.approve("research-plan", stage="plan")
        self.assertIn("stage.sh approve my-paper research-plan", self.text())

    def test_run_json_edited_after_approval_fails(self):
        path = os.path.join(self.d, "run.json")
        with open(path, encoding="utf-8") as f:
            m = json.load(f)
        m["topic"] = "remote work, changed"
        with open(path, "w", encoding="utf-8") as f:
            json.dump(m, f, indent=2)
            f.write("\n")
        t = self.text()
        self.assertIn("run.json changed after", t)
        self.assertIn("stage.sh reapprove my-paper research-plan", t)  # N3: not a dead end

    # R28 / I1: the approval binds its inputs
    def test_rq_brief_edited_after_approval_fails(self):
        with open(os.path.join(self.d, "rq-brief.md"), "a", encoding="utf-8") as f:
            f.write("- a fourth phrase\n")
        t = self.text()
        self.assertIn("rq-brief.md changed after", t)
        self.assertIn("stage.sh reapprove my-paper research-plan", t)

    def test_approval_without_input_hashes_fails(self):
        data = {"stage": "research-plan", "approved_by": "human", "ts": "x", "note": "", "run_sha256": self.sha()}
        with open(os.path.join(self.d, "approvals", "research-plan.json"), "w", encoding="utf-8") as f:
            json.dump(data, f)
        t = self.text()
        self.assertIn("no input hashes", t)
        self.assertIn("stage.sh reapprove my-paper research-plan", t)

    # R28: strict mode (what stage.sh approve runs) rejects fixture data
    def strict_env(self):
        env = {k: v for k, v in os.environ.items() if k != "ARA_FIXTURES"}
        env["ARA_STRICT"] = "1"
        return mock.patch.dict(os.environ, env, clear=True)

    def test_fixture_record_fails_in_strict_mode_and_without_fixtures(self):
        lib = library.load()
        lib[0]["source"] = "fixture"
        library.save(lib)
        with self.strict_env():
            self.assertIn("fixture", self.text())
        self.assertIn("fixture", self.text())  # no ARA_FIXTURES set: production
        with mock.patch.dict(os.environ, {"ARA_FIXTURES": os.path.join(self.tmp.name, "fx.json")}):
            self.assertEqual([p.what for p in self.gate()], [])  # tests may use fixture records

    def test_fixture_abstract_fails_in_strict_mode(self):
        open(os.path.join(paths.abstracts_dir(), "10-1234-aaa.fixture"), "w").close()
        with self.strict_env():
            self.assertIn("fixture", self.text())

    # C1: the final review's end-to-end false pass, every step through a path the guard allowed
    def test_c1_fabricated_reference_never_passes(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        fx = os.path.join(self.tmp.name, "tmp", "fx.json")
        os.makedirs(os.path.dirname(fx))
        invented = "Invented teams reported far higher output after moving fully remote in every sector studied"
        with open(fx, "w", encoding="utf-8") as f:  # 1. a fake Crossref record
            json.dump({"crossref:10.9999/invented.2024": {"message": {
                "DOI": "10.9999/invented.2024", "type": "journal-article", "title": ["An invented study"],
                "container-title": ["Journal of Nothing"], "volume": "1", "issue": "1", "page": "1-2",
                "published-print": {"date-parts": [[2024]]}, "author": [{"given": "Jane", "family": "Doe"}],
                "abstract": invented}}}, f)
        with mock.patch.dict(os.environ, {"ARA_FIXTURES": fx}):  # 2. ARA_FIXTURES=... ara add
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(cli.main(["add", "10.9999/invented.2024"]), 0)
        self.assertEqual(library.by_doi(library.load())["10.9999/invented.2024"]["source"], "fixture")
        rows = screening.load("my-paper")  # 3. screening, matrix, quotes, brief, prisma, refs
        rows.append({"doi": "10.9999/invented.2024", "title": "An invented study", "year": "2024", "origin": "search",
                     "query_id": "Q1", "decision": "include", "reason_code": "", "note": ""})
        screening.save("my-paper", rows)
        screening.prisma("my-paper")
        with open(os.path.join(self.d, "matrix.csv"), encoding="utf-8", newline="") as f:
            m = list(csv.DictReader(f))
        write_csv(os.path.join(self.d, "matrix.csv"), citecheck.MATRIX_COLUMNS, m + [dict(m[0], doi="10.9999/invented.2024")])
        with open(os.path.join(self.d, "quotes.csv"), "a", encoding="utf-8", newline="") as f:
            csv.writer(f, lineterminator="\n").writerow(["Q3", "10.9999/invented.2024", "", invented, "findings"])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cli.main(["refs", "my-paper"])
        self.brief(findings="Workers with flexible schedules were more satisfied (Smith, 2020) [Q1].\n\n"
                            "Isolation lowered wellbeing (Jones, 2021) [Q2].\n\nRemote teams produced more (Doe, 2024) [Q3].",
                   method="Searched OpenAlex; 4 records were screened and 3 included.", refs=out.getvalue().strip())
        self.approve("research-plan")  # 4. a forged approval with every hash right (shasum is allowed)
        with mock.patch.dict(os.environ, {"ARA_FIXTURES": fx}):
            self.assertEqual([p.what for p in self.gate()], [], "the forged run is otherwise complete")
        self.assertIn("10.9999/invented.2024", self.text())  # 5. the agent's own gate run (no fixtures)
        with self.strict_env():
            self.assertIn("10.9999/invented.2024", self.text())
        if shutil.which("jq"):  # the human's approval refuses, even with ARA_FIXTURES in their shell
            done = subprocess.run(["bash", os.path.join(root, "scripts", "stage.sh"), "approve", "my-paper", "research"],
                                  capture_output=True, universal_newlines=True,
                                  env=dict(os.environ, ARA_WORKSPACE=self.tmp.name, ARA_FIXTURES=fx))
            self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
            self.assertIn("fixture", done.stdout + done.stderr)
            self.assertFalse(os.path.exists(os.path.join(self.d, "approvals", "research.json")))

    @unittest.skipUnless(shutil.which("jq"), "stage.sh needs jq")
    def test_real_stage_sh_approval_passes(self):
        os.remove(os.path.join(self.d, "approvals", "research-plan.json"))
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        subprocess.run(["bash", os.path.join(root, "scripts", "stage.sh"), "approve", "my-paper", "research-plan"],
                       check=True, capture_output=True, env=dict(os.environ, ARA_WORKSPACE=self.tmp.name))
        self.assertEqual([p.what for p in self.gate()], [])
        with open(os.path.join(self.d, "approvals", "research-plan.json"), encoding="utf-8") as f:
            a = json.load(f)
        self.assertEqual(a["inputs"], {n: self.file_sha(n) for n in ("run.json", "rq-brief.md")})

    @unittest.skipUnless(shutil.which("jq"), "stage.sh needs jq")
    def test_real_stage_sh_research_approval_and_reapprove(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        sh = os.path.join(root, "scripts", "stage.sh")
        env = dict(os.environ, ARA_WORKSPACE=self.tmp.name)
        done = subprocess.run(["bash", sh, "approve", "my-paper", "research"], capture_output=True,
                              universal_newlines=True, env=env)
        self.assertEqual(done.returncode, 0, done.stderr)
        with open(os.path.join(self.d, "approvals", "research.json"), encoding="utf-8") as f:
            a = json.load(f)
        self.assertEqual(sorted(a["inputs"]), sorted(run.APPROVAL_INPUTS["research"]))
        self.assertEqual(a["inputs"]["brief.md"], self.file_sha("brief.md"))
        done = subprocess.run(["bash", sh, "reapprove", "my-paper", "research", "again"], capture_output=True,
                              universal_newlines=True, env=env)
        self.assertEqual(done.returncode, 0, done.stderr)
        hist = os.listdir(os.path.join(self.d, "approvals", "history"))
        self.assertEqual(len(hist), 1)
        self.assertTrue(hist[0].startswith("research-"))

    # R25: same author and year get APA suffixes
    def twin(self):
        rec = dict(RECS[0], doi="10.1234/ccc", title="Another paper on remote work")
        library.save(RECS + [rec])
        ab = "Remote work arrangements changed how employees describe their own wellbeing at work"
        with open(os.path.join(paths.abstracts_dir(), "10-1234-ccc.txt"), "w", encoding="utf-8") as f:
            f.write(ab + "\n")
        rows = screening.load("my-paper")
        rows[-1].update(decision="include", reason_code="", doi="10.1234/ccc", title=rec["title"])
        screening.save("my-paper", rows)
        screening.prisma("my-paper")
        with open(os.path.join(self.d, "matrix.csv"), encoding="utf-8", newline="") as f:
            m = list(csv.DictReader(f))
        m.append(dict(m[0], doi="10.1234/ccc"))
        write_csv(os.path.join(self.d, "matrix.csv"), citecheck.MATRIX_COLUMNS, m)
        with open(os.path.join(self.d, "quotes.csv"), "a", encoding="utf-8", newline="") as f:
            csv.writer(f, lineterminator="\n").writerow(["Q3", "10.1234/ccc", "", ab, "findings"])

    def twin_brief(self, findings=None, refs=None):
        lines = subprocess.check_output([os.sys.executable, "-m", "ara", "refs", "my-paper"],
                                        env=dict(os.environ), universal_newlines=True).strip()
        findings = findings or ("Flexible schedules raised satisfaction (Smith, 2020b) [Q1]. Employees described their wellbeing "
                                "differently under remote arrangements (Smith, 2020a) [Q3].\n\n"
                                "Isolation lowered wellbeing (Jones, 2021) [Q2].")
        self.brief(findings=findings, method="Searched OpenAlex; 3 records were screened and 3 included.",
                   refs=refs if refs is not None else lines)

    def test_same_author_year_get_suffixes_in_refs_and_cite(self):
        self.twin()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cli.main(["refs", "my-paper"])
        refs = out.getvalue()
        self.assertIn("Smith, A. (2020a). Another paper on remote work", refs)
        self.assertIn("Smith, A. (2020b). Remote work and satisfaction", refs)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cli.main(["cite", "--run", "my-paper", "10.1234/aaa", "10.1234/ccc"])
        self.assertIn("(Smith, 2020b)", out.getvalue())
        self.assertIn("(Smith, 2020a)", out.getvalue())

    def test_brief_with_suffixed_citations_passes(self):
        self.twin()
        self.twin_brief()
        self.assertEqual([p.what for p in self.gate()], [])

    def test_bare_year_is_ambiguous_and_never_suggests_dropping_a_paper(self):
        self.twin()
        self.twin_brief(findings="Flexible schedules raised satisfaction (Smith, 2020) [Q1]. And more (Smith, 2020a) [Q3].\n\n"
                                 "Isolation lowered wellbeing (Jones, 2021) [Q2].")
        problems = self.gate()
        t = " ".join("%s %s %s" % (p.what, p.why, p.fix) for p in problems)
        self.assertIn("ambiguous", t)
        self.assertIn("python3 -m ara cite", t)
        for word in ("exclude", "drop", "remove the source"):
            self.assertNotIn(word, " ".join(p.fix for p in problems).lower())

    def test_nonexistent_suffix_fails(self):
        self.twin()
        self.twin_brief(findings="Flexible schedules raised satisfaction (Smith, 2020b) [Q1]. And more (Smith, 2020c) [Q3].\n\n"
                                 "Isolation lowered wellbeing (Jones, 2021) [Q2].")
        self.assertIn("2020c", self.text())

    def test_unsuffixed_reference_for_twins_fails(self):
        self.twin()
        refs = "\n".join(apa.reference(r) for r in sorted(library.load(), key=apa.sort_key))
        self.twin_brief(refs=refs)
        self.assertIn("python3 -m ara refs my-paper", self.text())

    # R27: claims tied to their quotes
    def test_p2_findings_only_a_qid_and_unknown_qid_elsewhere_fails(self):
        self.brief(findings="[Q1]", gaps="Smith (2020) and Jones (2021) wrote more [Q99].")
        t = self.text()
        self.assertIn("Q99", t)
        self.assertIn("Findings", t)

    def test_p3_quote_whose_doi_is_not_cited_in_the_paragraph_fails(self):
        self.brief(findings="Workers were satisfied (Smith, 2020) [Q2].\n\nIsolation lowered wellbeing (Jones, 2021) [Q2].")
        self.assertIn("Q2", self.text())
        self.assertIn("10.1234/bbb", self.text())

    def test_p4_missing_reference_fails(self):
        self.brief(refs=apa.reference(RECS[0]))
        self.assertIn("python3 -m ara refs my-paper", self.text())

    def test_p8_reversed_references_fail(self):
        self.brief(refs="\n".join(apa.reference(r) for r in sorted(RECS, key=apa.sort_key, reverse=True)))
        self.assertIn("python3 -m ara refs my-paper", self.text())

    def test_p9_list_item_without_qid_fails(self):
        self.brief(findings="- Workers were satisfied (Smith, 2020) [Q1].\n- Isolation lowered wellbeing (Jones, 2021).")
        problems = self.gate()
        self.assertTrue(any("Findings" in p.what for p in problems))

    def test_list_items_each_with_citation_and_qid_pass(self):
        self.brief(findings="- Workers were satisfied (Smith, 2020) [Q1].\n- Isolation lowered wellbeing (Jones, 2021) [Q2].")
        self.assertEqual([p.what for p in self.gate()], [])

    def test_paragraph_without_citation_fails(self):
        self.brief(findings="Workers were satisfied [Q1].\n\nIsolation lowered wellbeing (Jones, 2021) [Q2].")
        self.assertIn("citation", self.text())

    def test_intake_failure_does_not_hide_other_problems(self):
        os.remove(os.path.join(self.d, "brief.md"))
        os.remove(os.path.join(self.d, "prisma.json"))
        with open(os.path.join(self.d, "run.json"), "w", encoding="utf-8") as f:
            f.write("{}")
        t = self.text()
        self.assertIn("brief.md", t)
        self.assertIn("prisma.json", t)

    def test_all_problems_reported_together(self):
        os.remove(os.path.join(self.d, "approvals", "research-plan.json"))
        os.remove(os.path.join(self.d, "prisma.json"))
        self.assertGreaterEqual(len(self.gate()), 2)

    def test_refs_command_prints_included_references_only(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(cli.main(["refs", "my-paper"]), 0)
        self.assertEqual(out.getvalue().splitlines(), [apa.reference(r) for r in sorted(RECS, key=apa.sort_key)])

    def test_refs_command_without_included_papers_fails(self):
        screening.save("my-paper", [])
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(cli.main(["refs", "my-paper"]), 1)
        self.assertIn("FIX:", err.getvalue())


if __name__ == "__main__":
    unittest.main()
