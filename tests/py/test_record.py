"""The process record (ara/record.py, decisions F2, F6/D9): process-record.md rendered from the run's files only."""
import json
import os
import re
import shutil
import threading
import unittest
from unittest import mock

from ara import citecheck, integrity, ledger, provenance, record, run, wording
from tests.fixtures import rounds
from tests.fixtures.ledger import archive
from tests.py.test_gate_research import RECS, approve, write_csv
from tests.py.test_review import SLUG, fixture
from tests.py.test_revise import CONCL_2, CONCL_2_NEW, ReviseCase, entries
from tests.py import test_wording

HEADINGS = ["# Process record: Remote work and wellbeing", "## Stages", "## Approvals", "## Integrity checks",
            "## Peer review", "## Revisions", "## Comments answered in wording",
            "## Comments not answered (known limits)", "## Who wrote what",
            "## What was read", "## Model use", "## AI use disclosure", "## Export"]
EXPORTED = "Markdown only (Pandoc not installed): paper-final.md"
OMITTED = "%d replaced approval(s) omitted: not confirmed by the approval ledger."
TRANSCRIPT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "fixtures", "transcript.jsonl")


UNESCAPED_LT = r"(?:^|[^\\])(?:\\\\)*<"  # a '<' after an even run of backslashes (none included) is live


def section(text, heading):
    """The lines under heading, up to the next ## heading."""
    lines = text.split("\n")
    start = lines.index(heading) + 1
    end = next((i for i in range(start, len(lines)) if lines[i].startswith("## ")), len(lines))
    return lines[start:end]


