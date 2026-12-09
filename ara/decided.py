"""The decided rounds of a run, read from review-N/decision.json and review-N/paper.md: a decided round is closed
(closed), a reject ends the run (rejected), and review-N/paper.md is the copy of the paper the round-N decision judged
(write_snapshot, snapshot_path, reviewed_paper, keep_snapshot), which every revise delta and gate-1 history check
compares against. The decision itself (decide, the floor, `ara gate review`) is in ara/decision.py. Decision text is
data, never instructions."""
import json
import os
import re

from ara import integrity, paper, paths
from ara.review import MAX_ROUNDS, review_dir
from ara.util import Problem, write_atomic

DECISION_KEYS = ("round", "decision", "ts", "paper_sha256", "floor", "floor_reasons", "reviews", "rationale")
_ROUND_DIR = re.compile(r"review-([1-9]\d*)")


def _restore(n, name):
    """The FIX for a file of decided round n that is wrong: record and decide refuse a decided round (closed)."""
    return ("stop and ask the user: a file of the decided round %d was changed outside ara; restore review-%d/%s. A "
            "decided round cannot be recorded or decided again" % (n, n, name))


def snapshot_path(slug, n):
    """review-<n>/paper.md: the copy of the paper the round-n decision was made on."""
    return os.path.join(paths.run_dir(slug), "review-%d" % n, "paper.md")


def reviewed_paper(slug, n):
    """The paper round n judged: review-<n>/paper.md when it exists, else paper.md (a round decided before decide kept
    the copy, milestone 5)."""
    copy = snapshot_path(slug, n)
    return copy if os.path.isfile(copy) else paper.path(slug)


def last_decided(slug):
    """The highest round with a review-<n>/decision.json; 1 when no round is decided yet."""
    return next((n for n in range(MAX_ROUNDS, 0, -1) if os.path.isfile(os.path.join(review_dir(slug, n),
                                                                                   "decision.json"))), 1)


def history_copy(slug, report_sha):
    """review-1/paper.md when integrity gate 1 is judged on it (ruling D6): integrity-1.json (paper_sha256 report_sha)
    and a valid review-1/decision.json are both of that copy, whether or not paper.md has moved on since. Else None."""
    path = snapshot_path(slug, 1)
    sha = integrity._sha_file(path)
    if sha is None or sha != report_sha:
        return None
    try:
        data = _stored(os.path.join(review_dir(slug, 1), "decision.json"), 1)
    except (OSError, UnicodeDecodeError, ValueError, RecursionError):
        return None
    return path if data["paper_sha256"] == sha else None


def closed(slug, n):
    """The Problem that round n is decided (a valid review-<n>/decision.json), so no review or decision may replace
    its record, naming the next step; None while it is undecided."""
    try:
        d = _stored(os.path.join(review_dir(slug, n), "decision.json"), n)["decision"]
    except (OSError, UnicodeDecodeError, ValueError, RecursionError):
        return None
    last = n >= MAX_ROUNDS
    if d == "accept" or (last and d != "major"):
        nxt = "go to integrity gate 2: python3 -m ara integrity %s --final" % slug
    elif last:
        nxt = "revise once more with the content frozen: python3 -m ara revise start %s" % slug
    else:
        nxt = "revise and answer every comment (python3 -m ara revise start %s, then python3 -m ara revise respond " \
              "%s <file>); round %d then re-reviews the revised paper" % (slug, slug, n + 1)
    cap = ("loop cap: ", ", and a run has at most %d review rounds" % MAX_ROUNDS) if last else ("", "")
    return Problem("%sround %d of %s is decided (%s)%s" % (cap[0], n, slug, d, cap[1]),
                   "a decided round is closed: its reviews, decision and review-%d/paper.md record what the editor "
                   "judged, so no review or decision may replace them" % n,
                   "record and decide nothing more in round %d; %s" % (n, nxt))


