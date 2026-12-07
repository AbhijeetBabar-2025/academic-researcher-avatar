"""Fail-closed network errors (http.py) and ara imported through a symlink, as stage.sh runs it (H3)."""
import io
import os
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from ara.adapters import http
from ara.util import Problem

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))


class HttpErrorsTest(unittest.TestCase):
    def setUp(self):
        p = mock.patch.dict(os.environ)
        p.start()
        self.addCleanup(p.stop)
        os.environ.pop("ARA_FIXTURES", None)
        s = mock.patch("ara.adapters.http.time.sleep")
        s.start()
        self.addCleanup(s.stop)

    def fails_closed(self, **urlopen):
        with mock.patch("ara.adapters.http.urllib.request.urlopen", **urlopen):
            with self.assertRaises(Problem) as cm:
                http.get_json("https://api.crossref.org/works/10.1/x", "crossref:10.1/x")
        self.assertIn("api.crossref.org", cm.exception.what)
        return cm.exception

    def test_socket_timeout(self):
        self.fails_closed(side_effect=socket.timeout("timed out"))

    def test_connection_reset(self):
        self.fails_closed(side_effect=ConnectionResetError(54, "Connection reset by peer"))

    def test_invalid_json_body(self):
        resp = mock.MagicMock()
        resp.__enter__.return_value = io.BytesIO(b"<html>not json</html>")
        self.fails_closed(return_value=resp)


class SymlinkImportTest(unittest.TestCase):
    def test_repo_files_found_through_a_symlinked_package(self):
        """stage.sh imports ara from a temp dir holding only a symlink to <ROOT>/ara; the PDF worker's .venv and
        templates/run.schema.json must still be found in the real repo."""
        with tempfile.TemporaryDirectory() as tmp:
            os.symlink(os.path.join(ROOT, "ara"), os.path.join(tmp, "ara"))
            code = ("import sys; sys.path.insert(0, sys.argv.pop(1)); import os; from ara import run; "
                    "from ara.adapters import pdf; print(pdf._REPO); print(os.path.isfile(run.SCHEMA_PATH)); "
                    "print(os.path.isfile(pdf._WORKER))")
            out = subprocess.run([sys.executable, "-I", "-S", "-c", code, tmp], cwd=tmp, capture_output=True,
                                 universal_newlines=True, check=True).stdout.split()
        self.assertEqual(out, [ROOT, "True", "True"])


class AraRootTest(unittest.TestCase):
    """stage.sh runs ara from a copy of HEAD in a temp folder and passes the real repo as ARA_ROOT (H5)."""

    def test_pdf_worker_python_from_ara_root(self):
        from ara.adapters import pdf
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, ".venv", "bin"))
            exe = os.path.join(tmp, ".venv", "bin", "python")
            open(exe, "w").close()
            with mock.patch.dict(os.environ, {"ARA_ROOT": tmp}):
                self.assertEqual(pdf.python_exe(), exe)

    def test_workspace_from_ara_root_when_not_pinned(self):
        from ara import paths
        env = {k: v for k, v in os.environ.items() if k != "ARA_WORKSPACE"}
        env["ARA_ROOT"] = "/some/repo"
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertEqual(paths.workspace(), "/some/repo/workspace")
        env["ARA_WORKSPACE"] = "/pinned/ws"
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertEqual(paths.workspace(), "/pinned/ws")


if __name__ == "__main__":
    unittest.main()