class RecordTest(ReviseCase):
    def setUp(self):
        super().setUp()
        # a raw search file as `ara search --run` writes it: method.facts checks screened searches against raw/
        with open(os.path.join(self.d, "raw", "Q1-1.json"), "w", encoding="utf-8") as f:
            json.dump({"source": "OpenAlex", "query": "one", "filters": [
                "type:article", "has_doi:true", "title_and_abstract.search:one", "from_publication_date:2015-01-01",
                "to_publication_date:2024-12-31"], "retrieved": "2026-01-01", "total_matches": 3, "results": []}, f)

    def finalized(self, **over):
        rounds.finalized(SLUG)
        approve(self.d, "finalize", **over)

    def render(self):
        return record.render(SLUG, EXPORTED)

    def test_render_is_deterministic(self):
        self.finalized()
        self.assertEqual(self.render(), self.render())

    def test_headings_in_order(self):
        self.finalized()
        self.assertEqual([ln for ln in self.render().split("\n") if re.match(r"#{1,2} ", ln)], HEADINGS)
        self.assertIn("Run my-paper", self.render().split("\n")[2])
        self.assertIn("approved for export at 2026-01-01T00:00:00Z", self.render().split("\n")[2])

    def test_stage_rows(self):
        self.finalized()
        rows = section(self.render(), "## Stages")
        for stage in run.STAGES:
            with self.subTest(stage):
                mine = [r for r in rows if r.startswith("| %s |" % stage)]
                self.assertEqual(len(mine), 1, rows)
                result = "exported now" if stage == "finalize" else "not started"
                self.assertTrue(mine[0].startswith("| %s | %s | PASS |" % (stage, result)), mine[0])
        research = next(r for r in rows if r.startswith("| research |"))
        self.assertIn("research-plan at 2026-01-01T00:00:00Z", research)
        self.assertIn("research at 2026-01-01T00:00:00Z", research)
        self.assertIn("no approval at this stage", next(r for r in rows if r.startswith("| draft |")))
        self.assertIn("finalize at 2026-01-01T00:00:00Z", next(r for r in rows if r.startswith("| finalize |")))
        self.assertNotIn("gate", " ".join(rows).lower())  # plain words for the Reader: "check"

    def history(self, name="research", stamp="20260102T000000Z"):
        return os.path.join(self.d, "approvals", "history", "%s-%s.json" % (name, stamp))

    def approval_rows(self):
        return section(self.render(), "## Approvals")

    def omitted(self):
        return [r for r in self.approval_rows() if "omitted" in r]

    def test_approval_history_listed(self):
        self.finalized()
        archive(SLUG, "research", "research-20260102T000000Z.json")
        approve(self.d, "research", ts="2026-01-03T00:00:00Z", note="second look")
        rows = [r for r in section(self.render(), "## Approvals") if r.startswith(("| research |", "| research (replaced) |"))]
        self.assertEqual(len(rows), 2, rows)
        self.assertIn("replaced", rows[0])
        self.assertIn("2026-01-01T00:00:00Z", rows[0])
        self.assertNotIn("replaced", rows[1])
        self.assertIn("2026-01-03T00:00:00Z", rows[1])
        self.assertIn("second look", rows[1])
        # a second archive in the same second gets stage.sh's -<pid> suffix and still sorts after the first
        archive(SLUG, "plan", "plan-20260102T000000Z.json")
        approve(self.d, "plan", ts="2026-01-02T00:00:00Z")
        archive(SLUG, "plan", "plan-20260102T000000Z-4242.json")
        approve(self.d, "plan", ts="2026-01-04T00:00:00Z")
        plans = [r for r in section(self.render(), "## Approvals") if r.startswith("| plan")]
        self.assertEqual([r.split(" | ")[:2] for r in plans], [["| plan (replaced)", "2026-01-01T00:00:00Z"],
                                                               ["| plan (replaced)", "2026-01-02T00:00:00Z"],
                                                               ["| plan", "2026-01-04T00:00:00Z"]])
        stages = section(self.render(), "## Stages")
        self.assertIn("second look", next(r for r in stages if r.startswith("| research |")))
        self.assertEqual(self.omitted(), [])

    def test_history_without_ledger_entry_omitted(self):
        self.finalized()
        os.makedirs(os.path.dirname(self.history()))
        shutil.copy(os.path.join(self.d, "approvals", "research.json"), self.history())  # planted by the assistant
        rows = self.approval_rows()
        self.assertEqual([r for r in rows if "(replaced)" in r], [])
        self.assertEqual(self.omitted(), [OMITTED % 1])

    def test_history_with_other_sha_omitted(self):
        self.finalized()
        archive(SLUG, "research", os.path.basename(self.history()))
        approve(self.d, "research", ts="2026-01-03T00:00:00Z")
        with open(self.history(), "r+", encoding="utf-8") as f:
            data = json.load(f)
            data["note"] = "approved twice"
            f.seek(0)
            f.truncate()
            json.dump(data, f)
        self.assertEqual([r for r in self.approval_rows() if "(replaced)" in r], [])
        self.assertEqual(self.omitted(), [OMITTED % 1])

    def test_history_entry_of_another_run_omitted(self):
        self.finalized()
        entry = archive(SLUG, "research", os.path.basename(self.history()))
        approve(self.d, "research", ts="2026-01-03T00:00:00Z")
        with open(entry, encoding="utf-8") as f:
            good = json.load(f)
        for field, value in (("slug", "other-paper"), ("workspace", "/elsewhere"), ("name", "plan")):
            with self.subTest(field):
                with open(entry, "w", encoding="utf-8") as f:
                    json.dump(dict(good, **{field: value}), f)
                self.assertEqual([r for r in self.approval_rows() if "(replaced)" in r], [])
                self.assertEqual(self.omitted(), [OMITTED % 1])
        with open(entry, "w", encoding="utf-8") as f:
            json.dump(good, f)
        self.assertEqual(len([r for r in self.approval_rows() if "(replaced)" in r]), 1)

    def test_history_read_once(self):
        """The bytes hashed for the ledger are the bytes listed: a file swapped after the check cannot be shown."""
        self.finalized()
        archive(SLUG, "research", os.path.basename(self.history()))
        approve(self.d, "research", ts="2026-01-03T00:00:00Z")
        with open(self.history(), "rb") as f:
            raw = f.read()
        forged = raw.replace(b'"note": ""', b'"note": "forged"')
        self.assertNotEqual(raw, forged)
        real = ledger.history_problem

        def check_then_swap(slug, basename, sha=None):
            got = real(slug, basename, sha)
            with open(self.history(), "wb") as f:  # swapped between the check and its use
                f.write(forged)
            return got
        with mock.patch.object(ledger, "history_problem", check_then_swap):
            text = self.render()
        self.assertNotIn("forged", text)
        self.assertEqual(len([r for r in section(text, "## Approvals") if "(replaced)" in r]), 1)

    def test_history_non_ascii_digits_never_listed(self):
        self.finalized()
        basename = "research-%sT%sZ.json" % ("\u0662\u0660\u0662\u0666\u0660\u0661\u0660\u0662", "\u0660" * 6)
        entry = archive(SLUG, "research", basename)
        approve(self.d, "research", ts="2026-01-03T00:00:00Z")
        self.assertTrue(os.path.isfile(entry))
        self.assertEqual([r for r in self.approval_rows() if "(replaced)" in r], [])

    @unittest.skipUnless(hasattr(os, "mkfifo"), "os.mkfifo is unavailable")
    def test_history_fifo_omitted_promptly(self):
        self.finalized()
        os.makedirs(os.path.dirname(self.history()))
        os.mkfifo(self.history())
        out = []
        t = threading.Thread(target=lambda: out.append(self.render()), daemon=True)
        t.start()
        t.join(20)
        self.assertFalse(t.is_alive(), "render hung on a FIFO in approvals/history")
        self.assertEqual([r for r in section(out[0], "## Approvals") if "omitted" in r], [OMITTED % 1])

    def test_set_aside_never_listed(self):
        self.finalized()
        os.makedirs(os.path.dirname(self.history()))
        aside = os.path.join(self.d, "approvals", "history", "research-set-aside-20260102T000000Z.json")
        shutil.copy(os.path.join(self.d, "approvals", "research.json"), aside)
        rows = self.approval_rows()
        self.assertEqual([r for r in rows if "(replaced)" in r], [])
        self.assertEqual(self.omitted(), [])

    def test_no_history_no_omitted_line(self):
        self.finalized()
        self.assertFalse(os.path.exists(os.path.dirname(self.history())))
        self.assertEqual(self.omitted(), [])

    def test_integrity_verdicts(self):
        self.finalized()
        lines = section(self.render(), "## Integrity checks")
        self.assertIn("- Gate 1: PASS", lines)
        self.assertIn("- Gate 2: PASS", lines)
        for cid, _ in integrity.CHECKS:
            self.assertEqual(len([ln for ln in lines if ln.startswith("| %s |" % cid)]), 1, cid)
        self.assertIn("Regressions since gate 1: none", lines)

    def test_review_rounds(self):
        self.finalized()
        lines = section(self.render(), "## Peer review")
        one = next(i for i, ln in enumerate(lines) if ln.startswith("Round 1: major revision"))
        two = next(i for i, ln in enumerate(lines) if ln.startswith("Round 2: minor revision"))
        self.assertLess(one, two)
        self.assertIn("| r1 | search_method | 1 |", lines[one:two])
        self.assertNotIn("| r1 | search_method | 1 |", lines[two:])

    def test_response_and_delta_counts(self):
        self.finalized()
        n = sum(len(fixture(r)["comments"]) for r in ("journal-fit", "r1", "r2", "r3", "devils-advocate"))
        text = "\n".join(section(self.render(), "## Revisions"))
        self.assertIn("Round 1: 1 changed, %d declined" % (n - 1), text)
        self.assertIn("1 changed, 0 added, 0 removed", text)
        self.assertIn("Round 2: no response was recorded", text)

    def ids(self):
        lines = section(self.render(), "## Comments not answered (known limits)")
        return lines, {m.group(1) for m in (re.match(r"- \*\*(\S+)\*\* ", ln) for ln in lines) if m}

    def test_unanswered_comments(self):
        self.finalized()
        with open(os.path.join(self.d, "review-2", "decision.json"), encoding="utf-8") as f:
            comments = [c for r in json.load(f)["reviews"] for c in r["comments"]]
        lines, ids = self.ids()
        self.assertEqual(ids, {c["id"] for c in comments})
        for c in comments:
            line = next(ln for ln in lines if ln.startswith("- **%s** " % c["id"]))
            self.assertTrue(line.startswith("- **%s** (%s) %s: " % (c["id"], c["severity"], c["location"])), line)
        self.assertIn("not recorded per comment", " ".join(lines))
        self.assertEqual([u["id"] for u in record.unanswered(SLUG)], [c["id"] for c in comments])
        self.assertEqual(set(record.unanswered(SLUG)[0]), {"id", "role", "severity", "location", "text", "reason"})

    def test_unanswered_none_after_round_1_accept(self):
        rounds.decided(SLUG, "accept")
        self.assertEqual(self.cli("integrity", SLUG, "--final")[0], 0)
        approve(self.d, "finalize")
        self.assertEqual(record.unanswered(SLUG), [])
        lines, _ = self.ids()
        self.assertIn("None.", lines)
        self.assertIn("not recorded per comment", " ".join(lines))
        self.assertTrue(any(ln.startswith("Round 1: accept") for ln in section(self.render(), "## Peer review")))
        self.assertIn("No revision was recorded.", section(self.render(), "## Revisions"))

    def test_unanswered_none_after_response_2(self):
        self.frozen_round()
        self.edit(CONCL_2, CONCL_2_NEW)
        self.respond2(entries({"journal-fit-1": ["Conclusion ¶2"]}))
        self.assertEqual(record.unanswered(SLUG), [])
        self.assertIn("None.", self.ids()[0])

    def test_who_wrote_what(self):
        self.finalized()
        with mock.patch("ara.provenance._terminal_answer", return_value="y"):
            provenance.record_many(SLUG, ["Conclusion"], "user")
        rows = [r for r in section(self.render(), "## Who wrote what") if r.startswith("| ") and "---" not in r]
        rows = rows[1:]  # the header row
        self.assertEqual([r.split(" | ")[0][2:] for r in rows], ["Introduction", "Satisfaction", "Isolation",
                                                                  "Conclusion"])
        for r in rows:
            self.assertEqual(r.split(" | ")[1], "the author" if r.startswith("| Conclusion ") else "AI", r)

    def test_what_was_read(self):
        self.finalized()
        mrows = []
        for r in RECS:
            m = {c: "x" for c in citecheck.MATRIX_COLUMNS}
            m.update(doi=r["doi"], evidence_from="full-text" if r["doi"] == "10.1234/aaa" else "abstract",
                     peer_review_confirmed="unknown")
            mrows.append(m)
        write_csv(os.path.join(self.d, "matrix.csv"), citecheck.MATRIX_COLUMNS, mrows)
        text = "\n".join(section(self.render(), "## What was read"))
        for want in ("full text: 1", "abstract only: 1", "title only: 0", "of 2 included", "identified: 3",
                     "excluded: 1 (off topic: 1)"):
            self.assertIn(want, text)

    def test_model_use(self):
        self.finalized()
        self.assertIn("No token measure was recorded.", section(self.render(), "## Model use"))
        with mock.patch.dict(os.environ, {"ARA_FIXTURES": os.path.join(self.tmp.name, "fx.json")}):
            self.cli("cost", SLUG, TRANSCRIPT)  # the fixture by path: accepted only under ARA_FIXTURES
        with open(os.path.join(self.d, "cost.jsonl"), encoding="utf-8") as f:
            line = json.loads(f.read().splitlines()[-1])
        text = "\n".join(section(self.render(), "## Model use"))
        self.assertIn(format(line["tokens"]["total"], ","), text)
        self.assertIn("2,000,000", text)
        self.assertNotIn("No token measure was recorded.", text)

    def test_reader_safe(self):
        self.finalized(note="a|b\x1b[2J ![x](https://e.test/i.png) <!-- c")
        text = self.render()
        self.assertIn("a\\|b\\[2J", text)
        self.assertIn("\\!\\[x\\](https://e.test/i.png) \\<\\!-- c", text)  # no image or link renders
        self.assertNotIn("![", text)
        self.assertNotIn("\x1b", text)
        self.assertIsNone(re.search(r"[0-9a-fA-F]{64}", text))
        self.assertNotIn("<!--", text)
        self.assertIn(run.DEFAULT_STATEMENT, section(text, "## AI use disclosure"))
        self.assertIn(EXPORTED, "\n".join(section(text, "## Export")))

    def run_json(self, **disclosure):
        path = os.path.join(self.d, "run.json")
        with open(path, encoding="utf-8") as f:
            m = json.load(f)
        m["disclosure"].update(disclosure)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(m, f, ensure_ascii=False)

    def test_wording_split(self):
        self.finalized()
        loc = test_wording.WordingTest.wording_edit(self)
        ids = test_wording.WordingTest.ids(self)
        ents = [{"id": ids[0], "action": "wording", "locations": [loc], "text": "Plainer wording."}] + \
            [{"id": i, "action": "not-answered", "text": "needs a new citation"} for i in ids[1:]]
        wording.record(SLUG, test_wording.WordingTest.put(self, {"round": 2, "entries": ents}))
        text = self.render()
        answered = section(text, "## Comments answered in wording")
        first = next(i for i, ln in enumerate(answered) if ln.startswith("- **%s** " % ids[0]))
        self.assertEqual(answered[first + 1], "  - Changed in wording at %s: Plainer wording." % loc)
        lines = section(text, "## Comments not answered (known limits)")
        self.assertEqual(lines[1], record.WORDING_RECORDED)
        self.assertFalse(any(ln.startswith("- **%s** " % ids[0]) for ln in lines))
        for i in ids[1:]:
            at = next(n for n, ln in enumerate(lines) if ln.startswith("- **%s** " % i))
            self.assertEqual(lines[at + 1], "  - Reason: needs a new citation")
        self.assertEqual([u["id"] for u in record.unanswered(SLUG)], ids[1:])
        self.assertEqual({u["reason"] for u in record.unanswered(SLUG)}, {"needs a new citation"})
        got = record.answered_in_wording(SLUG)
        self.assertEqual([a["id"] for a in got], ids[:1])
        self.assertEqual(set(got[0]), {"id", "role", "severity", "location", "text", "locations", "note"})
        self.assertEqual((got[0]["locations"], got[0]["note"]), ([loc], "Plainer wording."))

    def test_no_wording_record_keeps_f2_note(self):
        self.finalized()
        text = self.render()
        self.assertEqual(section(text, "## Comments answered in wording"), ["", record.NO_WORDING, ""])
        self.assertEqual(section(text, "## Comments not answered (known limits)")[1], record.WORDING_PASS)
        self.assertNotIn("  - Reason:", text)
        self.assertEqual({u["reason"] for u in record.unanswered(SLUG)}, {None})
        self.assertEqual(record.answered_in_wording(SLUG), [])

    def test_lt_escaped(self):
        rounds.responded(SLUG)
        fixtures = os.path.join(self.d, "review-fixtures")
        shutil.copytree(rounds.FIXTURES, fixtures)
        path = os.path.join(fixtures, "r1.json")
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        data["comments"][0]["text"] = "<!-- x --> <b>y</b> [z](u)"
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        with mock.patch.object(rounds, "FIXTURES", fixtures):
            rounds.rereviewed(SLUG, "minor")
        rounds._quiet("integrity", SLUG, "--final")
        approve(self.d, "finalize")
        text = self.render()
        self.assertIsNone(re.search(UNESCAPED_LT, text))
        for want in ("\\<\\!-- x", "\\<b>", "\\[z\\]"):  # C4 escapes '!' as well, so the comment is '\<\!--'
            self.assertIn(want, text)

    def test_disclosure_verbatim(self):
        self.finalized()
        statement = "Drafted with AI [Claude]! See <notes> and `x`."
        self.run_json(statement=statement)
        self.assertEqual(section(self.render(), "## AI use disclosure"), ["", "```text", statement, "```", ""])
        fenced = "Wrote ``` in a note."
        self.run_json(statement=fenced)
        self.assertEqual(section(self.render(), "## AI use disclosure"), ["", "````text", fenced, "````", ""])
        self.assertEqual(record.disclosure_block("a ````` b")[0], "``````text")

    def test_finalize_row_exported_now(self):
        self.finalized()
        rows = section(record.render(SLUG, EXPORTED), "## Stages")
        self.assertTrue(any(r.startswith("| finalize | exported now | PASS |") for r in rows), rows)

    def test_model_use_run_total(self):
        self.finalized()
        with open(os.path.join(self.d, "cost.jsonl"), "w", encoding="utf-8") as f:
            for ts, sess, total in (("2026-01-01T00:00:00Z", "a", 100), ("2026-01-02T00:00:00Z", "a", 300),
                                    ("2026-01-03T00:00:00Z", "b", 50)):
                f.write(json.dumps({"ts": ts, "turns": 1, "sessions": [sess], "tokens": {"total": total}}) + "\n")
        lines = section(self.render(), "## Model use")
        self.assertEqual(len([ln for ln in lines if ln.startswith("| 2026-")]), 3, lines)
        self.assertIn("Run total: 350 tokens (the latest measure of each session, added up), against a token cap of",
                      "\n".join(lines))

    def test_backslash_cannot_cancel_an_escape(self):
        self.assertEqual(record._text(r"\[x\](u)"), r"\\\[x\\\](u)")
        self.assertEqual(record._text(r"\<b>"), r"\\\<b>")
        self.assertEqual(record._cell(r"a\|b"), r"a\\\|b")
        self.assertIsNone(re.search(UNESCAPED_LT, record._text(r"\\<b> \<i> <u>")))
        self.assertIsNotNone(re.search(UNESCAPED_LT, r"\\<b>"))  # the check itself counts the run
        self.finalized(note=r"a\|b \[x\](u) \<b>")
        row = next(r for r in section(self.render(), "## Approvals") if r.startswith("| finalize |"))
        self.assertEqual(row.split(" | ")[2], r"a\\\|b \\\[x\\\](u) \\\<b>")
        self.assertEqual(len(re.findall(r"(?<!\\)\|", row.replace("\\\\", ""))), 5, row)  # 4 columns: 5 bars

    def test_model_use_reads_non_utf8_lines(self):
        self.finalized()
        with open(os.path.join(self.d, "cost.jsonl"), "wb") as f:
            f.write(b"\xff\xfe not json\n")
            f.write(json.dumps({"ts": "2026-01-01T00:00:00Z", "turns": 2, "sessions": ["a"],
                                "tokens": {"total": 1234}}).encode() + b"\n")
        lines = section(self.render(), "## Model use")
        self.assertIn("| 2026-01-01T00:00:00Z | 2 | 1,234 |", lines)
        self.assertIn("Run total: 1,234 tokens", "\n".join(lines))
