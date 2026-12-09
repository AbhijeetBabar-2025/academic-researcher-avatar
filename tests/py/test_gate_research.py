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

from ara import apa, cli, citecheck, gates, ledger, library, paths, run, screening
from tests.fixtures.ledger import record, swapped_open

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


NOT_IN_LEDGER = "the research-plan approval of %s is not in the approval ledger"


def write_csv(path, cols, rows):
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def _sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def write_approval(d, name, by="human", **over):
    """Write approvals/<name>.json the way stage.sh does, with every hash right (tests forge it directly); a missing
    input is recorded as "", as stage.sh records it. Not recorded in the approval ledger: a forged approval."""
    data = {"stage": name, "approved_by": by, "ts": "2026-01-01T00:00:00Z", "note": "",
            "run_sha256": _sha(os.path.join(d, "run.json")),
            "inputs": {n: _sha(os.path.join(d, n)) if os.path.isfile(os.path.join(d, n)) else ""
                       for n in run.APPROVAL_INPUTS[name]}}
    data.update(over)
    with open(os.path.join(d, "approvals", name + ".json"), "w", encoding="utf-8") as f:
        json.dump(data, f)


def approve(d, name, by="human", **over):
    """write_approval, then record it in the approval ledger as stage.sh does (needs a seam)."""
    write_approval(d, name, by, **over)
    record(os.path.basename(d), name)


def write_brief(d, findings=None, method=None, refs=None, gaps="No long-term studies."):
    refs = refs if refs is not None else "\n".join(apa.reference(r) for r in sorted(RECS, key=apa.sort_key))
    findings = findings or ("Workers with flexible schedules were more satisfied (Smith, 2020) [Q1].\n\n"
                            "Isolation lowered wellbeing (Jones, 2021) [Q2].")
    method = method or "Searched OpenAlex; 3 records were screened and 2 included."
    with open(os.path.join(d, "brief.md"), "w", encoding="utf-8") as f:
        f.write("## Question\nDoes remote work help?\n\n## Method\n%s\n\n## Findings\n%s\n\n"
                "## Gaps\n%s\n\n## References\n%s\n" % (method, findings, gaps, refs))


def make_run(slug="my-paper"):
    """Build, in the current ARA_WORKSPACE, a run whose research gate passes (strict mode too). Returns its folder.
    tests/sh/stage-approve.sh uses it to approve a complete run through scripts/stage.sh."""
    run.new(slug, {"topic": "remote work", "year_from": 2015, "year_to": 2024})
    d = paths.run_dir(slug)
    library.save(RECS)
    os.makedirs(paths.abstracts_dir())
    for doi, text in (("10.1234/aaa", ABS_A), ("10.1234/bbb", ABS_B)):
        with open(os.path.join(paths.abstracts_dir(), doi.replace("/", "-").replace(".", "-") + ".txt"),
                  "w", encoding="utf-8") as f:
            f.write(text + "\n")
    with open(os.path.join(d, "rq-brief.md"), "w", encoding="utf-8") as f:
        f.write("## Question\nx\n## Sub-questions\n- a\n## Inclusion criteria\n- a\n## Exclusion criteria\n- a\n"
                "## Search phrases\n- one\n- two\n- three\n## Years\n2015-2024\n")
    approve(d, "research-plan")
    rows = [{"doi": r["doi"], "title": r["title"], "year": str(r["year"]), "origin": "search", "query_id": "Q1",
             "decision": "include", "reason_code": "", "note": ""} for r in RECS]
    rows.append({"doi": "10.1234/ccc", "title": "Off topic", "year": "2019", "origin": "search", "query_id": "Q1",
                 "decision": "exclude", "reason_code": "OFF_TOPIC", "note": ""})
    screening.save(slug, rows)
    screening.prisma(slug)
    mrows = []
    for r in RECS:
        m = {c: "x" for c in citecheck.MATRIX_COLUMNS}
        m.update(doi=r["doi"], evidence_from="abstract", peer_review_confirmed="unknown")
        mrows.append(m)
    write_csv(os.path.join(d, "matrix.csv"), citecheck.MATRIX_COLUMNS, mrows)
    write_csv(os.path.join(d, "quotes.csv"), ["id", "doi", "page", "quote", "used_for"], [
        {"id": "Q1", "doi": "10.1234/aaa", "page": "", "quote": ABS_A, "used_for": "findings"},
        {"id": "Q2", "doi": "10.1234/bbb", "page": "", "quote": ABS_B, "used_for": "findings"}])
    write_brief(d)
    return d


