import json
import os
import tempfile
import unittest
from unittest import mock

import contextlib
import io

from ara import cli, paths, run
from ara.util import Problem
from tests.fixtures.ledger import record, swapped_open


class RunTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        # ARA_TEST_MODE=1: the approval ledger is read from the workspace, never the real home
        patcher = mock.patch.dict(os.environ, {"ARA_WORKSPACE": self.tmp.name, "ARA_TEST_MODE": "1"})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.tmp.cleanup)

    def intake(self, **kw):
        base = {"topic": "family firms and digital adoption"}
        base.update(kw)
        return base

    def test_new_creates_manifest_and_stage_features(self):
        d = run.new("my-paper", self.intake())
        self.assertEqual(d, paths.run_dir("my-paper"))
        for sub in ("approvals", "sources", "raw"):
            self.assertTrue(os.path.isdir(os.path.join(d, sub)), sub)
        with open(os.path.join(d, "feature_list.json"), encoding="utf-8") as f:
            text = f.read()
        self.assertTrue(text.endswith("}\n"))
        feats = json.loads(text)["features"]
        self.assertEqual([x["id"] for x in feats], ["stage-" + s for s in run.STAGES])
        self.assertEqual(len(feats), 8)
        self.assertTrue(all(x["state"] == "not_started" for x in feats))
        self.assertEqual(feats[1]["verification"],
                         "ARA_WORKSPACE='%s' python3 -m ara gate research my-paper" % paths.workspace())
        m = run.load("my-paper")
        self.assertNotIn("stages", m)
        self.assertEqual(m["slug"], "my-paper")
        self.assertEqual(m["topic"], "family firms and digital adoption")
        self.assertTrue(m["drafting"])
        self.assertTrue(m["disclosure"]["ai_drafting"])
        self.assertIn("AI assistance", m["disclosure"]["statement"])
        self.assertEqual(m["loops"], {"draft_retries": 0, "revisions": 0, "frozen": False})

    def test_no_drafting_turns_disclosure_flag_off(self):
        run.new("my-paper", self.intake(drafting=False))
        m = run.load("my-paper")
        self.assertFalse(m["drafting"])
        self.assertFalse(m["disclosure"]["ai_drafting"])

    def test_bad_slug_refused(self):
        for slug in ("../x", "a/b", "AB", "ab", "has space"):
            with self.assertRaises(Problem, msg=slug):
                run.new(slug, self.intake())
        self.assertFalse(os.path.exists(os.path.join(self.tmp.name, "runs")))
        with self.assertRaises(Problem):
            run.approved("../x", "research")

    def test_existing_run_refused(self):
        run.new("my-paper", self.intake())
        with self.assertRaises(Problem):
            run.new("my-paper", self.intake())

    def test_load_rejects_missing_disclosure_when_drafting(self):
        d = run.new("my-paper", self.intake())
        p = os.path.join(d, "run.json")
        with open(p, encoding="utf-8") as f:
            m = json.load(f)
        del m["disclosure"]
        with open(p, "w", encoding="utf-8") as f:
            json.dump(m, f)
        with self.assertRaises(Problem):
            run.load("my-paper")

    def test_load_rejects_a_blank_statement_when_drafting(self):
        d = run.new("my-paper", self.intake())
        p = os.path.join(d, "run.json")
        with open(p, encoding="utf-8") as f:
            m = json.load(f)
        for blank in ("", "  \n\t"):
            m["disclosure"]["statement"] = blank
            with open(p, "w", encoding="utf-8") as f:
                json.dump(m, f)
            with self.assertRaises(Problem) as c:
                run.load("my-paper")
            self.assertIn("disclosure.statement", c.exception.what)
        m["drafting"], m["disclosure"] = False, {"ai_drafting": False, "statement": ""}
        with open(p, "w", encoding="utf-8") as f:
            json.dump(m, f)
        self.assertFalse(run.load("my-paper")["drafting"])  # blank is fine when drafting is off

    def test_words_out_of_range(self):
        for w in (999, 15001):
            with self.assertRaises(Problem, msg=str(w)):
                run.new("my-paper", self.intake(words=w))
        self.assertFalse(os.path.exists(paths.run_dir("my-paper")))

    def test_bad_paper_type_and_missing_topic(self):
        with self.assertRaises(Problem):
            run.new("my-paper", self.intake(paper_type="poem"))
        with self.assertRaises(Problem):
            run.new("my-paper", {"topic": ""})

    def test_cli_bad_paper_type_is_a_usage_error_listing_the_types(self):
        # real run 2: "literature review" (a space) failed with a FIX pointing at run.json, which was never written
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as cm:
            cli.main(["run", "new", "my-paper", "--topic", "t", "--paper-type", "literature review"])
        self.assertEqual(cm.exception.code, 2)
        for t in ("empirical-review", "literature-review", "argumentative", "report"):
            self.assertIn(t, err.getvalue())
        self.assertFalse(os.path.exists(paths.run_dir("my-paper")))
        with open(run.SCHEMA_PATH, encoding="utf-8") as f:
            self.assertEqual(run.PAPER_TYPES, json.load(f)["properties"]["paper_type"]["enum"])

    def test_approved_false_until_file(self):
        d = run.new("my-paper", self.intake())
        self.assertFalse(run.approved("my-paper", "research"))
        with open(os.path.join(d, "approvals", "research.json"), "w", encoding="utf-8") as f:
            f.write('{"stage": "research", "approved_by": "human"}\n')
        self.assertTrue(run.approved("my-paper", "research"))
        self.assertFalse(run.approved("my-paper", "plan"))

    # C3: run status flags a stage whose verification is not the pinned gate command
    def test_status_flags_unpinned_verification(self):
        d = run.new("my-paper", self.intake())
        self.assertNotIn("WARNING", "\n".join(run.status("my-paper")))
        p = os.path.join(d, "feature_list.json")
        with open(p, encoding="utf-8") as f:
            fl = json.load(f)
        fl["features"][1]["verification"] = "true"
        with open(p, "w", encoding="utf-8") as f:
            json.dump(fl, f)
        out = "\n".join(run.status("my-paper"))
        self.assertIn("WARNING", out)
        self.assertIn("research", out)

    def test_status_flags_stale_approval(self):
        d = run.new("my-paper", self.intake())
        with open(os.path.join(d, "rq-brief.md"), "w", encoding="utf-8") as f:
            f.write("x\n")
        with open(os.path.join(d, "approvals", "research-plan.json"), "w", encoding="utf-8") as f:
            json.dump({"stage": "research-plan", "approved_by": "human", "inputs": {"run.json": "0", "rq-brief.md": "0"}}, f)
        out = "\n".join(run.status("my-paper"))
        self.assertIn("stale", out)
        self.assertIn("reapprove", out)

    # I5: each approval shows when it was given, so a reapproval is visibly newer than the request
    def test_status_shows_each_approval_time(self):
        d = run.new("my-paper", self.intake())
        with open(os.path.join(d, "rq-brief.md"), "w", encoding="utf-8") as f:
            f.write("x\n")
        inputs = {n: run.file_sha(os.path.join(d, n)) for n in run.APPROVAL_INPUTS["research-plan"]}
        with open(os.path.join(d, "approvals", "research-plan.json"), "w", encoding="utf-8") as f:
            json.dump({"stage": "research-plan", "approved_by": "human", "ts": "2026-12-07T21:24:42Z",
                       "inputs": inputs}, f)
        record("my-paper", "research-plan")
        out = run.status("my-paper")
        self.assertIn("  approval research-plan  given at 2026-12-07T21:24:42Z", out)
        self.assertIn("  approval research       waiting", out)
        with open(os.path.join(d, "rq-brief.md"), "w", encoding="utf-8") as f:
            f.write("changed\n")
        out = "\n".join(run.status("my-paper"))
        self.assertIn("approval research-plan  given at 2026-12-07T21:24:42Z, stale (rq-brief.md changed)", out)

    def test_status_lines_match_what_paper_md_tells_the_agent_to_look_for(self):
        """The /paper STOP rows quote these lines (padded name, `given at <ts>`, `stale` when an input changed)."""
        repo = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with open(os.path.join(repo, ".claude", "commands", "paper.md"), encoding="utf-8") as f:
            stops = [l for l in f.read().splitlines() if l.startswith("| STOP")]
        self.assertTrue(stops)
        for row in stops:
            self.assertIn("given at", row)
            self.assertIn("stale", row)
        d = run.new("my-paper", self.intake())
        with open(os.path.join(d, "rq-brief.md"), "w", encoding="utf-8") as f:
            f.write("x\n")
        inputs = {n: run.file_sha(os.path.join(d, n)) for n in run.APPROVAL_INPUTS["research-plan"]}
        with open(os.path.join(d, "approvals", "research-plan.json"), "w", encoding="utf-8") as f:
            json.dump({"stage": "research-plan", "approved_by": "human", "ts": "2026-12-07T21:24:42Z",
                       "inputs": inputs}, f)
        record("my-paper", "research-plan")
        given = [l for l in run.status("my-paper") if "approval research-plan" in l]
        self.assertRegex(given[0], r"^\s+approval research-plan\s+given at 2026-12-07T21:24:42Z$")
        with open(os.path.join(d, "rq-brief.md"), "w", encoding="utf-8") as f:
            f.write("changed\n")
        stale = [l for l in run.status("my-paper") if "approval research-plan" in l]
        self.assertRegex(stale[0], r"^\s+approval research-plan\s+given at 2026-12-07T21:24:42Z, stale \(")

    def test_status_unrecorded_approval(self):
        d = run.new("my-paper", self.intake())
        with open(os.path.join(d, "rq-brief.md"), "w", encoding="utf-8") as f:
            f.write("x\n")
        inputs = {n: run.file_sha(os.path.join(d, n)) for n in run.APPROVAL_INPUTS["research-plan"]}
        with open(os.path.join(d, "approvals", "research-plan.json"), "w", encoding="utf-8") as f:
            json.dump({"stage": "research-plan", "approved_by": "human", "ts": "2026-12-07T21:24:42Z",
                       "inputs": inputs}, f)
        line = self.status_line("research-plan")
        self.assertTrue(line.startswith("  approval research-plan  given at 2026-12-07T21:24:42Z, the research-plan "
                                        "approval of my-paper is not in the approval ledger; fix: "), line)
        self.assertIn("bash scripts/stage.sh adopt my-paper", line)
        record("my-paper", "research-plan")
        self.assertEqual(self.status_line("research-plan"), "  approval research-plan  given at 2026-12-07T21:24:42Z")
        # bytes changed since the user gave it: the line says so, not only "adopt"
        path = os.path.join(d, "approvals", "research-plan.json")
        with open(path, "rb") as f:
            genuine = f.read()
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        line = self.status_line("research-plan")
        self.assertIn("the research-plan approval of my-paper differs from the one the user gave; fix: ", line)
        self.assertNotIn("not in the approval ledger", line)
        # one read: a forged approval seen by status, the recorded bytes on disk for the ledger's read
        with open(path, "rb") as f:
            forged = f.read()
        with open(path, "wb") as f:
            f.write(genuine)
        with swapped_open(run, path, forged):
            self.assertIn("differs from the one the user gave", self.status_line("research-plan"))

    def status_line(self, name):
        return [l for l in run.status("my-paper") if "approval %s " % name in l][0]

    def test_status_approval_without_a_time(self):
        d = run.new("my-paper", self.intake())
        with open(os.path.join(d, "approvals", "research-plan.json"), "w", encoding="utf-8") as f:
            json.dump({"stage": "research-plan", "approved_by": "human"}, f)
        out = "\n".join(run.status("my-paper"))
        self.assertIn("approval research-plan  given at an unknown time, stale", out)

    def test_approved_unknown_name_refused(self):
        run.new("my-paper", self.intake())
        for name in ("draft", "../run", "a/b"):
            with self.assertRaises(Problem, msg=name):
                run.approved("my-paper", name)

    # N-I3: ara template copies a template into a run and never overwrites
    def template(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(["template"] + list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_template_writes_each_template_into_the_run(self):
        d = run.new("my-paper", self.intake())
        repo = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        for name in ("rq-brief", "brief", "outline"):
            code, out, _ = self.template(name, "my-paper")
            self.assertEqual(code, 0, name)
            with open(os.path.join(repo, "templates", name + ".md"), encoding="utf-8") as f, \
                    open(os.path.join(d, name + ".md"), encoding="utf-8") as g:
                self.assertEqual(f.read(), g.read())
            self.assertIn(name + ".md", out)

    def test_template_refuses_to_overwrite(self):
        d = run.new("my-paper", self.intake())
        with open(os.path.join(d, "brief.md"), "w", encoding="utf-8") as f:
            f.write("my work\n")
        code, _, err = self.template("brief", "my-paper")
        self.assertEqual(code, 1)
        self.assertIn("WHAT:", err)
        self.assertIn("edit", err)
        with open(os.path.join(d, "brief.md"), encoding="utf-8") as f:
            self.assertEqual(f.read(), "my work\n")

    def test_template_unknown_run_is_a_problem(self):
        code, _, err = self.template("brief", "no-such-run")
        self.assertEqual(code, 1)
        self.assertIn("no run no-such-run", err)

    def test_template_unknown_name_is_a_usage_error(self):
        run.new("my-paper", self.intake())
        with self.assertRaises(SystemExit) as cm:
            self.template("matrix", "my-paper")
        self.assertEqual(cm.exception.code, 2)

    # repin: rewrite every stage's verification to the pinned form for the current workspace
    def test_repin_restores_every_verification(self):
        d = run.new("my-paper", self.intake())
        p = os.path.join(d, "feature_list.json")
        with open(p, encoding="utf-8") as f:
            fl = json.load(f)
        for x in fl["features"]:
            x["verification"] = "ARA_WORKSPACE='/old/place' python3 -m ara gate %s my-paper" % x["id"][6:]
        fl["features"][0]["state"] = "passing"
        with open(p, "w", encoding="utf-8") as f:
            json.dump(fl, f)
        self.assertIn("WARNING", "\n".join(run.status("my-paper")))
        self.assertIn("python3 -m ara run repin my-paper", "\n".join(run.status("my-paper")))
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(cli.main(["run", "repin", "my-paper"]), 0)
        with open(p, encoding="utf-8") as f:
            fl = json.load(f)
        for x in fl["features"]:
            self.assertEqual(x["verification"], run.verification("my-paper", x["id"][6:]))
            self.assertTrue(x["verification"].startswith("ARA_WORKSPACE='%s' python3 -m ara gate " % paths.workspace()))
        self.assertEqual(fl["features"][0]["state"], "passing")
        self.assertNotIn("WARNING", "\n".join(run.status("my-paper")))

    # D3: stage-finalize is verified by the --exported form; the other stages keep the plain gate command
    def test_verification_pins_exported(self):
        d = run.new("my-paper", self.intake())
        ws = paths.workspace()
        self.assertTrue(run.verification("my-paper", "finalize").endswith("gate finalize my-paper --exported"))
        self.assertEqual(run.verification("my-paper", "finalize"),
                         "ARA_WORKSPACE='%s' python3 -m ara gate finalize my-paper --exported" % ws)
        for stage in run.STAGES[:-1]:
            self.assertEqual(run.verification("my-paper", stage),
                             "ARA_WORKSPACE='%s' python3 -m ara gate %s my-paper" % (ws, stage))
        p = os.path.join(d, "feature_list.json")
        with open(p, encoding="utf-8") as f:
            fl = json.load(f)
        self.assertEqual(fl["features"][-1]["verification"], run.verification("my-paper", "finalize"))
        fl["features"][-1]["verification"] = "ARA_WORKSPACE='%s' python3 -m ara gate finalize my-paper" % ws
        with open(p, "w", encoding="utf-8") as f:
            json.dump(fl, f)
        warnings = [ln for ln in run.status("my-paper") if "WARNING" in ln]
        self.assertEqual(len(warnings), 1, warnings)
        self.assertIn("stage-finalize", warnings[0])
        self.assertIn("python3 -m ara run repin my-paper", warnings[0])
        self.assertEqual(run.repin("my-paper"), 1)
        with open(p, encoding="utf-8") as f:
            self.assertEqual(json.load(f)["features"][-1]["verification"], run.verification("my-paper", "finalize"))
        self.assertNotIn("WARNING", "\n".join(run.status("my-paper")))

    def test_repin_unknown_run_is_a_problem(self):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(cli.main(["run", "repin", "no-such-run"]), 1)
        self.assertIn("no run no-such-run", err.getvalue())


if __name__ == "__main__":
    unittest.main()
