"""Test helper: record an approval in the approval ledger, as scripts/stage.sh does (L1). Only under a seam, so no
test writes under the real home folder."""
import json
import os
import time

from ara import ledger, paths, util


def record(slug, name):
    """Write the ledger entry for the current approvals/<name>.json of slug and return its path."""
    if not ledger.seam():
        raise RuntimeError("ledger entries are written in tests only under ARA_FIXTURES or ARA_TEST_MODE=1")
    approval = os.path.join(paths.run_dir(slug), "approvals", name + ".json")
    sha = ledger.file_sha(approval)
    if sha is None:
        raise RuntimeError("cannot record %s: it cannot be read" % approval)
    path = ledger.entry_path(slug, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    entry = {"sha256": sha, "slug": slug, "name": name, "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
             "workspace": ledger.workspace_real()}
    util.write_atomic(path, json.dumps(entry) + "\n", "the ledger entry of %s %s" % (slug, name))
    return path


def archive(slug, name, basename):
    """Move approvals/<name>.json of slug to approvals/history/<basename> and its ledger entry to
    <run ledger folder>/history/<basename>, as scripts/stage.sh reapprove does. Returns the ledger history path."""
    if not ledger.seam():
        raise RuntimeError("ledger entries are moved in tests only under ARA_FIXTURES or ARA_TEST_MODE=1")
    d = os.path.join(paths.run_dir(slug), "approvals")
    os.makedirs(os.path.join(d, "history"), exist_ok=True)
    os.rename(os.path.join(d, name + ".json"), os.path.join(d, "history", basename))
    entry = os.path.join(ledger.run_folder(slug), "history", basename)
    os.makedirs(os.path.dirname(entry), exist_ok=True)
    os.rename(ledger.entry_path(slug, name), entry)
    return entry


def swapped_open(module, path, data):
    """Patch `open` in module only: reading `path` there gives the bytes `data`, while every other reader (the
    ledger's own read included) still finds the file on disk. Models a file swapped between a check and its use."""
    import builtins
    import io
    from unittest import mock

    def fake(file, mode="r", *args, **kwargs):
        if isinstance(file, str) and os.path.abspath(file) == os.path.abspath(path):
            return io.BytesIO(data) if "b" in mode else io.StringIO(data.decode("utf-8"))
        return builtins.open(file, mode, *args, **kwargs)
    return mock.patch.object(module, "open", fake, create=True)
