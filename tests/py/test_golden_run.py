"""The golden run (decision F8, PRD acceptance criterion 1): a fixture topic goes from intake to export with no network
and no tokens, produces every ARCHITECTURE §8 artifact and passes every gate; each mutation fails the right check."""
import json
import os
import re
import tempfile
import unittest
from unittest import mock

from ara import finalize, gates, paper, record, review, run
from tests.fixtures import golden_run
from tests.fixtures.docx import needs_pandoc, paragraphs
from tests.fixtures.draft import refs_paper

SLUG = "my-paper"
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
EMPTY = os.path.join(ROOT, "tests", "fixtures", "empty.json")
SECTION8 = (
    ["run.json", "rq-brief.md", "screening.csv", "prisma.json", "matrix.csv", "quotes.csv", "brief.md",
     "outline.md", "paper.md", "provenance.jsonl",
     "integrity-1.json", "integrity-1.md", "integrity-2.json", "integrity-2.md",
     "inbox/packet.json", "inbox/editor.json", "inbox/response-1.json"]
    + ["inbox/%s.json" % r for r in review.ROLES]
    + ["review-%d/%s" % (n, f) for n in (1, 2)
       for f in ["%s.%s" % (r, x) for r in review.ROLES for x in ("json", "md")]
       + ["decision.json", "decision.md", "rejects.jsonl", "paper.md"]]
    + ["response-1.json", "response-1.md", "delta-1.json", "delta-1.md"]
    + ["approvals/%s.json" % a for a in ("research-plan", "research", "plan", "finalize")]
    + ["cost.jsonl", "process-record.md", "paper-final.md", "export.json"])


def _no_network(*args, **kwargs):
    raise AssertionError("the golden run reached the network: urllib.request.urlopen%r" % (args,))


class GoldenRunTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.patches = [mock.patch.dict(os.environ, {"ARA_WORKSPACE": cls.tmp.name, "ARA_FIXTURES": EMPTY}),
                       mock.patch("urllib.request.urlopen", _no_network)]
        for p in cls.patches:
            p.start()
        try:
            cls.d = golden_run.make_exported(SLUG)
        except BaseException:
            cls.tearDownClass()
            raise

    @classmethod
    def tearDownClass(cls):
        for p in reversed(cls.patches):
            p.stop()
        cls.tmp.cleanup()

    def read(self, name):
        with open(os.path.join(self.d, name), encoding="utf-8") as f:
            return f.read()

    def whats(self, problems):
        return "\n".join(p.what for p in problems)

    def test_every_section8_artifact(self):
        for name in SECTION8:
            with self.subTest(name):
                self.assertTrue(os.path.isfile(os.path.join(self.d, name)), name)
        self.assertTrue([n for n in os.listdir(os.path.join(self.d, "raw")) if n.endswith(".json")])
        self.assertTrue(os.path.isdir(os.path.join(self.d, "sources")))
        with self.subTest("paper.docx"):
            needs_pandoc(lambda: self.assertTrue(os.path.isfile(os.path.join(self.d, "paper.docx"))))()

    def test_every_gate_passes(self):
        for name in gates.gate_names():
            with self.subTest(name):
                self.assertEqual(self.whats(gates.run_gate(name, SLUG)), "")
        self.assertEqual(self.whats(finalize.gate_exported(SLUG)), "")

    def test_stages_marked_through_verify_feature(self):
        with open(os.path.join(self.d, "feature_list.json"), encoding="utf-8") as f:
            feats = {x["id"]: x for x in json.load(f)["features"]}
        for stage in run.STAGES:
            with self.subTest(stage):
                self.assertEqual(feats["stage-" + stage]["state"], "passing")
                self.assertEqual(feats["stage-" + stage]["evidence"][-1]["command"], run.verification(SLUG, stage))
        rows = [ln for ln in self.read("process-record.md").splitlines() if ln.startswith("| ")]
        for stage in run.STAGES:  # finalize is verified (--exported) only after the record is written (C5)
            want = "exported now" if stage == "finalize" else "passed"
            with self.subTest("record " + stage):
                self.assertTrue(any(r.startswith("| %s | %s | PASS |" % (stage, want)) for r in rows), rows)

    def test_record_tells_the_story(self):
        text = self.read("process-record.md")
        lines = text.splitlines()
        self.assertTrue(any(ln.startswith("Round 1: major revision") for ln in lines), text)
        self.assertTrue(any(ln.startswith("Round 2: minor revision") for ln in lines), text)
        with open(os.path.join(self.d, "review-2", "decision.json"), encoding="utf-8") as f:
            reviews = json.load(f)["reviews"]
        order = {r: n for n, r in enumerate(review.ROLES)}
        all_ids = [c["id"] for r in sorted(reviews, key=lambda r: order[r["role"]]) for c in r["comments"]]
        self.assertEqual([c["id"] for c in record.answered_in_wording(SLUG)], all_ids[:1])
        unanswered = record.unanswered(SLUG)
        ids = [c["id"] for c in unanswered]
        self.assertTrue(ids)
        self.assertEqual(sorted(ids), sorted(all_ids[1:]))
        self.assertEqual({c["reason"] for c in unanswered}, {golden_run.NOT_ANSWERED})
        tail = text[text.index("## Comments not answered (known limits)"):]
        tail = tail[:tail.index("\n## ", 1)] if "\n## " in tail[1:] else tail
        for i in ids:
            self.assertIn("**%s**" % i, tail)
        self.assertIn("  - Changed in wording at Conclusion ¶2: %s\n" % golden_run.WORDING_NOTE, text)
        self.assertIn("Reason: Needs a new citation", text)
        self.assertNotIn("A. Student", text)

    def test_record_model_use(self):
        text = self.read("process-record.md")
        part = text[text.index("## Model use"):]
        part = part[:part.index("\n## ", 1)] if "\n## " in part[1:] else part
        rows = [ln for ln in part.splitlines() if ln.startswith("| ") and not ln.startswith("| Measured at")]
        self.assertEqual(len(rows), 2, part)
        self.assertIn("Run total: 3,165 tokens", part)

    @needs_pandoc
    def test_golden_docx(self):
        with open(os.path.join(self.d, "paper.docx"), "rb") as f:
            ps = paragraphs(f.read())
        texts = [p["text"] for p in ps]
        statement = run.load(SLUG)["disclosure"]["statement"]
        self.assertEqual(texts[texts.index(paper.DISCLOSURE) + 1], statement)
        self.assertEqual([p["text"] for p in ps if p["style"] == "Bibliography"],
                         [ln.replace("*", "") for ln in refs_paper(SLUG).splitlines()])
        title_page = [p["text"] for p in ps if p["style"] == "TitlePage"]
        self.assertIn("A. Student", title_page)
        self.assertIn("[Instructor name]", title_page)
        self.assertTrue(any(t.startswith("Future studies should follow") for t in texts))
        self.assertFalse(any("Future work should follow" in t for t in texts))


