import hashlib
import json
import os
import tempfile
import textwrap
import unittest
from unittest import mock

from ara import decided, delta, integrity, paper, paths, response, review, revise
from ara.util import Problem
from tests.fixtures import rounds
from tests.fixtures.draft import record_all, write_paper
from tests.fixtures.integrity import golden_text, make_golden
from tests.py.test_review import SLUG, ReviewCase

IDS = ["journal-fit-1", "r1-1", "r1-2", "r1-3", "r2-1", "r3-1", "r3-2", "devils-advocate-1", "devils-advocate-2"]
INTRO_2 = "This review asks what that change did to the wellbeing of workers."
INTRO_2_NEW = "This review asks how that change affected the wellbeing of remote workers."
CONCL_2 = "Future work should follow newcomers over several years."
CONCL_2_NEW = "Future studies should follow remote newcomers over several years."
SAT_1 = "Smith (2020) found that “remote workers reported\nhigher job satisfaction” when they chose their own schedules."
SAT_2 = "In one sample of 1,200 employees, 47% preferred hybrid work (Smith, 2020). <!-- q:Q3 -->"
ISO_1 = "Isolation at home lowered wellbeing among new employees (Jones, 2021). <!-- q:Q2 -->"
ISO_2 = "The COVID-19 period made this isolation visible (Jones, 2021). <!-- q:Q2 -->"


def entries(changed=None):
    """One entry per comment id: declined with a reason, except the ids in changed ({id: [locations]})."""
    changed = changed if changed is not None else {"journal-fit-1": ["Introduction ¶2"]}
    out = []
    for i in IDS:
        if i in changed:
            out.append({"id": i, "action": "changed", "locations": changed[i], "text": "Restated the question."})
        else:
            out.append({"id": i, "action": "declined", "text": "Out of scope for a short review."})
    return out


