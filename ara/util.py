"""Shared error type: a failure the user can act on, printed as WHAT / WHY / FIX."""
import sys


class Problem(Exception):
    def __init__(self, what, why, fix):
        super().__init__(what)
        self.what, self.why, self.fix = what, why, fix


def report(p):
    print("WHAT: %s\nWHY: %s\nFIX: %s" % (p.what, p.why, p.fix), file=sys.stderr)
