# Token meter logic adapted from avatar-harness-skills skills/harness-evals-cost/scripts/session_cost.py (same author, Apache-2.0).
"""Token meter over Claude Code transcripts, checked against a run's token_cap."""
import json
import os
from datetime import datetime, timezone

from ara import paths, run
from ara.util import Problem

FIELDS = ("input", "output", "cache_write", "cache_read")
WARN = 0.8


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
    """Append the measure to the run's cost.jsonl; return 0 under 80% of token_cap, 1 from 80%, 2 at the cap."""
    cap = run.load(slug)["token_cap"]
    line = measure(transcripts, task=slug)
    with open(os.path.join(paths.run_dir(slug), "cost.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps(line, separators=(",", ":")) + "\n")
    used = line["tokens"]["total"]
    pct = used / cap
    msg = "COST: %s / %s tokens (%d%%)." % (format(used, ","), format(cap, ","), int(pct * 100))
    if pct >= 1:
        print(msg + " Cap reached: checkpoint progress and stop.")
        return 2
    if pct >= WARN:
        print(msg + " Finish the current step or checkpoint progress.")
        return 1
    print(msg)
    return 0
