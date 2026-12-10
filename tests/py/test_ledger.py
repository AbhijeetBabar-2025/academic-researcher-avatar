import contextlib
import hashlib
import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

from ara import cost, ledger, paths
from ara.util import Problem
from tests.fixtures.ledger import archive, record
from tests.py.test_gate_research import make_run

EMPTY = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "fixtures", "empty.json")
FIX_ADOPT = "bash scripts/stage.sh adopt my-paper"
FIX_REAPPROVE = "bash scripts/stage.sh reapprove my-paper research-plan"


class LedgerTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        self.ws = os.path.join(self.tmp, "ws")
        os.makedirs(self.ws)
        p = mock.patch.dict(os.environ, {"ARA_WORKSPACE": self.ws, "ARA_FIXTURES": EMPTY})
        p.start()
        self.addCleanup(p.stop)
        for k in ("ARA_TEST_MODE", "ARA_LEDGER_DIR", "ARA_ROOT"):
            os.environ.pop(k, None)
        self.d = make_run()

    @contextlib.contextmanager
    def production(self, missing=False):
        """No seam: ARA_FIXTURES and ARA_TEST_MODE popped, HOME and ARA_LEDGER_DIR set (and ignored), passwd home
        <tmp>/pwhome (or no passwd entry when missing)."""
        env = {"HOME": os.path.join(self.tmp, "envhome"), "ARA_LEDGER_DIR": os.path.join(self.tmp, "ignored")}
        pw = {"side_effect": KeyError("uid")} if missing else \
            {"return_value": mock.Mock(pw_dir=os.path.join(self.tmp, "pwhome"))}
        with mock.patch.dict(os.environ, env), mock.patch("ara.util.pwd.getpwuid", **pw):
            os.environ.pop("ARA_FIXTURES", None)
            os.environ.pop("ARA_TEST_MODE", None)
            yield

    def approval(self, name="research-plan"):
        return os.path.join(self.d, "approvals", name + ".json")

    def rewrite_entry(self, **over):
        path = record("my-paper", "research-plan")
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        data.update(over)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f)
        return path

    def write_entry(self):
        """Write the right entry where the current base says, without the helper (production has no seam)."""
        path = ledger.entry_path("my-paper", "research-plan")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"sha256": ledger.file_sha(self.approval()), "slug": "my-paper", "name": "research-plan",
                       "ts": "2026-01-01T00:00:00Z", "workspace": os.path.realpath(self.ws)}, f)
        return path

    def assertDiffers(self, what=None):
        p = ledger.problem("my-paper", "research-plan")
        self.assertIsNotNone(p)
        self.assertTrue(p.what.endswith("differs from the one the user gave"), p.what)
        self.assertIn(FIX_ADOPT, p.fix)
        self.assertIn(FIX_REAPPROVE, p.fix)
        self.assertFalse(ledger.recorded("my-paper", "research-plan"))
        return p

    def test_seam_default_in_workspace(self):
        self.assertTrue(ledger.seam())
        self.assertEqual(ledger.base(), os.path.realpath(self.ws) + "/.ara-ledger")

    def test_seam_ledger_dir(self):
        want = os.path.join(self.tmp, "l")
        with mock.patch.dict(os.environ, {"ARA_LEDGER_DIR": want}):
            self.assertEqual(ledger.base(), want)
            os.environ.pop("ARA_FIXTURES")
            os.environ["ARA_TEST_MODE"] = "1"
            self.assertTrue(ledger.seam())
            self.assertEqual(ledger.base(), want)
        with self.production():
            os.environ["ARA_TEST_MODE"] = "0"
            self.assertFalse(ledger.seam())
            self.assertEqual(ledger.base(), os.path.join(self.tmp, "pwhome", ".local", "share", "ara", "approvals"))

    def test_production_base_from_passwd(self):
        with self.production():
            self.assertFalse(ledger.seam())
            self.assertEqual(ledger.base(), os.path.join(self.tmp, "pwhome", ".local", "share", "ara", "approvals"))

    def test_passwd_missing(self):
        with self.production(missing=True):
            p = ledger.problem("my-paper", "research-plan")
        self.assertIsNotNone(p)
        self.assertTrue(p.what and p.why and p.fix)

    def test_ws_id_is_realpath_hash(self):
        link = os.path.join(self.tmp, "link")
        os.symlink(self.ws, link)
        real = ledger.run_folder("my-paper")
        with mock.patch.dict(os.environ, {"ARA_WORKSPACE": link}):
            self.assertEqual(ledger.run_folder("my-paper"), real)
        want = hashlib.sha256(os.fsencode(os.path.realpath(self.ws))).hexdigest()
        self.assertEqual(os.path.basename(os.path.dirname(real)), want)
        self.assertEqual(os.path.basename(real), "my-paper")

    def test_recorded_after_helper(self):
        path = record("my-paper", "research-plan")
        self.assertEqual(path, ledger.entry_path("my-paper", "research-plan"))
        self.assertIsNone(ledger.problem("my-paper", "research-plan"))
        self.assertTrue(ledger.recorded("my-paper", "research-plan"))

    def test_not_recorded(self):
        entry = ledger.entry_path("my-paper", "research-plan")
        os.remove(entry)  # make_run recorded it
        p = ledger.problem("my-paper", "research-plan")
        self.assertEqual(p.what, "the research-plan approval of my-paper is not in the approval ledger")
        self.assertIn(entry, p.why)
        self.assertIn(FIX_ADOPT, p.fix)
        self.assertIn(FIX_REAPPROVE, p.fix)
        # Under a seam the ledger is in the workspace, so the WHY must not claim the assistant cannot write it.
        self.assertNotIn("outside the repository", p.why)
        self.assertNotIn("cannot write", p.why)
        self.assertIn("test ledger", p.why)

    def test_not_recorded_production_why(self):
        with self.production():
            p = ledger.problem("my-paper", "research-plan")
            entry = ledger.entry_path("my-paper", "research-plan")
        self.assertEqual(p.what, "the research-plan approval of my-paper is not in the approval ledger")
        self.assertIn(entry, p.why)
        self.assertIn("outside the repository where the assistant cannot write", p.why)

    def test_differs_bytes(self):
        record("my-paper", "research-plan")
        with open(self.approval(), encoding="utf-8") as f:
            data = json.load(f)
        with open(self.approval(), "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        p = self.assertDiffers()
        self.assertIn(ledger.file_sha(self.approval()), p.why)

    def test_differs_fields(self):
        for field, value in (("slug", "other-run"), ("workspace", "/elsewhere"), ("name", "plan")):
            self.rewrite_entry(**{field: value})
            self.assertIn(value, self.assertDiffers().why, field)

    def test_differs_not_json(self):
        path = record("my-paper", "research-plan")
        with open(path, "w", encoding="utf-8") as f:
            f.write("not json")
        self.assertDiffers()
        with open(path, "w", encoding="utf-8") as f:
            f.write("[1, 2]")
        self.assertDiffers()

    def test_differs_directory(self):
        path = record("my-paper", "research-plan")
        os.remove(path)
        os.makedirs(path)
        self.assertDiffers()

    def test_unknown_name_refused(self):
        for name in ("../../x", "draft", "a/b", ""):
            with self.assertRaises(Problem, msg=name):
                ledger.entry_path("my-paper", name)
            p = ledger.problem("my-paper", name)
            self.assertIsNotNone(p, name)
            self.assertIn("unknown approval", p.what)
            self.assertFalse(ledger.recorded("my-paper", name))

    def test_unreadable_approval_names_it(self):
        record("my-paper", "research-plan")
        os.remove(self.approval())
        os.makedirs(self.approval())
        p = self.assertDiffers()
        self.assertTrue(p.why.startswith("approvals/research-plan.json cannot be read"), p.why)

    def test_copied_run_refused(self):
        shutil.copytree(paths.run_dir("my-paper"), paths.run_dir("my-copy"))
        self.assertIsNotNone(ledger.problem("my-copy", "research-plan"))

    def test_unsafe_symlink_production(self):
        repo = os.path.join(self.tmp, "repo")
        share = os.path.join(self.tmp, "pwhome", ".local", "share")
        os.makedirs(share)
        link = os.path.join(share, "ara")
        for target, root, env in ((os.path.join(self.ws, "x"), self.ws, {}),
                                  (os.path.join(repo, "y"), repo, {"ARA_ROOT": repo})):
            os.makedirs(target)
            os.symlink(target, link)
            with self.production(), mock.patch.dict(os.environ, env):
                self.write_entry()
                p = ledger.problem("my-paper", "research-plan")
            self.assertIsNotNone(p, target)
            self.assertTrue(p.what.startswith("the approval ledger of my-paper resolves inside"), p.what)
            self.assertIn(os.path.realpath(root), p.what)
            self.assertIn("ls -l ~/.local/share/ara", p.fix)
            os.remove(link)
        # A link elsewhere (dotfiles) is honoured.
        os.makedirs(os.path.join(self.tmp, "dotfiles"))
        os.symlink(os.path.join(self.tmp, "dotfiles"), link)
        with self.production():
            self.write_entry()
            self.assertIsNone(ledger.problem("my-paper", "research-plan"))

    # replaced approvals: approvals/history/<basename> against <run ledger folder>/history/<basename>
    HIST = "research-plan-20260102T000000Z.json"

    def history_file(self, basename=HIST):
        return os.path.join(self.d, "approvals", "history", basename)

    def test_history_recorded(self):
        for basename in (self.HIST, "research-plan-20260102T000000Z-4242.json"):
            record("my-paper", "research-plan")
            entry = archive("my-paper", "research-plan", basename)
            self.assertEqual(entry, os.path.join(ledger.run_folder("my-paper"), "history", basename))
            sha = ledger.file_sha(self.history_file(basename))
            self.assertIsNone(ledger.history_problem("my-paper", basename, sha), basename)
            self.assertIsNotNone(ledger.history_problem("my-paper", basename, "0" * 64), basename)
            shutil.copy(self.history_file(basename), self.approval())

    def test_history_missing_entry(self):
        os.makedirs(os.path.dirname(self.history_file()))
        shutil.copy(self.approval(), self.history_file())
        p = ledger.history_problem("my-paper", self.HIST, ledger.file_sha(self.history_file()))
        self.assertIsNotNone(p)
        self.assertIn(os.path.join(ledger.run_folder("my-paper"), "history", self.HIST), p.why)

    def test_history_fields(self):
        record("my-paper", "research-plan")
        entry = archive("my-paper", "research-plan", self.HIST)
        sha = ledger.file_sha(self.history_file())
        with open(entry, encoding="utf-8") as f:
            good = json.load(f)
        self.assertEqual(good["name"], "research-plan")  # the approval name, not the basename
        for field, value in (("slug", "other-run"), ("workspace", "/elsewhere"), ("name", "plan"),
                             ("name", self.HIST), ("sha256", "0" * 64)):
            with open(entry, "w", encoding="utf-8") as f:
                json.dump(dict(good, **{field: value}), f)
            self.assertIsNotNone(ledger.history_problem("my-paper", self.HIST, sha), field)
        with open(entry, "w", encoding="utf-8") as f:
            f.write(json.dumps(good) + json.dumps(good))  # two documents
        self.assertIsNotNone(ledger.history_problem("my-paper", self.HIST, sha))
        with open(entry, "w", encoding="utf-8") as f:
            json.dump(good, f)
        self.assertIsNone(ledger.history_problem("my-paper", self.HIST, sha))
        self.assertIsNotNone(ledger.history_problem("my-copy", self.HIST, sha))

    def test_history_basename_refused(self):
        record("my-paper", "research-plan")
        archive("my-paper", "research-plan", self.HIST)
        sha = ledger.file_sha(self.history_file())
        for basename in ("research-plan.json", "../research-plan-20260102T000000Z.json", "draft-20260102T000000Z.json",
                         "research-plan-set-aside-20260102T000000Z.json", "research-plan-20260102T000000Z-x.json",
                         "research-plan-20260102T000000Z.json.bak", "research-plan-2026-01-02.json", "", ".",
                         "history/" + self.HIST, "research-plan-%sT%sZ.json" % ("\u0662" * 8, "\u0660" * 6),
                         "research-plan-20260102T000000Z-\u0664\u0662.json"):
            p = ledger.history_problem("my-paper", basename, sha)
            self.assertIsNotNone(p, basename)
            self.assertIn("unknown replaced approval", p.what, basename)

    def test_history_symlink_production(self):
        """A ledger history entry that is a link into the workspace is refused, as a live entry is."""
        with self.production():
            self.write_entry()
            folder = os.path.join(ledger.run_folder("my-paper"), "history")
            os.makedirs(folder)
            os.makedirs(os.path.dirname(self.history_file()))
            shutil.copy(self.approval(), self.history_file())
            sha = ledger.file_sha(self.history_file())
            planted = os.path.join(self.ws, "planted.json")
            with open(planted, "w", encoding="utf-8") as f:
                json.dump({"sha256": sha, "slug": "my-paper", "name": "research-plan", "ts": "2026-01-01T00:00:00Z",
                           "workspace": os.path.realpath(self.ws)}, f)
            os.symlink(planted, os.path.join(folder, self.HIST))
            p = ledger.history_problem("my-paper", self.HIST, sha)
            self.assertIsNotNone(p)
            self.assertIn("resolves inside", p.what)
            os.remove(os.path.join(folder, self.HIST))
            shutil.copy(planted, os.path.join(folder, self.HIST))
            self.assertIsNone(ledger.history_problem("my-paper", self.HIST, sha))

    def test_helper_refuses_without_seam(self):
        with self.production():
            with self.assertRaises(RuntimeError) as ctx:
                record("my-paper", "research-plan")
        self.assertEqual(str(ctx.exception),
                         "ledger entries are written in tests only under ARA_FIXTURES or ARA_TEST_MODE=1")
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "pwhome")))

    def test_cost_home_unchanged(self):
        with self.production():
            self.assertEqual(cost.home(), os.path.join(self.tmp, "pwhome"))
        with mock.patch.dict(os.environ, {"HOME": os.path.join(self.tmp, "envhome")}):
            self.assertEqual(cost.home(), os.path.join(self.tmp, "envhome"))


if __name__ == "__main__":
    unittest.main()