class GoldenMutationTest(unittest.TestCase):
    def edit(self, d, name, old, new):
        path = os.path.join(d, name)
        with open(path, encoding="utf-8") as f:
            text = f.read()
        self.assertIn(old, text)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text.replace(old, new, 1))

    def test_golden_mutations(self):
        # (label, file, old, new): the --exported gate must name the file. The typed reference line is the first line
        # `ara refs --paper` prints, with its year changed.
        mutations = [
            ("a word changed in a quotes.csv quote", "quotes.csv", "higher job satisfaction", "higher work satisfaction"),
            ("a typed reference line changed in paper.md References", "paper.md", None, None),
            ("process-record.md edited", "process-record.md", "## Stages\n", "## Stages (edited)\n"),
            ("a note changed in response-final.json", "response-final.json", golden_run.WORDING_NOTE, "Changed it."),
        ]
        for label, name, old, new in mutations:
            with self.subTest(label), tempfile.TemporaryDirectory() as ws, \
                    mock.patch.dict(os.environ, {"ARA_WORKSPACE": ws, "ARA_FIXTURES": EMPTY}), \
                    mock.patch("urllib.request.urlopen", _no_network):
                d = golden_run.make_exported(SLUG)
                self.assertEqual(finalize.gate_exported(SLUG), [])
                if old is None:
                    old = refs_paper(SLUG).splitlines()[0]
                    new = re.sub(r"\((\d{4})\)", lambda m: "(%d)" % (int(m.group(1)) - 1), old, count=1)
                    self.assertNotEqual(old, new)
                self.edit(d, name, old, new)
                problems = finalize.gate_exported(SLUG)
                self.assertTrue([p for p in problems if name in p.what], [p.what for p in problems])
                if name == "paper.md":
                    draft = gates.run_gate("draft", SLUG)
                    self.assertTrue([p for p in draft if "References" in p.what], [p.what for p in draft])
