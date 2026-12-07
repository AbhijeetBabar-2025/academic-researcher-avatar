import os
import unittest
from unittest import mock

from ara import paths
from ara.adapters import openalex
from ara.library import norm_doi
from ara.util import Problem


class PathsTest(unittest.TestCase):
    def test_default_workspace_is_repo_workspace(self):
        with mock.patch.dict(os.environ):
            os.environ.pop("ARA_WORKSPACE", None)
            repo = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
            self.assertEqual(paths.workspace(), os.path.join(repo, "workspace"))
            self.assertEqual(paths.library_path(), os.path.join(repo, "workspace", "library", "refs.json"))

    def test_env_overrides_workspace(self):
        with mock.patch.dict(os.environ, {"ARA_WORKSPACE": "/tmp/ara-ws"}):
            self.assertEqual(paths.workspace(), "/tmp/ara-ws")
            self.assertEqual(paths.run_dir("my-paper"), "/tmp/ara-ws/runs/my-paper")

    def test_run_dir_rejects_traversal(self):
        for slug in ("../x", "a/b", "AB", "ab", "my-paper\n", "my-paper\n../x"):
            with self.assertRaises(Problem, msg=repr(slug)):
                paths.run_dir(slug)

    def test_norm_doi_variants(self):
        for raw in ("https://doi.org/10.1/ABC.", "doi: 10.1/abc", "10.1/abc"):
            self.assertEqual(norm_doi(raw), "10.1/abc")

    def test_abstract_rebuilt_by_word_position(self):
        data = {"results": [{"doi": "https://doi.org/10.1/X", "abstract_inverted_index": {"b": [1, 3], "a": [0], "c": [2]}},
                            {"doi": "https://doi.org/10.1/y", "abstract_inverted_index": None}]}
        got = openalex.results(data)
        self.assertEqual(got[0]["abstract"], "a b c b")
        self.assertEqual(got[1]["abstract"], "")


if __name__ == "__main__":
    unittest.main()
