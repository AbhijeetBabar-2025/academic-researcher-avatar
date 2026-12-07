"""Shared error type: a failure the user can act on, printed as WHAT / WHY / FIX; strict mode (R28)."""
import os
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