class ReviseCase(ReviewCase):
    def text(self):
        with open(paper.path(SLUG), encoding="utf-8") as f:
            return f.read()

    def edit(self, old, new, record=True):
        text = self.text()
        self.assertIn(old, text)
        write_paper(SLUG, text.replace(old, new, 1))
        if record:
            record_all(SLUG)

    def put_response(self, data=None, raw=None):
        path = os.path.join(self.inbox, "response-1.json")
        with open(path, "w", encoding="utf-8") as f:
            f.write(raw if raw is not None else json.dumps(data, ensure_ascii=False))
        return path

    def respond(self, ents=None, raw=None, rnd=1):
        return revise.respond(SLUG, self.put_response({"round": rnd, "entries": entries() if ents is None else ents},
                                                      raw))

    def refused(self, ents=None, raw=None, rnd=1):
        with self.assertRaises(Problem) as cm:
            self.respond(ents, raw, rnd)
        for name in ("response-1.json", "response-1.md", "delta-1.json", "delta-1.md"):
            self.assertFalse(os.path.exists(os.path.join(self.d, name)), name)
        return cm.exception

    def read(self, name):
        with open(os.path.join(self.d, name), encoding="utf-8", newline="") as f:
            return f.read()

    def revised(self):
        """Round 1 decided major, Introduction ¶2 reworded and recorded."""
        rounds.decided(SLUG, "major")
        self.edit(INTRO_2, INTRO_2_NEW)

    def respond2(self, ents=None):
        """Record the round-2 response (inbox/response-2.json)."""
        path = os.path.join(self.inbox, "response-2.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"round": 2, "entries": entries() if ents is None else ents}, f, ensure_ascii=False)
        return revise.respond(SLUG, path)

    def frozen_round(self):
        """Round 1 major and answered, round 2 decided major, revise start run for round 2."""
        rounds.responded(SLUG)
        rounds.rereviewed(SLUG, "major")
        revise.start(SLUG)

    def fresh(self):
        """A second golden run in a workspace of its own (make_golden writes the shared library once per workspace)."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = mock.patch.dict(os.environ, {"ARA_WORKSPACE": tmp.name})
        p.start()
        self.addCleanup(p.stop)
        make_golden()


class ReviseTest(ReviseCase):
    def test_decide_writes_the_reviewed_copy(self):
        rounds.decided(SLUG, "major")
        with open(paper.path(SLUG), "rb") as f:
            want = f.read()
        with open(decided.snapshot_path(SLUG, 1), "rb") as f:
            self.assertEqual(f.read(), want)
        self.assertEqual(decided.snapshot_path(SLUG, 1), os.path.join(self.rdir, "paper.md"))
        self.assertEqual(self.decision_data()["paper_sha256"], hashlib.sha256(want).hexdigest())

    def test_snapshot_keeps_bytes(self):
        write_paper(SLUG, "﻿" + self.text().replace("\n", "\r\n"))
        with open(paper.path(SLUG), "rb") as f:
            want = f.read()
        with open(decided.write_snapshot(SLUG, 1), "rb") as f:
            self.assertEqual(f.read(), want)

    def test_start_backfills_copy_for_m5_rounds(self):
        rounds.decided(SLUG, "major")
        snap = decided.snapshot_path(SLUG, 1)
        os.remove(snap)  # a round decided before decide kept the copy
        p = self.refused()
        self.assertIn("review-1/paper.md", p.what)
        self.assertIn("python3 -m ara revise start my-paper", p.fix)
        st = revise.start(SLUG)
        self.assertEqual((st["restored"], st["replaced"]), (True, False))
        self.assertEqual(st["snapshot"], os.path.abspath(snap))
        self.assertEqual((st["round"], st["decision"], st["comments"]), (1, "major", IDS))
        self.assertEqual(integrity._sha_file(snap), self.decision_data()["paper_sha256"])
        self.assertFalse(revise.start(SLUG)["restored"])  # it is kept from now on
        # a copy changed by hand is restored the same way while paper.md is the decided paper
        with open(snap, "a", encoding="utf-8") as f:
            f.write("tampered\n")
        st = revise.start(SLUG)
        self.assertEqual((st["restored"], st["replaced"]), (True, True))
        with open(snap, "a", encoding="utf-8") as f:
            f.write("tampered\n")
        code, out, _ = self.cli("revise", "start", SLUG)
        self.assertEqual(code, 0)
        self.assertIn("WARNING review-1/paper.md differed from the paper the round-1 decision judged and was replaced",
                      out)
        self.assertNotIn("WARNING", self.cli("revise", "start", SLUG)[1])
        # paper.md changed first: start refuses, naming the copy, and asks for no new review
        os.remove(snap)
        self.edit(INTRO_2, INTRO_2_NEW)
        with self.assertRaises(Problem) as cm:
            revise.start(SLUG)
        self.assertIn("review-1/paper.md", cm.exception.what)
        self.assertIn(self.decision_data()["paper_sha256"], cm.exception.fix)
        self.assertIn("python3 -m ara revise start my-paper", cm.exception.fix)
        self.assertIn("reviews and the decision stay", cm.exception.fix)
        self.assertFalse(os.path.exists(snap))

    def test_start_refuses_accept_and_reject(self):
        rounds.decided(SLUG, "accept")
        with self.assertRaises(Problem) as cm:
            revise.start(SLUG)
        self.assertIn("accepted", cm.exception.what)
        self.assertIn("python3 -m ara integrity my-paper --final", cm.exception.fix)
        os.remove(os.path.join(self.rdir, "decision.json"))  # a decided round is closed: undecide it by hand here
        rounds.decided(SLUG, "reject")
        with self.assertRaises(Problem) as cm:
            revise.start(SLUG)
        self.assertEqual(cm.exception.what, decided.rejected(SLUG).what)
        self.assertEqual(self.refused().what, decided.rejected(SLUG).what)

    def test_start_refuses_review_changed_after_decide(self):
        rounds.decided(SLUG, "major")
        path = os.path.join(self.rdir, "r2.json")
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        data["comments"] = []
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        with self.assertRaises(Problem) as cm:
            revise.start(SLUG)
        self.assertIn("review-1/r2.json of my-paper", cm.exception.what)
        self.assertIn("review-1/r2.json of my-paper", self.refused().what)
        self.assertIn("restore review-1/r2.json", cm.exception.fix)
        self.assertNotIn("ara review record", cm.exception.fix)

    def test_start_refuses_before_decide(self):
        with self.assertRaises(Problem) as cm:
            revise.start(SLUG)
        self.assertIn("not decided", cm.exception.what)
        self.assertIn("ara review decide", cm.exception.fix)

    def test_delta_paragraph_level(self):
        before = golden_text()

        def changes(after):
            return [(c["section"], c["kind"], c["before"], c["after"]) for c in delta.compute(before, after)]

        self.assertEqual(delta.compute(before, before), [])
        self.assertEqual(changes(before.replace(INTRO_2, INTRO_2_NEW)),
                         [("Introduction", "changed", "Introduction ¶2", "Introduction ¶2")])
        one = delta.compute(before, before.replace(INTRO_2, INTRO_2_NEW))[0]
        self.assertEqual((one["before_text"], one["after_text"], one["comment_ids"]), (INTRO_2, INTRO_2_NEW, []))
        self.assertEqual(changes(before.replace(CONCL_2, CONCL_2 + "\n\nA new closing paragraph.")),
                         [("Conclusion", "added", None, "Conclusion ¶3")])
        self.assertEqual(changes(before.replace("\n" + CONCL_2 + "\n", "\n")),
                         [("Conclusion", "removed", "Conclusion ¶2", None)])
        link = "The COVID-19 period made this isolation visible (Jones, 2021). <!-- q:Q2 -->"
        self.assertEqual(changes(before.replace(link, link.replace("Q2", "Q1"))),
                         [("Isolation", "changed", "Isolation ¶2", "Isolation ¶2")])
        # two sections with one name are matched by position, so no paragraph is dropped
        twice = before.replace("## Conclusion", "## Isolation")
        self.assertEqual(delta.compute(twice, twice), [])
        self.assertEqual([(c["section"], c["kind"], c["before_text"]) for c in
                          delta.compute(twice, twice.replace(CONCL_2, CONCL_2_NEW))],
                         [("Isolation", "changed", CONCL_2)])
        self.assertEqual(changes(before.replace("# Remote work and wellbeing", "# Remote work and worker wellbeing")),
                         [("Title", "changed", "Title", "Title")])
        # re-wrapping, CRLF and trailing spaces are no change (Review Focus 4)
        wrapped = []
        for ln in before.split("\n"):
            if ln.startswith("#") or len(ln) <= 60:
                wrapped.append(ln + "  ")
            else:
                wrapped += textwrap.wrap(ln, 60, break_long_words=False, break_on_hyphens=False)
        self.assertEqual(delta.compute(before, "\r\n".join(wrapped)), [])

    def test_respond_records_every_id(self):
        self.revised()
        stored = self.respond()
        self.assertEqual([e["id"] for e in stored["entries"]], IDS)
        self.assertEqual(list(stored), ["round", "ts", "paper_before_sha256", "paper_after_sha256", "entries"])
        self.assertEqual(stored["paper_before_sha256"], self.decision_data()["paper_sha256"])
        self.assertEqual(stored["paper_after_sha256"], integrity._sha_file(paper.path(SLUG)))
        self.assertEqual(stored["entries"][1], {
            "id": "r1-1", "role": "r1", "severity": "major",
            "comment": {"location": "Introduction ¶1",
                        "text": "Describe the databases, search strings and date range used to find the studies."},
            "action": "declined", "text": "Out of scope for a short review."})
        self.assertEqual(json.loads(self.read("response-1.json")), stored)
        md = self.read("response-1.md")
        for i in IDS:
            self.assertEqual(md.count("- **%s** (" % i), 1, i)
        lines = md.splitlines()
        k = lines.index("- **r1-1** (major) Introduction ¶1: Describe the databases, search strings and date range "
                        "used to find the studies.")
        self.assertEqual(lines[k + 1], "  - Declined: Out of scope for a short review.")
        k = lines.index("- **journal-fit-1** (minor) Introduction ¶2: State the review question as a question and "
                        "name the target readership.")
        self.assertEqual(lines[k + 1], "  - Changed at Introduction ¶2: Restated the question.")
        d = json.loads(self.read("delta-1.json"))
        self.assertEqual(list(d), ["round", "before_sha256", "after_sha256", "changes"])
        self.assertEqual([(c["after"], c["kind"], c["comment_ids"]) for c in d["changes"]],
                         [("Introduction ¶2", "changed", ["journal-fit-1"])])
        self.assertEqual(self.read("delta-1.md"), delta.markdown(d))
        self.assertEqual(revise.check_response(SLUG, 1), [])
        self.assertEqual(revise.ready(SLUG, 1), [])
        self.assertEqual(revise.after_path(SLUG, 1), paper.path(SLUG))
        # run again before round 2: all four files are replaced
        ents = entries()
        ents[2]["text"] = "Declined: the sample is described in the source."
        self.respond(ents)
        self.assertIn("Declined: the sample is described in the source.", self.read("response-1.md"))
        self.assertEqual(revise.check_response(SLUG, 1), [])

    def test_respond_refusals_name_the_id_or_field(self):
        self.revised()

        def what(ents=None, raw=None, rnd=1):
            return self.refused(ents, raw, rnd).what

        ents = entries()
        del ents[4]
        self.assertIn("no entry for r2-1", what(ents))
        ents = entries()
        del ents[4]
        del ents[2]
        self.assertIn("no entry for r1-2, r2-1", what(ents))
        self.assertIn("r2-1 is answered 2 times", what(entries() + [entries()[4]]))
        for bad in ("r4-1", "r1-99"):
            self.assertIn("%s is not a comment id of round 1" % bad,
                          what(entries() + [{"id": bad, "action": "declined", "text": "No."}]))
        ents = entries()
        ents[5]["text"] = "  "
        self.assertIn("r3-1 has empty text", what(ents))
        ents = entries()
        ents[0]["locations"] = []
        self.assertIn("journal-fit-1 is changed but its locations", what(ents))
        self.assertIn("journal-fit-1 names location \"Results ¶1\", which is not in the paper",
                      what(entries({"journal-fit-1": ["Results ¶1"]})))
        self.assertIn("journal-fit-1 claims a change at Isolation ¶1, but that paragraph is unchanged",
                      what(entries({"journal-fit-1": ["Introduction ¶2", "Isolation ¶1"]})))
        self.assertIn("journal-fit-1 claims a change at Isolation ¶1, but that paragraph is unchanged",
                      what(entries({"journal-fit-1": ["Isolation ¶1"]})))
        self.assertIn("but the title is unchanged", what(entries({"journal-fit-1": ["Title"]})))
        ents = entries()
        ents[1]["note"] = "extra"
        self.assertIn("r1-1 (declined) does not have exactly the keys id, action, text (extra: note)", what(ents))
        ents = entries()
        ents[1]["locations"] = ["Introduction ¶2"]
        self.assertIn("r1-1 (declined)", what(ents))
        ents = entries()
        ents[3]["text"] = "a" * 1001
        self.assertIn("r1-3 text has 1001 characters (at most 1000)", what(ents))
        ents = entries()
        ents[3]["action"] = "ignored"
        self.assertIn("r1-3 has action \"ignored\"", what(ents))
        raw = json.dumps({"round": 1, "entries": entries()})
        self.assertIn("text after the JSON", what(raw=raw + "\nThanks!"))
        self.assertIn("list", what(raw=json.dumps(entries())))
        self.assertIn("round is 2, but the current revise round is 1", what(rnd=2))
        self.assertIn("round is true", what(rnd=True))
        self.assertIn("exactly the keys round, entries", what(raw=json.dumps({"round": 1, "entries": [], "x": 1})))
        # every wrong id is named in one Problem, not only the first
        ents = entries()
        del ents[0]
        p = what(ents + [{"id": "r4-1", "action": "declined", "text": "No."}, entries()[1]])
        for part in ("no entry for journal-fit-1", "r4-1 is not a comment id", "r1-1 is answered 2 times"):
            self.assertIn(part, p)
        # the BOM is accepted
        self.respond(raw="﻿" + raw)

    def test_changed_needs_a_changed_paragraph_or_title(self):
        self.revised()
        self.edit(CONCL_2, CONCL_2_NEW)
        no_place = "names no paragraph or Title that the delta shows changed"
        everyone = {i: ["General"] for i in IDS}
        p = self.refused(entries(everyone)).what
        for i in IDS:
            self.assertIn("%s is changed but %s" % (i, no_place), p)
        p = self.refused(entries({i: ["Introduction", "Conclusion"] for i in IDS})).what
        self.assertIn("r1-1 is changed but %s" % no_place, p)
        self.assertIn("journal-fit-1 is changed but %s" % no_place,
                      self.refused(entries({"journal-fit-1": ["General", "Introduction"]})).what)
        self.assertIn("r1-1 claims a change at Introduction ¶1, but that paragraph is unchanged",
                      self.refused(entries({"r1-1": ["Introduction ¶1", "Introduction ¶2"]})).what)
        # General and section names only add context: the change is linked through the paragraph alone
        self.respond(entries({"journal-fit-1": ["Introduction ¶2", "General", "Conclusion"]}))
        d = json.loads(self.read("delta-1.json"))
        self.assertEqual([(c["after"], c["comment_ids"]) for c in d["changes"]],
                         [("Introduction ¶2", ["journal-fit-1"]), ("Conclusion ¶2", [])])
        self.assertEqual(revise.check_response(SLUG, 1), [])

    def test_changed_at_a_removed_paragraph(self):
        rounds.decided(SLUG, "major")
        self.edit("\n" + CONCL_2 + "\n", "\n")
        self.respond(entries({"r3-1": ["Conclusion ¶2"]}))
        d = json.loads(self.read("delta-1.json"))
        self.assertEqual([(c["kind"], c["before"], c["comment_ids"]) for c in d["changes"]],
                         [("removed", "Conclusion ¶2", ["r3-1"])])
        self.assertIn("- **removed** Conclusion ¶2: claimed by r3-1\n", self.read("delta-1.md"))
        self.assertEqual(revise.check_response(SLUG, 1), [])

    def test_respond_refuses_paper_changed_while_it_ran(self):
        self.revised()
        real = revise.gates.gate_draft

        def edit_then_gate(slug):
            self.edit(CONCL_2, CONCL_2_NEW)
            return real(slug)

        with mock.patch("ara.revise.gates.gate_draft", side_effect=edit_then_gate):
            p = self.refused()
        self.assertIn("paper.md of my-paper changed while ara revise respond ran", p.what)

    def test_respond_refuses_before_its_round_or_after_the_next(self):
        rounds.decided(SLUG, "major")
        os.makedirs(os.path.join(self.d, "review-2"))
        with open(os.path.join(self.d, "review-2", "r2.json"), "w", encoding="utf-8") as f:
            f.write("{}")
        p = self.refused()
        self.assertIn("round 2 of my-paper has started: r2 recorded", p.what)

    def test_respond_refuses_unrecorded_provenance(self):
        rounds.decided(SLUG, "major")
        self.edit(INTRO_2, INTRO_2_NEW, record=False)
        p = self.refused()
        self.assertTrue(p.what.startswith("draft gate: "), p.what)
        self.assertIn("Introduction", p.what)
        self.assertIn("ara draft record", p.fix)

    def test_respond_refuses_removed_disclosure(self):
        rounds.decided(SLUG, "major")
        stmt = "Parts of the text were drafted with AI assistance (Claude) under the author's direction and " \
               "checked against the cited sources.\n"
        self.edit(stmt, "")
        # the removed paragraph is named by its location in review-1/paper.md
        p = self.refused(entries({"journal-fit-1": ["AI Use Disclosure ¶1"]}))
        self.assertIn("draft gate: ", p.what)
        self.assertIn(paper.DISCLOSURE, p.what)

    def test_respond_refuses_new_integrity_failure(self):
        rounds.decided(SLUG, "major")
        self.edit("47% preferred hybrid work (Smith, 2020).",
                  "47% preferred hybrid work and 63% worked longer hours (Smith, 2020).")
        p = self.refused(entries({"journal-fit-1": ["Satisfaction ¶2"]}))
        self.assertIn("NUMBER_IN_QUOTE Satisfaction ¶2", p.what)
        self.assertIn("63%", p.what)

    def test_control_characters_in_response_text(self):
        self.revised()
        ents = entries()
        ents[0]["text"] = "Restated\x1b[2J the\tquestion\nas a question."
        self.respond(ents)
        md = self.read("response-1.md")
        self.assertNotIn("\x1b", md)
        self.assertIn("  - Changed at Introduction ¶2: Restated[2J the question as a question.\n", md)
        self.assertEqual(json.loads(self.read("response-1.json"))["entries"][0]["text"], ents[0]["text"])

    def test_delta_md_lists_claiming_ids(self):
        self.revised()
        self.edit(CONCL_2, CONCL_2_NEW)
        self.respond(entries({"r1-1": ["Conclusion ¶2"], "r3-2": ["Conclusion ¶2", "Conclusion"]}))
        md = self.read("delta-1.md")
        self.assertIn("- **changed** Conclusion ¶2: claimed by r1-1, r3-2\n", md)
        self.assertIn("- **changed** Introduction ¶2: unclaimed\n", md)
        self.assertIn("  - Before: %s\n  - After: %s\n" % (CONCL_2, CONCL_2_NEW), md)

    def test_check_response_finds_stale_and_edited_files(self):
        self.revised()
        self.assertEqual(revise.check_response(SLUG, 1)[0].what,
                         "response-1.json of my-paper is missing: the round-1 comments are not answered")
        self.respond()
        for name in ("delta-1.json", "delta-1.md", "response-1.md"):
            path = os.path.join(self.d, name)
            with open(path, encoding="utf-8") as f:
                good = f.read()
            with open(path, "w", encoding="utf-8") as f:
                f.write(good.replace("Introduction ¶2", "Introduction ¶1"))
            self.assertIn(name, revise.check_response(SLUG, 1)[0].what)
            with open(path, "w", encoding="utf-8") as f:
                f.write(good)
        stored = json.loads(self.read("response-1.json"))
        stored["entries"][1]["severity"] = "minor"
        with open(os.path.join(self.d, "response-1.json"), "w", encoding="utf-8") as f:
            json.dump(stored, f)
        self.assertIn("changed after ara revise respond", revise.check_response(SLUG, 1)[0].what)
        self.respond()
        self.edit(CONCL_2, CONCL_2_NEW)
        p = revise.check_response(SLUG, 1)
        self.assertIn("stale: paper.md changed", p[0].what)
        self.assertIn("ara revise respond", p[0].fix)

    def test_locations_match_review_packet(self):
        self.assertEqual(response.locations(paper.read(SLUG)), review.locations(SLUG))

    def test_cli(self):
        rounds.decided(SLUG, "major")
        code, out, _ = self.cli("revise", "start", SLUG)
        self.assertEqual(code, 0)
        self.assertIn("comments to answer (9): journal-fit-1, r1-1", out)
        self.assertNotIn("frozen", out)
        self.assertIn("next: ", out)
        self.assertEqual(json.loads(self.cli("revise", "start", SLUG, "--json")[1])["round"], 1)
        self.edit(INTRO_2, INTRO_2_NEW)
        code, out, _ = self.cli("revise", "delta", SLUG)
        self.assertEqual(code, 0)
        self.assertIn("- **changed** Introduction ¶2: unclaimed", out)
        self.assertEqual(len(json.loads(self.cli("revise", "delta", SLUG, "--json")[1])["changes"]), 1)
        self.assertFalse(os.path.exists(os.path.join(self.d, "delta-1.json")))
        code, out, err = self.cli("revise", "respond", SLUG, self.put_response({"round": 1, "entries": entries()}))
        self.assertEqual(code, 0, err)
        self.assertIn("recorded response-1 of my-paper: 1 changed, 8 declined", out)
        code, _, err = self.cli("revise", "respond", SLUG, self.put_response(raw="[]"))
        self.assertEqual(code, 1)
        self.assertIn("WHAT: the response in", err)

    def where(self):
        st = revise.state(SLUG)
        return st["next"], st["round"], st["decision"], (st["loops"]["revisions"], st["loops"]["frozen"])

    def test_state_walk(self):
        self.assertEqual(self.where(), ("review", 1, None, (0, False)))
        rounds.decided(SLUG, "major")
        self.assertEqual(self.where(), ("start", 1, "major", (0, False)))
        self.assertIsNone(revise.final_copy(SLUG))
        revise.start(SLUG)
        self.edit(INTRO_2, INTRO_2_NEW)  # the revision has begun: paper.md differs from review-1/paper.md
        self.assertEqual(self.where(), ("respond", 1, "major", (0, False)))
        self.respond()
        self.assertEqual(self.where(), ("review", 2, None, (1, False)))
        rounds.rereviewed(SLUG, "major")
        self.assertEqual(self.where(), ("start", 2, "major", (1, True)))
        self.assertEqual(revise.final_copy(SLUG), os.path.join(self.d, "review-2", "paper.md"))
        revise.start(SLUG)
        self.edit(CONCL_2, CONCL_2_NEW)
        self.assertEqual(self.where(), ("respond", 2, "major", (1, True)))
        self.respond2(entries({"journal-fit-1": ["Conclusion ¶2"]}))
        self.assertEqual(self.where(), ("integrity-2", 2, "major", (2, True)))
        st = revise.state(SLUG)
        self.assertEqual(st["paths"], {
            "review_dir": os.path.join(self.d, "review-2"), "packet": os.path.join(self.inbox, "packet.json"),
            "inbox": os.path.join(self.inbox, "response-2.json"), "response": os.path.join(self.d, "response-2.json"),
            "delta": os.path.join(self.d, "delta-2.json"), "integrity": os.path.join(self.d, "integrity-2.json")})
        with open(os.path.join(self.d, "integrity-2.json"), "w", encoding="utf-8") as f:
            json.dump({"verdict": "PASS", "paper_sha256": integrity._sha_file(paper.path(SLUG))}, f)
        self.assertEqual(self.where(), ("done", 2, "major", (2, True)))
        self.edit(CONCL_2_NEW, CONCL_2)  # a later edit makes the gate-2 report stale
        self.assertEqual(self.where(), ("integrity-2", 2, "major", (2, True)))
        # round 1 accept: straight to gate 2
        self.fresh()
        rounds.decided(SLUG, "accept")
        self.assertEqual(self.where(), ("integrity-2", 1, "accept", (0, False)))
        self.assertEqual(revise.final_copy(SLUG), decided.snapshot_path(SLUG, 1))
        # round 2 minor: gate 2, with no response-2
        self.fresh()
        rounds.responded(SLUG)
        rounds.rereviewed(SLUG, "minor")
        self.assertEqual(self.where(), ("integrity-2", 2, "minor", (1, False)))
        self.assertEqual(revise.final_copy(SLUG), decided.snapshot_path(SLUG, 2))
        # reject: the run ends
        self.fresh()
        rounds.decided(SLUG, "reject")
        self.assertEqual(self.where(), ("stopped", 1, "reject", (0, False)))
        self.assertIsNone(revise.final_copy(SLUG))

    def test_loop_cap_revisions_never_exceed_2(self):
        self.frozen_round()
        self.edit(CONCL_2, CONCL_2_NEW)
        self.respond2(entries({"journal-fit-1": ["Conclusion ¶2"]}))
        self.assertEqual(revise.loops(SLUG), {"revisions": 2, "frozen": True})
        with self.assertRaises(Problem) as cm:
            revise.start(SLUG)
        self.assertIn("loop cap", cm.exception.what)
        self.assertIn("python3 -m ara integrity my-paper --final", cm.exception.fix)
        code, _, err = self.cli("revise", "start", SLUG)
        self.assertEqual(code, 1)
        self.assertIn("loop cap", err)

    def test_round2_minor_or_accept_goes_to_gate_2(self):
        # D2: a round-2 minor or accept has no response-2; start, delta and respond name gate 2
        for verdict in ("minor", "accept"):
            with self.subTest(verdict):
                if verdict == "accept":
                    self.fresh()
                    self.inbox = os.path.join(paths.run_dir(SLUG), "inbox")
                rounds.responded(SLUG)
                rounds.rereviewed(SLUG, verdict)
                for call in (lambda: revise.start(SLUG), lambda: revise.preview(SLUG), lambda: self.respond2()):
                    with self.assertRaises(Problem) as cm:
                        call()
                    self.assertIn("round 2 of my-paper", cm.exception.what)
                    self.assertIn("integrity gate 2", cm.exception.why)
                    self.assertIn("python3 -m ara integrity my-paper --final", cm.exception.fix)
                self.assertFalse(os.path.exists(os.path.join(paths.run_dir(SLUG), "response-2.json")))

    def test_freeze_allows_wording_and_citation_form(self):
        before = golden_text()
        for after in (before.replace(INTRO_2, INTRO_2_NEW),
                      before.replace("# Remote work and wellbeing", "# Remote work and worker wellbeing"),
                      before.replace(SAT_1, "Remote workers reported “higher job satisfaction” when they chose their "
                                            "own schedules (Smith, 2020)."),
                      before.replace("## Conclusion", "## Conclusions"),
                      before.replace("\n", "\r\n")):
            self.assertNotEqual(after, before)
            self.assertEqual(delta.freeze_problems(SLUG, before, after), [], after[:80])

    def test_freeze_refuses(self):
        before = golden_text()
        method = before.replace(INTRO_2, INTRO_2 + " <!-- ara:method -->")
        head, rest = before.split("## Satisfaction\n", 1)
        body, tail = rest.split("\n## Isolation", 1)
        one, two = body.strip("\n").split("\n\n")
        swapped = "%s## Satisfaction\n%s\n\n%s\n\n## Isolation%s" % (head, two, one, tail)
        cases = [
            ("an added quote link", before, before.replace(ISO_2, ISO_2 + " <!-- q:Q1 -->"), "Isolation ¶2"),
            ("a removed citation", before, before.replace("(Jones, 2021; Smith, 2020)", "(Smith, 2020)"),
             "Conclusion ¶1"),
            ("a new number", before, before.replace(INTRO_2, INTRO_2.replace("workers", "1,200 workers")),
             "Introduction ¶2"),
            ("a changed number", before, before.replace("47% preferred", "48% preferred"), "Satisfaction ¶2"),
            ("a paragraph added", before, before.replace(CONCL_2, CONCL_2 + "\n\nA new closing paragraph."),
             "Conclusion ¶3"),
            ("two paragraphs swapped", before, swapped, "Satisfaction ¶1"),
            ("a paragraph split in two", before, before.replace(ISO_1 + "\n", ISO_1 + "\n\n"), "Isolation ¶1"),
            ("a method marker removed", method, before, "Introduction ¶2"),
        ]
        for name, old, new, where in cases:
            with self.subTest(name):
                self.assertNotEqual(old, new)
                problems = delta.freeze_problems(SLUG, old, new)
                self.assertEqual(len(problems), 1, [p.what for p in problems])
                self.assertTrue(problems[0].what.startswith("content is frozen"), problems[0].what)
                self.assertIn(where, problems[0].what)
                self.assertEqual(problems[0].fix, delta.FREEZE_FIX)

    def test_round2_major_response_is_frozen(self):
        self.frozen_round()
        self.edit(CONCL_2, CONCL_2 + "\n\nA new closing paragraph.")
        with self.assertRaises(Problem) as cm:
            self.respond2(entries({"journal-fit-1": ["Conclusion ¶3"]}))
        self.assertTrue(cm.exception.what.startswith("content is frozen"), cm.exception.what)
        self.assertIn("Conclusion ¶3", cm.exception.what)
        self.assertEqual(cm.exception.fix, delta.FREEZE_FIX)
        for name in ("response-2.json", "response-2.md", "delta-2.json", "delta-2.md"):
            self.assertFalse(os.path.exists(os.path.join(self.d, name)), name)
        self.assertIn("frozen: %s\n" % delta.FREEZE_FIX, self.cli("revise", "start", SLUG)[1])

    def test_cli_revise_status_json(self):
        rounds.decided(SLUG, "major")
        code, out, err = self.cli("revise", "status", SLUG, "--json")
        self.assertEqual(code, 0, err)
        st = json.loads(out)
        self.assertEqual(sorted(st), ["decision", "loops", "next", "paths", "round"])
        self.assertEqual((st["round"], st["decision"], st["next"]), (1, "major", "start"))
        self.assertEqual(st["loops"], {"revisions": 0, "frozen": False})
        self.assertTrue(all(os.path.isabs(v) for v in st["paths"].values()), st["paths"])
        code, out, _ = self.cli("revise", "status", SLUG)
        self.assertEqual(code, 0)
        self.assertIn("round: 1 of 2 (decision: major)\n", out)
        self.assertIn("next: python3 -m ara revise start my-paper\n", out)
        self.edit(INTRO_2, INTRO_2_NEW)
        out = self.cli("revise", "status", SLUG)[1]
        self.assertIn("next: python3 -m ara revise respond my-paper %s\n" % os.path.join(self.inbox, "response-1.json"),
                      out)


if __name__ == "__main__":
    unittest.main()
