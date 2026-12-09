"""process-record.md (decisions F2, F6/D9): what happened in a run, for a supervisor, rendered from the run's files
only (no clock, no model). Text taken from files has its control characters removed and `|` escaped in table cells;
no sha256 is shown. `ara export` writes it (render); unanswered lists the final-round comments no response answered."""
import json
import os
import re

from ara import decided, decision, gates, integrity, method, paper, paths, provenance, review, revise, run

_TS = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ")
_STATES = {"not_started": "not started", "active": "in progress", "blocked": "blocked", "passing": "passed"}
_EVIDENCE = (("full-text", "full text"), ("abstract", "abstract only"), ("none", "title only"))
WORDING_PASS = ("After the final decision, one wording-only pass may follow; it is not recorded per comment, so a "
                "comment below may have been met in wording only.")


def _text(value):
    """One line of file-sourced text: control characters removed, and '[', ']' and '!' escaped, so no Markdown link or
    image renders and no HTML comment can open."""
    return re.sub(r"([\[\]!])", r"\\\1", review._one_line(str(value)))


def _cell(value):
    return _text(value).replace("|", "\\|")


def _when(ts):
    return ts if isinstance(ts, str) and _TS.fullmatch(ts) else "an unknown time"


def _json(path):
    """The JSON object at path, or None when it is missing or unreadable."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, UnicodeDecodeError, ValueError, RecursionError):
        return None
    return data if isinstance(data, dict) else None


def _table(head, rows):
    return ["| %s |" % " | ".join(head), "|%s|" % "|".join("---" for _ in head)] + \
        ["| %s |" % " | ".join(r) for r in rows]


def _approval_stage(name):
    """The stage an approval is given in: research-plan and research in research, plan in plan, finalize in finalize."""
    return name.split("-")[0]


def _approvals(slug):
    """[(name, data, replaced)] per approval name in run.APPROVALS order: the replaced ones from approvals/history/
    (oldest first), then the current one."""
    d = os.path.join(paths.run_dir(slug), "approvals")
    try:
        history = os.listdir(os.path.join(d, "history"))
    except OSError:
        history = []
    out = []
    for name in run.APPROVALS:
        # stage.sh names them <name>-<UTC time>.json, or <name>-<UTC time>-<pid>.json when that name was taken
        found = [(m.group(1), int(m.group(2) or 0), h) for h in history
                 for m in [re.fullmatch(re.escape(name) + r"-(\d{8}T\d{6}Z)(?:-(\d+))?\.json", h)] if m]
        for _, _, h in sorted(found):
            out.append((name, _json(os.path.join(d, "history", h)) or {}, True))
        data = _json(os.path.join(d, name + ".json"))
        if data is not None:
            out.append((name, data, False))
    return out


def _given(name, data):
    note = data.get("note")
    return "%s at %s%s" % (name, _when(data.get("ts")), " (%s)" % _cell(note) if isinstance(note, str) and note.strip()
                           else "")


def _stages(slug, approvals):
    feats = (_json(os.path.join(paths.run_dir(slug), "feature_list.json")) or {}).get("features")
    states = {str(x.get("id")): x.get("state") for x in feats if isinstance(x, dict)} if isinstance(feats, list) else {}
    rows = []
    for stage in run.STAGES:
        state = states.get("stage-" + stage)
        check = "FAIL" if gates.run_gate(stage, slug) else "PASS"
        names = [n for n in run.APPROVALS if _approval_stage(n) == stage]
        given = {n: data for n, data, replaced in approvals if not replaced}
        shown = "; ".join(_given(n, given[n]) if n in given else "%s not given" % n for n in names)
        rows.append([stage, _STATES.get(state, "unknown") if isinstance(state, str) else "unknown", check,
                     shown or "no approval at this stage"])
    return ["## Stages", ""] + _table(["Stage", "Result", "Check now", "Approval"], rows)


def _approval_rows(approvals):
    rows = []
    for name, data, replaced in approvals:
        note = data.get("note")
        rechecked = "yes, at %s" % _when(data.get("rechecked_at")) if data.get("rechecked") is True else "no"
        rows.append([name + (" (replaced)" if replaced else ""), _when(data.get("ts")),
                     _cell(note) if isinstance(note, str) and note.strip() else "none", rechecked])
    if not rows:
        return ["## Approvals", "", "No approval was recorded."]
    return ["## Approvals", ""] + _table(["Approval", "Given at", "Note", "Rechecked against Crossref"], rows)


def _integrity(slug):
    reports = [_json(os.path.join(paths.run_dir(slug), integrity.names(n)[0])) for n in (1, 2)]
    out = ["## Integrity checks", ""]
    for n, rep in enumerate(reports, 1):
        verdict = rep.get("verdict") if rep else None
        out.append("- Gate %d: %s" % (n, verdict if verdict in ("PASS", "FAIL") else "not recorded"))

    def result(rep, cid):
        c = next((c for c in (rep or {}).get("checks") or [] if isinstance(c, dict) and c.get("id") == cid), None)
        if not c or not isinstance(c.get("failed"), int):
            return "not run"
        return "passed" if c["failed"] == 0 else "failed (%d)" % c["failed"]
    rows = [[cid, name, result(reports[0], cid), result(reports[1], cid)] for cid, name in integrity.CHECKS]
    out += [""] + _table(["Check", "What it checks", "Gate 1", "Gate 2"], rows) + [""]
    regs = (reports[1] or {}).get("regressions")
    regs = [_cell(r) for r in regs] if isinstance(regs, list) else None
    out.append("Regressions since gate 1: %s" % (", ".join(regs) or "none" if regs is not None else "not recorded"))
    return out


def _rounds(slug):
    """[(n, decision.json)] of the decided rounds."""
    return [(n, data) for n in range(1, review.MAX_ROUNDS + 1) for data in [revise._decision(slug, n)] if data]


def _label(value):
    return decision.LABELS.get(value, _cell(value)) if isinstance(value, str) else "unknown"


def _review(rounds):
    out = ["## Peer review", ""]
    for n, data in rounds:
        reviews = [r for r in data["reviews"] if isinstance(r, dict)] if isinstance(data["reviews"], list) else []
        rows = [[_cell(r.get("role")), _cell(c), _cell(v)] for r in reviews
                for c, v in (r.get("scores") if isinstance(r.get("scores"), dict) else {}).items()]
        comments = [c for r in reviews for c in (r.get("comments") or []) if isinstance(c, dict)]
        out += ["Round %d: %s (the lowest decision the reviews allowed: %s)" % (n, _label(data["decision"]),
                                                                               _label(data["floor"])), ""]
        out += _table(["Reviewer", "Criterion", "Score (1-5)"], rows) + [""]
        out += ["Comments: %d major, %d minor." % tuple(sum(1 for c in comments if c.get("severity") == s)
                                                        for s in review.SEVERITIES), ""]
    return out + ([] if rounds else ["No review round was decided.", ""])


def _revisions(slug, rounds):
    d = paths.run_dir(slug)
    out = []
    for n, data in rounds:
        if data["decision"] not in revise.REVISED:
            continue
        resp, dlt = _json(os.path.join(d, "response-%d.json" % n)), _json(os.path.join(d, "delta-%d.json" % n))
        if resp is None:
            out.append("- Round %d: no response was recorded." % n)
            continue
        acts = [e.get("action") for e in resp.get("entries") or [] if isinstance(e, dict)]
        line = "- Round %d: %d changed, %d declined." % (n, acts.count("changed"), acts.count("declined"))
        if dlt is not None:
            kinds = [c.get("kind") for c in dlt.get("changes") or [] if isinstance(c, dict)]
            line += " Paragraphs: %d changed, %d added, %d removed." % tuple(kinds.count(k) for k in
                                                                            ("changed", "added", "removed"))
        out.append(line)
    return ["## Revisions", ""] + (out or ["No revision was recorded."])


def unanswered(slug):
    """[{id, role, severity, location, text}] of the final decided round's comments that no recorded response answered,
    in review order (F2): every round-2 comment after a round-2 accept or minor, none after a response-2. Empty when no
    round is decided or the paper was rejected."""
    n = decided.last_decided(slug)
    data = revise._decision(slug, n)
    if data is None or data["decision"] == "reject":
        return []
    resp = _json(os.path.join(paths.run_dir(slug), "response-%d.json" % n)) or {}
    answered = {e.get("id") for e in resp.get("entries") or [] if isinstance(e, dict)}
    return [{k: c[k] for k in ("id", "role", "severity", "location", "text")}
            for c in revise._comments(slug, n, data) if c["id"] not in answered]


def _unanswered(slug):
    lines = ["- **%s** (%s) %s: %s" % (_text(c["id"]), _text(c["severity"]), _text(c["location"]), _text(c["text"]))
             for c in unanswered(slug)]
    return ["## Comments not answered (known limits)", "", WORDING_PASS, ""] + (lines or ["None."])


def _who(slug):
    latest, order = {}, []
    for ln in provenance.load(slug)[0]:
        key = paper.norm(ln["section"])
        if key not in latest:
            order.append(key)
        latest[key] = ln
    rows = [[_cell(latest[k]["section"]), "the author" if latest[k]["author"] == "user" else "AI",
             str(latest[k]["words"]), _when(latest[k]["ts"])]
            for k in order]
    if not rows:
        return ["## Who wrote what", "", "No section was recorded."]
    return ["## Who wrote what", ""] + _table(["Section", "Last written by", "Words", "Recorded at"], rows)


def _read(slug):
    f = method.facts(slug)
    ev, pr = f["evidence"], f["prisma"]
    included = sum(ev.values())
    excluded = pr["excluded_by_reason"]
    out = ["## What was read", "",
           "- " + ", ".join("%s: %d" % (label, ev.get(level, 0)) for level, label in _EVIDENCE) +
           ", of %d included." % included,
           "- PRISMA counts: identified: %d (search %d, author PDFs %d), duplicates removed: %d, screened: %d, "
           "excluded: %d%s, included: %d." % (
               pr["identified"]["search"] + pr["identified"]["corpus"], pr["identified"]["search"],
               pr["identified"]["corpus"], pr["duplicates_removed"], pr["screened"], sum(excluded.values()),
               " (%s)" % ", ".join("%s: %d" % (method.LABELS.get(c, c), k) for c, k in excluded.items())
               if excluded else "", pr["included"])]
    return out


def _cost(slug, cap):
    rows = []
    try:
        with open(os.path.join(paths.run_dir(slug), "cost.jsonl"), encoding="utf-8") as f:
            raw = f.read().splitlines()
    except (OSError, UnicodeDecodeError):
        raw = []
    for ln in raw:
        try:
            data = json.loads(ln)
        except ValueError:
            continue
        total = data.get("tokens", {}).get("total") if isinstance(data, dict) and \
            isinstance(data.get("tokens"), dict) else None
        if type(total) is int:
            turns = data.get("turns")
            rows.append([_when(data.get("ts")), str(turns) if type(turns) is int else "unknown", format(total, ",")])
    if not rows:
        return ["## Model use", "", "No token measure was recorded."]
    return ["## Model use", ""] + _table(["Measured at", "Turns", "Tokens"], rows) + [
        "", "Latest total: %s tokens, against a token cap of %s. The lines are not added up: each measures the "
            "transcripts it was given, and those can overlap." % (rows[-1][2], format(cap, ","))]


def render(slug, exported_as):
    """process-record.md text for run slug; exported_as is the Export section's format line."""
    m = run.load(slug)
    titles = paper.read(slug).titles
    approvals = _approvals(slug)
    final = next((data for name, data, replaced in approvals if name == "finalize" and not replaced), None)
    rounds = _rounds(slug)
    statement = str((m.get("disclosure") or {}).get("statement") or "").strip()
    out = ["# Process record: %s" % _text(titles[0] if titles else slug), "",
           "Run %s · topic: %s · paper type: %s · %s" % (
               _text(slug), _text(m["topic"]), _text(m["paper_type"].replace("-", " ")),
               "approved for export at %s" % _when(final.get("ts")) if final else "not approved for export"), ""]
    for part in (_stages(slug, approvals), _approval_rows(approvals), _integrity(slug), _review(rounds),
                 _revisions(slug, rounds), _unanswered(slug), _who(slug), _read(slug), _cost(slug, m["token_cap"])):
        out += part + ([""] if part[-1] else [])
    out += ["## AI use disclosure", "", _text(statement) if statement else
            "No disclosure statement is recorded: AI drafting was off for this run.", ""]
    out += ["## Export", "", "Format: %s" % _text(exported_as)]
    return "\n".join(out) + "\n"
