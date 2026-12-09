# Token meter logic adapted from avatar-harness-skills skills/harness-evals-cost/scripts/session_cost.py (same author, Apache-2.0).
"""Token meter over Claude Code transcripts, checked against a run's token_cap."""
import json
import os
import re
from datetime import datetime, timezone

from ara import paths, run
from ara.util import Problem

FIELDS = ("input", "output", "cache_write", "cache_read")
WARN = 0.8
TRANSCRIPT_DIR_ENV = "ARA_TRANSCRIPT_DIR"


def encode_project(path):
    """Claude Code's folder name for a project path: every character outside [A-Za-z0-9] becomes '-'."""
    return re.sub(r"[^A-Za-z0-9]", "-", path)


def project_dir():
    """The folder holding this project's session transcripts (A1). ARA_TRANSCRIPT_DIR replaces it only while
    ARA_FIXTURES is set (tests only, A2). The cwd is tried as given, then its realpath."""
    if os.environ.get("ARA_FIXTURES") and os.environ.get(TRANSCRIPT_DIR_ENV):
        return os.path.abspath(os.environ[TRANSCRIPT_DIR_ENV])
    base = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
    cwd = os.getcwd()
    dirs = [os.path.join(base, "projects", encode_project(p)) for p in (cwd, os.path.realpath(cwd))]
    return next((d for d in dirs if os.path.isdir(d)), dirs[0])


def session_transcript(slug):
    """The newest *.jsonl directly in project_dir() (by mtime, then name); subfolders are not read."""
    d = project_dir()
    found = []
    try:
        names = os.listdir(d)
    except OSError:
        names = []
    for name in names:
        path = os.path.join(d, name)
        if name.endswith(".jsonl") and os.path.isfile(path):
            found.append((os.path.getmtime(path), name, path))
    if not found:
        raise Problem("no Claude Code transcript found for this project",
                      "ara cost --session reads the newest .jsonl in %s, where Claude Code keeps this project's "
                      "session transcripts" % d,
                      "run it from the repo root inside a Claude Code session, or pass the transcript: "
                      "python3 -m ara cost %s <transcript.jsonl>" % slug)
    return max(found)[2]


def read_lines(slug):
    """The run's cost.jsonl lines whose tokens.total is an int, in file order; malformed lines are skipped."""
    try:
        with open(os.path.join(paths.run_dir(slug), "cost.jsonl"), encoding="utf-8", errors="replace") as f:
            raw = f.read().splitlines()
    except FileNotFoundError:
        return []
    out = []
    for text in raw:
        try:
            line = json.loads(text)
        except ValueError:
            continue
        tokens = line.get("tokens") if isinstance(line, dict) else None
        total = tokens.get("total") if isinstance(tokens, dict) else None
        if isinstance(total, int) and not isinstance(total, bool):
            out.append(line)
    return out


def run_total(lines):
    """The run's tokens (A3): the latest line for each distinct sessions list, added up. A line without sessions
    counts under (). Explicit transcript lists that overlap a session count twice: an overcount stops early."""
    latest = {}
    for line in lines:
        sessions = line.get("sessions")
        ok = isinstance(sessions, list) and all(isinstance(s, str) for s in sessions)
        latest[tuple(sessions) if ok else ()] = line["tokens"]["total"]
    return sum(latest.values())


def _ts(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def measure(transcripts, task=None):
    """Sum assistant usage across transcripts (deduplicated by message id); return one cost line."""
    seen, totals, models, sessions = set(), dict.fromkeys(FIELDS, 0), set(), set()
    turns, first, last = 0, None, None
    for path in transcripts:
        try:
            handle = open(path, encoding="utf-8")
        except OSError as err:
            raise Problem("cannot read transcript %s" % path, str(err),
                          "pass the path of a .jsonl file under ~/.claude/projects/")
        with handle:
            for n, line in enumerate(handle, 1):
                line = line.strip()
                if not line:
                    continue
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue  # partial line while the session is still writing
                if not isinstance(entry, dict):
                    continue
                ts = _ts(entry.get("timestamp"))
                if ts:
                    first = ts if first is None or ts < first else first
                    last = ts if last is None or ts > last else last
                if entry.get("sessionId"):
                    sessions.add(entry["sessionId"])
                if entry.get("type") != "assistant":
                    continue
                message = entry.get("message") or {}
                usage = message.get("usage")
                msg_id = message.get("id") or "%s:%d" % (path, n)
                if not usage or msg_id in seen:
                    continue
                seen.add(msg_id)
                turns += 1
                totals["input"] += usage.get("input_tokens", 0) or 0
                totals["output"] += usage.get("output_tokens", 0) or 0
                totals["cache_write"] += usage.get("cache_creation_input_tokens", 0) or 0
                totals["cache_read"] += usage.get("cache_read_input_tokens", 0) or 0
                models.add(message.get("model", "unknown"))
    return {
        "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "avatar": "academic",
        "task": task,
        "sessions": sorted(sessions),
        "turns": turns,
        "minutes": round((last - first).total_seconds() / 60, 1) if first and last else None,
        "tokens": dict(totals, total=sum(totals.values())),
        "models": sorted(models),
    }


def check(slug, transcripts):
    """Append the measure to the run's cost.jsonl, then compare the run total (A3) with token_cap: return 0 under 80%,
    1 from 80%, 2 at the cap."""
    cap = run.load(slug)["token_cap"]
    line = measure(transcripts, task=slug)
    with open(os.path.join(paths.run_dir(slug), "cost.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps(line, separators=(",", ":")) + "\n")
    used = run_total(read_lines(slug))
    pct = used / cap
    msg = "COST: %s / %s tokens (%d%%). This session: %s." % (format(used, ","), format(cap, ","), int(pct * 100),
                                                               format(line["tokens"]["total"], ","))
    if pct >= 1:
        print(msg + " Cap reached: checkpoint progress and stop.")
        return 2
    if pct >= WARN:
        print(msg + " Finish the current step or checkpoint progress.")
        return 1
    print(msg)
    return 0
