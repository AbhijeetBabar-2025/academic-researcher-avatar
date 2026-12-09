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
