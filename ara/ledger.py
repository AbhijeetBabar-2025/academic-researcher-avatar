"""The approval ledger, read side. scripts/stage.sh records each approval the user gives as
<base>/<ws-id>/<slug>/<name>.json, outside the repository where the assistant cannot write (L1-L5)."""
import hashlib
import json
import os
import re

from ara import paths, run, util
from ara.util import Problem

FIELDS = ("slug", "name", "workspace")
# stage.sh reapprove archives <name>.json as history/<name>-<UTC time>.json, or ...-<pid>.json when that name was taken
HISTORY = re.compile(r"(.+)-[0-9]{8}T[0-9]{6}Z(?:-[0-9]+)?\.json")


def seam():
    """True in tests only: ARA_TEST_MODE=1 or ARA_FIXTURES. Only here does ara read ARA_TEST_MODE."""
    return os.environ.get("ARA_TEST_MODE") == "1" or bool(os.environ.get("ARA_FIXTURES"))


def workspace_real():
    return os.path.realpath(paths.workspace())


def base():
    """<passwd home>/.local/share/ara/approvals; HOME and XDG_* are never read (L3). Under a seam it is
    ARA_LEDGER_DIR, else <workspace realpath>/.ara-ledger."""
    if seam():
        d = os.environ.get("ARA_LEDGER_DIR")
        return os.path.abspath(d) if d else os.path.join(workspace_real(), ".ara-ledger")
    try:
        home = util.passwd_home()
    except KeyError:
        raise Problem("cannot find your home folder",
                      "the approval ledger lives under the home folder of user id %d, which has no password entry, "
                      "so no approval can be checked against it" % os.getuid(),
                      "run the assistant as a user with a password entry (a normal login account), then try again")
    return os.path.join(home, ".local", "share", "ara", "approvals")


def run_folder(slug):
    """<base>/<ws-id>/<slug>, where ws-id is the sha-256 of the workspace realpath (L2)."""
    paths.run_dir(slug)  # checks the slug
    ws_id = hashlib.sha256(os.fsencode(workspace_real())).hexdigest()
    return os.path.join(base(), ws_id, slug)


def entry_path(slug, name):
    """<run_folder>/<name>.json; a name that is not one of run.APPROVALS is a Problem (it could leave the folder)."""
    if name not in run.APPROVALS:
        raise Problem("unknown approval %r" % name, "approvals are: %s" % ", ".join(sorted(run.APPROVALS)),
                      "use one of those names")
    return os.path.join(run_folder(slug), name + ".json")


def file_sha(path):
    """The sha-256 hex of a file's bytes, or None when it cannot be read."""
    try:
        with open(path, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()
    except OSError:
        return None


def _repo_root():
    if os.environ.get("ARA_ROOT"):
        return os.path.realpath(os.environ["ARA_ROOT"])
    return os.path.dirname(os.path.dirname(os.path.realpath(__file__)))


def _inside(path, root):
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)


def _fix(slug, name):
    return ("stop and ask the user to run in their own terminal: bash scripts/stage.sh adopt %s (an approval given "
            "before the ledger existed, or a moved workspace), or bash scripts/stage.sh reapprove %s %s"
            % (slug, slug, name))


def history_path(slug, basename):
    """(name, <run_folder>/history/<basename>) for a replaced approval; a basename that is not
    <name>-<YYYYMMDDTHHMMSSZ>[-<digits>].json with name in run.APPROVALS is a Problem (it could leave the folder)."""
    m = HISTORY.fullmatch(basename)
    if not m or m.group(1) not in run.APPROVALS:
        raise Problem("unknown replaced approval %r" % basename,
                      "stage.sh names a replaced approval <name>-<UTC time>.json or <name>-<UTC time>-<pid>.json, "
                      "with name one of: %s" % ", ".join(sorted(run.APPROVALS)), "use a name stage.sh wrote")
    return m.group(1), os.path.join(run_folder(slug), "history", basename)


def _check(slug, name, entry, approval, sha, label, fix):
    """None when the ledger entry at entry records approval (a path relative to the run folder) for slug and name,
    else the Problem. label names the approval in a WHAT; fix is the FIX of every Problem."""
    if not seam():
        real = os.path.realpath(entry)
        for root in (workspace_real(), _repo_root()):
            if _inside(real, root):
                return Problem("the approval ledger of %s resolves inside %s" % (slug, root),
                               "%s resolves to %s, a folder the assistant can write" % (entry, real),
                               "remove the link that points it there (ls -l ~/.local/share/ara), then run bash "
                               "scripts/stage.sh adopt %s in your own terminal" % slug)
    if not os.path.lexists(entry):
        where = ("the test ledger (ARA_TEST_MODE or ARA_FIXTURES is set)" if seam()
                 else "outside the repository where the assistant cannot write")
        return Problem("%s is not in the approval ledger" % label,
                       "stage.sh records every approval it writes, by its sha-256, in %s, %s; an approval without "
                       "that record may not be the user's" % (entry, where), fix)

    def differs(why):
        return Problem("%s differs from the one the user gave" % label, why, fix)
    try:
        if not os.path.isfile(entry):
            raise ValueError("not a regular file")
        with open(entry, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError("not a JSON object")
    except (OSError, ValueError) as e:
        return differs("the approval ledger entry %s cannot be read as a JSON object (%s), so it does not record this "
                       "approval" % (entry, e))
    want = {"slug": slug, "name": name, "workspace": workspace_real()}
    for field in FIELDS:
        if data.get(field) != want[field]:
            return differs("the approval ledger (%s) records %s %r, not %r" % (entry, field, data.get(field),
                                                                             want[field]))
    now = sha if sha is not None else file_sha(os.path.join(paths.run_dir(slug), approval))
    if now is None:
        return differs("%s cannot be read, so its sha-256 cannot be checked against the approval ledger (%s)"
                       % (approval, entry))
    if data.get("sha256") != now:
        return differs("%s has sha-256 %s but the approval ledger (%s) records %s"
                       % (approval, now, entry, data.get("sha256")))
    return None


def problem(slug, name, sha=None):
    """None when approvals/<name>.json of slug matches its ledger entry (L4), else the Problem (L5). A caller that
    parsed the approval passes sha, the sha-256 of the very bytes it parsed, so no second read can differ."""
    try:
        entry = entry_path(slug, name)
    except Problem as p:
        return p
    return _check(slug, name, entry, "approvals/%s.json" % name, sha, "the %s approval of %s" % (name, slug),
                  _fix(slug, name))


def history_problem(slug, basename, sha=None):
    """None when approvals/history/<basename> of slug matches the ledger entry stage.sh reapprove moved to
    <run_folder>/history/<basename>, else the Problem. sha is the sha-256 of the very bytes the caller parsed."""
    try:
        name, entry = history_path(slug, basename)
    except Problem as p:
        return p
    return _check(slug, name, entry, "approvals/history/%s" % basename, sha,
                  "the replaced %s approval of %s (%s)" % (name, slug, basename),
                  "nothing to run: a replaced approval the approval ledger does not confirm is left out of the "
                  "process record")


def recorded(slug, name, sha=None):
    return problem(slug, name, sha) is None
