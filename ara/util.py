"""Shared error type: a failure the user can act on, printed as WHAT / WHY / FIX; strict mode (R28)."""
import os
import pwd
import sys


class Problem(Exception):
    def __init__(self, what, why, fix):
        super().__init__(what)
        self.what, self.why, self.fix = what, why, fix


def report(p):
    print("WHAT: %s\nWHY: %s\nFIX: %s" % (p.what, p.why, p.fix), file=sys.stderr)


def strict():
    """True when ARA_STRICT=1: set only by scripts/stage.sh, the human's approval, which re-checks a gate with no
    fixtures, the pinned workspace and full-text re-extraction."""
    return os.environ.get("ARA_STRICT") == "1"


def passwd_home():
    """The user's home folder from the password database, so a HOME set in the command cannot move it. Raises
    KeyError when the user id has no password entry."""
    return pwd.getpwuid(os.getuid()).pw_dir


def write_atomic(path, text, name):
    """Write text to path through a temporary file that then replaces it, so an interrupted write never leaves a
    truncated file. name labels the file in the Problem (e.g. "screening.csv of my-paper")."""
    tmp = "%s.tmp.%d" % (path, os.getpid())
    try:
        with open(tmp, "w", encoding="utf-8", newline="") as f:
            f.write(text)
        os.replace(tmp, path)
    except OSError as e:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise Problem("could not write %s: %s" % (name, e),
                      "it is written to a temporary file that then replaces it, so %s was left as it was" % name,
                      "check that %s is writable and the disk has space, then run the command again"
                      % os.path.dirname(path))