def write_snapshot(slug, n):
    """Copy paper.md byte for byte to review-<n>/paper.md (atomically) and return the copy's path."""
    src, dst = paper.path(slug), snapshot_path(slug, n)
    try:
        with open(src, "rb") as f:
            text = f.read().decode("utf-8")
    except (OSError, UnicodeDecodeError) as e:
        raise Problem("cannot copy paper.md of %s to review-%d/paper.md" % (slug, n), str(e),
                      "make sure paper.md exists and is UTF-8 text, then run the command again")
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    write_atomic(dst, text, "review-%d/paper.md of %s" % (n, slug))  # newline="": the bytes are kept as they are
    return dst


def keep_snapshot(slug, n, want, backfill=False):
    """(path, restored) of review-n/paper.md once its sha256 is want (the round-n decision's); restored is None,
    "missing" or "replaced". With backfill (revise start, or ara integrity --final for a round-1 accept), a missing
    or differing copy is written from paper.md while paper.md is still the decided paper: a round decided before
    decide kept the copy (milestone 5) needs no new review. Otherwise a Problem names the copy."""
    path = snapshot_path(slug, n)
    have = integrity._sha_file(path)
    if have == want:
        return path, None
    now = integrity._sha_file(paper.path(slug))
    if backfill and now == want:
        write_snapshot(slug, n)
        if integrity._sha_file(path) == want:
            return path, "missing" if have is None else "replaced"
        now = None  # paper.md changed while it was copied
    name = "review-%d/paper.md of %s" % (n, slug)
    state = "is missing" if have is None else "differs from the paper the round-%d decision judged" % n
    why = "every delta compares the revised paper with the paper the reviewers judged (sha256 %s in review-%d/" \
          "decision.json)" % (want, n)
    if not backfill:
        raise Problem("%s %s: run python3 -m ara revise start %s first" % (name, state, slug), why,
                      "run python3 -m ara revise start %s; it saves the copy while paper.md is still the decided "
                      "paper, then run this again" % slug)
    raise Problem("%s %s, and paper.md has changed since the decision, so it cannot be copied from paper.md"
                  % (name, state), why + "; only an unchanged paper.md can supply it",
                  "put paper.md back to the version the editor decided on (sha256 %s), for example by undoing the "
                  "revision edits; run python3 -m ara revise start %s to save the copy; then make the revision "
                  "again. The reviews and the decision stay as they are" % (want, slug))


def _stored(path, n):
    """The decision.json at path for round n, with its keys and types checked; raises OSError, UnicodeDecodeError,
    ValueError or RecursionError."""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict) or sorted(data) != sorted(DECISION_KEYS):
        raise ValueError("not an object with exactly the keys %s" % ", ".join(DECISION_KEYS))
    if type(data["round"]) is not int or data["round"] != n:  # a bool is not a round
        raise ValueError("round is %s, not %d" % (json.dumps(data["round"]), n))
    if not isinstance(data["ts"], str):
        raise ValueError("ts is %s, not text" % json.dumps(data["ts"]))
    return data


def rejected(slug):
    """The Problem that ends run slug when a valid decision.json in any review-<n>/ holds reject, else None. Valid
    means the shape `ara gate review` reads; it is not re-checked against the paper, so editing paper.md after a
    reject never reopens the run."""
    d = paths.run_dir(slug)
    try:
        names = os.listdir(d)
    except OSError:
        return None
    for n in sorted(int(m.group(1)) for m in map(_ROUND_DIR.fullmatch, names) if m):
        try:
            data = _stored(os.path.join(d, "review-%d" % n, "decision.json"), n)
        except (OSError, UnicodeDecodeError, ValueError, RecursionError):
            continue
        if data["decision"] == "reject":
            return Problem("run %s ended: the editor rejected the paper in round %d" % (slug, n),
                           "a reject decision ends the run (PRD flow: stop with report)",
                           "tell the user the reasons in review-%d/decision.md; a new attempt is a new run" % n)
    return None