def stage_env(tmp, **extra):
    """Environment for stage.sh outside git: it always asks at the terminal there (H8), so the test-only ARA_TTY
    (read only with ARA_TEST_MODE=1) answers y."""
    yes = os.path.join(tmp, "tty-yes")
    with open(yes, "w") as f:
        f.write("y\n")
    return dict(os.environ, ARA_WORKSPACE=tmp, ARA_TEST_MODE="1", ARA_TTY=yes, **extra)


def stage_root(tmp):
    """A copy of ara/, scripts/ and templates/ outside git, so stage.sh runs without the dirty-tree check (which
    would refuse while the developer has uncommitted changes) and its result does not depend on the checkout."""
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    dest = os.path.join(tmp, "repo")
    if not os.path.isdir(dest):
        for name in ("ara", "scripts", "templates"):
            shutil.copytree(os.path.join(root, name), os.path.join(dest, name),
                            ignore=shutil.ignore_patterns("__pycache__"))
    return dest


class GateResearchTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p = mock.patch.dict(os.environ, {"ARA_WORKSPACE": self.tmp.name, "ARA_TEST_MODE": "1"})
        p.start()
        self.addCleanup(p.stop)
        os.environ.pop("ARA_FIXTURES", None)  # production behaviour unless a test sets it (make test sets a default)
        self.d = make_run()

    def sha(self):
        return _sha(os.path.join(self.d, "run.json"))

    def file_sha(self, name):
        return _sha(os.path.join(self.d, name))

    def approve(self, name, by="human", **over):
        approve(self.d, name, by, **over)

    def brief(self, findings=None, method=None, refs=None, gaps="No long-term studies."):
        write_brief(self.d, findings, method, refs, gaps)

    def gate(self):
        return gates.run_gate("research", "my-paper")

    def text(self):
        return " | ".join("%s %s %s" % (p.what, p.why, p.fix) for p in self.gate())

    def test_complete_run_passes(self):
        self.assertEqual([p.what for p in self.gate()], [])

    # fix round 1 (M7): a paper included on its title (evidence_from none) has no text, so it cannot back a claim
    def title_only_bbb(self):
        mrows = []
        for r in RECS:
            m = {c: "x" for c in citecheck.MATRIX_COLUMNS}
            m.update(doi=r["doi"], evidence_from="none" if r["doi"] == "10.1234/bbb" else "abstract",
                     peer_review_confirmed="unknown")
            mrows.append(m)
        write_csv(os.path.join(self.d, "matrix.csv"), citecheck.MATRIX_COLUMNS, mrows)
        write_csv(os.path.join(self.d, "quotes.csv"), ["id", "doi", "page", "quote", "used_for"], [
            {"id": "Q1", "doi": "10.1234/aaa", "page": "", "quote": ABS_A, "used_for": "findings"}])

    def test_title_only_paper_cannot_back_a_findings_claim(self):
        self.title_only_bbb()
        self.brief(findings="Workers with flexible schedules were more satisfied (Smith, 2020) [Q1].\n\n"
                            "Isolation lowered wellbeing (Jones, 2021; Smith, 2020) [Q1].")
        ps = [p for p in self.gate() if "10.1234/bbb" in p.what]
        self.assertEqual(len(ps), 1, [p.what for p in self.gate()])
        self.assertIn("Findings", ps[0].what)
        self.assertIn("Method", ps[0].fix)

    def test_title_only_paper_cannot_back_a_gaps_claim(self):
        self.title_only_bbb()
        self.brief(findings="Workers with flexible schedules were more satisfied (Smith, 2020) [Q1].\n\n"
                            "Isolation also mattered (Smith, 2020) [Q1].", gaps="Isolation is unstudied (Jones, 2021).")
        ps = [p for p in self.gate() if "10.1234/bbb" in p.what]
        self.assertEqual(len(ps), 1, [p.what for p in self.gate()])
        self.assertIn("Gaps", ps[0].what)

    def test_title_only_paper_cited_in_method_passes(self):
        self.title_only_bbb()
        self.brief(findings="Workers with flexible schedules were more satisfied (Smith, 2020) [Q1].",
                   method="Searched OpenAlex; 3 records were screened and 2 included; one had no abstract (Jones, 2021).")
        self.assertEqual([p.what for p in self.gate()], [])

    # final review C1: a brief.md heading outside BRIEF_SECTIONS, or a repeated one, would hide text from the checks
    def append_brief(self, text):
        with open(os.path.join(self.d, "brief.md"), "a", encoding="utf-8") as f:
            f.write(text)

    def test_c1_second_findings_section_fails(self):
        self.append_brief("\n## Findings\nRemote work cures burnout in every firm.\n")
        ps = [p for p in self.gate() if "Findings" in p.what]
        self.assertTrue(ps, [p.what for p in self.gate()])
        self.assertTrue(any("more than once" in p.what for p in ps), [p.what for p in ps])

    def test_c1_unknown_discussion_section_fails(self):
        self.append_brief("\n## Discussion\nRemote work cures burnout in every firm.\n")
        ps = [p for p in self.gate() if "'## Discussion'" in p.what]
        self.assertEqual(len(ps), 1, [p.what for p in self.gate()])
        self.assertIn("Findings", ps[0].fix)

    def test_c1_lowercase_findings_heading_fails_and_names_it(self):
        self.append_brief("\n## findings\nRemote work cures burnout in every firm.\n")
        ps = [p for p in self.gate() if "'## findings'" in p.what]
        self.assertEqual(len(ps), 1, [p.what for p in self.gate()])
        self.assertIn("'## Findings'", ps[0].fix)

    def test_c1_heading_with_tab_or_spaces_is_still_a_heading(self):
        self.append_brief("\n##\tFindings\nRemote work cures burnout in every firm.\n")
        self.assertTrue(any("more than once" in p.what for p in self.gate()), [p.what for p in self.gate()])

    def test_c1_second_gaps_section_citing_title_only_paper_fails(self):
        self.title_only_bbb()
        self.brief(findings="Workers with flexible schedules were more satisfied (Smith, 2020) [Q1].",
                   method="Searched OpenAlex; 3 records were screened and 2 included; one had no abstract (Jones, 2021).")
        self.assertEqual([p.what for p in self.gate()], [])
        self.append_brief("\n## Gaps\nIsolation is unstudied (Jones, 2021).\n")
        self.assertTrue(any("Gaps" in p.what and "more than once" in p.what for p in self.gate()),
                        [p.what for p in self.gate()])

    def test_c1_second_references_with_invented_entry_fails(self):
        self.append_brief("\n## References\nFake, A. (2020). An invented paper. Made-up Journal, 1(1), 1-2.\n")
        self.assertTrue(any("References" in p.what and "more than once" in p.what for p in self.gate()),
                        [p.what for p in self.gate()])

    def test_c1_subheadings_stay_allowed(self):
        with open(os.path.join(self.d, "brief.md"), encoding="utf-8") as f:
            text = f.read()
        text = text.replace("## Findings\n", "## Findings\n### Satisfaction\n", 1)
        with open(os.path.join(self.d, "brief.md"), "w", encoding="utf-8") as f:
            f.write(text)
        self.assertEqual([p.what for p in self.gate()], [])

    # final review I4: an alias DOI is stored under Crossref's DOI, so a not-in-library FIX must not loop on ara add
    ALIAS_HINT = "if ara add printed a NOTE that this DOI resolves to another, use that DOI instead"

    def test_i4_not_in_library_fixes_point_at_the_alias_note(self):
        alias = "10.1234/alias"
        with open(os.path.join(self.d, "screening.csv"), encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f))
        rows.append({"doi": alias, "title": "Alias", "year": "2020", "origin": "search", "query_id": "Q1",
                     "decision": "include", "reason_code": "", "note": ""})
        screening.save("my-paper", rows)
        with open(os.path.join(self.d, "matrix.csv"), "a", encoding="utf-8", newline="") as f:
            m = {c: "x" for c in citecheck.MATRIX_COLUMNS}
            m.update(doi=alias, evidence_from="abstract", peer_review_confirmed="unknown")
            csv.DictWriter(f, fieldnames=citecheck.MATRIX_COLUMNS, lineterminator="\n").writerow(m)
        with open(os.path.join(self.d, "quotes.csv"), "a", encoding="utf-8", newline="") as f:
            f.write("Q3,%s,,%s,findings\n" % (alias, ABS_A))
        self.append_brief("\nSee %s.\n" % alias)
        problems = self.gate()
        sites = {"screening": "cannot be counted", "matrix": "matrix.csv line", "quotes": "quote Q3",
                 "brief": "DOI %s is not in the verified library" % alias}
        for site, marker in sorted(sites.items()):
            hit = [p for p in problems if marker in p.what]
            self.assertTrue(hit, (site, [p.what for p in problems]))
            self.assertIn(self.ALIAS_HINT, hit[0].fix, site)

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
        self.assertIn("python3 -m ara template brief my-paper", self.text())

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

    # the approval ledger (L4, L5): an approval stage.sh did not record, or whose bytes changed, is refused
    def test_forged_approval_with_correct_hashes_refused(self):
        os.remove(ledger.entry_path("my-paper", "research-plan"))
        write_approval(self.d, "research-plan")  # every hash right, never recorded
        self.assertEqual([p.what for p in self.gate()], [NOT_IN_LEDGER % "my-paper"])
        t = self.text()
        self.assertIn("stage.sh adopt my-paper", t)
        self.assertIn("stage.sh reapprove my-paper research-plan", t)

    def test_approval_with_entry_removed_refused(self):
        self.approve("research-plan")
        os.remove(ledger.entry_path("my-paper", "research-plan"))
        self.assertEqual([p.what for p in self.gate()], [NOT_IN_LEDGER % "my-paper"])

    def test_approval_swapped_between_reads_refused(self):
        """The gate parses and hashes one read: a forged approval seen by the gate is refused even when the recorded
        bytes are what any other read of the file finds."""
        with open(os.path.join(self.d, "rq-brief.md"), "a", encoding="utf-8") as f:
            f.write("- a fourth phrase\n")  # the recorded approval is now stale
        path = os.path.join(self.d, "approvals", "research-plan.json")
        with open(path, "rb") as f:
            genuine = f.read()
        write_approval(self.d, "research-plan")  # fresh hashes, never recorded
        with open(path, "rb") as f:
            forged = f.read()
        with open(path, "wb") as f:
            f.write(genuine)
        self.assertIn("rq-brief.md changed after", self.text())
        with swapped_open(gates, path, forged):
            whats = [p.what for p in self.gate()]
        self.assertEqual(len(whats), 1, whats)
        self.assertTrue(whats[0].endswith("differs from the one the user gave"), whats)

    def test_gate_without_seam_ignores_workspace_ledger(self):
        """No seam: the ledger is under the passwd home, so an entry only in <ws>/.ara-ledger records nothing."""
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.assertTrue(os.path.isfile(ledger.entry_path("my-paper", "research-plan")))
        with mock.patch("ara.util.pwd.getpwuid", return_value=mock.Mock(pw_dir=home.name)):
            os.environ.pop("ARA_TEST_MODE")  # setUp's patch.dict restores it
            self.assertFalse(ledger.seam())
            problems = self.gate()
        self.assertEqual([p.what for p in problems], [NOT_IN_LEDGER % "my-paper"])
        self.assertIn(os.path.join(home.name, ".local", "share", "ara", "approvals"), problems[0].why)
        self.assertEqual(os.listdir(home.name), [])

    def test_planted_run_copy_refused(self):
        shutil.copytree(self.d, paths.run_dir("my-copy"))
        whats = [p.what for p in gates.run_gate("research", "my-copy")]
        self.assertIn(NOT_IN_LEDGER % "my-copy", whats)

    def test_approval_bytes_changed_refused(self):
        path = os.path.join(self.d, "approvals", "research-plan.json")
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        whats = [p.what for p in self.gate()]
        self.assertEqual(len(whats), 1, whats)
        self.assertTrue(whats[0].endswith("differs from the one the user gave"), whats)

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
        os.remove(ledger.entry_path("my-paper", "research-plan"))
        write_approval(self.d, "research-plan")  # 4. a forged approval with every hash right (shasum is allowed)
        with mock.patch.dict(os.environ, {"ARA_FIXTURES": fx}):
            self.assertEqual([p.what for p in self.gate()], [NOT_IN_LEDGER % "my-paper"],
                             "the approval ledger refuses the forged approval")
            record("my-paper", "research-plan")  # as if the user adopted it: the later layers must still refuse
            self.assertEqual([p.what for p in self.gate()], [], "the forged run is otherwise complete")
        self.assertIn("10.9999/invented.2024", self.text())  # 5. the agent's own gate run (no fixtures)
        with self.strict_env():
            self.assertIn("10.9999/invented.2024", self.text())
        if shutil.which("jq"):  # the human's approval refuses, even with ARA_FIXTURES in their shell
            root = stage_root(self.tmp.name)
            done = subprocess.run(["bash", os.path.join(root, "scripts", "stage.sh"), "approve", "my-paper", "research",
                                   "--yes"],
                                  capture_output=True, universal_newlines=True,
                                  env=stage_env(self.tmp.name, ARA_FIXTURES=fx))
            self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
            self.assertIn("fixture", done.stdout + done.stderr)
            self.assertFalse(os.path.exists(os.path.join(self.d, "approvals", "research.json")))

    @unittest.skipUnless(shutil.which("jq"), "stage.sh needs jq")
    def test_real_stage_sh_approval_passes(self):
        os.remove(os.path.join(self.d, "approvals", "research-plan.json"))
        root = stage_root(self.tmp.name)
        subprocess.run(["bash", os.path.join(root, "scripts", "stage.sh"), "approve", "my-paper", "research-plan"],
                       check=True, capture_output=True, env=stage_env(self.tmp.name))
        self.assertEqual([p.what for p in self.gate()], [])
        with open(os.path.join(self.d, "approvals", "research-plan.json"), encoding="utf-8") as f:
            a = json.load(f)
        self.assertEqual(a["inputs"], {n: self.file_sha(n) for n in ("run.json", "rq-brief.md")})

    @unittest.skipUnless(shutil.which("jq"), "stage.sh needs jq")
    def test_real_stage_sh_research_approval_and_reapprove(self):
        sh = os.path.join(stage_root(self.tmp.name), "scripts", "stage.sh")
        # the live Crossref recheck is replaced through the test-only seam (tests/py/test_verify_live.py tests it)
        env = stage_env(self.tmp.name, ARA_RECHECK_CMD="true")
        done = subprocess.run(["bash", sh, "approve", "my-paper", "research", "--yes"], capture_output=True,
                              universal_newlines=True, env=env)
        self.assertEqual(done.returncode, 0, done.stderr)
        with open(os.path.join(self.d, "approvals", "research.json"), encoding="utf-8") as f:
            a = json.load(f)
        self.assertEqual(sorted(a["inputs"]), sorted(run.APPROVAL_INPUTS["research"]))
        self.assertEqual(a["inputs"]["brief.md"], self.file_sha("brief.md"))
        self.assertIs(a["rechecked"], True)
        done = subprocess.run(["bash", sh, "reapprove", "my-paper", "research", "again", "--yes"], capture_output=True,
                              universal_newlines=True, env=env)
        self.assertEqual(done.returncode, 0, done.stderr)
        hist = os.listdir(os.path.join(self.d, "approvals", "history"))
        self.assertEqual(len(hist), 1)
        self.assertTrue(hist[0].startswith("research-"))

    # I3: the avatar's verify.sh judges a new-format run by its research gate, not by the legacy brief sections
    @unittest.skipUnless(shutil.which("jq"), "verify.sh needs jq")
    def test_avatar_verify_sh_uses_the_research_gate(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        env = dict(os.environ, ARA_WORKSPACE=self.tmp.name)
        sh = [os.path.join(root, "avatars", "academic", "verify.sh"), "--require-report"]
        done = subprocess.run(["bash"] + sh, capture_output=True, universal_newlines=True, env=env)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.brief(findings="Workers were satisfied (Smith, 2020) [Q1].\n\nIsolation hurt (Jones, 2021).")
        done = subprocess.run(["bash"] + sh, capture_output=True, universal_newlines=True, env=env)
        self.assertEqual(done.returncode, 1)
        self.assertIn("cites no quote id", done.stdout + done.stderr)
        self.assertNotIn("Search log", done.stdout + done.stderr)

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

    # N2: the exact output of `ara cite --run` passes the gate, narrative and parenthetical, for multi-word surnames
    def test_cite_output_for_particle_surname_passes_the_gate(self):
        vs = [{"given": "Craig", "family": "Van Slyke"}, {"given": "A", "family": "Lee"}, {"given": "B", "family": "Kim"}]
        recs = [dict(RECS[0], doi="10.1234/vs1", title="Alpha study of telework", year=2022, authors=vs),
                dict(RECS[0], doi="10.1234/vs2", title="Beta study of telework", year=2022, authors=vs)]
        library.save(RECS + recs)
        texts = {"10.1234/vs1": "Telework adoption grew fastest among firms with strong digital infrastructure",
                 "10.1234/vs2": "Managers trusted remote staff more after a year of regular video check ins"}
        for doi, t in texts.items():
            with open(os.path.join(paths.abstracts_dir(), doi.replace("/", "-").replace(".", "-") + ".txt"), "w",
                      encoding="utf-8") as f:
                f.write(t + "\n")
        rows = screening.load("my-paper")
        for r in recs:
            rows.append({"doi": r["doi"], "title": r["title"], "year": "2022", "origin": "search", "query_id": "Q1",
                         "decision": "include", "reason_code": "", "note": ""})
        screening.save("my-paper", rows)
        screening.prisma("my-paper")
        with open(os.path.join(self.d, "matrix.csv"), encoding="utf-8", newline="") as f:
            m = list(csv.DictReader(f))
        write_csv(os.path.join(self.d, "matrix.csv"), citecheck.MATRIX_COLUMNS, m + [dict(m[0], doi=r["doi"]) for r in recs])
        with open(os.path.join(self.d, "quotes.csv"), "a", encoding="utf-8", newline="") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(["Q3", "10.1234/vs1", "", texts["10.1234/vs1"], "findings"])
            w.writerow(["Q4", "10.1234/vs2", "", texts["10.1234/vs2"], "findings"])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cli.main(["cite", "--run", "my-paper", "10.1234/vs1", "10.1234/vs2"])
        cites = {line.split("  |  ")[2]: line.split("  |  ")[:2] for line in out.getvalue().splitlines()}
        (p1, n1), (p2, n2) = cites["10.1234/vs1"], cites["10.1234/vs2"]
        self.assertEqual(n1, "Van Slyke et al. (2022a)")
        refs = io.StringIO()
        with contextlib.redirect_stdout(refs):
            cli.main(["refs", "my-paper"])
        base = "Workers with flexible schedules were more satisfied (Smith, 2020) [Q1].\n\nIsolation lowered wellbeing (Jones, 2021) [Q2]."
        method = "Searched OpenAlex; 5 records were screened and 4 included."
        for f3, f4 in (("As %s found, adoption grew [Q3]." % n1, "%s add that trust grew [Q4]." % n2),
                       ("Adoption grew %s [Q3]." % p1, "Trust grew %s [Q4]." % p2)):
            self.brief(findings="%s\n\n%s\n\n%s" % (base, f3, f4), method=method, refs=refs.getvalue().strip())
            self.assertEqual([p.what for p in self.gate()], [], f3)

    def test_narrative_surnames_with_particles(self):
        known = {"van slyke", "de la cruz", "von neumann", "garcia-lopez", "garcia marquez", "smith"}
        got = citecheck.body_citations("In Van Slyke et al. (2022a), de la Cruz and Smith (2019), von Neumann & Morgenstern "
                                       "(1944), Garcia-Lopez et al. (2021), Garcia Marquez (2018), As Smith (2020)", known)
        self.assertEqual(got, {("van slyke", "2022a"), ("de la cruz", "2019"), ("von neumann", "1944"),
                               ("garcia-lopez", "2021"), ("garcia marquez", "2018"), ("smith", "2020")})

    # real run 2: APA-7 lists works of the same author after one name: (Van Slyke et al., 2022a, 2022b)
    def test_one_author_several_years(self):
        got = citecheck.body_citations("Both held (Van Slyke et al., 2022a, 2022b; Smith, 2020, p. 4). "
                                       "Van Slyke et al. (2022a, 2022b) agree.", {"van slyke", "smith"})
        self.assertEqual(got, {("van slyke", "2022a"), ("van slyke", "2022b"), ("smith", "2020")})

    # real run 2: a DOI with parentheses, 10.9770/jesi.2024.11.4(6), was cut at the '(' group
    def test_doi_with_parentheses(self):
        self.assertEqual(citecheck.DOI_RE.findall("https://doi.org/10.9770/jesi.2024.11.4(6) and (see 10.1234/abc)"),
                         ["10.9770/jesi.2024.11.4(6)", "10.1234/abc"])

    # real run 3: an HTML comment in References (the templates put one there) is not a reference
    def test_split_references_ignores_comments(self):
        _, refs = citecheck.split_references("Body.\n\n## References\n<!-- run: python3 -m ara refs x -->\n"
                                             "Smith, J. (2020). T. https://doi.org/10.1234/aaa\n<!--\nnote\n-->\n")
        self.assertEqual(refs, ["Smith, J. (2020). T. https://doi.org/10.1234/aaa"])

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
